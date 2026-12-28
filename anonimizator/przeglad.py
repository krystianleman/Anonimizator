# -*- coding: utf-8 -*-
"""Po anonimizacji bez okien: co czeka na przejrzenie albo poprawienie (lista w oknie i w pliku)."""

import os
import time
import tkinter as tk
from tkinter import ttk, messagebox

PLIK_LISTY = "Do przejrzenia - lista.txt"      # w folderze głównym, nie w folderze dla AI
OSTRZEZENIE = ("Nieprzejrzane pliki mogą zawierać nieusunięte dane – przed wysłaniem do AI przeczytaj je. "
               "Przejrzane przenieś przyciskiem do folderu dla AI.")

STANY = {"wyciek": "⛔ NIE zapisano – zostały dane",
         "do_decyzji": "⛔ NIE zapisano – obrazy / pliki",
         "blad": "⛔ NIE zapisano – błąd",
         "uwaga": "⚠ do przejrzenia – są uwagi",
         "czysty": "do przejrzenia",
         "dawny": "do przejrzenia – z wcześniejszego uruchomienia"}
KOLEJNOSC = list(STANY)


def wiersze(s, nieodczytane=()):
    """[{stan, fid, wzgl, zrodlo, uwagi}] – najpierw niezapisane, potem z uwagami.
    nieodczytane: [(ścieżka źródłowa, komunikat)] – plików, których nie dało się otworzyć."""
    czekaja = set(s.nieprzejrzane())
    wynik = [dict(stan="blad", fid=None, wzgl=None, zrodlo=sc, uwagi=["Nie udało się odczytać pliku: " + blad])
             for sc, blad in nieodczytane]
    for fid, p in s.dane["pliki"].items():
        if p["rodzaj"] != "oryginal":
            continue
        uwagi = list(p.get("uwagi_partii") or ())
        wzgl = None
        if p.get("do_przejrzenia") and p.get("dla_ai") in czekaja:
            wzgl, stan = p["dla_ai"], "uwaga" if uwagi else "czysty"
            czekaja.discard(wzgl)
        elif p["status"] in ("wyciek", "do_decyzji"):
            stan = p["status"]
        elif p["status"] == "nowy" and uwagi:
            stan = "blad"
        else:
            continue
        wynik.append(dict(stan=stan, fid=fid, wzgl=wzgl, zrodlo=p.get("zrodlo") or p["nazwa"], uwagi=uwagi))
    wynik += [dict(stan="dawny", fid=None, wzgl=w, zrodlo="", uwagi=[]) for w in sorted(czekaja)]
    return sorted(wynik, key=lambda w: (KOLEJNOSC.index(w["stan"]), w["wzgl"] or "", w["zrodlo"]))


def dopisz_do_listy(s, partia):
    """Dopisuje partię do pliku tekstowego, żeby uwagi były widoczne także po zamknięciu programu.
    Bez danych z dokumentów: uwagi z analizy i wykryte teksty zostają tylko w programie. Nazwę źródła
    zapisuje wyłącznie dla plików NIEzapisanych (inaczej nie byłoby wiadomo, który poprawić)."""
    if not partia:
        return
    linie = [f"=== Partia {time.strftime('%Y-%m-%d %H:%M')} – anonimizacja bez sprawdzania ===", OSTRZEZENIE]
    for w in partia:
        p = s.dane["pliki"].get(w["fid"]) or {}
        if w["wzgl"]:
            powody = list(p.get("uwagi_odczytu") or ())      # ogólne komunikaty o skanie / obrazach
            inne = len(w["uwagi"]) - len(powody)
            if inne > 0:
                powody.append(f"Uwagi z analizy: {inne} (treść w programie).")
            linie.append(f"[{STANY[w['stan']]}] {w['wzgl']}" + (" – " + " ".join(powody) if powody else ""))
        else:
            linie.append(f"[{STANY[w['stan']]}] {os.path.basename(w['zrodlo'])}")
    with open(os.path.join(s.folder, PLIK_LISTY), "a", encoding="utf-8") as f:
        f.write("\n".join(linie) + "\n\n")


