"""Sözleşmeler, belgeler, e-postalar, kararlar ve maliyet raporu."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

from .kontrol import SIRA, Belge, Is, Sorun, karsilastir, kontrol
from .oku import HamBelge, Okuyucu, Posta, pdf_metni
from .vt import KayitYok, Vt
from .yer import yerleri_bul

SEMA = """
CREATE TABLE IF NOT EXISTS sozlesme (no TEXT PRIMARY KEY, firma TEXT);
CREATE TABLE IF NOT EXISTS is_kalemi (
  sozlesme TEXT REFERENCES sozlesme(no), poz TEXT, tanim TEXT, birim TEXT, miktar TEXT, fiyat TEXT, grup TEXT,
  PRIMARY KEY (sozlesme, poz));
CREATE TABLE IF NOT EXISTS posta (
  id INTEGER PRIMARY KEY, kimden TEXT, konu TEXT, metin TEXT, zaman TEXT, durum TEXT DEFAULT 'acik');
CREATE TABLE IF NOT EXISTS belge (
  id INTEGER PRIMARY KEY, ad TEXT, ozet TEXT UNIQUE, icerik BLOB, ham TEXT, yerler TEXT, tur TEXT, no TEXT, firma TEXT,
  sozlesme TEXT, tarih TEXT, durum TEXT DEFAULT 'bekliyor', karar TEXT DEFAULT '', onlenen TEXT DEFAULT '0',
  posta_id INTEGER REFERENCES posta(id));
