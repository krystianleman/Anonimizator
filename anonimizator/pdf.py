# -*- coding: utf-8 -*-
"""PDF -> roboczy .docx. Tekst z warstwy tekstowej (pypdfium2), a strony bez niej (skany) przez OCR.

Do .docx trafia sam tekst: obrazy, pieczątki, podpisy, załączniki i metadane PDF nie przechodzą.
Wiersze są sklejane w akapity, bo imię i nazwisko przełamane na końcu wiersza nie dałyby się ukryć."""

import io
import re

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from docx import Document

from . import odczyt_skanow
from .praca import sprawdz_stop

MIN_ZNAKOW = 40          # mniej tekstu na stronie z grafiką = strona do OCR
MIN_PRZY_SKANIE = 200    # przy obrazie na pół strony tyle tekstu to najwyżej nagłówek lub pieczątka
MAKS_STRON_OCR = 60
MAKS_BOK = 3400          # px; większych obrazów OCR w Windows nie przyjmuje
ZNAKI_SPOZA_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
PUNKT_LISTY = re.compile(r"(?:[-•*–]\s|\d{1,2}[.)]\s|[a-z]\)\s)")


class BladPDF(Exception):
    """Komunikat jest od razu zrozumiały dla użytkownika."""


def akapity(linie):
    """linie: [(tekst, x0, x1, góra, dół)], oś y w dół. Zwraca listę akapitów."""
    linie = [x for x in linie if x[0].strip()]
    if not linie:
        return []
    lewy, prawy = min(x[1] for x in linie), max(x[2] for x in linie)
    prog = prawy - 0.15 * (prawy - lewy)        # wiersz sięgający dalej został złamany, nie zakończony
    wynik, poprz = [], None
    for t, _x0, x1, gora, dol in linie:
        t = t.strip()
        if poprz:
            p_x1, p_gora, p_dol = poprz
            wys = max(p_dol - p_gora, dol - gora, 1)
            ostatni = wynik[-1]
            dzielony = ostatni.endswith("-") and len(ostatni) > 1 and not ostatni[-2].isspace()
            if -0.5 * wys <= gora - p_dol <= 0.8 * wys and not PUNKT_LISTY.match(t) \
                    and (p_x1 >= prog or dzielony or t[0].islower()):
                if dzielony:                    # „Kowal-/ski” -> Kowalski, „Nowak-/Kowalska” zostaje z kreską
                    wynik[-1] = (ostatni[:-1] if t[0].islower() else ostatni) + t
                else:
                    wynik[-1] = ostatni + " " + t
                poprz = (x1, gora, dol)
                continue
        wynik.append(t)
        poprz = (x1, gora, dol)
    return wynik


def _linie_strony(tp):
    """Wiersze warstwy tekstowej z ich położeniem."""
    linie, znaki, ramki = [], [], []

    def koniec():
        if ramki:
            linie.append(("".join(znaki), min(r[0] for r in ramki), max(r[2] for r in ramki),
                          -max(r[3] for r in ramki), -min(r[1] for r in ramki)))
        znaki.clear()
        ramki.clear()

    for i in range(tp.count_chars()):
        kod = pdfium_c.FPDFText_GetUnicode(tp, i)
        z = chr(kod) if kod <= 0x10FFFF else " "
        if z in "\r\n":
            koniec()
            continue
        if z in "\x02\ufffe\xad":               # tak pdfium oznacza dzielenie wyrazu na końcu wiersza
            z = "-"
        znaki.append(z)
        if not z.isspace():
            ramki.append(tp.get_charbox(i))
    koniec()
    return linie


def _grafika(strona):
    """(czy na stronie jest coś poza tekstem, udział największego obrazu w powierzchni strony)."""
    szer, wys = strona.get_size()
    jest, najwiekszy = False, 0.0
    for o in strona.get_objects(max_depth=4):
        if o.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
            continue
        jest = True
        if o.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
            l, d, p, g = o.get_bounds()
            najwiekszy = max(najwiekszy, (p - l) * (g - d) / max(szer * wys, 1))
    return jest, najwiekszy


