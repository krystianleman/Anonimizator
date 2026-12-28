# -*- coding: utf-8 -*-
"""Okno programu Anonimizator (tkinter)."""

import json
import os
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

from . import praca, proces_modeli, tymczasowe
from . import WERSJA
from .reset import Reset, odloz_sejf, opis_czasu
from .tryby import SilnikBezSejfu, SilnikAnonimowy, FOLDER_ANON
from .przeglad import OknoPrzegladu, dopisz_do_listy, wiersze
from .krypto import (BledneHaslo, dyski_wymienne, klucz_na_kod, kod_na_klucz, wczytaj_klucz,
                     zapisz_klucz_na_pendrive, znajdz_pendrive_z_kluczem, PLIK_KLUCZA)
from .silnik import POWODY_ODMOWY, Silnik, ZDANIE_DLA_AI, BEZ_PACJENTA, PRZETWORZONE, FOLDER_PRZEGLAD

USTAWIENIA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Anonimizator", "ustawienia.json")
BLOKADA_MIN = 10
MIN_HASLO = 12

CZERWONY_TLO, CZERWONY = "#fdecea", "#b71c1c"
ZIELONY_TLO, ZIELONY = "#e8f5e9", "#1b5e20"
RX_W_PODGLADZIE = re.compile(r"\[[A-Z_]+_N?\d{1,5}(?:_\d+)?(?:[+-]\d+[dm])?(?::\w+)?\]")
FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_DUZY = ("Segoe UI", 13, "bold")

POMOC_PENDRIVE = """JAK PRZECHOWYWAĆ PENDRIVE'Y Z KLUCZEM AWARYJNYM

Pendrive nie potrzebuje stałego zasilania – dane trzyma w komórkach pamięci, które
powoli tracą ładunek. Zwykły pendrive przechowywany bez prądu trzyma dane zwykle kilka lat,
w cieple krócej. Dlatego:

1. Odświeżaj co 6–12 miesięcy: włóż pendrive, zakładka „Ustawienia → Sprawdź pendrive".
   Program odczyta klucz, sprawdzi, że nadal otwiera sejf, i zapisze go od nowa
   (świeży zapis = pełny ładunek komórek). Zrób to na TYM komputerze z programem –
   klucz nie musi trafiać na żaden inny sprzęt.
2. Kupuj pendrive'y markowe, najlepiej „przemysłowe" (SLC/pSLC) – dłużej trzymają dane.
3. Przechowuj w chłodzie i suchości (szuflada, sejf), z dala od magnesów i słońca.
4. Dwa pendrive'y w DWÓCH różnych miejscach (np. sejf w domu i skrytka/zaufana osoba) –
   pożar czy kradzież w jednym miejscu nie zabiera obu.
5. Trzecia kopia na papierze: „Ustawienia → Kod papierowy". Papier w kopercie
   nie traci danych i nie da się go zhakować przez sieć.
6. Opisz kopertę neutralnie (bez słów „hasło", „pacjenci").
7. Zgubiony pendrive? Od razu „Ustawienia → Lista kluczy → Unieważnij" – od tej
   chwili ten pendrive nic nie otwiera. Potem zrób nowy.

UWAGA: kto ma pendrive z kluczem i pliki sejfu, może otworzyć sejf bez hasła.
Dlatego pendrive'y trzymaj tak jak oryginały dokumentacji – pod kluczem."""

POMOC_HURTEM = f"""
BEZ OKIEN: przycisk „⚡ … wszystko jednym kliknięciem” robi całą partię bez podglądu każdego pliku. Wyniki trafiają
do folderu „{FOLDER_PRZEGLAD}” (nie do folderu dla AI). Po partii program pokazuje listę:
co gotowe, co ma uwagi i czego nie zapisał. Przeczytane pliki przenosisz przyciskiem „Przejrzane” do folderu dla AI."""

POMOC_OBIEG = f"""JAK TO DZIAŁA

1. „Dodaj foldery źródłowe" – wskazujesz foldery z dokumentami pacjentów (Word .docx/.doc, arkusze .ods/.xlsx, tekst .txt/.md, PDF także skany).
   Program kopiuje każdy plik do SEJFU (zaszyfrowany), wykrywa dane osobowe i tworzy wersję
   bez danych w folderze „2_Dla_AI", w podfolderze na każdego pacjenta (PACJENT_xxxx).
2. Do modelu językowego wskazujesz folder jednego pacjenta – ma wtedy pełną historię tej osoby.
   Do polecenia dołącz zdanie z przycisku „Kopiuj zdanie dla AI".
3. Odpowiedź modelu (Word, arkusz lub tekst) zapisz do folderu „3_Od_AI" – najlepiej do podfolderu
   PACJENT_xxxx – i kliknij „Przywróć dane". Gotowy dokument trafia do sejfu (lewa strona okna);
   stamtąd „Zapisz kopię jako…" do dokumentacji. Wstawione dane są zaznaczone na żółto – przejrzyj
   je (np. odmianę nazwiska) i usuń zaznaczenie w Wordzie.

FORMAT WEJŚCIOWY = WYJŚCIOWY: plik .docx/.doc/.ods/.xlsx/.txt/.md daje wersję dla AI w TYM SAMYM formacie,
   a gotowy dokument po przywróceniu danych ma format ORYGINAŁU – także gdy model odda inny format
   (np. .docx zamiast .doc). Formaty .doc i .xlsx program przetwarza przez konwersję (LibreOffice),
   więc wygląd może się nieznacznie różnić od oryginału. W .xlsx wstawione dane mają żółte tło komórki.
   PDF jest wyjątkiem: powstaje z niego Word (.docx) z samym tekstem, bez obrazów, pieczątek i podpisów. Skany czyta OCR:
   Surya na karcie, jeśli ją pobrano (github.com/krystianleman/Anonimizator, „Skany i OCR”), inaczej słabszy OCR Windows.
   Dokument ze skanu zawsze porównaj z oryginałem – źle odczytane nazwisko nie zostanie ukryte.
GRAFIKI (logo, zdjęcia, pieczątki, znaki wodne) program domyślnie usuwa z wersji dla AI, więc nie ma ich też
   w gotowym dokumencie po przywróceniu danych. Przełącznik: „Ustawienia”.

Ten sam pacjent ma zawsze ten sam znacznik. Lewa (czerwona) część okna = prawdziwe dane,
prawa (zielona) = to, co wolno pokazać AI. Program blokuje się po {BLOKADA_MIN} min bezczynności."""


POMOC_BEZ_SEJFU = """PSEUDONIMIZACJA BEZ SEJFU (odwracalna tylko do zamknięcia programu)

1. „Dodaj foldery źródłowe" – program tworzy wersje bez danych w „2_Dla_AI". Oryginały nie są
   kopiowane, a mapa znaczników istnieje tylko w pamięci.
2. Odpowiedź modelu zapisz do „3_Od_AI" i kliknij „Przywróć dane". Gotowy dokument (z prawdziwymi
   danymi, NIEZASZYFROWANY) trafia do „4_Gotowe (dane osobowe)".
3. Po zamknięciu programu przywrócenie danych nie jest już możliwe. Ten sam pacjent dostanie
   następnym razem nowy znacznik."""

POMOC_ANON = f"""ANONIMIZACJA (nieodwracalna)

1. „Wybierz foldery i anonimizuj" – każdy dokument dostaje podgląd do zatwierdzenia
   (bez podglądów: przycisk ⚡, opis niżej).
2. Wyniki są w „2_Dla_AI\\{FOLDER_ANON}" pod neutralnymi nazwami (dokument_001…).
3. Numeracja osób ([OSOBA_1]…) zaczyna się od nowa w każdym dokumencie. Żadna mapa nie jest
   zapisywana – danych nie da się przywrócić.

Wykrywanie nie jest nieomylne: przeczytaj podgląd (zawody, zdarzenia i numery klas często zostają).
Pliki źródłowe pozostają nietknięte."""


