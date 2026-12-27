# -*- coding: utf-8 -*-
"""Relacje w pseudonimizacji: kto jest kim, ta sama osoba = ten sam znacznik, różne osoby = różne (dane fikcyjne).
Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_relacje.py"""

import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document  # noqa: E402

from anonimizator import dokumenty as D  # noqa: E402
from anonimizator.silnik import Silnik, RX_TOKEN  # noqa: E402
from anonimizator.tryby import SilnikAnonimowy, SilnikBezSejfu  # noqa: E402
from anonimizator.wykrywanie import data_klucz  # noqa: E402
from wspolne import pesel  # noqa: E402

P1, P2, P3 = pesel("8003121234"), pesel("7511025682"), pesel("5203121236")
WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


class Praca:
    """Silnik w folderze tymczasowym; dok() przepuszcza tekst i zwraca (analiza, tekst dla AI, tekst przywrócony)."""

    def __init__(self, klasa=SilnikBezSejfu):
        self.kat = tempfile.mkdtemp(prefix="anon_rel_")
        self.s = klasa(os.path.join(self.kat, "w"))
        if klasa is Silnik:
            self.s.zaloz("Testowe-Haslo-123!")
        self.n = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.s.zablokuj()
        shutil.rmtree(self.kat, ignore_errors=True)

    def analiza(self, tresc, ext=".txt"):
        self.n += 1
        sc = os.path.join(self.kat, f"d{self.n}{ext}")
        with open(sc, "wb") as f:
            f.write(tresc if isinstance(tresc, bytes) else tresc.encode("utf-8"))
        return self.s.analizuj(self.s.importuj_plik(sc)[0])

    def zapisz(self, a):
        st, self.wzgl, wyc = self.s.zatwierdz(a)
        assert st == "gotowy", (st, wyc)
        with open(os.path.join(self.s.kat_ai, self.wzgl), "rb") as f:
            ai = f.read()
        return D.tekst_pliku(ai, self.wzgl), D.tekst_pliku(self.s.przywroc_dane(ai, self.wzgl)[0], self.wzgl)

    def dok(self, tresc, ext=".txt"):
        a = self.analiza(tresc, ext)
        return (a, *self.zapisz(a))


def zn(tekst, przed):
    """Znacznik (bez dopisku i odstępu) stojący zaraz po podanych słowach."""
    m = re.search(re.escape(przed) + r"\s*(\[[A-Z_]+_N?\d+(?:_\d+)?)", tekst)
    return m and m.group(1)


