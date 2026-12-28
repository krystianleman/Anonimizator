# -*- coding: utf-8 -*-
"""Anonimizacja bez okien i lista „Do przejrzenia” (dane fikcyjne). Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_hurtem.py
Okna otwiera tylko na ukrytym pulpicie (okna_w_tle.uruchom, bez powtórki na widocznym)."""

import ctypes
import os
import shutil
import sys
import tempfile
import tkinter as tk
from ctypes import wintypes

TU = os.path.dirname(os.path.abspath(__file__))
BAZA_PROGRAMU = os.path.dirname(TU)
NARZEDZIE = os.path.abspath(os.path.join(BAZA_PROGRAMU, "..", "..", "Zaplecze", "narzedzia", "testy_w_tle"))
sys.path.insert(0, BAZA_PROGRAMU)

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""), flush=True)


def nazwa_pulpitu():
    u32 = ctypes.WinDLL("user32")
    u32.GetThreadDesktop.restype = wintypes.HANDLE
    u32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                              ctypes.c_void_p]
    buf = ctypes.create_unicode_buffer(256)
    u32.GetUserObjectInformationW(u32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId()), 2, buf,
                                  ctypes.sizeof(buf), None)
    return buf.value


def widzety(w):
    for d in w.winfo_children():
        yield d
        yield from widzety(d)


def przycisk(okno, fragment):
    return next(w for w in widzety(okno) if isinstance(w, tk.Button) and fragment in w.cget("text"))


def pliki(katalog):
    return sorted(os.path.relpath(os.path.join(k, n), katalog) for k, _d, f in os.walk(katalog) for n in f)


def tekst_pliku(sc):
    with open(sc, encoding="utf-8") as f:
        return f.read()


