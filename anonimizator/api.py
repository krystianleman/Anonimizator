# -*- coding: utf-8 -*-
"""Anonimizator jako usługa HTTP bez okna: start.pyw --api (albo Anonimizator.exe --api).

    --plik ŚCIEŻKA   tu program zapisze {"port", "pid", "wersja", "klucz"}, gdy będzie gotowy; kasuje go na koniec
    --port N         stały port (domyślnie losowy wolny)
    --rodzic PID     program kończy się razem z tym procesem
Klucz podaje wywołujący w zmiennej ANONIMIZATOR_KLUCZ (nie w poleceniu, bo tam widać go w Menedżerze zadań);
bez niej program losuje klucz i wpisuje go do pliku. Nasłuch wyłącznie na 127.0.0.1. Opis: docs\\API.md"""

import argparse
import base64
import binascii
import ctypes
import hmac
import json
import os
import queue
import secrets
import threading
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import WERSJA
from .bez_okna import Anonimizator
from .kontrakt import BladAnonimizatora, BrakZestawu, Przerwano

ADRES = "127.0.0.1"
MAKS_CIALO = 800_000_000
ZYJE_S = 1.0
NA_KONIEC_S = 10


class Odmowa(Exception):
    def __init__(self, kod, komunikat):
        super().__init__(komunikat)
        self.kod = kod


class Serwer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # na Windows inny program mógłby inaczej przejąć ten port

    def __init__(self, port, klucz, rdzen=None):
        super().__init__((ADRES, port), _Obsluga)
        self.klucz, self.rdzen = klucz.encode(), rdzen or Anonimizator()
        self.prace, self.b = set(), threading.Lock()

    def handle_error(self, request, client_address):
        pass        # domyślna wersja wypisuje ślad stosu, a program bez okna nie ma dokąd

    def zakoncz(self):
        """Zatrzymuje prace i nasłuch; wolno wołać z dowolnego wątku poza pętlą serwera."""
        with self.b:
            for stop in self.prace:
                stop.set()
        self.shutdown()


