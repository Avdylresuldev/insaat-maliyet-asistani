"""Hakedişi ya da faturayı sözleşmeyle karşılaştırır. Dil modeli hesap yapmaz: bütün sayılar burada kontrol edilir."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

KDV_CARPANI = Decimal("1.2")  # yüzde 20
PAY = Decimal("1.00")  # kuruş yuvarlamaları yüzünden bir liraya kadar fark sorun sayılmaz


def sayi(ham: str | None) -> Decimal | None:
    """'1.250.000,50 TL' → 1250000.50. Okunamıyorsa None."""
    if ham is None:
        return None
    s = re.sub(r"[^\d.,-]", "", str(ham))
    s = s.replace(".", "").replace(",", ".") if "," in s else re.sub(r"\.(?=\d{3}(\D|$))", "", s)
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def tarih(ham: str | None) -> str:
    for bicim in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime((ham or "").strip(), bicim).date().isoformat()
        except ValueError:
            continue
    return ""


def s(d: Decimal | float | None) -> str:
    """Türkçe sayı: 1.250.000 ya da 12,5"""
    if d is None:
        return "yok"
    return f"{d:,.2f}".removesuffix(".00").translate(str.maketrans(",.", ".,"))


def tl(d: Decimal | float) -> str:
    return f"{round(d):,} TL".replace(",", ".")


@dataclass(frozen=True)
class Satir:
    poz: str
    tanim: str
    birim: str
    miktar: Decimal | None
    fiyat: Decimal | None
    tutar: Decimal | None


@dataclass(frozen=True)
class Belge:
    tur: str  # hakedis, fatura, teklif, bilinmiyor
    no: str
    tarih: str
    firma: str
    sozlesme: str = ""
    konu: str = ""
    satirlar: list[Satir] = field(default_factory=list)
    ara_toplam: Decimal | None = None
    kdv: Decimal | None = None
    genel_toplam: Decimal | None = None
    kdv_dahil: bool = False  # tekliflerde satır fiyatları KDV'li yazılmış olabilir

    @property
    def tutar(self) -> Decimal:
        """KDV'siz toplam: yazıyorsa ara toplam, yoksa satırların toplamı."""
        return self.ara_toplam if self.ara_toplam is not None else sum((x.tutar or 0 for x in self.satirlar), Decimal())


@dataclass(frozen=True)
class Is:
    """Sözleşmedeki bir iş kalemi."""

    poz: str
    tanim: str
    birim: str
    miktar: Decimal
    fiyat: Decimal


@dataclass(frozen=True)
class Sorun:
    kod: str
    mesaj: str
    alan: str  # PDF'te işaretlenecek yer: "fiyat:1.01", "ara_toplam" gibi
    fazla: Decimal = Decimal()  # bu sorun yüzünden fazla istenen para, KDV'siz
    dogru: str = ""  # sözleşmede ya da hesapta çıkan doğru değer


