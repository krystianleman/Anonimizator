# -*- coding: utf-8 -*-
"""Silnik programu: rejestr pacjentów ze stałymi znacznikami, import do sejfu,
przygotowanie wersji dla AI, przywracanie danych, kontrola szczelności."""

import hashlib
import os
import re
import secrets
import shutil
import time
from collections import Counter
from dataclasses import dataclass, field

from . import dokumenty as D, tymczasowe
from .krypto import Rejestr
from .odmiana import wszystkie_formy_osoby, formy_imienia, odmien_osobe
from .wykrywanie import analizuj_tekst, pesel_ok, OsobaKand, Identyfikator

FOLDER_SEJF = "1_Sejf (zaszyfrowane)"
FOLDER_AI = "2_Dla_AI (bezpieczne)"
FOLDER_OD_AI = "3_Od_AI (wrzuc tu odpowiedzi)"
PRZETWORZONE = "_przetworzone"
BEZ_PACJENTA = "_BEZ_PACJENTA"

TYPY_TOKENOW = ("PACJENT|OSOBA|LEKARZ|PESEL|TELEFON|EMAIL|ADRES|DATA_UR|DATA|DOWOD|NIP|KONTO|NR_DOK|"
                "MIEJSCE|FIRMA|IMIE|NAZWISKO|DANE")
RX_TOKEN = re.compile(r"\[?\b((?:" + TYPY_TOKENOW + r")_N?\d{4,5}(?:_\d+)?)\b(?::(Ms|M|D|C|B|N|W))?\]?", re.I)

ZDANIE_DLA_AI = (
    "W dokumentach dane osobowe zastąpiono znacznikami w nawiasach kwadratowych, np. [PACJENT_4821], "
    "[PESEL_4821], [LEKARZ_1234]. Ten sam znacznik zawsze oznacza tę samą osobę. "
    "Przepisuj znaczniki DOKŁADNIE w tej postaci (z nawiasami, bez odmieniania i bez zmian), "
    "nie zgaduj prawdziwych danych i nie twórz nowych znaczników. "
    "Gdy w zdaniu trzeba odmienić imię i nazwisko, dopisz po dwukropku przypadek wewnątrz nawiasu: "
    "[PACJENT_4821:D] (dopełniacz: kogo?), :C (komu?), :B (kogo, biernik), :N (z kim?), :Ms (o kim?), :W (wołacz); "
    "bez dopisku znacznik oznacza mianownik."
)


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


