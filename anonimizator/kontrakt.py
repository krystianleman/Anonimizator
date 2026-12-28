# -*- coding: utf-8 -*-
"""Wspólne typy pracy bez okna. Sama biblioteka standardowa: importuje je też klient w cudzym programie.

bez_okna.Anonimizator (ten sam proces) i klient.Anonimizator (osobny proces, HTTP) mają te same metody:
    stan() -> dict
    zamien(pliki, tryb, zestaw=None, wlasciciel="", postep=None, stop=None) -> Wynik
    przywroc(pliki, zestaw, wlasciciel="", postep=None, stop=None) -> Wynik
    zapomnij(zestaw, wlasciciel="") -> bool
    zamknij()
pliki:  [(nazwa, bajty)]
postep: funkcja dostająca słownik {"etap", "nr", "razem", "procent", "opis"}, bez danych osobowych
stop:   obiekt z metodą is_set(), np. threading.Event
Opis dla programistów: docs\\API.md"""

from dataclasses import dataclass, field

ANONIMIZACJA, PSEUDONIMIZACJA = "anonimizacja", "pseudonimizacja"


class BladAnonimizatora(Exception):
    """Cała operacja się nie udała. Komunikat jest zrozumiały dla użytkownika i nie zawiera danych osobowych."""


class BrakZestawu(BladAnonimizatora):
    """Zestawu nie ma: minął czas, program był uruchomiony ponownie albo zestaw należy do kogoś innego."""


class Przerwano(Exception):
    """Użytkownik zatrzymał pracę."""


@dataclass
class Plik:
    nr: int                     # miejsce na liście wejściowej, od 0
    nazwa: str = ""             # nazwa wyniku; po przywróceniu może zawierać dane osobowe
    dane: bytes | None = None   # None = plik nie powstał, przyczyna w powod
    powod: str = ""             # bez danych osobowych
    uwagi: list = field(default_factory=list)       # do pokazania użytkownikowi; MOGĄ zawierać dane osobowe
    nieznane: list = field(default_factory=list)    # przywracanie: znaczniki, których zestaw nie zna


@dataclass
class Wynik:
    pliki: list
    zestaw: str | None = None   # tylko pseudonimizacja: potrzebny do przywroc()
    instrukcja: str = ""        # tylko pseudonimizacja: zdania dla modelu, jak obchodzić się ze znacznikami
