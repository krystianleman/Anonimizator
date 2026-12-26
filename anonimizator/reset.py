# -*- coding: utf-8 -*-
"""Reset zapomnianego hasła po 24 h pracy komputera.

Reset nie otwiera starego sejfu: po upływie czasu folder sejfu zostaje odłożony
(przemianowany, nie skasowany) i zakładany jest nowy, pusty. Czas liczy „strażnik”
(ten sam program z --straznik), tylko gdy komputer pracuje i użytkownik jest zalogowany."""

import contextlib
import json
import os
import subprocess
import sys
import time

GODZINA = 3600
CZAS_RESETU = 24 * GODZINA
CO_ILE_OKIENKO = 7 * GODZINA
TIK = 30                     # co ile sekund strażnik dolicza czas
MAX_PRZERWA = 180            # dłuższa przerwa między tikami = uśpienie, nie liczy się
NAZWA_AUTOSTARTU = "AnonimizatorReset"
KLUCZ_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def katalog_danych():
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Anonimizator")


def zegar():
    """Sekundy pracy komputera – bez czasu uśpienia i hibernacji."""
    try:
        import ctypes
        t = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t)):
            return t.value / 1e7
    except Exception:
        pass
    return time.monotonic()


def polecenie_straznika():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--straznik"]
    start = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "start.pyw")
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [pyw if os.path.exists(pyw) else sys.executable, start, "--straznik"]


class Autostart:
    """Wpis HKCU\\...\\Run istnieje tylko na czas odliczania."""

    def wlacz(self):
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KLUCZ_RUN) as k:
            winreg.SetValueEx(k, NAZWA_AUTOSTARTU, 0, winreg.REG_SZ,
                              subprocess.list2cmdline(polecenie_straznika()))

    def wylacz(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KLUCZ_RUN, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, NAZWA_AUTOSTARTU)
        except FileNotFoundError:
            pass

    def uruchom(self):
        subprocess.Popen(polecenie_straznika(), close_fds=True)


