# -*- coding: utf-8 -*-
"""Foldery tymczasowe z jawnym tekstem (podgląd, konwersja) i sprzątanie po awarii.

Program trzyma otwarty plik blokady w każdym swoim folderze. Windows nie pozwala usunąć otwartego
pliku, więc blokada, którą da się usunąć, oznacza folder porzucony przez program, który padł."""

import os
import re
import shutil
import tempfile
import time

BLOKADA = ".uzywany"
WZOR = re.compile(r"(?:anonimizator|anon_konw)_[a-z0-9_]{8}")
USUWANIE_S = 5
BEZ_BLOKADY_PO = 60      # s; folder bez blokady (z wersji do 0.3) musi być starszy niż moment tworzenia


class Folder:
    def __init__(self, prefiks):
        self.sciezka = tempfile.mkdtemp(prefix=prefiks)
        self.uchwyt = open(os.path.join(self.sciezka, BLOKADA), "wb")

    def pliki(self):
        return [n for n in os.listdir(self.sciezka) if n != BLOKADA] if os.path.isdir(self.sciezka) else []

    def usun(self):
        """Kończący się proces (odczyt skanu, LibreOffice) trzyma folder jeszcze przez chwilę, stąd ponawianie."""
        self.uchwyt.close()
        koniec = time.monotonic() + USUWANIE_S
        while True:
            shutil.rmtree(self.sciezka, ignore_errors=True)
            if not os.path.exists(self.sciezka) or time.monotonic() > koniec:
                return
            time.sleep(0.1)


def sprzataj():
    """Usuwa foldery Anonimizatora porzucone po awarii. Zwraca liczbę usuniętych."""
    kat, ile = tempfile.gettempdir(), 0
    for n in os.listdir(kat):
        sc = os.path.join(kat, n)
        if not WZOR.fullmatch(n) or not os.path.isdir(sc) or os.path.islink(sc):
            continue
        try:
            os.remove(os.path.join(sc, BLOKADA))
        except FileNotFoundError:
            try:
                if time.time() - os.path.getmtime(sc) < BEZ_BLOKADY_PO:
                    continue
            except OSError:
                continue
        except OSError:          # otwarta blokada: folder używa inny egzemplarz
            continue
        shutil.rmtree(sc, ignore_errors=True)
        ile += not os.path.exists(sc)
    return ile
