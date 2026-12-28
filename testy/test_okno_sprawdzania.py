# -*- coding: utf-8 -*-
"""Okno sprawdzania po odmowie zapisu i praca w tle (dane fikcyjne). Uruchamiać na ukrytym pulpicie."""

import os
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

baza = tempfile.mkdtemp(prefix="anon_okno_")
os.environ["APPDATA"] = os.path.join(baza, "appdata")

from docx import Document  # noqa: E402

from anonimizator import dokumenty as D, gui, odczyt_skanow as OCR, praca  # noqa: E402
from anonimizator.przeglad import wiersze  # noqa: E402
from anonimizator.reset import Reset  # noqa: E402
from test_bezpieczenstwo import docx_z_obrazem  # noqa: E402
from test_pdf import STRONA_1, STRONA_2, do_pdf, do_skanu, zrob_docx  # noqa: E402
from test_reset import Atrapa  # noqa: E402
from wspolne import pesel  # noqa: E402

WYNIKI = []
MAKS_PRZERWA = 0.2


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol != "" and not warunek else ""), flush=True)


def widzety(w):
    for d in w.winfo_children():
        yield d
        yield from widzety(d)


def widoczny(w, fragment):
    return next((x for x in widzety(w) if isinstance(x, tk.Button) and fragment in x.cget("text") and x.winfo_ismapped()), None)


def poza_oknem(o):
    return [w.cget("text") for w in widzety(o) if isinstance(w, tk.Button) and w.winfo_manager() and (
        not w.winfo_ismapped() or w.winfo_rootx() + w.winfo_width() > o.winfo_rootx() + o.winfo_width()
        or w.winfo_rooty() + w.winfo_height() > o.winfo_rooty() + o.winfo_height()
        or w.winfo_height() < w.winfo_reqheight() or w.winfo_width() < w.winfo_reqwidth())]


class Przerwy:
    """Najdłuższa przerwa między tyknięciami pętli okna."""

    def __init__(self, app):
        self.app, self.maks, self.dziala, self.kiedy = app, 0.0, True, ""

    def __enter__(self):
        self.poprz = time.perf_counter()
        self.app.after(10, self._tik)
        return self

    def _zmierz(self):
        teraz = time.perf_counter()
        if teraz - self.poprz > self.maks:
            self.maks = teraz - self.poprz
            self.kiedy = self.app.log_txt.get("end-2l", "end").strip()[-90:]
        self.poprz = teraz

    def _tik(self):
        self._zmierz()
        if self.dziala:
            self.app.after(10, self._tik)

    def __exit__(self, *_):
        self._zmierz()
        self.dziala = False
        self.app.update()


def word(nazwa, *akapity, styl=None):
    d = Document()
    for t in akapity:
        d.add_paragraph(t)
    if styl:
        d.styles.add_style(styl, 1)
        d.paragraphs[-1].style = styl
    kat = tempfile.mkdtemp(dir=baza)
    d.save(os.path.join(kat, nazwa))
    return kat


