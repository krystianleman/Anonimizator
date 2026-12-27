# -*- coding: utf-8 -*-
"""Okna: ekran startowy, trzy tryby, reset na ekranie blokady. Uruchamiać na ukrytym pulpicie."""

import os
import shutil
import sys
import tempfile
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

baza = tempfile.mkdtemp(prefix="anon_okna_")
os.environ["APPDATA"] = os.path.join(baza, "appdata")

from anonimizator import gui  # noqa: E402
from anonimizator.reset import Reset, CZAS_RESETU  # noqa: E402
from test_reset import Atrapa  # noqa: E402
from wspolne import utworz_zrodla  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


def widzety(w):
    for d in w.winfo_children():
        yield d
        yield from widzety(d)


def napisy(app):
    return [str(w.cget("text")) for w in widzety(app) if "text" in w.keys()]


def klik(app, fragment):
    next(w for w in widzety(app) if isinstance(w, tk.Button) and fragment in w.cget("text")).invoke()
    app.update()


def jest(app, fragment):
    return any(fragment in x for x in napisy(app))


def main():
    zr, folder = os.path.join(baza, "zrodla"), os.path.join(baza, "dok")
    utworz_zrodla(zr)
    os.makedirs(folder)
    gui.zapisz_ustawienia({"folder": folder})
    for nazwa in ("showinfo", "showwarning", "showerror"):
        setattr(gui.messagebox, nazwa, lambda *a, **k: None)
    pytania = []
    gui.messagebox.askyesno = lambda *a, **k: pytania.append(a[0]) or (a[0] != "Foldery źródłowe")
    gui.filedialog.askdirectory = lambda **k: zr

    class Haslo:
        def __init__(self, *a):
            self.wynik = "Testowe-Haslo-123!"

    gui.OknoHasla = Haslo
    autostart = Atrapa()
    reset = Reset(os.path.join(baza, "appdata", "Anonimizator"), autostart)
    app = gui.Aplikacja(reset=reset)
    app.update()
    try:
        sprawdz("start: wybór metody", jest(app, "Anonimizacja (nieodwracalna)")
                and jest(app, "Pseudonimizacja (odwracalna)") and not jest(app, "Z sejfem"))

        # anonimizacja
        okna = []

        def zatwierdz_okno(w):
            app.update()
            okna.append((w.cb.winfo_ismapped(), jest(w, "Anonimizacja")))
            w.zamknij("zapisz")

        app.wait_window = zatwierdz_okno
        app.sprawdzaj.set(False)
        klik(app, "Anonimizacja (nieodwracalna)")
        sprawdz("anonimizacja: bez hasła, bez przywracania i ustawień",
                jest(app, "anonimizuj") and not jest(app, "Przywróć dane") and not jest(app, "Odblokuj"))
        app.importuj()
        sprawdz("anonimizacja: podgląd obowiązkowy mimo wyłączonej opcji, bez wyboru pacjenta",
                okna == [(0, True), (0, True)], str(okna))
        sprawdz("anonimizacja: nie ma blokady po bezczynności", app.tryb == "anon" and app.s.rej.otwarty)
        # obrazy: decyzja użytkownika
        from test_bezpieczenstwo import docx_z_obrazem
        sc = os.path.join(baza, "z_obrazem.docx")
        with open(sc, "wb") as f:
            f.write(docx_z_obrazem("x"))
        fid = app.s.importuj_plik(sc)[0]
        sprawdz("grafiki: przełącznik na ekranie anonimizacji, domyślnie włączony",
                jest(app, "Usuwaj grafiki") and app.usun_grafiki.get())
        pytan = len(pytania)
        st = app._zatwierdz(app.s.analizuj(fid), False)
        sprawdz("grafiki włączone: wersja dla AI bez pytania, wpis w dzienniku", st[0] == "gotowy" and len(pytania) == pytan
                and "usunięto grafik z wersji dla AI: 1" in app.log_txt.get("1.0", "end"), str(st))
        app.usun_grafiki.set(False)
        zwykle, tresc = gui.messagebox.askyesno, []
        gui.messagebox.askyesno = lambda *a, **k: tresc.append((a[1], k.get("default"))) and None
        nie = app._zatwierdz(app.s.analizuj(fid), False)
        gui.messagebox.askyesno = lambda *a, **k: True
        tak = app._zatwierdz(app.s.analizuj(fid), False)
        gui.messagebox.askyesno = zwykle
        app.usun_grafiki.set(True)
        sprawdz("obraz: pytanie z listą, „Nie” nie tworzy pliku, „Tak” tworzy", nie[0] == "do_decyzji" and nie[1] is None
                and tak[0] == "gotowy" and "obraz: image1.png" in tresc[0][0] and tresc[0][1] == "no", f"{nie} {tak} {tresc}")
        app._porzuc_pamiec()
        app.ekran_wyboru()

        # bez sejfu
        app.wait_window = lambda w: w.zamknij("zapisz")
        app.sprawdzaj.set(True)
        klik(app, "Pseudonimizacja")
        sprawdz("krok 2: z sejfem / bez sejfu", jest(app, "Z sejfem") and jest(app, "Bez sejfu"))
        klik(app, "Bez sejfu")
        sprawdz("bez sejfu: przywracanie jest, sejfu i ustawień brak",
                jest(app, "Przywróć dane") and not jest(app, "Zablokuj") and not hasattr(app, "nb"))
        app.importuj()
        ile = len(pytania)
        app._porzuc_pamiec()
        sprawdz("bez sejfu: przed utratą mapy program ostrzega", len(pytania) == ile + 1)
        app.ekran_wyboru()

        # z sejfem + reset
        klik(app, "Pseudonimizacja")
        klik(app, "Z sejfem")
        sprawdz("nowy sejf założony i otwarty", app.s.rej.otwarty and jest(app, "Sejf otwarty"))
        na_wierzchu = jest(app, "Usuwaj grafiki")
        app._buduj_ustawienia()
        sprawdz("z sejfem: przełącznik grafik tylko w „Ustawieniach”", not na_wierzchu and jest(app, "Usuwaj grafiki"))
        app.zamknij_ustawienia()
        app.zablokuj()
        app.update()
        sprawdz("ekran blokady: przycisk resetu", jest(app, "Zresetuj hasło"))
        klik(app, "Zresetuj hasło")
        sprawdz("reset rozpoczęty: czas i anulowanie", jest(app, "pozostało 24 h 00 min") and jest(app, "Anuluj reset")
                and autostart.wlaczony, str(napisy(app)))
        klik(app, "Anuluj reset")
        sprawdz("anulowanie z ekranu blokady", reset.stan() is None and jest(app, "Zresetuj hasło"))
        klik(app, "Zresetuj hasło")
        app.pole.insert(0, "Testowe-Haslo-123!")
        app.odblokuj()
        sprawdz("udane odblokowanie hasłem anuluje reset", reset.stan() is None and not autostart.wlaczony)
        app.zablokuj()
        klik(app, "Zresetuj hasło")
        for _ in range(CZAS_RESETU // 180):
            reset.dolicz(180)
        app.ekran_odblokowania()
        sprawdz("po 24 h: „Dokończ reset”", jest(app, "Dokończ reset"))
        klik(app, "Dokończ reset")
        sprawdz("stary sejf odłożony, nowy otwarty",
                any(x.startswith("_stary_sejf_") for x in os.listdir(folder)) and app.s.rej.otwarty
                and reset.stan() is None and app.s.dane["pliki"] == {})
        app.wyjscie()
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
