# -*- coding: utf-8 -*-
"""Wykrywanie danych osobowych w tekście dokumentu.
Wynik: lista kandydatów na osoby (imię, nazwisko, rola, wzmianki) i lista identyfikatorów
(PESEL, telefon, adres...). Nic tu nie jest zapisywane – to tylko analiza."""

import datetime
import re
from dataclasses import dataclass, field

from . import proces_modeli
from .odmiana import (rozpoznaj_imie, czy_imie, forma_podstawowa_nazwiska, przypadek_pojedynczego, tytul)

DUZA = "A-ZĄĆĘŁŃÓŚŹŻ"
MALA = "a-ząćęłńóśźż"


@dataclass
class Identyfikator:
    typ: str            # PESEL, TELEFON, EMAIL, ADRES, DATA_UR, DOWOD, NIP, KONTO, NR_DOK, DATA,
    #                     MIEJSCE, FIRMA, IMIE, NAZWISKO, DANE
    start: int
    koniec: int
    tekst: str
    klucz: str          # wartość znormalizowana (do porównań)
    osoba: int | None = None   # indeks w liście osób
    ukryj: bool = True
    baza: str | None = None    # mianownik pojedynczego imienia lub nazwiska, gdy jest pewny
    plec: str | None = None
    przyp: str | None = None   # przypadek, w którym stoi w dokumencie


@dataclass
class OsobaKand:
    imie: str | None
    nazwisko: str | None
    plec: str           # 'M' / 'K'
    rola: str = "OSOBA"  # PACJENT / LEKARZ / OSOBA
    glowna: bool = False
    wzmianki: list = field(default_factory=list)   # [(start, koniec, napis)]
    ukryj: bool = True
    plec_pewna: bool = True     # False: płeć zgadnięta („dr Nowak”)
    z_etykiety: bool = False    # wskazana w dokumencie („Pacjent: …”), nie wybrana po PESEL-u

    @property
    def nazwa(self):
        return " ".join(x for x in (self.imie, self.nazwisko) if x)


# ---------------- walidacja numerów ----------------

def pesel_ok(p):
    if not re.fullmatch(r"\d{11}", p):
        return False
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    s = sum(int(p[i]) * w[i] for i in range(10))
    if (10 - s % 10) % 10 != int(p[10]):
        return False
    mies = int(p[2:4]) % 20
    return 1 <= mies <= 12 and 1 <= int(p[4:6]) <= 31


def nip_ok(n):
    n = re.sub(r"\D", "", n)
    if len(n) != 10:
        return False
    w = [6, 5, 7, 2, 3, 4, 5, 6, 7]
    s = sum(int(n[i]) * w[i] for i in range(9)) % 11
    return s != 10 and s == int(n[9])


def dowod_ok(d):
    d = d.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{3}\d{6}", d):
        return False
    wart = [ord(c) - 55 for c in d[:3]] + [int(c) for c in d[3:]]
    w = [7, 3, 1, 0, 7, 3, 1, 7, 3]
    return sum(wart[i] * w[i] for i in range(9)) % 10 == wart[3]


# ---------------- wzorce identyfikatorów ----------------

