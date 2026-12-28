# -*- coding: utf-8 -*-
"""Obrazy stron -> teksty, w całości na tym komputerze: Surya na karcie (gdy jest), inaczej OCR wbudowany w Windows.

Modeli Suryi nie ma w programie ani w paczce: stawia je pobierz_ocr.py. Gdzie jej szukać, po kolei:
zmienna ANONIMIZATOR_OCR, ścieżka wpisana w pliku ocr_folder.txt obok programu, folder silniki\\odczyt_skanow\\surya."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .. import tymczasowe
from ..praca import sprawdz_stop

TU = Path(__file__).parent
BAZA = Path(sys.executable).parent if getattr(sys, "frozen", False) else TU.parents[1]
BEZ_OKNA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
WOLNE_NA_KARCIE_MB = 2500    # Surya bierze ok. 2,1 GB; przy mniejszej ilości potrafi stanąć zamiast odmówić
BEZ_POSTEPU_S = 420
LINK = "https://github.com/krystianleman/Anonimizator#skany-i-ocr"


class BladOCR(Exception):
    """Komunikat jest od razu zrozumiały dla użytkownika."""


def _python_suryi(kat):
    return next((p for p in (kat / "python" / "python.exe", kat / "python" / "Scripts" / "python.exe") if p.is_file()), None)


def folder_suryi():
    """Folder z kompletną Suryą albo None."""
    kandydaci = [os.environ.get("ANONIMIZATOR_OCR")]
    try:
        kandydaci.append((BAZA / "ocr_folder.txt").read_text(encoding="utf-8-sig").strip())
    except (OSError, UnicodeDecodeError):
        pass
    kandydaci.append(BAZA / "silniki" / "odczyt_skanow" / "surya")
    for k in kandydaci:
        if not k:
            continue
        kat = Path(k)
        if _python_suryi(kat) and all((kat / p).is_file() for p in
                                      ("llama/llama-server.exe", "modele/surya-2.5.gguf", "modele/surya-2.5-mmproj.gguf")):
            return kat
    return None


def _wolne_na_karcie():
    """Wolna pamięć karty NVIDIA w MB; None, gdy nie da się sprawdzić."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15, creationflags=BEZ_OKNA)
        return int(r.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def _surya(obrazy, kat, postep):
    """Lista tekstów (None = strona nieodczytana w całości)."""
    folder = tymczasowe.Folder("anon_konw_")
    try:
        k = Path(folder.sciezka)
        (k / "strony").mkdir()
        for i, b in enumerate(obrazy):
            (k / "strony" / f"{i:04d}.obraz").write_bytes(b)
        wyj = k / "wynik.json"
        p = subprocess.Popen([str(_python_suryi(kat)), "-I", "-X", "utf8", str(TU / "surya" / "silnik_ocr.py"),
                              str(k / "strony"), str(wyj), str(kat)], cwd=k, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BEZ_OKNA)
        try:
            gotowe, kiedy = 0, time.monotonic()
            while p.poll() is None:
                time.sleep(0.3)
                sprawdz_stop()      # zatrzymanie zabija odczyt w bloku finally
                try:
                    n = int((k / "postep").read_text())
                except (OSError, ValueError):
                    n = 0
                if n != gotowe:
                    gotowe, kiedy = n, time.monotonic()
                    postep(f"Odczytano stron skanu: {n} z {len(obrazy)}")
                elif time.monotonic() - kiedy > BEZ_POSTEPU_S:
                    raise BladOCR("Odczyt skanów na karcie stanął w miejscu.")
        finally:
            if p.poll() is None:
                p.kill()       # llama-server ginie razem ze skryptem (Job Object w silnik_ocr.py)
            p.wait()
        try:
            w = json.loads(wyj.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise BladOCR("Odczyt skanów na karcie się przerwał.") from None
        if w.get("blad") or len(w.get("strony", ())) != len(obrazy):
            raise BladOCR(w.get("blad") or "Odczyt skanów na karcie zgubił stronę.")
        return w["strony"]
    finally:
        folder.usun()


def _uruchom(polecenie, limit_s):
    """Kod wyjścia procesu; proces ginie po czasie i po zatrzymaniu przez użytkownika."""
    p = subprocess.Popen(polecenie, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=BEZ_OKNA)
    try:
        koniec = time.monotonic() + limit_s
        while p.poll() is None:
            sprawdz_stop()
            if time.monotonic() > koniec:
                raise subprocess.TimeoutExpired(polecenie, limit_s)
            time.sleep(0.1)
        return p.returncode
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()


def _windows(obrazy):
    """Lista stron; strona = [(tekst, x0, x1, góra, dół)]."""
    folder = tymczasowe.Folder("anon_konw_")
    try:
        k = Path(folder.sciezka)
        for i, b in enumerate(obrazy):
            (k / f"{i:04d}.png").write_bytes(b)
        try:
            r = _uruchom([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                                str(TU / "windows" / "ocr.ps1"), str(k)], 60 + 20 * len(obrazy))
        except subprocess.TimeoutExpired:
            raise BladOCR("Odczyt skanu trwał za długo. Podziel dokument na mniejsze części.") from None
        if r == 3:
            raise BladOCR("Windows nie ma polskiego odczytu skanów. Ustawienia → Czas i język → Język: dodaj polski "
                          "z opcją „Optyczne rozpoznawanie znaków”.")
        if r:
            raise BladOCR("Odczyt skanu się nie udał.")
        j = json.loads((k / "wynik.json").read_text(encoding="utf-8"))
        strony = []
        for x in j if isinstance(j, list) else [j]:
            linie = x["linie"] if isinstance(x["linie"], list) else [x["linie"]]
            strony.append([(w["t"], w["x"], w["x1"], w["y0"], w["y1"]) for w in linie if w])
        if len(strony) != len(obrazy):
            raise BladOCR("Odczyt skanu zgubił stronę.")
        return strony
    finally:
        folder.usun()


def czytaj(obrazy, postep=lambda opis: None):
    """obrazy: lista PNG. Zwraca (strony, czym): strona = str (Surya) albo lista wierszy z położeniem (Windows);
    czym = lista "surya"/"windows" dla kolejnych stron."""
    strony, czym = [None] * len(obrazy), ["windows"] * len(obrazy)
    kat = folder_suryi()
    if not kat:
        postep("Brak Suryi – skan czyta OCR Windows (słabszy). Instalacja Suryi: " + LINK)
    else:
        wolne = _wolne_na_karcie()
        if wolne is not None and wolne < WOLNE_NA_KARCIE_MB:
            postep(f"Karta jest zajęta (wolne {wolne} MB) – skan czyta OCR Windows (słabszy).")
        else:
            postep(f"Odczytuję skan na karcie, stron: {len(obrazy)}.")
            try:
                for i, t in enumerate(_surya(obrazy, kat, postep)):
                    if t is not None:
                        strony[i], czym[i] = t, "surya"
            except (BladOCR, OSError) as e:
                postep(f"{e} Skan czyta OCR Windows (słabszy).")
    brak = [i for i, s in enumerate(strony) if s is None]
    if brak:
        postep(f"OCR Windows, stron: {len(brak)}")
        for i, s in zip(brak, _windows([obrazy[i] for i in brak])):
            strony[i] = s
    return strony, czym
