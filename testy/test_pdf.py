# -*- coding: utf-8 -*-
"""PDF na wejściu na FIKCYJNYCH dokumentach: tekstowy, skan, mieszany, z hasłem, z formularzem, OCR, pobierz_ocr.py.
Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_pdf.py [katalog_na_wyniki]"""

import contextlib
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BAZA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BAZA)

import pypdfium2 as pdfium  # noqa: E402
from docx import Document  # noqa: E402

import pobierz_ocr as P  # noqa: E402
from anonimizator import dokumenty as D, odczyt_skanow as OCR, pdf as PDF  # noqa: E402
from anonimizator.konwersja import srodowisko, znajdz_soffice  # noqa: E402
from anonimizator.odczyt_skanow.surya import silnik_ocr as SO  # noqa: E402
from anonimizator.silnik import Silnik  # noqa: E402
from anonimizator.tryby import SilnikBezSejfu  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol != "" and not warunek else ""),
          flush=True)


def pesel(rdzen):
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    return rdzen + str((10 - sum(int(c) * k for c, k in zip(rdzen, w)) % 10) % 10)


P_KOW, P_ZIE = pesel("1503251234"), pesel("8411025682")
ZAKAZANE = ["Kowalsk", "Zielińsk", "Lipow", "600 100 200", P_KOW, P_ZIE]
STRONA_1 = [f"Pacjent: Jan Kowalski, PESEL {P_KOW}",
            "Adres zamieszkania: ul. Lipowa 5, 00-950 Warszawa, telefon 600 100 200.",
            "Badanie przeprowadzono w gabinecie. Chłopiec współpracował chętnie i uważnie słuchał poleceń."]
STRONA_2 = [f"Matka: Anna Zielińska, PESEL {P_ZIE}",
            "Zalecenia: codzienne czytanie, zabawy ruchowe oraz kontrola za trzy miesiące."]


def zrob_docx(sc, strony):
    d = Document()
    for i, akapity in enumerate(strony):
        for t in akapity:
            d.add_paragraph(t)
        if i < len(strony) - 1:
            d.add_page_break()
    d.save(sc)


def do_pdf(docx, haslo=None):
    """PDF z warstwą tekstową zapisany przez LibreOffice; haslo -> zaszyfrowany."""
    kat = os.path.dirname(docx)
    filtr = "pdf"
    if haslo:
        filtr = ('pdf:writer_pdf_Export:{"EncryptFile":{"type":"boolean","value":"true"},'
                 '"DocumentOpenPassword":{"type":"string","value":"%s"}}' % haslo)
    profil = Path(kat, "_profil").as_uri()
    subprocess.run([znajdz_soffice(), f"-env:UserInstallation={profil}", "--headless", "--convert-to", filtr,
                    "--outdir", kat, docx], capture_output=True, timeout=180, check=True, env=srodowisko())
    with open(os.path.splitext(docx)[0] + ".pdf", "rb") as f:
        return f.read()


def do_skanu(dane, dpi=200):
    """Te same strony jako same obrazy (jak ze skanera)."""
    pdf = pdfium.PdfDocument(dane)
    obrazy = [pdf[i].render(scale=dpi / 72).to_pil().convert("RGB") for i in range(len(pdf))]
    pdf.close()
    b = io.BytesIO()
    obrazy[0].save(b, "PDF", save_all=True, append_images=obrazy[1:], resolution=dpi)
    return b.getvalue()


def zlacz(*czesci):
    nowy = pdfium.PdfDocument.new()
    for dane, strony in czesci:
        src = pdfium.PdfDocument(dane)
        nowy.import_pages(src, strony)
        src.close()
    b = io.BytesIO()
    nowy.save(b)
    nowy.close()
    return b.getvalue()


