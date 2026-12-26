# -*- coding: utf-8 -*-
"""Gotowy dist\\Anonimizator: modele, przejście na procesor bez karty, gotowość karty po samym otwarciu okna."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time

EXE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dist", "Anonimizator", "Anonimizator.exe")


def pamiec_karty_mb(pid):
    ps = ("(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | "
          f"Where-Object Name -like 'pid_{pid}_*' | Measure-Object DedicatedUsage -Sum).Sum")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    return int(r.stdout.strip() or 0) // 2 ** 20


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
        finally:
            p.kill()
            p.wait()
    finally:
        shutil.rmtree(kat, ignore_errors=True)
    print(f"\nWYNIK: {sum(wyniki)}/{len(wyniki)} PASS")
    return 0 if all(wyniki) else 1


if __name__ == "__main__":
    sys.exit(main())
