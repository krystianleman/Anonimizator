# -*- coding: utf-8 -*-
"""Praca bez okna: te same scenariusze wprost (bez_okna) i przez HTTP (klient), potem sam proces usługi (dane fikcyjne).
Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_api.py"""

import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

TU = os.path.dirname(os.path.abspath(__file__))
BAZA = os.path.dirname(TU)
sys.path.insert(0, BAZA)

from docx import Document  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from anonimizator import bez_okna, dokumenty as D, klient, proces_modeli as warstwy  # noqa: E402
from anonimizator.kontrakt import ANONIMIZACJA, PSEUDONIMIZACJA, BladAnonimizatora, BrakZestawu, Przerwano  # noqa: E402
from wspolne import P_KOW, ZAKAZANE, utworz_zrodla  # noqa: E402

START = [sys.executable, os.path.join(BAZA, "start.pyw")]
WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol != "" and not warunek else ""), flush=True)


def rzuca(wyjatek, f):
    try:
        f()
    except wyjatek:
        return True
    except Exception as e:
        print("   inny wyjątek:", repr(e))
    return False


def tekst(p):
    return "" if p.dane is None else D.wszystkie_teksty_docx(p.dane) if p.nazwa.endswith(".docx") else p.dane.decode("utf-8")


def jawne(*teksty):
    return [z for t in teksty for z in ZAKAZANE if z.lower() in t.lower()]


def word(*akapity, obraz=None):
    d = Document()
    for a in akapity:
        d.add_paragraph(a)
    if obraz:
        d.add_picture(io.BytesIO(obraz))
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def png():
    b = io.BytesIO()
    Image.new("RGB", (60, 40), "navy").save(b, "PNG")
    return b.getvalue()


def skan(stron=1):
    """PDF z samymi obrazami, jak ze skanera."""
    czcionka, strony = ImageFont.truetype("arial.ttf", 44), []
    for nr in range(stron):
        o = Image.new("RGB", (1654, 2339), "white")
        for i, w in enumerate((f"Strona {nr + 1}. Opinia psychologiczna", "Pacjent: Jan Kowalski", f"PESEL {P_KOW}",
                               "Chłopiec chętnie współpracuje podczas zajęć.", "Zalecana kontrola za trzy miesiące.")):
            ImageDraw.Draw(o).text((150, 200 + 110 * i), w, "black", czcionka)
        strony.append(o)
    b = io.BytesIO()
    strony[0].save(b, "PDF", save_all=True, append_images=strony[1:], resolution=200)
    return b.getvalue()


def zrodla():
    kat = tempfile.mkdtemp(prefix="anon_test_")
    try:
        utworz_zrodla(os.path.join(kat, "z"))
        return [(n, open(os.path.join(kat, "z", n), "rb").read()) for n in sorted(os.listdir(os.path.join(kat, "z")))]
    finally:
        shutil.rmtree(kat)


def na_dysku():
    return set(os.listdir(tempfile.gettempdir()))


def karta_mb():
    r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True)
    return int(r.stdout.split()[0])


