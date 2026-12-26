"""Örnek sözleşme, hakediş, teklif ve e-postaları üretir: python ornek_uret.py

Belgelerin bir kısmına bilerek hata konur.
"""

from __future__ import annotations

import os
from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from maliyet.oku import excel

HEDEF = Path("ornekler")
# Türkçe karakter içeren herhangi bir TTF olur; PDF_FONT ile de verilebilir.
FONTLAR = [
    os.environ.get("PDF_FONT", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]
SOZLESME = [
    (
        "SZL-01",
        "Örnek Beton A.Ş.",
        "Kaba inşaat",
        [
            ("1.01", "C30 hazır beton", "m³", 4200, 2950),
            ("1.02", "Nervürlü demir", "ton", 480, 27500),
            ("1.03", "Kalıp işçiliği", "m²", 18000, 420),
        ],
    ),
    (
        "SZL-02",
        "Deneme Elektrik Ltd. Şti.",
        "Elektrik",
        [
            ("2.01", "Daire panosu montajı", "adet", 210, 4850),
            ("2.02", "Kablo çekimi", "metre", 36000, 64),
            ("2.03", "Aydınlatma armatürü", "adet", 1900, 780),
        ],
    ),
    (
        "SZL-03",
        "Numune Cephe A.Ş.",
        "Cephe",
        [("3.01", "Dış cephe mantolama", "m²", 9500, 690), ("3.02", "Cephe kaplaması", "m²", 3200, 2350)],
    ),
    (
        "SZL-04",
        "Hayali Tesisat Ltd. Şti.",
        "Mekanik",
        [("4.01", "Temiz su borusu", "metre", 14000, 118), ("4.02", "Kombi montajı", "adet", 210, 3200)],
    ),
]
IS = {poz: (tanim, birim, Decimal(fiyat)) for *_, isler in SOZLESME for poz, tanim, birim, _, fiyat in isler}
FIRMA = {no: firma for no, firma, *_ in SOZLESME}


def s(d: Decimal) -> str:
    return f"{d:,.2f}".translate(str.maketrans(",.", ".,"))


def ciz(
    yol: Path, baslik: str, ust: list[tuple[str, str]], satirlar: list[tuple], alt: list[tuple[str, str]], dip: str = ""
) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(yol), pagesize=A4, invariant=1)
    c.setFont("Belge", 17)
    c.drawString(45, 785, baslik)
    c.setFont("Belge", 10)
    y = 752
    for ad, deger in ust:
        c.drawString(45, y, f"{ad}: {deger}")
        y -= 17
    y -= 16
    sutun = (45, 85, 268, 372, 452, 550)  # poz, iş, birim solda; miktar, fiyat, tutar sağda
    for x, h in zip(sutun, ("Poz", "Yapılan iş", "Birim", "Miktar", "Birim fiyat", "Tutar"), strict=True):
        (c.drawString if x < 300 else c.drawRightString)(x, y, h)
    c.line(45, y - 6, 550, y - 6)
    for satir in satirlar:
        y -= 23
        for x, h in zip(sutun, satir, strict=True):
            (c.drawString if x < 300 else c.drawRightString)(x, y, h)
    c.line(45, y - 9, 550, y - 9)
    y -= 32
    for ad, deger in alt:
        c.drawString(330, y, f"{ad}: {deger}")
        y -= 18
    c.setFont("Belge", 9)
    c.drawString(45, y - 20, dip or "Örnek belgedir, gerçek bir firmaya ait değildir.")
    c.save()


def hakedis(yol: str, no: str, tarih: str, sozlesme: str, isler: list[tuple], ara_fark: int = 0) -> None:
    """isler: (poz, miktar[, birim fiyat]) ya da sözleşmede olmayan iş için (poz, miktar, fiyat, tanım, birim)."""
    satirlar, toplam = [], Decimal()
    for poz, miktar, *ek in isler:
        tanim, birim, fiyat = IS.get(poz, (None, None, None))
        fiyat = Decimal(ek[0]) if ek else fiyat
        tanim, birim = ek[1:3] if len(ek) == 3 else (tanim, birim)
        tutar = Decimal(miktar) * fiyat
        toplam += tutar
        satirlar.append((poz, tanim, birim, s(Decimal(miktar)), s(fiyat), s(tutar)))
    ara = toplam + ara_fark
    kdv = ara * Decimal("0.2")
    ciz(
        HEDEF / yol,
        "HAKEDİŞ RAPORU",
        [
            ("Hakediş No", no),
            ("Tarih", tarih),
            ("Firma", FIRMA[sozlesme]),
            ("Sözleşme No", sozlesme),
            ("Proje", "Örnek Vadi Konutları"),
        ],
        satirlar,
        [("Ara Toplam", s(ara)), ("KDV %20", s(kdv)), ("Genel Toplam", s(ara + kdv))],
    )


