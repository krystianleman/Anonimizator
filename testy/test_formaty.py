# -*- coding: utf-8 -*-
"""Test formatów .ods / .doc / .xlsx / .docx / .txt / .md i blokady PDF na FIKCYJNYCH danych. Uruchom: py -3.12 testy\\test_formaty.py"""

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document  # noqa: E402

from anonimizator import dokumenty as D  # noqa: E402
from anonimizator import ods as O  # noqa: E402
from anonimizator.konwersja import BladKonwersji, znajdz_soffice, konwertuj  # noqa: E402
from anonimizator.silnik import Silnik, RX_TOKEN  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append((nazwa, bool(warunek)))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


def pesel(rr, mm, dd, seria):
    p = f"{rr:02d}{mm:02d}{dd:02d}{seria:04d}"
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    s = sum(int(p[i]) * w[i] for i in range(10))
    return p + str((10 - s % 10) % 10)


P_ADA = pesel(91, 5, 17, 3321)
P_BRO = pesel(58, 1, 9, 2205)
P_ZYG = pesel(70, 11, 23, 4418)
P_HEL = pesel(85, 7, 2, 1127)
ZAKAZANE = ["Malinowski", "Malinowska", "Malinowskiego", "Cieślak", "Cieślaka", P_ADA, P_BRO, "602 333 444",
            "Jan Malinowski", "Ewa Cieślak", "Brzozowa", "Brzozowej", "Wójcik", "Wójcika", "Zygmunt Wójcik", P_ZYG,
            "Nowicka", "Helena Nowicka", P_HEL]

NSX = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
       'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
       'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
       'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
       'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
       'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
       'xmlns:calcext="urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0" '
       'xmlns:xlink="http://www.w3.org/1999/xlink"')


def komorka(tekst):
    return (f'<table:table-cell office:value-type="string" calcext:value-type="string">'
            f'<text:p>{tekst}</text:p></table:table-cell>')


def zrob_ods(sc):
    """Prawdziwy .ods zapisany przez LibreOffice (z xlsx zbudowanego w openpyxl): komórki, liczba-PESEL,
    nazwa arkusza z nazwiskiem, komentarz, nagłówek/stopka, formuła, autor, imię pocięte na spany."""
    from openpyxl import Workbook
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    from openpyxl.comments import Comment
    wb = Workbook()
    ws = wb.active
    ws.title = "Wyniki Malinowska Ada"
    ws["A1"] = "Pacjentka: Ada Malinowska"
    ws["B1"] = f"PESEL {P_ADA}"
    ws["A2"] = int(P_ADA)
    ws["B2"] = CellRichText("Kontakt: ", TextBlock(InlineFont(b=True), "Malinow"), "ska, tel. 602 333 444")
    ws["A3"] = "Ada Malinowska"
    ws["B3"] = "Glukoza 5,4 mmol/l"
    ws["B3"].comment = Comment("Sprawdzić u Ewy Cieślak", "Jan Malinowski")
    ws["A4"] = "=1+2"
    ws.oddHeader.center.text = "Gabinet – karta: Ada Malinowska"
    ws.oddFooter.center.text = "Lekarz prowadzący: ul. Brzozowa 12, Cieślak"
    ws2 = wb.create_sheet("Podsumowanie")
    ws2["A1"] = "='Wyniki Malinowska Ada'!A3"
    wb.properties.creator = "Jan Malinowski"
    wb.properties.title = "Karta Ada Malinowska"
    kat = os.path.dirname(sc)
    tmp = os.path.join(kat, "_arkusz.xlsx")
    wb.save(tmp)
    soffice = znajdz_soffice()
    if not soffice:
        raise RuntimeError("Brak LibreOffice – nie da się przygotować testowego .ods")
    subprocess.run([soffice, "--headless", "--convert-to", "ods", "--outdir", kat, tmp],
                   capture_output=True, timeout=180)
    os.replace(os.path.join(kat, "_arkusz.ods"), sc)
    os.remove(tmp)


def zrob_docx_do_doc(sc_docx):
    d = Document()
    d.add_paragraph("Karta pacjenta")
    d.add_paragraph(f"Pacjent: Bronisław Cieślak, PESEL {P_BRO}")
    d.add_paragraph("Zalecenia przekazano Bronisławowi Cieślakowi.")
    d.save(sc_docx)