def main():
    with Praca() as p:
        a, ai, wr = p.dok(f"Pacjent: Jan Nowak, PESEL {P1}.\nŻona Anna Nowak pracuje w szkole.\n"
                          "Pani Nowak zgłasza, że mąż źle sypia. Pan Nowak zaprzecza. Pacjent Nowak wypisany.\n")
        maz, zona = zn(ai, "Pacjent:"), zn(ai, "Żona")
        sprawdz("wspólne nazwisko: „Pani Nowak” = żona, „Pan Nowak” i „Pacjent Nowak” = mąż",
                maz != zona and zn(ai, "Pani") == zona and zn(ai, "Pan") == maz and zn(ai, "Pacjent") == maz, ai)
        sprawdz("wspólne nazwisko: przywrócone właściwe osoby", "Pani Anna Nowak" in wr and "Pan Jan Nowak" in wr, wr)
        sprawdz("wspólne nazwisko: bez zbędnych ostrzeżeń", not a.uwagi, str(a.uwagi))

    with Praca() as p:
        t = f"Pacjent: Jan Nowak, PESEL {P1}.\nŻona Anna Nowak pracuje.\nPotem Nowak długo milczy.\n"
        a, ai, wr = p.dok(t)
        sprawdz("nieustalone „Nowak”: neutralny znacznik, ostrzeżenie, dosłowny powrót",
                (zn(ai, "Potem") or "").startswith("[NAZWISKO_") and any("Nowak" in u for u in a.uwagi) and wr == t, ai + str(a.uwagi))

    with Praca() as p:
        t = f"Pacjent: Jan Kowalski, PESEL {P1}.\nBrat Piotr Kowalski mieszka osobno. Rozmowa z Piotrem Kowalskim.\n"
        _a, ai, wr = p.dok(t)
        sprawdz("bracia: słowo „Brat” zostaje, jeden znacznik brata, dosłowny powrót",
                "Brat [OSOBA_" in ai and zn(ai, "Brat") == zn(ai, "Rozmowa z") and wr == t, ai + wr)
        sprawdz("przypadek zapisany w znaczniku (z kim? = :N)", re.search(r"Rozmowa z \[OSOBA_\d+:N\]", ai), ai)

    with Praca() as p:
        _a, ai, wr = p.dok(f"Pacjent: Jan Kowalski, PESEL {P1}.\nBadanie wykonał dr Kowalski. Pacjent Jan Kowalski wypisany.\n")
        sprawdz("lekarz o nazwisku pacjenta w jednym dokumencie to inna osoba",
                (zn(ai, "dr") or "").startswith("[LEKARZ_") and "wykonał dr Kowalski." in wr, ai)
        _a, ai2, _wr = p.dok(f"Pacjentka: Maria Lis, PESEL {P2}.\nBadanie wykonał dr Kowalski.\n")
        sprawdz("ten sam lekarz w dokumencie innej pacjentki = ten sam znacznik lekarza", zn(ai2, "dr") == zn(ai, "dr"), ai2)

    with Praca() as p:
        t = f"Pacjentka: Anna Nowak, PESEL {P2}.\nZalecono Annie Nowak dietę. Wypisano Annie receptę. Wczoraj Anna Nowak spała.\n"
        _a, ai, wr = p.dok(t)
        kto = zn(ai, "Pacjentka:")
        sprawdz("pierwsze słowo zdania nie jest nazwiskiem („Zalecono Annie Nowak”)",
                all(zn(ai, x) == kto for x in ("Zalecono", "Wypisano", "Wczoraj")) and "Zalecono Annie Nowak dietę" in wr, ai + wr)
        _a, ai, wr = p.dok("Lista: \nKowalska Ewa, 5 lat\nWIŚNIEWSKA MARIA\n")
        sprawdz("nazwisko przed imieniem w wykazie nadal wykryte", not re.search("Kowalska|WIŚNIEWSKA", ai), ai)

    with Praca() as p:
        t1 = f"Pacjentka: Anna Nowak, PESEL {P2}.\nCórka Zosia ma 5 lat. Opowiada o Zosi. Syn Tomasz ma 7 lat. Opieka nad Tomaszem.\n"
        t2 = f"Pacjentka: Maria Lis, PESEL {P3}.\nJej wnuczka Zosia ma 9 lat, a jej wnuk Tomasz 8.\n"
        _a, ai1, wr1 = p.dok(t1)
        _a, ai2, wr2 = p.dok(t2)
        sprawdz("odmiana imienia = to samo dziecko", zn(ai1, "Córka") == zn(ai1, "Opowiada o")
                and zn(ai1, "Syn") == zn(ai1, "Opieka nad"), ai1)
        sprawdz("to samo imię u innej pacjentki = inne dziecko", zn(ai1, "Córka") != zn(ai2, "wnuczka")
                and zn(ai1, "Syn") != zn(ai2, "wnuk"), ai1 + ai2)
        sprawdz("„wnuk” i „wnuczka” widoczne dla AI, dosłowny powrót", zn(ai2, "wnuk") and wr1 == t1 and wr2 == t2, ai2 + wr2)
        syn = zn(ai1, "Syn")
        w = p.s.przywroc_dane(f"{syn}:D] nie ma, {syn}:C] zalecono".encode(), "x.txt")[0].decode()
        sprawdz("imię odmienione w przypadku, którego nie było w dokumencie", w == "Tomasza nie ma, Tomaszowi zalecono", w)

    with Praca() as p:
        t = (f"Pacjent: Jan Kowalski, PESEL {P1}, ur. 12.03.1980.\nPrzyjęty 05.02.2024, operacja 7 lutego 2024.\n"
             "Dnia 07.02.2024 bez powikłań. Kontrola w maju 2024. Urodzony 12 marca 1980.\n")
        _a, ai, wr = p.dok(t)
        sprawdz("data w dwóch zapisach = jeden znacznik, dosłowny powrót", zn(ai, "operacja") == zn(ai, "Dnia") and wr == t, ai + wr)
        sprawdz("odstępy od pierwszej daty", re.search(r"Przyjęty \[DATA_N\d+\+0d\], operacja \[DATA_N\d+\+2d\]", ai)
                and re.search(r"w \[DATA_N\d+\+3m", ai), ai)
        sprawdz("data urodzenia: jeden znacznik, bez odstępu", zn(ai, "ur.") == zn(ai, "Urodzony") and "DATA_UR" in ai
                and not re.search(r"DATA_UR_\d+[+-]", ai), ai)
        _a, ai2, _wr = p.dok(f"Pacjent: Jan Kowalski, PESEL {P1}.\nWcześniejsza wizyta 06.01.2024.\n")
        sprawdz("kolejny dokument liczy odstępy od tego samego dnia", re.search(r"wizyta \[DATA_N\d+-30d\]", ai2), ai2)
        op = zn(ai, "operacja")
        w = p.s.przywroc_dane(f"{op}] i {op[1:]}+2d i {op}+2d:2]".encode(), "x.txt")[0].decode()
        sprawdz("data wraca także bez odstępu i bez nawiasów", w == "7 lutego 2024 i 7 lutego 2024 i 07.02.2024", w)
    sprawdz("rozpoznawanie dat", [data_klucz(x) for x in ("7.2.24", "2024-02-07", "07/02/2024 r.", "marcu 2024", "31.02.2024", "wtorek")]
            == ["2024-02-07"] * 3 + ["2024-03", None, None])

    with Praca() as p:
        a1, _ai, _wr = p.dok(f"Pacjent: Jan Kowalski, PESEL {P1}.\nKontrola.\n")
        a = p.analiza("Pacjent: Jan Kowalski.\nKontrola bez numeru.\n")
        sprawdz("imiennik bez PESEL-u i daty: program pyta", a.pytania == [0] and a.pacjent == a1.pacjent)
        p.s.rozdziel(a, 0)
        _ai, _wr = p.zapisz(a)
        sprawdz("odpowiedź „ktoś inny”: osobny pacjent w osobnym folderze", a.pacjent != a1.pacjent
                and p.wzgl.startswith(f"PACJENT_{a.pacjent}"), p.wzgl)
        a = p.analiza("Pacjent: Jan Kowalski, ur. 01.01.1950.\nKontrola.\n")
        sprawdz("inna data urodzenia = inny pacjent bez pytania", a.pacjent not in (a1.pacjent,) , str(a.pacjent))
        a = p.analiza("Pacjent: Jan Kowalski, ur. 12.03.1980.\nKontrola.\n")
        sprawdz("data urodzenia zgodna z PESEL-em = ten sam pacjent bez pytania", a.pacjent == a1.pacjent and not a.pytania)

    with Praca() as p:
        a1, _ai, _wr = p.dok(f"Pacjent: Jan Nowak, PESEL {P1}.\nKontrola.\n")
        a, ai, _wr = p.dok(f"Matka Anna Nowak podała numer syna {P1}.\nSyn czuje się dobrze.\n")
        sprawdz("numer PESEL dziecka przy matce nie skleja matki z dzieckiem", zn(ai, "Matka") != f"[PACJENT_{a1.pacjent}"
                and sum(o.get("pesel") == P1 for o in p.s.dane["osoby"].values()) == 1 and a.uwagi, ai + str(a.uwagi))

    with Praca() as p:
        a1, ai1, _wr = p.dok(f"Pacjentka: Anna Nowak, PESEL {P2}.\nKontrola.\n")
        stary = p.wzgl
        a2, _ai, wr = p.dok(f"Pacjentka: Anna Zawadzka, PESEL {P2}.\nKontrola po ślubie.\n")
        sprawdz("zmiana nazwiska: ten sam znacznik, ostrzeżenie, nowe nazwisko", a1.pacjent == a2.pacjent and a2.uwagi
                and "Anna Zawadzka" in wr, wr)
        kat = os.path.join(p.s.kat_od_ai, os.path.dirname(stary))
        os.makedirs(kat, exist_ok=True)
        shutil.copy(os.path.join(p.s.kat_ai, stary), kat)
        r = p.s.przetworz_od_ai(p.s.pliki_od_ai()[0])
        sprawdz("odpowiedź do starego dokumentu wraca ze starym nazwiskiem",
                "Anna Nowak" in p.s.z_sejfu(r["fid"]).decode(), p.s.z_sejfu(r["fid"]).decode())
        _a, ai, _wr = p.dok("Pacjentka: Anna Nowak.\nDawna karta pani Nowak.\n")
        sprawdz("dawne nazwisko nadal ukryte pod tym samym znacznikiem",
                zn(ai, "Pacjentka:") == f"[PACJENT_{a1.pacjent}" and "Nowak" not in ai, ai)

    # .docx: nazwisko w dwóch kawałkach formatu, tabela
    with Praca() as p:
        d = Document()
        d.add_paragraph(f"Pacjent: Jan Nowak, PESEL {P1}")
        d.add_paragraph("Żona Anna Nowak pracuje.")
        ak = d.add_paragraph("Pani No")
        ak.add_run("wak").bold = True
        ak.add_run(" przyszła 05.02.2024.")
        d.add_table(rows=1, cols=1).cell(0, 0).text = "Pan Nowak zaprzecza."
        b = io.BytesIO()
        d.save(b)
        _a, ai, wr = p.dok(b.getvalue(), ".docx")
        sprawdz(".docx: te same reguły w akapitach i tabeli", zn(ai, "Pani") == zn(ai, "Żona") and zn(ai, "Pan") == zn(ai, "Pacjent:")
                and "+0d]" in ai and "Pani Anna Nowak przyszła 05.02.2024." in wr, ai)

    # sejf z wersji 0.4: znaczniki bez nowych pól
    with Praca(Silnik) as p:
        p.s.dane["osoby"]["4821"] = {"rola": "PACJENT", "imie": "Jan", "nazwisko": "Kowalski", "plec": "M", "pesel": None,
                                     "formy": ["Jan Kowalski"], "token": "[PACJENT_4821]"}
        p.s.dane["tokeny"].update({
            "[PACJENT_4821]": {"typ": "OSOBA_NAZWA", "osoba": "4821", "wartosc": "Jan Kowalski", "klucz": "4821"},
            "[DATA_UR_4821]": {"typ": "DATA_UR", "osoba": "4821", "wartosc": "12.03.1980", "klucz": "12.03.1980"},
            "[IMIE_N0001]": {"typ": "IMIE", "osoba": None, "wartosc": "Zosia", "klucz": "zosia"}})
        p.s.dane["licznik_n"] = 1
        a, ai, wr = p.dok("Pacjent: Jan Kowalski, ur. 12.03.1980.\nKontrola 05.02.2024.\n")
        sprawdz("sejf z 0.4: ten sam pacjent i znacznik daty urodzenia, bez pytania", a.pacjent == "4821" and not a.pytania
                and "[DATA_UR_4821]" in ai and "12.03.1980" in wr, ai)
        w = p.s.przywroc_dane("[IMIE_N0001] i [PACJENT_4821:C]".encode(), "x.txt")[0].decode()
        sprawdz("sejf z 0.4: stare odpowiedzi nadal się przywracają", w == "Zosia i Janowi Kowalskiemu", w)
        p.s.zablokuj()
        p.s.odblokuj("Testowe-Haslo-123!")
        sprawdz("nowe pola przeżywają zapis i otwarcie sejfu", p.s.dane["osoby"]["4821"].get("dzien0") == "2024-02-05")

    # anonimizacja: relacje w dokumencie tak, dopiski i odstępy nie
    with Praca(SilnikAnonimowy) as p:
        a = p.analiza(f"Pacjent: Jan Nowak, PESEL {P1}.\nŻona Anna Nowak przyszła 05.02.2024. Rozmowa z Anną Nowak. Pani Nowak płacze.\n")
        p.s.zatwierdz(a)
        kat = os.path.join(p.s.kat_ai, "ANONIMOWE")
        with open(os.path.join(kat, os.listdir(kat)[0]), encoding="utf-8") as f:
            ai = f.read()
        sprawdz("anonimizacja: żona to jedna osoba, bez dopisków i odstępów", zn(ai, "Żona") == zn(ai, "Pani") == zn(ai, "Rozmowa z")
                and zn(ai, "Żona") != zn(ai, "Pacjent:") and not re.search(r"\[[^\]]*[:+]", ai), ai)
        sprawdz("anonimizacja: nazwiska nie zostają w pamięci", "nazwiska" not in p.s.dane["pliki"][a.fid])

    m = RX_TOKEN.search("PACJENT_4821:Nowe zalecenia")
    sprawdz("dwukropek w zwykłym zdaniu nie jest dopiskiem", m.group(0) == "PACJENT_4821", m.group(0))

    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