def teklif(yol: str, no: str, firma: str, fiyatlar: dict[str, int], kdv_dahil: bool = False) -> None:
    miktar = {
        "5.01": ("Bitkisel toprak serimi", "m³", 1200),
        "5.02": ("Rulo çim", "m²", 4500),
        "5.03": ("Otomatik sulama", "m²", 4500),
        "5.04": ("Yürüyüş yolu", "m²", 860),
    }
    satirlar, toplam = [], Decimal()
    for poz, f in fiyatlar.items():
        ad, birim, m = miktar[poz]
        toplam += m * f
        satirlar.append((poz, ad, birim, s(Decimal(m)), s(Decimal(f)), s(Decimal(m * f))))
    ciz(
        HEDEF / yol,
        "FİYAT TEKLİFİ",
        [("Teklif No", no), ("Tarih", "21.12.2026"), ("Firma", firma), ("Konu", "Peyzaj")],
        satirlar,
        [("Toplam", s(toplam))],
        "Fiyatlara KDV dahildir." if kdv_dahil else "Fiyatlara KDV dahil değildir.",
    )


def posta(yol: str, kimden: str, konu: str, metin: str, ekler: tuple[str, ...] = ()) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = kimden, "muhasebe@insaat.example", konu
    m["Date"] = "Mon, 28 Dec 2026 09:12:00 +0300"
    m.set_content(metin)
    for e in ekler:
        m.add_attachment((HEDEF / e).read_bytes(), maintype="application", subtype="pdf", filename=Path(e).name)
    m.set_boundary("ornek-sinir") if ekler else None
    (HEDEF / yol).write_bytes(m.as_bytes())


def main() -> None:
    pdfmetrics.registerFont(TTFont("Belge", next(f for f in FONTLAR if f and Path(f).exists())))
    HEDEF.mkdir(exist_ok=True)
    (HEDEF / "sozlesmeler.xlsx").write_bytes(
        excel([[no, firma, grup, *i] for no, firma, grup, isler in SOZLESME for i in isler])
    )
    # Ekim ve Kasım: onaylanmış geçmiş
    hakedis("gecmis/HK-101.pdf", "HK-101", "30.10.2026", "SZL-01", [("1.01", 1150), ("1.02", 130), ("1.03", 4800)])
    hakedis("gecmis/HK-102.pdf", "HK-102", "30.11.2026", "SZL-01", [("1.01", 1240), ("1.02", 142), ("1.03", 5100)])
    hakedis("gecmis/HK-201.pdf", "HK-201", "30.11.2026", "SZL-02", [("2.01", 60), ("2.02", 11500), ("2.03", 420)])
    hakedis("gecmis/HK-301.pdf", "HK-301", "30.10.2026", "SZL-03", [("3.01", 4100), ("3.02", 700)])
    hakedis("gecmis/HK-302.pdf", "HK-302", "30.11.2026", "SZL-03", [("3.01", 3900), ("3.02", 850)])
    hakedis("gecmis/HK-401.pdf", "HK-401", "30.11.2026", "SZL-04", [("4.01", 5200), ("4.02", 48)])
    # Aralık: bugün gelen belgeler
    aralik = [("1.01", 860), ("1.02", 96), ("1.03", 3900)]
    hakedis("HK-103.pdf", "HK-103", "25.12.2026", "SZL-01", [("1.01", 860, 3150), *aralik[1:]])
    hakedis("duzeltilmis/HK-103-duzeltilmis.pdf", "HK-103", "28.12.2026", "SZL-01", aralik)
    hakedis("HK-202.pdf", "HK-202", "25.12.2026", "SZL-02", [("2.01", 55), ("2.02", 9200), ("2.03", 510)], 90_000)
    hakedis("HK-303.pdf", "HK-303", "26.12.2026", "SZL-03", [("3.01", 1900), ("3.02", 640)])
    hakedis(
        "HK-402.pdf",
        "HK-402",
        "26.12.2026",
        "SZL-04",
        [("4.01", 3600), ("4.02", 52), ("4.09", 120, 950, "Hafta sonu mesaisi", "saat")],
    )
    hakedis("ek/HK-302.pdf", "HK-302", "28.12.2026", "SZL-03", [("3.01", 3900), ("3.02", 850)])
    hakedis("HK-203.pdf", "HK-203", "27.12.2026", "SZL-02", [("2.02", 2400), ("2.03", 130)])
    teklif("TK-Yesil.pdf", "YP-2041", "Yeşil Peyzaj Ltd. Şti.", {"5.01": 610, "5.02": 145, "5.03": 210, "5.04": 980})
    teklif("TK-Bahce.pdf", "BM-77", "Bahçe Mimarlık A.Ş.", {"5.01": 640, "5.02": 150, "5.03": 205, "5.04": 1040}, True)
    teklif("TK-Cimen.pdf", "CP-512", "Çimen Peyzaj Ltd. Şti.", {"5.01": 580, "5.02": 138, "5.04": 940})
    posta(
        "cephe-hakedis.eml",
        "Numune Cephe A.Ş. <muhasebe@cephe.example>",
        "Kasım hakedişi",
        "Merhaba,\n\nKasım ayı hakedişimiz ektedir. İyi çalışmalar.\n",
        ("ek/HK-302.pdf",),
    )
    posta(
        "elektrik-odeme.eml",
        "Deneme Elektrik Ltd. Şti. <info@elektrik.example>",
        "Ödeme durumu",
        "Merhaba,\n\nHakedişlerimizin ödemesi ne durumda? Bilgi verebilir misiniz?\n",
    )
    print("Örnekler yazıldı")


if __name__ == "__main__":
    main()
