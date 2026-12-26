# -*- coding: utf-8 -*-
"""Anonimizacja nieodwracalna (dane fikcyjne). Uruchom: porownanie\\uruchom.cmd testy\\test_anonimizacja.py"""

import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anonimizator.tryby import SilnikAnonimowy, FOLDER_ANON  # noqa: E402
from wspolne import utworz_zrodla, teksty_plikow, wycieki  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


def main():
    baza = tempfile.mkdtemp(prefix="anon_anon_")
    try:
        zr, folder = os.path.join(baza, "zrodla"), os.path.join(baza, "wynik")
        utworz_zrodla(zr)
        s = SilnikAnonimowy(folder)
        statusy, mapy = [], []
        for sc in s.zbierz_pliki([zr])[0]:
            fid, _ = s.importuj_plik(sc)
            a = s.analizuj(fid)
            st, wzgl, wyc = s.zatwierdz(a)
            statusy.append((st, wzgl, wyc))
            mapy.append(dict(s.dane["osoby"]) | dict(s.dane["tokeny"]))
        sprawdz("oba dokumenty gotowe", [x[0] for x in statusy] == ["gotowy"] * 2, str(statusy))
        sprawdz("po każdym dokumencie mapa w pamięci jest pusta", mapy == [{}, {}], str(mapy))
        pliki = teksty_plikow(folder)
        sprawdz("na dysku tylko wyniki w 2_Dla_AI\\ANONIMOWE",
                len(pliki) == 2 and all(os.path.basename(os.path.dirname(n)) == FOLDER_ANON for n, _ in pliki),
                str([n for n, _ in pliki]))
        sprawdz("brak sejfu, Od_AI i Gotowe", os.listdir(folder) == ["2_Dla_AI (bezpieczne)"], str(os.listdir(folder)))
        sprawdz("neutralne nazwy plików",
                all(re.fullmatch(r"dokument_\d{3}\.(docx|txt)", os.path.basename(n)) for n, _ in pliki),
                str([n for n, _ in pliki]))
        sprawdz("żadnych danych w treści ani nazwach", not wycieki(pliki), str(wycieki(pliki)))
        osoby = [sorted(set(re.findall(r"\[OSOBA_\d+\]", t))) for _n, t in pliki]
        sprawdz("numeracja osób od nowa w każdym dokumencie", osoby == [["[OSOBA_1]"]] * 2, str(osoby))
        sprawdz("brak znaczników z losowym numerem pacjenta",
                not any(re.search(r"\[PACJENT|_\d{4,}\]", t) for _n, t in pliki))
        s.zablokuj()
    finally:
        shutil.rmtree(baza, ignore_errors=True)
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