def _pdf_z_obiektow(obiekty):
    """Minimalny PDF: obiekty [(bytes)] numerowane od 1, pierwszy to katalog."""
    out, pozycje = bytearray(b"%PDF-1.7\n"), []
    for nr, o in enumerate(obiekty, 1):
        pozycje.append(len(out))
        out += b"%d 0 obj\n" % nr + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(obiekty) + 1)
    out += b"".join(b"%010d 00000 n \n" % p for p in pozycje)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(obiekty) + 1, xref)
    return bytes(out)


def _strumien(slownik, dane):
    return b"<< %s /Length %d >>\nstream\n" % (slownik, len(dane)) + dane + b"\nendstream"


def formularz(wartosc="Jan Kowalski", z_wygladem=True, etykieta=True):
    """Formularz z wypełnionym polem tekstowym. z_wygladem=False: sama wartość /V (tak zapisują niektóre programy)."""
    tresc = (b"BT /F1 12 Tf 60 750 Td (Karta zgloszenia dziecka do poradni, rok szkolny 2026/2027) Tj ET\n"
             b"BT /F1 12 Tf 60 700 Td (Imie i nazwisko dziecka:) Tj ET") if etykieta else b""
    ap = b"/AP << /N 7 0 R >>" if z_wygladem else b""
    obiekty = [
        b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [6 0 R] /DR << /Font << /F1 5 0 R >> >> "
        b"/DA (/F1 12 Tf 0 g) %s >> >>" % (b"" if z_wygladem else b"/NeedAppearances true"),
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Contents 4 0 R /Annots [6 0 R] >>",
        _strumien(b"", tresc),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (dziecko) /V (%s) /Rect [220 695 480 715] /F 4 /P 3 0 R "
        b"/DA (/F1 12 Tf 0 g) %s >>" % (wartosc.encode(), ap),
        _strumien(b"/Type /XObject /Subtype /Form /BBox [0 0 260 20] /Resources << /Font << /F1 5 0 R >> >>",
                  b"BT /F1 12 Tf 2 5 Td (%s) Tj ET" % wartosc.encode()),
    ]
    return _pdf_z_obiektow(obiekty)


def teksty_docx(dane):
    return "\n".join(p.text for p in Document(io.BytesIO(dane)).paragraphs)


@contextlib.contextmanager
def podmien(obiekt, **zmiany):
    stare = {k: getattr(obiekt, k) for k in zmiany}
    for k, v in zmiany.items():
        setattr(obiekt, k, v)
    try:
        yield
    finally:
        for k, v in stare.items():
            setattr(obiekt, k, v)


def blad(fn):
    try:
        fn()
    except PDF.BladPDF as e:
        return str(e)
    except Exception as e:
        return f"INNY WYJĄTEK {type(e).__name__}: {e}"
    return "brak błędu"


def odczytane(tekst, wymagane):
    plaski = "".join(tekst.split()).lower()
    return [w for w in wymagane if "".join(w.split()).lower() not in plaski]


def obieg(s, sc, opis):
    """import -> analiza -> wersja dla AI: .docx bez danych, źródło nietknięte."""
    with open(sc, "rb") as f:
        przed = f.read()
    fid, nowy = s.importuj_plik(sc)
    a = s.analizuj(fid)
    st, wzgl, lista = s.zatwierdz(a)
    sprawdz(f"{opis}: wersja dla AI powstaje", st == "gotowy" and str(wzgl).endswith(".docx"), f"{st} {wzgl} {lista}")
    if st != "gotowy":
        return a, ""
    with open(os.path.join(s.kat_ai, wzgl), "rb") as f:
        caly = str(wzgl) + "\n" + D.wszystkie_teksty_docx(f.read())
    wyc = [z for z in ZAKAZANE if z.lower() in caly.lower()]
    sprawdz(f"{opis}: bez danych osobowych w wersji dla AI", not wyc, f"{wyc}\n{caly}")
    sprawdz(f"{opis}: oryginał PDF nietknięty", Path(sc).read_bytes() == przed)
    sprawdz(f"{opis}: ponowny import tego samego pliku nie dubluje", s.importuj_plik(sc) == (fid, False))
    return a, caly


# ---------------- części testu ----------------

