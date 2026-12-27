# -*- coding: utf-8 -*-
"""Szyfrowanie rejestru i sejfu.

Budowa (tzw. szyfrowanie kopertowe):
- Losowy KLUCZ GŁÓWNY (256 bitów) szyfruje rejestr i wszystkie pliki sejfu (AES-256-GCM).
- Klucz główny jest zapisany w pliku tylko w postaci zaszyfrowanej, w kilku "slotach":
    * slot hasła     – klucz z hasła przez Argon2id (celowo wolny i pamięciożerny),
    * sloty pendrive – osobny losowy klucz 256 bitów na każdym pendrivie,
    * slot papierowy – losowy klucz zapisany jako kod do wydrukowania.
- Zmiana hasła / reset z pendrive'a = tylko ponowne zaszyfrowanie klucza głównego,
  dane nie są przeszyfrowywane. Zgubiony pendrive = usunięcie jego slotu, także w kopiach rejestru.
  Klucz główny się nie zmienia: kto wcześniej skopiował stary plik rejestru i ma stary klucz, nadal go otworzy.
"""

import base64
import json
import os
import secrets
import shutil
import time
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

MAGIC = b"ANONIMIZATOR-REJESTR-1\n"
# ok. 0,8 s na jedną próbę hasła i 256 MB pamięci (pomiar 2026-11-29: t=3 -> 0,24 s)
KDF = {"iteracje": 10, "pamiec_kib": 262144, "watki": 4}
PLIK_KLUCZA = "ANONIMIZATOR_KLUCZ_AWARYJNY.key"
MAKS_KOPII = 30


class BledneHaslo(Exception):
    pass


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def _ub64(s):
    return base64.b64decode(s)


def klucz_z_hasla(haslo, sol, p):
    return Argon2id(salt=sol, length=32, iterations=p["iteracje"], lanes=p["watki"],
                    memory_cost=p["pamiec_kib"]).derive(haslo.encode("utf-8"))


def kod_na_klucz(kod):
    """Kod papierowy (base32, grupy po 4 znaki) -> 32 bajty."""
    czysty = "".join(c for c in kod.upper() if c.isalnum())
    czysty += "=" * (-len(czysty) % 8)
    return base64.b32decode(czysty)


def klucz_na_kod(klucz):
    s = base64.b32encode(klucz).decode().rstrip("=")
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