WZORCE = [
    # (typ, regex, numer grupy z wartością, walidator)
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), 0, None),
    ("PESEL", re.compile(r"(?<!\d)\d{11}(?!\d)"), 0, pesel_ok),
    ("KONTO", re.compile(r"(?<![\dA-Z])(?:PL)?\s?\d{2}(?:[ ]?\d{4}){6}(?!\d)"), 0, None),
    ("NIP", re.compile(r"(?<!\d)(?:\d{3}-\d{3}-\d{2}-\d{2}|\d{3}-\d{2}-\d{2}-\d{3})(?!\d)"), 0, nip_ok),
    ("NIP", re.compile(r"(?i:NIP)\s*:?\s*(\d{10})(?!\d)"), 1, nip_ok),
    ("DOWOD", re.compile(r"(?<![A-Z])[A-Z]{3}\s?\d{6}(?!\d)"), 0, dowod_ok),
    # po słowie "dowód" ukrywamy także numer z błędną cyfrą kontrolną (literówki w dokumentach)
    ("DOWOD", re.compile(r"(?i:dow[óo]d\w*(?:\s+osobist\w*)?(?:\s+nr\.?)?)\s*:?\s*([A-Z]{3}\s?\d{6})(?!\d)"), 1, None),
    ("DATA_UR", re.compile(
        r"(?i:ur\.|urodzon[yaeą]|data\s+urodzenia)\s*:?\s*(?i:dnia\s+)?"
        r"(\d{1,2}[.\-/]\d{1,2}[.\-/]\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[" + MALA + r"]+\s+\d{4})"), 1, None),
    ("NR_DOK", re.compile(
        r"(?i:nr\.?\s*(?:historii\s+choroby|księgi\s+(?:głównej|oddziałowej)|karty|ubezpieczenia|"
        r"ewidencyjny|pacjenta|badania|skierowania))\s*:?\s*([A-Z0-9][A-Za-z0-9/.\-]{2,})"), 1, None),
    ("TELEFON", re.compile(
        r"(?<![\d-])(?:\+48[\s-]?)?(?:\d{3}[\s-]?\d{3}[\s-]?\d{3}|\(?\d{2}\)?[\s-]\d{3}[\s-]\d{2}[\s-]\d{2})(?![\d-])"),
        0, None),
    ("ADRES", re.compile(
        r"(?:(?i:ul\.|ulica|al\.|aleja|os\.|osiedle|pl\.|plac)\s*)"
        r"[" + DUZA + r"0-9][\w.\-]*(?:\s+[" + DUZA + r"][\w.\-]*){0,3}"
        r"\s+\d+[a-zA-Z]?(?:\s*/\s*\d+[a-zA-Z]?)?(?:\s*(?:m\.|lok\.)\s*\d+)?"), 0, None),
    # ulica BEZ „ul.”: po słowach „adres / zamieszkały / mieszka / zameldowany”...
    ("ADRES", re.compile(
        r"(?i:adres(?:\s+zamieszkania)?|\w*mieszka\w*|zameldowan\w*)\s*:?\s*(?:w\s+[" + DUZA + r"][" + MALA + r"]+,?\s*)?"
        r"(?:przy\s+)?(?:(?i:ul\.|ulicy|ulica)\s*)?"
        r"([" + DUZA + r"][" + MALA + r"]+(?:\s+[" + DUZA + r"][" + MALA + r"]+){0,2}\s+\d+[a-zA-Z]?(?:\s*/\s*\d+[a-zA-Z]?)?)"),
     1, None),
    # ... oraz nazwa ulicy w formie przymiotnika (Brzozowa, Leśna, Kościuszki 5) z numerem domu
    ("ADRES", re.compile(
        r"(?<![" + MALA + DUZA + r"])[" + DUZA + r"][" + MALA + r"]+(?:ow|sk|ck|dzk|ń)(?:a|ej|ą|iej)\s+\d+[a-zA-Z]?(?:\s*/\s*\d+[a-zA-Z]?)?(?!\d)"),
     0, None),
    ("ADRES", re.compile(r"(?<!\d)\d{2}-\d{3}\s+[" + DUZA + r"][" + MALA + r"]+(?:[\s-][" + DUZA + r"][" + MALA + r"]+)*"),
     0, None),
    # numery opinii, orzeczeń, legitymacji, PWZ, sygnatury akt
    ("NR_DOK", re.compile(r"(?i:\bnr|\bnumer)\b\.?\s*:?\s*([A-ZŁŚ0-9][\w.\-]*/[\w.\-/]*\w)"), 1, None),
    ("NR_DOK", re.compile(
        r"(?i:opini|orzecze|za[śs]wiadcze|legitymacj|skierowani)\w*[^\n;]{0,60}?(?i:\bnr|\bnumer)\b\.?\s*:?\s*"
        r"([A-ZŁŚ0-9][\w.\-/]*\d(?:[\w/\-]*\w)?)"), 1, None),
    ("NR_DOK", re.compile(r"(?i:\bPWZ)\b\s*(?:(?i:nr)\.?)?\s*:?\s*([A-Z]{0,3}-?\d{4,})"), 1, None),
    ("NR_DOK", re.compile(r"(?i:\bsygn)\.?\s*(?:(?i:akt)\s*)?:?\s*([IVX]*\s*[A-Z][A-Za-z]{0,5}\s+\d+/\d{2,4})"), 1, None),
    # daty zdarzeń: pełne daty oraz „miesiąc rok”
    ("DATA", re.compile(
        r"(?<![\d./\-])(?:\d{1,2}[.\-/]\d{1,2}[.\-/](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2}|"
        r"(?:\d{1,2}\s+)?(?i:stycz(?:eń|nia|niu)|lut(?:y|ego|ym)|mar(?:zec|ca|cu)|kwie(?:cień|tnia|tniu)|maj(?:a|u)?|"
        r"czerw(?:iec|ca|cu)|lip(?:iec|ca|cu)|sierp(?:ień|nia|niu)|wrze(?:sień|śnia|śniu)|październik(?:a|u)?|"
        r"listopad(?:a|zie)?|grud(?:zień|nia|niu))\s+\d{4})(?:\s*r\.)?(?![\d/]|[.\-]\d)"), 0, None),
    # szkoła / placówka z patronem: cała nazwa (samo nazwisko patrona to nie osoba)
    ("FIRMA", re.compile(
        r"(?i:szko[łl]\w*|przedszkol\w*|liceum|technikum|gimnazjum|szpital\w*|przychodni\w*|poradni\w*|zesp[oó][łl]\w*)"
        r"(?:[ \t]+[\w\-]+){0,5}?[ \t]+(?:im\.|imienia|św\.)"
        r"(?:[ \t]*[" + DUZA + r"][\w\-]*){1,5}"), 0, None),
]

