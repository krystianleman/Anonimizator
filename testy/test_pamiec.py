# -*- coding: utf-8 -*-
"""Modele w osobnym procesie: te same wyniki, oddanie pamięci po bezczynności, powrót przy użyciu, awarie."""
import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes

BAZA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BAZA)

from anonimizator import proces_modeli as pm, warstwy, wykrywanie  # noqa: E402

WYNIKI = []
TEKST = ("Opinia nr 12/2026. Nela Okoń mieszka w Gostyninie przy ul. Lipowej 5, tel. 600 100 200.\n"
         "Nelka chodzi do Przedszkola „Tęczowa Dolina” od 3 maja 2025. Ter\u00adapia trwa. Matka: Anna Okoń.\n")


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if not warunek else ""), flush=True)


def prywatna_mb():
    class Pamiec(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("pf", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in "abcdefghi"]
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    p = Pamiec()
    p.cb = ctypes.sizeof(p)
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(p), p.cb)
    return p.i / 2 ** 20


def czekaj(warunek, ile):
    koniec = time.monotonic() + ile
    while not warunek() and time.monotonic() < koniec:
        time.sleep(0.05)
    return warunek()


def main():
    t = time.perf_counter()
    osoby, ids = wykrywanie.analizuj_tekst(TEKST)
    print(f"     pierwsze użycie: {time.perf_counter() - t:.1f} s")
    sprawdz("analiza przez proces modeli", any(o.nazwa == "Nela Okoń" for o in osoby), osoby)
    sprawdz("biblioteki modeli nie są w programie", not {"spacy", "polanon", "onnxruntime"} & set(sys.modules))
    sprawdz("program bez modeli zajmuje mniej niż 150 MB", prywatna_mb() < 150, prywatna_mb())
    z_procesu = pm.spany(TEKST * 30)

    pm.BEZCZYNNOSC_S = 1
    pm.zamknij()
    pm.rozgrzej()
    sprawdz("rozgrzewka uruchamia modele", czekaj(pm.gotowe, 90))
    p = pm._m.p
    with pm.w_uzyciu():
        time.sleep(3)
        sprawdz("w trakcie pracy (np. odczyt skanu) modele zostają", pm._m.p is p and p.poll() is None)
    sprawdz("po bezczynności proces znika i oddaje pamięć", czekaj(lambda: p.poll() is not None and not pm.gotowe(), 10))
    t = time.perf_counter()
    po = pm.spany(TEKST * 30)
    print(f"     pierwsze użycie po przerwie: {time.perf_counter() - t:.1f} s")
    sprawdz("po przerwie wczytują się same, wynik bez zmian", po == z_procesu)

    # długie liczenie jest dłuższe niż limit bezczynności
    pm.zamknij()
    pm.BEZCZYNNOSC_S, starty, zwykly = 0.2, [], pm._m._uruchom
    pm._m._uruchom = lambda: starty.append(1) or zwykly()
    t = time.perf_counter()
    dlugi = pm.spany(TEKST * 300)
    sprawdz("liczenie dłuższe niż limit nie jest przerywane", dlugi and len(starty) == 1 and time.perf_counter() - t > 1, starty)
    pm.BEZCZYNNOSC_S, pm._m._uruchom = 300, zwykly

    pm.wez_karte()
    pm._m.p.kill()
    sprawdz("padnięty proces wstaje i liczy od nowa", pm.spany(TEKST * 30) == z_procesu)

    wyn = {}
    watki = [threading.Thread(target=lambda k=k: wyn.update({k: pm.spany(TEKST * (k + 1))})) for k in range(4)]
    [w.start() for w in watki]
    [w.join() for w in watki]
    sprawdz("kilka wątków naraz: każdy dostaje swój wynik", all(wyn[k] == pm.spany(TEKST * (k + 1)) for k in range(4)))

    zwykle, pm._polecenie = pm._polecenie, lambda: [sys.executable, "-c", "print('smieci', flush=True)"]
    pm.zamknij()
    try:
        wykrywanie.analizuj_tekst("Jan Kowalski")
        blad = False
    except warstwy.BrakModeli:
        blad = True
    finally:
        pm._polecenie = zwykle
    sprawdz("brak procesu modeli przerywa analizę, zamiast zejść do samych reguł", blad)

    kod = ("import os, sys; sys.path.insert(0, sys.argv[1]); from anonimizator import proces_modeli as pm; "
           "pm.wez_karte(); print(pm._m.p.pid, flush=True); os._exit(1)")
    r = subprocess.run([sys.executable, "-c", kod, BAZA], capture_output=True, text=True, timeout=120)
    pid = int(r.stdout.split()[0])

    def zyje():
        w = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace")
        return str(pid) in w.stdout
    sprawdz("koniec programu bez pożegnania kończy też modele", czekaj(lambda: not zyje(), 15), pid)

    z_procesu = pm.spany(TEKST * 30)
    pm.zamknij()
    sprawdz("te same trafienia co bez osobnego procesu", z_procesu and z_procesu == warstwy.spany(TEKST * 30))
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
