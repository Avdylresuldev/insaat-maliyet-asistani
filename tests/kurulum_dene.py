"""Çalışan programı dışarıdan dener: kurar, sözleşme ve hakediş yükler, fazla istenen parayı bulur.

python tests/kurulum_dene.py             ilk kurulum
python tests/kurulum_dene.py --tekrar    yeniden başlatınca kayıtlar duruyor mu?

GitHub Actions bunu temiz Windows, Mac ve Linux makinelerinde çalıştırır. Ek kütüphane istemez.
"""

import http.cookiejar
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ADRES = "http://127.0.0.1:5006"
ORNEKLER = Path(__file__).parent.parent / "ornekler"
HESAP = {"ad": "deneme", "parola": "yalnizca-deneme-icin"}
acici = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def iste(yol: str, form: dict | None = None) -> str:
    veri = None if form is None else urllib.parse.urlencode(form).encode()
    with acici.open(ADRES + yol, veri, timeout=60) as y:
        return y.read().decode("utf-8", errors="replace")


def yukle(*yollar: Path) -> str:
    sinir, govde = "yalnizca-deneme-siniri", b""
    for y in yollar:
        govde += (
            f'--{sinir}\r\nContent-Disposition: form-data; name="dosya"; filename="{y.name}"\r\n\r\n'.encode()
            + y.read_bytes()
            + b"\r\n"
        )
    istek = urllib.request.Request(
        ADRES + "/yukle",
        govde + f"--{sinir}--\r\n".encode(),
        {"Content-Type": f"multipart/form-data; boundary={sinir}"},
    )
    with acici.open(istek, timeout=120) as y:
        return y.read().decode("utf-8", errors="replace")


def bekle(saniye: int = 240) -> None:
    son = time.monotonic() + saniye
    while time.monotonic() < son:
        try:
            iste("/saglik")
            return
        except OSError:
            time.sleep(1)
    sys.exit("Program açılmadı")


if __name__ == "__main__":
    bekle()
    if "--tekrar" in sys.argv:
        iste("/giris", HESAP)
        assert "Reddedildi" in iste("/belge/1"), "kayıtlar kaybolmuş"
        sys.exit(print("Yeniden başlatınca kayıtlar duruyor"))
    iste("/kurulum", {**HESAP, "parola2": HESAP["parola"], "kurum": "Deneme İnşaat", "kod": os.environ["KURULUM_KODU"]})
    assert "4 sözleşme alındı" in yukle(ORNEKLER / "sozlesmeler.xlsx"), "sözleşme yüklenemedi"
    assert "172.000 TL" in yukle(ORNEKLER / "HK-103.pdf"), "fazla istenen para bulunamadı"
    with acici.open(ADRES + "/belge/1/sayfa-0.png", timeout=60) as y:
        assert y.read(4) == b"\x89PNG", "belge resmi açılmadı"
    iste("/belge/1", {"karar": "reddet", "neden": "Fiyat yanlış"})
    print("Kuruldu, hakedişteki 172.000 TL fazlayı buldu, belge reddedildi")
