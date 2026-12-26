# -*- coding: utf-8 -*-
"""Pseudonimizacja bez sejfu (dane fikcyjne). Uruchom: porownanie\\uruchom.cmd testy\\test_bez_sejfu.py"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anonimizator import dokumenty as D  # noqa: E402
from anonimizator.tryby import SilnikBezSejfu, BrakZnacznikow, FOLDER_GOTOWE  # noqa: E402
from wspolne import utworz_zrodla, teksty_plikow, wycieki, P_KOW  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


def importuj(s, zr):
    wyn = {}
    for sc in s.zbierz_pliki([zr])[0]:
        fid, _ = s.importuj_plik(sc)
        a = s.analizuj(fid)
        st, wzgl, wyc = s.zatwierdz(a)
        wyn[os.path.basename(sc)] = (st, wzgl, wyc, a.pacjent)
    return wyn


def main():
    baza = tempfile.mkdtemp(prefix="anon_ram_")
    try:
        zr, folder = os.path.join(baza, "zrodla"), os.path.join(baza, "wynik")
        utworz_zrodla(zr)
        s = SilnikBezSejfu(folder)
        w = importuj(s, zr)
        sprawdz("oba dokumenty gotowe", all(x[0] == "gotowy" for x in w.values()), str(w))
        sprawdz("brak sejfu i rejestru na dysku",
                not any("Sejf" in x for x in os.listdir(folder))
                and not any(p.endswith(".bin") for _k, _d, pl in os.walk(folder) for p in pl))
        sprawdz("po imporcie żadnych danych w folderze", not wycieki(teksty_plikow(folder)),
                str(wycieki(teksty_plikow(folder))))

        _st, wzgl, _w, pid = w["Kowalski_Jan_karta.docx"]
        tok = s.dane["osoby"][pid]["token"]
        os.makedirs(os.path.join(s.kat_od_ai, f"PACJENT_{pid}"))
        nazwa = os.path.basename(wzgl)
        shutil.copy(os.path.join(s.kat_ai, wzgl), os.path.join(s.kat_od_ai, f"PACJENT_{pid}", nazwa))
        r = s.przetworz_od_ai(s.pliki_od_ai()[0])
        with open(r["gotowy"], "rb") as f:
            txt = D.tekst_docx(f.read())
        sprawdz("przywrócone dane w 4_Gotowe", "Jan Kowalski" in txt and P_KOW in txt, txt[:200])
        sprawdz("gotowy dokument w folderze 4_Gotowe", os.path.dirname(r["gotowy"]) == s.kat_gotowe)
        poza = wycieki(teksty_plikow(folder, pomin=(FOLDER_GOTOWE,)))
        sprawdz("poza 4_Gotowe nie ma plików z danymi", not poza, str(poza))

        s.zablokuj()
        sprawdz("po zamknięciu pamięć wyczyszczona", s.rej.dane is None and not s._pamiec)

        s2 = SilnikBezSejfu(folder)
        w2 = importuj(s2, zr)
        pid2 = w2["Kowalski_Jan_karta.docx"][3]
        sprawdz("po ponownym uruchomieniu nowy znacznik pacjenta", pid2 != pid, f"{pid} {pid2}")
        stary = os.path.join(s2.kat_od_ai, "odp.txt")
        with open(stary, "w", encoding="utf-8") as f:
            f.write(f"Pacjent {tok} wymaga kontroli. [DANE_N0001]")
        try:
            s2.przetworz_od_ai(stary)
            odrzucona = False
        except BrakZnacznikow:
            odrzucona = True
        sprawdz("odpowiedź z poprzedniego uruchomienia odrzucona, plik zostaje",
                odrzucona and os.path.isfile(stary) and len(os.listdir(s2.kat_gotowe)) == 1)
        s2.zablokuj()
    finally:
        shutil.rmtree(baza, ignore_errors=True)
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