def test_tekstowy(tekstowy):
    wolania = []
    with podmien(OCR, czytaj=lambda *a, **k: wolania.append(1) or ([], [])):
        docx, uwagi = PDF.do_docx(tekstowy)
    t = teksty_docx(docx)
    sprawdz("tekstowy: bez OCR i bez uwag", not wolania and not uwagi, f"{wolania} {uwagi}")
    brak = odczytane(t, STRONA_1 + STRONA_2)
    sprawdz("tekstowy: cały tekst obu stron, akapity sklejone", not brak, f"{brak}\n{t}")


def test_akapity():
    w = [("Pacjent Jan", 50, 500, 0, 10), ("Kowalski był badany.", 50, 200, 12, 22),
         ("- punkt listy", 50, 200, 24, 34), ("Kowal-", 50, 500, 60, 70), ("ski i Nowak-", 50, 500, 72, 82),
         ("Kowalska", 50, 200, 84, 94)]
    a = PDF.akapity(w)
    sprawdz("akapity: nazwisko z końca wiersza sklejone", a[0] == "Pacjent Jan Kowalski był badany.", a)
    sprawdz("akapity: punkt listy osobno", a[1] == "- punkt listy", a)
    sprawdz("akapity: dzielenie wyrazu i kreska w nazwisku", a[2] == "Kowalski i Nowak-Kowalska", a)
    sprawdz("surya z_html: łamanie w akapicie to spacja, tabela przez |",
            SO.z_html("<p>Jan<br>Kowalski</p><table><tr><td>a</td><td>b</td></tr></table>") == "Jan Kowalski\na | b",
            repr(SO.z_html("<p>Jan<br>Kowalski</p><table><tr><td>a</td><td>b</td></tr></table>")))


def test_bledy(baza, tekstowy):
    zr = os.path.join(baza, "bledy")
    os.makedirs(zr)
    zrob_docx(os.path.join(zr, "h.docx"), [STRONA_1])
    z_haslem = do_pdf(os.path.join(zr, "h.docx"), haslo="tajne123")
    sprawdz("hasło: plik testowy naprawdę zaszyfrowany", b"/Encrypt" in z_haslem)
    k = blad(lambda: PDF.do_docx(z_haslem))
    sprawdz("hasło: zrozumiały komunikat", "hasłem" in k, k)
    s = SilnikBezSejfu(os.path.join(baza, "bledy_praca"))
    sc = os.path.join(zr, "h.pdf")
    k = blad(lambda: s.importuj_plik(sc))
    sprawdz("hasło: import przez silnik odmawia i nic nie zostawia", "hasłem" in k and not s.dane["pliki"], k)
    k = blad(lambda: PDF.do_docx(b"%PDF-1.7 to nie jest pdf"))
    sprawdz("uszkodzony: zrozumiały komunikat", "uszkodzony" in k, k)
    pusta = pdfium.PdfDocument.new()
    pusta.new_page(595, 842)
    b = io.BytesIO()
    pusta.save(b)
    k = blad(lambda: PDF.do_docx(b.getvalue()))
    sprawdz("pusta strona: odmowa „nie ma żadnego tekstu”", "żadnego tekstu" in k, k)
    skan = do_skanu(tekstowy)
    with podmien(OCR, czytaj=lambda obrazy, postep=None: ([""] * len(obrazy), ["surya"] * len(obrazy))):
        k = blad(lambda: PDF.do_docx(skan))
    sprawdz("OCR nic nie odczytał z niepustej strony: odmowa, nie ciche zgubienie", "strony 1" in k, k)
    with podmien(PDF, MAKS_STRON_OCR=1):
        k = blad(lambda: PDF.do_docx(skan))
    sprawdz("za długi skan: odmowa", "ponad 1 stron" in k, k)