CREATE TABLE IF NOT EXISTS gecmis (id INTEGER PRIMARY KEY, belge_id INTEGER, zaman TEXT, kim TEXT, olay TEXT);
"""


class DepoHatasi(ValueError):
    pass


class Depo:
    def __init__(self, vt: Vt):
        self.vt = vt
        vt.db.executescript(SEMA)

    # --- Sözleşmeler ---

    def sozlesme_ekle(self, satirlar: list[tuple[str, str, str, Is]]) -> int:
        with self.vt.db as db:
            for no, firma, grup, i in satirlar:
                db.execute(
                    "INSERT INTO sozlesme VALUES (?,?) ON CONFLICT DO UPDATE SET firma = excluded.firma", (no, firma)
                )
                db.execute(
                    "INSERT OR REPLACE INTO is_kalemi VALUES (?,?,?,?,?,?,?)",
                    (no, i.poz, i.tanim, i.birim, str(i.miktar), str(i.fiyat), grup),
                )
        return len({no for no, *_ in satirlar})

    def isler(self, sozlesme: str) -> dict[str, Is] | None:
        satirlar = self.vt.db.execute("SELECT * FROM is_kalemi WHERE sozlesme = ? ORDER BY poz", (sozlesme,)).fetchall()
        return {
            r["poz"]: Is(r["poz"], r["tanim"], r["birim"], Decimal(r["miktar"]), Decimal(r["fiyat"])) for r in satirlar
        } or None

    def yapilan(self, sozlesme: str, haric: int = 0) -> dict[str, Decimal]:
        """Onaylı belgelerde her pozdan ne kadar yapıldığı."""
        toplam: dict[str, Decimal] = defaultdict(Decimal)
        for b in self._belgeler("durum = 'onayli' AND sozlesme = ? AND id != ?", (sozlesme, haric)):
            for x in b["b"].satirlar:
                toplam[x.poz] += x.miktar or 0
        return toplam

    def sozlesmeler(self) -> list[dict[str, Any]]:
        sonuc = []
        for r in self.vt.db.execute("SELECT * FROM sozlesme ORDER BY no").fetchall():
            isler, yapilan = self.isler(r["no"]) or {}, self.yapilan(r["no"])
            sonuc.append(
                {
                    "no": r["no"],
                    "firma": r["firma"],
                    "isler": [(i, yapilan.get(i.poz, Decimal())) for i in isler.values()],
                    "tutar": sum((i.miktar * i.fiyat for i in isler.values()), Decimal()),
                    "odenen": sum((yapilan.get(i.poz, 0) * i.fiyat for i in isler.values()), Decimal()),
                }
            )
        return sonuc

    # --- Belgeler ---

    def ekle(self, ad: str, icerik: bytes, okuyucu: Okuyucu, kim: str, posta_id: int | None = None) -> tuple[int, str]:
        """(belge no, sonuç) döndürür. Sonuç: vardi, duzeltildi, sorun, uygun ya da teklif."""
        ozet = hashlib.sha256(icerik).hexdigest()
        if r := self.vt.db.execute("SELECT id FROM belge WHERE ozet = ?", (ozet,)).fetchone():
            return r["id"], "vardi"
        ham = okuyucu.oku(pdf_metni(icerik))
        b = ham.cevir()
        degerler = (
            ad,
            ozet,
            icerik,
            ham.model_dump_json(),
            json.dumps(yerleri_bul(icerik, ham)),
            b.tur,
            b.no,
            b.firma,
            b.sozlesme,
            b.tarih,
        )
        eski = (
            b.no
            and self.vt.db.execute(
                "SELECT id FROM belge WHERE tur = ? AND no = ? AND firma = ? AND durum = 'bekliyor'",
                (b.tur, b.no, b.firma),
            ).fetchone()
        )
        if eski:  # firma düzeltip yeniden göndermiş
            once = self.getir(eski["id"])["fazla"]
            with self.vt.db as db:
                db.execute(
                    "UPDATE belge SET ad=?, ozet=?, icerik=?, ham=?, yerler=?, tur=?, no=?, firma=?, sozlesme=?, "
                    "tarih=? WHERE id = ?",
                    (*degerler, eski["id"]),
                )
            sonra = self.getir(eski["id"])
            with self.vt.db as db:
                db.execute(
                    "UPDATE belge SET onlenen = ? WHERE id = ?",
                    (str(max(Decimal(), once - sonra["fazla"])), eski["id"]),
                )
                self._gecmis(eski["id"], kim, "Düzeltilmiş belge geldi")
            return eski["id"], "sorun" if sonra["sorunlar"] else "duzeltildi"
        with self.vt.db as db:
            kimlik = (
                db.execute(
                    "INSERT INTO belge (ad, ozet, icerik, ham, yerler, tur, no, firma, sozlesme, tarih, posta_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (*degerler, posta_id),
                ).lastrowid
                or 0
            )
            self._gecmis(kimlik, kim, "E-posta ekinden alındı" if posta_id else "Belge yüklendi")
        x = self.getir(kimlik)
        return kimlik, "teklif" if x["tur"] == "teklif" else "sorun" if x["sorunlar"] else "uygun"

    def _belgeler(self, kosul: str = "1", deger: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        sutun = "id, ad, ham, yerler, tur, no, firma, sozlesme, tarih, durum, karar, onlenen, posta_id"
        return [
            {
                **dict(r),
                "b": HamBelge.model_validate_json(r["ham"]).cevir(),
                "yerler": json.loads(r["yerler"]),
                "onlenen": Decimal(r["onlenen"]),
            }
            for r in self.vt.db.execute(f"SELECT {sutun} FROM belge WHERE {kosul} ORDER BY tarih DESC, id DESC", deger)
        ]

    def _kontrollu(self, x: dict[str, Any]) -> dict[str, Any]:
        b: Belge = x["b"]
        sorunlar: list[Sorun] = []
        if x["durum"] == "bekliyor" and b.tur != "teklif":
            sorunlar = kontrol(b, self.isler(b.sozlesme), self.yapilan(b.sozlesme, x["id"]))
            ilk = (
                b.no
                and self.vt.db.execute(
                    "SELECT id, tarih FROM belge WHERE no = ? AND firma = ? AND tur = ? AND durum = 'onayli'",
                    (b.no, b.firma, b.tur),
                ).fetchone()
            )
            if ilk:  # aynı iş ikinci kez istendiğinde diğer farklar anlamını yitirir
                sorunlar = [
                    Sorun(
                        "tekrar",
                        f"{b.no} daha önce onaylanmış, aynı iş ikinci kez isteniyor",
                        "no",
                        b.tutar,
                        str(ilk["id"]),
                    )
                ]
        return {
            **x,
            "sorunlar": sorted(sorunlar, key=lambda s: SIRA.index(s.kod)),
            "fazla": min(sum((s.fazla for s in sorunlar), Decimal()), max(b.tutar, Decimal())),
        }

    def getir(self, kimlik: int) -> dict[str, Any]:
        if not (r := self._belgeler("id = ?", (kimlik,))):
            raise KayitYok(kimlik)
        return self._kontrollu(r[0])

    def listele(self, durum: str = "") -> list[dict[str, Any]]:
        return [self._kontrollu(x) for x in self._belgeler("durum = ?" if durum else "1", (durum,) if durum else ())]

    def onayla(self, kimlik: int, kim: str, yonetici: bool, neden: str = "") -> None:
        x = self.getir(kimlik)
        if x["durum"] != "bekliyor" or x["tur"] == "teklif":
            raise DepoHatasi("Bu belge onay beklemiyor")
        if x["sorunlar"]:
            if x["sorunlar"][0].kod in ("okunamadi", "sozlesme", "tekrar"):
                raise DepoHatasi("Bu belge böyle onaylanamaz: " + x["sorunlar"][0].mesaj)
            if not yonetici:
                raise DepoHatasi("Sorunlu belgeyi yalnızca yönetici onaylayabilir")
            if len(neden.strip()) < 5:
                raise DepoHatasi("Sorunlu belgeyi neden onayladığını yaz")
        self._karar(kimlik, "onayli", kim, neden)

    def reddet(self, kimlik: int, kim: str, neden: str = "") -> None:
        x = self.getir(kimlik)
        if x["durum"] != "bekliyor":
            raise DepoHatasi("Bu belge onay beklemiyor")
        with self.vt.db as db:
            db.execute("UPDATE belge SET onlenen = ? WHERE id = ?", (str(x["fazla"]), kimlik))
        self._karar(kimlik, "red", kim, neden)

    def _karar(self, kimlik: int, durum: str, kim: str, neden: str) -> None:
        with self.vt.db as db:
            db.execute(
                "UPDATE belge SET durum = ?, karar = ? WHERE id = ?",
                (durum, f"{kim}: {neden.strip()}" if neden.strip() else kim, kimlik),
            )
            self._gecmis(
                kimlik,
                kim,
                ("Onaylandı" if durum == "onayli" else "Reddedildi") + (f", {neden.strip()}" if neden.strip() else ""),
            )

    # --- Teklifler ---

    def teklifler(self) -> dict[str, dict[str, Any]]:
        gruplar: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for x in self._belgeler("tur = 'teklif' AND durum = 'bekliyor'"):
            gruplar[x["b"].konu or "Konusu yazılmamış"].append(x)
        return {
            k: {
                "belgeler": sorted(v, key=lambda x: x["firma"]),
                **karsilastir([x["b"] for x in sorted(v, key=lambda x: x["firma"])]),
            }
            for k, v in gruplar.items()
        }

    def teklif_sec(self, konu: str, kimlik: int, kim: str) -> str:
        """Seçilen teklifi sözleşmeye çevirir, aynı konudaki diğerlerini kapatır."""
        t = self.teklifler().get(konu)
        sira = next((i for i, x in enumerate(t["belgeler"]) if x["id"] == kimlik), None) if t else None
        if t is None or sira is None:
            raise KayitYok(kimlik)
        if t["eksik"][sira]:
            raise DepoHatasi(
                f"Bu teklifte eksik iş var: {', '.join(t['eksik'][sira])}. Önce firmadan tamamlamasını iste"
            )
        no = f"SZL-{self.vt.db.execute('SELECT COUNT(*) FROM sozlesme').fetchone()[0] + 1:02d}"
        self.sozlesme_ekle(
            [
                (
                    no,
                    t["belgeler"][sira]["firma"],
                    konu,
                    Is(r["satir"].poz, r["satir"].tanim, r["satir"].birim, r["satir"].miktar, r["fiyatlar"][sira]),
                )
                for r in t["satirlar"]
            ]
        )
        for x in t["belgeler"]:
            self._karar(x["id"], "onayli" if x["id"] == kimlik else "red", kim, f"{konu} teklifi, sözleşme {no}")
        return no

    # --- E-posta ---

    def posta_ekle(self, p: Posta) -> int:
        with self.vt.db as db:
            r = db.execute(
                "SELECT id FROM posta WHERE kimden = ? AND konu = ? AND metin = ?", (p.kimden, p.konu, p.metin)
            )
            if var := r.fetchone():
                return var["id"]
            return (
                db.execute(
                    "INSERT INTO posta (kimden, konu, metin, zaman, durum) VALUES (?,?,?,?,?)",
                    (p.kimden, p.konu, p.metin, _simdi(), "belge" if p.ekler else "acik"),
                ).lastrowid
                or 0
            )

    def postalar(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.vt.db.execute("SELECT * FROM posta WHERE durum = 'acik' ORDER BY id")]

    def posta_bitir(self, kimlik: int) -> None:
        with self.vt.db as db:
            if not db.execute("UPDATE posta SET durum = 'bitti' WHERE id = ?", (kimlik,)).rowcount:
                raise KayitYok(kimlik)

    # --- Rapor ---

    def rapor(self) -> dict[str, Any]:
        grup_adi = {(r["sozlesme"], r["poz"]): r["grup"] for r in self.vt.db.execute("SELECT * FROM is_kalemi")}
        plan: dict[str, Decimal] = defaultdict(Decimal)
        for r in self.vt.db.execute("SELECT grup, miktar, fiyat FROM is_kalemi"):
            plan[r["grup"]] += Decimal(r["miktar"]) * Decimal(r["fiyat"])
        odenen: dict[str, Decimal] = defaultdict(Decimal)
        bekleyen: dict[str, Decimal] = defaultdict(Decimal)
        ay: dict[str, Decimal] = defaultdict(Decimal)
        firma: dict[str, Decimal] = defaultdict(Decimal)
        onlenen = istenen_fazla = Decimal()
        for x in self.listele():
            onlenen += x["onlenen"]
            if x["tur"] == "teklif" or x["durum"] == "red":
                continue
            if x["durum"] == "bekliyor":
                istenen_fazla += x["fazla"]
                if x["fazla"]:
                    firma[x["firma"]] += x["fazla"]
                if x["sorunlar"] and x["sorunlar"][0].kod == "tekrar":
                    continue
            else:
                ay[x["tarih"][:7]] += x["b"].tutar
            for s in x["b"].satirlar:
                grup = grup_adi.get((x["sozlesme"], s.poz), "Sözleşmede olmayan")
                (odenen if x["durum"] == "onayli" else bekleyen)[grup] += s.tutar or 0
        gruplar = [
            {"ad": g, "plan": plan[g], "odenen": odenen[g], "bekleyen": bekleyen[g]}
            for g in sorted({*plan, *odenen, *bekleyen}, key=lambda g: -plan[g])
        ]
        return {
            "gruplar": gruplar,
            "plan": sum(plan.values(), Decimal()),
            "odenen": sum(odenen.values(), Decimal()),
            "bekleyen": sum(bekleyen.values(), Decimal()),
            "aylar": sorted(ay.items()),
            "onlenen": onlenen,
            "fazla": istenen_fazla,
            "firmalar": sorted(firma.items(), key=lambda t: -t[1]),
        }

    def gecmis(self, kimlik: int) -> list[Any]:
        return self.vt.db.execute("SELECT * FROM gecmis WHERE belge_id = ? ORDER BY id DESC", (kimlik,)).fetchall()

    def _gecmis(self, kimlik: int, kim: str, olay: str) -> None:
        self.vt.db.execute(
            "INSERT INTO gecmis (belge_id, zaman, kim, olay) VALUES (?,?,?,?)", (kimlik, _simdi(), kim, olay)
        )


def _simdi() -> str:
    return datetime.now().strftime("%d.%m.%Y %H:%M")
