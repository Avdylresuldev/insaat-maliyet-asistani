"""Web arayüzü ve JSON API. Başlatmak için: python -m maliyet"""

from __future__ import annotations

import os
import secrets
import tempfile
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from flask import Flask, Response, flash, g, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException, NotFound

from .depo import Depo, DepoHatasi
from .hesap import giris_kur, yonetici_ister
from .kontrol import s, tl
from .oku import ClaudeOkuyucu, KuralOkuyucu, OkumaHatasi, Okuyucu, excel, posta_oku, sozlesme_oku
from .rehber import METIN, TUR, isler
from .vt import KayitYok, Vt
from .yer import sayfa_resmi, sayfa_sayisi

ORNEKLER = Path(__file__).parent.parent / "ornekler"
DUZELTILMIS = "HK-103-duzeltilmis.pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DURUM = {"bekliyor": "Karar bekliyor", "onayli": "Onaylandı", "red": "Reddedildi"}
AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
SONUC = {
    "duzeltildi": "belge düzelmiş, uygun",
    "uygun": "belge uygun, onayını bekliyor",
    "sorun": "belgede sorun var",
    "teklif": "teklif alındı",
    "vardi": "belge zaten yüklenmişti",
    "sozlesme": "sözleşme alındı",
    "posta": "e-posta alındı",
}