def zrob_xlsx(sc):
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    wb = Workbook()
    ws = wb.active
    ws.title = "Karta Nowicka"
    ws["A1"] = "Pacjentka: Helena Nowicka"
    ws["B1"] = f"PESEL {P_HEL}"
    ws["A2"] = int(P_HEL)
    ws["A3"] = "Helena Nowicka"
    ws["B3"] = "Ciśnienie 130/85"
    ws["B3"].comment = Comment("Zadzwonić do Heleny Nowickiej", "Jan Malinowski")
    ws["A4"] = "=2+3"
    ws.oddHeader.center.text = "Karta: Helena Nowicka"
    ws.oddFooter.center.text = "Gabinet, ul. Brzozowa 12"
    wb.properties.creator = "Jan Malinowski"
    wb.save(sc)


def tekst_dowolny(dane, ext):
    """Surowy tekst pliku w dowolnym z obsługiwanych formatów (do sprawdzania szczelności)."""
    if ext == ".docx":
        return D.wszystkie_teksty_docx(dane)
    if ext == ".ods":
        return O.wszystkie_teksty_ods(dane)
    if ext == ".doc":
        return D.wszystkie_teksty_docx(konwertuj(dane, ".doc", ".docx"))
    if ext == ".xlsx":
        return O.wszystkie_teksty_ods(konwertuj(dane, ".xlsx", ".ods"))
    return dane.decode("utf-8", errors="replace")


def tekst_czytelny(dane, ext):
    if ext == ".docx":
        return D.tekst_docx(dane)
    if ext == ".ods":
        return O.tekst_ods(dane)
    if ext == ".doc":
        return D.tekst_docx(konwertuj(dane, ".doc", ".docx"))
    if ext == ".xlsx":
        return O.tekst_ods(konwertuj(dane, ".xlsx", ".ods"))
    return dane.decode("utf-8", errors="replace")