class Rejestr:
    """Zaszyfrowany plik rejestru + klucz główny w pamięci (po odblokowaniu)."""

    def __init__(self, sciezka):
        self.sciezka = sciezka
        self.naglowek = None
        self.dane = None
        self._klucz = None
        self.kopie_nieodswiezone = []    # kopie, w których nie udało się unieważnić starych kluczy

    # ---------- pomocnicze ----------
    def _aad_slotu(self, slot_id):
        return f"{self.naglowek['id']}:{slot_id}".encode()

    def _zawin(self, klucz_slotu, slot_id):
        nonce = os.urandom(12)
        ct = AESGCM(klucz_slotu).encrypt(nonce, self._klucz, self._aad_slotu(slot_id))
        return {"nonce": _b64(nonce), "ct": _b64(ct)}

    def _odwin(self, klucz_slotu, slot):
        return AESGCM(klucz_slotu).decrypt(_ub64(slot["nonce"]), _ub64(slot["ct"]),
                                           self._aad_slotu(slot["id"]))

    @property
    def otwarty(self):
        return self._klucz is not None

    # ---------- zakładanie / otwieranie ----------
    @classmethod
    def zaloz(cls, sciezka, haslo, dane):
        r = cls(sciezka)
        r._klucz = AESGCM.generate_key(bit_length=256)
        r.naglowek = {"wersja": 1, "id": str(uuid.uuid4()), "sloty": []}
        r.dane = dane
        r.dane["id"] = r.naglowek["id"]
        r._dodaj_slot_hasla(haslo)
        r.zapisz()
        return r

    def _dodaj_slot_hasla(self, haslo):
        self.naglowek["sloty"] = [s for s in self.naglowek["sloty"] if s["typ"] != "haslo"]
        sol = os.urandom(16)
        slot = {"id": "haslo-" + secrets.token_hex(4), "typ": "haslo", "sol": _b64(sol), "kdf": dict(KDF)}
        slot.update(self._zawin(klucz_z_hasla(haslo, sol, KDF), slot["id"]))
        self.naglowek["sloty"].append(slot)

    @staticmethod
    def _rozbierz(sciezka):
        """(nagłówek, zaszyfrowane dane)"""
        with open(sciezka, "rb") as f:
            surowe = f.read()
        if not surowe.startswith(MAGIC):
            raise ValueError("To nie jest plik rejestru Anonimizatora.")
        reszta = surowe[len(MAGIC):]
        dl = int.from_bytes(reszta[:4], "big")
        return json.loads(reszta[4:4 + dl].decode("utf-8")), reszta[4 + dl:]

    def _wczytaj_plik(self):
        self.naglowek, blob = self._rozbierz(self.sciezka)
        return blob

    def _odszyfruj_dane(self, blob):
        nonce, ct = blob[:12], blob[12:]
        self.dane = json.loads(AESGCM(self._klucz).decrypt(nonce, ct, b"rejestr").decode("utf-8"))

    def otworz_haslem(self, haslo):
        blob = self._wczytaj_plik()
        for slot in self.naglowek["sloty"]:
            if slot["typ"] != "haslo":
                continue
            try:
                self._klucz = self._odwin(klucz_z_hasla(haslo, _ub64(slot["sol"]), slot["kdf"]), slot)
                self._odszyfruj_dane(blob)
                self._odswiez_kopie()
                return
            except InvalidTag:
                pass
        self._klucz = None
        raise BledneHaslo("Błędne hasło.")

    def otworz_kluczem(self, klucz, slot_id=None):
        """Klucz z pendrive'a lub kod papierowy."""
        blob = self._wczytaj_plik()
        for slot in self.naglowek["sloty"]:
            if slot["typ"] == "haslo" or (slot_id and slot["id"] != slot_id):
                continue
            try:
                self._klucz = self._odwin(klucz, slot)
                self._odszyfruj_dane(blob)
                self._odswiez_kopie()
                return slot
            except InvalidTag:
                pass
        self._klucz = None
        raise BledneHaslo("Ten klucz nie pasuje do tego sejfu (mógł zostać unieważniony).")

    def zamknij(self):
        self._klucz = None
        self.dane = None

    # ---------- zapis ----------
    def zapisz(self):
        if not self.otwarty:
            raise RuntimeError("Sejf zablokowany.")
        nonce = os.urandom(12)
        ct = AESGCM(self._klucz).encrypt(nonce, json.dumps(self.dane, ensure_ascii=False).encode("utf-8"),
                                         b"rejestr")
        self._kopia()
        self._zapisz_plik(self.sciezka, nonce + ct)

    def _zapisz_plik(self, cel, blob):
        """Aktualny nagłówek (sloty) + zaszyfrowane dane, przez plik tymczasowy."""
        nag = json.dumps(self.naglowek).encode("utf-8")
        tmp = self.sciezka + ".tmp"
        with open(tmp, "wb") as f:
            f.write(MAGIC + len(nag).to_bytes(4, "big") + nag + blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, cel)

    def _odswiez_kopie(self):
        """Kopie rejestru ze slotem, którego już nie ma (usunięty klucz, stare hasło), dostają aktualne sloty.
        Dane kopii zostają bez zmian. Kopii, której nie da się odszyfrować, nie ruszamy."""
        self.kopie_nieodswiezone = []
        kat = os.path.join(os.path.dirname(self.sciezka), "_kopie_rejestru")
        aktualne = {s["id"] for s in self.naglowek["sloty"]}
        for n in sorted(os.listdir(kat)) if os.path.isdir(kat) else ():
            sc = os.path.join(kat, n)
            try:
                naglowek, blob = self._rozbierz(sc)
                if naglowek["id"] != self.naglowek["id"] or {s["id"] for s in naglowek["sloty"]} <= aktualne:
                    continue
                AESGCM(self._klucz).decrypt(blob[:12], blob[12:], b"rejestr")
                self._zapisz_plik(sc, blob)
            except (OSError, ValueError, KeyError, TypeError, InvalidTag):
                self.kopie_nieodswiezone.append(n)

    def _kopia(self):
        """Kopia poprzedniej wersji (też zaszyfrowana) – ochrona przed uszkodzeniem pliku."""
        if not os.path.exists(self.sciezka):
            return
        kat = os.path.join(os.path.dirname(self.sciezka), "_kopie_rejestru")
        os.makedirs(kat, exist_ok=True)
        cel = os.path.join(kat, time.strftime("rejestr_%Y%m%d_%H%M%S.bin"))
        if not os.path.exists(cel):
            shutil.copy2(self.sciezka, cel)
        kopie = sorted(os.listdir(kat))
        for stara in kopie[:-MAKS_KOPII]:
            os.remove(os.path.join(kat, stara))

    # ---------- hasła i klucze awaryjne ----------
    def zmien_haslo(self, nowe):
        self._dodaj_slot_hasla(nowe)
        self.zapisz()
        self._odswiez_kopie()

    def dodaj_klucz(self, typ, nazwa):
        """typ: 'pendrive' albo 'papier'. Zwraca (slot_id, klucz_32_bajty)."""
        klucz = secrets.token_bytes(32)
        slot = {"id": f"{typ}-{secrets.token_hex(4)}", "typ": typ, "nazwa": nazwa,
                "utworzono": time.strftime("%Y-%m-%d %H:%M")}
        slot.update(self._zawin(klucz, slot["id"]))
        self.naglowek["sloty"].append(slot)
        self.zapisz()
        return slot["id"], klucz

    def usun_slot(self, slot_id):
        sloty = self.naglowek["sloty"]
        if not any(s["typ"] == "haslo" for s in sloty if s["id"] != slot_id):
            raise ValueError("Nie można usunąć jedynego hasła.")
        self.naglowek["sloty"] = [s for s in sloty if s["id"] != slot_id]
        self.zapisz()
        self._odswiez_kopie()

    def lista_kluczy(self):
        return [s for s in self.naglowek["sloty"] if s["typ"] != "haslo"]

    # ---------- szyfrowanie plików sejfu ----------
    def szyfruj(self, dane: bytes, aad: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + AESGCM(self._klucz).encrypt(nonce, dane, aad.encode())

    def deszyfruj(self, blob: bytes, aad: str) -> bytes:
        return AESGCM(self._klucz).decrypt(blob[:12], blob[12:], aad.encode())


# ---------- pendrive ----------

def zapisz_klucz_na_pendrive(katalog, rejestr_id, slot_id, klucz, nazwa):
    sciezka = os.path.join(katalog, PLIK_KLUCZA)
    with open(sciezka, "w", encoding="utf-8") as f:
        json.dump({"typ": "anonimizator-klucz-awaryjny", "rejestr": rejestr_id, "slot": slot_id,
                   "nazwa": nazwa, "klucz": _b64(klucz),
                   "uwaga": "Klucz awaryjny do sejfu Anonimizatora. Przechowuj bezpiecznie, nie kopiuj."},
                  f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    # kontrola odczytu po zapisie
    return wczytaj_klucz(sciezka)["klucz"] == klucz


def wczytaj_klucz(sciezka):
    with open(sciezka, encoding="utf-8") as f:
        d = json.load(f)
    d["klucz"] = _ub64(d["klucz"])
    return d


def znajdz_pendrive_z_kluczem():
    """Szuka pliku klucza w katalogu głównym wszystkich dysków (Windows)."""
    wynik = []
    for litera in "DEFGHIJKLMNOPQRSTUVWXYZ":
        p = f"{litera}:\\{PLIK_KLUCZA}"
        try:
            if os.path.isfile(p):
                wynik.append(p)
        except OSError:
            pass
    return wynik


def dyski_wymienne():
    """Lista liter dysków wymiennych (pendrive) – przez WinAPI."""
    try:
        import ctypes
        maska = ctypes.windll.kernel32.GetLogicalDrives()
        wynik = []
        for i in range(26):
            if maska & (1 << i):
                l = chr(65 + i)
                if ctypes.windll.kernel32.GetDriveTypeW(f"{l}:\\") == 2:
                    wynik.append(l)
        return wynik
    except Exception:
        return []