class Reset:
    """Stan odliczania w reset.json."""

    def __init__(self, katalog=None, autostart=None):
        self.katalog = katalog or katalog_danych()
        self.plik = os.path.join(self.katalog, "reset.json")
        self.autostart = autostart or Autostart()

    @contextlib.contextmanager
    def _blokada(self):
        """Program i strażnik nie mogą zmieniać stanu jednocześnie (anulowanie by „odżyło”)."""
        import msvcrt
        os.makedirs(self.katalog, exist_ok=True)
        with open(self.plik + ".lock", "a+b") as f:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def stan(self):
        try:
            with open(self.plik, encoding="utf-8") as f:
                s = json.load(f)
            return s if isinstance(s.get("sekundy"), (int, float)) else None
        except (OSError, ValueError, AttributeError):
            return None

    def _zapisz(self, s):
        tmp = self.plik + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False)
        os.replace(tmp, self.plik)

    def dla_folderu(self, folder):
        s = self.stan()
        return s if s and os.path.normcase(s["folder"]) == os.path.normcase(folder) else None

    def rozpocznij(self, folder):
        with self._blokada():
            self._zapisz({"folder": folder, "sekundy": 0, "okienka": 0, "od": time.strftime("%Y-%m-%d %H:%M")})
        self.autostart.wlacz()
        self.autostart.uruchom()

    def wznow_straznika(self):
        """Po starcie programu: gdy odliczanie trwa, a strażnik nie działa."""
        s = self.stan()
        if s and s["sekundy"] < CZAS_RESETU:
            self.autostart.wlacz()
            self.autostart.uruchom()      # drugi egzemplarz sam się kończy

    def anuluj(self):
        with self._blokada():
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.plik)
        self.autostart.wylacz()

    def dolicz(self, sekundy):
        """Zwraca: None, "okienko", "gotowe" albo "brak" (anulowano)."""
        with self._blokada():
            s = self.stan()
            if not s:
                return "brak"
            if 0 < sekundy <= MAX_PRZERWA:
                s["sekundy"] = min(CZAS_RESETU, s["sekundy"] + sekundy)
            zdarzenie = None
            prog = int(s["sekundy"] // CO_ILE_OKIENKO)
            if s["sekundy"] >= CZAS_RESETU:
                zdarzenie = "gotowe"
            elif prog > s.get("okienka", 0):
                s["okienka"], zdarzenie = prog, "okienko"
            self._zapisz(s)
            return zdarzenie

    def gotowy(self, folder):
        s = self.dla_folderu(folder)
        return bool(s) and s["sekundy"] >= CZAS_RESETU

    def pozostalo(self, folder):
        s = self.dla_folderu(folder)
        return None if not s else max(0, int(CZAS_RESETU - s["sekundy"]))


def opis_czasu(sekundy):
    m = -(-int(sekundy) // 60)
    return f"{m // 60} h {m % 60:02d} min"


def odloz_sejf(reset, folder):
    """Po 24 h: stary sejf -> _stary_sejf_<data>. Zwraca nową ścieżkę."""
    from .silnik import FOLDER_SEJF
    if not reset.gotowy(folder):
        raise RuntimeError("Czas resetu jeszcze nie upłynął.")
    baza = os.path.join(folder, "_stary_sejf_" + time.strftime("%Y-%m-%d"))
    cel, n = baza, 2
    while os.path.exists(cel):
        cel = f"{baza}_{n}"
        n += 1
    os.rename(os.path.join(folder, FOLDER_SEJF), cel)
    reset.anuluj()
    return cel


# ---------------- strażnik ----------------

def _jedyny_egzemplarz():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    uchwyt = k.CreateMutexW(None, False, "AnonimizatorStraznikReset")
    return uchwyt if uchwyt and ctypes.get_last_error() != 183 else None


class Straznik:
    """Niewidoczne okno główne; co TIK sekund dolicza czas i pokazuje okienka."""

    def __init__(self, reset=None, zegar_=zegar):
        import tkinter as tk
        self.tk = tk
        self.reset = reset or Reset()
        self.zegar = zegar_
        self.ostatni = zegar_()
        self.okno = None
        self.root = tk.Tk()
        self.root.withdraw()

    def tik(self):
        teraz = self.zegar()
        try:
            zdarzenie = self.reset.dolicz(teraz - self.ostatni)
        except OSError:                  # plik chwilowo zajęty: doliczymy przy następnym tiku
            self.root.after(TIK * 1000, self.tik)
            return
        self.ostatni = teraz
        if zdarzenie == "brak":
            self.koniec()
            return
        if zdarzenie == "gotowe":
            self.reset.autostart.wylacz()
            self.okienko("Minęły 24 h. Możesz dokończyć reset hasła:\n"
                         "Anonimizator → Pseudonimizacja → Z sejfem → „Dokończ reset”.", koncowe=True)
            return
        if zdarzenie == "okienko":
            s = self.reset.stan()
            self.okienko(f"Trwa reset hasła do sejfu (rozpoczęty {s.get('od', '?')}).\n"
                         f"Pozostało {opis_czasu(CZAS_RESETU - s['sekundy'])} pracy komputera.\n"
                         "Jeśli to nie Ty albo pamiętasz hasło – anuluj.")
        self.root.after(TIK * 1000, self.tik)

    def okienko(self, tekst, koncowe=False):
        tk = self.tk
        if self.okno is not None and self.okno.winfo_exists():
            self.okno.destroy()
        o = self.okno = tk.Toplevel(self.root)
        o.title("Anonimizator – reset hasła")
        o.attributes("-topmost", True)
        o.resizable(False, False)
        tk.Label(o, text=tekst, font=("Segoe UI", 11), justify="left").pack(padx=20, pady=14)
        f = tk.Frame(o)
        f.pack(pady=(0, 14))
        zamknij = self.koniec if koncowe else o.destroy

        def anuluj():
            self.reset.anuluj()
            self.koniec()

        tk.Button(f, text="OK", width=12, command=zamknij).pack(side="left", padx=6)
        tk.Button(f, text="Anuluj reset", width=14, command=anuluj).pack(side="left", padx=6)
        o.protocol("WM_DELETE_WINDOW", zamknij)

    def koniec(self):
        self.root.destroy()


def straznik():
    uchwyt = _jedyny_egzemplarz()
    if not uchwyt:
        return
    reset = Reset()
    s = reset.stan()
    if not s or s["sekundy"] >= CZAS_RESETU:
        reset.autostart.wylacz()
        return
    g = Straznik(reset)
    g.root.after(TIK * 1000, g.tik)
    g.root.mainloop()
