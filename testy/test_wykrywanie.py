# -*- coding: utf-8 -*-
"""Test warstw wykrywania na FIKCYJNYCH opiniach (porownanie\\korpus*.py), bez sieci.
Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_wykrywanie.py"""

import os
import re
import shutil
import socket
import sys
import tempfile
import time

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TU))
sys.path.insert(0, os.path.join(os.path.dirname(TU), "porownanie"))
sys.dont_write_bytecode = True


def _bez_sieci(*_a, **_k):
    raise AssertionError("program próbował połączyć się z siecią")


socket.socket.connect = _bez_sieci
socket.create_connection = _bez_sieci
socket.getaddrinfo = _bez_sieci

import korpus  # noqa: E402
import korpus_trudny  # noqa: E402
from anonimizator import dokumenty as D, warstwy, wykrywanie  # noqa: E402
from anonimizator.silnik import Silnik, RX_TOKEN  # noqa: E402

WYNIKI = []


def _brak_dll(nazwa, *_a, **_k):
    raise OSError("brak " + nazwa)


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


def ukryte(zbior):
    """Przez pełny silnik: zapis wersji dla AI, potem przywrócenie."""
    kat = tempfile.mkdtemp(prefix="anon_wykr_")
    s = Silnik(os.path.join(kat, "sejf"))
    s.zaloz("Testowe-Haslo-123!")
    wyniki = []
    try:
        for n, (tekst, zn) in enumerate(zbior.dokumenty()):
            sc = os.path.join(kat, f"d{n}.txt")
            with open(sc, "wb") as f:
                f.write(tekst.encode("utf-8"))
            a = s.analizuj(s.importuj_plik(sc)[0])
            status, wzgl, wycieki = s.zatwierdz(a)
            dla_ai = open(os.path.join(s.kat_ai, wzgl), "rb").read().decode("utf-8") if wzgl else ""
            wroc = s.przywroc_dane(dla_ai.encode("utf-8"), "x.txt")[0].decode("utf-8")
            mapa = s.mapa_zamian(a)[0]
            maska = set()
            for m in s.regex_mapy(mapa).finditer(tekst):
                maska.update(range(*m.span()))
            zakryte = {z for z in zn if all(i in maska for i in range(z[0], z[1]) if tekst[i].isalnum())}
            wyniki.append(dict(tekst=tekst, zn=zn, a=a, status=status, wycieki=wycieki, dla_ai=dla_ai,
                               wroc=wroc, zakryte=zakryte))
    finally:
        s.zablokuj()
        shutil.rmtree(kat, ignore_errors=True)
    return wyniki