def test_formularz(baza):
    for opis, dane in (("formularz", formularz()), ("formularz bez /AP (NeedAppearances)", formularz(z_wygladem=False))):
        try:
            docx, uwagi = PDF.do_docx(dane)
        except PDF.BladPDF as e:
            sprawdz(f"{opis}: wpisana wartość trafia do .docx", False, str(e))
            continue
        t = teksty_docx(docx)
        sprawdz(f"{opis}: wpisana wartość trafia do .docx", "Jan Kowalski" in t, t)
        sprawdz(f"{opis}: etykiety zostały", "Imie i nazwisko" in t, t)
    zr = os.path.join(baza, "form")
    os.makedirs(zr)
    sc = os.path.join(zr, "formularz.pdf")
    Path(sc).write_bytes(formularz())
    obieg(SilnikBezSejfu(os.path.join(baza, "form_praca")), sc, "formularz")


def test_ocr_windows(baza, tekstowy):
    zr = os.path.join(baza, "win")
    os.makedirs(zr)
    skan, mieszany = os.path.join(zr, "skan.pdf"), os.path.join(zr, "mieszany.pdf")
    Path(skan).write_bytes(do_skanu(tekstowy))
    Path(mieszany).write_bytes(zlacz((tekstowy, [0]), (do_skanu(tekstowy), [1])))
    postepy = []
    with podmien(OCR, folder_suryi=lambda: None):
        docx, uwagi = PDF.do_docx(Path(skan).read_bytes(), postepy.append)
        t = teksty_docx(docx)
        sprawdz("Windows, skan: komunikat o braku Suryi", any("Brak Suryi" in x for x in postepy), postepy)
        sprawdz("Windows, skan: uwaga o słabszym OCR", any("OCR Windows" in u for u in uwagi), uwagi)
        brak = odczytane(t, ["Jan Kowalski", P_KOW, "Zielińska", P_ZIE, "Lipowa 5"])
        sprawdz("Windows, skan: nazwiska, PESEL i adres odczytane", not brak, f"{brak}\n{t}")
        a, _ = obieg(Silnik_z_sejfem(baza), skan, "Windows, skan (z sejfem)")
        sprawdz("skan: uwagi odczytu wymuszają okno sprawdzania", any("OCR" in u for u in a.uwagi), a.uwagi)

        docx, uwagi = PDF.do_docx(Path(mieszany).read_bytes())
        t = teksty_docx(docx)
        brak = odczytane(t, ["Jan Kowalski", P_KOW, "Zielińska", P_ZIE])
        sprawdz("Windows, mieszany: strona tekstowa i strona ze skanu", not brak and uwagi, f"{brak} {uwagi}\n{t}")
        obieg(SilnikBezSejfu(os.path.join(baza, "win_praca")), mieszany, "Windows, mieszany")

    # zapasowe drogi do OCR Windows
    with podmien(OCR, folder_suryi=lambda: Path(baza), _wolne_na_karcie=lambda: 100):
        postepy = []
        strony, czym = OCR.czytaj([PDF_png(tekstowy)], postepy.append)
    sprawdz("karta zajęta: skan czyta OCR Windows", czym == ["windows"] and strony[0]
            and any("Karta jest zajęta" in x for x in postepy), f"{czym} {postepy}")

    def pada(*_a):
        raise OCR.BladOCR("Odczyt skanów na karcie się przerwał.")
    with podmien(OCR, folder_suryi=lambda: Path(baza), _wolne_na_karcie=lambda: 9000, _surya=pada):
        postepy = []
        strony, czym = OCR.czytaj([PDF_png(tekstowy)], postepy.append)
    sprawdz("Surya pada: skan czyta OCR Windows", czym == ["windows"] and strony[0]
            and any("przerwał" in x for x in postepy), f"{czym} {postepy}")
    with podmien(OCR, folder_suryi=lambda: Path(baza), _wolne_na_karcie=lambda: 9000,
                 _surya=lambda obrazy, *_a: ["tekst strony pierwszej", None]):
        strony, czym = OCR.czytaj([PDF_png(tekstowy), PDF_png(tekstowy, 1)])
    sprawdz("Surya zgubiła jedną stronę: tylko ona idzie do Windows", czym == ["surya", "windows"] and strony[1], czym)