def testy(app, pytania, odp):
    kat = {}
    gui.filedialog.askdirectory = lambda **k: kat["zr"]

    def okno(funkcja):
        """Zamiast czekać na użytkownika, prowadzi okno sprawdzania."""
        def prowadz(w):
            app.update()
            funkcja(w)
            if w.winfo_exists():
                w.destroy()
        app.wait_window = prowadz

    def wynik():
        p = next(iter(app.s.dane["pliki"].values()))
        with open(app.s.sciezka_wyniku(p), "rb") as f:
            return p, f.read()

    def nowy(tryb="anon"):
        app._porzuc_pamiec()
        app.wybrano(tryb)
        app.update()
        del pytania[:]
        odp.clear()

    # ---- odmowa: okno zostaje, poprawki też
    nowy()
    kat["zr"] = word("styl.docx", "Pacjent: Jan Kowalski", "Mieszka w Zapiecek Dolny od lat.", styl="Zapiecek Dolny")
    stan = {}

    def odmowa(w):
        w.a.reczne += [("Zapiecek Dolny", None), ("od lat", None)]
        w.odswiez()
        w.zamknij("zapisz")
        app.update()
        stan.update(jest=w.winfo_exists(), reczne=list(w.a.reczne), tresc=w.tresc_odmowy.get("1.0", "end"),
                    uwagi=[x["uwagi"] for x in wiersze(app.s)], poza=poza_oknem(w), aktywne=str(w.przyciski[3]["state"]))
        stan["guzik"] = widoczny(w, "Ukryj to i zapisz")
        if stan["guzik"]:
            stan["guzik"].invoke()
        stan["po"] = w.winfo_exists()
    okno(odmowa)
    app.importuj()
    sprawdz("odmowa: okno zostaje otwarte z poprawkami", stan["jest"] and len(stan["reczne"]) == 2
            and stan["aktywne"] == "normal", stan)
    sprawdz("odmowa: okno mówi, co zostało, a lista ma powód", "Zapiecek Dolny" in stan["tresc"]
            and "Zapiecek Dolny" in stan["uwagi"][0][0], stan)
    sprawdz("odmowa: przyciski widoczne", not stan["poza"] and stan["guzik"], stan["poza"])
    p, dane = wynik()
    tekst = D.wszystkie_teksty_docx(dane)
    sprawdz("„Ukryj to i zapisz” zapisuje i zamyka okno, obie poprawki działają", not stan["po"] and p["status"] == "gotowy"
            and "Zapiecek" not in tekst and "od lat" not in tekst, f"{stan['po']} {p}")
    sprawdz("po udanym zapisie nie ma czego poprawiać", not [x for x in wiersze(app.s) if not x["wzgl"]])

    # ---- zamknięcie okna po odmowie, potem „Sprawdź i popraw” z listy
    nowy()

    def porzuc(w):
        w.a.reczne.append(("Zapiecek Dolny", None))
        w.zamknij("zapisz")
        w.zamknij("przerwij")
    okno(porzuc)
    app.importuj()
    przed = wiersze(app.s)
    okno(lambda w: w.zamknij("przerwij"))
    app.otworz_przeglad()
    app.przeglad.tab.selection_set("0")
    app.przeglad.popraw()
    sprawdz("lista: powód nie znika po otwarciu i zamknięciu okna", przed and przed[0]["stan"] == "wyciek"
            and wiersze(app.s) == przed and "Zapiecek" in przed[0]["uwagi"][0], f"{przed} {wiersze(app.s)}")

    # ---- odznaczone dane: jedno pytanie z nazwy
    nowy()
    kat["zr"] = word("tel.docx", "Pacjent: Jan Kowalski", "Rejestracja: tel. 600 100 200, potem znów 600 100 200.")

    def odznacz(w):
        k = next(k for k, i in enumerate(w.a.ids) if i.typ == "TELEFON")
        w.przelacz_wiersz(f"i{k}")
        stan["razem"] = {i.ukryj for i in w.a.ids if i.typ == "TELEFON"}
        odp["Dane zostaną jawne"] = False
        w.zamknij("zapisz")
        stan["nie"] = (w.winfo_exists(), [x for x in pytania if x[0] == "Dane zostaną jawne"])
        odp["Dane zostaną jawne"] = True
        zwykly, w.zapis = w.zapis, lambda *a: ("blad", None, ["plik zajęty"])
        w.zamknij("zapisz")
        stan["blad"] = (w.winfo_exists(), w.tresc_odmowy.get("1.0", "end"))
        w.zapis = zwykly
        w.zamknij("zapisz")
        stan["ile"] = len([x for x in pytania if x[0] == "Dane zostaną jawne"])
    okno(odznacz)
    app.importuj()
    p, dane = wynik()
    sprawdz("odznaczone: pytanie wymienia dane, „Nie” zostawia okno", stan["nie"][0] and len(stan["nie"][1]) == 1
            and "600 100 200" in stan["nie"][1][0][1], stan["nie"])
    sprawdz("odznaczone: wszystkie wystąpienia razem", stan["razem"] == {False}, stan["razem"])
    sprawdz("błąd zapisu: okno zostaje i podaje przyczynę", stan["blad"][0] and "plik zajęty" in stan["blad"][1], stan["blad"])
    sprawdz("odznaczone: po „Tak” drugiego pytania nie ma, telefon jawny", stan["ile"] == 2 and p["status"] == "gotowy"
            and "600 100 200" in D.tekst_docx(dane), f"{stan['ile']} {p}")

    # ---- obrazy: odmowa do poprawienia w oknie
    nowy()
    kat["zr"] = tempfile.mkdtemp(dir=baza)
    Path(kat["zr"], "obraz.docx").write_bytes(docx_z_obrazem("x"))
    app.usun_grafiki.set(False)

    def obraz(w):
        odp["Obrazy i osadzone pliki"] = False
        w.zamknij("zapisz")
        app.update()
        stan["obraz"] = (w.winfo_exists(), w.tresc_odmowy.get("1.0", "end"))
        widoczny(w, "Usuń obrazy i zapisz").invoke()
    okno(obraz)
    app.importuj()
    app.usun_grafiki.set(True)
    p, dane = wynik()
    sprawdz("obrazy: „Nie” zostawia okno, „Usuń obrazy i zapisz” zapisuje bez nich", stan["obraz"][0]
            and "obraz: image1.png" in stan["obraz"][1] and p["status"] == "gotowy" and not D.obiekty_w_pliku(dane, "x.docx"),
            f"{stan['obraz']} {p}")

    # ---- odmowa bez okna (sprawdzanie wyłączone): okno otwiera się samo
    nowy("bez_sejfu")
    app.sprawdzaj.set(False)
    kat["zr"] = word("czysty.docx", "Pacjent: Jan Kowalski", "Zalecono spacery.")
    zwykla = app.s.kontrola
    app.s.kontrola = lambda *a: [] if a[2].wymuszone else ["spacery"]

    def samo(w):
        stan["samo"] = w.tresc_odmowy.get("1.0", "end")
        widoczny(w, "Ukryj to i zapisz").invoke()
    okno(samo)
    app.importuj()
    app.s.kontrola = zwykla
    sprawdz("odmowa przy wyłączonym sprawdzaniu otwiera okno z powodem", "spacery" in stan.get("samo", "")
            and "spacery" not in D.tekst_docx(wynik()[1]), stan.get("samo"))
    app.sprawdzaj.set(True)

    # ---- 20 długich uwag i mały ekran
    a = app.s.analizuj(next(iter(app.s.dane["pliki"])))
    a.uwagi = [f"Uwaga {n}: " + "bardzo długi opis wątpliwości przy tej osobie, " * 4 for n in range(20)]

    def uwagi(w):
        for rozmiar in ("1150x680", "900x480"):
            w.geometry(rozmiar)
            app.update()
            stan[rozmiar] = poza_oknem(w)
            w.pokaz_odmowe("wyciek", [f"tekst {n}" for n in range(30)])
            app.update()
            stan[rozmiar + " odmowa"] = poza_oknem(w)
        stan["tresc_uwag"] = w.uwagi.get("1.0", "end")
        stan["podglad"] = w.podglad.winfo_height()
    okno(uwagi)
    gui.OknoSprawdzania(app, app.s, a, 1, 2, None)
    for r in ("1150x680", "1150x680 odmowa", "900x480", "900x480 odmowa"):
        sprawdz(f"20 uwag, {r}: wszystkie przyciski widoczne", not stan[r], stan[r])
    sprawdz("uwagi: komplet do przewinięcia, podgląd nadal widoczny", "Uwaga 19" in stan["tresc_uwag"] and stan["podglad"] > 60,
            stan["podglad"])

    # ---- praca w tle
    watki, glowny = [], threading.get_ident()

    def powoli(*_a):
        watki.append(threading.get_ident())
        time.sleep(1.0)
        return "ok"

    def w_trakcie():
        s = app.s
        app.zablokuj()
        app.wyjscie()
        app.importuj()
        app.przywroc()
        app.popraw("nie ma takiego")
        app.otworz_przeglad()
        stan["trakcie"] = (app.s is s and s.rej.otwarty, app.stop.is_set())
    app._start_pracy("Próba")
    app.after(300, w_trakcie)
    with Przerwy(app) as pr:
        w = app._w_tle(powoli)
    app._koniec_pracy()
    sprawdz("w tle: inny wątek, okno żyje", w == "ok" and watki != [glowny] and pr.maks < MAKS_PRZERWA, pr.maks)
    sprawdz("w trakcie pracy: bez blokady, zamknięcia i drugiej operacji", stan["trakcie"] == (True, True), stan["trakcie"])
    try:
        app._w_tle(lambda: 1 / 0)
        sprawdz("wyjątek z wątku dociera do okna", False)
    except ZeroDivisionError:
        sprawdz("wyjątek z wątku dociera do okna", not app.w_tle)

    # ---- zatrzymanie odczytu skanu
    nowy()
    docx = os.path.join(baza, "skan.docx")
    zrob_docx(docx, [STRONA_1, STRONA_2])
    skan = do_skanu(do_pdf(docx))
    kat["zr"] = tempfile.mkdtemp(dir=baza)
    Path(kat["zr"], "a_skan.pdf").write_bytes(skan)
    zwykle = OCR.czytaj

    def dlugi_odczyt(obrazy, postep=None):
        postep("Odczytano stron skanu: 0 z 2")
        while True:
            time.sleep(0.05)
            praca.sprawdz_stop()
    OCR.czytaj = dlugi_odczyt
    app.after(1500, app._zatrzymaj_partie)
    t0 = time.perf_counter()
    app.importuj(hurtem=True)
    trwalo = time.perf_counter() - t0
    OCR.czytaj = zwykle
    sprawdz("„Zatrzymaj” przerywa odczyt skanu, plik zostaje na później", trwalo < 6 and not app.s.dane["pliki"]
            and not app.partia_trwa and "pozostało plików: 1" in app.przeglad.naglowek.cget("text"),
            f"{trwalo:.1f} s {app.przeglad.naglowek.cget('text')}")

    # ---- blokada po bezczynności, gdy okno czeka na użytkownika
    app._porzuc_pamiec()
    app.wybrano("sejf")
    app.update()
    kat["zr"] = word("czysty.docx", "Pacjent: Jan Kowalski", f"PESEL {pesel('8003121234')}")
    app.wait_window = lambda w: app.zablokuj(cicho=True)
    try:
        app.importuj()
        sprawdz("blokada sejfu przy otwartym oknie sprawdzania: bez błędu", not app.s.rej.otwarty and not app.partia_trwa)
    except Exception as e:
        sprawdz("blokada sejfu przy otwartym oknie sprawdzania: bez błędu", False, repr(e))
    app.s.odblokuj("Testowe-Haslo-123!")
    app.ekran_glowny()

    # ---- pomiar na prawdziwym odczycie: karta, a gdy zajęta – OCR Windows
    app.s.zablokuj()
    app.wybrano("anon")
    dluzszy = os.path.join(baza, "dluzszy.docx")
    zrob_docx(dluzszy, [STRONA_1 * 6, STRONA_2 * 8, STRONA_1 * 6])
    kat["zr"] = tempfile.mkdtemp(dir=baza)
    Path(kat["zr"], "skan.pdf").write_bytes(do_skanu(do_pdf(dluzszy)))
    okno(lambda w: w.zamknij("zapisz"))
    t0 = time.perf_counter()
    with Przerwy(app) as pr:
        app.importuj()
    dziennik = app.log_txt.get("1.0", "end")
    czym = "karta" if "Odczytano stron skanu" in dziennik else "OCR Windows"
    print(f"POMIAR ({czym}): cały import {time.perf_counter() - t0:.1f} s, najdłuższa przerwa pętli okna {pr.maks:.3f} s "
          f"[{pr.kiedy}]", flush=True)
    sprawdz(f"skan ({czym}): przerwa pętli okna < {MAKS_PRZERWA} s", pr.maks < MAKS_PRZERWA, f"{pr.maks:.3f}")
    sprawdz("skan: wersja dla AI gotowa", "✔ wersja dla AI" in dziennik, dziennik[-800:])
    sprawdz("dziennik nie zapowiada zawieszenia", "nie odpowiada" not in dziennik)