PRIORYTET = {"EMAIL": 0, "PESEL": 1, "KONTO": 2, "NIP": 3, "DOWOD": 4, "DATA_UR": 5,
             "NR_DOK": 6, "DATA": 7, "TELEFON": 8, "ADRES": 9, "FIRMA": 10}

# trafienia bez przypisywania do osoby po sąsiedztwie
BEZ_SASIEDZTWA = ("NR_DOK", "DATA", "MIEJSCE", "FIRMA", "DANE", "IMIE", "NAZWISKO")



_MIESIACE = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")


def data_klucz(tekst):
    """Ta sama data w każdym zapisie: „07.02.2024”, „7 lutego 2024 r.” -> 2024-02-07; „luty 2024” -> 2024-02.
    None = nie jest to pełna data ani miesiąc z rokiem."""
    t = re.sub(r"\s*r\.?$", "", re.sub(r"\s+", " ", tekst.strip().lower()))
    if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t):
        r, mies, d = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4}|\d{2})", t):
        d, mies, r = map(int, m.groups())
        if r < 100:
            r += 2000 if r <= datetime.date.today().year % 100 + 1 else 1900
    elif (m := re.fullmatch(r"(?:(\d{1,2}) )?([^\W\d_]+) (\d{4})", t)) and m[2][:3] in _MIESIACE:
        d, mies, r = int(m[1] or 0), _MIESIACE.index(m[2][:3]) + 1, int(m[3])
        if not d:
            return f"{r:04d}-{mies:02d}"
    else:
        return None
    try:
        return datetime.date(r, mies, d).isoformat()
    except ValueError:
        return None


def _klucz(typ, tekst):
    if typ in ("DATA", "DATA_UR") and data_klucz(tekst):
        return data_klucz(tekst)
    if typ in ("PESEL", "TELEFON", "NIP", "KONTO"):
        k = re.sub(r"\D", "", tekst)
        if typ == "TELEFON" and len(k) == 11 and k.startswith("48"):
            k = k[2:]
        return k
    return re.sub(r"\s+", " ", tekst.strip()).lower()


def znajdz_identyfikatory(tekst):
    traf = []
    for typ, rx, gr, wal in WZORCE:
        for m in rx.finditer(tekst):
            wart = m.group(gr)
            if wal and not wal(wart):
                continue
            s, e = m.span(gr)
            traf.append(Identyfikator(typ, s, e, wart, _klucz(typ, wart)))
    # usuwanie nakładających się trafień: wygrywa wyższy priorytet, potem dłuższe
    traf.sort(key=lambda t: (PRIORYTET[t.typ], -(t.koniec - t.start)))
    wynik = []
    for t in traf:
        if all(t.koniec <= w.start or t.start >= w.koniec for w in wynik):
            wynik.append(t)
    wynik.sort(key=lambda t: t.start)
    return wynik


# ---------------- osoby ----------------

STOP = set("""
Pacjent Pacjentka Pacjenta Pacjentki Pacjentowi Chory Chora Rozpoznanie Rozpoznania Zalecenia
Zalecenie Wywiad Badanie Badania Badaniu Leczenie Szpital Szpitala Oddział Oddziału Przychodnia
Poradnia Gabinet Data Dnia Godz Godzina Wypis Wypisu Skierowanie Historia Choroby Karta Karty
Imię Imie Nazwisko PESEL Adres Telefon Tel Lekarz Lekarza Ordynator Uwagi Epikryza Opis Wynik
Wyniki Leki Dawka Kontrola Stan Ogólny Ogólna Polska Polski Ul Ulica Pan Pani Pana Panu Panią
Panem Dr Lek Prof Mgr Med Nr Numer Zam Zamieszkały Zamieszkała Urodzony Urodzona Matka Ojciec
Syn Córka Żona Mąż Opiekun Opiekunka Podpis Pieczątka Dane Osobowe Rodzina Rodzinny Rodzinna
Styczeń Luty Marzec Kwiecień Maj Czerwiec Lipiec Sierpień Wrzesień Październik Listopad Grudzień
Stycznia Lutego Marca Kwietnia Maja Czerwca Lipca Sierpnia Września Października Listopada Grudnia
Poniedziałek Wtorek Środa Czwartek Piątek Sobota Niedziela Wizyta Porada Konsultacja Recepta
Skarga Skargi Objawy Plan Terapia Terapii Rehabilitacja Nadciśnienie Cukrzyca Zapalenie Ból
Brak Tak Nie Oraz Oraz Lub Albo Jest Był Była Został Została Zgłosił Zgłosiła Przyjęty Przyjęta
""".split())

