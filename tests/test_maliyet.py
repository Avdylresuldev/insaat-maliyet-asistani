import io
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from maliyet.kontrol import Belge, Is, Satir, karsilastir, kontrol, sayi
from maliyet.oku import (
    ClaudeOkuyucu,
    HamBelge,
    HamSatir,
    KuralOkuyucu,
    OkumaHatasi,
    excel,
    pdf_metni,
    posta_oku,
    sozlesme_oku,
)
from maliyet.web import DUZELTILMIS, ORNEKLER, uygulama

KOD, PAROLA = "yalnizca-test", "yalnizca-deneme-icin"
SOZLESME = {
    "1.01": Is("1.01", "Beton", "m³", D(1000), D(2950)),
    "1.02": Is("1.02", "Demir", "ton", D(100), D(27500)),
}


def satir(poz="1.01", miktar=100, fiyat=2950, tutar=None):
    return Satir(poz, "Beton", "m³", D(miktar), D(fiyat), D(miktar) * D(fiyat) if tutar is None else D(tutar))


def belge(*satirlar, **k):
    ara = sum(x.tutar for x in satirlar)
    return Belge(
        **{
            "tur": "hakedis",
            "no": "HK-1",
            "tarih": "2026-12-28",
            "firma": "Örnek",
            "sozlesme": "SZL-01",
            "satirlar": list(satirlar),
            "ara_toplam": ara,
            "kdv": ara / 5,
            "genel_toplam": ara * D("1.2"),
            **k,
        }
    )


@pytest.fixture
def demo(tmp_path):
    return uygulama(tmp_path, demo=True)[0].test_client()


@pytest.fixture
def kurulu(tmp_path):
    app, vt = uygulama(tmp_path, KOD)
    c = app.test_client()
    c.post("/kurulum", data={"kurum": "Deneme", "ad": "Avdy", "parola": PAROLA, "parola2": PAROLA, "kod": KOD})
    return app, c, vt


def yukle(c, *yollar):
    dosya = [(io.BytesIO(Path(y).read_bytes()), Path(y).name) for y in yollar]
    return c.post("/yukle", data={"dosya": dosya}, follow_redirects=True).text


# --- Sayılar ve kontroller ---


@pytest.mark.parametrize(
    ("ham", "sonuc"),
    [
        ("1.250.000,50 TL", "1250000.50"),
        ("2.950", "2950"),
        ("2950.75", "2950.75"),
        ("12,5", "12.5"),
        ("yok", None),
        ("", None),
        (None, None),
    ],
)
def test_turkce_sayi(ham, sonuc):
    assert sayi(ham) == (None if sonuc is None else D(sonuc))


def test_uygun_hakediste_bos_alarm_yok():
    assert kontrol(belge(satir()), SOZLESME, {}) == []
    assert kontrol(belge(satir(fiyat=2900)), SOZLESME, {}) == []  # sözleşmeden ucuz yazılması sorun değil
    assert kontrol(belge(satir(miktar=400)), SOZLESME, {"1.01": D(600)}) == []  # tam sınırda


@pytest.mark.parametrize(
    ("b", "onceki", "kod", "fazla"),
    [
        (belge(satir(fiyat=3150)), {}, "fiyat", 20_000),
        (belge(satir("9.99", 10, 100)), {}, "yok", 1_000),
        (belge(satir(miktar=100)), {"1.01": D(950)}, "miktar", 50 * 2950),
        (belge(satir(tutar=300_000)), {}, "tutar", 5_000),
        (belge(satir(), ara_toplam=D(385_000), kdv=D(77_000), genel_toplam=D(462_000)), {}, "toplam", 90_000),
        (belge(satir(), genel_toplam=D(400_000)), {}, "toplam", 46_000),
    ],
)
def test_her_sorun_fazla_parasiyla_bulunur(b, onceki, kod, fazla):
    sorun, = kontrol(b, SOZLESME, onceki)
    assert (sorun.kod, sorun.fazla) == (kod, fazla)


def test_hem_pahali_hem_fazla_isin_parasi_iki_kez_sayilmaz():
    b = belge(satir(miktar=100, fiyat=3000))
    assert sum(s.fazla for s in kontrol(b, SOZLESME, {"1.01": D(1000)})) == b.tutar


def test_sozlesmesiz_ve_okunamayan_belge():
    assert kontrol(belge(satir()), None, {})[0].kod == "sozlesme"
    assert kontrol(belge(satir(), no=""), SOZLESME, {})[0].kod == "okunamadi"
    bozuk = Satir("1.01", "Beton", "m³", None, D(1), D(1))
    assert kontrol(belge(satir(), satirlar=[bozuk]), SOZLESME, {})[0].kod == "okunamadi"