def kontrol(b: Belge, sozlesme: dict[str, Is] | None, onceki: dict[str, Decimal]) -> list[Sorun]:
    """onceki: daha önce onaylanan belgelerde her pozdan ne kadar yapıldığı."""
    sonuc: list[Sorun] = []
    if b.tur == "bilinmiyor" or not b.no or not b.satirlar:
        return [Sorun("okunamadi", "Belgenin türü, numarası ya da iş kalemleri okunamadı", "")]
    if sozlesme is None:
        return [Sorun("sozlesme", f"{b.sozlesme or 'Yazılmamış'} numaralı sözleşme kayıtlı değil", "sozlesme")]
    for x in b.satirlar:
        if x.miktar is None or x.fiyat is None or x.tutar is None:
            sonuc.append(Sorun("okunamadi", f"{x.poz} satırındaki sayılar okunamadı", f"tanim:{x.poz}"))
            continue
        if abs(x.miktar * x.fiyat - x.tutar) > PAY:
            dogru = x.miktar * x.fiyat
            sonuc.append(
                Sorun(
                    "tutar",
                    f"{x.tanim} tutarı {s(x.tutar)} TL yazılmış, {s(x.miktar)} × {s(x.fiyat)} = {s(dogru)} TL eder",
                    f"tutar:{x.poz}",
                    max(Decimal(), x.tutar - dogru),
                    s(dogru),
                )
            )
        k = sozlesme.get(x.poz)
        if k is None:
            sonuc.append(Sorun("yok", f"{x.tanim} sözleşmede yok, {tl(x.tutar)} istenmiş", f"tanim:{x.poz}", x.tutar))
            continue
        if x.fiyat > k.fiyat:
            sonuc.append(
                Sorun(
                    "fiyat",
                    f"{k.tanim} birim fiyatı {s(x.fiyat)} TL yazılmış, sözleşmede {s(k.fiyat)} TL",
                    f"fiyat:{x.poz}",
                    (x.fiyat - k.fiyat) * x.miktar,
                    s(k.fiyat),
                )
            )
        toplam = onceki.get(x.poz, Decimal()) + x.miktar
        if toplam > k.miktar:
            fark = min(toplam - k.miktar, x.miktar)
            sonuc.append(
                Sorun(
                    "miktar",
                    f"{k.tanim} toplamı {s(toplam)} {k.birim} oldu, sözleşmede {s(k.miktar)} {k.birim}",
                    f"miktar:{x.poz}",
                    fark * min(x.fiyat, k.fiyat),
                    f"{s(k.miktar)} {k.birim}",
                )
            )
    satirlar = sum((x.tutar or 0 for x in b.satirlar), Decimal())
    if b.ara_toplam is not None and abs(b.ara_toplam - satirlar) > PAY:
        sonuc.append(
            Sorun(
                "toplam",
                f"Ara toplam {s(b.ara_toplam)} TL yazılmış, satırlar {s(satirlar)} TL ediyor",
                "ara_toplam",
                max(Decimal(), b.ara_toplam - satirlar),
                s(satirlar),
            )
        )
    if None not in (b.ara_toplam, b.kdv, b.genel_toplam) and abs(b.ara_toplam + b.kdv - b.genel_toplam) > PAY:
        dogru = b.ara_toplam + b.kdv
        sonuc.append(
            Sorun(
                "toplam",
                f"Genel toplam {s(b.genel_toplam)} TL yazılmış, KDV eklenince {s(dogru)} TL eder",
                "genel_toplam",
                max(Decimal(), b.genel_toplam - dogru),
                s(dogru),
            )
        )
    return sorted(sonuc, key=lambda i: SIRA.index(i.kod))


SIRA = ("okunamadi", "sozlesme", "tekrar", "fiyat", "yok", "miktar", "tutar", "toplam")


def karsilastir(teklifler: list[Belge]) -> dict:
    """Teklifleri aynı tabana getirir: KDV'li fiyatlar KDV'siz yapılır, eksik kalem işaretlenir."""
    pozlar: dict[str, Satir] = {}
    for t in teklifler:
        for x in t.satirlar:
            pozlar.setdefault(x.poz, x)
    satirlar, toplam, eksik = [], {i: Decimal() for i in range(len(teklifler))}, {i: [] for i in range(len(teklifler))}
    for poz, ornek in sorted(pozlar.items()):
        fiyatlar: list[Decimal | None] = []
        for i, t in enumerate(teklifler):
            x = next((x for x in t.satirlar if x.poz == poz and x.fiyat is not None), None)
            fiyat = None
            if x is not None:
                fiyat = (x.fiyat / KDV_CARPANI if t.kdv_dahil else x.fiyat).quantize(Decimal("0.01"))
            fiyatlar.append(fiyat)
            if fiyat is None:
                eksik[i].append(ornek.tanim)
            else:
                toplam[i] += fiyat * (ornek.miktar or 0)
        satirlar.append({"satir": ornek, "fiyatlar": fiyatlar, "en_iyi": min((f for f in fiyatlar if f), default=None)})
    tam = [i for i in toplam if not eksik[i]]
    return {
        "satirlar": satirlar,
        "toplam": toplam,
        "eksik": eksik,
        "oneri": min(tam, key=lambda i: toplam[i]) if tam else None,
    }
