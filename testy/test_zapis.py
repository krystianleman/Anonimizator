# -*- coding: utf-8 -*-
"""Granice ukrywanych wartości, odmowa zapisu i jej poprawienie, dane świadomie odznaczone (dane fikcyjne).
Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_zapis.py"""

import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document  # noqa: E402

from anonimizator import dokumenty as D  # noqa: E402
from anonimizator.silnik import Mapa, Silnik, wzor_wartosci  # noqa: E402
from anonimizator.tryby import SilnikAnonimowy, SilnikBezSejfu  # noqa: E402
from wspolne import pesel  # noqa: E402

WYNIKI = []
BAZA = tempfile.mkdtemp(prefix="anon_zapis_")


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol != "" and not warunek else ""), flush=True)


def silnik(klasa=SilnikAnonimowy):
    return klasa(tempfile.mkdtemp(dir=BAZA))


def word(s, *akapity, zmien=None):
    """Akapit = napis albo lista kawałków. Zwraca analizę zaimportowanego dokumentu."""
    d = Document()
    for a in akapity:
        p = d.add_paragraph()
        for k in [a] if isinstance(a, str) else a:
            p.add_run(k)
    if zmien:
        zmien(d)
    sc = os.path.join(tempfile.mkdtemp(dir=BAZA), "x.docx")
    d.save(sc)
    return s.analizuj(s.importuj_plik(sc)[0])


def wynik(s, a):
    p = s.dane["pliki"][a.fid]
    with open(s.sciezka_wyniku(p), "rb") as f:
        return f.read()


def test_granice():
    import re
    for wart, tekst, jest in (
            ("12.03.2015", "ur. 12.03.2015r.", True), ("12.03.2015", "ur12.03.2015", True),
            ("12.03.2015", "112.03.2015", False), ("600100200", "tel600100200dom", True),
            ("600100200", "6001002001", False), ("ABC123456", "nrABC123456", True),
            ("Ogród", "Ogródkiem", False), ("Kowalski", "Kowalski_Jan", True), ("Kowalski", "Kowalskiego", False),
            ("12", "12mg", False), ("Jan Kowalski", "Jan \n Kowalski", True)):
        mapa = Mapa()
        mapa[wart] = "[X]"
        w_mapie = bool(Silnik.regex_mapy(mapa).search(tekst))
        sprawdz(f"granice: „{wart}” w „{tekst!r}” → {jest}, ukrywanie i kontrola zgodne",
                w_mapie == bool(re.search(wzor_wartosci(wart), tekst)) == jest)


def test_data_z_r():
    for klasa in (SilnikAnonimowy, SilnikBezSejfu):
        for kawalki in (["12.03.2015r."], ["12.03.2015", "r."], ["12.03.", "2015r."]):
            s = silnik(klasa)
            a = word(s, "Imię i nazwisko dziecka", "Jan Kowalski", "Data urodzenia", kawalki)
            st, _w, lista = s.zatwierdz(a)
            tekst = D.wszystkie_teksty_docx(wynik(s, a)) if st == "gotowy" else ""
            sprawdz(f"data z „r.” {kawalki}, {klasa.__name__}: zapisana i ukryta",
                    st == "gotowy" and "12.03" not in tekst and "2015" not in tekst, f"{st} {lista}")
    s = silnik()
    a = word(s, "Pacjent: Jan Kowalski", f"PESEL{pesel('8003121234')}oraz tel600100200dom")
    st, _w, lista = s.zatwierdz(a)
    tekst = D.wszystkie_teksty_docx(wynik(s, a)) if st == "gotowy" else ""
    sprawdz("PESEL i telefon przyklejone do liter: ukryte", st == "gotowy" and "600100200" not in tekst
            and pesel("8003121234") not in tekst, f"{st} {lista} {[(i.typ, i.tekst) for i in a.ids]}")
    # sama kontrola: gdy ukrywanie zawiedzie, jawna data nie może przejść po cichu
    s = silnik()
    a = word(s, "Pacjent: Jan Kowalski", "ur. 12.03.2015r.")
    sprawdz("kontrola widzi datę z „r.” w jednym kawałku", "12.03.2015" in s.kontrola(s.z_sejfu(a.fid), a.nazwa, a))


