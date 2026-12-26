"""Bulunan sorunu yapılacak işe ve hazır mesaja çevirir. Metinler sabittir, model yazmaz."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from .depo import Depo
from .kontrol import s, tl

TUR = {"hakedis": "Hakediş", "fatura": "Fatura", "teklif": "Teklif", "bilinmiyor": "Belge"}
UYARI = Decimal("0.9")  # bütçenin yüzde doksanı dolunca haber verilir

# kod: (başlık, listede yazan kısa iş, neden önemli, adımlar)
METIN: dict[str, tuple[str, str, str, list[str]]] = {
    "okunamadi": (
        "Belge okunamadı",
        "Firmadan düzgün PDF iste",
        "Program tahmin etmez, okuyamadığını sana söyler.",
        [
            "Belgeyi aç, türüne ve tablosuna bak.",
            "Firmadan asıl PDF'i iste.",
            "Farklı düzenler için Yönetim sayfasından Claude anahtarı girilebilir.",
        ],
    ),
    "sozlesme": (
        "Sözleşmesi bulunamadı",
        "Sözleşmeyi yükle",
        "Karşılaştırılacak fiyat olmadan ödeme yapılmamalı.",
        ["Belgedeki sözleşme numarasını kontrol et.", "Sözleşme Excel'ini ana sayfadaki kutuya bırak."],
    ),
    "tekrar": (
        "Aynı hakediş ikinci kez gelmiş",
        "Reddet",
        "Onaylanırsa aynı iş için iki kez ödeme yapılır.",
        ["İlk onaylanan belgeyle karşılaştır.", "Bu belgeyi reddet.", "Firmaya kayıtlarını düzeltmesini yaz."],
    ),
    "fiyat": (
        "Birim fiyat sözleşmeden yüksek",
        "Firmaya düzelttir",
        "Sözleşmede fiyat farkı onayı yoksa sözleşme fiyatı ödenir.",
        [
            "Hazır mesajı firmaya gönder.",
            "Düzeltilmiş PDF gelince ana sayfadaki kutuya bırak.",
            "Fiyat farkını kabul ettiysen nedenini yazıp onayla.",
        ],
    ),
    "yok": (
        "Sözleşmede olmayan iş istenmiş",
        "Ek iş onayı var mı, bak",
        "Yazılı onayı olmayan ek iş ödenirse bütçe habersiz büyür.",
        [
            "Şantiye şefine bu işin yapılıp yapılmadığını sor.",
            "Yazılı ek iş onayını iste.",
            "Onay varsa nedenini yazıp onayla, yoksa firmaya geri gönder.",
        ],
    ),
    "miktar": (
        "Yapılan iş sözleşme miktarını geçti",
        "Metrajı ölçtür",
        "Ya sözleşme miktarı yetmemiştir ya da aynı alan iki kez yazılmıştır.",
        [
            "Şantiyede yerinde ölçüm iste.",
            "Önceki hakedişlerle karşılaştır.",
            "Fazlası gerçekse ek sözleşme yap, değilse düzelttir.",
        ],
    ),
    "tutar": (
        "Satır tutarı yanlış hesaplanmış",
        "Firmaya düzelttir",
        "Miktar ile fiyatın çarpımı yazılan tutarı vermiyor.",
        ["Hazır mesajı firmaya gönder.", "Düzeltilmiş PDF gelince kutuya bırak."],
    ),
    "toplam": (
        "Toplam yanlış hesaplanmış",
        "Firmaya düzelttir",
        "Satırlar toplanınca yazılan toplam çıkmıyor.",
        ["Hazır mesajı firmaya gönder.", "Düzeltilmiş PDF gelince kutuya bırak."],
    ),
}
# E-postadaki isteğin türü: (aranan kelimeler, başlık, adımlar)
ISTEK = [
    (
        r"süre uzat|ek süre|termin",
        "Firma ek süre istiyor",
        ["Gecikmenin nedenini şantiye şefine sor.", "Sözleşmedeki gecikme maddesine bak.", "Kararı yazılı bildir."],
    ),
    (
        r"fiyat farkı|zam|artış",
        "Firma fiyat farkı istiyor",
        [
            "Sözleşmede fiyat farkı maddesi var mı, bak.",
            "Kararı yazılı bildir. Yazılı onay yoksa program eski fiyatı arar.",
        ],
    ),
    (
        r"ödeme|tahsil|vade",
        "Firma ödemesini soruyor",
        ["Aşağıdaki hazır cevabı kontrol et.", "Firmaya gönder ve işi kapat."],
    ),
    (r"", "Cevap bekleyen e-posta", ["E-postayı oku.", "Cevabını yaz ve işi kapat."]),
]


@dataclass(frozen=True)
class Gorev:
    sira: tuple[int, int]
    konu: str
    baslik: str
    yap: str
    neden: str
    adimlar: list[str]
    belge: dict[str, Any] | None = None
    sorun: Any = None
    posta: dict[str, Any] | None = None
    kime: str = ""
    mesaj: str = ""
    git: tuple[str, dict[str, Any], str] | None = None  # sayfa, değerleri, düğmede yazan
    onaylanacak: list[dict[str, Any]] = field(default_factory=list)

    @property
    def mailto(self) -> str:
        return f"mailto:?subject={quote(self.konu)}&body={quote(self.mesaj)}"


def _mesaj(x: dict[str, Any], kurum: str) -> str:
    satir = "\n".join(f"- {i.mesaj}." for i in x["sorunlar"])
    if x["sorunlar"][0].kod == "tekrar":
        return (
            f"Merhaba,\n\n{x['no']} numaralı hakedişi daha önce onayladık, belge bize ikinci kez ulaştı. "
            f"İkinci belge için ödeme yapılmayacak. Kayıtlarınızı kontrol eder misiniz?\n\n{kurum}"
        )
    return (
        f"Merhaba,\n\n{x['no']} numaralı {TUR[x['tur']].lower()} sözleşmeyle uyuşmuyor:\n{satir}\n\n"
        f"Düzeltilmiş belgeyi gönderdiğinizde işleme alacağız.\n\n{kurum}"
    )


def _posta_isi(p: dict[str, Any], depo: Depo, kurum: str) -> Gorev:
    metin = f"{p['konu']} {p['metin']}".replace("İ", "i").replace("I", "ı").lower()
    desen, baslik, adimlar = next(i for i in ISTEK if re.search(i[0], metin))
    mesaj = f"Merhaba,\n\nE-postanızı aldık. Değerlendirip size yazılı olarak döneceğiz.\n\n{kurum}"
    if "ödeme" in desen:
        firma = p["kimden"]
        satir = []
        for x in depo.listele():
            if x["firma"] and x["firma"] in f"{firma} {p['metin']}" and x["tur"] != "teklif":
                durum = {"onayli": "onaylandı", "red": "reddedildi"}.get(x["durum"]) or (
                    f"düzeltme bekliyor: {x['sorunlar'][0].mesaj}" if x["sorunlar"] else "onay sırasında"
                )
                satir.append(f"- {x['no']}: {durum}.")
        mesaj = ("Merhaba,\n\nHakedişlerinizin durumu:\n" + "\n".join(satir) + f"\n\n{kurum}") if satir else mesaj
    return Gorev(
        (8, p["id"]),
        p["kimden"],
        baslik,
        adimlar[0],
        f"Konu: {p['konu']}",
        adimlar,
        posta=p,
        kime=p["kimden"],
        mesaj=mesaj,
    )


def isler(depo: Depo, kurum: str) -> list[Gorev]:
    sonuc, uygun = [], []
    for x in depo.listele("bekliyor"):
        if x["tur"] == "teklif":
            continue
        if not x["sorunlar"]:
            uygun.append(x)
            continue
        sorun = x["sorunlar"][0]
        baslik, yap, neden, adimlar = METIN[sorun.kod]
        fazla = f" Fazla istenen: {tl(x['fazla'])}, KDV hariç." if x["fazla"] else ""
        diger = "".join(f" Ayrıca: {i.mesaj}." for i in x["sorunlar"][1:])
        sonuc.append(
            Gorev(
                (0 if sorun.kod == "tekrar" else 1, -int(x["fazla"])),
                f"{x['firma'] or x['ad']}, {x['no']}",
                baslik,
                yap,
                f"{sorun.mesaj}.{fazla}{diger} {neden}",
                adimlar,
                x,
                sorun,
                kime=x["firma"],
                mesaj=_mesaj(x, kurum) if x["firma"] and sorun.kod not in ("okunamadi", "sozlesme") else "",
                git=("belge", {"kimlik": x["id"]}, "Belgeyi aç"),
            )
        )
    for konu, t in depo.teklifler().items():
        if len(t["belgeler"]) > 1:
            eksik = sum(bool(e) for e in t["eksik"].values())
            sonuc.append(
                Gorev(
                    (6, 0),
                    konu,
                    f"{len(t['belgeler'])} teklif karşılaştırılmayı bekliyor",
                    "Karşılaştır ve seç",
                    "Program fiyatları KDV'siz yapıp yan yana dizdi."
                    + (f" {eksik} teklifte eksik iş var, toplamı bu yüzden düşük görünüyor." if eksik else ""),
                    ["Tabloda eksik işi olan teklifi tamamlat.", "Uygun olanı seç, sözleşmesi oluşsun."],
                    git=("teklifler", {}, "Teklifleri aç"),
                )
            )
    sonuc += [_posta_isi(p, depo, kurum) for p in depo.postalar()]
    if uygun:
        toplam = sum((x["b"].tutar for x in uygun), Decimal())
        sonuc.append(
            Gorev(
                (9, 0),
                "Uygun belgeler",
                f"{len(uygun)} belge onayını bekliyor",
                "Bak ve onayla",
                f"Fiyat, miktar ve toplamlar sözleşmeyle uyuşuyor. Toplam {tl(toplam)}, KDV hariç.",
                ["Belgeyi aç, işin yapıldığını şantiyeye sor.", "Onayla. Program ödeme yapmaz, yalnızca kaydeder."],
                onaylanacak=uygun,
            )
        )
    for g in depo.rapor()["gruplar"]:
        dolu = g["odenen"] + g["bekleyen"]
        if g["plan"] and dolu > g["plan"] * UYARI:
            sonuc.append(
                Gorev(
                    (7, 0),
                    g["ad"],
                    "Bütçenin sonuna yaklaşıldı",
                    "Kalan işi hesapla",
                    f"{tl(g['plan'])} bütçenin yüzde {s(round(100 * dolu / g['plan']))} kadarı kullanıldı ya da "
                    "istendi.",
                    ["Kalan işin ne kadar tutacağını şantiyeye sor.", "Yetmeyecekse ek bütçe onayı al."],
                    git=("rapor", {}, "Raporu aç"),
                )
            )
    return sorted(sonuc, key=lambda i: i.sira)
