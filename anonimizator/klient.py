# -*- coding: utf-8 -*-
"""Klient API o tych samych metodach co bez_okna.Anonimizator (opis w kontrakt.py). Sama biblioteka standardowa,
więc inny program może skopiować folder z plikami: __init__.py, kontrakt.py, klient.py, tymczasowe.py.

    a = Anonimizator([r"...\\Anonimizator.exe"])        # sam uruchamia program przy pierwszym użyciu
    a = Anonimizator(port=8771, klucz="...")           # łączy się z już działającym"""

import base64
import http.client
import json
import os
import secrets
import subprocess
import tempfile
import threading
import time

from . import tymczasowe
from .kontrakt import BladAnonimizatora, BrakZestawu, Plik, Przerwano, Wynik

START_S = 90
CISZA_S = 60        # serwer odzywa się co sekundę
NIE_DZIALA = "Anonimizator nie odpowiada."


class Anonimizator:
    def __init__(self, polecenie=None, port=None, klucz=None, srodowisko=None):
        """polecenie: lista, np. [exe] albo [python, start.pyw]; srodowisko: zmienne dla procesu (domyślnie bieżące)."""
        if bool(polecenie) == bool(port and klucz):
            raise ValueError("Podaj polecenie albo port i klucz.")
        self._polecenie, self._srodowisko = polecenie, srodowisko
        self._port, self._klucz, self._proces, self._b = port, klucz, None, threading.Lock()

    # ---------- proces ----------
    def _uruchom(self):
        with self._b:
            if not self._polecenie or self._proces and self._proces.poll() is None:
                return
            if self._proces:
                tymczasowe.sprzataj()       # poprzedni padł: jego pliki robocze znikają od razu
            klucz = secrets.token_hex(32)
            srod = {**(os.environ if self._srodowisko is None else self._srodowisko), "ANONIMIZATOR_KLUCZ": klucz,
                    "PYINSTALLER_RESET_ENVIRONMENT": "1"}       # gdy oba programy są z PyInstallera
            with tempfile.TemporaryDirectory(prefix="anon_start_") as kat:
                plik = os.path.join(kat, "start.json")
                try:
                    p = subprocess.Popen([*self._polecenie, "--api", "--plik", plik, "--rodzic", str(os.getpid())], env=srod,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except OSError:
                    raise BladAnonimizatora("Nie udało się uruchomić Anonimizatora.") from None
                koniec = time.monotonic() + START_S
                while not os.path.isfile(plik):
                    if p.poll() is not None or time.monotonic() > koniec:
                        p.kill()
                        raise BladAnonimizatora("Nie udało się uruchomić Anonimizatora.")
                    time.sleep(0.05)
                with open(plik, encoding="utf-8") as f:
                    self._port = json.load(f)["port"]
            self._proces, self._klucz = p, klucz

    def zamknij(self):
        """Kończy program, który ten klient uruchomił. Z cudzym tylko się rozłącza."""
        with self._b:
            p, self._proces = self._proces, None
            if not p:
                return
            try:
                self._zapytaj("POST", "/v1/koniec")
                p.wait(15)
            except (BladAnonimizatora, subprocess.TimeoutExpired):
                p.kill()
                p.wait()
        tymczasowe.sprzataj()

    # ---------- zapytania ----------
    def _polacz(self, metoda, sciezka, cialo=None):
        p = http.client.HTTPConnection("127.0.0.1", self._port, timeout=CISZA_S)
        try:
            p.request(metoda, sciezka, None if cialo is None else json.dumps(cialo).encode(),
                      {"Authorization": "Bearer " + self._klucz})
            r = p.getresponse()
            if r.status != 200:
                raise BladAnonimizatora(json.loads(r.read())["blad"])
            return p, r
        except (OSError, http.client.HTTPException, ValueError, KeyError):
            p.close()
            raise BladAnonimizatora(NIE_DZIALA) from None
        except BaseException:
            p.close()
            raise

    def _zapytaj(self, metoda, sciezka, cialo=None):
        p, r = self._polacz(metoda, sciezka, cialo)
        try:
            return json.loads(r.read())
        except (OSError, http.client.HTTPException, ValueError):
            raise BladAnonimizatora(NIE_DZIALA) from None
        finally:
            p.close()

    def _strumien(self, sciezka, pliki, postep, stop, **pola):
        self._uruchom()
        pola["pliki"] = [{"nazwa": n, "dane": base64.b64encode(d).decode()} for n, d in pliki]
        p, r = self._polacz("POST", sciezka, pola)
        wyniki = []
        try:
            while True:
                linia = r.readline()
                if stop is not None and stop.is_set():
                    raise Przerwano("Zatrzymano.")      # zerwanie połączenia zatrzymuje pracę po drugiej stronie
                if not linia.endswith(b"\n"):
                    raise BladAnonimizatora("Anonimizator przerwał pracę.")
                z = json.loads(linia)
                typ = z.pop("typ")
                if typ == "postep" and postep:
                    postep(z)
                elif typ == "plik":
                    z["dane"] = None if z["dane"] is None else base64.b64decode(z["dane"])
                    wyniki.append(Plik(**z))
                elif typ == "koniec":
                    return Wynik(wyniki, z["zestaw"], z["instrukcja"])
                elif typ == "blad":
                    raise {"przerwano": Przerwano, "brak_zestawu": BrakZestawu}.get(z["kod"], BladAnonimizatora)(z["komunikat"])
        except (OSError, http.client.HTTPException, ValueError):
            raise BladAnonimizatora("Anonimizator przerwał pracę.") from None
        finally:
            r.close()
            p.close()

    def stan(self):
        self._uruchom()
        return self._zapytaj("GET", "/v1/stan")

    def zamien(self, pliki, tryb, zestaw=None, wlasciciel="", postep=None, stop=None):
        return self._strumien("/v1/zamiana", pliki, postep, stop, tryb=tryb, zestaw=zestaw, wlasciciel=wlasciciel)

    def przywroc(self, pliki, zestaw, wlasciciel="", postep=None, stop=None):
        return self._strumien("/v1/powrot", pliki, postep, stop, zestaw=zestaw, wlasciciel=wlasciciel)

    def zapomnij(self, zestaw, wlasciciel=""):
        if self._polecenie and (not self._proces or self._proces.poll() is not None):
            return False        # program nie działa, więc mapy i tak już nie ma
        return self._zapytaj("POST", "/v1/zapomnij", {"zestaw": zestaw, "wlasciciel": wlasciciel})["usunieto"]
