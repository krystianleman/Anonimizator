# -*- coding: utf-8 -*-
"""Jedno polecenie wydania: build .exe, samokontrola, podmiana dist\\Anonimizator i ZIP w wydanie\\.
Na dysku zostają najwyżej 3 wersje programu (bieżąca i 2 poprzednie), starsze idą do Kosza."""
import os
import re
import shutil
import subprocess
import sys
import zipfile

TU = os.path.dirname(os.path.abspath(__file__))
DIST, WYDANIE = os.path.join(TU, "dist"), os.path.join(TU, "wydanie")
ROB = os.path.join(TU, "porownanie", "tmp", "build")
ILE_WERSJI = 3


def wersja_kodu():
    with open(os.path.join(TU, "anonimizator", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'WERSJA = "([\d.]+)"', f.read()).group(1)


def do_kosza(sciezka):
    metoda = "DeleteDirectory" if os.path.isdir(sciezka) else "DeleteFile"
    subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName Microsoft.VisualBasic; "
                    f"[Microsoft.VisualBasic.FileIO.FileSystem]::{metoda}($env:DO_KOSZA,'OnlyErrorDialogs','SendToRecycleBin')"],
                   env=dict(os.environ, DO_KOSZA=sciezka), check=True)


def starsze_do_kosza(folder, wzor, ile):
    def numer(n):
        return tuple(int(x) for x in re.fullmatch(wzor, n).group(1).split("."))
    nazwy = sorted((n for n in os.listdir(folder) if re.fullmatch(wzor, n)), key=numer, reverse=True)
    for n in nazwy[ile:]:
        do_kosza(os.path.join(folder, n))
        print("do Kosza:", n)


def main():
    nowa = wersja_kodu()
    shutil.rmtree(ROB, ignore_errors=True)
    subprocess.run(["cmd", "/c", os.path.join(TU, "buduj.cmd"), os.path.join(ROB, "wyj"), os.path.join(ROB, "rob")], check=True)
    gotowy = os.path.join(ROB, "wyj", "Anonimizator")
    # PyInstaller bywa, że dokłada biblioteki CUDA drugi raz obok .exe (ok. 0,5 GB); program ładuje je z folderu nvidia
    wewn = os.path.join(gotowy, "_internal")
    for n in os.listdir(os.path.join(wewn, "nvidia", "cu13", "bin", "x86_64")):
        if os.path.isfile(os.path.join(wewn, n)):
            os.remove(os.path.join(wewn, n))
            print("usunięty dublet:", n)
    raport = os.path.join(ROB, "modele.txt")
    subprocess.run([os.path.join(gotowy, "Anonimizator.exe"), "--sprawdz-modele", raport], check=True, timeout=300)
    with open(raport, encoding="utf-8") as f:
        tresc = f.read()
    if not tresc.startswith("OK"):
        sys.exit("samokontrola .exe: " + tresc)
    print("samokontrola .exe:", tresc.splitlines()[:2])
    with open(os.path.join(gotowy, "wersja.txt"), "w", encoding="utf-8") as f:
        f.write(nowa)

    os.makedirs(DIST, exist_ok=True)
    os.makedirs(WYDANIE, exist_ok=True)
    biezaca = os.path.join(DIST, "Anonimizator")
    if os.path.isdir(biezaca):
        plik = os.path.join(biezaca, "wersja.txt")      # wydania do 0.2 nie miały tego pliku
        stara = open(plik, encoding="utf-8").read().strip() if os.path.exists(plik) else "0.2"
        if stara == nowa:
            do_kosza(biezaca)
        else:
            os.rename(biezaca, os.path.join(DIST, f"Anonimizator {stara}"))
    shutil.move(gotowy, biezaca)
    starsze_do_kosza(DIST, r"Anonimizator (\d+(?:\.\d+)+)", ILE_WERSJI - 1)

    cel = os.path.join(WYDANIE, f"Anonimizator_{nowa}.zip")
    with zipfile.ZipFile(cel, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for d, _, pliki in os.walk(biezaca):
            for n in pliki:
                p = os.path.join(d, n)
                z.write(p, os.path.relpath(p, DIST))
    starsze_do_kosza(WYDANIE, r"Anonimizator_(\d+(?:\.\d+)+)\.zip", ILE_WERSJI)
    # lokalna ścieżka do Suryi: po spakowaniu ZIP, więc nie trafia do paczki
    lokalna = os.path.join(TU, "ocr_folder.txt")
    if os.path.isfile(lokalna):
        shutil.copy(lokalna, biezaca)
    shutil.rmtree(ROB, ignore_errors=True)
    print(f"gotowe: {cel}, {os.path.getsize(cel) // 10 ** 6} MB")


if __name__ == "__main__":
    main()