def main():
    for nazwa, zbior, prog in (("zbiór s 1", korpus, 71), ("zbiór trudny", korpus_trudny, 47)):
        w = ukryte(zbior)
        wsz = [z for d in w for z in d["zn"]]
        ok = [z for d in w for z in d["zakryte"]]
        sprawdz(f"{nazwa}: ukryte {len(ok)}/{len(wsz)} (nie mniej niż {prog})", len(ok) >= prog)
        for kat in ("osoba", "zdrobnienie", "numer", "data", "id", "adres", "miejsce"):
            braki = [z[3] for d in w for z in d["zn"] if z[2] == kat and z not in d["zakryte"]]
            sprawdz(f"{nazwa}: wszystkie „{kat}” ukryte", not braki, str(braki))
        sprawdz(f"{nazwa}: każdy dokument gotowy, bez wycieków", all(d["status"] == "gotowy" for d in w),
                str([d["wycieki"] for d in w]))
        sprawdz(f"{nazwa}: w wersji dla AI nie ma ukrytych osób, numerów i dat",
                not [z[3] for d in w for z in d["zakryte"] if z[2] in ("osoba", "numer", "data", "id")
                     and re.search(r"(?<!\w)" + re.escape(z[3]) + r"(?!\w)", d["dla_ai"])])
        # przywrócenie: znaczniki znikają, identyfikatory i nazwy wracają dosłownie
        sprawdz(f"{nazwa}: po przywróceniu nie zostają znaczniki",
                not [m.group() for d in w for m in RX_TOKEN.finditer(d["wroc"])])
        braki = [z[3] for d in w for z in d["zakryte"]
                 if z[2] in ("numer", "data", "id", "adres", "miejsce", "zdrobnienie") and z[3] not in d["wroc"]]
        sprawdz(f"{nazwa}: numery, daty, adresy, miejsca i zdrobnienia wracają dosłownie", not braki, str(braki))

    # --- wybór pacjenta i patron ---
    tekst = ("Opinia o uczniu. Szkoła Podstawowa im. Leokadii Bergerowej w Płońsku.\n"
             "Brajan Kowalczyk uczęszcza do klasy czwartej. Liceum imienia Jana Pawła.\n")
    osoby, ids = wykrywanie.analizuj_tekst(tekst)
    nazwy = [o.nazwa for o in osoby]
    sprawdz("patron („im. …”) nie jest osobą", not any("Berger" in n or "Paweł" in n for n in nazwy), str(nazwy))
    sprawdz("pacjentem jest uczeń, nie patron", [o.nazwisko for o in osoby if o.glowna] == ["Kowalczyk"], str(nazwy))
    sprawdz("nazwa szkoły z patronem ukryta w całości",
            any(i.typ == "FIRMA" and "Bergerowej" in i.tekst for i in ids), str([(i.typ, i.tekst) for i in ids]))
    osoby, _ = wykrywanie.analizuj_tekst("Dotyczy: Nowak Anna. Wychowawca: pani Ewa Lis.")
    sprawdz("„Dotyczy:” wskazuje pacjenta", [o.nazwisko for o in osoby if o.glowna] == ["Nowak"],
            str([(o.nazwa, o.glowna) for o in osoby]))

    # --- numery i daty (same reguły) ---
    for napis, typ in (("214/2025/2026", "NR_DOK"), ("88/2024", "NR_DOK"), ("PS-04412", "NR_DOK"),
                       ("III Nsm 214/24", "NR_DOK"), ("PPP.4223.17.2025", "NR_DOK"),
                       ("12 listopada 2026", "DATA"), ("07.10.2025", "DATA"), ("marcu 2024", "DATA")):
        zd = {"NR_DOK": {"214/2025/2026": "Opinia nr {}", "88/2024": "orzeczenie nr {}", "PS-04412": "PWZ {}",
                         "III Nsm 214/24": "sygn. akt {}", "PPP.4223.17.2025": "Orzeczenie nr {}"}.get(napis),
              "DATA": "Zdarzyło się to {}."}[typ].format(napis)
        traf = [(i.typ, i.tekst) for i in wykrywanie.znajdz_identyfikatory(zd)]
        sprawdz(f"reguła {typ}: {napis}", (typ, napis) in traf, str(traf))
    for zd in ("Ciśnienie 140/90, puls 72.", "Iloraz 12/14 punktów w skali.", "Klasa trzecia, grupa 2."):
        traf = [(i.typ, i.tekst) for i in wykrywanie.znajdz_identyfikatory(zd)]
        sprawdz(f"bez fałszywych reguł: {zd}", not traf, str(traf))

    # --- spaCy liczy raz, a surowa warstwa dostaje to samo, co z osobnego przebiegu ---
    polanon, podsluch, _ = warstwy._zaladuj()
    potok = podsluch._nlp
    zwykly = korpus.dokumenty()[0][0]
    for opis, t in (("zwykły tekst", zwykly),
                    ("znaki niewidoczne przed nazwiskiem", "Ter\u00adapia\u200b trwa. Pani Anna Kowalska mieszka w Płocku."),
                    ("dłuższy niż jeden kawałek", (zwykly + "\n") * (120_000 // len(zwykly) + 1))):
        ile = []
        podsluch._nlp = lambda x: (ile.append(len(x)), potok(x))[1]
        podsluch.kawalki.clear()
        polanon.anonymize_sync(t)
        podsluch._nlp = potok
        w = {(t[a:b], r) for a, b, r in warstwy._surowe(t, podsluch.kawalki)}
        wzor = {(e.text, warstwy._SPACY[e.label_]) for e in potok(t).ents if e.label_ in warstwy._SPACY}
        if opis.startswith("znaki"):
            sprawdz(f"podsłuch, {opis}: pozycje w oryginale", ("Anna Kowalska", "OSOBA") in w, str(w))
        elif opis.startswith("zwykły"):
            sprawdz(f"podsłuch, {opis}: to samo co osobny przebieg", w == wzor and w, str(w ^ wzor))
        else:       # na granicy kawałków kontekst jest inny, więc wystarczy zgodność prawie pełna
            sprawdz(f"podsłuch, {opis}: ≥ 95% zgodności", len(w & wzor) >= 0.95 * len(wzor), f"{len(w & wzor)}/{len(wzor)}")
        sprawdz(f"podsłuch, {opis}: jeden przebieg", sum(ile) <= len(t), str(ile))
    podsluch.kawalki.clear()

    # --- brak modeli = błąd, nie ciche zejście do samych reguł ---
    stary, warstwy._modele = warstwy._modele, None
    oryg, warstwy.katalog_fastpdn = warstwy.katalog_fastpdn, lambda: os.path.join(TU, "nie_ma")
    try:
        wykrywanie.analizuj_tekst("Jan Kowalski")
        blad = False
    except warstwy.BrakModeli:
        blad = True
    finally:
        warstwy._modele, warstwy.katalog_fastpdn = stary, oryg
    sprawdz("brak modelu przerywa analizę", blad)

    # --- otwarcie programu: modele i karta gotowe, zanim użytkownik wrzuci plik ---
    warstwy._modele = None
    warstwy.rozgrzej()
    koniec = time.monotonic() + 60
    while warstwy._modele is None and time.monotonic() < koniec:
        time.sleep(0.05)
    sprawdz("rozgrzewka przy starcie ładuje modele bez dokumentu", warstwy._modele is not None)

    # --- FastPDN: karta NVIDIA, gdy jest; awaria karty = ten sam tekst na procesorze ---
    fast = warstwy._modele[2]
    print("     FastPDN liczy na:", "karcie" if fast.karta else "procesorze")
    if "venv_gpu" in sys.prefix:
        sprawdz("FastPDN na karcie", fast.karta and fast.karta._session.get_providers()[0] == "CUDAExecutionProvider")

    class Zepsuta:
        def entities(self, _t):
            raise RuntimeError("CUDA out of memory")

    karta, fast.karta = fast.karta, Zepsuta()
    w = fast.entities(zwykly)
    sprawdz("awaria karty: wynik z procesora", w and w == fast.procesor.entities(zwykly))
    sprawdz("awaria karty: dalej bez karty", fast.karta is None)
    fast.karta = karta
    windll, warstwy.ctypes.WinDLL = warstwy.ctypes.WinDLL, _brak_dll
    try:
        sprawdz("bez sterownika NVIDIA: procesor", warstwy._na_karcie(fast.procesor) is None)
    finally:
        warstwy.ctypes.WinDLL = windll

    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
