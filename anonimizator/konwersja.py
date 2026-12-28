# -*- coding: utf-8 -*-
"""Konwersja formatów przez LibreOffice (tryb bez okna).

Zasada programu: format wejściowy = format wyjściowy. Formaty, których program nie edytuje wprost,
mają format ROBOCZY: .doc -> .docx, .xlsx -> .ods. Anonimizujemy kopię roboczą, a gotowy plik
(wersja dla AI i dokument po przywróceniu danych) konwertujemy z powrotem do formatu oryginału.
PDF czyta pdf.py (do .docx). Oryginał na dysku nigdy nie jest zmieniany."""

import os
import shutil
import subprocess

from . import tymczasowe

KANDYDACI_SOFFICE = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    r"E:\Programy\LibreOffice\program\soffice.exe",
)
# format oryginału -> format roboczy, na którym działa program
ROBOCZY = {".doc": ".docx", ".xlsx": ".ods"}
# nazwy filtrów LibreOffice dla formatu docelowego
FILTRY = {".docx": "docx", ".doc": "doc:MS Word 97", ".ods": "ods", ".xlsx": "xlsx:Calc MS Excel 2007 XML"}
GRUPY = ({".docx", ".doc"}, {".ods", ".xlsx"})   # konwersja możliwa tylko w obrębie grupy


class BladKonwersji(Exception):
    """Komunikat jest od razu zrozumiały dla użytkownika."""


def znajdz_soffice():
    sc = shutil.which("soffice")
    if sc:
        return sc
    for k in KANDYDACI_SOFFICE:
        if os.path.isfile(k):
            return k
    return None


def srodowisko():
    """Bez listy drukarek: inaczej soffice przy starcie łączy się z drukarką domyślną i potrafi pokazać jej okno."""
    return {**os.environ, "SAL_DISABLE_PRINTERLIST": "1"}


def mozna_konwertowac(z_ext, do_ext):
    return any(z_ext in g and do_ext in g for g in GRUPY)


def konwertuj(dane: bytes, z_ext: str, do_ext: str) -> bytes:
    """Zamienia plik z jednego formatu na drugi (np. '.docx' -> '.doc'). Ten sam format = bez zmian."""
    if z_ext == do_ext:
        return dane
    if not mozna_konwertowac(z_ext, do_ext):
        raise BladKonwersji(f"Nie umiem zamienić {z_ext} na {do_ext}.")
    soffice = znajdz_soffice()
    if not soffice:
        raise BladKonwersji(f"Do plików {z_ext}/{do_ext} potrzebny jest LibreOffice (nie znaleziono). "
                            "Zainstaluj go albo zapisz plik w nowszym formacie (.docx / .ods) i zaimportuj ponownie.")
    folder = tymczasowe.Folder("anon_konw_")
    kat = folder.sciezka
    try:
        we = os.path.join(kat, "wejscie" + z_ext)
        with open(we, "wb") as f:
            f.write(dane)
        wyj_kat = os.path.join(kat, "wyjscie")
        os.makedirs(wyj_kat)
        wy = os.path.join(wyj_kat, "wejscie" + do_ext)
        # KAŻDE wywołanie ma własny, tymczasowy profil LibreOffice (sprzątany w finally): równoległe
        # procesy i otwarty u użytkownika LibreOffice nie blokują się na wspólnym profilu.
        # Gdy pierwsza próba nie da pliku (rzadki wyścig przy starcie), jedna powtórka na NOWYM profilu.
        for proba in (1, 2):
            profil = "file:///" + os.path.join(kat, f"profil{proba}").replace("\\", "/")
            try:
                subprocess.run([soffice, f"-env:UserInstallation={profil}", "--headless", "--convert-to",
                                FILTRY[do_ext], "--outdir", wyj_kat, we], capture_output=True, timeout=180, env=srodowisko(),
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                raise BladKonwersji("Konwersja trwała za długo (LibreOffice nie odpowiada).")
            if os.path.isfile(wy):
                break
        if not os.path.isfile(wy):
            raise BladKonwersji(f"LibreOffice nie zdołał zamienić pliku {z_ext} na {do_ext} "
                                "(plik uszkodzony albo zaszyfrowany?).")
        with open(wy, "rb") as f:
            return f.read()
    finally:
        folder.usun()


def na_roboczy(dane: bytes, nazwa: str) -> bytes:
    """Plik w formacie oryginału (.doc/.xlsx) -> kopia robocza (.docx/.ods)."""
    z = os.path.splitext(nazwa)[1].lower()
    if z not in ROBOCZY:
        raise BladKonwersji("Nieobsługiwany format: " + nazwa)
    return konwertuj(dane, z, ROBOCZY[z])
