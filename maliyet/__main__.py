"""python -m maliyet          kendi verinle kur ve çalıştır
python -m maliyet --demo   girişsiz, örnek veriyle dene
"""

from maliyet.calistir import baslat
from maliyet.web import uygulama

if __name__ == "__main__":
    baslat("Maliyet Asistanı", 5006, uygulama)
