# -*- coding: utf-8 -*-
"""Praca w wątku roboczym, z możliwością zatrzymania. Bez tkinter: okna dotyka tylko wątek główny."""

import threading
from contextlib import contextmanager

from .kontrakt import Przerwano

_watek = threading.local()


def sprawdz_stop():
    """Wołane w długich krokach (odczyt skanu). Poza wątkiem roboczym nic nie robi."""
    stop = getattr(_watek, "stop", None)
    if stop is not None and stop.is_set():
        raise Przerwano("Zatrzymano.")


@contextmanager
def z_zatrzymaniem(stop):
    """Bieżący wątek reaguje w środku na stop (cokolwiek z metodą is_set); None = bez zatrzymywania."""
    poprzedni, _watek.stop = getattr(_watek, "stop", None), stop
    try:
        yield
    finally:
        _watek.stop = poprzedni


class Zadanie:
    """Jedno wywołanie w wątku roboczym; wynik albo wyjątek odbiera wątek główny."""

    def __init__(self, funkcja, args, stop):
        self._funkcja, self._args, self._stop = funkcja, args, stop
        self._wynik = self._blad = None
        self._w = threading.Thread(target=self._pracuj, daemon=True)
        self._w.start()

    def _pracuj(self):
        _watek.stop = self._stop
        try:
            self._wynik = self._funkcja(*self._args)
        except BaseException as e:
            self._blad = e

    def trwa(self, czekaj=0.0):
        if czekaj:
            self._w.join(czekaj)
        return self._w.is_alive()

    def wynik(self):
        self._w.join()
        if self._blad is not None:
            raise self._blad
        return self._wynik