def testy_okien(baza):
    os.environ["APPDATA"] = os.path.join(baza, "appdata")
    from anonimizator import gui
    from anonimizator.przeglad import PLIK_LISTY, wiersze
    from anonimizator.reset import Reset
    from anonimizator.silnik import FOLDER_AI, FOLDER_PRZEGLAD
    from test_reset import Atrapa
    from wspolne import utworz_zrodla, pesel, ZAKAZANE

    zr, folder = os.path.join(baza, "zrodla"), os.path.join(baza, "dok")
    utworz_zrodla(zr)
    with open(os.path.join(zr, "Zielinska_przeciek.txt"), "w", encoding="utf-8") as f:
        f.write(f"Pacjentka: Ewa Zielińska, PESEL {pesel('9002021234')}\nMARKER-PRZECIEK\n")
    with open(os.path.join(zr, "uszkodzony.docx"), "wb") as f:
        f.write(b"to nie jest dokument")
    os.makedirs(folder)
    gui.zapisz_ustawienia({"folder": folder, "folder_jawny": folder})

    pytania, okna = [], []
    for nazwa in ("showinfo", "showwarning", "showerror"):
        setattr(gui.messagebox, nazwa, lambda *a, **k: None)
    gui.messagebox.askyesno = lambda *a, **k: pytania.append(a[0]) or False
    gui.filedialog.askdirectory = lambda **k: zr

    class Haslo:
        def __init__(self, *a):
            self.wynik = "Testowe-Haslo-123!"

    prawdziwe_okno = gui.OknoSprawdzania

    class OknoZapisz:
        def __init__(self, rodzic, silnik, a, nr, razem, zapis, odmowa=None):
            okna.append(a.nazwa)
            self.decyzja, self.wynik = "zapisz", zapis(False, False)

    gui.OknoHasla, gui.OknoSprawdzania = Haslo, OknoZapisz

    def przeciek(s):
        """Kontrola szczelności „znajduje dane” w pliku ze znacznikiem testowym."""
        zwykla = s.kontrola
        s.kontrola = lambda wyj, nazwa, a: ["Ewa Zielińska"] if b"MARKER-PRZECIEK" in wyj else zwykla(wyj, nazwa, a)
        zwykly_import = s.importuj_plik

        def import_z_uwaga(sc, postep=lambda o: None):
            fid, nowy = zwykly_import(sc, postep)
            if "Nowak" in sc:
                s.dane["pliki"][fid]["uwagi_odczytu"] = ["Skan odczytany przez OCR: porównaj z oryginałem."]
            return fid, nowy

        s.importuj_plik = import_z_uwaga
        return zwykla

    app = gui.Aplikacja(reset=Reset(os.path.join(baza, "appdata", "Anonimizator"), Atrapa()))
    app.update()
    try:
        app.sprawdzaj.set(True)
        app.wybrano("anon")
        app.update()
        bezpieczny = gui.USTAWIENIA.startswith(baza) and app.s.folder.startswith(baza)
        sprawdz("test pracuje tylko na folderze tymczasowym", bezpieczny, f"{gui.USTAWIENIA} {app.s.folder}")
        if not bezpieczny:
            return
        zwykla_kontrola = przeciek(app.s)
        kat_ai, kat_p = os.path.join(folder, FOLDER_AI), os.path.join(folder, FOLDER_PRZEGLAD)

        przycisk(app, "jednym kliknięciem").invoke()
        app.update()
        sprawdz("jedno kliknięcie: bez okna sprawdzania i bez pytań", not okna and not pytania, f"{okna} {pytania}")
        sprawdz("nic nie trafiło do folderu dla AI", pliki(kat_ai) == [], str(pliki(kat_ai)))
        sprawdz("dwa wyniki w folderze do przejrzenia", len(pliki(kat_p)) == 2, str(pliki(kat_p)))
        sprawdz("w wynikach brak danych",
                not [z for n in pliki(kat_p) if n.endswith(".txt") for z in ZAKAZANE
                     if z in tekst_pliku(os.path.join(kat_p, n))])
        lista = wiersze(app.s, app.nieodczytane)
        stany = [w["stan"] for w in lista]
        sprawdz("lista: błąd i przeciek na górze, potem z uwagami, potem czyste",
                stany == ["wyciek", "blad", "uwaga", "czysty"], str(stany))
        sprawdz("lista: przeciek i błąd nie mają wyniku, mają powód",
                all(not w["wzgl"] and w["uwagi"] for w in lista[:2]), str(lista[:2]))
        sprawdz("lista: uwaga odczytu przy właściwym pliku",
                "Nowak" in lista[2]["zrodlo"] and "OCR" in lista[2]["uwagi"][0], str(lista[2]))
        o = app.przeglad
        sprawdz("po partii otwiera się lista z podsumowaniem",
                o and o.winfo_exists() and "gotowe do przejrzenia 2 (z uwagami: 1), nie zapisane: 2" in o.naglowek.cget("text"),
                o and o.naglowek.cget("text"))
        sprawdz("przycisk pokazuje liczbę do przejrzenia", "(2) · niezapisane: 2" in app.btn_przeglad.cget("text"),
                app.btn_przeglad.cget("text"))
        plik_listy = tekst_pliku(os.path.join(folder, PLIK_LISTY))
        sprawdz("plik listy: uwaga OCR i nazwy tylko niezapisanych",
                "OCR" in plik_listy and "Zielinska_przeciek.txt" in plik_listy and "uszkodzony.docx" in plik_listy
                and "Nowak_wypis" not in plik_listy and "karta" not in plik_listy, plik_listy)
        sprawdz("plik listy: bez wykrytych danych", "Zielińska" not in plik_listy and "Kowalsk" not in plik_listy,
                plik_listy)
        sprawdz("po partii wraca menu i nie ma okna postępu",
                not app.partia_trwa and not app.okno_partii.winfo_exists() and app.cget("menu"))

        o.tab.selection_set("0")
        app.update()
        sprawdz("niezapisany: „Otwórz wynik” i „Przejrzane” wyszarzone",
                str(przycisk(o, "Otwórz wynik")["state"]) == str(przycisk(o, "Przejrzane")["state"]) == "disabled")
        # przeciek: poprawienie z listy
        app.s.kontrola = zwykla_kontrola
        o.tab.selection_set("0")
        przycisk(o, "popraw").invoke()
        app.update()
        sprawdz("„Sprawdź i popraw” z listy: okno i zapis do folderu dla AI",
                len(okna) == 1 and len(pliki(kat_ai)) == 1
                and [w["stan"] for w in o.lista] == ["blad", "uwaga", "czysty"], f"{okna} {pliki(kat_ai)}")

        # przejrzane
        o.zaznacz_wszystkie()
        app.update()      # przyciski reagują na zaznaczenie
        przycisk(o, "Przejrzane").invoke()
        app.update()
        sprawdz("„Przejrzane”: wyniki w folderze dla AI, folder do przejrzenia znika",
                len(pliki(kat_ai)) == 3 and not os.path.exists(kat_p), f"{pliki(kat_ai)} {pliki(kat_p)}")
        sprawdz("na liście zostaje tylko nieodczytany", [w["stan"] for w in o.lista] == ["blad"],
                str([w["stan"] for w in o.lista]))

        # ponownie ten sam folder: gotowych nie powtarza
        app.importuj(hurtem=True)
        sprawdz("drugi raz: nic nie dubluje", len(pliki(kat_ai)) == 3 and not os.path.exists(kat_p)
                and "przetworzone już wcześniej: 3" in app.przeglad.naglowek.cget("text"),
                app.przeglad.naglowek.cget("text"))

        # po ponownym uruchomieniu programu (pamięć pusta) pliki w folderze nadal są na liście
        app._porzuc_pamiec()
        app.wybrano("anon")
        app.importuj(hurtem=True)
        przed = pliki(kat_p)
        app._porzuc_pamiec()
        app.wybrano("anon")
        app.otworz_przeglad()
        sprawdz("po restarcie: pliki z wcześniejszej partii na liście",
                sorted(w["wzgl"] for w in app.przeglad.lista) == przed and len(przed) == 3
                and {w["stan"] for w in app.przeglad.lista} == {"dawny"}, f"{przed} {app.przeglad.lista}")
        sprawdz("numery nie powtarzają plików już zapisanych", not set(przed) & set(pliki(kat_ai)),
                f"{przed} {pliki(kat_ai)}")
        app.przeglad.zaznacz_wszystkie()
        app.update()
        app.przeglad.przejrzane()
        sprawdz("po restarcie też można oznaczyć jako przejrzane", len(pliki(kat_ai)) == 6, str(pliki(kat_ai)))

        # zatrzymanie w połowie partii
        app._porzuc_pamiec()
        app.wybrano("anon")
        zwykly = app.s.analizuj
        app.s.analizuj = lambda fid: app._zatrzymaj_partie() or zwykly(fid)
        app.importuj(hurtem=True)
        sprawdz("„Zatrzymaj”: kończy bieżący plik i mówi, ile zostało",
                "pozostało plików:" in app.przeglad.naglowek.cget("text") and len(pliki(kat_p)) == 1,
                f"{app.przeglad.naglowek.cget('text')} {pliki(kat_p)}")
        app._porzuc_pamiec()
        shutil.rmtree(kat_p, ignore_errors=True)

        # pseudonimizacja: imiennik bez PESEL nie wyskakuje pytaniem; stan z sejfem przeżywa blokadę
        zr2 = os.path.join(baza, "zrodla2")
        os.makedirs(zr2)
        for n, tresc in (("a.txt", "Obserwacja pierwsza."), ("b.txt", "Obserwacja druga.")):
            with open(os.path.join(zr2, n), "w", encoding="utf-8") as f:
                f.write(f"Pacjent: Piotr Wiśniewski\n{tresc}\n")
        gui.filedialog.askdirectory = lambda **k: zr2
        app.wybrano("sejf")
        app.update()
        del okna[:], pytania[:]
        przycisk(app, "jednym kliknięciem").invoke()
        app.update()
        lista = wiersze(app.s, app.nieodczytane)
        foldery = {os.path.dirname(w["wzgl"]) for w in lista if w["wzgl"]}
        sprawdz("imiennik: bez pytania, ta sama osoba i uwaga na liście",
                not okna and not pytania and len(foldery) == 1
                and any("ta sama osoba" in u for w in lista for u in w["uwagi"]), f"{pytania} {foldery} {lista}")
        sprawdz("z sejfem: lewy panel pokazuje „NIEPRZEJRZANE”",
                any("NIEPRZEJRZANE" in str(app.drz_l.item(d, "values")) for r in app.drz_l.get_children()
                    for d in app.drz_l.get_children(r)))
        app.zablokuj()
        app.update()
        app.s.odblokuj("Testowe-Haslo-123!")
        app.ekran_glowny()
        sprawdz("z sejfem: po zablokowaniu lista i uwagi zostają",
                wiersze(app.s) == lista, f"{wiersze(app.s)}")

        # prawdziwe okno listy mieści przyciski także w najmniejszym rozmiarze
        app.otworz_przeglad()
        o = app.przeglad
        o.geometry("900x450")
        app.update()
        poza = [w.cget("text") for w in widzety(o) if isinstance(w, tk.Button)
                and (w.winfo_rootx() + w.winfo_width() > o.winfo_rootx() + o.winfo_width()
                     or w.winfo_rooty() + w.winfo_height() > o.winfo_rooty() + o.winfo_height()
                     or w.winfo_width() < w.winfo_reqwidth())]
        sprawdz("okno listy 900×450: wszystkie przyciski widoczne", not poza, str(poza))
        gui.OknoSprawdzania = prawdziwe_okno
        app.wyjscie()
    finally:
        try:
            app.destroy()
        except tk.TclError:
            pass