def test_teklifler_ayni_tabanda_karsilastirilir():
    a = belge(satir(fiyat=100), satir("1.02", 10, 50), tur="teklif")
    kdvli = belge(satir(fiyat=108), satir("1.02", 10, 60), tur="teklif", kdv_dahil=True)
    eksik = belge(satir(fiyat=80), tur="teklif")
    t = karsilastir([a, kdvli, eksik])
    assert t["satirlar"][0]["fiyatlar"] == [D(100), D(90), D(80)]
    assert t["oneri"] == 1 and t["eksik"][2] == ["Beton"]  # en ucuz görünen teklif eksik, bu yüzden önerilmez


# --- Dosyalar ---


def test_kural_okuyucu_ornek_hakedisi_okur():
    b = KuralOkuyucu().oku(pdf_metni((ORNEKLER / "HK-103.pdf").read_bytes())).cevir()
    assert (b.tur, b.no, b.sozlesme, b.tarih) == ("hakedis", "HK-103", "SZL-01", "2026-12-25")
    assert [x.fiyat for x in b.satirlar] == [3150, 27500, 420] and b.genel_toplam == D("8384400.00")


def test_eposta_ekiyle_okunur():
    p = posta_oku((ORNEKLER / "cephe-hakedis.eml").read_bytes())
    assert p.kimden == "Numune Cephe A.Ş." and p.konu == "Kasım hakedişi" and p.ekler[0][0] == "HK-302.pdf"
    with pytest.raises(OkumaHatasi):
        posta_oku(b"duz yazi")


def test_sozlesme_exceli_hatali_satiri_soyler():
    iyi = ["S1", "Firma", "Kaba", "1.01", "Beton", "m³", 10.5, "2.950,50"]
    satirlar, hatalar = sozlesme_oku(excel([iyi, [*iyi[:6], "çok", 1], [*iyi[:4], "", *iyi[5:]]]))
    assert satirlar[0][3] == Is("1.01", "Beton", "m³", D("10.5"), D("2950.50"))
    assert "Satır 3" in hatalar[0] and "İş boş" in hatalar[1]
    with pytest.raises(OkumaHatasi, match="şu sütunlar yok"):
        sozlesme_oku(excel([], ["Başka"]))


def test_claude_okur_kisisel_bilgi_gizlenir():
    gelen = {}

    def parse(**k):
        gelen.update(k)
        ham = HamBelge(tur="hakedis", no="HK-1", konu="[TELEFON_1]", satirlar=[HamSatir(poz="1.01", miktar="1")])
        return SimpleNamespace(stop_reason="end_turn", parsed_output=ham)

    ham = ClaudeOkuyucu(SimpleNamespace(messages=SimpleNamespace(parse=parse))).oku("Tel: 0532 111 22 33 HK-1")
    assert "0532" not in str(gelen["messages"]) and ham.konu == "0532 111 22 33"


# --- Program ---


def test_kurulmadan_hicbir_sayfa_acilmaz(tmp_path):
    c = uygulama(tmp_path, KOD)[0].test_client()
    for yol in ("/", "/belgeler", "/belge/1/asli.pdf", "/onayli.xlsx", "/yedek.db"):
        assert c.get(yol).headers["Location"] == "/kurulum"


def test_demo_sayfalari(demo):
    yollar = ["/", "/belgeler", "/belgeler?durum=onayli", "/teklifler", "/sozlesmeler", "/rapor", "/onayli.xlsx"]
    yollar += ["/yonetim", "/hesabim", "/sozlesme-sablonu.xlsx", "/ornek/duzeltilmis.pdf", "/belge/1/sayfa-0.png"]
    for yol in [*yollar, *(f"/belge/{i}" for i in range(1, 16))]:
        assert demo.get(yol).status_code == 200, yol
    assert demo.get("/belge/999").status_code == 404 and demo.get("/belge/1/sayfa-9.png").status_code == 404


def test_demo_butun_hatalari_bulur(demo):
    sayfa = demo.get("/").text
    for baslik in (
        "Aynı hakediş ikinci kez gelmiş",
        "Birim fiyat sözleşmeden yüksek",
        "Sözleşmede olmayan iş istenmiş",
        "Yapılan iş sözleşme miktarını geçti",
        "Toplam yanlış hesaplanmış",
        "3 teklif karşılaştırılmayı bekliyor",
        "Firma ödemesini soruyor",
        "1 belge onayını bekliyor",
    ):
        assert baslik in sayfa, baslik
    assert "5.340.500 TL" in sayfa and "HK-201: onaylandı" in sayfa  # ödeme sorusuna hazır cevap


def test_duzeltilen_hakedis_isi_kapatir(demo):
    sayfa = yukle(demo, ORNEKLER / "duzeltilmis" / DUZELTILMIS)
    assert "1 belge düzelmiş" in sayfa and "Birim fiyat sözleşmeden yüksek" not in sayfa
    assert "5.168.500 TL" in sayfa and "172.000 TL" in demo.get("/rapor").text  # önlenen fazla ödeme
    assert "zaten yüklenmişti" in yukle(demo, ORNEKLER / "duzeltilmis" / DUZELTILMIS)


