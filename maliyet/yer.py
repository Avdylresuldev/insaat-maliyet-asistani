"""Yanlış değerin PDF'te nerede yazdığını bulur ve sayfayı resme çevirir.

Yer, sayfanın 0 ile 1 arasında oranı olarak saklanır; resim hangi boyda olursa olsun işaret doğru yere düşer.
"""

from __future__ import annotations

import io
import re
import threading
from typing import Any

import pypdfium2 as pdfium

from .oku import HamBelge
from .vt import KayitYok

KILIT = threading.Lock()  # PDFium aynı anda iki iş parçacığından çağrılamaz


def _bul(belge: pdfium.PdfDocument, aranan: str, satirda: str) -> dict[str, float] | None:
    """`aranan` yazısını, satırında `satirda` da geçen yerde bulur. Aynı sayı belgede birkaç kez geçebilir."""
    for no in range(len(belge)):
        sayfa = belge[no]
        en, boy = sayfa.get_size()
        metin = sayfa.get_textpage()
        arama = metin.search(aranan, match_case=True)
        while bulunan := arama.get_next():
            kutular = [metin.get_rect(i) for i in range(metin.count_rects(*bulunan))]
            if not kutular:
                continue
            sol, alt = min(k[0] for k in kutular), min(k[1] for k in kutular)
            sag, ust = max(k[2] for k in kutular), max(k[3] for k in kutular)
            if re.search(satirda, metin.get_text_bounded(0, alt - 1, en, ust + 1)):
                return {
                    "sayfa": no,
                    "x": sol / en,
                    "y": 1 - ust / boy,
                    "en": (sag - sol) / en,
                    "boy": (ust - alt) / boy,
                    "oran": boy / en,
                }
    return None


def yerleri_bul(icerik: bytes, ham: HamBelge) -> dict[str, dict[str, Any]]:
    """'fiyat:1.01' gibi alan adı → yer. Bulunamayan alan sözlükte yer almaz."""
    aranan = [
        ("ara_toplam", ham.ara_toplam, r"Ara"),
        ("genel_toplam", ham.genel_toplam, r"Genel|Ödenecek"),
        ("sozlesme", ham.sozlesme, r"Sözleşme"),
        ("no", ham.no, r"No"),
    ]
    for x in ham.satirlar:
        satirda = rf"(^|\s){re.escape(x.poz or '')}\s"
        aranan += [
            (f"{ad}:{x.poz}", d, satirda)
            for ad, d in (("fiyat", x.birim_fiyat), ("miktar", x.miktar), ("tutar", x.tutar), ("tanim", x.tanim))
        ]
    with KILIT:
        belge = pdfium.PdfDocument(icerik)
        try:
            return {ad: yer for ad, d, satirda in aranan if d and (yer := _bul(belge, d.strip(), satirda))}
        finally:
            belge.close()


def sayfa_resmi(icerik: bytes, sayfa: int = 0) -> bytes:
    with KILIT:
        belge = pdfium.PdfDocument(icerik)
        try:
            if not 0 <= sayfa < len(belge):
                raise KayitYok(sayfa)
            resim = belge[sayfa].render(scale=2.2).to_pil()
        finally:
            belge.close()
    cikti = io.BytesIO()
    resim.convert("L").save(cikti, "PNG")
    return cikti.getvalue()


def sayfa_sayisi(icerik: bytes) -> int:
    with KILIT:
        belge = pdfium.PdfDocument(icerik)
        try:
            return len(belge)
        finally:
            belge.close()