def testy_silnika(baza):
    from anonimizator.tryby import SilnikAnonimowy, FOLDER_ANON
    from wspolne import utworz_zrodla

    zr, folder = os.path.join(baza, "zr_silnik"), os.path.join(baza, "silnik")
    utworz_zrodla(zr)
    s = SilnikAnonimowy(folder)
    sc = s.zbierz_pliki([zr])[0][0]
    fid = s.importuj_plik(sc)[0]
    st, wzgl, _ = s.zatwierdz(s.analizuj(fid), do_przejrzenia=True)
    p = s.dane["pliki"][fid]
    sprawdz("silnik: wynik bez sprawdzania poza folderem dla AI",
            st == "gotowy" and s.sciezka_wyniku(p).startswith(s.kat_przegladu)
            and not os.path.exists(os.path.join(s.kat_ai, wzgl)) and s.nieprzejrzane() == [wzgl], f"{st} {wzgl}")
    st2, wzgl2, _ = s.zatwierdz(s.analizuj(fid))
    sprawdz("silnik: zapis po sprawdzeniu zastępuje nieprzejrzany",
            st2 == "gotowy" and s.nieprzejrzane() == [] and os.path.isfile(os.path.join(s.kat_ai, wzgl2)), str(wzgl2))
    fid2 = s.importuj_plik(s.zbierz_pliki([zr])[0][1])[0]
    wzgl3 = s.zatwierdz(s.analizuj(fid2), do_przejrzenia=True)[1]
    zajety = os.path.join(s.kat_ai, wzgl3)
    with open(zajety, "w", encoding="utf-8") as f:
        f.write("ręczna kopia")
    nowa = s.oznacz_przejrzany(wzgl3)
    sprawdz("silnik: przeniesienie nie nadpisuje pliku o tej samej nazwie",
            nowa != wzgl3 and tekst_pliku(zajety) == "ręczna kopia" and s.dane["pliki"][fid2]["dla_ai"] == nowa
            and not s.dane["pliki"][fid2]["do_przejrzenia"] and os.path.dirname(nowa) == FOLDER_ANON, nowa)


def na_pulpicie():
    if os.path.isdir(NARZEDZIE) and not nazwa_pulpitu().startswith("ClaudeTesty"):
        print("FAIL: to nie jest ukryty pulpit – przerywam przed otwarciem okien:", nazwa_pulpitu())
        return 1
    baza = tempfile.mkdtemp(prefix="anon_hurtem_")
    try:
        testy_silnika(baza)
        testy_okien(baza)
    finally:
        shutil.rmtree(baza, ignore_errors=True)
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if WYNIKI and all(WYNIKI) else 1


def main():
    if "--na-pulpicie" in sys.argv or not os.path.isdir(NARZEDZIE):
        return na_pulpicie()
    sys.path.insert(0, NARZEDZIE)
    import okna_w_tle
    r = okna_w_tle.uruchom([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--na-pulpicie"],
                           cwd=BAZA_PROGRAMU, timeout=600)
    print(r.stdout + r.stderr[-3000:])
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