def test_odmowa():
    # słowo ręczne zaczyna inne słowo rozbite na kawałki: dawniej odmowa nie do poprawienia
    s = silnik()
    a = word(s, "Pacjent: Jan Kowalski", ["Ogród", "kiem opiekuje się grupa. Ogród jest duży."])
    a.ids = []              # modele biorą „Ogródkiem” za nazwisko, a tu chodzi o samą kontrolę
    a.reczne.append(("Ogród", a.pacjent))
    st, _w, lista = s.zatwierdz(a)
    tekst = D.tekst_docx(wynik(s, a)) if st == "gotowy" else ""
    sprawdz("„Ogródkiem” w dwóch kawałkach: zapis bez fałszywego wycieku", st == "gotowy" and "Ogródkiem" in tekst
            and "Ogród jest" not in tekst, f"{st} {lista} {tekst}")

    # nazwa stylu z nazwiskiem: zwykła zamiana jej nie sięga
    def styl(d):
        d.styles.add_style("Zapiecek Dolny", 1)
        d.paragraphs[-1].style = "Zapiecek Dolny"
    for klasa in (SilnikAnonimowy, SilnikBezSejfu):
        s = silnik(klasa)
        a = word(s, "Pacjent: Jan Kowalski", "Mieszka w Zapiecek Dolny od lat.", zmien=styl)
        a.reczne.append(("Zapiecek Dolny", a.pacjent))
        nowe, licznik, osoby = list(a.nowe), s.dane["licznik_n"], len(s.dane["osoby"])
        st, _w, lista = s.zatwierdz(a)
        p = s.dane["pliki"][a.fid]
        sprawdz(f"odmowa zostawia powód, a rejestr i analizę bez zmian ({klasa.__name__})",
                st == "wyciek" and lista == ["Zapiecek Dolny"] and "Zapiecek Dolny" in p["uwagi_partii"][0]
                and p["status"] == "wyciek" and list(a.nowe) == nowe and len(s.dane["osoby"]) == osoby
                and s.dane["licznik_n"] in (licznik, 0), f"{st} {lista} {p}")
        a.wymus(lista)
        st, _w, lista = s.zatwierdz(a)
        dane = wynik(s, a) if st == "gotowy" else b""
        sprawdz(f"„Ukryj to i zapisz”: zapisany, bez tekstu, otwiera się ({klasa.__name__})",
                st == "gotowy" and "Zapiecek" not in D.wszystkie_teksty_docx(dane) and "od lat." in D.tekst_docx(dane)
                and "uwagi_partii" not in s.dane["pliki"][a.fid], f"{st} {lista}")

    # osoba znana z innego dokumentu, tu rozbita na dwa akapity
    s = silnik(SilnikBezSejfu)
    s.zatwierdz(word(s, "Pacjent: Tomasz Wrzosek", f"PESEL {pesel('8003121234')}"))
    a = word(s, "Pacjent: Jan Kowalski", "Tomasz", "Wrzosek")
    a.ids, a.osoby, a.pid_osob = [], a.osoby[:1], a.pid_osob[:1]        # modele nic nie znalazły
    st, _w, lista = s.zatwierdz(a)
    a.wymus(lista)
    st2, _w, lista2 = s.zatwierdz(a)
    sprawdz("znana osoba w dwóch akapitach: odmowa, potem „Ukryj to i zapisz” działa", st == "wyciek"
            and st2 == "gotowy" and "Wrzosek" not in D.tekst_docx(wynik(s, a)), f"{st} {lista} {st2} {lista2}")

    # błąd zapisu
    s = silnik()
    a = word(s, "Pacjent: Jan Kowalski")
    zwykla = s.kontrola
    s.kontrola = lambda *x: 1 / 0
    try:
        s.zatwierdz(a)
        blad = False
    except ZeroDivisionError:
        blad = True
    s.kontrola = zwykla
    p = s.dane["pliki"][a.fid]
    sprawdz("błąd zapisu: powód zostaje, a ponowny zapis się udaje", blad and "Błąd przy zapisie" in p["uwagi_partii"][0]
            and s.zatwierdz(a)[0] == "gotowy" and "Kowalski" not in D.tekst_docx(wynik(s, a)))