def scenariusze(opis, a):
    def spr(nazwa, warunek, szczegol=""):
        sprawdz(f"{opis}: {nazwa}", warunek, szczegol)

    przed, zdarzenia, zr = na_dysku(), [], zrodla()
    w = a.zamien(zr + [("notatka.rtf", b"x"), ("zepsuty.docx", b"to nie jest docx")], PSEUDONIMIZACJA, wlasciciel="laptop",
                 postep=zdarzenia.append)
    spr("dwa pliki gotowe, zły format i zepsuty z powodem", [p.dane is not None for p in w.pliki] == [True, True, False, False]
        and all(p.powod for p in w.pliki[2:]), w.pliki)
    spr("numery wyników zgodne z wejściem", [p.nr for p in w.pliki] == [0, 1, 2, 3])
    spr("w wynikach i nazwach brak danych", not jawne(*[p.nazwa + tekst(p) for p in w.pliki]), [tekst(p) for p in w.pliki])
    spr("jest zestaw i instrukcja dla modelu", w.zestaw and "[PACJENT_" in w.instrukcja)
    procenty = [z["procent"] for z in zdarzenia]
    spr("postęp: rośnie, ma etapy i numery plików", procenty == sorted(procenty) and {z["etap"] for z in zdarzenia}
        >= {"modele", "odczyt", "wykrywanie", "zapis"} and max(z["nr"] for z in zdarzenia) == 4, zdarzenia)
    spr("postęp bez danych i nazw plików", not jawne(json.dumps(zdarzenia, ensure_ascii=False)))

    karta = next(p for p in w.pliki if p.nazwa.endswith(".docx"))
    znacznik = "[PACJENT_" + tekst(karta).split("[PACJENT_")[1][:4] + "]"
    w2 = a.przywroc([(karta.nazwa, karta.dane), ("opinia.md", f"Opinia dla {znacznik[:-1]}:D].".encode()),
                     ("obcy.txt", b"Pacjent [PACJENT_0001] i [DANE_N0001]"), ("bez.txt", "Bez znaczników.".encode()),
                     ("opinia.pdf", b"%PDF")], w.zestaw, "laptop")
    spr("powrót: dane w dokumencie", "Jan Kowalski" in tekst(w2.pliki[0]) and P_KOW in tekst(w2.pliki[0]), w2.pliki[0].powod)
    spr("powrót: tekst z czatu z odmianą", tekst(w2.pliki[1]) == "Opinia dla Jana Kowalskiego.", tekst(w2.pliki[1]))
    spr("powrót: obce znaczniki odrzucone", w2.pliki[2].dane is None and "[PACJENT_0001]" in w2.pliki[2].nieznane, w2.pliki[2])
    spr("powrót: plik bez znaczników wraca z uwagą", w2.pliki[3].dane and w2.pliki[3].uwagi)
    spr("powrót: PDF odrzucony z powodem", w2.pliki[4].dane is None and w2.pliki[4].powod)

    w3 = a.zamien([("druga.txt", f"Pacjent: Jan Kowalski, PESEL {P_KOW}. Wizyta kontrolna.".encode())], PSEUDONIMIZACJA,
                  zestaw=w.zestaw, wlasciciel="laptop")
    spr("dołożony plik: ten sam zestaw i znacznik, nowa nazwa", w3.zestaw == w.zestaw and znacznik in tekst(w3.pliki[0])
        and w3.pliki[0].nazwa not in [p.nazwa for p in w.pliki], w3.pliki)
    spr("cudzy zestaw niedostępny", rzuca(BrakZestawu, lambda: a.przywroc([("a.txt", b"x")], w.zestaw, "inny"))
        and not a.zapomnij(w.zestaw, "inny"))
    inny = a.zamien([zr[0]], PSEUDONIMIZACJA)
    obcy = a.przywroc([(karta.nazwa, karta.dane)], inny.zestaw).pliki[0]
    spr("znaczniki z innej rozmowy nie dają danych", not jawne(obcy.nazwa + tekst(obcy)), obcy)
    spr("zapomnij: zestawu nie ma", a.zapomnij(w.zestaw, "laptop")
        and rzuca(BrakZestawu, lambda: a.przywroc([("a.txt", b"x")], w.zestaw, "laptop")))
    a.zapomnij(inny.zestaw)

    w4 = a.zamien(zr + [zr[0]], ANONIMIZACJA)
    spr("anonimizacja: bez zestawu, różne nazwy, brak danych", w4.zestaw is None and len({p.nazwa for p in w4.pliki}) == 3
        and all(p.dane for p in w4.pliki) and not jawne(*[p.nazwa + tekst(p) for p in w4.pliki]), w4.pliki)
    w5 = a.zamien([("x.docx", word("Pacjent: Jan Kowalski", "Badanie w normie.", obraz=png()))], ANONIMIZACJA)
    spr("obraz usunięty i zgłoszony", w5.pliki[0].dane and not D.obiekty_w_pliku(w5.pliki[0].dane, "x.docx")
        and "Usunięte obrazy: 1." in w5.pliki[0].uwagi, w5.pliki[0])
    spr("zły tryb i pusta lista odrzucone", rzuca(BladAnonimizatora, lambda: a.zamien(zr, "cos"))
        and rzuca(BladAnonimizatora, lambda: a.zamien([], ANONIMIZACJA)))

    zdarzenia, stop = [], threading.Event()
    w6 = a.zamien([("skan.pdf", skan())], PSEUDONIMIZACJA, postep=zdarzenia.append)
    t = tekst(w6.pliki[0])
    spr("skan: odczytany, ukryty, z uwagą i postępem odczytu", "współpracuje" in t and not jawne(t) and w6.pliki[0].uwagi
        and any("skan" in z["opis"].lower() for z in zdarzenia), (t, w6.pliki[0].powod, zdarzenia))
    a.zapomnij(w6.zestaw)

    def zatrzymaj(z):
        if "skan" in z["opis"].lower():
            stop.set()
    t0 = time.monotonic()
    spr("zatrzymanie w trakcie odczytu skanu", rzuca(Przerwano, lambda: a.zamien([("s.pdf", skan(6))], ANONIMIZACJA,
                                                                                postep=zatrzymaj, stop=stop))
        and time.monotonic() - t0 < 30, time.monotonic() - t0)
    koniec = time.monotonic() + 15
    while (na_dysku() - przed or a.stan()["pracuje"]) and time.monotonic() < koniec:
        time.sleep(0.2)
    s = a.stan()
    spr("po wszystkim: nic na dysku, żadnych zestawów, program wolny", not na_dysku() - przed and not s["zestawy"]
        and not s["pracuje"], (na_dysku() - przed, s))