def Silnik_z_sejfem(baza):
    s = Silnik(os.path.join(baza, "sejf"))
    s.zaloz("fikcyjne-haslo-testowe-1")
    return s


def PDF_png(dane, nr=0):
    pdf = pdfium.PdfDocument(dane)
    png = PDF._obraz(pdf[nr])[0]
    pdf.close()
    return png


def test_surya(baza, tekstowy):
    kat = OCR.folder_suryi()
    if not kat:
        print("NOT_RUN Surya: brak folderu z Suryą")
        return
    wolne = OCR._wolne_na_karcie()
    if wolne is not None and wolne < OCR.WOLNE_NA_KARCIE_MB:
        print(f"NOT_RUN Surya: karta zajęta (wolne {wolne} MB, potrzeba {OCR.WOLNE_NA_KARCIE_MB})")
        return
    postepy = []
    docx, uwagi = PDF.do_docx(do_skanu(tekstowy), postepy.append)
    t = teksty_docx(docx)
    sprawdz("Surya, skan: odczytała obie strony", any("Surya" in u and "Windows" not in u for u in uwagi),
            f"{uwagi} {postepy}")
    brak = odczytane(t, ["Jan Kowalski", P_KOW, "Zielińska", P_ZIE, "Lipowa 5"])
    sprawdz("Surya, skan: nazwiska, PESEL i adres odczytane", not brak, f"{brak}\n{t}")
    zr = os.path.join(baza, "surya")
    os.makedirs(zr)
    sc = os.path.join(zr, "mieszany_surya.pdf")
    Path(sc).write_bytes(zlacz((tekstowy, [0]), (do_skanu(tekstowy), [1])))
    obieg(SilnikBezSejfu(os.path.join(baza, "surya_praca")), sc, "Surya, mieszany")


class Odpowiedz(io.BytesIO):
    def __init__(self, dane, status=200):
        super().__init__(dane)
        self.status = status


