# -*- coding: utf-8 -*-
"""Tryby bez sejfu: pseudonimizacja z mapą tylko w pamięci i anonimizacja (nieodwracalna)."""

import os
import secrets
import shutil

from .silnik import Silnik, nowy_rejestr_danych

FOLDER_GOTOWE = "4_Gotowe (dane osobowe)"
FOLDER_ANON = "ANONIMOWE"


class BrakZnacznikow(Exception):
    """Odpowiedź AI ma wyłącznie znaczniki, których to uruchomienie nie zna."""


class RejestrRAM:
    """Rejestr tylko w pamięci – nic nie trafia na dysk."""

    def __init__(self):
        self.sciezka = ""
        self.dane = nowy_rejestr_danych()
        # losowy start: [DANE_Nxxxxx] z poprzedniego uruchomienia nie może trafić w nową wartość
        self.dane["licznik_n"] = 10000 + secrets.randbelow(80000)
        self.otwarty = True

    def zapisz(self):
        pass

    def zamknij(self):
        self.dane, self.otwarty = None, False

    def lista_kluczy(self):
        return []


class SilnikBezSejfu(Silnik):
    bez_sejfu = True

    def __init__(self, folder):
        super().__init__(folder)
        self.rej = RejestrRAM()
        self.kat_gotowe = os.path.join(folder, FOLDER_GOTOWE)
        self._pamiec = {}
        self._foldery()

    def _foldery(self):
        for k in (self.kat_ai, self.kat_od_ai, self.kat_gotowe):
            os.makedirs(k, exist_ok=True)

    def do_sejfu(self, dane: bytes) -> str:
        fid = secrets.token_hex(16)
        self._pamiec[fid] = bytes(dane)
        return fid

    def z_sejfu(self, fid) -> bytes:
        return self._pamiec[fid]

    def zablokuj(self):
        pozostale = super().zablokuj()
        self._pamiec.clear()
        return pozostale

    def przetworz_od_ai(self, sciezka):
        """Jak w sejfie, a gotowy dokument (z danymi) zapisuje jawnie w 4_Gotowe."""
        r = super().przetworz_od_ai(sciezka)
        if not r["zamian"] and r["nieznane"]:
            shutil.move(r["przeniesiony"], sciezka)
            del self.dane["pliki"][r["fid"]]
            del self._pamiec[r["fid"]]
            raise BrakZnacznikow("znaczników nie ma w pamięci (inne uruchomienie programu?) – "
                                 "danych nie da się przywrócić; plik zostaje w 3_Od_AI")
        rdzen, ext = os.path.splitext(r["nazwa"])
        cel = os.path.join(self.kat_gotowe, r["nazwa"])
        if os.path.dirname(os.path.abspath(cel)) != os.path.abspath(self.kat_gotowe):
            raise ValueError("Nazwa pliku wychodzi poza folder gotowych dokumentów.")
        n = 2
        while os.path.exists(cel):
            cel = os.path.join(self.kat_gotowe, f"{rdzen} ({n}){ext}")
            n += 1
        self.eksportuj(r["fid"], cel)
        r["gotowy"] = cel
        return r


class SilnikAnonimowy(SilnikBezSejfu):
    """Nieodwracalnie: numeracja [OSOBA_1]… od nowa w każdym dokumencie, mapa znika po zapisie."""
    anonimowy = True

    def _foldery(self):
        os.makedirs(os.path.join(self.kat_ai, FOLDER_ANON), exist_ok=True)

    def _zapomnij_mape(self):
        d = self.dane
        d["osoby"], d["tokeny"], d["licznik_n"] = {}, {}, 0

    def analizuj(self, fid):
        self._zapomnij_mape()
        a = super().analizuj(fid)
        for k, pid in enumerate(a.pid_osob):
            a.nowe[pid].update(rola="OSOBA", token=f"[OSOBA_{k + 1}]")
        return a

    def _token_id(self, typ, klucz, tekst, pid, nowe_tokeny, zakres=None):
        wszystkie = {**self.dane["tokeny"], **nowe_tokeny}
        for tok, t in wszystkie.items():
            if t["typ"] == typ and t["klucz"] == klucz:
                return tok
        n = sum(t["typ"] == typ for t in wszystkie.values()) + 1
        while f"[{typ}_{n}]" in wszystkie:
            n += 1
        tok = f"[{typ}_{n}]"
        nowe_tokeny[tok] = {"typ": typ, "osoba": None, "wartosc": tekst, "klucz": klucz}
        return tok

    def _miejsce_wyniku(self, a):
        # nazwa neutralna: oryginalna mogłaby zawierać dane, których nie ma w treści
        katalogi = (os.path.join(k, FOLDER_ANON) for k in (self.kat_ai, self.kat_przegladu))
        zajete = {os.path.splitext(x)[0] for k in katalogi if os.path.isdir(k) for x in os.listdir(k)}
        n = 1
        while f"dokument_{n:03d}" in zajete:
            n += 1
        return FOLDER_ANON, f"dokument_{n:03d}"

    def zatwierdz(self, a, pomin=False, zgoda_obiekty=False, do_przejrzenia=False):
        try:
            return super().zatwierdz(a, pomin, zgoda_obiekty, do_przejrzenia)
        finally:
            self._zapomnij_mape()
            p = self.dane["pliki"][a.fid]
            p["osoba"] = None