STOP_SLOWA = STOP
# słowa, które same nie są danymi osobowymi (odsiew fałszywych trafień modeli)
NIE_DANE = set("""
opinia opinii psychologiczna psychologicznej pedagogiczna informacja notatka obserwacja wywiad karta
zaświadczenie orzeczenie mama mamy tata taty matka ojciec babcia dziadek rodzice chłopiec chłopca dziewczynka
uczeń uczennica wychowawca wychowawczyni pedagog psycholog nauczyciel nauczycielka trener kurator opiekun
dziecko dzieci kolega koleżanka sąsiadka siostra brat ojczym macocha państwo rodzina pesel nip pwz dyrektor
zgłoszenia zgłoszenie mówią mówi starsza starszy młodsza młodszy dowód
bratu bratem brata siostry siostrze siostrę siostrą syn syna synowi synem córka córki córce córkę córką
wnuk wnuka wnukowi wnukiem wnuczka wnuczki wnuczce wnuczkę wnuczką mąż męża mężowi mężem żona żony żonie żonę żoną
ojca ojcu ojcem matce matkę matką mamie mamę mamą tacie tatę tatą babci babcię babcią dziadka dziadkowi dziadkiem
wujek wujka ciocia cioci ciotka ciotki teść teścia teściowa teściowej zięć zięcia synowa synowej szwagier szwagra
bratowa kuzyn kuzyna kuzynka kuzynki partner partnera partnerka partnerki narzeczony narzeczona
pan pani panu pana panią panem dr lek mgr prof p med hab dent klasa klasy
""".split()) | {s.lower() for s in STOP_SLOWA}

WYRAZ = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
TYTUL_NA_POCZATKU = re.compile(r"(?:(?:pan|pana|panu|panem|pani|panią|państwo|państwa|dr|lek|mgr|prof|p|med|hab)\b\.?\s*)+", re.I)
INICJAL = re.compile(r"(?<![^\W\d_])[A-ZĄĆĘŁŃÓŚŹŻ]\.[ \t]*$|[A-ZĄĆĘŁŃÓŚŹŻ]\.")
PATRON = re.compile(r"(?:\bim\.|\bimienia|\bśw\.)\s*$")

TYTULY_LEKARZ = r"(?<!\w)(?:lekarz(?:\s+\w+){0,2}\s*:|doktor(?:a|owi|em)?|lek\.\s*med\.|lek\.\s*dent\.|lek\.|dr\s+n\.\s*med\.|dr\s+hab\.|dr\.?|prof\.|mgr|pielęgniarka|położna|ratownik)"
TYTULY_PAN = {"Pan": ("M", {"M", "W"}), "Pana": ("M", {"D", "B"}), "Panu": ("M", {"C", "Ms"}),
              "Panem": ("M", {"N"}), "Pani": ("K", {"M", "D", "C", "Ms", "W"}), "Panią": ("K", {"B", "N"})}

def tytul_przed(przed):
    """Tytuł stojący na końcu podanego tekstu: ("LEKARZ", None), ("OSOBA", (płeć, przypadki)) albo (None, None)."""
    przed = przed[-40:]
    if re.search(TYTULY_LEKARZ + r"\s*$", przed, re.I):
        return "LEKARZ", None
    m = re.search(r"(?<!\w)(Pan|Pana|Panu|Panem|Pani|Panią)\s+$", przed, re.I)
    if m:
        return "OSOBA", TYTULY_PAN[m.group(1).capitalize()]
    return None, None


POCZATEK_ZDANIA = re.compile(r"(?:^|[\n.!?:;•\-–])[ \t\"„(]*$")


ETYKIETY = re.compile(
    r"(?i:pacjent(?:ka)?|chor[ya]|imię\s+i\s+nazwisko|imie\s+i\s+nazwisko|nazwisko\s+i\s+imię|"
    r"nazwisko\s+i\s+imie|dane\s+pacjenta|dotyczy)\s*:\s*"
    r"([" + DUZA + r"][\w\-]+)[ \t]+([" + DUZA + r"][\w\-]+)")

SLOWO = re.compile(r"[" + DUZA + r"][" + DUZA + MALA + r"]+(?:-[" + DUZA + r"][" + DUZA + MALA + r"]+)?")


def _poprawny_wyraz(w):
    """Wyraz zaczynający się wielką literą: 'Kowalski' albo 'KOWALSKI' (nie 'KoWaL')."""
    czesci = w.split("-")
    return all(c[1:].islower() or c.isupper() for c in czesci) and tytul(w) not in STOP