def test_wprost():
    a = bez_okna.Anonimizator()
    scenariusze("wprost", a)

    # kontrola znajduje daną, której modele nie wskazały: program sam ją ukrywa
    zwykla = bez_okna._Pseudonimy.analizuj

    def slepe(self, fid):
        x = zwykla(self, fid)
        x.ids = []
        x.reczne.append(("Zapiecek Dolny", None))
        return x
    d = Document()
    d.add_paragraph("Pacjent: Jan Kowalski")
    d.add_paragraph("Zapiecek")
    d.add_paragraph("Dolny od lat.")
    b = io.BytesIO()
    d.save(b)
    bez_okna._Pseudonimy.analizuj = slepe
    try:
        zd = []
        w = a.zamien([("x.docx", b.getvalue())], PSEUDONIMIZACJA, postep=zd.append)
    finally:
        bez_okna._Pseudonimy.analizuj = zwykla
    sprawdz("wyciek ukryty bez pytania", w.pliki[0].dane and "Zapiecek" not in tekst(w.pliki[0])
            and any("pozostałe" in z["opis"] for z in zd), (w.pliki[0], zd))
    a.zapomnij(w.zestaw)

    # dwie rozmowy naraz
    wyn, blokuj = {}, [threading.Thread(target=lambda k=k: wyn.update({k: a.zamien(zrodla(), PSEUDONIMIZACJA, wlasciciel=k)}))
                       for k in "ab"]
    [x.start() for x in blokuj]
    [x.join() for x in blokuj]
    sprawdz("dwie rozmowy naraz: osobne zestawy, oba wracają", wyn["a"].zestaw != wyn["b"].zestaw and all(
        "Jan Kowalski" in tekst(a.przywroc([(p.nazwa, p.dane) for p in wyn[k].pliki], wyn[k].zestaw, k).pliki[0]) for k in "ab"))
    a.zamknij()

    # karta
    if warstwy.wez_karte() == "karta":
        zajete = karta_mb()
        warstwy.zwolnij_karte()
        time.sleep(1)
        wolne = karta_mb()
        print(f"   karta: z modelem {zajete} MB, po zwolnieniu {wolne} MB")
        sprawdz("karta oddana po pracy i brana ponownie", wolne < zajete - 200 and warstwy.wez_karte() == "karta", (zajete, wolne))
        warstwy.zwolnij_karte()
    else:
        print("   POMINIĘTO: brak karty NVIDIA")

    krotki = bez_okna.Anonimizator(wazne_s=2)
    w = krotki.zamien([("a.txt", b"Pacjent: Jan Kowalski")], PSEUDONIMIZACJA)
    time.sleep(4.5)
    sprawdz("zestaw po czasie znika sam", not krotki._zestawy and rzuca(BrakZestawu, lambda: krotki.przywroc([("a.txt", b"x")], w.zestaw)))
    krotki.zamknij()


def zapytaj(port, sciezka="/v1/stan", metoda="GET", cialo=None, **nagl):
    p = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        p.request(metoda, sciezka, cialo, nagl)
        return p.getresponse().status
    finally:
        p.close()


def czekaj(warunek, ile=20):
    koniec = time.monotonic() + ile
    while not warunek() and time.monotonic() < koniec:
        time.sleep(0.1)
    return warunek()


