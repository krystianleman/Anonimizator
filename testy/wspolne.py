# -*- coding: utf-8 -*-
"""Fikcyjne dokumenty do testów trybów bez sejfu."""

import os

from docx import Document



def pesel(rdzen):
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    return rdzen + str((10 - sum(int(c) * k for c, k in zip(rdzen, w)) % 10) % 10)


P_KOW, P_NOW = pesel("8003121234"), pesel("7511025682")
ZAKAZANE = ["Kowalski", "Kowalskiego", "Nowak", "Lipowa", "600 100 200", P_KOW, P_NOW, "jan.kowalski@poczta.pl"]


def utworz_zrodla(zr):
    os.makedirs(zr)
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Dokumentacja: KOWALSKI JAN"
    d.add_paragraph(f"Pacjent: Jan Kowalski, PESEL {P_KOW}")
    d.add_paragraph("Adres: ul. Lipowa 5/3, 00-950 Warszawa, tel. 600 100 200, e-mail jan.kowalski@poczta.pl")
    d.add_paragraph("Zalecenia przekazano Janowi Kowalskiemu.")
    d.core_properties.author = "Jan Kowalski"
    d.save(os.path.join(zr, "Kowalski_Jan_karta.docx"))
    with open(os.path.join(zr, "Nowak_wypis.txt"), "w", encoding="utf-8") as f:
        f.write(f"Pacjentka: Anna Nowak, PESEL {P_NOW}\nKontrola za miesiąc.\n")


def teksty_plikow(katalog, pomin=()):
    """[(ścieżka względna, tekst z nazwą)] wszystkich plików w katalogu."""
    from anonimizator import dokumenty as D
    wynik = []
    for kat, podk, pliki in os.walk(katalog):
        podk[:] = [x for x in podk if x not in pomin]
        for p in pliki:
            with open(os.path.join(kat, p), "rb") as f:
                dane = f.read()
            tekst = D.wszystkie_teksty_docx(dane) if p.endswith(".docx") else dane.decode("utf-8", "replace")
            wzgl = os.path.relpath(os.path.join(kat, p), katalog)
            wynik.append((wzgl, wzgl + "\n" + tekst))
    return wynik


def wycieki(pliki):
    return [(n, z) for n, t in pliki for z in ZAKAZANE if z.lower() in t.lower()]
