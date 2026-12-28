# -*- coding: utf-8 -*-
"""Anonimizator bez okna i bez folderów: bajty na wejściu, bajty na wyjściu, mapa znaczników tylko w pamięci.

Do wpięcia wprost w inny program (musi mieć biblioteki i modele Anonimizatora) albo przez api.py.
Na dysk trafiają wyłącznie pliki robocze LibreOffice i odczytu skanów, w folderach sprzątanych przez tymczasowe.py."""

import os
import secrets
import tempfile
import threading
import time

from . import WERSJA, dokumenty as D, praca, proces_modeli, tymczasowe
from .konwersja import BladKonwersji
from .kontrakt import ANONIMIZACJA, PSEUDONIMIZACJA, BladAnonimizatora, BrakZestawu, Plik, Przerwano, Wynik
from .pdf import BladPDF
from .silnik import POWODY_ODMOWY, ZDANIE_DLA_AI
from .tryby import FOLDER_ANON, SilnikAnonimowy, SilnikBezSejfu

WAZNE_S = 24 * 3600
PROB_UKRYCIA = 2
CZYTELNE = (BladPDF, BladKonwersji, D.BladOdczytu)      # komunikaty pisane dla użytkownika, bez treści dokumentu


class _WPamieci:
    """Silnik bez sejfu, który nie zakłada folderów, a wyniki oddaje jako bajty."""

    def __init__(self):
        self.wyniki = {}
        # ścieżka tylko z nazwy: silnik układa względem niej nazwy wyników, folder nigdy nie powstaje
        super().__init__(os.path.join(tempfile.gettempdir(), "anon_ram_" + secrets.token_hex(8)))

    def _foldery(self):
        pass

    def _zapisz_wynik(self, sciezka, dane):
        self.wyniki[sciezka] = dane

    def zapomnij_tresc(self):
        """Dokumenty znikają, zostaje sama mapa znaczników."""
        self._pamiec.clear()
        self.wyniki.clear()


class _Pseudonimy(_WPamieci, SilnikBezSejfu):
    pass


class _Anonimowe(_WPamieci, SilnikAnonimowy):
    numer = 1

    def _miejsce_wyniku(self, a):
        return FOLDER_ANON, f"dokument_{self.numer:03d}"


class _Zestaw:
    def __init__(self, wlasciciel):
        self.silnik, self.wlasciciel = _Pseudonimy(), wlasciciel
        self.kiedy, self.b = time.monotonic(), threading.Lock()


def _nic(_zdarzenie):
    pass


