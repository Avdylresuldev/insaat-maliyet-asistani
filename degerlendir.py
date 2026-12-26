"""Kontrolleri ölçer: doğru hakedişe bilerek hata konur, kaçı yakalanıyor ve fazla para doğru hesaplanıyor mu?

python degerlendir.py
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal as D

from maliyet.kontrol import Belge, Is, Satir, kontrol

ADET = 500


def dogru(r: random.Random) -> tuple[Belge, dict[str, Is], dict[str, D]]:
    sozlesme, onceki, satirlar = {}, {}, []
    for i in range(1, r.randrange(3, 9)):
        k = Is(f"1.{i:02d}", f"İş {i}", "adet", D(r.randrange(200, 5000)), D(r.randrange(50, 30000)))
        sozlesme[k.poz] = k
        onceki[k.poz] = D(int(k.miktar * D(r.uniform(0, 0.6))))
        miktar = D(max(1, int((k.miktar - onceki[k.poz]) * D(r.uniform(0.1, 1)))))
        satirlar.append(Satir(k.poz, k.tanim, k.birim, miktar, k.fiyat, miktar * k.fiyat))
    ara = sum((x.tutar or D() for x in satirlar), D())
    b = Belge("hakedis", "HK-1", "2026-12-28", "Firma", "SZL-1", "", satirlar, ara, ara / 5, ara * D("1.2"))
    return b, sozlesme, onceki


def satir_boz(b: Belge, r: random.Random, **degisen: Callable[[Satir], object]) -> tuple[Belge, Satir, Satir]:
    """Rastgele bir satırı değiştirir, toplamları yeniden hesaplar: hata yalnızca o satırda kalır."""
    i = r.randrange(len(b.satirlar))
    eski = b.satirlar[i]
    yeni = replace(eski, **{a: f(eski) for a, f in degisen.items()})
    if "tutar" not in degisen:
        yeni = replace(yeni, tutar=yeni.miktar * yeni.fiyat)
    satirlar = [*b.satirlar[:i], yeni, *b.satirlar[i + 1 :]]
    ara = sum((x.tutar or D() for x in satirlar), D())
    return replace(b, satirlar=satirlar, ara_toplam=ara, kdv=ara / 5, genel_toplam=ara * D("1.2")), eski, yeni


def olc() -> None:
    r = random.Random(3)
    ornekler = [dogru(r) for _ in range(ADET)]
    print(f"{'doğru hakedişte boş alarm':<34}{sum(bool(kontrol(*o)) for o in ornekler):>4}/{ADET}")
    hatalar = {
        "birim fiyat yüksek": ("fiyat", {"fiyat": lambda x: x.fiyat + r.randrange(1, 500)}),
        "sözleşmede olmayan iş": ("yok", {"poz": lambda x: "9.99"}),
        "satır çarpımı yanlış": ("tutar", {"tutar": lambda x: x.tutar + r.randrange(2, 5000)}),
        "bir liradan az yanlış çarpım": ("tutar", {"tutar": lambda x: x.tutar + D("0.9")}),
    }
    for ad, (kod, degisen) in hatalar.items():
        bulunan = para = 0
        for b, sozlesme, onceki in ornekler:
            bozuk, eski, yeni = satir_boz(b, r, **degisen)
            sorunlar = kontrol(bozuk, sozlesme, onceki)
            bulunan += any(s.kod == kod for s in sorunlar)
            para += sum(s.fazla for s in sorunlar) == (yeni.tutar if kod == "yok" else yeni.tutar - eski.tutar)
        print(f"{ad:<34}{bulunan:>4}/{ADET}   fazla para doğru: {para}/{ADET}")
    bulunan = sum(any(s.kod == "miktar" for s in kontrol(b, z, {p: z[p].miktar for p in z})) for b, z, _ in ornekler)
    print(f"{'sözleşme miktarı aşılmış':<34}{bulunan:>4}/{ADET}")
    bulunan = sum(
        any(s.kod == "toplam" for s in kontrol(replace(b, ara_toplam=b.ara_toplam + 500), z, o)) for b, z, o in ornekler
    )
    print(f"{'toplam yanlış':<34}{bulunan:>4}/{ADET}")


if __name__ == "__main__":
    olc()