def _obraz(strona):
    """(PNG strony, czy kartka jest praktycznie pusta)."""
    szer, wys = strona.get_size()
    skala = min(220 / 72, MAKS_BOK / max(szer, wys))
    obraz = strona.render(scale=skala, may_draw_forms=True).to_pil().convert("RGB")
    histogram = obraz.convert("L").histogram()
    pusta = sum(histogram[:160]) < 0.0005 * obraz.width * obraz.height
    b = io.BytesIO()
    obraz.save(b, "PNG")
    return b.getvalue(), pusta


def _otworz(dane):
    try:
        pdf = pdfium.PdfDocument(dane)
        pdf.init_forms()                        # bez tego wypełnione pola formularza nie mają wyglądu
        return pdf
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise BladPDF("PDF jest zabezpieczony hasłem. Zapisz kopię bez hasła.") from None
        raise BladPDF("PDF jest uszkodzony – nie da się go otworzyć.") from None


def do_docx(dane: bytes, postep=lambda opis: None):
    """Zwraca (bajty .docx, uwagi do sprawdzenia przez człowieka)."""
    pdf = _otworz(dane)
    strony, do_ocr, obrazy, puste = [], [], [], []
    ze_skanu, duze_obrazy = False, []
    try:
        for nr in range(len(pdf)):
            sprawdz_stop()
            strona = pdf[nr]
            if pdfium_c.FPDFPage_Flatten(strona, pdfium_c.FLAT_NORMALDISPLAY) == pdfium_c.FLATTEN_SUCCESS:
                strona.close()                  # pola formularzy i dopiski stają się zwykłą treścią strony
                strona = pdf[nr]
            tp = strona.get_textpage()
            linie = _linie_strony(tp)
            tp.close()
            znakow = sum(len(x[0].strip()) for x in linie)
            grafika, obraz = _grafika(strona)
            ze_skanu |= obraz >= 0.5            # warstwa tekstowa skanu to też wynik OCR
            strony.append(akapity(linie))
            if grafika and (znakow < MIN_ZNAKOW or obraz >= 0.5 and znakow < MIN_PRZY_SKANIE):
                png, pusta = _obraz(strona)
                do_ocr.append(nr)
                obrazy.append(png)
                puste.append(pusta)
                if len(do_ocr) > MAKS_STRON_OCR:
                    raise BladPDF(f"Skan ma ponad {MAKS_STRON_OCR} stron. Podziel go na części.")
            elif 0.2 <= obraz < 0.5:
                duze_obrazy.append(nr + 1)
            strona.close()
    finally:
        pdf.close()

    czym = []
    if obrazy:
        try:
            teksty, czym = odczyt_skanow.czytaj(obrazy, postep)
        except odczyt_skanow.BladOCR as e:
            raise BladPDF(str(e)) from None
        for nr, pusta, t in zip(do_ocr, puste, teksty):
            odczytane = [w.strip() for w in t.split("\n") if w.strip()] if isinstance(t, str) else akapity(t)
            if not odczytane and not pusta and not strony[nr]:
                raise BladPDF(f"Nie udało się odczytać strony {nr + 1}. Pliku nie importuję, żeby nic nie zginęło po cichu.")
            strony[nr] = odczytane or strony[nr]
    if not any(strony):
        raise BladPDF("W tym PDF nie ma żadnego tekstu.")

    uwagi = []
    if do_ocr:
        silniki = " i ".join(n for k, n in (("surya", "Surya"), ("windows", "OCR Windows – słabszy")) if k in czym)
        uwagi.append(f"Skan odczytany przez OCR ({silniki}): porównaj z oryginałem. Źle odczytane nazwisko lub numer "
                     "nie zostanie ukryte.")
    elif ze_skanu:
        uwagi.append("Skan z gotową warstwą tekstową nieznanej jakości: porównaj z oryginałem.")
    if duze_obrazy:
        uwagi.append("Obrazów z PDF nie ma w wersji dla AI (strony: " + ", ".join(map(str, duze_obrazy)) + ").")

    doc = Document()
    for akapity_strony in strony:
        for t in akapity_strony:
            doc.add_paragraph(ZNAKI_SPOZA_XML.sub("", t))
    b = io.BytesIO()
    doc.save(b)
    return b.getvalue(), uwagi