def uygulama(
    klasor: Path, kurulum_kodu: str = "", demo: bool = False, okuyucu: Okuyucu | None = None
) -> tuple[Flask, Vt]:
    """okuyucu yalnızca testte verilir."""
    app = Flask(__name__)
    vt = Vt(klasor / "maliyet.db", "")
    depo = Depo(vt)
    giris_kur(app, vt, klasor, kurulum_kodu, demo, acik=("api_belgeler", "api_onayli"))
    app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024

    def anahtar() -> str:
        return vt.ayar("claude_anahtari") or os.environ.get("ANTHROPIC_API_KEY", "")

    def okur() -> Okuyucu:
        return okuyucu or (ClaudeOkuyucu(anahtar=anahtar()) if anahtar() else KuralOkuyucu())

    def kurum() -> str:
        return vt.ayar("kurum", "Şirketimiz")

    def al(ad: str, icerik: bytes, kim: str) -> list[dict[str, Any]]:
        """Dosyanın ne olduğuna program karar verir: sözleşme Excel'i, e-posta ya da belge."""
        try:
            if ad.lower().endswith(".xlsx"):
                satirlar, hatalar = sozlesme_oku(icerik)
                n = depo.sozlesme_ekle(satirlar)
                return [{"dosya": ad, "durum": "sozlesme"}] * n + [{"dosya": ad, "hata": h} for h in hatalar[:8]]
            if ad.lower().endswith(".eml"):
                p = posta_oku(icerik)
                kimlik = depo.posta_ekle(p)
                sonuc: list[dict[str, Any]] = [{"dosya": ad, "durum": "posta"}]
                for ek_adi, ek in p.ekler:
                    no, durum = depo.ekle(ek_adi, ek, okur(), kim, kimlik)
                    sonuc.append({"dosya": ek_adi, "durum": durum, "id": no})
                return sonuc
            no, durum = depo.ekle(ad, icerik, okur(), kim)
            return [{"dosya": ad, "durum": durum, "id": no}]
        except OkumaHatasi as e:
            return [{"dosya": ad, "hata": str(e)}]

    def ornek_yukle(kim: str) -> None:
        kural = KuralOkuyucu()
        yol = ORNEKLER / "sozlesmeler.xlsx"
        depo.sozlesme_ekle(sozlesme_oku(yol.read_bytes())[0])
        for f in sorted((ORNEKLER / "gecmis").glob("*.pdf")):
            no, durum = depo.ekle(f.name, f.read_bytes(), kural, kim)
            if durum == "uygun":
                depo.onayla(no, kim, True)
        for f in sorted([*ORNEKLER.glob("*.pdf"), *ORNEKLER.glob("*.eml")]):
            al(f.name, f.read_bytes(), kim)
        vt.ayar_yaz("ornek", "1")

    if demo:
        vt.ayar_yaz("kurum", "Örnek İnşaat")
        ornek_yukle("demo")

    app.jinja_env.globals.update(TUR=TUR, DURUM=DURUM, METIN=METIN, sayfa_sayisi=sayfa_sayisi)
    app.jinja_env.filters.update(s=s, tl=tl)
    app.jinja_env.filters["tarih"] = lambda t: ".".join(reversed(t.split("-"))) if t else "yok"
    app.jinja_env.filters["ay"] = lambda a: AYLAR[int(a[5:7]) - 1] if len(a) == 7 else "Tarihsiz"

    @app.context_processor
    def ek() -> dict[str, Any]:
        return {"okuma": "Claude" if anahtar() else "hazır kurallar"}

    @app.after_request
    def basliklar(y: Response) -> Response:
        y.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'",
        )
        y.headers["X-Content-Type-Options"] = "nosniff"
        return y

    @app.errorhandler(KayitYok)
    def kayit_yok(_: KayitYok) -> Any:
        return hata(NotFound())

    @app.errorhandler(HTTPException)
    def hata(e: HTTPException) -> Any:
        if request.path.startswith("/api/"):
            return {"hata": e.name}, e.code
        metin = {
            403: "Bu işlem için yetkin yok.",
            404: "Aradığın kayıt burada yok.",
            413: "Dosyalar çok büyük. Tek seferde en çok 40 MB yükleyebilirsin.",
        }.get(e.code or 500, "Beklenmeyen bir sorun oluştu.")
        return render_template("hata.html", metin=metin), e.code

    @app.errorhandler(DepoHatasi)
    def islem_hatasi(e: DepoHatasi) -> Any:
        flash(f"{e}. Hiçbir kayıt değişmedi.", "hata")
        return redirect(request.referrer or "/")

    def indir(icerik: bytes, ad: str, tur: str = XLSX) -> Response:
        return Response(icerik, mimetype=tur, headers={"Content-Disposition": f"attachment; filename={ad}"})

    # --- Sayfalar ---

    @app.get("/")
    def bugun_sayfasi() -> str:
        i = isler(depo, kurum())
        ipucu = bool(vt.ayar("ornek")) and any(x.belge and x.belge["no"] == "HK-103" for x in i)
        return render_template(
            "bugun.html", isler=i, r=depo.rapor(), toplam=len(depo.listele()), sozlesme=depo.sozlesmeler(), ipucu=ipucu
        )

    @app.post("/ornek")
    def ornek() -> Any:
        ornek_yukle(g.kullanici["ad"])
        return redirect("/")

    @app.get("/ornek/duzeltilmis.pdf")
    def ornek_duzeltilmis() -> Response:
        return indir((ORNEKLER / "duzeltilmis" / DUZELTILMIS).read_bytes(), DUZELTILMIS, "application/pdf")

    @app.get("/sozlesme-sablonu.xlsx")
    def sablon() -> Response:
        return indir(
            excel([["SZL-01", "Örnek Beton A.Ş.", "Kaba inşaat", "1.01", "C30 beton", "m³", 4200, 2950]]),
            "sozlesme-sablonu.xlsx",
        )

    @app.post("/yukle")
    def yukle() -> Any:
        sonuc = [
            x for d in request.files.getlist("dosya") if d.filename for x in al(d.filename, d.read(), g.kullanici["ad"])
        ]
        for x in sonuc:
            if "hata" in x:
                flash(f"{x['dosya']}: {x['hata']}.", "hata")
        n = Counter(x.get("durum") for x in sonuc)
        if parca := [f"{n[d]} {ad}" for d, ad in SONUC.items() if n[d]]:
            flash(", ".join(parca) + ".", "iyi")
        return redirect("/")

    @app.get("/belgeler")
    def belgeler() -> str:
        durum = request.args.get("durum", "")
        return render_template("belgeler.html", belgeler=depo.listele(durum if durum in DURUM else ""), durum=durum)

    @app.route("/belge/<int:kimlik>", methods=["GET", "POST"])
    def belge(kimlik: int) -> Any:
        if request.method == "POST":
            neden, kim = request.form.get("neden", ""), g.kullanici
            if request.form.get("karar") == "onayla":
                depo.onayla(kimlik, kim["ad"], kim["rol"] == "yonetici", neden)
                flash("Belge onaylandı.", "iyi")
            else:
                depo.reddet(kimlik, kim["ad"], neden)
                flash("Belge reddedildi.", "iyi")
            return redirect("/" if request.form.get("don") else url_for("belge", kimlik=kimlik))
        x = depo.getir(kimlik)
        sozlesme = depo.isler(x["sozlesme"]) or {}
        return render_template(
            "belge.html",
            x=x,
            b=x["b"],
            sozlesme=sozlesme,
            onceki=depo.yapilan(x["sozlesme"], kimlik),
            gecmis=depo.gecmis(kimlik),
            sayfalar=sayfa_sayisi(icerik(kimlik)),
            isler=[i for i in isler(depo, kurum()) if i.belge and i.belge["id"] == kimlik],
        )

    def icerik(kimlik: int) -> bytes:
        r = vt.db.execute("SELECT icerik FROM belge WHERE id = ?", (kimlik,)).fetchone()
        if r is None:
            raise KayitYok(kimlik)
        return r["icerik"]

    @lru_cache(maxsize=64)
    def resim(kimlik: int, sayfa: int, ozet: str) -> bytes:
        return sayfa_resmi(icerik(kimlik), sayfa)

    @app.get("/belge/<int:kimlik>/sayfa-<int:sayfa>.png")
    def sayfa(kimlik: int, sayfa: int) -> Response:
        r = vt.db.execute("SELECT ozet FROM belge WHERE id = ?", (kimlik,)).fetchone()
        if r is None:
            raise KayitYok(kimlik)
        return Response(resim(kimlik, sayfa, r["ozet"]), mimetype="image/png", headers={"Cache-Control": "no-cache"})

    @app.get("/belge/<int:kimlik>/asli.pdf")
    def pdf(kimlik: int) -> Response:
        return Response(icerik(kimlik), mimetype="application/pdf")

    @app.get("/sozlesmeler")
    def sozlesmeler() -> str:
        return render_template("sozlesmeler.html", sozlesmeler=depo.sozlesmeler())

    @app.route("/teklifler", methods=["GET", "POST"])
    def teklifler() -> Any:
        if request.method == "POST":
            if g.kullanici["rol"] != "yonetici":
                raise DepoHatasi("Teklifi yalnızca yönetici seçebilir")
            no = depo.teklif_sec(request.form.get("konu", ""), request.form.get("id", 0, int), g.kullanici["ad"])
            flash(f"Teklif seçildi, {no} numaralı sözleşme oluştu.", "iyi")
            return redirect(url_for("sozlesmeler"))
        return render_template("teklifler.html", teklifler=depo.teklifler())

    @app.post("/posta/<int:kimlik>/bitti")
    def posta_bitti(kimlik: int) -> Any:
        depo.posta_bitir(kimlik)
        flash("E-posta işi kapandı.", "iyi")
        return redirect("/")

    # --- Rapor ---

    @app.get("/rapor")
    def rapor() -> str:
        return render_template("rapor.html", r=depo.rapor())

    def onayli_satirlar() -> list[list[Any]]:
        return [
            [x["tarih"], x["no"], x["firma"], x["sozlesme"], i.poz, i.tanim, i.miktar, i.birim, i.fiyat, i.tutar]
            for x in depo.listele("onayli")
            if x["tur"] != "teklif"
            for i in x["b"].satirlar
        ]

    @app.get("/onayli.xlsx")
    def onayli_excel() -> Response:
        ust = ("Tarih", "Belge", "Firma", "Sözleşme", "Poz", "İş", "Miktar", "Birim", "Birim fiyat", "Tutar")
        return indir(excel(onayli_satirlar(), ust), "onayli-hakedisler.xlsx")

    # --- Yönetim ---

    @app.route("/yonetim", methods=["GET", "POST"])
    @yonetici_ister
    def yonetim() -> Any:
        if request.method == "POST":
            if ad := request.form.get("kurum", "").strip():
                vt.ayar_yaz("kurum", ad)
            if "anahtar" in request.form:
                vt.ayar_yaz("claude_anahtari", request.form["anahtar"].strip())
            if "baglanti" in request.form:
                vt.ayar_yaz("baglanti_anahtari", secrets.token_urlsafe(24))
            flash("Ayarlar kaydedildi.", "iyi")
            return redirect(url_for("yonetim"))
        kullanicilar = vt.db.execute("SELECT * FROM kullanici WHERE aktif = 1 ORDER BY ad").fetchall()
        return render_template(
            "yonetim.html",
            anahtar=vt.ayar("claude_anahtari"),
            kullanicilar=kullanicilar,
            baglanti=vt.ayar("baglanti_anahtari"),
            adres=request.host_url,
            ortamdan=bool(os.environ.get("ANTHROPIC_API_KEY")),
        )

    @app.get("/yedek.db")
    @yonetici_ister
    def yedek() -> Response:
        with tempfile.TemporaryDirectory() as t:
            vt.yedek(Path(t) / "yedek.db")
            return indir((Path(t) / "yedek.db").read_bytes(), "maliyet-yedek.db", "application/octet-stream")

    # --- API: ERP, Power Automate ya da n8n buraya bağlanır ---

    def yetkili() -> bool:
        beklenen = vt.ayar("baglanti_anahtari")
        gelen = request.headers.get("Authorization", "").removeprefix("Bearer ")
        return bool(beklenen) and secrets.compare_digest(gelen.encode(), beklenen.encode())

    @app.post("/api/belgeler")
    def api_belgeler() -> Any:
        if not yetkili():
            return {"hata": "Bağlantı anahtarı yanlış ya da açılmamış"}, 401
        sonuc = [x for d in request.files.getlist("dosya") for x in al(d.filename or "adsız.pdf", d.read(), "bağlantı")]
        for x in sonuc:
            if x.get("id"):
                b = depo.getir(x["id"])
                x |= {"no": b["no"], "sorunlar": [i.mesaj for i in b["sorunlar"]], "fazla": str(b["fazla"])}
        return sonuc, 422 if not sonuc or any("hata" in x for x in sonuc) else 201

    @app.get("/api/onayli")
    def api_onayli() -> Any:
        if not yetkili():
            return {"hata": "Bağlantı anahtarı yanlış ya da açılmamış"}, 401
        alan = ("tarih", "belge", "firma", "sozlesme", "poz", "is", "miktar", "birim", "birim_fiyat", "tutar")
        return [
            {a: d if isinstance(d, str) else str(d) for a, d in zip(alan, x, strict=True)} for x in onayli_satirlar()
        ]

    return app, vt