def test_kendi_firmanda_sozlesmeden_onaya(kurulu):
    app, c, _ = kurulu
    assert "Önce sözleşmeni bırak" in c.get("/").text
    assert "Sözleşmesi bulunamadı" in yukle(c, ORNEKLER / "HK-203.pdf")
    sayfa = yukle(c, ORNEKLER / "sozlesmeler.xlsx")
    assert "4 sözleşme alındı" in sayfa and "Sözleşmesi bulunamadı" not in sayfa  # belge kendiliğinden kontrol edildi
    c.post("/belge/1", data={"karar": "onayla"})
    assert "Onaylandı, Avdy" in c.get("/belge/1").text
    assert "onay beklemiyor" in c.post("/belge/1", data={"karar": "onayla"}, follow_redirects=True).text
    satirlar = load_workbook(io.BytesIO(c.get("/onayli.xlsx").data)).active
    assert satirlar.max_row == 3 and satirlar.cell(2, 2).value == "HK-203"


def test_sorunlu_belgeyi_yalniz_yonetici_nedeniyle_onaylar(kurulu):
    app, c, _ = kurulu
    yukle(c, ORNEKLER / "sozlesmeler.xlsx", ORNEKLER / "HK-103.pdf")
    c.post("/yonetim/kullanici", data={"ad": "Deniz", "parola": PAROLA, "rol": "calisan"})
    calisan = app.test_client()
    calisan.post("/giris", data={"ad": "Deniz", "parola": PAROLA})
    onay = {"karar": "onayla", "neden": "Fiyat farkı onaylandı"}
    assert "yalnızca yönetici" in calisan.post("/belge/1", data=onay, follow_redirects=True).text
    assert "neden onayladığını yaz" in c.post("/belge/1", data={"karar": "onayla"}, follow_redirects=True).text
    assert "Avdy: Fiyat farkı onaylandı" in c.post("/belge/1", data=onay, follow_redirects=True).text


def test_ikinci_kez_gelen_hakedis_onaylanamaz(demo):
    kimlik = next(i for i in range(1, 16) if "ikinci kez isteniyor" in demo.get(f"/belge/{i}").text)
    yanit = demo.post(f"/belge/{kimlik}", data={"karar": "onayla", "neden": "olsun"}, follow_redirects=True)
    assert "böyle onaylanamaz" in yanit.text
    demo.post(f"/belge/{kimlik}", data={"karar": "reddet"})
    assert "Aynı hakediş ikinci kez" not in demo.get("/").text and "4.688.500 TL" in demo.get("/rapor").text


def test_teklif_secilince_sozlesme_olur(demo):
    ids = {ad: i for i in range(1, 16) for ad in ("Çimen", "Bahçe") if _firma(demo, i, ad)}
    form = {"konu": "Peyzaj", "id": ids["Çimen"]}
    assert "eksik iş var: Otomatik sulama" in demo.post("/teklifler", data=form, follow_redirects=True).text
    sayfa = demo.post("/teklifler", data={**form, "id": ids["Bahçe"]}, follow_redirects=True).text
    assert "SZL-05, Bahçe Mimarlık A.Ş." in sayfa and "533,33 TL" in sayfa
    assert "Karşılaştırılacak teklif yok" in demo.get("/teklifler").text


def _firma(c, i, ad):
    satir = next((s for s in c.get("/belgeler").text.split("<tr>") if f'/belge/{i}"' in s), "")
    return ad in satir


def test_eposta_isi_kapanir(demo):
    demo.post("/posta/2/bitti")
    assert "Firma ödemesini soruyor" not in demo.get("/").text
    assert demo.post("/posta/99/bitti").status_code == 404


def test_baska_program_baglanir(kurulu):
    c = kurulu[1]
    assert c.get("/api/onayli").status_code == 401
    yukle(c, ORNEKLER / "sozlesmeler.xlsx")
    c.post("/yonetim", data={"baglanti": "1"})
    baslik = {"Authorization": "Bearer " + c.get("/yonetim").text.split("Bearer ")[1].split("<")[0].strip()}
    dosya = {"dosya": (io.BytesIO((ORNEKLER / "HK-103.pdf").read_bytes()), "HK-103.pdf")}
    r = c.post("/api/belgeler", data=dosya, headers=baslik)
    assert r.status_code == 201 and r.json[0]["fazla"] == "172000.0000" and "3.150 TL" in r.json[0]["sorunlar"][0]
    c.post("/belge/1", data={"karar": "onayla", "neden": "Onaylı fiyat farkı"})
    assert c.get("/api/onayli", headers=baslik).json[0]["poz"] == "1.01"


def test_bozuk_dosya_nedeniyle_soylenir(kurulu):
    c = kurulu[1]
    r = c.post("/yukle", data={"dosya": (io.BytesIO(b"x"), "a.pdf")}, follow_redirects=True).text
    assert "PDF açılamadı" in r and c.post("/yukle", data={"dosya": (io.BytesIO(b"x"), "a.xlsx")}).status_code == 302
