# -*- coding: utf-8 -*-
"""Silnik programu: rejestr pacjentów ze stałymi znacznikami, import do sejfu,
przygotowanie wersji dla AI, przywracanie danych, kontrola szczelności."""

import copy
import hashlib
import os
import re
import secrets
import shutil
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date

from . import dokumenty as D, tymczasowe
from .krypto import Rejestr
from .odmiana import (wszystkie_formy_osoby, formy_imienia, formy_z_przypadkiem, odmien_osobe, odmien_pojedyncze, PRZYPADKI,
                      przypadek_pojedynczego)
from .wykrywanie import analizuj_tekst, data_klucz, pesel_ok, tytul_przed, OsobaKand, Identyfikator

FOLDER_SEJF = "1_Sejf (zaszyfrowane)"
FOLDER_AI = "2_Dla_AI (bezpieczne)"
FOLDER_PRZEGLAD = "2_Do_przejrzenia (nieprzejrzane)"     # wyniki zrobione bez okna sprawdzania
FOLDER_OD_AI = "3_Od_AI (wrzuc tu odpowiedzi)"
PRZETWORZONE = "_przetworzone"
BEZ_PACJENTA = "_BEZ_PACJENTA"

TYPY_TOKENOW = ("PACJENT|OSOBA|LEKARZ|PESEL|TELEFON|EMAIL|ADRES|DATA_UR|DATA|DOWOD|NIP|KONTO|NR_DOK|"
                "MIEJSCE|FIRMA|IMIE|NAZWISKO|DANE")
RX_TOKEN = re.compile(r"\[?\b((?:" + TYPY_TOKENOW + r")_N?\d{4,5}(?:_\d+)?)\b(?:[+-]\d+[dm]\b)?"
                      r"(?::(Ms|M|D|C|B|N|W|\d{1,2})(?!\w))?\]?", re.I)

ZDANIE_DLA_AI = (
    "W dokumentach dane osobowe zastąpiono znacznikami w nawiasach kwadratowych, np. [PACJENT_4821], "
    "[PESEL_4821], [LEKARZ_1234]. Ten sam znacznik zawsze oznacza tę samą osobę. "
    "Przepisuj znaczniki DOKŁADNIE w tej postaci (z nawiasami, bez odmieniania i bez zmian), "
    "nie zgaduj prawdziwych danych i nie twórz nowych znaczników. "
    "Gdy w zdaniu trzeba odmienić imię i nazwisko, dopisz po dwukropku przypadek wewnątrz nawiasu: "
    "[PACJENT_4821:D] (dopełniacz: kogo?), :C (komu?), :B (kogo, biernik), :N (z kim?), :Ms (o kim?), :W (wołacz); "
    "bez dopisku znacznik oznacza mianownik. "
    "Dopisek po dwukropku (litera lub cyfra) to tylko forma zapisu: [DATA_N0007+2d] i [DATA_N0007+2d:2] to ta sama data. "
    "Liczba w dacie to odstęp od dnia zerowego pacjenta: +2d = 2 dni później, -30d = 30 dni wcześniej, +3m = 3 miesiące później; "
    "korzystaj z niej do ustalania kolejności i długości okresów. "
    "[NAZWISKO_...] oznacza, że z dokumentu nie wynika, o którą osobę o tym nazwisku chodzi."
)


POWODY_ODMOWY = {"wyciek": "Kontrola szczelności: w wyniku zostały dane: ",
                 "do_decyzji": "Obrazy lub pliki, których program nie sprawdza: "}

# znacznik w gotowym pliku, także bez nawiasów i z podkreśleniem zapisanym w nazwie stylu jako _5f_
RX_ZNACZNIK_W_WYNIKU = re.compile(r"\[?((?:" + TYPY_TOKENOW + r")(?:_|_5f_)N?\d{1,5}(?:(?:_|_5f_)\d+)?)(?![\d.])"
                                  r"(?:[+-]\d+[dm])?(?::\w{1,3})?\]?")


# ---------------- granice wartości: jedne zasady dla ukrywania i dla kontroli ----------------

def splaszcz(tekst):
    return re.sub(r"\s+", " ", tekst.strip())


def _granice(tekst):
    """(warunek przed, warunek po). Cyfry nie mogą sąsiadować z cyfrą, litery z literą: „12.03.2015r.”
    i „tel600100200” to nadal te same dane, a „Ogród” w „Ogródkiem” to inne słowo."""
    if re.fullmatch(r"\d{1,4}", tekst):
        return r"(?<!\w)", r"(?!\w)"           # „12” to nie część „12mg”
    numer = len(re.findall(r"\d", tekst)) >= 5  # numer z literami na brzegu („ABC123456”) nie jest słowem

    def warunek(znak, cyfra, litera):
        return cyfra if znak.isdigit() else litera if znak.isalpha() and not numer else ""
    return warunek(tekst[0], r"(?<!\d)", r"(?<![^\W\d_])"), warunek(tekst[-1], r"(?!\d)", r"(?![^\W\d_])")


def _rdzen(tekst, odstep=r"\s+"):
    return odstep.join(map(re.escape, tekst.split()))


def wzor_wartosci(tekst):
    """Wyrażenie znajdujące wartość w tekście; odstępy między wyrazami mogą być dowolne."""
    przed, po = _granice(splaszcz(tekst))
    return przed + _rdzen(tekst) + po


def data_z_pesel(p):
    if not pesel_ok(p):
        return None
    wiek, mies = divmod(int(p[2:4]), 20)
    try:
        return date([1900, 2000, 2100, 2200, 1800][wiek] + int(p[:2]), mies, int(p[4:6])).isoformat()
    except ValueError:
        return None


@dataclass
class Nosiciel:
    plec: str | None
    rola: str
    znacznik: str


class Mapa(dict):
    """napis -> znacznik; o nazwisku wspólnym dla kilku osób decyduje tytuł stojący przed nim w tekście."""

    def __init__(self):
        super().__init__()
        self.wieloznaczne = {}          # napis -> [Nosiciel]
        self.neutralne = {}
        self.nieustalone = Counter()
        self.wymuszone = set()          # ukrywane bez względu na sąsiednie litery i odstępy
        self._indeks = None

    def klucz(self, napis):
        """Pozycja mapy, do której należy znaleziony napis (w dokumencie odstępy mogą być inne niż w mapie)."""
        if napis in self:
            return napis
        if self._indeks is None or self._indeks[0] != len(self):
            self._indeks = (len(self), {splaszcz(k): k for k in self}, {re.sub(r"\s", "", k): k for k in self})
        _, pojedyncze, bez = self._indeks
        return pojedyncze.get(splaszcz(napis)) or bez[re.sub(r"\s", "", napis)]

    def rozstrzygnij(self, m):
        przed = m.string[max(0, m.start() - 60):m.start()].rsplit("\n", 1)[-1]
        kto = self.wieloznaczne[self.klucz(m.group(0))]
        rola, pan = tytul_przed(przed)
        if rola == "LEKARZ":
            kto = [x for x in kto if x.rola == "LEKARZ"]
        elif pan:
            kto = [x for x in kto if x.plec in (pan[0], None)]
            kto = [x for x in kto if x.rola != "LEKARZ"] or kto
        elif re.search(r"(?<!\w)(?:pacjent|chor[yae])\w*\s+$", przed, re.I):
            kto = [x for x in kto if x.rola == "PACJENT"]
        return kto[0].znacznik if len(kto) == 1 else None

    def zamien(self, m):
        s = self.klucz(m.group(0))
        if s in self.wieloznaczne:
            return self.rozstrzygnij(m) or self.neutralne[s]
        return self[s]


def sha256(dane):
    return hashlib.sha256(dane).hexdigest()