class Anonimizator:
    def __init__(self, wazne_s=WAZNE_S):
        self.wazne_s = wazne_s
        self._zestawy, self._b = {}, threading.Lock()
        self._zamiana = threading.Lock()        # modele i karta są wspólne: jedna zamiana naraz
        self._koniec = threading.Event()
        tymczasowe.sprzataj()                   # pliki robocze po awarii poprzedniego uruchomienia
        proces_modeli.rozgrzej(karta=False)
        threading.Thread(target=self._pilnuj, daemon=True).start()

    # ---------- zestawy ----------
    def _pilnuj(self):
        while not self._koniec.wait(min(60, self.wazne_s)):
            self._usun_stare()

    def _usun_stare(self):
        with self._b:
            for k in [k for k, z in self._zestawy.items() if time.monotonic() - z.kiedy >= self.wazne_s]:
                del self._zestawy[k]

    def _zestaw(self, id_, wlasciciel):
        self._usun_stare()
        with self._b:
            z = self._zestawy.get(id_)
        if z is None or z.wlasciciel != wlasciciel:
            raise BrakZestawu("Danych tej rozmowy nie ma już w pamięci Anonimizatora, więc nie da się ich przywrócić. "
                              "Zrób pseudonimizację jeszcze raz z oryginałów.")
        return z

    def zapomnij(self, zestaw, wlasciciel=""):
        """Koniec rozmowy: mapa znika. Zwraca, czy zestaw istniał."""
        with self._b:
            z = self._zestawy.get(zestaw)
            if z is None or z.wlasciciel != wlasciciel:
                return False
            del self._zestawy[zestaw]
        return True

    def zamknij(self):
        self._koniec.set()
        with self._b:
            self._zestawy.clear()
        proces_modeli.zamknij()

    def stan(self):
        self._usun_stare()
        return {"wersja": WERSJA, "modele": proces_modeli.gotowe(), "pracuje": self._zamiana.locked(),
                "zestawy": len(self._zestawy), "wejscie": list(D.OBSLUGIWANE), "powrot": list(D.OD_AI)}

    # ---------- zamiana ----------
    def zamien(self, pliki, tryb, zestaw=None, wlasciciel="", postep=None, stop=None):
        """zestaw: numer z wcześniejszej pseudonimizacji tej samej rozmowy – nowe pliki dostają te same znaczniki."""
        if tryb not in (ANONIMIZACJA, PSEUDONIMIZACJA):
            raise BladAnonimizatora("Nieznany tryb: ma być anonimizacja albo pseudonimizacja.")
        if zestaw and tryb == ANONIMIZACJA:
            raise BladAnonimizatora("Anonimizacja nie zostawia mapy, więc nie przyjmuje zestawu.")
        if not pliki:
            raise BladAnonimizatora("Nie ma żadnego pliku.")
        postep = postep or _nic
        z = self._zestaw(zestaw, wlasciciel) if zestaw else _Zestaw(wlasciciel) if tryb == PSEUDONIMIZACJA else None
        s = z.silnik if z else _Anonimowe()
        with praca.z_zatrzymaniem(stop):
            self._czekaj_na_kolej(postep, len(pliki))
            blokada = z.b if z else threading.Lock()
            try:
                with blokada, proces_modeli.w_uzyciu():
                    try:
                        postep({"etap": "modele", "nr": 0, "razem": len(pliki), "procent": 0, "opis": "Przygotowuję modele."})
                        proces_modeli.wez_karte()
                        wyniki = [self._zamien_jeden(s, k, len(pliki), nazwa, dane, postep)
                                  for k, (nazwa, dane) in enumerate(pliki)]
                    finally:
                        s.zapomnij_tresc()
            except proces_modeli.BrakModeli:
                raise BladAnonimizatora("Modele wykrywania nie działają, więc żaden plik nie został przetworzony.") from None
            finally:
                proces_modeli.zwolnij_karte()     # czekanie na odpowiedź modelu nie może zajmować karty
                self._zamiana.release()
        if not z or not zestaw and all(w.dane is None for w in wyniki):
            return Wynik(wyniki)
        if not zestaw:
            zestaw = secrets.token_hex(16)
            with self._b:
                self._zestawy[zestaw] = z
        return Wynik(wyniki, zestaw, ZDANIE_DLA_AI)

    def _czekaj_na_kolej(self, postep, razem):
        if self._zamiana.acquire(blocking=False):
            return
        postep({"etap": "kolejka", "nr": 0, "razem": razem, "procent": 0, "opis": "Czekam na koniec poprzedniej pracy."})
        while not self._zamiana.acquire(timeout=0.2):
            praca.sprawdz_stop()

    @staticmethod
    def _zamien_jeden(s, k, razem, nazwa, dane, postep):
        def zglos(etap, czesc, opis):
            praca.sprawdz_stop()
            postep({"etap": etap, "nr": k + 1, "razem": razem, "procent": int(100 * (k + czesc) / razem), "opis": opis})

        nazwa = os.path.basename(nazwa.replace("\\", "/"))
        if not nazwa.lower().endswith(D.OBSLUGIWANE):
            return Plik(k, powod="Tego formatu nie obsługuję. Przyjmuję: " + ", ".join(D.OBSLUGIWANE) + ".")
        zglos("odczyt", 0, "Czytam plik.")
        try:
            fid = s.importuj_dane(dane, nazwa, lambda opis: zglos("odczyt", 0.1, opis))[0]
            p = s.dane["pliki"][fid]
            p["sha256"] = None      # ten sam plik przysłany drugi raz ma dać drugi wynik
            zglos("wykrywanie", 0.4, "Szukam danych osobowych.")
            a = s.analizuj(fid)
            for i in a.pytania:
                a.uwagi.append(f"{a.osoby[i].nazwa}: przyjęto, że to ta sama osoba co w innym pliku "
                               "(nie potwierdza tego PESEL ani data urodzenia).")
            zglos("zapis", 0.8, "Ukrywam dane i sprawdzam wynik.")
            s.numer = k + 1
            st, _wzgl, lista = s.zatwierdz(a)
            for _ in range(PROB_UKRYCIA):       # to, co w oknie robi „Ukryj to i zapisz”
                if st != "wyciek" or a.wymuszone.issuperset(lista):
                    break
                zglos("zapis", 0.9, "Kontrola znalazła pozostałe dane, ukrywam je.")
                a.wymus(lista)
                st, _wzgl, lista = s.zatwierdz(a)
        except (Przerwano, proces_modeli.BrakModeli):
            raise
        except CZYTELNE as e:
            return Plik(k, powod=str(e))
        except Exception as e:      # treść wyjątku może cytować dokument, więc wychodzi sam rodzaj
            return Plik(k, powod=f"Nie udało się przetworzyć pliku, może być uszkodzony ({type(e).__name__}).")
        if st != "gotowy":
            return Plik(k, powod=POWODY_ODMOWY[st].rstrip(": ") + ". Plik nie powstał.", uwagi=list(lista))
        uwagi = list(a.uwagi)
        if p.get("usuniete_grafiki"):
            uwagi.append(f"Usunięte obrazy: {p['usuniete_grafiki']}.")
        return Plik(k, os.path.basename(p["dla_ai"]), s.wyniki.pop(s.sciezka_wyniku(p)), uwagi=uwagi)

    # ---------- powrót ----------
    def przywroc(self, pliki, zestaw, wlasciciel="", postep=None, stop=None):
        """Pliki od modelu -> pliki z danymi. Odpowiedź z czatu podaje się jako plik .md lub .txt. Zestaw zostaje."""
        if not pliki:
            raise BladAnonimizatora("Nie ma żadnego pliku.")
        z, postep, wyniki = self._zestaw(zestaw, wlasciciel), postep or _nic, []
        with praca.z_zatrzymaniem(stop), z.b:
            for k, (nazwa, dane) in enumerate(pliki):
                praca.sprawdz_stop()
                postep({"etap": "przywracanie", "nr": k + 1, "razem": len(pliki), "procent": int(100 * k / len(pliki)),
                        "opis": "Przywracam dane."})
                wyniki.append(self._przywroc_jeden(z.silnik, k, nazwa, dane))
        return Wynik(wyniki, zestaw)

    @staticmethod
    def _przywroc_jeden(s, k, nazwa, dane):
        nazwa = os.path.basename(nazwa.replace("\\", "/"))
        if not nazwa.lower().endswith(D.OD_AI):
            return Plik(k, powod="W tym formacie nie przywrócę danych. Przyjmuję: " + ", ".join(D.OD_AI) + ".")
        try:
            orig = s._oryginal_dla_odpowiedzi(os.path.join(s.kat_od_ai, nazwa))
            wyj, _n, nowa, licz, nieznane, _pacjenci, uwaga = s.odtworz(dane, nazwa, orig)
        except CZYTELNE as e:
            return Plik(k, powod=str(e))
        except Exception as e:
            return Plik(k, powod=f"Nie udało się odczytać pliku, może być uszkodzony ({type(e).__name__}).")
        if nieznane and not licz:
            return Plik(k, powod="Znaczniki w tym pliku nie pochodzą z tej rozmowy.", nieznane=nieznane)
        uwagi = [uwaga] if uwaga else []
        if not licz:
            uwagi.append("W pliku nie było znaczników, więc nic nie zmieniono.")
        if nieznane:
            uwagi.append("Znaczniki bez odpowiednika, zostały w tekście: " + ", ".join(nieznane))
        return Plik(k, nowa, wyj, uwagi=uwagi, nieznane=nieznane)
