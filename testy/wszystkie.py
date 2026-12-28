# -*- coding: utf-8 -*-
"""Pełna seria: źródła (venv_gpu) i gotowy .exe, po kolei. Okna na ukrytym pulpicie, gdy jest nasze narzędzie."""
import os
import re
import subprocess
import sys

TU = os.path.dirname(os.path.abspath(__file__))
BAZA = os.path.dirname(TU)
VENV = os.path.join(BAZA, "porownanie", "uruchom_gpu.cmd")
W_TLE = os.path.abspath(os.path.join(BAZA, "..", "..", "Zaplecze", "narzedzia", "testy_w_tle", "okna_w_tle.py"))
ukryty = [sys.executable, "-X", "utf8", W_TLE, "--"] if os.path.exists(W_TLE) else []

ZADANIA = [(n, [VENV, os.path.join(TU, f"test_{n}.py")]) for n in
           ("wykrywanie", "zapis", "obieg", "formaty", "anonimizacja", "bez_sejfu", "reset", "bezpieczenstwo", "relacje", "grafiki", "pdf", "hurtem", "api", "pamiec")]
ZADANIA += [("okna", ukryty + [VENV, os.path.join(TU, "test_okna.py")]),
            ("okno_sprawdzania", ukryty + [VENV, os.path.join(TU, "test_okno_sprawdzania.py")]),
            ("exe", ukryty + [sys.executable, "-X", "utf8", os.path.join(TU, "test_exe.py")])]

dobre = razem = 0
bledy = []
for nazwa, polecenie in ZADANIA:
    r = subprocess.run(polecenie, cwd=BAZA, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    m = re.search(r"WYNIK: (\d+)/(\d+) PASS", r.stdout)
    ok = r.returncode == 0 and m and m[1] == m[2]
    if m:
        dobre, razem = dobre + int(m[1]), razem + int(m[2])
    print("PASS" if ok else "FAIL", nazwa, m[0] if m else "brak wyniku", flush=True)
    if not ok:
        bledy.append(nazwa)
        print((r.stdout + r.stderr)[-2500:], flush=True)
print(f"PODSUMOWANIE: PASS {dobre}/{razem}, nieudane pliki: {', '.join(bledy) or 'brak'}")
sys.exit(bool(bledy))