def test_odznaczone():
    # telefon znany z innego dokumentu, tu świadomie odznaczony (także w innym zapisie)
    for zapis in ("600 100 200", "+48 600 100 200"):
        s = silnik(SilnikBezSejfu)
        s.zatwierdz(word(s, "Pacjent: Anna Zielińska", "tel. 600 100 200"))
        a = word(s, "Pacjent: Jan Kowalski", f"Rejestracja: tel. {zapis}")
        for i in a.ids:
            if i.typ == "TELEFON":
                i.ukryj = False
        st, _w, lista = s.zatwierdz(a)
        sprawdz(f"odznaczony telefon „{zapis}” nie blokuje i zostaje jawny", st == "gotowy"
                and zapis in D.tekst_docx(wynik(s, a)) and [x[0] for x in s.odznaczone(a)] == [zapis],
                f"{st} {lista} {s.odznaczone(a)}")
    # PESEL odznaczony: zostaje jawny, zamiast po cichu zniknąć
    for klasa in (SilnikAnonimowy, SilnikBezSejfu):
        s, nr = silnik(klasa), pesel("8003121234")
        a = word(s, "Pacjent: Jan Kowalski", f"PESEL {nr}")
        for i in a.ids:
            i.ukryj = i.typ != "PESEL"
        st, _w, lista = s.zatwierdz(a)
        sprawdz(f"odznaczony PESEL zostaje jawny ({klasa.__name__})", st == "gotowy"
                and nr in D.tekst_docx(wynik(s, a)) and "Kowalski" not in D.tekst_docx(wynik(s, a)), f"{st} {lista}")
    # osoba znana, tu odznaczona; druga osoba nadal ukryta i pilnowana
    s = silnik(SilnikBezSejfu)
    s.zatwierdz(word(s, "Pacjent: Anna Zielińska", f"PESEL {pesel('7511025682')}"))
    a = word(s, "Pacjent: Jan Kowalski", "Opinię wydała Anna Zielińska. Dziękujemy Annie Zielińskiej.")
    for o in a.osoby:
        o.ukryj = "Zieli" not in o.nazwa
    st, _w, lista = s.zatwierdz(a)
    tekst = D.tekst_docx(wynik(s, a)) if st == "gotowy" else ""
    sprawdz("odznaczona osoba: jawna, pozostałe ukryte", st == "gotowy" and "Annie Zielińskiej" in tekst
            and "Kowalski" not in tekst, f"{st} {lista} {tekst} {[o.nazwa for o in a.osoby]}")
    a = word(s, "Pacjent: Jan Kowalski", "ul. Lipowa 5, tel. 600 100 200")
    sprawdz("nic nieodznaczone: nie ma o co pytać", s.odznaczone(a) == [])
    sprawdz("kontrola nadal wykrywa ukrywane dane", {"600 100 200", "Jan Kowalski"} <= set(
        s.kontrola(s.z_sejfu(a.fid), a.nazwa, a)))
    # odznaczony fragment nie może schować przed kontrolą dłuższej ukrytej wartości, która została w wyniku
    a.osoby, a.pid_osob, a.reczne = [], [], []
    a.ids = [SimpleNamespace(tekst="Lipowa 5 Gostynin", ukryj=True), SimpleNamespace(tekst="Gostynin", ukryj=False)]
    w = s.kontrola("Adres: ul. Lipowa 5\nGostynin. Urodzony: Gostynin.".encode(), "x.txt", a)
    sprawdz("odznaczony fragment nie chowa wycieku ukrytej wartości", w == ["Lipowa 5 Gostynin"], w)
    w = s.kontrola("Urodzony: Gostynin.".encode(), "x.txt", a)
    sprawdz("sama odznaczona wartość nie jest wyciekiem", w == [], w)


if __name__ == "__main__":
    try:
        for t in (test_granice, test_data_z_r, test_odmowa, test_odznaczone):
            t()
    finally:
        shutil.rmtree(BAZA, ignore_errors=True)
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    sys.exit(0 if all(WYNIKI) else 1)