def main():
    folder = os.path.join(baza, "dok")
    os.makedirs(folder)
    gui.zapisz_ustawienia({"folder": folder, "folder_jawny": folder})
    for nazwa in ("showinfo", "showwarning", "showerror"):
        setattr(gui.messagebox, nazwa, lambda *a, **k: None)
    pytania, odp = [], {}
    gui.messagebox.askyesno = lambda *a, **k: pytania.append(a) or odp.get(a[0], a[0] != "Foldery źródłowe")

    class Haslo:
        def __init__(self, *a):
            self.wynik = "Testowe-Haslo-123!"
    gui.OknoHasla = Haslo
    app = gui.Aplikacja(reset=Reset(os.path.join(baza, "appdata", "Anonimizator"), Atrapa()))
    bledy = []
    app.report_callback_exception = lambda *e: bledy.append(repr(e[1]))
    # odśmiecanie w wątku roboczym nie może dotykać tkinter
    sys.unraisablehook = lambda u: bledy.append(f"{threading.current_thread().name}: {u.exc_value}")
    app.update()
    try:
        testy(app, pytania, odp)
        sprawdz("żadnego błędu w obsłudze okien i wątków", not bledy, bledy)
    finally:
        try:
            app.destroy()
        except tk.TclError:
            pass
        shutil.rmtree(baza, ignore_errors=True)
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