def znajdz_osoby(tekst, identyfikatory, z_modeli=()):
    """z_modeli: [(start, koniec)] osób wskazanych przez modele; pojedyncze wyrazy (zdrobnienie, samo
    imię lub nazwisko) i resztki dopisywane są do listy identyfikatorów."""
    zajete = [(i.start, i.koniec) for i in identyfikatory]

    def wolne(s, e):
        return all(e <= a or s >= b for a, b in zajete)

    slowa = [(m.start(), m.end(), m.group()) for m in SLOWO.finditer(tekst)]
    kand = []   # (start, koniec, imie, nazwisko, plec, rola, glowna)
    uzyte = set()
    niepewna_plec = set()   # początki wzmianek, przy których płeć jest zgadnięta
    inicjaly = {}           # początek wzmianki -> inicjał imienia
    pojedyncze = []         # samo imię, zdrobnienie albo samo nazwisko

    def odstep(i, j):  # czy między słowami tylko spacje/tabulatory
        return re.fullmatch(r"[ \t]+", tekst[slowa[i][1]:slowa[j][0]]) is not None

    def tytul_slowa(i):
        return tytul_przed(tekst[max(0, slowa[i][0] - 40):slowa[i][0]])

    def zwykle_slowo(i):
        """Słowo przed imieniem to początek zdania („Zalecono Annie Nowak”, „Brat Piotr”), a nie nazwisko."""
        s, e, w = slowa[i]
        if w.lower() in NIE_DANE:
            return True
        if w.isupper() or not POCZATEK_ZDANIA.search(tekst[max(0, s - 6):s]):
            return False
        dalej = tekst[slowa[i + 1][1]:]
        if i + 2 < n and re.fullmatch(" +", tekst[slowa[i + 1][1]:slowa[i + 2][0]]) \
                and _poprawny_wyraz(slowa[i + 2][2]) and not czy_imie(slowa[i + 2][2]):
            return True
        # zdanie toczy się dalej: nazwisko tylko wtedy, gdy potwierdza je model
        return re.match(r" +[" + MALA + r"]", dalej) is not None and not any(a < e and b > s for a, b in z_modeli)

    # 1) etykiety (Pacjent: Jan Kowalski) – nawet gdy imienia nie ma w słowniku
    for m in ETYKIETY.finditer(tekst):
        a, b = m.group(1), m.group(2)
        etyk = m.group(0).lower()
        ra, rb = rozpoznaj_imie(a), rozpoznaj_imie(b)
        if "nazwisko i imi" in etyk or (rb and not ra):
            imie, nazw, ri = b, a, rb
        else:
            imie, nazw, ri = a, b, ra
        plec = ri[1] if ri else ("K" if tytul(imie).endswith("a") else "M")
        przyp = ri[2] if ri else {"M"}
        imie_p = ri[0] if ri else tytul(imie)
        nazw_p = forma_podstawowa_nazwiska(nazw, plec, przyp)
        if etyk.startswith("dotyczy") and not (ra or rb):
            continue
        if wolne(m.start(1), m.end(2)):
            kand.append((m.start(1), m.end(2), imie_p, nazw_p, plec, "PACJENT", True))
            for k, (s, e, _w) in enumerate(slowa):
                if m.start(1) <= s < m.end(2):
                    uzyte.add(k)

    # 2) imię + nazwisko / nazwisko + imię
    n = len(slowa)
    for i in range(n):
        if i in uzyte:
            continue
        s_i, e_i, w_i = slowa[i]
        ri = rozpoznaj_imie(w_i) if _poprawny_wyraz(w_i) or w_i.isupper() else None
        if ri:
            j = i + 1
            # drugie imię (Anna Maria Kowalska)
            if j < n and odstep(i, j) and rozpoznaj_imie(slowa[j][2]) and j + 1 < n and odstep(j, j + 1) \
                    and not czy_imie(slowa[j + 1][2]) and _poprawny_wyraz(slowa[j + 1][2]):
                j += 1
            if j < n and j not in uzyte and odstep(j - 1, j) and _poprawny_wyraz(slowa[j][2]) \
                    and not czy_imie(slowa[j][2]):
                imie, plec, przyp = ri
                nazw = forma_podstawowa_nazwiska(slowa[j][2], plec, przyp)
                rola, _ = tytul_slowa(i)
                if wolne(s_i, slowa[j][1]):
                    kand.append((s_i, slowa[j][1], imie, nazw, plec, rola or "OSOBA", False))
                    uzyte.update(range(i, j + 1))
                continue
        # nazwisko + imię (KOWALSKI JAN, Kowalski Jan)
        if _poprawny_wyraz(w_i) and not czy_imie(w_i) and i + 1 < n and i + 1 not in uzyte and odstep(i, i + 1):
            rj = rozpoznaj_imie(slowa[i + 1][2])
            if rj and zwykle_slowo(i):
                # imię bez nazwiska za nim ukrywamy osobno; z nazwiskiem weźmie je następny obrót pętli
                if not (i + 2 < n and odstep(i + 1, i + 2) and _poprawny_wyraz(slowa[i + 2][2])):
                    pojedyncze.append(slowa[i + 1][:2])
                continue
            if rj and (w_i.isupper() == slowa[i + 1][2].isupper()):
                imie, plec, przyp = rj
                nazw = forma_podstawowa_nazwiska(w_i, plec, przyp)
                rola, _ = tytul_slowa(i)
                if wolne(s_i, slowa[i + 1][1]):
                    kand.append((s_i, slowa[i + 1][1], imie, nazw, plec, rola or "OSOBA", False))
                    uzyte.update({i, i + 1})
                continue

    # 3) sam tytuł + nazwisko (dr Nowak, Pani Kowalska)
    for i in range(n):
        if i in uzyte:
            continue
        s_i, e_i, w_i = slowa[i]
        if not _poprawny_wyraz(w_i) or czy_imie(w_i) or w_i.lower() in NIE_DANE:
            continue
        rola, pan = tytul_slowa(i)
        if not rola:
            continue
        plec, przyp = pan if pan else ("M", None)
        if rola == "LEKARZ" and tytul(w_i).endswith(("ska", "cka", "dzka")):
            plec = "K"
        nazw = forma_podstawowa_nazwiska(w_i, plec, przyp)
        if not pan:
            niepewna_plec.add(s_i)
        if wolne(s_i, e_i):
            kand.append((s_i, e_i, None, nazw, plec, rola, False))
            uzyte.add(i)

    # patron („im. …”) to nie osoba
    kand = [k for k in kand if not PATRON.search(tekst[max(0, k[0] - 12):k[0]])]

    # 4) osoby z modeli, których reguły nie znalazły
    for s, e in z_modeli:
        m = TYTUL_NA_POCZATKU.match(tekst, s, e)
        if m:
            s = m.end()
        if PATRON.search(tekst[max(0, s - 12):s]):
            continue
        if not wolne(s, e) or any(s < k[1] and e > k[0] for k in kand):
            continue
        # po inicjale każde słowo to nazwisko („A. Kwiecień”)
        wyr = [w for w in WYRAZ.finditer(tekst, s, e)
               if w.group().lower() not in NIE_DANE or INICJAL.search(tekst[s:w.start()])
               or INICJAL.match(tekst, w.start(), e)]
        if any(w.group()[0].isupper() for w in wyr):     # „wnuk Tomasz”: słowo małą literą nie jest nazwiskiem
            wyr = [w for w in wyr if w.group()[0].isupper()]
        if not wyr:
            continue
        s, e = wyr[0].start(), wyr[-1].end()
        if len(wyr) == 1:
            pojedyncze.append(wyr[0].span())
            continue
        imiona = [(n, rozpoznaj_imie(w.group())) for n, w in enumerate(wyr)]
        n_im, ri = next(((n, r) for n, r in imiona if r), (None, None))
        if ri:
            imie, plec, przyp = ri
            reszta = [w for n, w in enumerate(wyr) if n != n_im]
        else:
            imie = tytul(wyr[0].group()) if len(wyr[0].group()) > 1 else None   # inicjał
            reszta = wyr[1:]
            plec, przyp = ("K" if wyr[-1].group().lower().endswith(("a", "ej", "ą")) else "M"), None
            niepewna_plec.add(s)
            if imie is None:
                inicjaly[s] = wyr[0].group().upper()
        nazw = forma_podstawowa_nazwiska(reszta[-1].group(), plec, przyp)
        rola = "LEKARZ" if re.search(TYTULY_LEKARZ + r"\s*$", tekst[max(0, s - 25):s], re.I) else "OSOBA"
        kand.append((s, e, imie, nazw, plec, rola, False))

    # scalanie kandydatów w osoby (ta sama osoba wspomniana wiele razy)
    # najpierw wzmianki z imieniem, potem samo nazwisko: wtedy wiadomo, ile osób może je nosić
    osoby: list[OsobaKand] = []
    for s, e, imie, nazw, plec, rola, glowna in sorted(kand, key=lambda k: (k[2] is None, k[0])):
        rodzina = [o for o in osoby if o.nazwisko and nazw and o.nazwisko.lower() == nazw.lower()]
        if imie:
            pasuja = [o for o in rodzina if o.imie == imie][:1]
        else:
            pasuja = _nosiciele(rodzina, rola, plec if s not in niepewna_plec else None, inicjaly.get(s))
        if len(pasuja) > 1:     # nie wiadomo, o kogo chodzi: rozstrzygnie zamiana albo użytkownik
            identyfikatory.append(Identyfikator("NAZWISKO", s, e, tekst[s:e], nazw.lower()))
            continue
        if not pasuja:
            cel = OsobaKand(imie, nazw, plec, rola, glowna, plec_pewna=s not in niepewna_plec, z_etykiety=glowna)
            osoby.append(cel)
        else:
            cel = pasuja[0]
            if glowna:
                cel.glowna, cel.rola, cel.z_etykiety = True, "PACJENT", True
            elif rola == "LEKARZ" and cel.rola == "OSOBA":
                cel.rola = "LEKARZ"
        cel.wzmianki.append((s, e, tekst[s:e]))
    osoby.sort(key=lambda o: min(o.wzmianki)[0])
    _pojedyncze(tekst, pojedyncze, osoby, identyfikatory)
    return osoby