def test_http():
    a = klient.Anonimizator(START)
    scenariusze("HTTP", a)
    port, klucz, proces = a._port, "Bearer " + a._klucz, a._proces
    sprawdz("HTTP: bez klucza i ze złym odmowa", zapytaj(port) == 401 and zapytaj(port, Authorization="Bearer x") == 401)
    sprawdz("HTTP: strona internetowa i cudza nazwa hosta odrzucone", zapytaj(port, Authorization=klucz, Origin="http://a.pl") == 403
            and zapytaj(port, Authorization=klucz, Host=f"zla.pl:{port}") == 403)
    sprawdz("HTTP: zła funkcja 404, złe ciało 400", zapytaj(port, "/v1/x", Authorization=klucz) == 404
            and zapytaj(port, "/v1/zamiana", "POST", b"[]", Authorization=klucz) == 400
            and zapytaj(port, "/v1/zamiana", "POST", b'{"pliki":[{"nazwa":"a.txt","dane":"@"}]}', Authorization=klucz) == 400)
    ip = socket.gethostbyname(socket.gethostname())
    with socket.socket() as g:
        g.settimeout(3)
        sprawdz("HTTP: niedostępny z sieci", ip.startswith("127.") or g.connect_ex((ip, port)) != 0, ip)
    a.zamknij()
    sprawdz("HTTP: zamknij kończy proces", proces.poll() is not None)

    # zabity w trakcie odczytu skanu: potomkowie giną, a resztki sprząta następny start
    przed = na_dysku()
    k = klient.Anonimizator(START)
    k.stan()
    blad = []

    def zabij(z):
        if "skan" in z["opis"].lower() and not blad:
            blad.append(na_dysku() - przed)
            k._proces.kill()
    sprawdz("zabity w trakcie: klient dostaje błąd", rzuca(BladAnonimizatora, lambda: k.zamien([("s.pdf", skan(6))], ANONIMIZACJA, postep=zabij))
            and blad)
    k.stan()
    sprawdz("po ponownym starcie nie ma plików roboczych", czekaj(lambda: not na_dysku() - przed), na_dysku() - przed)
    sprawdz("po ponownym starcie działa dalej", k.zamien([("a.txt", b"Pacjent: Jan Kowalski")], ANONIMIZACJA).pliki[0].dane)
    k.zamknij()

    # rodzic znika bez pożegnania
    kod = ("import sys,os; sys.path.insert(0, sys.argv[1]); from anonimizator.klient import Anonimizator; "
           "a = Anonimizator(sys.argv[2:]); a.stan(); print(a._proces.pid, a._port, flush=True); os._exit(1)")
    r = subprocess.run([sys.executable, "-c", kod, BAZA, *START], capture_output=True, text=True, timeout=120)
    port = int(r.stdout.split()[1])

    def zamkniety():
        with socket.socket() as g:
            g.settimeout(0.5)
            return g.connect_ex(("127.0.0.1", port)) != 0
    sprawdz("koniec programu nadrzędnego kończy usługę", czekaj(zamkniety), r.stderr[-300:])

    # samodzielnie: klucz i port z pliku
    kat = tempfile.mkdtemp(prefix="anon_test_")
    plik = os.path.join(kat, "api.json")
    p = subprocess.Popen([*START, "--api", "--plik", plik])
    try:
        czekaj(lambda: os.path.isfile(plik), 60)
        with open(plik, encoding="utf-8") as f:
            o = json.load(f)
        s = klient.Anonimizator(port=o["port"], klucz=o["klucz"])
        sprawdz("samodzielnie: klucz z pliku działa", s.zamien([("a.txt", b"Pacjent: Jan Kowalski")], ANONIMIZACJA).pliki[0].dane)
        s.zamknij()
        sprawdz("samodzielnie: rozłączenie klienta nie zamyka usługi", p.poll() is None and s.stan()["wersja"])
        zapytaj(o["port"], "/v1/koniec", "POST", b"{}", Authorization="Bearer " + o["klucz"])
        sprawdz("samodzielnie: koniec zamyka usługę i kasuje plik z kluczem", czekaj(lambda: p.poll() == 0) and not os.path.exists(plik))
    finally:
        if p.poll() is None:
            p.kill()
        shutil.rmtree(kat, ignore_errors=True)
    r = subprocess.run([*START, "--api"], timeout=60)
    sprawdz("bez pliku, portu i klucza nie startuje", r.returncode == 2, r.returncode)
    lekki = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import anonimizator.klient; "
                            "print([m for m in ('docx','spacy','lxml','tkinter') if m in sys.modules])", BAZA], capture_output=True, text=True)
    sprawdz("klient nie wciąga bibliotek Anonimizatora", lekki.stdout.strip() == "[]", lekki.stdout + lekki.stderr)


if __name__ == "__main__":
    test_wprost()
    test_http()
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    sys.exit(0 if all(WYNIKI) else 1)