def main():
    baza = tempfile.mkdtemp(prefix="anon_fmt_")
    try:
        zr = os.path.join(baza, "zrodla")
        os.makedirs(zr)
        zrob_ods(os.path.join(zr, "ada.ods"))
        zrob_xlsx(os.path.join(zr, "helena.xlsx"))
        # PDF: jawnie zablokowany (decyzja 2026-11-29) - nawet poprawny plik nie może trafić do sejfu
        open(os.path.join(zr, "karta.pdf"), "wb").write(b"%PDF-1.4\nPacjent: Zygmunt Wojcik\n%%EOF")
        d = Document()
        d.add_paragraph(f"Pacjent: Zygmunt Wójcik, PESEL {P_ZYG}")
        d.add_paragraph("Zalecenia przekazano Zygmuntowi Wójcikowi.")
        d.add_paragraph("Adres zamieszkania: Brzozowa 12/3, Warszawa")   # ulica bez ul.
        d.save(os.path.join(zr, "zygmunt.docx"))
        open(os.path.join(zr, "zygmunt.txt"), "w", encoding="utf-8").write(
            f"Pacjent: Zygmunt Wójcik, PESEL {P_ZYG}\nMieszka przy Brzozowej 12/3.\nKontrola za miesiąc.\n")
        open(os.path.join(zr, "zygmunt.md"), "w", encoding="utf-8").write(
            f"# Notatka\nPacjent: Zygmunt Wójcik, PESEL {P_ZYG}\n")
        soffice = znajdz_soffice()
        sprawdz("LibreOffice znaleziony na komputerze", bool(soffice), str(soffice))
        tmp_docx = os.path.join(baza, "bro.docx")
        zrob_docx_do_doc(tmp_docx)
        subprocess.run([soffice, "--headless", "--convert-to", "doc", "--outdir", zr, tmp_docx],
                       capture_output=True, timeout=180)
        sprawdz("przygotowano plik .doc do testu", os.path.isfile(os.path.join(zr, "bro.doc")))
        # konwersja musi działać, gdy równolegle pracują inne procesy soffice (np. otwarty LibreOffice)
        import threading
        dane_x = open(os.path.join(zr, "helena.xlsx"), "rb").read()
        wyn_rown = []

        def rown():
            try:
                konwertuj(dane_x, ".xlsx", ".ods")
                wyn_rown.append(True)
            except BladKonwersji as e:
                wyn_rown.append(str(e))

        obcy = subprocess.Popen([soffice, "--headless", "--convert-to", "ods", "--outdir", baza,
                                 os.path.join(zr, "helena.xlsx")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        watki = [threading.Thread(target=rown) for _ in range(3)]
        for w in watki:
            w.start()
        for w in watki:
            w.join()
        obcy.wait()
        sprawdz("konwersja działa przy 3 równoległych konwersjach i obcym procesie soffice (własny profil)",
                wyn_rown == [True, True, True], str(wyn_rown))
        przed = {n: open(os.path.join(zr, n), "rb").read() for n in os.listdir(zr)}

        s = Silnik(os.path.join(baza, "Dokumentacja AI"))
        s.zaloz("Testowe-Haslo-123!")
        pdfy = []
        pliki, inne = s.zbierz_pliki([zr], pdfy)
        sprawdz("zbieranie: 6 obsługiwanych (.ods .xlsx .docx .doc .txt .md), PDF osobno jako zablokowany",
                len(pliki) == 6 and len(pdfy) == 1 and os.path.basename(pdfy[0]) == "karta.pdf" and not inne,
                f"{len(pliki)} {pdfy} {inne}")
        try:
            s.importuj_plik(os.path.join(zr, "karta.pdf"))
            blokada = False
        except IOError as e:
            blokada = "Pominięto PDF (format niewspierany): karta.pdf" in str(e)
        sprawdz("importuj_plik(PDF) odmawia z komunikatem po polsku", blokada)

        wyniki = {}
        for sc in pliki:
            n = os.path.basename(sc)
            fid, _ = s.importuj_plik(sc)
            a = s.analizuj(fid)
            wyniki[n] = (s.zatwierdz(a), a, fid)
        sprawdz("PDF: brak wpisu w rejestrze plików, brak śladu w sejfie i w folderze dla AI",
                not any("karta" in (p.get("nazwa") or "") for p in s.dane["pliki"].values())
                and not any(f.lower().endswith(".pdf") for _k, _d, fs in os.walk(os.path.join(baza, "Dokumentacja AI"))
                            for f in fs)
                and sum(1 for p in s.dane["pliki"].values() if p["rodzaj"] == "oryginal") == 6)
        sprawdz("oryginały na dysku nietknięte (bajt w bajt)",
                all(open(os.path.join(zr, n), "rb").read() == b for n, b in przed.items()))

        # --- zasada: format wejściowy = wyjściowy ---
        ai_pliki = {}
        for n, (st, a, fid) in wyniki.items():
            sprawdz(f"{n}: wersja dla AI utworzona", st[0] == "gotowy", str(st))
            if st[0] == "gotowy":
                ai_pliki[n] = os.path.join(s.kat_ai, st[1])
                sprawdz(f"{n}: rozszerzenie wersji dla AI = rozszerzenie wejścia",
                        os.path.splitext(ai_pliki[n])[1].lower() == os.path.splitext(n)[1].lower(), st[1])

        # --- szczelność (każdy format, po konwersji tam i z powrotem) ---
        wycieki = []
        for n, sc in ai_pliki.items():
            ext = os.path.splitext(sc)[1].lower()
            txt = tekst_dowolny(open(sc, "rb").read(), ext)
            plaski = re.sub(r"\s+", " ", txt)
            for z in ZAKAZANE:
                if z in txt or z in plaski or z in os.path.basename(sc):
                    wycieki.append((n, z))
            if ext in (".ods", ".docx") and "MINIATURA_W_PLIKU" in txt:   # dla .xlsx miniaturę dodaje dopiero sama konwersja kontrolna
                wycieki.append((n, "miniatura"))
        sprawdz("ŻADNYCH danych osobowych w wersjach dla AI we WSZYSTKICH formatach (.ods .xlsx .docx .doc "
                ".txt .md; komórki, nagłówek, stopka, arkusz, komentarz, meta, PESEL jako liczba)",
                not wycieki, str(wycieki))
        ods_ai = ai_pliki["ada.ods"]
        print("     --- tekst .ods dla AI ---")
        for linia in O.tekst_ods(open(ods_ai, "rb").read()).splitlines():
            print("     | " + linia)
        z = zipfile.ZipFile(ods_ai)
        sprawdz("plik .ods dla AI poprawny: mimetype pierwszy i bez kompresji",
                z.namelist()[0] == "mimetype" and z.infolist()[0].compress_type == zipfile.ZIP_STORED)
        tresc_ai = z.read("content.xml").decode("utf-8")
        nazwa_arkusza = re.search(r'table:name="([^"]*PACJENT_\d+)"', tresc_ai)
        sprawdz("nazwa arkusza z danymi zastąpiona znacznikiem, bez nawiasów kwadratowych",
                nazwa_arkusza is not None and "[" not in nazwa_arkusza.group(1), tresc_ai[:200])
        sprawdz("formuły liczbowe zostają, a formuły z danymi osobowymi w wyniku zamieniono na wartość",
                "of:=1+2" in tresc_ai and "Malinowsk" not in tresc_ai and "Wyniki Malinowska" not in tresc_ai)
        print("     --- tekst .xlsx dla AI ---")
        for linia in tekst_czytelny(open(ai_pliki["helena.xlsx"], "rb").read(), ".xlsx").splitlines():
            print("     | " + linia)

        # --- odpowiedź AI w .ods i przywracanie ---
        tok = re.search(r"PACJENT_\d{4}", O.tekst_ods(open(ods_ai, "rb").read())).group(0)
        wejscie = open(ods_ai, "rb").read().decode("latin1")
        nowy_ods = os.path.join(s.kat_od_ai, tok, "odp.ods")
        os.makedirs(os.path.dirname(nowy_ods), exist_ok=True)
        # odpowiedź = ten sam arkusz + dopisany akapit ze znacznikami w komórce
        zrodlo = zipfile.ZipFile(ods_ai)
        with zipfile.ZipFile(nowy_ods, "w") as zo:
            for info in zrodlo.infolist():
                b = zrodlo.read(info.filename)
                if info.filename == "content.xml":
                    c = b.decode("utf-8")
                    c = c.replace("</table:table-row>",
                                  f'<table:table-cell office:value-type="string"><text:p>Podsumowanie: [{tok}] '
                                  f'wymaga kontroli, PESEL [PESEL_{tok[8:]}]</text:p></table:table-cell></table:table-row>',
                                  1)
                    b = c.encode("utf-8")
                zo.writestr(info, b, compress_type=info.compress_type)
        rap = s.przetworz_od_ai(nowy_ods)
        gotowy = s.z_sejfu(rap["fid"])
        tekst = O.tekst_ods(gotowy)
        sprawdz("przywrócono dane w .ods (imię, nazwisko, PESEL)",
                "Ada Malinowska" in tekst and P_ADA in tekst, tekst[:300])
        sprawdz("brak znaczników po przywróceniu w .ods",
                not [m for m in RX_TOKEN.finditer(tekst)], str([m.group(0) for m in RX_TOKEN.finditer(tekst)]))
        zg = zipfile.ZipFile(io.BytesIO(gotowy))
        c = zg.read("content.xml").decode("utf-8")
        sprawdz("wstawione dane w .ods mają żółte tło (styl + span)",
                'fo:background-color="#ffff00"' in c and "AnonimizatorZaznaczenie" in c)
        sprawdz("przywrócony .ods daje się wczytać (poprawny XML, arkusz ma nazwę z danymi bez nawiasów)",
                re.search(r'table:name="[^"\[\]]+"', c) is not None)
        # LibreOffice musi umieć otworzyć wynik – konwersja do csv
        if soffice:
            kat = os.path.join(baza, "csv")
            os.makedirs(kat)
            sc = os.path.join(kat, "g.ods")
            open(sc, "wb").write(gotowy)
            subprocess.run([soffice, "--headless", "--convert-to", "csv", "--outdir", kat, sc],
                           capture_output=True, timeout=180)
            csv = os.path.join(kat, "g.csv")
            sprawdz("LibreOffice otwiera przywrócony .ods (konwersja do CSV działa)", os.path.isfile(csv)
                    and "Malinowska" in open(csv, encoding="utf-8", errors="replace").read())
            ai_csv_dir = os.path.join(baza, "csv_ai")
            os.makedirs(ai_csv_dir)
            sc2 = os.path.join(ai_csv_dir, "a.ods")
            open(sc2, "wb").write(open(ods_ai, "rb").read())
            subprocess.run([soffice, "--headless", "--convert-to", "csv", "--outdir", ai_csv_dir, sc2],
                           capture_output=True, timeout=180)
            sprawdz("LibreOffice otwiera także .ods dla AI", os.path.isfile(os.path.join(ai_csv_dir, "a.csv")))

        # --- .doc/.xlsx/.docx/.txt/.md: przywracanie w formacie ORYGINAŁU ---
        def odpowiedz(nazwa_ai_plik, ext_ai):
            """Symuluje odpowiedź AI: bierze wersję dla AI, ewentualnie zmienia format, wrzuca do Od_AI."""
            dane = open(ai_pliki[nazwa_ai_plik], "rb").read()
            ext0 = os.path.splitext(ai_pliki[nazwa_ai_plik])[1].lower()
            if ext_ai != ext0:
                dane = konwertuj(dane, ext0, ext_ai)
            pod = os.path.basename(os.path.dirname(ai_pliki[nazwa_ai_plik]))
            rdzen = os.path.splitext(os.path.basename(ai_pliki[nazwa_ai_plik]))[0]
            sc = os.path.join(s.kat_od_ai, pod, rdzen + ext_ai)
            os.makedirs(os.path.dirname(sc), exist_ok=True)
            open(sc, "wb").write(dane)
            return s.przetworz_od_ai(sc)

        przypadki = [("bro.doc", ".doc", "Bronisław Cieślak", P_BRO),
                     ("helena.xlsx", ".xlsx", "Helena Nowicka", P_HEL),
                     ("zygmunt.docx", ".docx", "Zygmunt Wójcik", P_ZYG),
                     ("zygmunt.txt", ".txt", "Zygmunt Wójcik", P_ZYG),
                     ("zygmunt.md", ".md", "Zygmunt Wójcik", P_ZYG),
                     ("ada.ods", ".ods", "Ada Malinowska", P_ADA)]
        # a) AI oddaje TEN SAM format, b) AI oddaje INNY format (z rejestru wynika format oryginału)
        inne_formaty = {"bro.doc": ".docx", "helena.xlsx": ".ods", "zygmunt.docx": ".doc", "ada.ods": ".xlsx"}
        for n, ext_orig, imie_nazw, pes in przypadki:
            for ext_ai in sorted({ext_orig, inne_formaty.get(n, ext_orig)}):
                try:
                    rap = odpowiedz(n, ext_ai)
                except Exception as e:   # noqa
                    sprawdz(f"{n}: odpowiedź AI w {ext_ai} przetworzona", False, repr(e))
                    continue
                gotowy = s.z_sejfu(rap["fid"])
                ext_wyn = os.path.splitext(rap["nazwa"])[1].lower()
                etyk = f"{n}: AI oddaje {ext_ai}"
                sprawdz(f"{etyk} -> gotowy dokument w formacie oryginału ({ext_orig})",
                        ext_wyn == ext_orig, f"{rap['nazwa']} {rap.get('uwaga_formatu')}")
                txt = tekst_czytelny(gotowy, ext_wyn)
                sprawdz(f"{etyk} -> w gotowym pliku są przywrócone dane osobowe",
                        imie_nazw in txt and pes in txt, txt[:200])
                sprawdz(f"{etyk} -> po przywróceniu nie zostają znaczniki",
                        not [m for m in RX_TOKEN.finditer(txt)])
                if ext_orig == ".xlsx":
                    stl = zipfile.ZipFile(io.BytesIO(gotowy)).read("xl/styles.xml").decode("utf-8")
                    sprawdz(f"{etyk} -> wstawione dane w .xlsx mają żółte tło komórki (przeżywa konwersję)",
                            "FFFFFF00" in stl)

        # --- usuwanie oryginałów ---
        usuniete = []
        for fid, zr_sc in s.oryginaly_do_usuniecia():
            if s.usun_oryginal(fid, zr_sc):
                usuniete.append(os.path.basename(zr_sc))
        sprawdz("usuwanie oryginałów działa także dla .doc/.xlsx/.ods (porównanie z kopią oryginału w sejfie)",
                sorted(usuniete) == sorted(["ada.ods", "bro.doc", "helena.xlsx", "zygmunt.docx", "zygmunt.txt",
                                            "zygmunt.md"]), str(usuniete))
        sprawdz("PDF NIE został usunięty ani skopiowany", os.path.isfile(os.path.join(zr, "karta.pdf")))
    finally:
        shutil.rmtree(baza, ignore_errors=True)

    ok = sum(1 for _, w in WYNIKI if w)
    print(f"\nWYNIK: {ok}/{len(WYNIKI)} PASS")
    return 0 if ok == len(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