def _nosiciele(rodzina, rola, plec, inicjal=None):
    """Które osoby o tym nazwisku pasują do wzmianki bez imienia („dr Nowak”, „Pani Nowak”, „A. Nowak”)."""
    lekarze = [o for o in rodzina if o.rola == "LEKARZ"]
    inni = [o for o in rodzina if o.rola != "LEKARZ"]
    if rola == "LEKARZ":
        wynik = lekarze         # lekarz o nazwisku pacjenta to inna osoba
    else:
        wynik = inni or lekarze
    if plec:
        wynik = [o for o in wynik if o.plec == plec or not o.plec_pewna]
    if inicjal:
        wynik = [o for o in wynik if not o.imie or o.imie.upper().startswith(inicjal)]
    return wynik


def _pojedyncze(tekst, spany, osoby, identyfikatory):
    """Jeden wyraz od modelu: dopisz do osoby, a gdy się nie da – osobny znacznik (wraca dosłownie)."""
    def jedyna(warunek):
        traf = [k for k, o in enumerate(osoby) if warunek(o)]
        return traf[0] if len(traf) == 1 else None

    for s, e in sorted(set(spany)):
        w = tekst[s:e]
        if any(s < b and e > a for o in osoby for a, b, _ in o.wzmianki) \
                or any(s < i.koniec and e > i.start for i in identyfikatory):
            continue
        ri = rozpoznaj_imie(w)
        if ri:
            k = jedyna(lambda o: o.imie == ri[0])
            if k is not None:
                osoby[k].wzmianki.append((s, e, w))
                continue
            typ, k = "IMIE", None
        else:
            nazw = forma_podstawowa_nazwiska(w, "M", None).lower()
            k = jedyna(lambda o: o.nazwisko and o.nazwisko.lower() in (nazw, w.lower()))
            if k is not None:
                osoby[k].wzmianki.append((s, e, w))
                continue
            # zdrobnienie: wspólny początek z imieniem jednej osoby (Nelka–Nela, Staś–Stanisław)
            k = jedyna(lambda o: o.imie and o.imie[:3].lower() == w[:3].lower())
            if k is not None:
                typ = "IMIE"
            else:
                k = jedyna(lambda o: o.nazwisko and len(w) > 4 and o.nazwisko[:5].lower() == w[:5].lower())
                typ = "NAZWISKO"
        ident = Identyfikator(typ, s, e, w, w.lower(), k)
        if ri:
            ident.baza, ident.plec, ident.klucz = ri[0], ri[1], ri[0].lower()
            ident.przyp = przypadek_pojedynczego(w, ri[0], ri[1])
        identyfikatory.append(ident)