def bezpieczna_nazwa(nazwa):
    """Nazwa pliku bez znaków ścieżki – wartość znacznika (data „12/03”, adres) może je zawierać."""
    rdzen, ext = os.path.splitext(nazwa)
    if re.search(r'[\\/:*?"<>|\s]', ext):       # kropka z wartości, nie rozszerzenie
        rdzen, ext = nazwa, ""
    rdzen = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", rdzen).strip(" .")[:150] or "dokument"
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(?:\..*)?", rdzen, re.I):
        rdzen = "_" + rdzen
    return rdzen + ext


def nowy_rejestr_danych():
    return {"utworzono": time.strftime("%Y-%m-%d %H:%M"), "zrodla": [], "osoby": {}, "tokeny": {},
            "pliki": {}, "licznik_n": 0}


@dataclass
class Analiza:
    fid: str
    nazwa: str
    tekst: str
    osoby: list
    ids: list
    pid_osob: list                       # identyfikator osoby w rejestrze dla każdej osoby
    nowe: dict = field(default_factory=dict)       # pid -> dane nowej osoby (jeszcze nie w rejestrze)
    reczne: list = field(default_factory=list)     # [(tekst, pid|None)]
    pacjent: str | None = None           # pid pacjenta dokumentu (folder)
    uwagi: list = field(default_factory=list)
    pytania: list = field(default_factory=list)    # indeksy pacjentów dopasowanych tylko po imieniu i nazwisku
    wymuszone: set = field(default_factory=set)    # teksty z reczne ukrywane także wewnątrz słów

    def wymus(self, teksty):
        """„Ukryj to i zapisz”: teksty wskazane przez kontrolę mają zniknąć bez względu na otoczenie."""
        for t in teksty:
            if t not in [x[0] for x in self.reczne]:
                self.reczne.append((t, self.pacjent))
            self.wymuszone.add(t)