def wczytaj_ustawienia():
    try:
        with open(USTAWIENIA, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def zapisz_ustawienia(d):
    os.makedirs(os.path.dirname(USTAWIENIA), exist_ok=True)
    with open(USTAWIENIA, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


# ============================================================ okna pomocnicze

class OknoHasla(tk.Toplevel):
    """Nowe hasło wpisane dwa razy."""

    def __init__(self, rodzic, tytul, opis):
        super().__init__(rodzic)
        self.title(tytul)
        self.wynik = None
        self.resizable(False, False)
        tk.Label(self, text=opis, font=FONT, justify="left", wraplength=420).pack(padx=16, pady=(14, 8))
        f = tk.Frame(self)
        f.pack(padx=16)
        tk.Label(f, text="Hasło:", font=FONT).grid(row=0, column=0, sticky="e", pady=3)
        tk.Label(f, text="Powtórz hasło:", font=FONT).grid(row=1, column=0, sticky="e", pady=3)
        self.h1 = tk.Entry(f, show="•", width=32, font=FONT)
        self.h2 = tk.Entry(f, show="•", width=32, font=FONT)
        self.h1.grid(row=0, column=1, padx=6)
        self.h2.grid(row=1, column=1, padx=6)
        self.info = tk.Label(self, text=f"Minimum {MIN_HASLO} znaków. Najlepiej kilka słów, np. „zielony-rower-pod-lipą-7”.",
                             font=("Segoe UI", 9), fg="#555", wraplength=420, justify="left")
        self.info.pack(padx=16, pady=6)
        tk.Button(self, text="Zapisz hasło", font=FONT_B, command=self.ok, width=18).pack(pady=(0, 14))
        self.h1.focus_set()
        self.bind("<Return>", lambda e: self.ok())
        self.transient(rodzic)
        self.grab_set()
        rodzic.wait_window(self)

    def ok(self):
        a, b = self.h1.get(), self.h2.get()
        if len(a) < MIN_HASLO:
            self.info.config(text=f"Hasło za krótkie – minimum {MIN_HASLO} znaków.", fg=CZERWONY)
            return
        if a != b:
            self.info.config(text="Hasła się różnią.", fg=CZERWONY)
            return
        self.wynik = a
        self.destroy()


class OknoSprawdzania(tk.Toplevel):
    """Lista wykrytych danych do zatwierdzenia + podgląd tekstu dla AI.

    zapis(pomin, bez_grafik, okno) -> (status, ścieżka, lista) robi właściwy zapis (w tle). Okno zamyka się dopiero po udanym
    zapisie; po odmowie zostaje z poprawkami użytkownika i pokazuje, co przeszkadza.
    odmowa: (status, lista) zapisu, który nie udał się jeszcze przed otwarciem okna."""

    def __init__(self, rodzic, silnik: Silnik, analiza, nr, razem, zapis, odmowa=None):
        super().__init__(rodzic)
        self.s, self.a, self.zapis = silnik, analiza, zapis
        self.decyzja = "przerwij"
        self.wynik = None               # ostatni wynik zapisu: (status, ścieżka, lista)
        self.zapisuje = False
        self.potwierdzone = set()       # odznaczone dane, o które program już zapytał
        self.do_ukrycia = []
        self.title(f"Sprawdź dokument ({nr}/{razem}): {analiza.nazwa}")
        self.geometry("1150x680")
        self.minsize(900, 480)
        self._kopia = (list(analiza.pid_osob), dict(analiza.nowe), analiza.pacjent)

        # przyciski i komunikat o odmowie pakowane przed resztą: przy małym oknie kurczy się lista, nie one
        dol = tk.Frame(self)
        dol.pack(side="bottom", fill="x", padx=10, pady=10)
        self.przyciski = [
            tk.Button(dol, text="➕ Dodaj tekst do ukrycia…", font=FONT, command=self.dodaj),
            tk.Button(dol, text="Przerwij import" if razem > 1 else "Zamknij bez zapisu", font=FONT,
                      command=lambda: self.zamknij("przerwij")),
            tk.Button(dol, text="Pomiń ten dokument", font=FONT, command=lambda: self.zamknij("pomin")),
            tk.Button(dol, text="✔ Zapisz wersję dla AI", font=FONT_B, bg=ZIELONY_TLO,
                      command=lambda: self.zamknij("zapisz"))]
        self.przyciski[0].pack(side="left")
        for w in self.przyciski[1:]:
            w.pack(side="right", padx=(6, 0))
        self.stan_zapisu = tk.Label(dol, font=FONT_B, fg="#555")
        self.stan_zapisu.pack(side="left", padx=12)

        self.ramka_odmowy = tk.Frame(self, bg=CZERWONY_TLO, highlightbackground=CZERWONY, highlightthickness=1)
        self.btn_ukryj = tk.Button(self.ramka_odmowy, font=FONT_B, command=self.napraw)
        self.tresc_odmowy = self._przewijany(self.ramka_odmowy, CZERWONY_TLO, CZERWONY)

        gora = tk.Frame(self)
        gora.pack(fill="x", padx=10, pady=8)
        anonimowo = getattr(silnik, "anonimowy", False)
        tk.Label(gora, text="Anonimizacja – przeczytaj podgląd przed zapisem." if anonimowo
                 else "Pacjent tego dokumentu:", font=FONT_B).pack(side="left")
        self.opcje = []
        if analiza.pacjent:
            self.opcje.append((f"wykryty: {silnik.nazwa_osoby(analiza.pacjent, analiza)}  "
                               f"{silnik.osoba(analiza.pacjent, analiza)['token']}"
                               + ("  (NOWY)" if analiza.pacjent in analiza.nowe else ""), "wykryty"))
        self.opcje.append(("— bez pacjenta (dokument ogólny) —", None))
        if analiza.pacjent in analiza.pid_osob and analiza.pacjent not in analiza.nowe:
            self.opcje.append(("— nowy pacjent (inna osoba o tym samym imieniu i nazwisku) —", "nowy"))
        for pid, nazwa, tok in silnik.pacjenci():
            if pid != analiza.pacjent:
                self.opcje.append((f"{nazwa}  {tok}", pid))
        self.cb = ttk.Combobox(gora, values=[o[0] for o in self.opcje], state="readonly", width=60, font=FONT)
        self.cb.current(0)
        if not anonimowo:
            self.cb.pack(side="left", padx=8)
        self.cb.bind("<<ComboboxSelected>>", self.zmiana_pacjenta)
        if analiza.uwagi:
            ramka = tk.Frame(self)
            ramka.pack(fill="x", padx=10)
            self.uwagi = self._przewijany(ramka, self.cget("bg"), "#b23c00")
            self._wpisz(self.uwagi, "\n".join("⚠ " + u for u in analiza.uwagi))

        srodek = tk.PanedWindow(self, orient="horizontal", sashwidth=6)
        srodek.pack(fill="both", expand=True, padx=10, pady=6)
        lewa = tk.LabelFrame(srodek, text=" Wykryte dane – kliknij wiersz, aby włączyć/wyłączyć ukrywanie ",
                             font=FONT_B, fg=CZERWONY)
        self.drzewo = ttk.Treeview(lewa, columns=("u", "typ", "tekst", "tok"), show="headings", height=20)
        for k, t, w in (("u", "Ukryć", 55), ("typ", "Rodzaj", 90), ("tekst", "W dokumencie", 230),
                        ("tok", "Znacznik dla AI", 160)):
            self.drzewo.heading(k, text=t)
            self.drzewo.column(k, width=w, anchor="w")
        tk.Label(lewa, text="Podwójne kliknięcie osoby = popraw imię i nazwisko (forma podstawowa).",
                 font=("Segoe UI", 9), fg="#555").pack(side="bottom", anchor="w", padx=4)
        self.drzewo.pack(fill="both", expand=True, padx=4, pady=4)
        self.drzewo.bind("<ButtonRelease-1>", self.przelacz)
        self.drzewo.bind("<Double-1>", self.popraw_osobe)
        srodek.add(lewa, width=560)
        prawa = tk.LabelFrame(srodek, text=" Podgląd: tak zobaczy to AI ", font=FONT_B, fg=ZIELONY)
        self.podglad = tk.Text(prawa, wrap="word", font=("Consolas", 10), bg=ZIELONY_TLO)
        self.podglad.pack(fill="both", expand=True, padx=4, pady=4)
        self.podglad.tag_config("tok", foreground=ZIELONY, font=("Consolas", 10, "bold"))
        srodek.add(prawa)

        self.odswiez()
        if odmowa:
            self.pokaz_odmowe(*odmowa)
        self.protocol("WM_DELETE_WINDOW", lambda: self.zamknij("przerwij"))
        self.transient(rodzic)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        rodzic.wait_window(self)

    @staticmethod
    def _przewijany(ramka, tlo, kolor):
        """Krótki tekst z paskiem przewijania; najwyżej 4 wiersze."""
        t = tk.Text(ramka, height=1, wrap="word", font=FONT_B, bg=tlo, fg=kolor, relief="flat", state="disabled")
        pasek = ttk.Scrollbar(ramka, command=t.yview)
        t.config(yscrollcommand=pasek.set)
        pasek.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True, padx=4, pady=2)
        return t

    def _wpisz(self, t, tekst):
        t.config(state="normal")
        t.delete("1.0", "end")
        t.insert("1.0", tekst)
        wierszy = sum(1 + len(w) // 130 for w in tekst.split("\n"))
        t.config(state="disabled", height=min(4, wierszy))

    # ---------------- zapis ----------------
    def zamknij(self, decyzja):
        if self.zapisuje:
            return
        if decyzja == "zapisz" and not self._pytanie_o_odznaczone():
            return
        if decyzja in ("zapisz", "pomin"):
            self._zapisz(decyzja)
            return
        self.decyzja = decyzja
        self.destroy()

    def _pytanie_o_odznaczone(self):
        """Dane zostawione świadomie: jedno pytanie, z nazwy. Nowe pytanie tylko o nowo odznaczone."""
        jawne = [opis for opis, _formy in self.s.odznaczone(self.a)]
        if set(jawne) <= self.potwierdzone:
            return True
        if not messagebox.askyesno(
                "Dane zostaną jawne", "Te dane są odznaczone, więc AI je zobaczy:\n\n• " + "\n• ".join(jawne[:15])
                + (f"\n…i jeszcze {len(jawne) - 15}" if len(jawne) > 15 else "")
                + "\n\nZapisać mimo to?", icon="warning", default="no", parent=self):
            return False
        self.potwierdzone |= set(jawne)
        return True

    def _zapisz(self, decyzja, bez_grafik=False):
        self._zajete(True)
        try:
            self.wynik = self.zapis(decyzja == "pomin", bez_grafik, self)
        except Exception as e:
            self.wynik = ("blad", None, [str(e)])
        finally:
            if self.winfo_exists():
                self._zajete(False)
        if not self.winfo_exists():
            return
        if self.wynik[0] in ("gotowy", "pominiety"):
            self.decyzja = decyzja
            self.destroy()
        else:
            self.pokaz_odmowe(self.wynik[0], self.wynik[2])

    def _zajete(self, tak):
        self.zapisuje = tak
        for w in (*self.przyciski, self.btn_ukryj):
            w.config(state="disabled" if tak else "normal")
        self.cb.config(state="disabled" if tak else "readonly")
        self.stan_zapisu.config(text="Zapisuję i sprawdzam…" if tak else "")

    def pokaz_odmowe(self, status, lista):
        """Co przeszkodziło w zapisie i co można z tym zrobić bez wychodzenia z okna."""
        self.wynik = self.wynik or (status, None, lista)
        self.do_ukrycia, przycisk = [], None
        if status == "wyciek":
            nadal = [x for x in lista if x in self.a.wymuszone]
            if len(nadal) < len(lista):
                self.do_ukrycia, przycisk = list(lista), "Ukryj to i zapisz"
            tekst = "NIE zapisano – w wyniku zostały dane:\n" + "\n".join("• " + x for x in lista)
            if nadal:
                tekst += ("\nTych danych nie da się ukryć automatycznie (np. nazwa pliku wstawionego do dokumentu): "
                          + ", ".join(nadal) + ". Usuń je w oryginale i zaimportuj go ponownie.")
        elif status == "do_decyzji":
            tekst = ("NIE zapisano – program nie sprawdza obrazów i osadzonych plików:\n" + "\n".join("• " + x for x in lista)
                     + "\nKliknij „Zapisz wersję dla AI” i potwierdź, że nie ma na nich danych.")
            if self.s.bez_grafik_czysty(self.a.fid):
                przycisk = "Usuń obrazy i zapisz"
        else:
            tekst = ("NIE zapisano – błąd: " + " ".join(lista)
                     + "\nTwoje poprawki zostają. Usuń przyczynę (np. zamknij plik w Wordzie) i kliknij „Zapisz wersję dla AI”.")
        self._wpisz(self.tresc_odmowy, tekst)
        self.btn_ukryj.pack_forget()
        if przycisk:
            self.btn_ukryj.config(text=przycisk)
            self.btn_ukryj.pack(side="right", padx=8, pady=6, before=self.tresc_odmowy)
        self.ramka_odmowy.pack(side="bottom", fill="x", padx=10, after=self.przyciski[0].master)

    def napraw(self):
        """„Ukryj to i zapisz” albo „Usuń obrazy i zapisz”."""
        if self.zapisuje:
            return
        if self.do_ukrycia:
            self.a.wymus(self.do_ukrycia)
            self.odswiez()
        if self._pytanie_o_odznaczone():
            self._zapisz("zapisz", bez_grafik=not self.do_ukrycia)

    def zmiana_pacjenta(self, _e=None):
        wybor = self.opcje[self.cb.current()][1]
        pid_osob, nowe, pacjent = self._kopia
        self.a.pid_osob, self.a.nowe, self.a.pacjent = list(pid_osob), dict(nowe), pacjent
        if wybor is None:
            self.a.pacjent = None
        elif wybor == "nowy":
            self.s.rozdziel(self.a, self.a.pid_osob.index(self.a.pacjent))
        elif wybor != "wykryty":
            self.s.ustaw_pacjenta(self.a, wybor)
        self.odswiez()

    def odswiez(self):
        tekst, mapa = self.s.podglad(self.a)
        self.drzewo.delete(*self.drzewo.get_children())
        for k, o in enumerate(self.a.osoby):
            tok = self.s.osoba(self.a.pid_osob[k], self.a)["token"]
            self.drzewo.insert("", "end", iid=f"o{k}", values=(
                "✔" if o.ukryj else "✘", o.rola.capitalize(),
                f"{o.nazwa}  ({len(o.wzmianki)}×)", tok if o.ukryj else "— zostaje jawnie —"))
        for k, i in enumerate(self.a.ids):
            self.drzewo.insert("", "end", iid=f"i{k}", values=(
                "✔" if i.ukryj else "✘", i.typ, i.tekst, mapa.get(i.tekst, "") if i.ukryj else "— zostaje jawnie —"))
        for k, (t, _pid) in enumerate(self.a.reczne):
            self.drzewo.insert("", "end", iid=f"r{k}", values=("✔", "dodane", t, mapa.get(t.strip(), "")))
        self.podglad.config(state="normal")
        self.podglad.delete("1.0", "end")
        self.podglad.insert("1.0", tekst)
        for nr, wiersz in enumerate(tekst.split("\n"), 1):
            for m in RX_W_PODGLADZIE.finditer(wiersz):
                self.podglad.tag_add("tok", f"{nr}.{m.start()}", f"{nr}.{m.end()}")
        self.podglad.config(state="disabled")

    def przelacz(self, e):
        if self.zapisuje or self.drzewo.identify_region(e.x, e.y) != "cell":
            return
        iid = self.drzewo.identify_row(e.y)
        if not iid:
            return
        self.przelacz_wiersz(iid)

    def przelacz_wiersz(self, iid):
        k = int(iid[1:])
        if iid[0] == "o":
            self.a.osoby[k].ukryj = not self.a.osoby[k].ukryj
        elif iid[0] == "i":
            nowy = not self.a.ids[k].ukryj
            for i in self.a.ids:        # ukrywanie działa na tekst, więc wszystkie jego wystąpienia idą razem
                if i.tekst == self.a.ids[k].tekst:
                    i.ukryj = nowy
        elif iid[0] == "r":
            self.a.wymuszone.discard(self.a.reczne.pop(k)[0])
        self.odswiez()

    def popraw_osobe(self, e):
        iid = self.drzewo.identify_row(e.y)
        if self.zapisuje or not iid or iid[0] != "o":
            return
        k = int(iid[1:])
        o = self.a.osoby[k]
        nowa = simpledialog.askstring("Popraw osobę", "Imię i nazwisko w mianowniku (np. Jan Kowalski):",
                                      initialvalue=o.nazwa, parent=self)
        if not nowa or not nowa.strip():
            return
        cz = nowa.split()
        o.imie, o.nazwisko = (cz[0], " ".join(cz[1:])) if len(cz) > 1 else (None, cz[0])
        pid = self.a.pid_osob[k]
        if pid in self.a.nowe:
            self.a.nowe[pid].update(imie=o.imie, nazwisko=o.nazwisko)
        self.odswiez()

    def dodaj(self):
        t = simpledialog.askstring("Dodaj tekst do ukrycia",
                                   "Wpisz dokładnie tak, jak jest w dokumencie (np. nazwa wsi, numer):", parent=self)
        if t and t.strip():
            self.a.reczne.append((t.strip(), self.a.pacjent))
            self.odswiez()


# ============================================================ główne okno

class Aplikacja(tk.Tk):
    def __init__(self, reset=None):
        super().__init__()
        self.title(f"Anonimizator dokumentacji medycznej {WERSJA}")
        self.geometry("1250x780")
        self.minsize(950, 600)
        self.option_add("*Font", FONT)
        self.ust = wczytaj_ustawienia()
        self.s = None
        self.tryb = None                 # "sejf" / "bez_sejfu" / "anon"
        self.reset = reset or Reset()
        try:
            self.reset.wznow_straznika()
        except OSError:
            pass
        self.ostatnia_aktywnosc = time.time()
        self.sprawdzaj = tk.BooleanVar(value=self.ust.get("sprawdzaj", True))
        self.usun_grafiki = tk.BooleanVar(value=self.ust.get("usuwaj_grafiki", True))
        for zd in ("<Key>", "<Motion>", "<Button>"):
            self.bind_all(zd, self._aktywnosc, add="+")
        self.after(30000, self._pilnuj_blokady)
        self.ust_otwarte = False
        self.partia_trwa = False         # od wyboru plików do podsumowania (także gdy czeka okno sprawdzania)
        self.w_tle = False               # wątek roboczy właśnie liczy: nie wolno blokować sejfu ani zamykać programu
        self.stop = threading.Event()
        self.komunikaty = queue.SimpleQueue()   # z wątku roboczego do dziennika
        self.nieodczytane = []           # [(ścieżka, błąd)] plików, których nie dało się otworzyć
        self.przeglad = None             # okno „Do przejrzenia”
        self.after(10000, self._pilnuj_ustawien)
        self.protocol("WM_DELETE_WINDOW", self.wyjscie)
        self.start()

    # ---------------- ekrany ----------------
    def wyczysc(self):
        for w in self.winfo_children():
            w.destroy()
        self.config(menu=tk.Menu(self))

    def start(self):
        self.ekran_wyboru()

    def _ekran_wyboru(self, tytul, opcje, wstecz=None):
        self.wyczysc()
        f = tk.Frame(self)
        f.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(f, text=tytul, font=("Segoe UI", 18, "bold")).pack(pady=(0, 16))
        for napis, opis, polecenie in opcje:
            tk.Button(f, text=napis, font=FONT_DUZY, width=34, command=polecenie).pack(pady=(10, 2), ipady=6)
            tk.Label(f, text=opis, font=FONT, fg="#555", wraplength=520).pack()
        if wstecz:
            tk.Button(f, text="← Wstecz", command=wstecz).pack(pady=(22, 0))

    def ekran_wyboru(self):
        self.s, self.tryb = None, None
        self._ekran_wyboru("Co robimy z dokumentami?", (
            ("Anonimizacja (nieodwracalna)",
             "Dane znikają na stałe. Bez hasła i bez sejfu.", lambda: self.wybrano("anon")),
            ("Pseudonimizacja (odwracalna)",
             "Znaczniki zamiast danych; dane można przywrócić w odpowiedzi AI.", self.ekran_pseudonimizacji)))

    def ekran_pseudonimizacji(self):
        self._ekran_wyboru("Pseudonimizacja (odwracalna)", (
            ("Z sejfem", "Hasło, zaszyfrowane oryginały, stałe znaczniki pacjentów.",
             lambda: self.wybrano("sejf")),
            ("Bez sejfu", "Bez hasła. Mapa znaczników tylko w pamięci – przywracanie do zamknięcia programu.",
             lambda: self.wybrano("bez_sejfu"))), wstecz=self.ekran_wyboru)

    def wybrano(self, tryb):
        self.tryb = tryb
        self.nieodczytane = []
        folder = self.ust.get("folder") if tryb == "sejf" else \
            self.ust.get("folder_jawny") or self.ust.get("folder")
        if not folder or not os.path.isdir(folder):
            self.ekran_powitalny()
            return
        if tryb == "sejf":
            self.s = Silnik(folder)
            if not self.s.istnieje():
                self.zaloz_sejf()
            else:
                self.ekran_odblokowania()
        else:
            self.s = (SilnikAnonimowy if tryb == "anon" else SilnikBezSejfu)(folder)
            self.ekran_glowny()

    def ekran_powitalny(self):
        self.wyczysc()
        f = tk.Frame(self)
        f.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(f, text="Anonimizator dokumentacji medycznej", font=("Segoe UI", 18, "bold")).pack(pady=8)
        opis = {
            "sejf": "• 1_Sejf (zaszyfrowane) – oryginały i gotowe dokumenty, rejestr pacjentów\n"
                    "• 2_Dla_AI (bezpieczne) – dokumenty bez danych osobowych, folder na pacjenta\n"
                    "• 3_Od_AI – tu zapisujesz odpowiedzi modelu językowego",
            "bez_sejfu": "• 2_Dla_AI (bezpieczne) – dokumenty bez danych osobowych\n"
                         "• 3_Od_AI – tu zapisujesz odpowiedzi modelu językowego\n"
                         "• 4_Gotowe (dane osobowe) – dokumenty z przywróconymi danymi, NIEZASZYFROWANE",
            "anon": f"• 2_Dla_AI (bezpieczne)\\{FOLDER_ANON} – dokumenty zanonimizowane"}[self.tryb]
        tk.Label(f, text="Wybierz folder główny – program utworzy w nim:\n" + opis,
                 font=FONT, justify="left").pack(pady=8)
        tk.Button(f, text="Wybierz folder główny…", font=FONT_DUZY, command=self.wybierz_folder).pack(pady=12)
        tk.Button(f, text="← Wybór metody", command=self.ekran_wyboru).pack()

    def wybierz_folder(self):
        k = filedialog.askdirectory(title="Folder główny Anonimizatora (najlepiej pusty)")
        if not k:
            return
        self.ust["folder" if self.tryb == "sejf" else "folder_jawny"] = os.path.normpath(k)
        zapisz_ustawienia(self.ust)
        self.wybrano(self.tryb)

    def zaloz_sejf(self):
        self.wyczysc()
        o = OknoHasla(self, "Nowy sejf – hasło",
                      "Ustal hasło do sejfu. Bez hasła (albo pendrive'a z kluczem awaryjnym) danych NIE DA SIĘ "
                      "odczytać – nikt, także autor programu, nie ma „tylnych drzwi”.")
        if not o.wynik:
            self.ekran_wyboru()
            return
        self.config(cursor="watch")
        self.update()
        self.s.zaloz(o.wynik)
        self.config(cursor="")
        self._anuluj_reset_po_wejsciu()
        self.ekran_glowny()
        messagebox.showinfo("Klucze awaryjne",
                            "Sejf założony.\n\nTeraz utwórz klucze awaryjne na DWÓCH pendrive'ach "
                            "(zakładka „Ustawienia”). Pozwolą odczytać dane i ustawić nowe hasło, "
                            "gdy hasło zostanie zapomniane.")

    def ekran_odblokowania(self):
        self.wyczysc()
        f = tk.Frame(self)
        f.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(f, text="🔒 Sejf zablokowany", font=("Segoe UI", 18, "bold")).pack(pady=6)
        tk.Label(f, text=self.s.folder, fg="#555").pack()
        self.pole = tk.Entry(f, show="•", width=34, font=("Segoe UI", 12))
        self.pole.pack(pady=12)
        self.pole.focus_set()
        self.pole.bind("<Return>", lambda e: self.odblokuj())
        tk.Button(f, text="Odblokuj", font=FONT_DUZY, width=16, command=self.odblokuj).pack()
        self.komunikat = tk.Label(f, text="", fg=CZERWONY, font=FONT_B)
        self.komunikat.pack(pady=6)
        tk.Label(f, text="Zapomniałeś hasła?", fg="#555").pack(pady=(18, 2))
        tk.Button(f, text="Odblokuj pendrivem z kluczem awaryjnym", command=self.odblokuj_pendrive).pack(pady=2)
        tk.Button(f, text="Odblokuj kodem papierowym", command=self.odblokuj_kodem).pack(pady=2)
        self.ramka_reset = tk.Frame(f)
        self.ramka_reset.pack(pady=8)
        self._odswiez_reset(self.ramka_reset)
        tk.Button(f, text="← Wybór metody", command=self.ekran_wyboru).pack(pady=(10, 0))

    # ---------------- reset hasła po 24 h pracy komputera ----------------
    def _odswiez_reset(self, ramka):
        if not ramka.winfo_exists():
            return
        for w in ramka.winfo_children():
            w.destroy()
        zostalo = self.reset.pozostalo(self.s.folder)
        if zostalo is None:
            tk.Button(ramka, text="Zresetuj hasło (nowy, pusty sejf po 24 h)…",
                      command=self.zresetuj_haslo).pack()
            return
        if zostalo:
            tk.Label(ramka, text=f"Trwa reset hasła: pozostało {opis_czasu(zostalo)} pracy komputera.",
                     fg=CZERWONY, font=FONT_B).pack()
            self.after(30000, lambda: self._odswiez_reset(ramka))
        else:
            tk.Button(ramka, text="Dokończ reset…", font=FONT_B, command=self.dokoncz_reset).pack(pady=2)
        tk.Button(ramka, text="Anuluj reset", command=self.anuluj_reset).pack(pady=2)

    def zresetuj_haslo(self):
        if not messagebox.askyesno(
                "Zresetować hasło?",
                "Starego sejfu nie da się otworzyć bez hasła lub klucza – dane z niego NIE przejdą do nowego.\n\n"
                "Po 24 godzinach pracy komputera będzie można założyć nowy, pusty sejf. Stary folder "
                "zostanie przemianowany na „_stary_sejf_<data>” (nic nie jest kasowane).\n\n"
                "Do tego czasu program uruchamia się razem z Windows i co 7 godzin o tym przypomina; "
                "reset można w każdej chwili anulować.\n\nRozpocząć odliczanie?", icon="warning"):
            return
        try:
            self.reset.rozpocznij(self.s.folder)
        except OSError as e:
            messagebox.showerror("Reset", f"Nie udało się rozpocząć odliczania: {e}")
        self._odswiez_reset(self.ramka_reset)

    def anuluj_reset(self):
        self.reset.anuluj()
        self._odswiez_reset(self.ramka_reset)

    def dokoncz_reset(self):
        if not messagebox.askyesno("Dokończyć reset?",
                                   "Stary sejf zostanie odłożony, a Ty ustawisz hasło do nowego, pustego.\n\n"
                                   "Kontynuować?", icon="warning"):
            return
        try:
            cel = odloz_sejf(self.reset, self.s.folder)
        except (OSError, RuntimeError) as e:
            messagebox.showerror("Reset", f"Nie udało się odłożyć starego sejfu: {e}")
            return
        messagebox.showinfo("Reset", f"Stary sejf leży w:\n{cel}")
        self.wybrano("sejf")

    def _anuluj_reset_po_wejsciu(self):
        """Udane wejście hasłem lub kluczem = reset niepotrzebny."""
        if self.reset.dla_folderu(self.s.folder):
            self.reset.anuluj()

    def odblokuj(self):
        self.config(cursor="watch")
        self.update()
        try:
            self.s.odblokuj(self.pole.get())
        except BledneHaslo:
            self.config(cursor="")
            self.komunikat.config(text="Błędne hasło.")
            self.pole.delete(0, "end")
            return
        self.config(cursor="")
        self._anuluj_reset_po_wejsciu()
        self.ekran_glowny()

    def _po_kluczu_awaryjnym(self, slot):
        self._anuluj_reset_po_wejsciu()
        o = OknoHasla(self, "Nowe hasło", f"Sejf otwarty kluczem awaryjnym ({slot.get('nazwa', '')}). "
                                          "Ustal NOWE hasło.")
        if o.wynik:
            self.s.rej.zmien_haslo(o.wynik)
            messagebox.showinfo("Hasło", "Nowe hasło zapisane. Stare hasło przestało działać.")
        self.ekran_glowny()

    def odblokuj_pendrive(self):
        pliki = znajdz_pendrive_z_kluczem()
        if not pliki:
            messagebox.showwarning("Pendrive", f"Nie znalazłam pliku {PLIK_KLUCZA} na żadnym dysku.\n"
                                               "Włóż pendrive z kluczem awaryjnym i spróbuj ponownie.")
            return
        for p in pliki:
            try:
                k = wczytaj_klucz(p)
                slot = self.s.odblokuj_kluczem(k["klucz"])
                self._po_kluczu_awaryjnym(slot)
                return
            except (BledneHaslo, Exception):
                continue
        messagebox.showerror("Pendrive", "Klucz na pendrivie nie pasuje do tego sejfu albo został unieważniony.")

    def odblokuj_kodem(self):
        kod = simpledialog.askstring("Kod papierowy", "Przepisz kod (spacje nie mają znaczenia):", parent=self)
        if not kod:
            return
        try:
            slot = self.s.odblokuj_kluczem(kod_na_klucz(kod))
        except Exception:
            messagebox.showerror("Kod", "Kod nieprawidłowy albo unieważniony.")
            return
        self._po_kluczu_awaryjnym(slot)

    # ---------------- ekran główny ----------------
    def ekran_glowny(self):
        self.wyczysc()
        self._menu()
        sejf = self.tryb == "sejf"
        gora = tk.Frame(self, bg="#263238")
        gora.pack(fill="x")
        naglowek = {"sejf": "🔓 Sejf otwarty", "bez_sejfu": "Pseudonimizacja bez sejfu",
                    "anon": "Anonimizacja (nieodwracalna)"}[self.tryb]
        tk.Label(gora, text=naglowek, bg="#263238", fg="white", font=FONT_DUZY).pack(side="left", padx=12, pady=8)
        tk.Label(gora, text=self.s.folder, bg="#263238", fg="#b0bec5").pack(side="left")
        if sejf:
            tk.Button(gora, text="🔒 Zablokuj", font=FONT_B, command=self.zablokuj).pack(side="right", padx=10, pady=6)
        self.ust_otwarte = False
        if self.tryb == "anon":
            self._ekran_anonimizacji()
            return

        # dwie karty: codzienna „Praca” i „Ustawienia” za bramką hasła (tylko z sejfem)
        if sejf:
            self.nb = ttk.Notebook(self)
            self.nb.pack(fill="both", expand=True)
            praca = tk.Frame(self.nb)
            self.karta_ust = tk.Frame(self.nb)
            self.nb.add(praca, text="  Praca  ")
            self.nb.add(self.karta_ust, text="  ⚙ Ustawienia 🔑  ")
            self.nb.bind("<<NotebookTabChanged>>", self._zmiana_karty)
            self._pokaz_zamknieta_karte()
        else:
            praca = tk.Frame(self)
            praca.pack(fill="both", expand=True)

        pasek = tk.Frame(praca)
        pasek.pack(fill="x", padx=10, pady=8)
        for txt, cmd in (("➊ Dodaj foldery źródłowe i importuj", self.importuj),
                         ("➋ Otwórz folder dla AI", lambda: os.startfile(self.s.kat_ai)),
                         ("📋 Kopiuj zdanie dla AI", self.kopiuj_zdanie),
                         ("➌ Przywróć dane z odpowiedzi AI", self.przywroc)):
            tk.Button(pasek, text=txt, font=FONT_B, command=cmd, padx=8, pady=4).pack(side="left", padx=4)
        self._pasek_hurtem(praca, "⚡ Pseudonimizuj wszystko jednym kliknięciem (bez okien)")
        if not sejf:                # z sejfem przełącznik jest w „Ustawieniach”, za hasłem
            self._pole_grafik(praca).pack(anchor="w", padx=12)

        panele = tk.PanedWindow(praca, orient="horizontal", sashwidth=6)
        panele.pack(fill="both", expand=True, padx=10)
        gdzie = "sejf, zaszyfrowane" if sejf else "tylko w pamięci – znikną po zamknięciu"
        lewa = tk.LabelFrame(panele, text=f" ⛔ NIEBEZPIECZNE – prawdziwe dane ({gdzie}) ",
                             font=FONT_B, fg=CZERWONY, bg=CZERWONY_TLO)
        self.drz_l = ttk.Treeview(lewa, columns=("info",), show="tree headings")
        self.drz_l.heading("#0", text="Pacjent / dokument")
        self.drz_l.heading("info", text="Znacznik / stan")
        self.drz_l.column("#0", width=330)
        self.drz_l.column("info", width=200)
        self.drz_l.pack(fill="both", expand=True, padx=4, pady=4)
        self.drz_l.bind("<Button-3>", self.menu_lewe)
        self.drz_l.bind("<Double-1>", lambda e: self.akcja_lewa("otworz"))
        tk.Label(lewa, text="Prawy przycisk myszy: podgląd, zapisz kopię, popraw ukrycie.", bg=CZERWONY_TLO,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=4)
        panele.add(lewa, width=600)
        prawa = tk.LabelFrame(panele, text=" ✅ BEZPIECZNE – dla AI (bez danych osobowych) ",
                              font=FONT_B, fg=ZIELONY, bg=ZIELONY_TLO)
        self.drz_p = ttk.Treeview(prawa, show="tree")
        self.drz_p.pack(fill="both", expand=True, padx=4, pady=4)
        self.drz_p.bind("<Double-1>", self.otworz_prawy)
        tk.Label(prawa, text="Podwójne kliknięcie: otwórz folder/plik. Folder pacjenta wskazujesz modelowi AI.",
                 bg=ZIELONY_TLO, font=("Segoe UI", 9)).pack(anchor="w", padx=4)
        panele.add(prawa)

        self._panel_logu(praca)
        self.odswiez()
        n = len(self.s.pliki_od_ai())
        czeka = f"W folderze Od_AI czeka plików: {n} – kliknij ➌." if n else ""
        if not sejf:
            self.log("Bez sejfu: dane można przywrócić tylko do zamknięcia programu. " + czeka)
            return
        self.log(f"Sejf otwarty. Pacjentów: {len(self.s.pacjenci())}. " + czeka)
        if not self.s.rej.lista_kluczy():
            self.log("UWAGA: brak kluczy awaryjnych. Utwórz je w zakładce „Ustawienia” (2 pendrive'y).", "blad")

    def _ekran_anonimizacji(self):
        pasek = tk.Frame(self)
        pasek.pack(fill="x", padx=10, pady=8)
        for txt, cmd in (("➊ Wybierz foldery i anonimizuj", self.importuj),
                         ("➋ Otwórz folder wyników", lambda: os.startfile(os.path.join(self.s.kat_ai, FOLDER_ANON)))):
            tk.Button(pasek, text=txt, font=FONT_B, command=cmd, padx=8, pady=4).pack(side="left", padx=4)
        self._pasek_hurtem(self, "⚡ Anonimizuj wszystko jednym kliknięciem (bez okien)")
        self._pole_grafik(self).pack(anchor="w", padx=12)
        prawa = tk.LabelFrame(self, text=" ✅ Zanonimizowane dokumenty ", font=FONT_B, fg=ZIELONY, bg=ZIELONY_TLO)
        prawa.pack(fill="both", expand=True, padx=10)
        self.drz_l = None
        self.drz_p = ttk.Treeview(prawa, show="tree")
        self.drz_p.pack(fill="both", expand=True, padx=4, pady=4)
        self.drz_p.bind("<Double-1>", self.otworz_prawy)
        self._panel_logu(self)
        self.odswiez()
        self.log("Anonimizacja: ➊ pokazuje każdy dokument do sprawdzenia, ⚡ robi całość bez okien "
                 "(przeczytasz później). Danych nie da się potem przywrócić.")

    def _pasek_hurtem(self, rodzic, napis):
        pasek = tk.Frame(rodzic)
        pasek.pack(fill="x", padx=10, pady=(0, 8))
        tk.Button(pasek, text=napis, font=FONT_B, bg="#fff3e0", padx=8, pady=4,
                  command=lambda: self.importuj(hurtem=True)).pack(side="left", padx=4)
        self.btn_przeglad = tk.Button(pasek, font=FONT_B, padx=8, pady=4, command=self.otworz_przeglad)
        self.btn_przeglad.pack(side="left", padx=4)

    def _pole_grafik(self, rodzic):
        return tk.Checkbutton(rodzic, text="Usuwaj grafiki (logo, zdjęcia, pieczątki) z wersji dla AI",
                              variable=self.usun_grafiki, command=self._zapisz_opcje)

    def _panel_logu(self, rodzic):
        dol = tk.LabelFrame(rodzic, text=" Co robię ", font=FONT_B)
        dol.pack(fill="x", padx=10, pady=8)
        self.log_txt = tk.Text(dol, height=9, font=("Consolas", 9), state="disabled", wrap="word")
        sb = ttk.Scrollbar(dol, command=self.log_txt.yview)
        self.log_txt.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log_txt.pack(fill="x", padx=4, pady=4)
        self.log_txt.tag_config("blad", foreground=CZERWONY)
        self.log_txt.tag_config("ok", foreground=ZIELONY)

    def _menu(self):
        menu = tk.Menu(self)
        m = tk.Menu(menu, tearoff=0)
        if self.tryb != "anon":
            m.add_command(label="Importuj ponownie z zapamiętanych folderów", command=lambda: self.importuj(True))
            m.add_separator()
        if self.tryb == "sejf":
            m.add_command(label="Zablokuj", command=self.zablokuj)
        else:
            m.add_command(label="Zmień folder główny…", command=lambda: self._porzuc_pamiec() and self.wybierz_folder())
            m.add_command(label="Wybór metody…", command=lambda: self._porzuc_pamiec() and self.ekran_wyboru())
        m.add_separator()
        m.add_command(label="Wyjście", command=self.wyjscie)
        menu.add_cascade(label="Sejf" if self.tryb == "sejf" else "Program", menu=m)
        p = tk.Menu(menu, tearoff=0)
        pomoc = {"sejf": POMOC_OBIEG, "bez_sejfu": POMOC_BEZ_SEJFU, "anon": POMOC_ANON}[self.tryb] \
            + "\n" + POMOC_HURTEM
        p.add_command(label="Jak to działa", command=lambda: self.pokaz_tekst("Jak to działa", pomoc))
        if self.tryb == "sejf":
            p.add_command(label="Jak przechowywać pendrive'y",
                          command=lambda: self.pokaz_tekst("Pendrive'y", POMOC_PENDRIVE))
        menu.add_cascade(label="Pomoc", menu=p)
        self.config(menu=menu)

    def _porzuc_pamiec(self):
        """Bez sejfu: przed utratą mapy pyta. True = można iść dalej (pamięć wyczyszczona)."""
        if not self.s or self.tryb == "sejf" or not self.s.rej.otwarty:
            return True
        if self.tryb == "bez_sejfu" and self.s.dane["pliki"] and not messagebox.askyesno(
                "Bez sejfu", "Po zamknięciu nie będzie już można przywrócić danych w odpowiedziach AI "
                             "na dokumenty z tego uruchomienia.\n\nZamknąć mimo to?", icon="warning"):
            return False
        pozostale = self.s.zablokuj()
        if pozostale:
            messagebox.showwarning("Pliki tymczasowe", "Zamknij Worda z podglądem i usuń z %TEMP%: "
                                                       + ", ".join(pozostale))
        return True

    # ---------------- karta „Ustawienia” za bramką hasła ----------------
    def _pokaz_zamknieta_karte(self):
        for w in self.karta_ust.winfo_children():
            w.destroy()
        tk.Label(self.karta_ust, text="🔑 Ustawienia są zamknięte.\nPrzy wejściu program poprosi o hasło sejfu.",
                 font=FONT, fg="#555").pack(pady=60)

    def _sprawdz_haslo(self, haslo):
        """Sprawdza hasło na OSOBNEJ instancji rejestru (otwarty sejf zostaje otwarty)."""
        from .krypto import Rejestr
        test = Rejestr(self.s.rej.sciezka)
        try:
            test.otworz_haslem(haslo)
            return True
        except BledneHaslo:
            return False
        finally:
            test.zamknij()

    def _zmiana_karty(self, _e=None):
        if not (self.tryb == "sejf" and self.s and self.s.rej.otwarty):
            return
        na_ustawieniach = self.nb.select() == str(self.karta_ust)
        if not na_ustawieniach:
            self.zamknij_ustawienia()
            return
        if self.ust_otwarte:
            return
        haslo = simpledialog.askstring("Ustawienia – podaj hasło",
                                       "Ustawienia chronią klucze i hasło sejfu.\nPodaj hasło sejfu:",
                                       show="•", parent=self)
        self.config(cursor="watch")
        self.update()
        ok = bool(haslo) and self._sprawdz_haslo(haslo)
        self.config(cursor="")
        if not ok:
            if haslo is not None:
                messagebox.showerror("Ustawienia", "Błędne hasło. Ustawienia pozostają zamknięte.")
            self.nb.select(0)
            return
        self.ust_otwarte = True
        self._buduj_ustawienia()

    def _buduj_ustawienia(self):
        k = self.karta_ust
        for w in k.winfo_children():
            w.destroy()
        tk.Label(k, text="Ustawienia – odblokowane. Zamkną się po wyjściu z tej karty lub po 2 minutach bezczynności.",
                 font=FONT_B, fg=CZERWONY).pack(anchor="w", padx=16, pady=(14, 6))
        grupy = (
            ("Hasło i klucze awaryjne", (
                ("Zmień hasło sejfu…", self.zmien_haslo),
                ("Utwórz klucz na pendrivie…", self.klucz_pendrive),
                ("Sprawdź i odśwież pendrive…", self.sprawdz_pendrive),
                ("Utwórz kod papierowy…", self.kod_papierowy),
                ("Lista kluczy / unieważnij zgubiony…", self.lista_kluczy))),
            ("Dane", (
                ("Usuń oryginały z folderów źródłowych…", self.usun_oryginaly),
                ("Zmień folder główny…", self.zmien_folder))),
        )
        for tytul, przyciski in grupy:
            ramka = tk.LabelFrame(k, text=f" {tytul} ", font=FONT_B)
            ramka.pack(fill="x", padx=16, pady=8)
            for txt, cmd in przyciski:
                tk.Button(ramka, text=txt, command=cmd, width=44, anchor="w", padx=8).pack(anchor="w", padx=10,
                                                                                         pady=3)
        opcje = tk.LabelFrame(k, text=" Praca ", font=FONT_B)
        opcje.pack(fill="x", padx=16, pady=8)
        tk.Checkbutton(opcje, text="Sprawdzaj każdy dokument przed zapisem", variable=self.sprawdzaj,
                       command=self._zapisz_opcje).pack(anchor="w", padx=10, pady=4)
        self._pole_grafik(opcje).pack(anchor="w", padx=10, pady=4)

    def zamknij_ustawienia(self):
        self.ust_otwarte = False
        try:
            if self.karta_ust.winfo_exists():
                self._pokaz_zamknieta_karte()
        except tk.TclError:
            pass

    def _pilnuj_ustawien(self):
        if getattr(self, "ust_otwarte", False) and time.time() - self.ostatnia_aktywnosc > 120:
            self.zamknij_ustawienia()
            try:
                self.nb.select(0)
            except tk.TclError:
                pass
        self.after(10000, self._pilnuj_ustawien)

    def log(self, tekst, tag=None):
        self.log_txt.config(state="normal")
        self.log_txt.insert("end", time.strftime("%H:%M:%S  ") + tekst + "\n", tag)
        self.log_txt.see("end")
        self.log_txt.config(state="disabled")
        self.update_idletasks()

    def odswiez(self):
        if self.drz_l is not None:
            self._odswiez_lewy()
        self.drz_p.delete(*self.drz_p.get_children())
        anon = self.tryb == "anon"
        czekaja = self.s.nieprzejrzane()
        lista = wiersze(self.s, self.nieodczytane)
        zle = sum(not w["wzgl"] for w in lista)
        self.btn_przeglad.config(text=f"📋 Do przejrzenia ({len(lista) - zle})" + (f" · niezapisane: {zle}" if zle else ""))
        if czekaja:
            w = self.drz_p.insert("", "end", iid="d|" + self.s.kat_przegladu,
                                  text=f"⚠ Do przejrzenia – jeszcze NIE dla AI (plików: {len(czekaja)})")
            for f in czekaja:
                self.drz_p.insert(w, "end", iid="f|" + os.path.join(self.s.kat_przegladu, f), text="📄 " + f)
        if os.path.isdir(self.s.kat_ai):
            for pod in sorted(os.listdir(self.s.kat_ai)):
                sc = os.path.join(self.s.kat_ai, pod)
                if not os.path.isdir(sc) or (anon and pod != FOLDER_ANON):
                    continue
                pliki = sorted(os.listdir(sc))
                w = self.drz_p.insert("", "end", iid="d|" + sc,
                                      text=f"📁 {pod}   ({len(pliki)} plików)", open=anon)
                for f in pliki:
                    self.drz_p.insert(w, "end", iid="f|" + os.path.join(sc, f), text="📄 " + f)
        if anon:
            return
        n = len(self.s.pliki_od_ai())
        self.drz_p.insert("", "end", iid="d|" + self.s.kat_od_ai,
                          text=f"📥 Od AI – czeka na przywrócenie: {n}")
        if self.tryb == "bez_sejfu":
            self.drz_p.insert("", "end", iid="d|" + self.s.kat_gotowe, text="📤 Gotowe (z danymi osobowymi)")

    def _odswiez_lewy(self):
        d = self.s.dane
        self.drz_l.delete(*self.drz_l.get_children())
        stan = {"gotowy": "✔ wersja dla AI gotowa", "nowy": "… nieprzetworzony", "pominiety": "pominięty",
                "do_decyzji": "⚠ obrazy/obiekty – do decyzji", "wyciek": "⚠ DO POPRAWY (wykryto dane)"}
        wezly = {}
        for pid, nazwa, tok in self.s.pacjenci():
            wezly[pid] = self.drz_l.insert("", "end", iid="p" + pid, text=f"👤 {nazwa}", values=(tok,), open=False)
        inne = None
        for fid, p in sorted(d["pliki"].items(), key=lambda x: x[1]["dodano"]):
            rodzic = wezly.get(p.get("osoba"))
            if rodzic is None:
                if inne is None:
                    inne = self.drz_l.insert("", "end", iid="inne", text="📁 Dokumenty bez pacjenta", open=True)
                rodzic = inne
            ikona = "📄 oryginał: " if p["rodzaj"] == "oryginal" else "📝 GOTOWY: "
            info = stan.get(p["status"], p["status"]) if p["rodzaj"] == "oryginal" else \
                ("⚠ nieznane znaczniki" if p.get("nieznane") else "do dokumentacji")
            if p.get("do_przejrzenia"):
                info = "⚠ NIEPRZEJRZANE"
            opis = p["nazwa"]
            if p["rodzaj"] == "oryginal" and p.get("dla_ai"):
                opis += f"  → {os.path.splitext(os.path.basename(p['dla_ai']))[0]}"
            elif p.get("oryginal"):
                opis += f"  ← {p['oryginal']}"
            self.drz_l.insert(rodzic, "end", iid="f" + fid, text=ikona + opis, values=(info,))

    def otworz_prawy(self, _e):
        iid = self.drz_p.focus()
        if iid:
            os.startfile(iid.split("|", 1)[1])

    # ---------------- praca w tle ----------------
    def _w_tle(self, funkcja, *args):
        """Liczy w wątku roboczym, a okno w tym czasie żyje. Zwraca wynik albo rzuca wyjątek jak zwykłe wywołanie.
        Funkcja nie może dotykać okien ani zmiennych tkinter; komunikaty przekazuje przez self.komunikaty.put."""
        self.w_tle = True
        try:
            zadanie = praca.Zadanie(proces_modeli.w_uzyciu()(funkcja), args, self.stop)
            if zadanie.trwa(0.02):
                # sama nazwa zmiennej Tcl: obiekt tk.Variable mógłby zostać zwolniony przez wątek roboczy
                def pilnuj():
                    self._odbierz_komunikaty()
                    if zadanie.trwa():
                        self.after(30, pilnuj)
                    else:
                        self.setvar("koniec_pracy_w_tle", "1")
                self.after(30, pilnuj)
                self.wait_variable("koniec_pracy_w_tle")
            self._odbierz_komunikaty()
            self.update()
            return zadanie.wynik()
        finally:
            self.w_tle = False

    def _odbierz_komunikaty(self):
        while not self.komunikaty.empty():
            opis = self.komunikaty.get()
            self.log("   " + opis)
            if self.partia_trwa and self.okno_partii.winfo_exists():
                self.szczegol_partii.config(text=opis[:90])
        if self.partia_trwa and self.stop.is_set() and self.okno_partii.winfo_exists():
            self.opis_partii.config(text="Zatrzymuję…")

    def _start_pracy(self, tytul, ile=1):
        """Małe okno postępu; na czas pracy reszta programu nie przyjmuje kliknięć."""
        self.partia_trwa = True
        self.stop.clear()
        self.config(menu=tk.Menu(self))
        o = self.okno_partii = tk.Toplevel(self)
        o.title(tytul)
        o.resizable(False, False)
        self.opis_partii = tk.Label(o, text=tytul, font=FONT_B, width=60, anchor="w")
        self.opis_partii.pack(padx=16, pady=(14, 2))
        self.szczegol_partii = tk.Label(o, font=FONT, fg="#555", width=66, anchor="w")
        self.szczegol_partii.pack(padx=16, pady=(0, 6))
        self.postep = ttk.Progressbar(o, maximum=max(ile, 1), length=460)
        if ile <= 1:                    # nie ma z czego liczyć postępu: pasek pokazuje tylko, że praca trwa
            self.postep.config(mode="indeterminate")
            self.postep.start(15)
        self.postep.pack(padx=16)
        tk.Button(o, text="Zatrzymaj", command=self._zatrzymaj_partie).pack(pady=12)
        o.protocol("WM_DELETE_WINDOW", self._zatrzymaj_partie)
        o.transient(self)
        self._pokaz_postep(True)

    def _pokaz_postep(self, tak):
        """Okno postępu znika na czas pytań i okna sprawdzania."""
        o = self.okno_partii
        if not (self.partia_trwa and o.winfo_exists()):
            return
        try:
            if tak:
                o.deiconify()
                o.grab_set()
            else:
                o.grab_release()
                o.withdraw()
        except tk.TclError:
            pass

    def _postep_partii(self, nr, razem, nazwa):
        self.opis_partii.config(text=f"Plik {nr} z {razem}: {nazwa[:48]}")
        self.szczegol_partii.config(text="")
        if razem > 1:
            self.postep.config(value=nr - 1)

    def _zatrzymaj_partie(self):
        """Odczyt skanu przerywa od razu, pozostałe kroki kończą bieżący plik."""
        self.stop.set()

    def _koniec_pracy(self):
        self.partia_trwa = False
        if self.okno_partii.winfo_exists():
            self.okno_partii.destroy()
        if self._otwarty():
            self._menu()

    def _otwarty(self):
        """False, gdy sejf zablokował się po bezczynności, a na ekranie czekało pytanie."""
        return bool(self.s and self.s.rej.otwarty)

    # ---------------- import ----------------
    def _zatwierdz(self, a, pomin, hurtem=False, bez_grafik=False, okno=None):
        """Zapis wersji dla AI (w tle); obrazy i osadzone pliki przechodzą tylko po świadomej zgodzie.
        hurtem: bez pytań – plik z obrazami nie powstaje, wynik trafia do nieprzejrzanych."""
        self.s.usun_grafiki = bez_grafik or self.usun_grafiki.get()
        lista = [] if pomin or hurtem else self._w_tle(self.s.obiekty, a.fid)
        zgoda = bool(lista) and messagebox.askyesno(
            "Obrazy i osadzone pliki",
            f"{a.nazwa}\n\nTego program NIE sprawdza ani nie ukrywa:\n• " + "\n• ".join(lista[:12])
            + (f"\n…i jeszcze {len(lista) - 12}" if len(lista) > 12 else "")
            + "\n\nNa skanie, pieczątce, zdjęciu lub wykresie mogą być dane osobowe. Obejrzyj je w oryginale.\n\n"
              "Tak – sprawdziłem, nie ma na nich danych: zapisz wersję dla AI razem z nimi.\n"
              "Nie – nie zapisuj.",
            icon="warning", default="no", parent=okno or self)
        wynik = self._w_tle(self.s.zatwierdz, a, pomin, zgoda, hurtem)
        p = self.s.dane["pliki"][a.fid]
        if p.get("usuniete_grafiki"):
            zrodlo = os.path.basename(p.get("zrodlo") or p["nazwa"])
            self.log(f"   {zrodlo}: usunięto grafik z wersji dla AI: {p['usuniete_grafiki']}")
        return wynik

    def _sprawdz_w_oknie(self, a, nr, razem, odmowa=None):
        """Okno sprawdzania. Zwraca (decyzja, ostatni wynik zapisu albo None)."""
        self._pokaz_postep(False)
        o = OknoSprawdzania(self, self.s, a, nr, razem, lambda pomin, bez_grafik, okno=None: self._zatwierdz(
            a, pomin, bez_grafik=bez_grafik, okno=okno), odmowa)
        self._pokaz_postep(True)
        return o.decyzja, o.wynik

    def _zapytaj_o_imiennikow(self, a):
        """Pacjent dopasowany tylko po imieniu i nazwisku: ten sam człowiek czy imiennik?"""
        if a.pytania:
            self._pokaz_postep(False)
        for k in a.pytania:
            if not self._otwarty():
                return
            pid = a.pid_osob[k]
            if not messagebox.askyesno(
                    "Ten sam pacjent?",
                    f"Dokument: {a.nazwa}\n\n{a.osoby[k].nazwa} jest już w rejestrze jako {self.s.osoba(pid, a)['token']}, "
                    "ale ani PESEL, ani data urodzenia nie potwierdzają, że to ta sama osoba.\n\n"
                    "Tak – to ten sam pacjent.\nNie – to ktoś inny: dostanie własny znacznik.", parent=self) and self._otwarty():
                self.s.rozdziel(a, k)
        self._pokaz_postep(True)

    def importuj(self, zapamietane=False, hurtem=False):
        """hurtem: jeden wybór folderu i cała partia bez okien; na końcu lista „Do przejrzenia”."""
        if self.partia_trwa:
            return
        proces_modeli.rozgrzej()        # po przerwie wczytują się, gdy użytkownik wybiera folder
        zrodla = list(self.s.dane.get("zrodla", []))
        if not zapamietane:
            nowe = []
            while True:
                k = filedialog.askdirectory(title="Wskaż folder – zrobię wszystkie pliki bez pytań" if hurtem
                                            else "Wskaż folder źródłowy z dokumentami pacjentów")
                if not k:
                    break
                nowe.append(os.path.normpath(k))
                if hurtem or not messagebox.askyesno("Foldery źródłowe", f"Dodano: {k}\n\nDodać kolejny folder?"):
                    break
            if not nowe:
                return
            zrodla = nowe
            self.s.dane["zrodla"] = sorted(set(self.s.dane.get("zrodla", [])) | set(nowe))
            self.s.zapisz()
        zrodla = [z for z in zrodla if os.path.isdir(z)]
        if not zrodla:
            messagebox.showinfo("Import", "Brak zapamiętanych folderów źródłowych.")
            return
        self.log("Szukam plików w: " + "; ".join(zrodla))
        self._start_pracy("Pracuję bez okien…" if hurtem else "Przetwarzam dokumenty…", 2)
        try:
            podsumowanie = self._partia(zrodla, hurtem)
        finally:
            self._koniec_pracy()
        if not self._otwarty():         # sejf zablokował się, gdy okno sprawdzania czekało na użytkownika
            return
        gotowe, pominiete, problemy, juz, z_uwagami, zostalo, partia = podsumowanie
        self.odswiez()
        self.log(f"Koniec importu: gotowe {gotowe}, pominięte {pominiete}, problemy {problemy}, "
                 f"{'już wcześniej w sejfie' if self.tryb == 'sejf' else 'już przetworzone'} {juz}."
                 + (f" Zatrzymano – pozostało plików: {zostalo}." if zostalo else ""),
                 "ok" if not problemy else "blad")
        if hurtem:
            try:
                dopisz_do_listy(self.s, [w for w in wiersze(self.s, self.nieodczytane)
                                         if (w["fid"] or w["zrodlo"]) in partia])
            except OSError as e:
                self.log(f"Nie udało się zapisać listy partii: {e}", "blad")
            naglowek = (f"Partia: gotowe do przejrzenia {gotowe} (z uwagami: {z_uwagami}), "
                        f"nie zapisane: {problemy}" + (f", przetworzone już wcześniej: {juz}" if juz else "")
                        + (f". Zatrzymano – pozostało plików: {zostalo}" if zostalo else "") + ".")
            self.otworz_przeglad(naglowek)
        if gotowe and self.tryb == "sejf":
            self.log("Oryginały zostały w folderach źródłowych (kopie są w sejfie). "
                     "Usunąć je możesz w zakładce „Ustawienia” (wymaga hasła).")

    def _partia(self, zrodla, hurtem):
        """Wszystkie pliki po kolei. Zwraca liczniki do podsumowania i zbiór plików partii."""
        pliki, inne = self._w_tle(self.s.zbierz_pliki, zrodla)
        self.postep.config(maximum=max(len(pliki), 1))
        self.log(f"Znaleziono dokumentów do przetworzenia: {len(pliki)}"
                 + (f". Pominięte (nieobsługiwany format): " + ", ".join(f"{k} ×{v}" for k, v in inne.items())
                    if inne else ""))
        gotowe = pominiete = problemy = juz = z_uwagami = zostalo = 0
        partia = set()                  # fid i ścieżki plików tej partii
        for nr, sc in enumerate(pliki, 1):
            if self.stop.is_set():
                zostalo = len(pliki) - nr + 1
                break
            self._postep_partii(nr, len(pliki), os.path.basename(sc))
            try:
                fid, nowy = self._w_tle(self.s.importuj_plik, sc, self.komunikaty.put)
            except praca.Przerwano:
                zostalo = len(pliki) - nr + 1
                self.log(f"[{nr}/{len(pliki)}] Zatrzymano odczyt: {os.path.basename(sc)}")
                break
            except Exception as e:
                self.log(f"[{nr}/{len(pliki)}] BŁĄD odczytu {os.path.basename(sc)}: {e}", "blad")
                problemy += 1
                self.nieodczytane = [x for x in self.nieodczytane if x[0] != sc] + [(sc, str(e))]
                partia.add(sc)
                continue
            self.nieodczytane = [x for x in self.nieodczytane if x[0] != sc]
            p = self.s.dane["pliki"][fid]
            if not nowy and p["status"] in ("gotowy", "pominiety"):
                juz += 1
                continue
            partia.add(fid)
            wczytano = "Zaszyfrowano do sejfu" if self.tryb == "sejf" else "Wczytano"
            self.log(f"[{nr}/{len(pliki)}] {wczytano}: {p['nazwa']} – wykrywam dane osobowe…")
            self.szczegol_partii.config(text="Wykrywam dane osobowe…")
            try:
                a = self._w_tle(self.s.analizuj, fid)
            except Exception as e:
                self.log(f"   BŁĄD analizy: {e}", "blad")
                problemy += 1
                if hurtem:
                    self._uwagi_partii(fid, [f"Nie udało się przetworzyć pliku – może być uszkodzony ({e})."])
                continue
            decyzja = wynik = None
            if hurtem:      # nikt nie odpowiada: decyzje zostają na listę
                for k in a.pytania:
                    a.uwagi.append(f"{a.osoby[k].nazwa}: przyjęto, że to ta sama osoba co w rejestrze "
                                   "(nie potwierdza tego PESEL ani data urodzenia) – sprawdź.")
            else:
                self._zapytaj_o_imiennikow(a)
                if not self._otwarty():
                    return None
                if self.tryb == "anon" or self.sprawdzaj.get() or a.uwagi or p["status"] == "wyciek":
                    decyzja, wynik = self._sprawdz_w_oknie(a, nr, len(pliki))
            if decyzja is None:
                try:
                    self.szczegol_partii.config(text="Zapisuję i sprawdzam…")
                    wynik = self._zatwierdz(a, False, hurtem)
                except Exception as e:
                    wynik = ("blad", None, [str(e)])
                if not hurtem and wynik[0] != "gotowy":     # odmowę da się od razu poprawić
                    decyzja, wynik = self._sprawdz_w_oknie(a, nr, len(pliki), (wynik[0], wynik[2]))
            if not self._otwarty():
                return None
            if wynik:
                st, wzgl, lista = wynik
                if st == "gotowy":
                    gotowe += 1
                    z_uwagami += bool(a.uwagi)
                    if hurtem:
                        self._uwagi_partii(fid, a.uwagi)
                    self.log(f"   ✔ {'do przejrzenia' if hurtem else 'wersja dla AI'}: {wzgl}", "ok")
                elif st == "pominiety":
                    pominiete += 1
                    self.log("   pominięto (bez wersji dla AI)")
                else:
                    problemy += 1
                    self.log(f"   ⚠ NIE zapisano wersji dla AI. {POWODY_ODMOWY.get(st, 'Błąd przy zapisie: ')}"
                             f"{', '.join(lista)}. Na liście „Do przejrzenia” kliknij „Sprawdź i popraw”.", "blad")
            if decyzja == "przerwij":
                self.log("Import przerwany przez użytkownika. Pozostałe pliki – przy następnym imporcie.", "blad")
                break
        return gotowe, pominiete, problemy, juz, z_uwagami, zostalo, partia

    def _uwagi_partii(self, fid, uwagi):
        self.s.dane["pliki"][fid]["uwagi_partii"] = uwagi
        self.s.zapisz()

    def otworz_przeglad(self, naglowek=None):
        if self.partia_trwa:
            return
        if not (self.przeglad and self.przeglad.winfo_exists()):
            self.przeglad = OknoPrzegladu(self)
        self.przeglad.odswiez(naglowek)
        self.przeglad.deiconify()
        self.przeglad.lift()

    def popraw(self, fid):
        """Okno sprawdzania dla jednego dokumentu; zapis stąd = dokument przejrzany."""
        if self.partia_trwa:
            return
        nazwa = self.s.dane["pliki"][fid]["nazwa"]
        self._start_pracy("Wykrywam dane osobowe…")
        wynik = None
        try:
            a = self._w_tle(self.s.analizuj, fid)
            if self.stop.is_set():
                return
            self._zapytaj_o_imiennikow(a)
            if self._otwarty():
                _decyzja, wynik = self._sprawdz_w_oknie(a, 1, 1)
        except Exception as e:
            self.log(f"BŁĄD analizy {nazwa}: {e}", "blad")
        finally:
            self._koniec_pracy()
        if wynik and self._otwarty():
            st, wzgl, lista = wynik
            if st in ("gotowy", "pominiety"):
                self.log(f"{nazwa}: {'zapisano ' + wzgl if wzgl else 'pominięto (bez wersji dla AI)'}", "ok")
            else:
                self.log(f"{nazwa}: NIE zapisano. {POWODY_ODMOWY.get(st, 'Błąd przy zapisie: ')}{', '.join(lista)}", "blad")
            self.odswiez()

    def usun_oryginaly(self):
        lista = self.s.oryginaly_do_usuniecia()
        if not lista:
            messagebox.showinfo("Oryginały", "Nie ma oryginałów do usunięcia w folderach źródłowych.")
            return
        przyklady = "\n".join(z for _f, z in lista[:8]) + ("\n…" if len(lista) > 8 else "")
        if not messagebox.askyesno(
                "Usunąć oryginały?",
                f"Usunąć NA STAŁE {len(lista)} plików z folderów źródłowych?\n\n{przyklady}\n\n"
                "Każdy plik usunę dopiero po sprawdzeniu, że jego kopia w sejfie jest identyczna.\n"
                "Po usunięciu dokumenty będą dostępne TYLKO w sejfie (hasło / pendrive).", icon="warning"):
            return
        ok = zle = 0
        for fid, z in lista:
            try:
                if self.s.usun_oryginal(fid, z):
                    ok += 1
                else:
                    zle += 1
                    self.log(f"Nie usunięto (plik zmieniony od importu): {z}", "blad")
            except OSError as e:
                zle += 1
                self.log(f"Nie usunięto {z}: {e}", "blad")
        self.log(f"Usunięto oryginałów: {ok}" + (f", pozostawiono: {zle}" if zle else ""), "ok")

    # ---------------- przywracanie ----------------
    def przywroc(self):
        if self.partia_trwa:
            return
        pliki = self.s.pliki_od_ai()
        if not pliki:
            if messagebox.askyesno("Przywróć dane", "Folder „3_Od_AI” jest pusty.\n\nOtworzyć go, żeby zapisać tam "
                                                    "odpowiedź modelu?"):
                os.startfile(self.s.kat_od_ai)
            return
        self._start_pracy("Przywracam dane…", len(pliki))
        try:
            for nr, sc in enumerate(pliki, 1):
                if self.stop.is_set():
                    self.log(f"Zatrzymano – w „3_Od_AI” zostało plików: {len(pliki) - nr + 1}.")
                    break
                self._postep_partii(nr, len(pliki), os.path.basename(sc))
                try:
                    r = self._w_tle(self.s.przetworz_od_ai, sc)
                except Exception as e:
                    self.log(f"BŁĄD przy {os.path.basename(sc)}: {e}", "blad")
                    continue
                kto = self.s.nazwa_osoby(r["pacjent"]) if r["pacjent"] else "bez pacjenta"
                cel = "sejf" if self.tryb == "sejf" else "4_Gotowe"
                skad = f" (z: {r['oryginal']})" if r["oryginal"] else ""
                self.log(f"✔ {r['nazwa']}{skad} → {cel} ({kto}), przywrócono danych: {r['zamian']}", "ok")
                if r["nieznane"]:
                    self.log(f"   ⚠ nieznane znaczniki (model je wymyślił lub zmienił): {', '.join(r['nieznane'])}",
                             "blad")
        finally:
            self._koniec_pracy()
        self.odswiez()
        if self.tryb == "sejf":
            self.log("Gotowe dokumenty są po lewej (📝 GOTOWY). Prawy przycisk → „Zapisz kopię jako…”.")
        else:
            self.log("Gotowe dokumenty (z prawdziwymi danymi) są w: " + self.s.kat_gotowe)

    # ---------------- menu lewego panelu ----------------
    def menu_lewe(self, e):
        iid = self.drz_l.identify_row(e.y)
        if not iid or not iid.startswith("f"):
            return
        self.drz_l.selection_set(iid)
        self.drz_l.focus(iid)
        p = self.s.dane["pliki"][iid[1:]]
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Otwórz podgląd (tymczasowo)", command=lambda: self.akcja_lewa("otworz"))
        m.add_command(label="Zapisz kopię jako…", command=lambda: self.akcja_lewa("zapisz"))
        if p["rodzaj"] == "oryginal":
            m.add_command(label="Sprawdź i popraw ukrycie…", command=lambda: self.akcja_lewa("popraw"))
            if p.get("dla_ai"):
                m.add_command(label="Pokaż wersję dla AI", command=lambda: self.akcja_lewa("ai"))
        m.tk_popup(e.x_root, e.y_root)

    def akcja_lewa(self, co):
        if self.partia_trwa:
            return
        iid = self.drz_l.focus()
        if not iid or not iid.startswith("f"):
            return
        fid = iid[1:]
        p = self.s.dane["pliki"][fid]
        if co == "otworz":
            self.s.otworz_tymczasowo(fid)
            self.log(f"Otwarto podgląd: {p['nazwa']} (kopia tymczasowa zostanie usunięta przy blokadzie).")
        elif co == "zapisz":
            ext = os.path.splitext(p["nazwa"])[1]
            cel = filedialog.asksaveasfilename(initialfile=p["nazwa"], defaultextension=ext,
                                               title="Zapisz kopię (z prawdziwymi danymi)")
            if cel:
                self.s.eksportuj(fid, cel)
                self.log(f"Zapisano kopię z prawdziwymi danymi: {cel}")
        elif co == "popraw":
            self.popraw(fid)
        elif co == "ai":
            os.startfile(self.s.sciezka_wyniku(p))

    # ---------------- klucze ----------------
    def klucz_pendrive(self):
        dyski = dyski_wymienne()
        if not dyski:
            messagebox.showwarning("Pendrive", "Nie widzę żadnego pendrive'a. Włóż pendrive i spróbuj ponownie.")
            return
        litera = dyski[0]
        if len(dyski) > 1:
            litera = simpledialog.askstring("Pendrive", f"Widzę kilka pendrive'ów: {', '.join(dyski)}.\n"
                                                        "Wpisz literę tego, na którym zapisać klucz:", parent=self)
            if not litera or litera.upper()[0] not in dyski:
                return
            litera = litera.upper()[0]
        katalog = f"{litera}:\\"
        if os.path.exists(os.path.join(katalog, PLIK_KLUCZA)) and not messagebox.askyesno(
                "Pendrive", "Na tym pendrivie jest już klucz. Zastąpić go nowym?"):
            return
        nr = len([s for s in self.s.rej.lista_kluczy() if s["typ"] == "pendrive"]) + 1
        nazwa = simpledialog.askstring("Nazwa klucza", "Nazwa (np. gdzie będzie przechowywany):",
                                       initialvalue=f"Pendrive {nr}", parent=self) or f"Pendrive {nr}"
        slot_id, klucz = self.s.rej.dodaj_klucz("pendrive", nazwa)
        ok = zapisz_klucz_na_pendrive(katalog, self.s.rej.naglowek["id"], slot_id, klucz, nazwa)
        if not ok:
            self.s.rej.usun_slot(slot_id)
            messagebox.showerror("Pendrive", "Zapis na pendrivie się nie udał (kontrola odczytu). Spróbuj innego.")
            return
        self.log(f"Utworzono klucz awaryjny „{nazwa}” na dysku {litera}:", "ok")
        messagebox.showinfo("Pendrive", f"Klucz „{nazwa}” zapisany i sprawdzony.\n\nWyjmij pendrive i schowaj go "
                                        "w bezpiecznym miejscu. Zobacz: Pomoc → Jak przechowywać pendrive'y.")

    def sprawdz_pendrive(self):
        pliki = znajdz_pendrive_z_kluczem()
        if not pliki:
            messagebox.showwarning("Pendrive", "Nie znalazłam pendrive'a z kluczem.")
            return
        for p in pliki:
            k = wczytaj_klucz(p)
            slot = next((s for s in self.s.rej.lista_kluczy() if s["id"] == k.get("slot")), None)
            if not slot or k.get("rejestr") != self.s.rej.naglowek["id"]:
                self.log(f"{p}: klucz nie należy do tego sejfu albo jest unieważniony.", "blad")
                continue
            from .krypto import Rejestr
            test = Rejestr(self.s.rej.sciezka)
            try:
                test.otworz_kluczem(k["klucz"], slot["id"])
            except BledneHaslo:
                self.log(f"{p}: klucz NIE otwiera sejfu!", "blad")
                continue
            finally:
                test.zamknij()
            ok = zapisz_klucz_na_pendrive(os.path.dirname(p), k["rejestr"], k["slot"], k["klucz"], k.get("nazwa", ""))
            self.log(f"{p}: klucz „{slot['nazwa']}” działa" + (" i został zapisany na nowo (odświeżony)." if ok
                                                                  else ", ale ponowny zapis się nie udał!"),
                     "ok" if ok else "blad")

    def kod_papierowy(self):
        if not messagebox.askyesno("Kod papierowy", "Utworzyć kod papierowy?\n\nKod otwiera sejf bez hasła. "
                                                    "Zapisz go ręcznie na kartce – NIE zapisuj go w komputerze, "
                                                    "telefonie ani w mailu."):
            return
        slot_id, klucz = self.s.rej.dodaj_klucz("papier", time.strftime("Kod papierowy %Y-%m-%d"))
        okno = tk.Toplevel(self)
        okno.title("Kod papierowy – przepisz na kartkę")
        tk.Label(okno, text="Przepisz dokładnie ten kod i schowaj kartkę w bezpiecznym miejscu:",
                 font=FONT_B).pack(padx=20, pady=12)
        kod = klucz_na_kod(klucz)
        linie = "\n".join(" ".join(kod.split()[i:i + 4]) for i in range(0, len(kod.split()), 4))
        tk.Label(okno, text=linie, font=("Consolas", 16, "bold"), justify="left").pack(padx=20, pady=10)
        tk.Label(okno, text="Po zamknięciu okna kodu nie da się wyświetlić ponownie.", fg=CZERWONY).pack(pady=4)
        tk.Button(okno, text="Przepisałem – zamknij", command=okno.destroy, font=FONT_B).pack(pady=12)
        okno.transient(self)
        okno.grab_set()
        self.log("Utworzono kod papierowy.", "ok")

    def lista_kluczy(self):
        okno = tk.Toplevel(self)
        okno.title("Klucze awaryjne")
        tk.Label(okno, text="Klucze, które otwierają sejf (oprócz hasła):", font=FONT_B).pack(padx=12, pady=8)
        lb = tk.Listbox(okno, width=70, height=8, font=FONT)
        lb.pack(padx=12)
        sloty = self.s.rej.lista_kluczy()
        for s in sloty:
            lb.insert("end", f"{s['nazwa']}   ({s['typ']}, utworzono {s.get('utworzono', '?')})")

        def uniewaznij():
            sel = lb.curselection()
            if not sel:
                return
            s = sloty[sel[0]]
            if messagebox.askyesno("Unieważnij", f"Unieważnić „{s['nazwa']}”?\nOd tej chwili ten klucz nie otworzy "
                                                 "sejfu.", parent=okno):
                self.s.rej.usun_slot(s["id"])
                self.log(f"Unieważniono klucz „{s['nazwa']}”.", "ok")
                self._ostrzez_o_kopiach()
                okno.destroy()

        tk.Button(okno, text="Unieważnij wybrany (zgubiony)", command=uniewaznij).pack(pady=10)

    def zmien_haslo(self):
        o = OknoHasla(self, "Zmiana hasła", "Nowe hasło do sejfu:")
        if o.wynik:
            self.s.rej.zmien_haslo(o.wynik)
            self.log("Hasło zmienione.", "ok")
            self._ostrzez_o_kopiach()

    def _ostrzez_o_kopiach(self):
        if self.s.rej.kopie_nieodswiezone:
            self.log("⚠ W tych kopiach rejestru stary klucz lub hasło może nadal działać (plik zajęty albo uszkodzony): "
                     + ", ".join(self.s.rej.kopie_nieodswiezone), "blad")

    def zmien_folder(self):
        self.zablokuj(cicho=True)
        self.wybierz_folder()

    # ---------------- różne ----------------
    def kopiuj_zdanie(self):
        self.clipboard_clear()
        self.clipboard_append(ZDANIE_DLA_AI)
        self.log("Skopiowano do schowka zdanie dla AI – wklej je do polecenia (Ctrl+V).", "ok")

    def pokaz_tekst(self, tytul, tekst):
        okno = tk.Toplevel(self)
        okno.title(tytul)
        t = tk.Text(okno, wrap="word", font=FONT, width=95, height=30)
        t.insert("1.0", tekst)
        t.config(state="disabled")
        t.pack(padx=10, pady=10, fill="both", expand=True)

    def _zapisz_opcje(self):
        self.ust["sprawdzaj"] = self.sprawdzaj.get()
        self.ust["usuwaj_grafiki"] = self.usun_grafiki.get()
        zapisz_ustawienia(self.ust)

    def _aktywnosc(self, _e=None):
        self.ostatnia_aktywnosc = time.time()

    def _pilnuj_blokady(self):
        if self.w_tle:                  # praca bez klikania to nie bezczynność
            self._aktywnosc()
        if self.tryb == "sejf" and self.s and self.s.rej.otwarty \
                and time.time() - self.ostatnia_aktywnosc > BLOKADA_MIN * 60:
            self.zablokuj(cicho=True)
        self.after(30000, self._pilnuj_blokady)

    def zablokuj(self, cicho=False):
        if self.w_tle:
            return
        if self.s and self.s.rej.otwarty:
            pozostale = self.s.zablokuj()
            if pozostale and not cicho:
                messagebox.showwarning("Pliki tymczasowe",
                                       "Nie udało się usunąć otwartych podglądów (zamknij Worda): "
                                       + ", ".join(pozostale))
        if self.s:
            self.ekran_odblokowania()

    def wyjscie(self):
        if self.partia_trwa:            # najpierw bezpiecznie zatrzymać pracę
            self._zatrzymaj_partie()
            return
        if self.tryb in ("bez_sejfu", "anon"):
            if self._porzuc_pamiec():
                self.destroy()
            return
        if self.s and self.s.rej.otwarty:
            pozostale = self.s.zablokuj()
            if pozostale:
                messagebox.showwarning("Pliki tymczasowe", "Zamknij Worda z podglądem i uruchom program ponownie, "
                                                           "aby usunąć: " + ", ".join(pozostale))
        self.destroy()


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    tymczasowe.sprzataj()  # foldery z jawnym tekstem po awarii
    proces_modeli.rozgrzej()   # modele ładują się w tle, przed pierwszą analizą
    try:
        Aplikacja().mainloop()
    finally:
        proces_modeli.zamknij()


if __name__ == "__main__":
    main()
