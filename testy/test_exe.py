# -*- coding: utf-8 -*-
"""Gotowy dist\\Anonimizator: modele, przejście na procesor bez karty, gotowość karty po samym otwarciu okna, API."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time

BAZA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(BAZA, "dist", "Anonimizator", "Anonimizator.exe")
sys.path.insert(0, BAZA)

from anonimizator import klient  # noqa: E402  (sama biblioteka standardowa, jak u gospodarza)
from anonimizator.kontrakt import PSEUDONIMIZACJA  # noqa: E402


def _powershell(ps):
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.split()


def proces_modeli(pid):
    """Modele liczy osobny proces, potomek okna."""
    return next(iter(_powershell(f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={pid}' | "
                                 "Where-Object CommandLine -like '*--modele*').ProcessId")), "0")


def pamiec_karty_mb(pid):
    ps = ("(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | "
          f"Where-Object Name -like 'pid_{proces_modeli(pid)}_*' | Measure-Object DedicatedUsage -Sum).Sum")
    return int((_powershell(ps) or [0])[0]) // 2 ** 20


def potomkowie(pid):
    """PID-y wszystkich procesów potomnych, także wnuków."""
    pary = [tuple(x.split(":")) for x in _powershell("Get-CimInstance Win32_Process | ForEach-Object "
                                                     "{ '{0}:{1}' -f $_.ProcessId, $_.ParentProcessId }")]
    drzewo, nowe = set(), {str(pid)}
    while nowe:
        nowe = {d for d, r in pary if r in nowe} - drzewo
        drzewo |= nowe
    return drzewo


def zyja(pidy):
    return pidy & set(_powershell("(Get-Process).Id"))


def api(env, sprawdz):
    """Zbudowany program jako usługa, tak jak woła go gospodarz Bielika."""
    a, pidy = klient.Anonimizator([EXE], srodowisko=env), set()
    try:
        s = a.stan()
        sprawdz("API: stan", s["wersja"] and s["zestawy"] == 0, s)
        w = a.zamien([("notatka.txt", "Pacjent: Jan Kowalski, tel. 600 100 200.".encode())], PSEUDONIMIZACJA, wlasciciel="t")
        t = (w.pliki[0].dane or b"").decode("utf-8")
        sprawdz("API: pseudonimizacja", "[PACJENT_" in t and "Kowalski" not in t and "600 100 200" not in t,
                t or w.pliki[0].powod)
        w2 = a.przywroc([("odpowiedz.md", t.encode())], w.zestaw, "t")
        sprawdz("API: powrót", "Jan Kowalski" in (w2.pliki[0].dane or b"").decode("utf-8"), w2.pliki[0].powod)
        pid = a._proces.pid
        sprawdz("API: modele w osobnym procesie", proces_modeli(pid) != "0", potomkowie(pid))
        pidy = {str(pid)} | potomkowie(pid)
    finally:
        a.zamknij()
    koniec = time.monotonic() + 15
    while zyja(pidy) and time.monotonic() < koniec:
        time.sleep(0.5)
    sprawdz("API: po zamknięciu nie zostaje żaden proces", pidy and not zyja(pidy), zyja(pidy))


def main():
    kat, wyniki = tempfile.mkdtemp(prefix="anon_exe_"), []
    env = dict(os.environ, APPDATA=kat)         # ustawienia użytkownika zostają nietknięte

    def sprawdz(nazwa, ok, szczegol=""):
        wyniki.append(bool(ok))
        print(("PASS " if ok else "FAIL ") + nazwa + (f"  [{szczegol}]" if not ok else ""))

    def modele(**dodatkowe):
        plik = os.path.join(kat, "w.txt")
        subprocess.run([EXE, "--sprawdz-modele", plik], env=dict(env, **dodatkowe), timeout=180)
        with open(plik, encoding="utf-8") as f:
            return f.read()

    try:
        ctypes.WinDLL("nvcuda.dll")
        jest_karta = True
    except OSError:
        jest_karta = False
    try:
        t = modele()
        sprawdz("modele w .exe", t.startswith("OK") and "Nela Okoń" in t, t)
        if jest_karta:
            sprawdz(".exe liczy na karcie", "FastPDN: karta" in t, t)
        else:
            print("NOT_RUN karta: brak sterownika NVIDIA")
        b = modele(CUDA_VISIBLE_DEVICES="-1")
        sprawdz("bez karty: procesor, te same dane", "FastPDN: procesor" in b and b.splitlines()[2:] == t.splitlines()[2:], b)
        p = subprocess.Popen([EXE], env=env)
        try:
            koniec, mb = time.monotonic() + 60, 0
            while jest_karta and mb < 500 and time.monotonic() < koniec:
                time.sleep(1)
                mb = pamiec_karty_mb(p.pid)
            if jest_karta:
                sprawdz("samo otwarcie okna ładuje model na kartę", mb >= 500, f"{mb} MB")
            sprawdz("okno działa", p.poll() is None)
            okno_mb = int((_powershell(f"(Get-Process -Id {p.pid}).PrivateMemorySize64") or [0])[0]) // 2 ** 20
            sprawdz("okno bez modeli: poniżej 150 MB", 0 < okno_mb < 150, f"{okno_mb} MB")
        finally:
            p.kill()
            p.wait()
        api(env, sprawdz)
    finally:
        shutil.rmtree(kat, ignore_errors=True)
    print(f"\nWYNIK: {sum(wyniki)}/{len(wyniki)} PASS")
    return 0 if all(wyniki) else 1


if __name__ == "__main__":
    sys.exit(main())