class Silnik:
    anonimowy = False
    usun_grafiki = True      # logo, zdjęcia, pieczątki nie trafiają do wersji dla AI

    def __init__(self, folder):
        self.folder = folder
        self.kat_sejf = os.path.join(folder, FOLDER_SEJF)
        self.kat_pliki = os.path.join(self.kat_sejf, "pliki")
        self.kat_ai = os.path.join(folder, FOLDER_AI)
        self.kat_od_ai = os.path.join(folder, FOLDER_OD_AI)
        self.kat_przegladu = os.path.join(folder, FOLDER_PRZEGLAD)   # powstaje dopiero, gdy potrzebny
        self.rej = Rejestr(os.path.join(self.kat_sejf, "rejestr.bin"))
        self.kat_tmp = None

    # ================= sejf =================
    def istnieje(self):
        return os.path.exists(self.rej.sciezka)

    def _foldery(self):
        for k in (self.kat_sejf, self.kat_pliki, self.kat_ai, self.kat_od_ai):
            os.makedirs(k, exist_ok=True)

    def zaloz(self, haslo):
        self._foldery()
        dane = nowy_rejestr_danych()
        if any(x.startswith("_stary_sejf") for x in os.listdir(self.folder)):
            # po resecie: numery [..._Nxxxx] nie mogą powtórzyć tych ze starych odpowiedzi AI
            dane["licznik_n"] = 10000 + secrets.randbelow(80000)
        self.rej = Rejestr.zaloz(self.rej.sciezka, haslo, dane)

    def odblokuj(self, haslo):
        self.rej.otworz_haslem(haslo)
        self._foldery()

    def odblokuj_kluczem(self, klucz):
        slot = self.rej.otworz_kluczem(klucz)
        self._foldery()
        return slot

    def zablokuj(self):
        """Zamyka sejf i usuwa pliki tymczasowe. Zwraca listę plików, których nie dało się usunąć."""
        pozostale = self.usun_tymczasowe()
        self.rej.zamknij()
        return pozostale

    @property
    def dane(self):
        return self.rej.dane

    def zapisz(self):
        self.rej.zapisz()

    # ================= pliki sejfu =================
    def _sciezka_pliku(self, fid):
        return os.path.join(self.kat_pliki, fid + ".bin")

    def do_sejfu(self, dane: bytes) -> str:
        fid = secrets.token_hex(16)
        with open(self._sciezka_pliku(fid), "wb") as f:
            f.write(self.rej.szyfruj(dane, fid))
        return fid

    def z_sejfu(self, fid) -> bytes:
        with open(self._sciezka_pliku(fid), "rb") as f:
            return self.rej.deszyfruj(f.read(), fid)

    # ================= import =================
    @staticmethod
    def zbierz_pliki(zrodla):
        """Wszystkie pliki z folderów źródłowych (także podfolderów).
        Zwraca (obsługiwane, Counter nieobsługiwanych rozszerzeń)."""
        ok, inne = [], Counter()
        for z in zrodla:
            for kat, _podk, pliki in os.walk(z):
                for p in pliki:
                    if p.startswith("~$"):
                        continue
                    sc = os.path.join(kat, p)
                    if p.lower().endswith(D.OBSLUGIWANE):
                        ok.append(sc)
                    else:
                        inne[os.path.splitext(p)[1].lower() or "(bez rozszerzenia)"] += 1
        return sorted(ok), inne

    def importuj_plik(self, sciezka, postep=lambda opis: None):
        """Szyfruje plik do sejfu. Zwraca (fid, czy_nowy)."""
        with open(sciezka, "rb") as f:
            return self.importuj_dane(f.read(), sciezka, postep)

    def importuj_dane(self, dane: bytes, sciezka, postep=lambda opis: None):
        """Jak importuj_plik, ale treść jest już w pamięci; sciezka to pochodzenie albo sama nazwa pliku."""
        h = sha256(dane)
        for fid, p in self.dane["pliki"].items():
            if p.get("sha256") == h and p["rodzaj"] == "oryginal":
                return fid, False
        nazwa = os.path.basename(sciezka)
        if nazwa.lower().endswith(".pdf"):
            return self._importuj_pdf(sciezka, nazwa, dane, h, postep)
        if nazwa.lower().endswith(D.DO_KONWERSJI):
            return self._importuj_konwertowany(sciezka, nazwa, dane, h)
        fid = self.do_sejfu(dane)
        if self.z_sejfu(fid) != dane:   # kontrola: zapis w sejfie da się odczytać
            raise IOError("Kontrola zapisu w sejfie nie powiodła się: " + sciezka)
        self.dane["pliki"][fid] = {"rodzaj": "oryginal", "nazwa": os.path.basename(sciezka), "zrodlo": sciezka,
                                   "format": os.path.splitext(nazwa)[1].lower(), "sha256": h, "dodano": time.strftime("%Y-%m-%d %H:%M"), "osoba": None,
                                   "dla_ai": None, "status": "nowy"}
        self.zapisz()
        return fid, True

    def _importuj_konwertowany(self, sciezka, nazwa, dane, h):
        """.doc/.xlsx: do sejfu idą DWIE rzeczy – oryginał (do weryfikacji przed usunięciem ze źródła)
        i robocza kopia (.docx / .ods), na której działa anonimizacja. Format oryginału zapisujemy
        w polu 'format' – wersja dla AI i dokument po przywróceniu wracają do tego formatu."""
        from .konwersja import na_roboczy, ROBOCZY
        ext = os.path.splitext(nazwa)[1].lower()
        docx = na_roboczy(dane, nazwa)
        fid_oryg = self.do_sejfu(dane)
        fid = self.do_sejfu(docx)
        if self.z_sejfu(fid_oryg) != dane or self.z_sejfu(fid) != docx:
            raise IOError("Kontrola zapisu w sejfie nie powiodła się: " + sciezka)
        self.dane["pliki"][fid] = {"rodzaj": "oryginal", "nazwa": os.path.splitext(nazwa)[0] + ROBOCZY[ext],
                                   "zrodlo": sciezka, "sha256": h, "fid_oryg": fid_oryg,
                                   "format": ext,
                                   "dodano": time.strftime("%Y-%m-%d %H:%M"), "osoba": None,
                                   "dla_ai": None, "status": "nowy"}
        self.zapisz()
        return fid, True

    def _importuj_pdf(self, sciezka, nazwa, dane, h, postep):
        """PDF: do sejfu idą oryginał i robocza kopia .docx z samym tekstem. Wynik i gotowy dokument to .docx."""
        from .pdf import do_docx
        docx, uwagi = do_docx(dane, postep)
        fid_oryg = self.do_sejfu(dane)
        fid = self.do_sejfu(docx)
        if self.z_sejfu(fid_oryg) != dane or self.z_sejfu(fid) != docx:
            raise IOError("Kontrola zapisu w sejfie nie powiodła się: " + sciezka)
        self.dane["pliki"][fid] = {"rodzaj": "oryginal", "nazwa": os.path.splitext(nazwa)[0] + ".docx",
                                   "zrodlo": sciezka, "sha256": h, "fid_oryg": fid_oryg, "format": ".docx",
                                   "uwagi_odczytu": uwagi,     # wymuszają okno sprawdzania
                                   "dodano": time.strftime("%Y-%m-%d %H:%M"), "osoba": None,
                                   "dla_ai": None, "status": "nowy"}
        self.zapisz()
        return fid, True

    # ================= rejestr osób =================
    def _nowy_pid(self, zarezerwowane=()):
        while True:
            pid = f"{secrets.randbelow(9000) + 1000}"
            # folder PACJENT_xxxx może zostać po innym sejfie lub pracy bez sejfu
            if pid not in self.dane["osoby"] and pid not in zarezerwowane \
                    and not any(os.path.isdir(os.path.join(k, "PACJENT_" + pid))
                                for k in (self.kat_ai, self.kat_przegladu)):
                return pid

    def osoba(self, pid, analiza=None):
        if analiza and pid in analiza.nowe:
            return analiza.nowe[pid]
        return self.dane["osoby"].get(pid)

    def nazwa_osoby(self, pid, analiza=None):
        o = self.osoba(pid, analiza)
        if not o:
            return "?"
        return " ".join(x for x in (o.get("imie"), o.get("nazwisko")) if x) or o["token"]

    def pacjenci(self):
        """[(pid, 'Jan Kowalski', '[PACJENT_4821]')] posortowane po nazwisku."""
        w = [(pid, self.nazwa_osoby(pid), o["token"]) for pid, o in self.dane["osoby"].items()
             if o["rola"] == "PACJENT"]
        return sorted(w, key=lambda x: (self.dane["osoby"][x[0]].get("nazwisko") or "", x[1]))

    def _data_ur(self, pid):
        """Data urodzenia osoby z rejestru (zapisana, z numeru PESEL albo ze znacznika starszej wersji)."""
        r = self.dane["osoby"][pid]
        if r.get("ur") or r.get("pesel"):
            return r.get("ur") or data_z_pesel(r["pesel"])
        return next((data_klucz(t["wartosc"]) for t in self.dane["tokeny"].values()
                     if t["typ"] == "DATA_UR" and t["osoba"] == pid), None)

    @staticmethod
    def _nazwiska(r):
        return [x for x in (r.get("nazwisko"), *r.get("poprzednie", [])) if x]

    def _dopasuj(self, o: OsobaKand, pesel, ur, analiza, k):
        """(pid osoby z rejestru albo None, czy PESEL na pewno należy do kogoś innego)."""
        osoby = self.dane["osoby"]
        imie, nazwisko = (o.imie or "").lower(), (o.nazwisko or "").lower()
        obcy_pesel = False
        for pid, r in osoby.items() if pesel else ():
            if r.get("pesel") != pesel:
                continue
            to_imie = not imie or not r.get("imie") or r["imie"].lower() == imie
            to_nazwisko = nazwisko in [x.lower() for x in self._nazwiska(r)] or self._ta_sama_forma(o, r)
            if to_nazwisko and (to_imie or o.z_etykiety):
                return pid, False
            if to_imie:
                analiza.uwagi.append(f"{o.nazwa}: ten PESEL ma w rejestrze nazwisko {r.get('nazwisko')} – "
                                     "przyjęto zmianę nazwiska, sprawdź.")
                return pid, False
            analiza.uwagi.append(f"{o.nazwa}: PESEL obok tej osoby należy w rejestrze do kogoś innego – sprawdź.")
            obcy_pesel = True
        kand = []
        for pid, r in osoby.items():
            if not nazwisko or nazwisko not in [x.lower() for x in self._nazwiska(r)]:
                continue
            lekarze = o.rola == "LEKARZ", r["rola"] == "LEKARZ"
            if imie and r.get("imie"):
                if r["imie"].lower() != imie:
                    continue
            elif not all(lekarze):
                continue  # samo nazwisko bez imienia łączymy tylko lekarza z lekarzem
            if lekarze[0] != lekarze[1] and "PACJENT" in (o.rola, r["rola"]):
                continue  # lekarz o imieniu i nazwisku pacjenta
            if pesel and r.get("pesel") and r["pesel"] != pesel:
                continue
            jego_ur = self._data_ur(pid)
            if ur and jego_ur and ur != jego_ur:
                continue
            kand.append((pid, bool(ur and jego_ur)))
        pewni = [pid for pid, pewny in kand if pewny]
        if len(pewni) == 1:
            return pewni[0], obcy_pesel
        if len(kand) == 1:
            pid = kand[0][0]
            if o.rola == "PACJENT" and self.dane["pliki"][analiza.fid].get("osoba") != pid:
                analiza.pytania.append(k)
            return pid, obcy_pesel
        if len(kand) > 1:
            analiza.uwagi.append(f"{o.nazwa}: w rejestrze jest {len(kand)} osób o tym nazwisku – wybierz właściwą.")
        return None, obcy_pesel

    @staticmethod
    def _ta_sama_forma(o, r):
        """Różnica nazwisk to tylko źle odgadnięty mianownik („Zająca” i „Zając”)."""
        if not o.nazwisko or not r.get("nazwisko"):
            return True
        return r["nazwisko"] in formy_z_przypadkiem(None, o.nazwisko, o.plec) \
            or o.nazwisko in formy_z_przypadkiem(None, r["nazwisko"], r.get("plec") or o.plec)

    def _nowa_osoba(self, a, k, pesel):
        o = a.osoby[k]
        pid = self._nowy_pid(a.nowe)
        rola = o.rola if o.rola in ("PACJENT", "LEKARZ") else "OSOBA"
        a.nowe[pid] = {"rola": rola, "imie": o.imie, "nazwisko": o.nazwisko, "plec": o.plec,
                       "pesel": pesel, "formy": [], "token": f"[{rola}_{pid}]"}
        return pid

    def rozdziel(self, a: Analiza, k):
        """Użytkownik wskazał, że osoba k to ktoś inny niż imiennik z rejestru."""
        stary = a.pid_osob[k]
        pesel = next((i.klucz for i in a.ids if i.typ == "PESEL" and i.osoba == k), None)
        a.pid_osob[k] = self._nowa_osoba(a, k, pesel if self.osoba(stary, a).get("pesel") != pesel else None)
        if a.pacjent == stary:
            a.pacjent = a.pid_osob[k]

    def analizuj(self, fid) -> Analiza:
        p = self.dane["pliki"][fid]
        dane = self.z_sejfu(fid)
        tekst = D.tekst_pliku(dane, p["nazwa"])
        osoby, ids = analizuj_tekst(tekst)
        a = Analiza(fid, p["nazwa"], tekst, osoby, ids, [], uwagi=list(p.get("uwagi_odczytu", ())))
        for k, o in enumerate(osoby):
            pesele = sorted({i.klucz for i in ids if i.typ == "PESEL" and i.osoba == k})
            pesel = next((i.klucz for i in ids if i.typ == "PESEL" and i.osoba == k), None)
            if len(pesele) > 1:
                a.uwagi.append(f"{o.nazwa}: {len(pesele)} różne numery PESEL przy jednej osobie – może to dwie osoby, sprawdź.")
            ur = next((data_klucz(i.tekst) for i in ids if i.typ == "DATA_UR" and i.osoba == k), None) \
                or (data_z_pesel(pesel) if pesel else None)
            pid, obcy_pesel = self._dopasuj(o, pesel, ur, a, k)
            if pid is None:
                pid = self._nowa_osoba(a, k, None if obcy_pesel else pesel)
            a.pid_osob.append(pid)
            if o.glowna and a.pacjent is None:
                a.pacjent = pid
        if a.pacjent is None and p.get("osoba"):
            a.pacjent = p["osoba"]
        licznik = self.dane["licznik_n"]
        for f, ile in self.mapa_zamian(a)[0].nieustalone.items():
            a.uwagi.append(f"„{f}” ({ile}×): nie wiadomo, o którą osobę chodzi – dostaje osobny znacznik.")
        self.dane["licznik_n"] = licznik
        return a

    def ustaw_pacjenta(self, a: Analiza, pid_istniejacy):
        """Użytkownik wskazał, że główna osoba dokumentu to istniejący pacjent."""
        for k, o in enumerate(a.osoby):
            if a.pid_osob[k] == a.pacjent:
                a.nowe.pop(a.pid_osob[k], None)
                a.pid_osob[k] = pid_istniejacy
        a.pacjent = pid_istniejacy

    # ================= znaczniki =================
    def _token_osoby(self, pid, a):
        return self.osoba(pid, a)["token"]

    def _token_id(self, typ, klucz, tekst, pid, nowe_tokeny, zakres=None):
        for wsp in (nowe_tokeny, self.dane["tokeny"]):
            for tok, t in wsp.items():
                if t["typ"] == typ and t.get("zakres") == zakres and (
                        t["klucz"] == klucz or typ == "DATA_UR" and data_klucz(t["klucz"]) == klucz):
                    return tok
        if pid:
            baza = f"{typ}_{pid}"
        else:
            self.dane["licznik_n"] += 1
            baza = f"{typ}_N{self.dane['licznik_n']:04d}"
        tok, n = f"[{baza}]", 1
        while tok in self.dane["tokeny"] or tok in nowe_tokeny:
            n += 1
            tok = f"[{baza}_{n}]"
        nowe_tokeny[tok] = {"typ": typ, "osoba": pid, "wartosc": tekst, "klucz": klucz}
        if zakres:
            nowe_tokeny[tok]["zakres"] = zakres
        return tok

    def _znacznik(self, i, pid, nowe_tokeny, zakres=None, odstep=""):
        """Znacznik identyfikatora z odstępem dni i dopiskiem zapisu: [DATA_N0007+2d:2], [IMIE_N0003:D].
        Dopisek pamięta dokładny zapis z dokumentu, więc wszystkie zapisy mają jeden znacznik i wracają dosłownie."""
        tok = self._token_id(i.typ, i.klucz, i.baza or i.tekst, pid, nowe_tokeny, zakres)
        if self.anonimowy:
            return tok
        t = nowe_tokeny.get(tok) or self.dane["tokeny"][tok]
        if i.baza and not t.get("baza"):
            t = nowe_tokeny[tok] = {**t, "baza": i.baza, "plec": i.plec}
        dopisek = ""
        if i.tekst != t["wartosc"]:
            war = t.get("warianty", {})
            dopisek = next((k for k, v in war.items() if v == i.tekst), None)
            if dopisek is None:
                dopisek, n = i.przyp if i.przyp != "M" else None, 2
                if not dopisek or dopisek in war:
                    while str(n) in war:
                        n += 1
                    dopisek = str(n)
                nowe_tokeny[tok] = {**t, "warianty": {**war, dopisek: i.tekst}}
        return tok[:-1] + odstep + (":" + dopisek if dopisek else "") + "]"

    def _dzien0(self, a):
        """Data, od której liczone są odstępy: stała dla pacjenta (najwcześniejsza z jego pierwszego dokumentu)."""
        r = self.osoba(a.pacjent, a) if a.pacjent else None
        if r and r.get("dzien0"):
            return r["dzien0"]
        ur = {i.klucz for i in a.ids if i.typ == "DATA_UR"}
        daty = [i.klucz for i in a.ids if i.typ == "DATA" and i.ukryj and i.klucz not in ur and data_klucz(i.tekst)]
        pelne = [d for d in daty if len(d) == 10]
        return min(pelne) if pelne else min(daty) + "-01" if daty else None

    @staticmethod
    def _odstep(klucz, dzien0):
        if len(klucz) == 7:     # sam miesiąc z rokiem
            r, m = map(int, klucz.split("-"))
            r0, m0 = map(int, dzien0.split("-")[:2])
            return f"{(r - r0) * 12 + m - m0:+d}m"
        return f"{(date.fromisoformat(klucz) - date.fromisoformat(dzien0)).days:+d}d"

    def _formy(self, o, r, pacjent, jedyne_imie):
        """{napis w dokumencie: przypadek albo None} dla jednej osoby."""
        plec = r.get("plec") or o.plec
        formy = formy_z_przypadkiem(o.imie, o.nazwisko, o.plec)
        for nazwisko in [r.get("nazwisko"), *r.get("poprzednie", [])]:
            for f, p in formy_z_przypadkiem(r.get("imie"), nazwisko, plec).items():
                formy.setdefault(f, p)
        if pacjent and o.imie and jedyne_imie:
            for f in formy_imienia(o.imie, o.plec):
                formy.setdefault(f, przypadek_pojedynczego(f, o.imie, o.plec))
        for f in [w[2] for w in o.wzmianki] + r.get("formy", []):
            formy.setdefault(f, przypadek_pojedynczego(f, o.imie, o.plec) if o.imie else None)
        return formy

    def mapa_zamian(self, a: Analiza):
        """Zwraca (Mapa napis->znacznik, nowe_tokeny). Nic nie zapisuje (licznik N może urosnąć)."""
        mapa, nowe_tokeny = Mapa(), {}
        imiona_w_dok = Counter(o.imie for o in a.osoby if o.imie)
        nosiciele = {}      # napis -> {pid: Nosiciel}
        for k, o in enumerate(a.osoby):
            if not o.ukryj:
                continue
            pid = a.pid_osob[k]
            r = self.osoba(pid, a)
            rola = "PACJENT" if pid == a.pacjent else o.rola
            plec = o.plec if o.plec_pewna else None
            for f, p in self._formy(o, r, pid == a.pacjent, imiona_w_dok[o.imie] == 1).items():
                if len(f) >= 3:
                    tok = r["token"] if self.anonimowy or p in (None, "M") else f"{r['token'][:-1]}:{p}]"
                    nosiciele.setdefault(f, {}).setdefault(pid, Nosiciel(plec, rola, tok))
        for f, kto in nosiciele.items():
            mapa[f] = next(iter(kto.values())).znacznik
            if len(kto) > 1:
                mapa.wieloznaczne[f] = list(kto.values())

        pidy = set(a.pid_osob)
        urodzenia = {data_klucz(t["wartosc"]): t["osoba"] for t in self.dane["tokeny"].values()
                     if t["typ"] == "DATA_UR" and t["osoba"] in pidy}
        urodzenia.update({i.klucz: a.pid_osob[i.osoba] if i.osoba is not None else None
                          for i in a.ids if i.typ == "DATA_UR" and i.ukryj})
        dzien0 = None if self.anonimowy else self._dzien0(a)
        for i in a.ids:
            if not i.ukryj:
                continue
            pid = a.pid_osob[i.osoba] if i.osoba is not None else None
            zakres, odstep = None, ""
            if i.typ in ("IMIE", "NAZWISKO"):
                if i.tekst in mapa:
                    continue        # to nazwisko osoby z listy
                zakres = pid or a.pacjent or a.fid      # „Zosia” u innego pacjenta to inne dziecko
            elif i.typ == "DATA" and i.klucz in urodzenia:
                i, pid = replace(i, typ="DATA_UR"), urodzenia[i.klucz]
            elif i.typ == "DATA" and dzien0 and data_klucz(i.tekst):
                odstep = self._odstep(i.klucz, dzien0)
            mapa[i.tekst] = self._znacznik(i, pid, nowe_tokeny, zakres, odstep)
        for tekst, pid in a.reczne:
            if tekst in a.wymuszone:
                mapa.wymuszone.add(tekst.strip())
                if tekst.strip() in mapa:
                    continue        # ma już znacznik osoby lub numeru
            klucz = re.sub(r"\s+", " ", tekst.strip()).lower()
            mapa[tekst.strip()] = self._token_id("DANE", klucz, tekst.strip(), pid, nowe_tokeny)
            mapa.wieloznaczne.pop(tekst.strip(), None)

        if mapa.wieloznaczne:       # samo nazwisko, którego nie da się przypisać: osobny, neutralny znacznik
            for m in self.regex_mapy(mapa).finditer(a.tekst):
                f = mapa.klucz(m.group(0))
                if f in mapa.wieloznaczne and mapa.rozstrzygnij(m) is None:
                    mapa.nieustalone[f] += 1
            for f in mapa.wieloznaczne:
                i = Identyfikator("NAZWISKO", 0, 0, f, f.lower())
                mapa.neutralne[f] = mapa[f] = self._znacznik(i, None, nowe_tokeny, a.pacjent or a.fid) \
                    if f in mapa.nieustalone else "[NAZWISKO]"
        return mapa, nowe_tokeny

    @staticmethod
    def regex_mapy(mapa):
        """Najdłuższe najpierw; warunek „przed” jest wspólny dla grupy, żeby nie sprawdzać go dla każdej wartości."""
        wymuszone = getattr(mapa, "wymuszone", ())
        grupy = {"": [], r"(?<![^\W\d_])": [], r"(?<!\d)": [], r"(?<!\w)": [], "wymuszone": []}
        for k in sorted((k for k in mapa if k.strip()), key=len, reverse=True):
            if k in wymuszone:
                grupy["wymuszone"].append(_rdzen(k, r"\s*"))
            else:
                przed, po = _granice(splaszcz(k))
                grupy[przed].append(_rdzen(k) + po)
        czesci = [("" if g == "wymuszone" else g) + "(?:" + "|".join(w) + ")" for g, w in grupy.items() if w]
        return re.compile("|".join(czesci) or r"(?!x)x")

    def podglad(self, a: Analiza):
        """Tekst dokumentu po ukryciu danych (do okna sprawdzania)."""
        licznik = self.dane["licznik_n"]
        mapa, _ = self.mapa_zamian(a)
        self.dane["licznik_n"] = licznik
        rx = self.regex_mapy(mapa)
        return rx.sub(mapa.zamien, a.tekst), mapa

    # ================= kontrola szczelności =================
    def _znane_wartosci(self, pidy_dok, a):
        """Napisy, których NIE może być w wersji dla AI."""
        szukane = set()
        for pid, o in list(self.dane["osoby"].items()) + list(a.nowe.items()):
            if o.get("pesel"):
                szukane.add(o["pesel"])
            if pid in pidy_dok:
                for nazwisko in [o.get("nazwisko"), *o.get("poprzednie", [])]:
                    szukane |= {f for f in wszystkie_formy_osoby(o.get("imie"), nazwisko, o.get("plec") or "M")
                                if len(f) >= 3}
            elif o.get("imie") and o.get("nazwisko"):
                szukane.add(f"{o['imie']} {o['nazwisko']}")
                szukane.add(f"{o['nazwisko']} {o['imie']}")
        for t in self.dane["tokeny"].values():
            if t["typ"] in ("PESEL", "TELEFON", "EMAIL", "DOWOD", "KONTO", "NIP") and len(t["wartosc"]) >= 5:
                szukane |= {t["wartosc"], *t.get("warianty", {}).values()}
        for i in a.ids:
            if i.ukryj:
                szukane.add(i.tekst)
        szukane |= {t for t, _pid in a.reczne}
        return {splaszcz(t) for t in szukane if t.strip()}

    def odznaczone(self, a):
        """[(opis dla użytkownika, {napisy})] – dane, które użytkownik świadomie zostawił jawne.
        Napis ukrywany gdzie indziej w tym dokumencie nie jest odznaczony."""
        ukryte = {splaszcz(i.tekst) for i in a.ids if i.ukryj} | {splaszcz(t) for t, _pid in a.reczne}
        jawne = []
        for o, pid in zip(a.osoby, a.pid_osob):
            r = self.osoba(pid, a) or {}
            formy = {splaszcz(w[2]) for w in o.wzmianki}
            for imie, nazwisko, plec in {(o.imie, o.nazwisko, o.plec),
                                         (r.get("imie"), r.get("nazwisko"), r.get("plec") or o.plec)}:
                formy |= wszystkie_formy_osoby(imie, nazwisko, plec) if imie or nazwisko else set()
            if o.ukryj:
                ukryte |= formy
            else:
                jawne.append((o.nazwa, formy))
        jawne += [(i.tekst, {splaszcz(i.tekst)}) for i in a.ids if not i.ukryj]
        wynik = {}
        for opis, formy in jawne:
            if formy - ukryte:
                wynik.setdefault(opis, set()).update(formy - ukryte)
        return list(wynik.items())

    def kontrola(self, dane_wyj: bytes, nazwa, a: Analiza):
        """Zwraca listę napisów z danymi osobowymi znalezionych w pliku dla AI."""
        if nazwa.lower().endswith(".docx"):
            tekst = D.wszystkie_teksty_docx(dane_wyj)
        elif nazwa.lower().endswith(".ods"):
            from .ods import wszystkie_teksty_ods
            tekst = wszystkie_teksty_ods(dane_wyj)
        else:
            tekst = dane_wyj.decode("utf-8", errors="replace")
        tokeny = self.dane["tokeny"]
        tekst = RX_ZNACZNIK_W_WYNIKU.sub(
            lambda m: "[]" if f"[{m[1].replace('_5f_', '_')}]" in tokeny else m[0], tekst).replace("[NAZWISKO]", "[]")
        jawne = sorted({f for _opis, formy in self.odznaczone(a) for f in formy if f}, key=len, reverse=True)
        plaski = re.sub(r"\s+", " ", tekst)
        # świadomie odznaczone: trafienie nie liczy się tylko, gdy w całości leży w odznaczonej wartości. Tekstu nie wolno
        # wcześniej zamazywać, bo odznaczony fragment (np. miejscowość) rozbiłby dłuższą ukrytą wartość (adres)
        odkryte = [m.span() for m in re.finditer("|".join(map(wzor_wartosci, jawne)), plaski)] if jawne else []

        def widac(wzor):
            return (m for m in re.finditer(wzor, plaski) if not any(a <= m.start() and m.end() <= b for a, b in odkryte))

        wycieki = {m.group() for m in widac(r"(?<!\d)\d{11}(?!\d)") if pesel_ok(m.group())}
        pidy = {a.pid_osob[k] for k, o in enumerate(a.osoby) if o.ukryj}
        for s in self._znane_wartosci(pidy, a):
            if any(widac(wzor_wartosci(s))):
                wycieki.add(s)
        return sorted(wycieki)

    # ================= zatwierdzenie (zapis wersji dla AI) =================
    def _dane_dla_ai(self, fid):
        """(treść robocza, liczba usuniętych grafik) – z grafikami tylko przy wyłączonej opcji."""
        dane = self.z_sejfu(fid)
        if not self.usun_grafiki:
            return dane, 0
        from .grafiki import usun_grafiki
        return usun_grafiki(dane, self.dane["pliki"][fid]["nazwa"])

    def obiekty(self, fid):
        """Obrazy i osadzone pliki, które weszłyby do wersji dla AI, a których program nie sprawdza."""
        return D.obiekty_w_pliku(self._dane_dla_ai(fid)[0], self.dane["pliki"][fid]["nazwa"])

    def bez_grafik_czysty(self, fid):
        """Czy po usunięciu grafik w dokumencie nie zostanie nic, czego program nie sprawdza."""
        from .grafiki import usun_grafiki
        nazwa = self.dane["pliki"][fid]["nazwa"]
        return not D.obiekty_w_pliku(usun_grafiki(self.z_sejfu(fid), nazwa)[0], nazwa)

    def zatwierdz(self, a: Analiza, pomin=False, zgoda_obiekty=False, do_przejrzenia=False):
        """Zapisuje osoby/znaczniki w rejestrze i tworzy plik w folderze dla AI.
        Zwraca (status, ścieżka_lub_None, lista_wycieków). Dokument z obrazami lub obiektami bez
        zgoda_obiekty=True dostaje status „do_decyzji” (lista = obiekty) i nie powstaje.
        do_przejrzenia=True: plik trafia do folderu nieprzejrzanych zamiast do folderu dla AI.
        Odmowa („wyciek”, „do_decyzji”) i błąd zostawiają powód w uwagi_partii."""
        p = self.dane["pliki"][a.fid]
        if p.get("dla_ai") and os.path.exists(self.sciezka_wyniku(p)):
            os.remove(self.sciezka_wyniku(p))
        # odmowa niczego nie zmienia w rejestrze ani w analizie: po poprawce można zapisać jeszcze raz
        rejestr = {k: {x: dict(y) for x, y in self.dane[k].items()} for k in ("osoby", "tokeny")}
        rejestr["licznik_n"], nowe = self.dane["licznik_n"], a.nowe
        a.nowe = copy.deepcopy(nowe)
        st, lista = None, []
        try:
            if pomin:
                st, wzgl = "pominiety", None
                p["dla_ai"] = None
            else:
                st, wzgl, lista = self._zapisz_wersje(a, p, zgoda_obiekty, do_przejrzenia)
        except Exception as e:
            p["uwagi_partii"] = [f"Błąd przy zapisie: {e}", *a.uwagi]
            raise
        finally:
            for klucz in ("usuniete_grafiki", "do_przejrzenia") if st != "gotowy" else ():
                p.pop(klucz, None)
            if st in ("gotowy", "pominiety"):
                p.pop("uwagi_partii", None)
            else:
                self.dane.update(rejestr)
                p.update(dla_ai=None, osoba=a.pacjent if a.pacjent in self.dane["osoby"] else None)
                if st:
                    p["uwagi_partii"] = [POWODY_ODMOWY[st] + ", ".join(lista), *a.uwagi]
            if st != "gotowy":
                a.nowe = nowe
            p["status"] = st or "nowy"
            self.zapisz()
        return st, wzgl, lista

    def _zapisz_wersje(self, a, p, zgoda_obiekty, do_przejrzenia):
        dane, grafik = self._dane_dla_ai(a.fid)
        lista = [] if zgoda_obiekty else D.obiekty_w_pliku(dane, p["nazwa"])
        if lista:
            return "do_decyzji", None, lista
        # 1) nowe osoby do rejestru + zapamiętane formy
        dzien0 = self._dzien0(a)
        nazwiska = {}
        for k, o in enumerate(a.osoby):
            pid = a.pid_osob[k]
            if not o.ukryj:
                continue
            if pid in a.nowe:
                self.dane["osoby"][pid] = a.nowe.pop(pid)
            r = self.dane["osoby"][pid]
            if pid == a.pacjent and r["rola"] == "OSOBA":
                r["rola_dok"] = "PACJENT"
            if not r.get("imie") and o.imie:
                r["imie"] = o.imie
            pesel = next((i.klucz for i in a.ids if i.typ == "PESEL" and i.osoba == k), None)
            if pesel and not r.get("pesel") and not any(x.get("pesel") == pesel for x in self.dane["osoby"].values()):
                r["pesel"] = pesel
            if pesel and r.get("pesel") == pesel and o.imie and o.imie == r.get("imie") and o.nazwisko not in self._nazwiska(r) \
                    and not self._ta_sama_forma(o, r):
                r["poprzednie"] = self._nazwiska(r)     # zmiana nazwiska: bieżące z najnowszego dokumentu
                r["nazwisko"] = o.nazwisko
            ur = next((data_klucz(i.tekst) for i in a.ids if i.typ == "DATA_UR" and i.osoba == k), None)
            if ur and not r.get("ur"):
                r["ur"] = ur
            if o.imie and o.nazwisko and o.nazwisko in r.get("poprzednie", []):
                nazwiska[pid] = o.nazwisko      # dokument sprzed zmiany wraca z nazwiskiem, które w nim było
            elif r.get("nazwisko"):
                nazwiska.setdefault(pid, r["nazwisko"])
            r["formy"] = sorted(set(r.get("formy", [])) | {w[2] for w in o.wzmianki})
            self.dane["tokeny"].setdefault(r["token"], {"typ": "OSOBA_NAZWA", "osoba": pid,
                                                        "wartosc": "", "klucz": pid})
            self.dane["tokeny"][r["token"]]["wartosc"] = " ".join(
                x for x in (r.get("imie"), r.get("nazwisko")) if x)
        if a.pacjent in a.nowe:   # pacjent wybrany ręcznie, bez ukrytej osoby
            self.dane["osoby"][a.pacjent] = a.nowe.pop(a.pacjent)
        if a.pacjent in self.dane["osoby"] and dzien0:
            self.dane["osoby"][a.pacjent].setdefault("dzien0", dzien0)
        if not self.anonimowy:
            p["nazwiska"] = nazwiska
        # 2) zamiana w dokumencie
        mapa, nowe_tokeny = self.mapa_zamian(a)
        self.dane["tokeny"].update(nowe_tokeny)
        rx = self.regex_mapy(mapa)
        wyj, _licz, _ = D.zamien_plik(dane, p["nazwa"], rx, mapa.zamien, czysc=True)
        # 3) kontrola szczelności; znane wycieki osób dopisujemy i powtarzamy raz
        wycieki = self.kontrola(wyj, p["nazwa"], a)
        if wycieki:
            for w in wycieki:
                for pid, o in self.dane["osoby"].items():
                    if w in wszystkie_formy_osoby(o.get("imie"), o.get("nazwisko"), o.get("plec") or "M") \
                            or w == o.get("pesel"):
                        mapa.wieloznaczne.pop(w, None)
                        mapa[w] = o["token"] if w != o.get("pesel") else \
                            self._token_id("PESEL", w, w, pid, self.dane["tokeny"])
                        break
            rx = self.regex_mapy(mapa)
            wyj, _licz, _ = D.zamien_plik(dane, p["nazwa"], rx, mapa.zamien, czysc=True)
            wycieki = self.kontrola(wyj, p["nazwa"], a)
        if a.wymuszone.intersection(wycieki):
            wyj = self._ukryj_na_sile(dane, p["nazwa"], mapa, wycieki)
            wycieki = self.kontrola(wyj, p["nazwa"], a)
        rob = os.path.splitext(p["nazwa"])[1].lower()
        fmt = p.get("format") or rob
        if not wycieki and fmt != rob:
            # format wejściowy = wyjściowy: wracamy do formatu oryginału i sprawdzamy WYNIK konwersji
            from .konwersja import konwertuj
            wyj = konwertuj(wyj, rob, fmt)
            wycieki = self.kontrola(konwertuj(wyj, fmt, rob), p["nazwa"], a)
        if wycieki:
            return "wyciek", None, wycieki
        # 4) zapis pliku dla AI: folder na osobę, nazwa pliku neutralna
        pod, rdzen = self._miejsce_wyniku(a)
        kat = self.kat_przegladu if do_przejrzenia else self.kat_ai
        wzgl = self._wolna_nazwa(pod, rdzen, fmt, (self.kat_ai, self.kat_przegladu))
        self._zapisz_wynik(os.path.join(kat, wzgl), wyj)
        p.update(dla_ai=wzgl, osoba=a.pacjent, usuniete_grafiki=grafik, do_przejrzenia=do_przejrzenia)
        return "gotowy", wzgl, []

    def _zapisz_wynik(self, sciezka, dane):
        os.makedirs(os.path.dirname(sciezka), exist_ok=True)
        with open(sciezka, "wb") as f:
            f.write(dane)

    def _ukryj_na_sile(self, dane, nazwa, mapa, wycieki):
        """Wartość rozbita na sąsiednie akapity lub komórki albo stojąca poza tekstem (nazwa stylu, wykres):
        ukrywane są też jej pojedyncze wyrazy, a na końcu każde miejsce w plikach XML dokumentu."""
        wzory = []
        for w in wycieki:
            wzory.append(_rdzen(w, r"\s*") if " " in w else wzor_wartosci(w))      # identyfikator stylu nie ma spacji
            for wyraz in w.split() if " " in w else ():
                if len(wyraz) >= 3 and not re.fullmatch(r"\d{1,4}", wyraz):
                    mapa.setdefault(wyraz, mapa.get(w, "[DANE]"))
                    wzory.append(wzor_wartosci(wyraz))
        wyj = D.zamien_plik(dane, nazwa, self.regex_mapy(mapa), mapa.zamien, czysc=True)[0]
        return D.wymaz_wszedzie(wyj, nazwa, re.compile("|".join(wzory)))

    # ================= wyniki przejrzane i nieprzejrzane =================
    def sciezka_wyniku(self, p):
        """Pełna ścieżka pliku dla AI z wpisu p (w folderze dla AI albo wśród nieprzejrzanych)."""
        return os.path.join(self.kat_przegladu if p.get("do_przejrzenia") else self.kat_ai, p["dla_ai"])

    @staticmethod
    def _wolna_nazwa(pod, rdzen, ext, katalogi):
        """Ścieżka względna niezajęta w żadnym z katalogów (plik może potem przejść do drugiego)."""
        wzgl, n = os.path.join(pod, rdzen + ext), 2
        while any(os.path.exists(os.path.join(k, wzgl)) for k in katalogi):
            wzgl = os.path.join(pod, f"{rdzen} ({n}){ext}")
            n += 1
        return wzgl

    def nieprzejrzane(self):
        """Ścieżki względne plików czekających na przejrzenie (także z wcześniejszych uruchomień)."""
        return sorted(os.path.relpath(os.path.join(kat, n), self.kat_przegladu)
                      for kat, _podk, pliki in os.walk(self.kat_przegladu) for n in pliki
                      if n.lower().endswith(D.OBSLUGIWANE) and not n.startswith("~$"))

    def oznacz_przejrzany(self, wzgl):
        """Przenosi plik z nieprzejrzanych do folderu dla AI. Zwraca nową ścieżkę względną."""
        skad = os.path.join(self.kat_przegladu, wzgl)
        pod, nazwa = os.path.split(wzgl)
        rdzen, ext = os.path.splitext(nazwa)
        nowa = self._wolna_nazwa(pod, rdzen, ext, (self.kat_ai,))
        os.makedirs(os.path.join(self.kat_ai, pod), exist_ok=True)
        os.rename(skad, os.path.join(self.kat_ai, nowa))     # plik otwarty w Wordzie: OSError
        for p in self.dane["pliki"].values():
            if p.get("do_przejrzenia") and p.get("dla_ai") == wzgl:
                p.update(dla_ai=nowa, do_przejrzenia=False, uwagi_partii=[])
        self.zapisz()
        for kat in (os.path.dirname(skad), self.kat_przegladu):
            try:
                os.rmdir(kat)       # tylko pusty
            except OSError:
                pass
        return nowa

    def _miejsce_wyniku(self, a):
        """(podfolder w 2_Dla_AI, nazwa pliku bez rozszerzenia). Oryginalna nazwa może zawierać dane,
        więc plik dostaje numer; powiązanie z oryginałem jest tylko w rejestrze. Numer nie powtarza się
        w całym folderze, bo odpowiedź AI bywa wrzucana bez podfolderu pacjenta."""
        pod = f"PACJENT_{a.pacjent}" if a.pacjent else BEZ_PACJENTA
        p = self.dane["pliki"][a.fid]
        if not p.get("nr_ai"):
            numery = [x.get("nr_ai") or 0 for x in self.dane["pliki"].values()]
            for kat0 in (self.kat_ai, self.kat_od_ai, self.kat_przegladu):
                for _kat, _podk, pliki in os.walk(kat0):
                    numery += [int(m.group(1)) for m in (re.match(r"dokument_(\d{3,9})\b", n) for n in pliki) if m]
            p["nr_ai"] = max(numery, default=0) + 1
        return pod, f"dokument_{p['nr_ai']:03d}"

    # ================= przywracanie =================
    def przywroc_dane(self, dane, nazwa, tlo_komorki=False, nazwiska=None):
        """Zamienia znaczniki na prawdziwe dane. Zwraca (bajty, liczba, nieznane, pacjenci).
        nazwiska: {pid: nazwisko} z oryginału, gdy osoba zmieniła je później."""
        nieznane, pacjenci = set(), Counter()
        tokeny = self.dane["tokeny"]

        def f(m):
            tok = "[" + m.group(1).upper() + "]"
            t = tokeny.get(tok)
            if t is None:
                nieznane.add(tok)
                return None
            if tok.startswith("[PACJENT_"):
                pacjenci[t["osoba"]] += 1
            przyp = m.group(2)
            przyp = przyp and {"ms": "Ms"}.get(przyp.lower(), przyp.upper())
            if t["typ"] == "OSOBA_NAZWA":
                r = self.dane["osoby"].get(t["osoba"])
                nazwisko = r and ((nazwiska or {}).get(t["osoba"]) or r.get("nazwisko"))
                if przyp in PRZYPADKI and r and (r.get("imie") or nazwisko):
                    return odmien_osobe(r.get("imie"), nazwisko, r.get("plec") or "M", przyp)
                if r and nazwisko != r.get("nazwisko"):
                    return " ".join(x for x in (r.get("imie"), nazwisko) if x)
            elif przyp in t.get("warianty", {}):
                return t["warianty"][przyp]
            elif przyp in PRZYPADKI and t.get("baza"):
                return odmien_pojedyncze(t["baza"], t.get("plec") or "M", przyp, t["typ"] == "IMIE")
            return t["wartosc"]

        wyj, licz, _ = D.zamien_plik(dane, nazwa, RX_TOKEN, f, zaznacz=True, tlo_komorki=tlo_komorki)
        return wyj, licz, sorted(nieznane), pacjenci

    def pliki_od_ai(self):
        wynik = []
        for kat, podk, pliki in os.walk(self.kat_od_ai):
            podk[:] = [x for x in podk if x != PRZETWORZONE]
            for p in pliki:
                if p.lower().endswith(D.OD_AI) and not p.startswith("~$"):
                    wynik.append(os.path.join(kat, p))
        return sorted(wynik)

    def przetworz_od_ai(self, sciezka):
        """Plik od AI -> gotowy dokument w sejfie. Zwraca słownik z raportem."""
        nazwa = os.path.basename(sciezka)
        with open(sciezka, "rb") as f:
            dane = f.read()
        orig = self._oryginal_dla_odpowiedzi(sciezka)
        wyj, nazwa, nowa_nazwa, licz, nieznane, pacjenci, uwaga_formatu = self.odtworz(dane, nazwa, orig)
        ext_cel = os.path.splitext(nazwa)[1]
        pid = None
        m = re.search(r"PACJENT_(\d{4,5})", os.path.relpath(sciezka, self.kat_od_ai))
        if m and m.group(1) in self.dane["osoby"]:
            pid = m.group(1)
        elif pacjenci:
            pid = pacjenci.most_common(1)[0][0]
        oryginal = orig["nazwa"] if orig else None
        fid = self.do_sejfu(wyj)
        self.dane["pliki"][fid] = {"rodzaj": "gotowy", "nazwa": nowa_nazwa, "zrodlo": None, "sha256": sha256(wyj),
                                   "dodano": time.strftime("%Y-%m-%d %H:%M"), "osoba": pid, "status": "gotowy",
                                   "oryginal": oryginal,
                                   "format": ext_cel, "uwaga_formatu": uwaga_formatu,
                                   "z_pliku": os.path.relpath(sciezka, self.kat_od_ai), "nieznane": nieznane}
        self.zapisz()
        cel = os.path.join(self.kat_od_ai, PRZETWORZONE, time.strftime("%Y-%m-%d"))
        os.makedirs(cel, exist_ok=True)
        docel = os.path.join(cel, nazwa)
        n = 2
        while os.path.exists(docel):
            docel = os.path.join(cel, f"{os.path.splitext(nazwa)[0]} ({n}){os.path.splitext(nazwa)[1]}")
            n += 1
        shutil.move(sciezka, docel)
        return {"fid": fid, "nazwa": nowa_nazwa, "oryginal": oryginal, "zamian": licz, "nieznane": nieznane, "pacjent": pid,
                "przeniesiony": docel,
                "format": ext_cel, "uwaga_formatu": uwaga_formatu}

    def odtworz(self, dane, nazwa, orig):
        """Treść od AI -> dokument z danymi w formacie oryginału (orig = jego wpis albo None). Nic nie zapisuje.
        Zwraca (bajty, nazwa z rozszerzeniem wyniku, nazwa z danymi, liczba zamian, nieznane, pacjenci, uwaga o formacie)."""
        # format wejściowy = wyjściowy: ustalamy format ORYGINAŁU, z którego powstała wersja dla AI
        from .konwersja import konwertuj, mozna_konwertowac, ROBOCZY, BladKonwersji
        ext_ai = os.path.splitext(nazwa)[1].lower()
        ext_rob = ROBOCZY.get(ext_ai, ext_ai)
        if ext_rob != ext_ai:
            dane = konwertuj(dane, ext_ai, ext_rob)   # .doc/.xlsx od AI -> .docx/.ods do edycji
        uwaga_formatu = None
        cel = ext_ai
        if orig:
            cel = orig.get("format") or os.path.splitext(orig["nazwa"])[1].lower()
        # w .xlsx żółte tło komórki przeżywa konwersję (podświetlenie tekstu w komórce nie)
        wyj, licz, nieznane, pacjenci = self.przywroc_dane(dane, os.path.splitext(nazwa)[0] + ext_rob,
                                                           tlo_komorki=(cel == ".xlsx"),
                                                           nazwiska=orig and orig.get("nazwiska"))
        ext_cel = ext_rob
        if cel != ext_rob:
            try:
                if not mozna_konwertowac(ext_rob, cel):
                    raise BladKonwersji(f"Nie umiem zamienić {ext_ai} na {cel}.")
                wyj = konwertuj(wyj, ext_rob, cel)
                ext_cel = cel
            except BladKonwersji as e:
                if not orig:
                    raise
                uwaga_formatu = f"zostaje {ext_rob} zamiast {cel}: {e}"
        nazwa = os.path.splitext(nazwa)[0] + ext_cel
        nowa_nazwa = RX_TOKEN.sub(lambda mm: (self.dane["tokeny"].get("[" + mm.group(1).upper() + "]") or
                                              {"wartosc": mm.group(0)})["wartosc"], nazwa)
        return wyj, nazwa, bezpieczna_nazwa(nowa_nazwa), licz, nieznane, pacjenci, uwaga_formatu

    def _oryginal_dla_odpowiedzi(self, sciezka):
        """Wpis oryginału, z którego powstała wersja dla AI odpowiadająca temu plikowi od AI
        (ta sama ścieżka w podfolderze pacjenta albo ta sama nazwa bez rozszerzenia). Brak = None."""
        rel = os.path.relpath(sciezka, self.kat_od_ai)
        stem = os.path.splitext(os.path.basename(rel))[0].lower()
        podfolder = os.path.dirname(rel).lower()
        najlepszy = None
        for p in self.dane["pliki"].values():
            ai = p.get("dla_ai")
            if p["rodzaj"] != "oryginal" or not ai:
                continue
            if os.path.splitext(os.path.basename(ai))[0].lower() == stem:
                if os.path.dirname(ai).lower() == podfolder:
                    return p
                najlepszy = najlepszy or p
        return najlepszy

    # ================= eksport / podgląd =================
    def eksportuj(self, fid, cel):
        with open(cel, "wb") as f:
            f.write(self.z_sejfu(fid))

    def otworz_tymczasowo(self, fid):
        if not self.kat_tmp:
            self.kat_tmp = tymczasowe.Folder("anonimizator_")
        nazwa = re.sub(r'[\\/:*?"<>|]', "_", self.dane["pliki"][fid]["nazwa"])
        sc = os.path.join(self.kat_tmp.sciezka, nazwa)
        self.eksportuj(fid, sc)
        os.startfile(sc)
        return sc

    def usun_tymczasowe(self):
        if not self.kat_tmp:
            return []
        pozostale = []
        for p in self.kat_tmp.pliki():
            try:
                os.remove(os.path.join(self.kat_tmp.sciezka, p))
            except OSError:
                pozostale.append(p)
        if not pozostale:
            self.kat_tmp.usun()
            self.kat_tmp = None
        return pozostale

    # ================= usuwanie oryginałów ze źródeł =================
    def oryginaly_do_usuniecia(self):
        """Pliki źródłowe, które na pewno są w sejfie (ta sama zawartość)."""
        wynik = []
        for fid, p in self.dane["pliki"].items():
            z = p.get("zrodlo")
            if p["rodzaj"] == "oryginal" and z and os.path.isfile(z):
                wynik.append((fid, z))
        return wynik

    def usun_oryginal(self, fid, sciezka):
        with open(sciezka, "rb") as f:
            na_dysku = f.read()
        p = self.dane["pliki"][fid]
        kopia = self.z_sejfu(p["fid_oryg"]) if p.get("fid_oryg") else self.z_sejfu(fid)
        if sha256(na_dysku) != p["sha256"] or sha256(kopia) != sha256(na_dysku):
            return False
        os.remove(sciezka)
        return True