class Silnik:
    def __init__(self, folder):
        self.folder = folder
        self.kat_sejf = os.path.join(folder, FOLDER_SEJF)
        self.kat_pliki = os.path.join(self.kat_sejf, "pliki")
        self.kat_ai = os.path.join(folder, FOLDER_AI)
        self.kat_od_ai = os.path.join(folder, FOLDER_OD_AI)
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
    def zbierz_pliki(zrodla, pominiete=None):
        """Wszystkie pliki z folderów źródłowych (także podfolderów).
        Zwraca (obsługiwane, Counter nieobsługiwanych rozszerzeń). Jawnie zablokowane formaty (PDF)
        nie trafiają do Countera – ich ścieżki są dopisywane do listy `pominiete`."""
        ok, inne = [], Counter()
        for z in zrodla:
            for kat, _podk, pliki in os.walk(z):
                for p in pliki:
                    if p.startswith("~$"):
                        continue
                    sc = os.path.join(kat, p)
                    if p.lower().endswith(D.OBSLUGIWANE):
                        ok.append(sc)
                    elif p.lower().endswith(D.NIEWSPIERANE):
                        if pominiete is not None:
                            pominiete.append(sc)
                    else:
                        inne[os.path.splitext(p)[1].lower() or "(bez rozszerzenia)"] += 1
        return sorted(ok), inne

    def importuj_plik(self, sciezka):
        """Szyfruje plik do sejfu. Zwraca (fid, czy_nowy)."""
        if sciezka.lower().endswith(D.NIEWSPIERANE):
            raise IOError("Pominięto PDF (format niewspierany): " + os.path.basename(sciezka))
        with open(sciezka, "rb") as f:
            dane = f.read()
        h = sha256(dane)
        for fid, p in self.dane["pliki"].items():
            if p.get("sha256") == h and p["rodzaj"] == "oryginal":
                return fid, False
        nazwa = os.path.basename(sciezka)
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

    # ================= rejestr osób =================
    def _nowy_pid(self, zarezerwowane=()):
        while True:
            pid = f"{secrets.randbelow(9000) + 1000}"
            # folder PACJENT_xxxx może zostać po innym sejfie lub pracy bez sejfu
            if pid not in self.dane["osoby"] and pid not in zarezerwowane \
                    and not os.path.isdir(os.path.join(self.kat_ai, "PACJENT_" + pid)):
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

    def _dopasuj(self, o: OsobaKand, pesel, analiza):
        osoby = self.dane["osoby"]
        if pesel:
            for pid, r in osoby.items():
                if r.get("pesel") == pesel:
                    return pid
        kand = []
        for pid, r in osoby.items():
            if not o.nazwisko or (r.get("nazwisko") or "").lower() != o.nazwisko.lower():
                continue
            if o.imie and r.get("imie") and r["imie"].lower() != o.imie.lower():
                continue
            if not o.imie and o.rola != "LEKARZ" and r["rola"] != "LEKARZ":
                continue  # samo nazwisko bez imienia łączymy tylko z lekarzem
            if pesel and r.get("pesel") and r["pesel"] != pesel:
                continue
            kand.append(pid)
        if len(kand) == 1:
            if not pesel and o.rola == "PACJENT":
                analiza.uwagi.append(f"{o.nazwa}: dopasowano do istniejącego pacjenta bez PESEL-u – sprawdź.")
            return kand[0]
        if len(kand) > 1:
            analiza.uwagi.append(f"{o.nazwa}: w rejestrze jest {len(kand)} osób o tym nazwisku – wybierz właściwą.")
        return None

    def analizuj(self, fid) -> Analiza:
        p = self.dane["pliki"][fid]
        dane = self.z_sejfu(fid)
        tekst = D.tekst_pliku(dane, p["nazwa"])
        osoby, ids = analizuj_tekst(tekst)
        a = Analiza(fid, p["nazwa"], tekst, osoby, ids, [])
        for k, o in enumerate(osoby):
            pesel = next((i.klucz for i in ids if i.typ == "PESEL" and i.osoba == k), None)
            pid = self._dopasuj(o, pesel, a)
            if pid is None:
                pid = self._nowy_pid(a.nowe)
                rola = o.rola if o.rola in ("PACJENT", "LEKARZ") else "OSOBA"
                a.nowe[pid] = {"rola": rola, "imie": o.imie, "nazwisko": o.nazwisko, "plec": o.plec,
                               "pesel": pesel, "formy": [], "token": f"[{rola}_{pid}]"}
            a.pid_osob.append(pid)
            if o.glowna and a.pacjent is None:
                a.pacjent = pid
        if a.pacjent is None and p.get("osoba"):
            a.pacjent = p["osoba"]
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

    def _token_id(self, typ, klucz, tekst, pid, nowe_tokeny):
        for wsp in (self.dane["tokeny"], nowe_tokeny):
            for tok, t in wsp.items():
                if t["typ"] == typ and t["klucz"] == klucz:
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
        return tok

    def mapa_zamian(self, a: Analiza):
        """Zwraca (mapa napis->znacznik, nowe_tokeny). Nic nie zapisuje (licznik N może urosnąć)."""
        mapa, nowe_tokeny = {}, {}
        imiona_w_dok = Counter(o.imie for o in a.osoby if o.imie)
        for k, o in enumerate(a.osoby):
            if not o.ukryj:
                continue
            pid = a.pid_osob[k]
            r = self.osoba(pid, a)
            tok = r["token"]
            formy = set(wszystkie_formy_osoby(o.imie, o.nazwisko, o.plec))
            formy |= set(wszystkie_formy_osoby(r.get("imie"), r.get("nazwisko"), r.get("plec") or o.plec))
            formy |= {w[2] for w in o.wzmianki} | set(r.get("formy", []))
            if pid == a.pacjent and o.imie and imiona_w_dok[o.imie] == 1:
                formy |= formy_imienia(o.imie, o.plec)
            for f in formy:
                if len(f) >= 3:
                    mapa.setdefault(f, tok)
        for i in a.ids:
            if not i.ukryj:
                continue
            pid = a.pid_osob[i.osoba] if i.osoba is not None else None
            mapa[i.tekst] = self._token_id(i.typ, i.klucz, i.tekst, pid, nowe_tokeny)
        for tekst, pid in a.reczne:
            klucz = re.sub(r"\s+", " ", tekst.strip()).lower()
            mapa[tekst.strip()] = self._token_id("DANE", klucz, tekst.strip(), pid, nowe_tokeny)
        return mapa, nowe_tokeny

    @staticmethod
    def regex_mapy(mapa):
        if not mapa:
            return re.compile(r"(?!x)x")
        alt = "|".join(re.escape(k) for k in sorted(mapa, key=len, reverse=True))
        return re.compile(r"(?<!\w)(?:" + alt + r")(?!\w)")

    def podglad(self, a: Analiza):
        """Tekst dokumentu po ukryciu danych (do okna sprawdzania)."""
        licznik = self.dane["licznik_n"]
        mapa, _ = self.mapa_zamian(a)
        self.dane["licznik_n"] = licznik
        rx = self.regex_mapy(mapa)
        return rx.sub(lambda m: mapa[m.group(0)], a.tekst), mapa

    # ================= kontrola szczelności =================
    def _znane_wartosci(self, pidy_dok, a):
        """Napisy, których NIE może być w wersji dla AI."""
        szukane = set()
        for pid, o in list(self.dane["osoby"].items()) + list(a.nowe.items()):
            if o.get("pesel"):
                szukane.add(o["pesel"])
            if pid in pidy_dok:
                szukane |= {f for f in wszystkie_formy_osoby(o.get("imie"), o.get("nazwisko"), o.get("plec") or "M")
                            if len(f) >= 3}
            elif o.get("imie") and o.get("nazwisko"):
                szukane.add(f"{o['imie']} {o['nazwisko']}")
                szukane.add(f"{o['nazwisko']} {o['imie']}")
        for t in self.dane["tokeny"].values():
            if t["typ"] in ("PESEL", "TELEFON", "EMAIL", "DOWOD", "KONTO", "NIP") and len(t["wartosc"]) >= 5:
                szukane.add(t["wartosc"])
        for i in a.ids:
            if i.ukryj:
                szukane.add(i.tekst)
        szukane |= {re.sub(r"\s+", " ", t.strip()) for t, _pid in a.reczne if t.strip()}
        return szukane

    def kontrola(self, dane_wyj: bytes, nazwa, a: Analiza):
        """Zwraca listę napisów z danymi osobowymi znalezionych w pliku dla AI."""
        if nazwa.lower().endswith(".docx"):
            tekst = D.wszystkie_teksty_docx(dane_wyj)
        elif nazwa.lower().endswith(".ods"):
            from .ods import wszystkie_teksty_ods
            tekst = wszystkie_teksty_ods(dane_wyj)
        else:
            tekst = dane_wyj.decode("utf-8", errors="replace")
        plaski = re.sub(r"\s+", " ", tekst)
        wycieki = set()
        for m in re.finditer(r"(?<!\d)\d{11}(?!\d)", tekst):
            if pesel_ok(m.group()):
                wycieki.add(m.group())
        pidy = {a.pid_osob[k] for k, o in enumerate(a.osoby) if o.ukryj}
        for s in self._znane_wartosci(pidy, a):
            if re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", plaski):
                wycieki.add(s)
        return sorted(wycieki)

    # ================= zatwierdzenie (zapis wersji dla AI) =================
    def obiekty(self, fid):
        """Obrazy i osadzone pliki dokumentu, których program nie sprawdza."""
        return D.obiekty_w_pliku(self.z_sejfu(fid), self.dane["pliki"][fid]["nazwa"])

    def zatwierdz(self, a: Analiza, pomin=False, zgoda_obiekty=False):
        """Zapisuje osoby/znaczniki w rejestrze i tworzy plik w folderze dla AI.
        Zwraca (status, ścieżka_lub_None, lista_wycieków). Dokument z obrazami lub obiektami bez
        zgoda_obiekty=True dostaje status „do_decyzji” (lista = obiekty) i nie powstaje."""
        p = self.dane["pliki"][a.fid]
        stary = p.get("dla_ai")
        if stary and os.path.exists(os.path.join(self.kat_ai, stary)):
            os.remove(os.path.join(self.kat_ai, stary))
        if pomin:
            p.update(status="pominiety", dla_ai=None)
            self.zapisz()
            return "pominiety", None, []
        lista = [] if zgoda_obiekty else self.obiekty(a.fid)
        if lista:
            p.update(status="do_decyzji", dla_ai=None)
            self.zapisz()
            return "do_decyzji", None, lista
        # 1) nowe osoby do rejestru + zapamiętane formy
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
            if pesel and not r.get("pesel"):
                r["pesel"] = pesel
            r["formy"] = sorted(set(r.get("formy", [])) | {w[2] for w in o.wzmianki})
            self.dane["tokeny"].setdefault(r["token"], {"typ": "OSOBA_NAZWA", "osoba": pid,
                                                        "wartosc": "", "klucz": pid})
            self.dane["tokeny"][r["token"]]["wartosc"] = " ".join(
                x for x in (r.get("imie"), r.get("nazwisko")) if x)
        if a.pacjent in a.nowe:   # pacjent wybrany ręcznie, bez ukrytej osoby
            self.dane["osoby"][a.pacjent] = a.nowe.pop(a.pacjent)
        # 2) zamiana w dokumencie
        mapa, nowe_tokeny = self.mapa_zamian(a)
        self.dane["tokeny"].update(nowe_tokeny)
        dane = self.z_sejfu(a.fid)
        rx = self.regex_mapy(mapa)
        wyj, _licz, _ = D.zamien_plik(dane, p["nazwa"], rx, lambda m: mapa[m.group(0)], czysc=True)
        # 3) kontrola szczelności; znane wycieki osób dopisujemy i powtarzamy raz
        wycieki = self.kontrola(wyj, p["nazwa"], a)
        if wycieki:
            for w in wycieki:
                for pid, o in self.dane["osoby"].items():
                    if w in wszystkie_formy_osoby(o.get("imie"), o.get("nazwisko"), o.get("plec") or "M") \
                            or w == o.get("pesel"):
                        mapa[w] = o["token"] if w != o.get("pesel") else \
                            self._token_id("PESEL", w, w, pid, self.dane["tokeny"])
                        break
            rx = self.regex_mapy(mapa)
            wyj, _licz, _ = D.zamien_plik(dane, p["nazwa"], rx, lambda m: mapa[m.group(0)], czysc=True)
            wycieki = self.kontrola(wyj, p["nazwa"], a)
        rob = os.path.splitext(p["nazwa"])[1].lower()
        fmt = p.get("format") or rob
        if not wycieki and fmt != rob:
            # format wejściowy = wyjściowy: wracamy do formatu oryginału i sprawdzamy WYNIK konwersji
            from .konwersja import konwertuj
            wyj = konwertuj(wyj, rob, fmt)
            wycieki = self.kontrola(konwertuj(wyj, fmt, rob), p["nazwa"], a)
        if wycieki:
            p.update(status="wyciek", dla_ai=None, osoba=a.pacjent)
            self.zapisz()
            return "wyciek", None, wycieki
        # 4) zapis pliku dla AI: folder na osobę, nazwa pliku neutralna
        pod, rdzen = self._miejsce_wyniku(a)
        ext = fmt
        os.makedirs(os.path.join(self.kat_ai, pod), exist_ok=True)
        wzgl = os.path.join(pod, rdzen + ext)
        n = 2
        while os.path.exists(os.path.join(self.kat_ai, wzgl)):
            wzgl = os.path.join(pod, f"{rdzen} ({n}){ext}")
            n += 1
        with open(os.path.join(self.kat_ai, wzgl), "wb") as f:
            f.write(wyj)
        p.update(status="gotowy", dla_ai=wzgl, osoba=a.pacjent)
        self.zapisz()
        return "gotowy", wzgl, []

    def _miejsce_wyniku(self, a):
        """(podfolder w 2_Dla_AI, nazwa pliku bez rozszerzenia). Oryginalna nazwa może zawierać dane,
        więc plik dostaje numer; powiązanie z oryginałem jest tylko w rejestrze. Numer nie powtarza się
        w całym folderze, bo odpowiedź AI bywa wrzucana bez podfolderu pacjenta."""
        pod = f"PACJENT_{a.pacjent}" if a.pacjent else BEZ_PACJENTA
        p = self.dane["pliki"][a.fid]
        if not p.get("nr_ai"):
            numery = [x.get("nr_ai") or 0 for x in self.dane["pliki"].values()]
            for kat0 in (self.kat_ai, self.kat_od_ai):
                for _kat, _podk, pliki in os.walk(kat0):
                    numery += [int(m.group(1)) for m in (re.match(r"dokument_(\d{3,9})\b", n) for n in pliki) if m]
            p["nr_ai"] = max(numery, default=0) + 1
        return pod, f"dokument_{p['nr_ai']:03d}"

    # ================= przywracanie =================
    def przywroc_dane(self, dane, nazwa, tlo_komorki=False):
        """Zamienia znaczniki na prawdziwe dane. Zwraca (bajty, liczba, nieznane, pacjenci)."""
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
            if przyp and t["typ"] == "OSOBA_NAZWA":
                przyp = {"ms": "Ms"}.get(przyp.lower(), przyp.upper())
                r = self.dane["osoby"].get(t["osoba"])
                if r and (r.get("imie") or r.get("nazwisko")):
                    return odmien_osobe(r.get("imie"), r.get("nazwisko"), r.get("plec") or "M", przyp)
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
        # format wejściowy = wyjściowy: ustalamy format ORYGINAŁU, z którego powstała wersja dla AI
        from .konwersja import konwertuj, mozna_konwertowac, ROBOCZY, BladKonwersji
        ext_ai = os.path.splitext(nazwa)[1].lower()
        ext_rob = ROBOCZY.get(ext_ai, ext_ai)
        if ext_rob != ext_ai:
            dane = konwertuj(dane, ext_ai, ext_rob)   # .doc/.xlsx od AI -> .docx/.ods do edycji
        uwaga_formatu = None
        orig = self._oryginal_dla_odpowiedzi(sciezka)
        cel = ext_ai
        if orig:
            cel = orig.get("format") or os.path.splitext(orig["nazwa"])[1].lower()
        # w .xlsx żółte tło komórki przeżywa konwersję (podświetlenie tekstu w komórce nie)
        wyj, licz, nieznane, pacjenci = self.przywroc_dane(dane, os.path.splitext(nazwa)[0] + ext_rob,
                                                           tlo_komorki=(cel == ".xlsx"))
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
        pid = None
        m = re.search(r"PACJENT_(\d{4,5})", os.path.relpath(sciezka, self.kat_od_ai))
        if m and m.group(1) in self.dane["osoby"]:
            pid = m.group(1)
        elif pacjenci:
            pid = pacjenci.most_common(1)[0][0]
        nowa_nazwa = RX_TOKEN.sub(lambda mm: (self.dane["tokeny"].get("[" + mm.group(1).upper() + "]") or
                                              {"wartosc": mm.group(0)})["wartosc"], nazwa)
        nowa_nazwa = bezpieczna_nazwa(nowa_nazwa)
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