class _Obsluga(BaseHTTPRequestHandler):
    timeout = 120

    def log_message(self, *a):
        pass

    def _json(self, kod, dane):
        b = json.dumps(dane, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _cialo(self):
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Odmowa(411, "Brak długości zapytania.") from None
        if not 0 <= n <= MAKS_CIALO:
            raise Odmowa(413, "Pliki są za duże.")
        try:
            c = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Odmowa(400, "Złe zapytanie.") from None
        if not isinstance(c, dict) or not all(isinstance(c.get(k) or "", str) for k in ("tryb", "zestaw", "wlasciciel")):
            raise Odmowa(400, "Złe zapytanie.")
        return c

    @staticmethod
    def _pliki(c):
        try:
            return [(str(p["nazwa"]), base64.b64decode(p["dane"], validate=True)) for p in c["pliki"]]
        except (KeyError, TypeError, ValueError, binascii.Error):
            raise Odmowa(400, "Złe zapytanie: pliki mają mieć pola nazwa i dane (base64).") from None

    def _obsluz(self, metoda):
        s, r = self.path.split("?")[0], self.server.rdzen
        try:
            # strona internetowa otwarta na tym komputerze nie może się tu dostać (także przez podmianę DNS)
            if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site") \
                    or self.headers.get("Host") != f"{ADRES}:{self.server.server_port}":
                raise Odmowa(403, "Odmowa.")
            if not hmac.compare_digest((self.headers.get("Authorization") or "").encode("latin-1", "replace"),
                                       b"Bearer " + self.server.klucz):
                raise Odmowa(401, "Zły klucz.")
            if (metoda, s) == ("GET", "/v1/stan"):
                return self._json(200, r.stan())
            if metoda == "POST":
                c = self._cialo()
                zestaw, kto = c.get("zestaw") or None, c.get("wlasciciel") or ""
                if s == "/v1/zamiana":
                    pliki = self._pliki(c)
                    return self._strumien(lambda **k: r.zamien(pliki, c.get("tryb"), zestaw, kto, **k))
                if s == "/v1/powrot":
                    pliki = self._pliki(c)
                    return self._strumien(lambda **k: r.przywroc(pliki, zestaw, kto, **k))
                if s == "/v1/zapomnij":
                    return self._json(200, {"usunieto": r.zapomnij(zestaw, kto)})
                if s == "/v1/koniec":
                    self._json(200, {"ok": True})
                    return threading.Thread(target=self.server.zakoncz).start()
            raise Odmowa(404, "Nie ma takiej funkcji.")
        except Odmowa as e:
            self._json(e.kod, {"blad": str(e)})

    def do_GET(self):
        self._obsluz("GET")

    def do_POST(self):
        self._obsluz("POST")

    def _strumien(self, operacja):
        """Zdarzenia jako linie JSON. Bez zdarzeń co sekundę idzie „zyje”; zniknięcie klienta zatrzymuje pracę."""
        zdarzenia, stop = queue.Queue(), threading.Event()

        def pracuj():
            try:
                w = operacja(postep=lambda z: zdarzenia.put({"typ": "postep", **z}), stop=stop)
                for p in w.pliki:
                    zdarzenia.put({"typ": "plik", **vars(p), "dane": None if p.dane is None else base64.b64encode(p.dane).decode()})
                zdarzenia.put({"typ": "koniec", "zestaw": w.zestaw, "instrukcja": w.instrukcja})
            except Przerwano:
                zdarzenia.put({"typ": "blad", "kod": "przerwano", "komunikat": "Zatrzymano."})
            except BrakZestawu as e:
                zdarzenia.put({"typ": "blad", "kod": "brak_zestawu", "komunikat": str(e)})
            except BladAnonimizatora as e:
                zdarzenia.put({"typ": "blad", "kod": "blad", "komunikat": str(e)})
            except BaseException as e:
                zdarzenia.put({"typ": "blad", "kod": "blad", "komunikat": f"Anonimizator trafił na błąd ({type(e).__name__})."})

        with self.server.b:
            self.server.prace.add(stop)
        watek = threading.Thread(target=pracuj, daemon=True)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            watek.start()
            while True:
                try:
                    z = zdarzenia.get(timeout=ZYJE_S)
                except queue.Empty:
                    z = {"typ": "zyje"}
                self.wfile.write(json.dumps(z, ensure_ascii=False).encode() + b"\n")
                if z["typ"] in ("koniec", "blad"):
                    return
        except OSError:
            pass
        finally:
            stop.set()
            if watek.ident:
                watek.join()
            with self.server.b:
                self.server.prace.discard(stop)


# ---------------- proces ----------------
def _dzieci_gina_ze_mna():
    """LibreOffice i odczyt skanów kończą się razem z tym procesem, także zabitym (Job Object)."""
    class Podstawowe(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("c", ctypes.c_size_t),
                    ("d", ctypes.c_size_t), ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD),
                    ("h", wintypes.DWORD)]

    class Rozszerzone(ctypes.Structure):
        _fields_ = [("podstawowe", Podstawowe), ("io", ctypes.c_uint64 * 6), ("pamiec", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    praca, opis = k.CreateJobObjectW(None, None), Rozszerzone()
    opis.podstawowe.LimitFlags = 0x2000         # KILL_ON_JOB_CLOSE; uchwyt celowo zostaje otwarty do końca procesu
    k.SetInformationJobObject(praca, 9, ctypes.byref(opis), ctypes.sizeof(opis))
    k.AssignProcessToJobObject(praca, k.GetCurrentProcess())


def _pilnuj_rodzica(pid, serwer):
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    uchwyt = k.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE; brak uchwytu = rodzica już nie ma

    def czekaj():
        if uchwyt:
            k.WaitForSingleObject(uchwyt, 0xFFFFFFFF)
        serwer.zakoncz()
    threading.Thread(target=czekaj, daemon=True).start()


def main(argumenty):
    a = argparse.ArgumentParser(prog="Anonimizator --api")
    a.add_argument("--plik")
    a.add_argument("--port", type=int, default=0)
    a.add_argument("--rodzic", type=int)
    a = a.parse_args(argumenty)
    klucz = os.environ.pop("ANONIMIZATOR_KLUCZ", "")        # pop: procesy potomne nie dostają klucza
    if not a.plik and not (a.port and klucz):
        return 2        # nikt nie dowiedziałby się, jak się połączyć
    _dzieci_gina_ze_mna()
    opis = {"port": 0, "pid": os.getpid(), "wersja": WERSJA}
    if not klucz:
        klucz = opis["klucz"] = secrets.token_hex(32)
    serwer = Serwer(a.port, klucz)
    opis["port"] = serwer.server_port
    if a.rodzic:
        _pilnuj_rodzica(a.rodzic, serwer)
    if a.plik:
        with open(a.plik + ".tmp", "w", encoding="utf-8") as f:
            json.dump(opis, f)
        os.replace(a.plik + ".tmp", a.plik)
    try:
        serwer.serve_forever(poll_interval=0.2)
    finally:
        serwer.server_close()
        serwer.rdzen.zamknij()
        if a.plik:
            try:
                os.remove(a.plik)
            except OSError:
                pass
        for _ in range(NA_KONIEC_S * 10):       # przerwane prace kasują jeszcze swoje pliki robocze
            if not serwer.prace:
                break
            threading.Event().wait(0.1)
    return 0
