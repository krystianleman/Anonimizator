# -*- coding: utf-8 -*-
"""Test całego obiegu na FIKCYJNYCH danych. Uruchom: py -3.12 testy\\test_obieg.py
Wynik: lista PASS/FAIL. Folder roboczy tworzony w katalogu tymczasowym i kasowany."""

import io
import os
import re
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document  # noqa: E402

from anonimizator import dokumenty as D  # noqa: E402
from anonimizator.krypto import BledneHaslo, Rejestr, klucz_na_kod, kod_na_klucz  # noqa: E402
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


P_KOW = pesel(80, 3, 12, 1234)
P_NOW = pesel(75, 11, 2, 5682)
P_WIS = pesel(62, 7, 30, 4127)

# napisy, których NIE MOŻE być w plikach dla AI
ZAKAZANE = ["Kowalski", "Kowalskiego", "Kowalskiemu", "KOWALSKI", "Nowak", "NOWAK", "Wiśniewska", "Zając",
            "Zielińsk", "Lipowa", "600 100 200", "501-222-333", "jan.kowalski@poczta.pl", P_KOW, P_NOW, P_WIS,
            "Janowi", "Annie Nowak", "Marią", "Dorota Lis", "ABS123458"]


def dok_kowalski_1(sc):
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Przychodnia Zdrowie – dokumentacja: KOWALSKI JAN"
    d.add_heading("Karta informacyjna", 1)
    d.add_paragraph(f"Pacjent: Jan Kowalski, PESEL {P_KOW}, ur. 12.03.1980")
    d.add_paragraph("Adres: ul. Lipowa 5/3, 00-950 Warszawa, tel. 600 100 200, e-mail jan.kowalski@poczta.pl")
    p = d.add_paragraph("Wywiad: Pan ")
    r = p.add_run("Kowal")
    r.bold = True
    p.add_run("ski zgłosił się z bólem w klatce piersiowej. Żona Dorota Lis towarzyszyła.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "Lekarz"
    t.cell(0, 1).text = "lek. Piotr Zieliński"
    t.cell(1, 0).text = "Rozpoznanie"
    t.cell(1, 1).text = "Nadciśnienie tętnicze"
    par = d.add_paragraph("Zalecenia przekazano Janowi Kowalskiemu.")
    d.add_comment(par.runs, text="Sprawdzić u Kowalskiego", author="Dorota Lis", initials="DL")
    d.core_properties.author = "Jan Kowalski"
    d.save(sc)


def dok_kowalski_2(sc):
    d = Document()
    d.add_paragraph("Skierowanie na badanie")
    d.add_paragraph(f"Imię i nazwisko: Jan Kowalski   PESEL: {P_KOW}")
    d.add_paragraph("Konsultacja kardiologiczna, dr Zieliński.")
    d.save(sc)


def dok_kowalski_3(sc):  # bez PESEL-u – dopasowanie po imieniu i nazwisku
    d = Document()
    d.add_paragraph("Notatka z wizyty kontrolnej.")
    d.add_paragraph("Pacjent: Jan Kowalski. Ciśnienie 140/90. Kontrola za 3 miesiące.")
    d.save(sc)


def dok_nowak(sc, nr):
    d = Document()
    d.add_paragraph(f"Wypis ze szpitala nr {nr}")
    d.add_paragraph(f"Pacjentka: Anna Nowak, PESEL {P_NOW}, dowód ABS123458, tel. 501-222-333")
    d.add_paragraph("Annie Nowak zalecono dietę. Opiekun: Dorota Lis.")
    d.save(sc)


def tekst_wisniewska(sc):
    with open(sc, "w", encoding="utf-8") as f:
        f.write(f"Nazwisko i imię: Wiśniewska-Zając Maria\nPESEL {P_WIS}\n"
                "Rozmowa z Marią Wiśniewską-Zając odbyła się w obecności córki.\n")


def tekst_pliku_docx(dane):
    return D.wszystkie_teksty_docx(dane)


def main():
    baza = tempfile.mkdtemp(prefix="anon_test_")
    try:
        zr = os.path.join(baza, "zrodla")
        os.makedirs(os.path.join(zr, "Kowalski Jan"))
        os.makedirs(os.path.join(zr, "inne", "Nowak"))
        dok_kowalski_1(os.path.join(zr, "Kowalski Jan", "Kowalski_karta.docx"))
        dok_kowalski_2(os.path.join(zr, "Kowalski Jan", "skierowanie.docx"))
        dok_kowalski_3(os.path.join(zr, "notatka.docx"))
        dok_nowak(os.path.join(zr, "inne", "Nowak", "wypis1.docx"), 1)
        dok_nowak(os.path.join(zr, "inne", "Nowak", "wypis2.docx"), 2)
        tekst_wisniewska(os.path.join(zr, "inne", "wisniewska.txt"))
        open(os.path.join(zr, "archiwum.zip"), "wb").write(b"PK")

        folder = os.path.join(baza, "Dokumentacja AI")
        s = Silnik(folder)
        s.zaloz("Testowe-Haslo-123!")

        pliki, inne = s.zbierz_pliki([zr])
        sprawdz("zbieranie plików z podfolderów (6 obsługiwanych, 1 ZIP pominięty)",
                len(pliki) == 6 and inne.get(".zip") == 1, f"{len(pliki)} {inne}")

        statusy = []
        for sc in pliki:
            fid, nowy = s.importuj_plik(sc)
            a = s.analizuj(fid)
            st, wzgl, wyc = s.zatwierdz(a)
            statusy.append((os.path.basename(sc), st, wzgl, wyc, a.uwagi))
        for n, st, wzgl, wyc, uw in statusy:
            print(f"     {n:22} -> {st:9} {wzgl}  {wyc or ''} {uw or ''}")
        sprawdz("wszystkie dokumenty przygotowane (status gotowy)", all(x[1] == "gotowy" for x in statusy),
                str([(x[0], x[1], x[3]) for x in statusy]))

        # ponowny import tych samych plików nie dubluje
        sprawdz("ponowny import nie dubluje plików", not any(s.importuj_plik(sc)[1] for sc in pliki))

        foldery = sorted(os.listdir(s.kat_ai))
        sprawdz("3 foldery pacjentów (Kowalski, Nowak, Wiśniewska-Zając)",
                len([f for f in foldery if f.startswith("PACJENT_")]) == 3, str(foldery))
        kow = [x for x in statusy if x[0] in ("Kowalski_karta.docx", "skierowanie.docx", "notatka.docx")]
        sprawdz("3 dokumenty Kowalskiego w JEDNYM folderze (stały znacznik)",
                len({os.path.dirname(x[2] or "") for x in kow}) == 1, str([x[2] for x in kow]))
        now = [x for x in statusy if x[0].startswith("wypis")]
        sprawdz("2 wypisy Nowak w jednym folderze", len({os.path.dirname(x[2] or "") for x in now}) == 1)
        lekarze = [o for o in s.dane["osoby"].values() if o["rola"] == "LEKARZ"]
        sprawdz("lekarz Zieliński rozpoznany raz (ten sam znacznik w 2 dokumentach)",
                len([o for o in lekarze if o["nazwisko"] == "Zieliński"]) == 1, str(lekarze))
        lis = [o for o in s.dane["osoby"].values() if o.get("nazwisko") == "Lis"]
        sprawdz("Dorota Lis (2 dokumenty różnych pacjentów) = jedna osoba", len(lis) == 1, str(lis))

        # --- szczelność plików dla AI ---
        wycieki = []
        for kat, _p, fs in os.walk(s.kat_ai):
            for f in fs:
                sc = os.path.join(kat, f)
                dane = open(sc, "rb").read()
                txt = tekst_pliku_docx(dane) if f.endswith(".docx") else dane.decode("utf-8")
                txt_plaski = re.sub(r"\s+", " ", txt)
                for z in ZAKAZANE:
                    if z in txt or z in txt_plaski or z in f:
                        wycieki.append((f, z))
        sprawdz("ŻADNYCH danych osobowych w plikach dla AI (treść, nagłówki, komentarze, metadane, nazwy)",
                not wycieki, str(wycieki))
        przyklad = os.path.join(s.kat_ai, kow[0][2])
        print("     --- przykład tekstu dla AI ---")
        for linia in D.tekst_docx(open(przyklad, "rb").read()).splitlines():
            print("     | " + linia)

        # --- szyfrowanie na dysku ---
        jawne = []
        for kat, _p, fs in os.walk(s.kat_sejf):
            for f in fs:
                b = open(os.path.join(kat, f), "rb").read()
                for z in ("Kowalsk", "Nowak", P_KOW, "Lipowa"):
                    if z.encode("utf-8") in b or z.encode("utf-16-le") in b:
                        jawne.append((f, z))
                if f.endswith(".bin") and kat.endswith("pliki") and b[:2] == b"PK":
                    jawne.append((f, "niezaszyfrowany docx"))
        sprawdz("sejf i rejestr na dysku nie zawierają jawnych danych", not jawne, str(jawne))

        # --- odpowiedź AI i przywracanie ---
        tok_kow = s.dane["osoby"][s.dane["pliki"][next(f for f, p in s.dane["pliki"].items()
                                                       if p["nazwa"] == "notatka.docx")]["osoba"]]["token"]
        pid_kow = tok_kow.strip("[]").split("_")[1]
        d = Document(przyklad)
        d.add_paragraph(f"Podsumowanie AI: {tok_kow} (PESEL [PESEL_{pid_kow}]) wymaga kontroli; "
                        f"pacjenta {tok_kow[1:-1]} poinformowano. Nieznany: [PACJENT_0001].")
        os.makedirs(os.path.join(s.kat_od_ai, f"PACJENT_{pid_kow}"), exist_ok=True)
        sc_ai = os.path.join(s.kat_od_ai, f"PACJENT_{pid_kow}", "karta_poprawiona.docx")
        d.save(sc_ai)
        with open(os.path.join(s.kat_od_ai, "odp.txt"), "w", encoding="utf-8") as f:
            f.write(f"Pacjent {tok_kow}, tel. [TELEFON_{pid_kow}].")
        raporty = [s.przetworz_od_ai(x) for x in s.pliki_od_ai()]
        sprawdz("2 pliki od AI przetworzone i przeniesione do _przetworzone",
                len(raporty) == 2 and not s.pliki_od_ai())
        r_docx = next(r for r in raporty if r["nazwa"].endswith(".docx"))
        gotowy = s.z_sejfu(r_docx["fid"])
        txt = D.tekst_docx(gotowy)
        sprawdz("przywrócone imię i nazwisko oraz PESEL w gotowym dokumencie",
                "Jan Kowalski" in txt and P_KOW in txt and "pacjenta Jan Kowalski" in txt, txt[-200:])
        sprawdz("brak znaczników po przywróceniu (poza nieznanym)",
                [m.group(0) for m in RX_TOKEN.finditer(txt)] == ["[PACJENT_0001]"],
                str([m.group(0) for m in RX_TOKEN.finditer(txt)]))
        sprawdz("nieznany znacznik zgłoszony w raporcie", r_docx["nieznane"] == ["[PACJENT_0001]"])
        xml = zipfile.ZipFile(io.BytesIO(gotowy)).read("word/document.xml").decode()
        sprawdz("wstawione dane podświetlone na żółto", 'w:highlight w:val="yellow"' in xml)
        sprawdz("gotowy dokument przypisany do Kowalskiego", r_docx["pacjent"] == pid_kow)
        r_txt = next(r for r in raporty if r["nazwa"].endswith(".txt"))
        t2 = s.z_sejfu(r_txt["fid"]).decode()
        sprawdz("odpowiedź tekstowa przywrócona (z telefonem)", "Jan Kowalski" in t2 and "600 100 200" in t2, t2)

        # odmiana przy przywracaniu: znacznik z przypadkiem [PACJENT_xxxx:C]
        wej = (f"Zalecono {tok_kow[:-1]}:D] kontrolę, wydano {tok_kow[:-1]}:C] wypis, "
               f"rozmowa z {tok_kow[:-1]}:N], o {tok_kow[:-1]}:Ms], widziano {tok_kow[:-1]}:B]. "
               f"Bez dopisku: {tok_kow}.")
        wyj, _l, _n, _p = s.przywroc_dane(wej.encode("utf-8"), "x.txt")
        wyj = wyj.decode("utf-8")
        sprawdz("odmiana przypadków przy przywracaniu (D, C, N, Ms, B, mianownik)",
                all(x in wyj for x in ("Jana Kowalskiego kontrolę", "Janowi Kowalskiemu wypis",
                                       "z Janem Kowalskim", "o Janie Kowalskim", "widziano Jana Kowalskiego",
                                       "Bez dopisku: Jan Kowalski.")), wyj)

        # formatowanie: pogrubienie w zachowanym dokumencie
        sprawdz("formatowanie zachowane (pogrubienie, tabela)",
                "<w:b/>" in xml and "<w:tbl>" in xml)

        # --- hasła i klucze awaryjne ---
        rid = s.rej.naglowek["id"]
        slot_pen, klucz_pen = s.rej.dodaj_klucz("pendrive", "Pendrive 1")
        slot_pap, klucz_pap = s.rej.dodaj_klucz("papier", "Kod papierowy")
        kod = klucz_na_kod(klucz_pap)
        s.zablokuj()
        r = Rejestr(s.rej.sciezka)
        try:
            r.otworz_haslem("zle-haslo")
            zle = False
        except BledneHaslo:
            zle = True
        sprawdz("złe hasło odrzucone", zle)
        r.otworz_kluczem(klucz_pen)
        sprawdz("otwarcie kluczem z pendrive'a", r.otwarty and r.dane["id"] == rid)
        r.zmien_haslo("Nowe-Haslo-456!")
        r.zamknij()
        try:
            r.otworz_haslem("Testowe-Haslo-123!")
            stare = True
        except BledneHaslo:
            stare = False
        sprawdz("po resecie stare hasło nie działa", not stare)
        r.otworz_haslem("Nowe-Haslo-456!")
        sprawdz("po resecie nowe hasło działa", r.otwarty)
        r.zamknij()
        r.otworz_kluczem(kod_na_klucz(kod))
        sprawdz("otwarcie kodem papierowym", r.otwarty)
        r.usun_slot(slot_pen)
        r.zamknij()
        try:
            r.otworz_kluczem(klucz_pen)
            dziala = True
        except BledneHaslo:
            dziala = False
        sprawdz("unieważniony (zgubiony) pendrive już nie otwiera sejfu", not dziala)
    finally:
        shutil.rmtree(baza, ignore_errors=True)

    ok = sum(1 for _, w in WYNIKI if w)
    print(f"\nWYNIK: {ok}/{len(WYNIKI)} PASS")
    return 0 if ok == len(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