def test_pobierz(baza):
    """pobierz_ocr.py bez sieci i bez modeli: urlopen, pip i llama-server są udawane."""
    kat = Path(baza, "pobierz")
    kat.mkdir()
    tresc = b"fikcyjny plik modelu" * 100
    sha = hashlib.sha256(tresc).hexdigest()
    zapytania = []

    def serwer(dane, status=200):
        def urlopen(z, timeout=None):
            zapytania.append((z.full_url, z.get_header("Range")))
            return Odpowiedz(dane, status)
        return urlopen

    def wyjscie(fn):
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                fn()
        except SystemExit as e:
            return str(e)
        return "OK"

    with podmien(P.urllib.request, urlopen=serwer(tresc)), podmien(P.time, sleep=lambda s: None):
        w = wyjscie(lambda: P.pobierz("https://przyklad.invalid/a", kat / "a", sha))
        sprawdz("pobierz: plik zapisany, .czesc znika", w == "OK" and (kat / "a").read_bytes() == tresc
                and not (kat / "a.czesc").exists(), w)
        ile = len(zapytania)
        w = wyjscie(lambda: P.pobierz("https://przyklad.invalid/a", kat / "a", sha))
        sprawdz("pobierz: gotowego pliku nie pobiera drugi raz", w == "OK" and len(zapytania) == ile, zapytania)
        w = wyjscie(lambda: P.pobierz("https://przyklad.invalid/b", kat / "b", "0" * 64))
        sprawdz("pobierz: zła suma = FAIL i nic nie zostaje", w.startswith("FAIL") and not (kat / "b").exists()
                and not (kat / "b.czesc").exists(), w)
    (kat / "c.czesc").write_bytes(tresc[:500])
    zapytania.clear()
    with podmien(P.urllib.request, urlopen=serwer(tresc[500:], 206)):
        w = wyjscie(lambda: P.pobierz("https://przyklad.invalid/c", kat / "c", sha))
    sprawdz("pobierz: wznawia od miejsca przerwania (Range, 206)", w == "OK" and (kat / "c").read_bytes() == tresc
            and zapytania[0][1] == "bytes=500-", f"{w} {zapytania}")
    (kat / "d.czesc").write_bytes(tresc[:500])
    with podmien(P.urllib.request, urlopen=serwer(tresc, 200)):
        w = wyjscie(lambda: P.pobierz("https://przyklad.invalid/d", kat / "d", sha))
    sprawdz("pobierz: serwer bez wznawiania (200) nadpisuje od zera", w == "OK" and (kat / "d").read_bytes() == tresc, w)

    def zerwane(z, timeout=None):
        raise OSError("brak sieci")
    with podmien(P.urllib.request, urlopen=zerwane), podmien(P.time, sleep=lambda s: None):
        w = wyjscie(lambda: P.pobierz("https://przyklad.invalid/e", kat / "e", sha))
    sprawdz("pobierz: brak sieci = FAIL po próbach", w.startswith("FAIL"), w)

    # cały przebieg main() do wskazanego folderu
    cel, polecenia = kat / "cel" / "surya", []

    def udawane_pobierz(url, plik, _sha):
        if plik.suffix == ".zip":
            with zipfile.ZipFile(plik, "w") as z:
                z.writestr("llama-server.exe" if plik.name.startswith("llama") else "cudart64_13.dll", "x")
        else:
            plik.write_bytes(b"x")

    def udawane_run(polecenie, **_k):
        polecenia.append(polecenie)
        if polecenie[1:3] == ["-m", "venv"]:
            (Path(polecenie[3]) / "Scripts").mkdir(parents=True)
            (Path(polecenie[3]) / "Scripts" / "python.exe").write_bytes(b"x")

    with podmien(P, pobierz=udawane_pobierz), podmien(P.subprocess, run=udawane_run), \
            podmien(P.sys, argv=["pobierz_ocr.py", str(cel)]):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            P.main()
    sprawdz("main: folder kompletny dla programu (folder_suryi go uzna)",
            all((cel / p).is_file() for p in ("llama/llama-server.exe", "modele/surya-2.5.gguf",
                                              "modele/surya-2.5-mmproj.gguf", "python/Scripts/python.exe")))
    with podmien(os, environ=dict(os.environ, ANONIMIZATOR_OCR=str(cel))):
        sprawdz("main: ANONIMIZATOR_OCR wskazuje ten folder", OCR.folder_suryi() == cel, OCR.folder_suryi())
    sprawdz("main: pip z przypiętymi wersjami i komunikat o ocr_folder.txt",
            any("surya_ocr==0.24.1" in p for p in polecenia) and "ocr_folder.txt" in buf.getvalue(), buf.getvalue())


def main():
    baza, wyniki_kat = tempfile.mkdtemp(prefix="anon_pdf_"), sys.argv[1] if len(sys.argv) > 1 else None
    try:
        zr = os.path.join(baza, "zrodla")
        os.makedirs(zr)
        zrob_docx(os.path.join(zr, "karta.docx"), [STRONA_1, STRONA_2])
        tekstowy = do_pdf(os.path.join(zr, "karta.docx"))
        os.remove(os.path.join(zr, "karta.docx"))
        shutil.rmtree(os.path.join(zr, "_profil"), ignore_errors=True)

        test_akapity()
        test_tekstowy(tekstowy)
        obieg(SilnikBezSejfu(os.path.join(baza, "tekst_praca")), os.path.join(zr, "karta.pdf"), "tekstowy")
        test_bledy(baza, tekstowy)
        test_formularz(baza)
        test_ocr_windows(baza, tekstowy)
        test_surya(baza, tekstowy)
        test_pobierz(baza)
        if wyniki_kat:
            shutil.copytree(baza, wyniki_kat, dirs_exist_ok=True)
    finally:
        shutil.rmtree(baza, ignore_errors=True)
    print(f"WYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    sys.exit(not all(WYNIKI))


if __name__ == "__main__":
    main()
