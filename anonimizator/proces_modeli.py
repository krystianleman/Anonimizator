# -*- coding: utf-8 -*-
"""Modele wykrywania w osobnym procesie, zamykanym po bezczynności i uruchamianym przy użyciu.

Osobny proces, bo biblioteki CUDA i spaCy nie oddają pamięci po zwolnieniu modeli (zostaje ok. 1,9 z 3,2 GB),
a zamknięty proces oddaje wszystko. Funkcje jak w warstwy.py, które działa po drugiej stronie.
Tekst idzie anonimowym potokiem (nie przez dysk ani sieć). Proces kończy się razem z programem: potok się zamyka."""

import json
import os
import struct
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

from .warstwy import BrakModeli

BEZCZYNNOSC_S = 300
START = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "start.pyw")


def _polecenie():
    if not getattr(sys, "frozen", False):
        return [sys.executable, "-X", "utf8", START, "--modele"]
    if os.path.basename(sys.executable).lower() != "anonimizator.exe":     # cudzy .exe otworzyłby swoje drugie okno
        raise BrakModeli("Modele wykrywania uruchamia tylko Anonimizator.exe.")
    return [sys.executable, "--modele"]


def _wyslij(plik, dane):
    b = json.dumps(dane).encode()
    plik.write(struct.pack("<I", len(b)) + b)
    plik.flush()


def _odbierz(plik):
    """None = druga strona się zakończyła."""
    n = plik.read(4)
    if len(n) < 4:
        return None
    n = struct.unpack("<I", n)[0]
    b = plik.read(n)
    return json.loads(b) if len(b) == n else None


# ---------------- strona programu ----------------
class _Modele:
    def __init__(self):
        self.b = threading.RLock()          # jedno zapytanie naraz; zamykanie też czeka na jego koniec
        self.licznik = threading.Lock()
        self.p = None
        self.zaladowane = False
        self.uzycia, self.kiedy = 0, 0.0

    def zapytaj(self, co, *args):
        with self.b:
            for proba in (1, 2):            # proces mógł paść (np. brak pamięci): jeszcze raz w nowym
                try:
                    if self.p is None:
                        self._uruchom()
                    _wyslij(self.p.stdin, [co, *args])
                    odp = _odbierz(self.p.stdout)
                except OSError:
                    odp = None
                if odp is not None:
                    break
                self.zamknij()
            self.kiedy = time.monotonic()
            if odp is None:
                raise BrakModeli("Modele wykrywania nie działają, dokument nie został przeanalizowany: "
                                 "ich proces się zakończył.")
            rodzaj, wynik = odp
            if rodzaj == "brak":
                raise BrakModeli(wynik)
            if rodzaj == "blad":
                raise RuntimeError(wynik)
            self.zaladowane = True
            return wynik

    def _uruchom(self):
        self.p = subprocess.Popen(_polecenie(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.kiedy = time.monotonic()
        threading.Thread(target=self._pilnuj, args=(self.p,), daemon=True).start()

    def _pilnuj(self, p):
        while self.p is p:
            time.sleep(min(10, BEZCZYNNOSC_S / 4))
            if self.b.acquire(blocking=False):      # zajęte = właśnie liczy
                try:
                    with self.licznik:
                        if self.p is p and not self.uzycia and time.monotonic() - self.kiedy >= BEZCZYNNOSC_S:
                            self.zamknij()
                finally:
                    self.b.release()

    def zamknij(self):
        with self.b:
            p, self.p, self.zaladowane = self.p, None, False
            if p:
                p.kill()        # niczego nie zapisuje, więc nie ma czego kończyć
                p.wait()
                for potok in (p.stdin, p.stdout):
                    try:
                        potok.close()
                    except OSError:
                        pass


_m = _Modele()


@contextmanager
def w_uzyciu():
    """Trwa praca nad dokumentami: modele zostają, nawet gdy długo liczy co innego (odczyt skanu, zapis)."""
    with _m.licznik:
        _m.uzycia += 1
    try:
        yield
    finally:
        with _m.licznik:
            _m.uzycia -= 1
            _m.kiedy = time.monotonic()


def spany(tekst):
    """[(start, koniec, rodzaj)] – jak warstwy.spany."""
    return [tuple(x) for x in _m.zapytaj("spany", tekst)] if tekst.strip() else []


def wez_karte():
    return _m.zapytaj("wez_karte")


def zwolnij_karte():
    with _m.b:
        if _m.p:        # bez procesu nie ma czego zwalniać
            _m.zapytaj("zwolnij_karte")


def gotowe():
    return _m.zaladowane


def zamknij():
    _m.zamknij()


def rozgrzej(karta=True):
    """Ładowanie w tle, żeby modele czekały na dokument; błąd wyjdzie przy pierwszej analizie."""
    def w_tle():
        try:
            _m.zapytaj("zaladuj", karta)
        except (BrakModeli, RuntimeError):
            pass
    if not _m.zaladowane:
        threading.Thread(target=w_tle, daemon=True).start()


# ---------------- strona modeli ----------------
def _potoki():
    """Potoki na wyłączność: wypisy bibliotek nie mogą wejść między odpowiedzi. Program bez konsoli nie ma sys.stdin."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32")
    k.GetStdHandle.restype = wintypes.HANDLE
    k.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
    we, wy = (os.fdopen(os.dup(msvcrt.open_osfhandle(k.GetStdHandle(n & 0xFFFFFFFF), tryb | os.O_BINARY)), t)
              for n, tryb, t in ((-10, os.O_RDONLY, "rb"), (-11, 0, "wb")))
    nic = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(nic, fd)
    for n, fd in ((-10, 0), (-11, 1), (-12, 2)):
        k.SetStdHandle(n & 0xFFFFFFFF, msvcrt.get_osfhandle(fd))
    sys.stdin, sys.stdout, sys.stderr = (open(os.devnull, t, encoding="utf-8") for t in "rww")
    return we, wy


def main():
    we, wy = _potoki()
    from . import warstwy

    def zaladuj(karta):
        warstwy._zaladuj(karta)

    funkcje = {"spany": warstwy.spany, "wez_karte": warstwy.wez_karte, "zwolnij_karte": warstwy.zwolnij_karte,
               "zaladuj": zaladuj}
    while True:
        zapytanie = _odbierz(we)
        if zapytanie is None:
            os._exit(0)
        co, *args = zapytanie
        try:
            odp = ["ok", funkcje[co](*args)]
        except BrakModeli as e:
            odp = ["brak", str(e)]
        except Exception as e:
            odp = ["blad", str(e) or type(e).__name__]
        zapytanie = args = None     # nie trzymać tekstu dokumentu w pamięci
        try:
            _wyslij(wy, odp)
        except OSError:
            os._exit(0)
