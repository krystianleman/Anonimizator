# -*- coding: utf-8 -*-
"""Reset hasła po 24 h: sztuczny zegar, atrapa autostartu. Uruchom: porownanie\\uruchom.cmd testy\\test_reset.py"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anonimizator import reset as R  # noqa: E402
from anonimizator.silnik import Silnik, FOLDER_SEJF  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


class Atrapa:
    wlaczony, uruchomien = False, 0

    def wlacz(self):
        self.wlaczony = True

    def wylacz(self):
        self.wlaczony = False

    def uruchom(self):
        self.uruchomien += 1


class Zegar:
    t = 1000.0

    def __call__(self):
        return self.t


def nowy_straznik(r, z):
    g = R.Straznik(r, z)
    g.pokazane, g.zakonczony = [], False
    g.okienko = lambda tekst, koncowe=False: g.pokazane.append((r.stan()["sekundy"] / R.GODZINA, koncowe))
    g.koniec = lambda: setattr(g, "zakonczony", True)
    g.root.after = lambda *_a: None
    return g


def biegnij(g, z, godziny):
    for _ in range(int(godziny * R.GODZINA / R.TIK)):
        z.t += R.TIK
        g.tik()


def main():
    baza = tempfile.mkdtemp(prefix="anon_reset_")
    try:
        folder = os.path.join(baza, "dok")
        os.makedirs(folder)
        s = Silnik(folder)
        s.zaloz("Testowe-Haslo-123!")
        s.zablokuj()
        a, z = Atrapa(), Zegar()
        r = R.Reset(os.path.join(baza, "appdata"), a)

        sprawdz("bez resetu: brak stanu", r.pozostalo(folder) is None and not r.gotowy(folder))
        r.rozpocznij(folder)
        sprawdz("start: autostart włączony, strażnik uruchomiony", a.wlaczony and a.uruchomien == 1)
        sprawdz("start: pozostało 24 h", r.pozostalo(folder) == R.CZAS_RESETU)
        sprawdz("reset dotyczy tylko swojego folderu", r.pozostalo(folder + "x") is None)

        g = nowy_straznik(r, z)
        biegnij(g, z, 6)
        sprawdz("po 6 h brak okienka", g.pokazane == [], str(g.pokazane))
        z.t += 9 * R.GODZINA           # uśpienie: jedna długa przerwa
        g.tik()
        sprawdz("uśpienie (9 h przerwy) się nie liczy", r.pozostalo(folder) == 18 * R.GODZINA,
                str(r.pozostalo(folder)))
        g = nowy_straznik(r, z)        # wyłączenie komputera: nowy strażnik, licznik z pliku
        biegnij(g, z, 2)
        sprawdz("po restarcie liczy dalej; okienko po 7 h", [h for h, _ in g.pokazane] == [7.0], str(g.pokazane))
        sprawdz("przed 24 h nie można odłożyć sejfu", not r.gotowy(folder))
        try:
            R.odloz_sejf(r, folder)
            odlozony = True
        except RuntimeError:
            odlozony = False
        sprawdz("odłożenie przed czasem odrzucone", not odlozony and s.istnieje())
        biegnij(g, z, 16)
        sprawdz("okienka po 7, 14, 21 h i końcowe po 24 h",
                g.pokazane == [(7.0, False), (14.0, False), (21.0, False), (24.0, True)], str(g.pokazane))
        sprawdz("po 24 h: autostart usunięty, stan „gotowy”", not a.wlaczony and r.gotowy(folder))
        ile = a.uruchomien
        r.wznow_straznika()
        sprawdz("po 24 h program nie wznawia strażnika", a.uruchomien == ile)

        cel = R.odloz_sejf(r, folder)
        sprawdz("stary sejf przemianowany, nie skasowany",
                os.path.isfile(os.path.join(cel, "rejestr.bin")) and os.path.basename(cel).startswith("_stary_sejf_"))
        sprawdz("po dokończeniu brak stanu i autostartu", r.stan() is None and not a.wlaczony)
        n = Silnik(folder)
        sprawdz("nowy sejf do założenia", not n.istnieje())
        n.zaloz("Inne-Haslo-456789!")
        sprawdz("nowy sejf pusty, numery znaczników od losowego miejsca",
                n.dane["pliki"] == {} and n.dane["licznik_n"] >= 10000)
        n.zablokuj()
        os.rename(os.path.join(folder, FOLDER_SEJF), os.path.join(folder, "x"))

        # anulowanie
        r.rozpocznij(folder)
        g = nowy_straznik(r, z)
        biegnij(g, z, 1)
        r.anuluj()
        sprawdz("anulowanie: autostart usunięty", not a.wlaczony and r.stan() is None)
        biegnij(g, z, R.TIK / R.GODZINA)
        sprawdz("strażnik po anulowaniu kończy pracę i nie odtwarza stanu", g.zakonczony and r.stan() is None)
        r.rozpocznij(folder)
        sprawdz("ponowny reset liczy od zera", r.pozostalo(folder) == R.CZAS_RESETU)

        with open(r.plik, "w") as f:
            f.write("{zepsuty")
        sprawdz("uszkodzony plik stanu = brak resetu", r.stan() is None and not r.gotowy(folder))

        t1 = R.zegar()
        sprawdz("zegar systemowy (bez uśpienia) działa", t1 > 0 and R.zegar() >= t1)
        sprawdz("polecenie strażnika ma --straznik", R.polecenie_straznika()[-1] == "--straznik")

        # prawdziwy wpis autostartu pod próbną nazwą
        import winreg
        R.NAZWA_AUTOSTARTU = "AnonimizatorResetTEST"
        R.Autostart().wlacz()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, R.KLUCZ_RUN) as k:
            wart = winreg.QueryValueEx(k, R.NAZWA_AUTOSTARTU)[0]
        R.Autostart().wylacz()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, R.KLUCZ_RUN) as k:
                winreg.QueryValueEx(k, R.NAZWA_AUTOSTARTU)
            zostal = True
        except FileNotFoundError:
            zostal = False
        sprawdz("wpis autostartu powstaje i znika", "--straznik" in wart and not zostal, wart)
    finally:
        shutil.rmtree(baza, ignore_errors=True)
    print(f"\nWYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    return 0 if all(WYNIKI) else 1


if __name__ == "__main__":
    sys.exit(main())