def _polacz_odmiany(identyfikatory):
    """„Zosia” i „Zosi” to jedno dziecko: formy spoza słownika imion łączymy, gdy mianownik jest w dokumencie."""
    poj = [i for i in identyfikatory if i.typ in ("IMIE", "NAZWISKO") and not i.baza and WYRAZ.fullmatch(i.tekst)]
    wyrazy = sorted({tytul(i.tekst) for i in poj})

    def przyp(w, baza):
        if w.endswith("a") and not baza.endswith("a"):
            return None         # „Julka” przy „Julek”: może to dopełniacz, może siostra – nie łączymy
        return przypadek_pojedynczego(w, baza, "K" if baza.endswith("a") else "M")

    grupy = {b: [w for w in wyrazy if w != b and przyp(w, b)] for b in wyrazy}
    odmienione = set()
    for b in sorted(wyrazy, key=lambda b: (-len(grupy[b]), b)):
        if b in odmienione or not grupy[b]:
            continue
        nalezace = {b, *(w for w in grupy[b] if w not in odmienione)}
        odmienione |= nalezace
        razem = [i for i in poj if tytul(i.tekst) in nalezace]
        wzor = next((i for i in razem if i.osoba is not None), razem[0])
        for i in razem:
            i.typ, i.osoba, i.klucz = wzor.typ, wzor.osoba, b.lower()
            i.baza, i.plec, i.przyp = b, "K" if b.endswith("a") else "M", przyp(tytul(i.tekst), b)


def przypisz_identyfikatory(osoby, identyfikatory):
    """Identyfikator należy do najbliższej wcześniej wspomnianej osoby (do 300 znaków);
    PESEL/data urodzenia/dowód bez sąsiada -> pacjent główny."""
    glowna = next((k for k, o in enumerate(osoby) if o.glowna), None)
    for ident in identyfikatory:
        if ident.typ in BEZ_SASIEDZTWA:
            continue
        najl, odl = None, 10 ** 9
        for k, o in enumerate(osoby):
            if o.rola == "LEKARZ" and ident.typ in ("PESEL", "DATA_UR", "DOWOD"):
                continue
            for s, e, _ in o.wzmianki:
                if e <= ident.start and ident.start - e < odl:
                    najl, odl = k, ident.start - e
        if najl is not None and odl <= 300:
            ident.osoba = najl
        elif ident.typ in ("PESEL", "DATA_UR", "DOWOD"):
            ident.osoba = glowna


def wybierz_glowna(osoby, identyfikatory):
    """Gdy brak etykiety 'Pacjent:', pacjentem głównym jest osoba z PESEL-em,
    a w ostateczności pierwsza osoba, która nie jest lekarzem."""
    if any(o.glowna for o in osoby):
        return
    for ident in identyfikatory:
        if ident.typ == "PESEL" and ident.osoba is not None:
            o = osoby[ident.osoba]
            o.glowna, o.rola = True, "PACJENT"
            return
    inni = [o for o in osoby if o.rola != "LEKARZ"]
    if inni:     # najpierw ktoś z imieniem i nazwiskiem
        o = next((o for o in inni if o.imie and o.nazwisko), inni[0])
        o.glowna, o.rola = True, "PACJENT"