class OknoPrzegladu(tk.Toplevel):
    """Cała partia w jednym miejscu. Nie blokuje programu – można je zostawić otwarte przy czytaniu."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Do przejrzenia")
        self.geometry("1150x620")
        self.minsize(900, 450)
        self.lista = []
        self.naglowek = tk.Label(self, font=("Segoe UI", 12, "bold"), anchor="w", justify="left")
        self.naglowek.pack(fill="x", padx=12, pady=(10, 2))
        ostrzezenie = tk.Label(self, text="⚠ " + OSTRZEZENIE, fg="#b23c00", font=("Segoe UI", 10, "bold"), anchor="w",
                               justify="left", wraplength=850)
        ostrzezenie.pack(fill="x", padx=12, pady=(0, 6))
        ostrzezenie.bind("<Configure>", lambda e: ostrzezenie.config(wraplength=e.width - 8))

        # przyciski pakowane przed tabelą: przy małym oknie kurczy się tabela, nie one
        dol = tk.Frame(self)
        dol.pack(side="bottom", fill="x", padx=12, pady=10)
        self.btn_wynik = tk.Button(dol, text="Otwórz wynik", command=self.otworz_wynik)
        self.btn_wynik.pack(side="left")
        tk.Button(dol, text="Otwórz oryginał", command=self.otworz_oryginal).pack(side="left", padx=6)
        tk.Button(dol, text="Sprawdź i popraw…", command=self.popraw).pack(side="left")
        self.btn_przejrzane = tk.Button(dol, text="✔ Przejrzane → do folderu dla AI", font=("Segoe UI", 10, "bold"),
                                        bg="#e8f5e9", command=self.przejrzane)
        self.btn_przejrzane.pack(side="right")
        tk.Button(dol, text="Zaznacz wszystkie", command=self.zaznacz_wszystkie).pack(side="right", padx=6)
        tk.Button(dol, text="Folder „Do przejrzenia”", command=self.otworz_folder).pack(side="right")

        self.szczegoly = tk.Text(self, height=5, wrap="word", font=("Segoe UI", 10), bg="#f5f5f5", state="disabled")
        self.szczegoly.pack(side="bottom", fill="x", padx=12)

        ramka = tk.Frame(self)
        ramka.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.tab = ttk.Treeview(ramka, columns=("stan", "zrodlo", "wynik", "uwagi"), show="headings",
                                selectmode="extended")
        for k, t, w, rozciagaj in (("stan", "Stan", 250, False), ("zrodlo", "Plik źródłowy", 180, False),
                                   ("wynik", "Plik w „Do przejrzenia”", 210, False), ("uwagi", "Uwagi", 250, True)):
            self.tab.heading(k, text=t)
            self.tab.column(k, width=w, anchor="w", stretch=rozciagaj)
        pasek = ttk.Scrollbar(ramka, command=self.tab.yview)
        self.tab.config(yscrollcommand=pasek.set)
        pasek.pack(side="right", fill="y")
        self.tab.pack(side="left", fill="both", expand=True)
        for stan, kolor in (("wyciek", "#b71c1c"), ("do_decyzji", "#b71c1c"), ("blad", "#b71c1c"),
                            ("uwaga", "#b23c00")):
            self.tab.tag_configure(stan, foreground=kolor)
        # wiersze wyższe od domyślnych, bo czcionka programu jest większa niż domyślna Tk
        ttk.Style(self).configure("Przeglad.Treeview", rowheight=int(self.winfo_fpixels("17p")))
        self.tab.config(style="Przeglad.Treeview")
        self.tab.bind("<<TreeviewSelect>>", self.pokaz_szczegoly)
        self.tab.bind("<Double-1>", self.podwojne)
        self.transient(app)

    def odswiez(self, naglowek=None):
        zaznaczone = {self._klucz(w) for w in self.wybrane()}
        self.lista = wiersze(self.app.s, self.app.nieodczytane)
        self.tab.delete(*self.tab.get_children())
        for i, w in enumerate(self.lista):
            self.tab.insert("", "end", iid=str(i), tags=(w["stan"],), values=(
                STANY[w["stan"]], os.path.basename(w["zrodlo"]) or "—", w["wzgl"] or "—", " ".join(w["uwagi"])))
            if self._klucz(w) in zaznaczone:
                self.tab.selection_add(str(i))
        if self.lista and not self.tab.selection():
            self.tab.selection_set("0")
        if naglowek is None:
            zle = sum(not w["wzgl"] for w in self.lista)
            naglowek = (f"Do przejrzenia: {len(self.lista) - zle}. Do poprawienia (nie zapisane): {zle}."
                        if self.lista else "Nic nie czeka na przejrzenie.")
        self.naglowek.config(text=naglowek)
        self.pokaz_szczegoly()

    @staticmethod
    def _klucz(w):
        return w["fid"] or w["wzgl"] or w["zrodlo"]

    def wybrane(self):
        return [self.lista[int(i)] for i in self.tab.selection()]

    def pokaz_szczegoly(self, _e=None):
        w = self.wybrane()
        tekst = ""
        if len(w) == 1:
            tekst = w[0]["zrodlo"] + "\n" + "\n".join("• " + u for u in w[0]["uwagi"])
        elif w:
            tekst = f"Zaznaczonych plików: {len(w)}"
        stan = "normal" if any(x["wzgl"] for x in w) else "disabled"    # niezapisanych nie ma czego otwierać
        self.btn_wynik.config(state=stan)
        self.btn_przejrzane.config(state=stan)
        self.szczegoly.config(state="normal")
        self.szczegoly.delete("1.0", "end")
        self.szczegoly.insert("1.0", tekst.strip())
        self.szczegoly.config(state="disabled")

    def _jeden(self):
        w = self.wybrane()
        if len(w) != 1:
            messagebox.showinfo("Do przejrzenia", "Zaznacz jeden plik.", parent=self)
            return None
        return w[0]

    def _otworz(self, sciezka):
        try:
            os.startfile(sciezka)
        except OSError as e:
            messagebox.showerror("Do przejrzenia", f"Nie udało się otworzyć: {e}", parent=self)

    def podwojne(self, e):
        if self.tab.identify_row(e.y) and len(self.wybrane()) == 1:
            (self.otworz_wynik if self.wybrane()[0]["wzgl"] else self.otworz_oryginal)()

    def otworz_wynik(self):
        w = self._jeden()
        if not w:
            return
        if not w["wzgl"]:
            messagebox.showinfo("Do przejrzenia", "Ten plik nie ma wyniku – nie został zapisany.", parent=self)
            return
        self._otworz(os.path.join(self.app.s.kat_przegladu, w["wzgl"]))

    def otworz_oryginal(self):
        w = self._jeden()
        if not w:
            return
        if os.path.isfile(w["zrodlo"]):
            self._otworz(w["zrodlo"])
        elif w["fid"] and self.app.tryb == "sejf":
            self.app.s.otworz_tymczasowo(w["fid"])
        else:
            messagebox.showinfo("Do przejrzenia", "Nie znam położenia oryginału tego pliku.", parent=self)

    def popraw(self):
        w = self._jeden()
        if not w:
            return
        if not w["fid"]:
            messagebox.showinfo("Do przejrzenia",
                                "Programu nie pamięta analizy tego pliku. Możesz poprawić wynik w Wordzie "
                                "albo zanonimizować plik źródłowy jeszcze raz.", parent=self)
            return
        self.app.popraw(w["fid"])
        if self.winfo_exists() and self.app.s.rej.otwarty:
            self.odswiez()

    def zaznacz_wszystkie(self):
        self.tab.selection_set(self.tab.get_children())

    def otworz_folder(self):
        kat = self.app.s.kat_przegladu
        self._otworz(kat if os.path.isdir(kat) else self.app.s.kat_ai)

    def przejrzane(self):
        if self.app.partia_trwa:
            return
        do_przeniesienia = [w["wzgl"] for w in self.wybrane() if w["wzgl"]]
        if not do_przeniesienia:
            messagebox.showinfo("Do przejrzenia", "Zaznacz pliki, które mają wynik i zostały przeczytane.",
                                parent=self)
            return
        bledy = []
        for wzgl in do_przeniesienia:
            try:
                self.app.s.oznacz_przejrzany(wzgl)
            except OSError as e:
                bledy.append(f"{wzgl}: {e.strerror or e}")
        ile = len(do_przeniesienia) - len(bledy)
        if ile:
            self.app.log(f"Przejrzane i przeniesione do folderu dla AI: {ile}.", "ok")
        if bledy:
            messagebox.showwarning("Do przejrzenia", "Nie przeniesiono (zamknij plik w Wordzie):\n"
                                   + "\n".join(bledy[:10]), parent=self)
        self.app.odswiez()
        self.odswiez()