# ---------------- trafienia modeli ----------------

def _przytnij(tekst, s, e):
    """Dosuwa granice do całych wyrazów i obcina znaki przestankowe."""
    while s > 0 and s < len(tekst) and tekst[s - 1].isalnum() and tekst[s].isalnum():
        s -= 1
    while 0 < e < len(tekst) and tekst[e - 1].isalnum() and tekst[e].isalnum():
        e += 1
    while s < e and not tekst[s].isalnum():
        s += 1
    while e > s and not tekst[e - 1].isalnum():
        e -= 1
    return s, e


def _z_modeli(tekst):
    """Trafienia modeli: rozbite po wierszach, przycięte, nakładające się tego samego rodzaju scalone.
    Zwraca {rodzaj: [[start, koniec, głosy]]}."""
    po_rodzaju = {}
    for s, e, rodzaj in proces_modeli.spany(tekst):
        for m in re.finditer(r"[^\n\r\t]+", tekst[s:e]):
            a, b = _przytnij(tekst, s + m.start(), s + m.end())
            slowa = [w.lower() for w in WYRAZ.findall(tekst[a:b])]
            if b - a < 2 or (rodzaj in ("OSOBA", "MIEJSCE", "FIRMA", "DANE") and slowa
                             and all(w in NIE_DANE for w in slowa)):
                continue
            po_rodzaju.setdefault(rodzaj, []).append((a, b))
    wynik = {}
    for rodzaj, lista in po_rodzaju.items():
        scalone = []
        for a, b in sorted(lista):
            if scalone and a < scalone[-1][1]:
                scalone[-1][1] = max(scalone[-1][1], b)
                scalone[-1][2] += 1
            else:
                scalone.append([a, b, 1])
        wynik[rodzaj] = scalone
    return wynik


def _wolne_kawalki(tekst, s, e, zajete):
    """Części [s, e) niezakryte dotychczasowymi trafieniami (całe wyrazy)."""
    poz = s
    for a, b in sorted(z for z in zajete if z[0] < e and z[1] > s) + [(e, e)]:
        x, y = _przytnij_w(tekst, poz, min(a, e))
        if y - x >= 2:
            yield x, y
        poz = max(poz, b)


def _przytnij_w(tekst, s, e):
    """Obcina tylko na zewnątrz wyrazów – bez rozszerzania na sąsiednie trafienie."""
    while s < e and not tekst[s].isalnum():
        s += 1
    while e > s and not tekst[e - 1].isalnum():
        e -= 1
    return s, e


def analizuj_tekst(tekst):
    ids = znajdz_identyfikatory(tekst)
    modele = _z_modeli(tekst)
    # osoba kontra miejsce/instytucja w tym samym miejscu: rozstrzyga liczba głosów (remis -> osoba)
    osoby_m = [(s, e) for s, e, g in modele.pop("OSOBA", [])
               if not any(a < e and b > s and h > g for r in ("MIEJSCE", "FIRMA") for a, b, h in modele.get(r, []))]
    osoby = znajdz_osoby(tekst, ids, osoby_m)
    zajete = [(i.start, i.koniec) for i in ids] + [(a, b) for o in osoby for a, b, _ in o.wzmianki]
    # reszta trafień modeli wypełnia luki; najpierw identyfikatory, na końcu miejsca i instytucje
    for rodzaj in sorted(modele, key=lambda r: (r in ("MIEJSCE", "FIRMA", "DANE"), r != "FIRMA", r)):
        for s, e, _g in modele[rodzaj]:
            for a, b in _wolne_kawalki(tekst, s, e, zajete):
                w = tekst[a:b]
                slowa = [x.lower() for x in WYRAZ.findall(w)]
                if slowa and all(x in NIE_DANE for x in slowa):
                    continue
                ids.append(Identyfikator(rodzaj, a, b, w, _klucz(rodzaj, w)))
                zajete.append((a, b))
    # resztki osób, których nie dało się przypisać (np. częściowo zakryte): też ukryte
    for s, e in osoby_m:
        for a, b in _wolne_kawalki(tekst, s, e, zajete):
            if PATRON.search(tekst[max(0, a - 12):a]) or all(x.lower() in NIE_DANE for x in WYRAZ.findall(tekst[a:b])):
                continue
            ids.append(Identyfikator("NAZWISKO", a, b, tekst[a:b], tekst[a:b].lower()))
            zajete.append((a, b))
    ids.sort(key=lambda t: t.start)
    _polacz_odmiany(ids)
    przypisz_identyfikatory(osoby, ids)
    wybierz_glowna(osoby, ids)
    przypisz_identyfikatory(osoby, ids)   # ponownie: PESEL bez sąsiada -> nowy pacjent główny
    return osoby, ids
