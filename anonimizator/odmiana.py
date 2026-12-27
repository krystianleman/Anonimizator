# -*- coding: utf-8 -*-
"""Uproszczona odmiana polskich imion i nazwisk przez przypadki.
Celowo generuje NADMIAR form (lepiej ukryć za dużo niż za mało).
Przypadki: M D C B N Ms W."""

from .imiona import slownik, MESKIE_NA_A

PRZYPADKI = ("M", "D", "C", "B", "N", "Ms", "W")


def _pusty():
    return {p: set() for p in PRZYPADKI}


def tytul(s: str) -> str:
    """'KOWALSKA-NOWAK' -> 'Kowalska-Nowak'."""
    return "-".join(c[:1].upper() + c[1:].lower() for c in s.split("-"))


# --- miejscownik rzeczowników (końcówki tematu) ---
_MS_M = [("r", "rze"), ("ł", "le"), ("t", "cie"), ("d", "dzie"), ("st", "ście"),
         ("sł", "śle"), ("zd", "ździe")]
_MS_K = [("k", "ce"), ("g", "dze"), ("r", "rze"), ("ł", "le"), ("t", "cie"), ("d", "dzie"),
         ("ch", "sze"), ("st", "ście")]


def _ms(temat, tabela):
    wynik = {temat + "ie", temat + "u"}
    for kon, zam in tabela:
        if temat.endswith(kon):
            wynik.add(temat[: -len(kon)] + zam)
    return wynik


def _m_rzeczownik(base):
    """Męski rzeczownik zakończony spółgłoską: Jan, Marek, Paweł, Nowak, Wróbel, Malec."""
    f = _pusty()
    f["M"].add(base)
    f["W"].add(base)
    tematy = {base}
    if len(base) > 3 and base.endswith("ek"):
        tematy.add(base[:-2] + "k")
    if base.endswith("eł"):
        tematy.add(base[:-2] + "ł")
    if base.endswith("iec"):
        tematy.add(base[:-3] + "c")
    elif base.endswith("ec"):
        tematy.add(base[:-2] + "c")
    if base.endswith("el"):
        tematy.add(base[:-2] + "l")
    for t in tematy:
        f["D"].add(t + "a")
        f["B"].add(t + "a")
        f["C"].add(t + "owi")
        f["N"].add(t + ("iem" if t[-1] in "kg" else "em"))
        f["Ms"] |= _ms(t, _MS_M)
        f["W"] |= _ms(t, _MS_M)
    return f


def _m_przymiotnik(base):
    """Kowalski, Jerzy, Antoni, Biały."""
    f = _pusty()
    f["M"].add(base)
    f["W"].add(base)
    if base.endswith("i"):
        r = base
        f["D"].add(r + "ego"); f["B"].add(r + "ego")
        f["C"].add(r + "emu")
        f["N"].add(r + "m"); f["Ms"].add(r + "m")
    else:  # -y
        r = base[:-1]
        f["D"].add(r + "ego"); f["B"].add(r + "ego")
        f["C"].add(r + "emu")
        f["N"].add(r + "ym"); f["Ms"].add(r + "ym")
    return f


_MIEKKIE = ("si", "zi", "ci", "ni")


def _k_rzeczownik(base):
    """Rzeczownik na -a: Anna, Maria, Agnieszka, Kuba, Zaręba."""
    f = _pusty()
    f["M"].add(base)
    t = base[:-1]
    if t.endswith("i"):  # Maria, Julia
        f["D"].add(t + "i"); f["C"].add(t + "i"); f["Ms"].add(t + "i")
    else:
        d = t + ("i" if t[-1:] in ("k", "g", "l", "j") else "y")
        f["D"].add(d)
        c = _ms(t, _MS_K) - {t + "u"}
        if t[-1:] in ("l", "j"):
            c.add(t + "i")
        if t.endswith(("sz", "cz", "rz", "ż", "c")):
            c.add(t + "y")
        f["C"] |= c
        f["Ms"] |= c
    f["B"].add(t + "ę")
    f["N"].add(t + "ą")
    f["W"].add(t + "o")
    if t.endswith(_MIEKKIE):    # Zosia, Kasia, Ania: Zosi, Zosiu
        for p in ("D", "C", "Ms"):
            f[p].add(t)
        f["W"].add(t + "u")
    return f


def _k_przymiotnik(base):
    """Kowalska, Biała."""
    f = _pusty()
    f["M"].add(base)
    f["W"].add(base)
    t = base[:-1]
    ej = t + ("iej" if t[-1:] in ("k", "g") else "ej")
    for p in ("D", "C", "Ms"):
        f[p].add(ej)
    f["B"].add(t + "ą")
    f["N"].add(t + "ą")
    return f


def _nieodmienne(base):
    f = _pusty()
    for p in PRZYPADKI:
        f[p].add(base)
    return f


def _polacz(a, b):
    for p in PRZYPADKI:
        a[p] |= b[p]
    return a


def odmiana_imienia(base, plec):
    if base.endswith("a"):
        return _k_rzeczownik(base)
    if plec == "K":
        return _nieodmienne(base)
    if base.endswith(("y", "i")):
        return _m_przymiotnik(base)
    return _m_rzeczownik(base)


def _odmiana_czlonu(base, plec):
    low = base.lower()
    if plec == "K":
        if low.endswith(("ska", "cka", "dzka")):
            return _k_przymiotnik(base)
        if low.endswith("a"):
            # Biała / Zaręba – nie wiadomo: generujemy obie odmiany
            return _polacz(_k_przymiotnik(base), _k_rzeczownik(base))
        return _nieodmienne(base)
    # mężczyzna (lub płeć nieznana -> traktujemy jak męską)
    if low.endswith(("ski", "cki", "dzki")) or low.endswith("i"):
        return _m_przymiotnik(base)
    if low.endswith("y"):
        return _polacz(_m_przymiotnik(base), _nieodmienne(base))
    if low.endswith("a"):
        return _k_rzeczownik(base)
    if low.endswith("o"):
        f = _nieodmienne(base)
        t = base[:-1]
        for p, k in (("D", "i"), ("D", "y"), ("C", "owi"), ("B", "ę"), ("N", "ą")):
            f[p].add(t + k)
        return f
    return _m_rzeczownik(base)


def odmiana_nazwiska(base, plec):
    """Nazwisko dwuczłonowe odmieniamy człon po członie (Nowak-Kowalski)."""
    czlony = base.split("-")
    if len(czlony) == 1:
        return _odmiana_czlonu(base, plec)
    f = _pusty()
    formy = [_odmiana_czlonu(c, plec) for c in czlony]
    for p in PRZYPADKI:
        kombinacje = [""]
        for fc in formy:
            kombinacje = [(k + "-" if k else "") + x for k in kombinacje for x in fc[p]]
        f[p] |= set(kombinacje)
    return f


# --- słownik form imion: forma -> [(imię, płeć, {przypadki})] ---
_IMIONA = slownik()
_FORMY_IMION = {}
for _imie, _plec in _IMIONA.items():
    for _p, _zb in odmiana_imienia(_imie, _plec).items():
        for _forma in _zb:
            lista = _FORMY_IMION.setdefault(_forma, [])
            for wpis in lista:
                if wpis[0] == _imie:
                    wpis[2].add(_p)
                    break
            else:
                lista.append((_imie, "M" if _imie in MESKIE_NA_A else _plec, {_p}))


def rozpoznaj_imie(slowo):
    """Zwraca (imię_podstawowe, płeć, przypadki) albo None."""
    w = tytul(slowo)
    lista = _FORMY_IMION.get(w)
    if not lista:
        return None
    # pierwszeństwo: forma będąca mianownikiem
    for wpis in lista:
        if "M" in wpis[2]:
            return wpis
    return lista[0]


def czy_imie(slowo):
    return tytul(slowo) in _FORMY_IMION


_KONCOWKI = [
    ("iego", "i"), ("iemu", "i"), ("im", "i"), ("ego", "y"), ("emu", "y"), ("ym", "y"),
    ("iej", "a"), ("ej", "a"), ("ą", "a"), ("ę", "a"), ("owi", ""), ("iem", ""), ("em", ""),
    ("ie", ""), ("u", ""), ("a", ""), ("y", "a"), ("i", "a"), ("ie", "a"), ("o", "a"),
    ("ce", "ka"), ("dze", "ga"), ("rze", "r"), ("rze", "ra"), ("le", "ł"), ("cie", "t"),
    ("dzie", "d"), ("owi", "o"),
]


def _kandydaci(powierzchnia):
    kand = [powierzchnia]
    for kon, zam in _KONCOWKI:
        if powierzchnia.endswith(kon) and len(powierzchnia) - len(kon) >= 2:
            b = powierzchnia[: -len(kon)] + zam
            kand.append(b)
            if b.endswith("k"):
                kand.append(b[:-1] + "ek")
            if b.endswith("c"):
                kand += [b[:-1] + "ec", b[:-1] + "iec"]
            if b.endswith("ł"):
                kand.append(b[:-1] + "eł")
            if b.endswith("l"):
                kand.append(b[:-1] + "el")
    widziane, wynik = set(), []
    for k in kand:
        if k not in widziane:
            widziane.add(k)
            wynik.append(k)
    return wynik


def forma_podstawowa_nazwiska(powierzchnia, plec, przypadki):
    """Zgaduje mianownik nazwiska na podstawie przypadka imienia obok."""
    pw = tytul(powierzchnia)
    if "-" in pw:
        czesci = [forma_podstawowa_nazwiska(c, plec, przypadki) for c in pw.split("-")]
        return "-".join(czesci)
    przypadki = przypadki or set(PRZYPADKI)
    for k in _kandydaci(pw):
        f = odmiana_nazwiska(k, plec)
        if any(pw in f[p] for p in przypadki):
            return k
    return pw


def wszystkie_formy_osoby(imie, nazwisko, plec):
    """Zbiór napisów (pełne imię+nazwisko w obu kolejnościach, samo nazwisko),
    każdy także WIELKIMI LITERAMI."""
    formy = set()
    if nazwisko:
        fn = odmiana_nazwiska(nazwisko, plec)
        for p in PRZYPADKI:
            formy |= fn[p]
        if imie:
            fi = odmiana_imienia(imie, plec)
            for p in PRZYPADKI:
                for a in fi[p]:
                    for b in fn[p]:
                        formy.add(f"{a} {b}")
                        formy.add(f"{b} {a}")
    formy |= {f.upper() for f in formy}
    return formy


def formy_imienia(imie, plec):
    f = set()
    for zb in odmiana_imienia(imie, plec).values():
        f |= zb
    return f | {x.upper() for x in f}


# ---------------- jedna, najlepsza forma (do PRZYWRACANIA danych) ----------------
# Do ukrywania generujemy nadmiar form; do przywracania potrzebna jest jedna poprawna.

def _wybierz(zbior, base, przypadek, imie):
    formy = sorted(zbior)
    if len(formy) == 1:
        return formy[0]
    if base.endswith("a") and base[:-1].endswith(_MIEKKIE) and przypadek in ("D", "C", "Ms", "W"):
        zdrobnienie = base not in _IMIONA       # Zosia: Zosi, Zosiu; Stefania: Stefanii, Stefanio
        if przypadek == "W":
            return base[:-1] + ("u" if zdrobnienie else "o")
        return base[:-1] + ("" if zdrobnienie else "i")
    if przypadek == "Ms":
        # 1) formy z regułą zmiękczenia (Piotrze, Pawle, Michale), najkrótsza = od właściwego tematu
        b = base.lower()

        def regula(f):
            # "cie/dzie" bywa też zwykłym -ie po temacie na c/dz (Malc-ie) – bierzemy tylko prawdziwe t→cie, d→dzie
            for kon, sp in (("ździe", "zd"), ("ście", "st"), ("dzie", "d"), ("cie", "t")):
                if f.lower().endswith(kon):
                    return b.startswith(f.lower()[:-len(kon)] + sp)
            return f.endswith(("rze", "le", "śle"))
        reguly = [f for f in formy if regula(f)]
        if reguly:
            return min(reguly, key=len)
        # 2) imiona na -an/-am/-in/-on/-ar: Janie, Adamie, Marianie
        if imie and base.lower().endswith(("an", "am", "in", "on", "ar")):
            ie = [f for f in formy if f.endswith("ie")]
            if ie:
                return min(ie, key=len)
        # 3) reszta: -u (Marku, Nowaku, Wróblu), najkrótsza
        u = [f for f in formy if f.endswith("u")]
        if u:
            return min(u, key=len)
    return min(formy, key=len)


def odmien_osobe(imie, nazwisko, plec, przypadek):
    """'Jan', 'Kowalski', 'M', 'C' -> 'Janowi Kowalskiemu'. Przypadek: M D C B N Ms W."""
    if przypadek not in PRZYPADKI:
        raise ValueError(przypadek)
    czesci = []
    if imie:
        czesci.append(_wybierz(odmiana_imienia(imie, plec)[przypadek], imie, przypadek, True))
    if nazwisko:
        czesci.append(_wybierz(odmiana_nazwiska(nazwisko, plec)[przypadek], nazwisko, przypadek, False))
    return " ".join(czesci)


def formy_z_przypadkiem(imie, nazwisko, plec):
    """{napis: przypadek} dla tych samych napisów co wszystkie_formy_osoby. Napis pasujący do kilku przypadków
    dostaje ten, z którego przy przywracaniu powstanie dokładnie taki sam napis."""
    wynik = {}
    if not nazwisko:
        return wynik
    for p in PRZYPADKI:
        wynik.setdefault(odmien_osobe(None, nazwisko, plec, p), p)
        if imie:
            wynik.setdefault(odmien_osobe(imie, nazwisko, plec, p), p)
    fn = odmiana_nazwiska(nazwisko, plec)
    fi = odmiana_imienia(imie, plec) if imie else _pusty()
    for p in PRZYPADKI:
        for b in fn[p]:
            wynik.setdefault(b, p)
            for a in fi[p]:
                wynik.setdefault(f"{a} {b}", p)
                wynik.setdefault(f"{b} {a}", p)
    for f, p in list(wynik.items()):
        wynik.setdefault(f.upper(), p)
    return wynik


def przypadek_pojedynczego(wyraz, baza, plec):
    """Przypadek samego imienia (zdrobnienia) lub nazwiska; None = to nie jest odmiana tej bazy."""
    w = tytul(wyraz)
    for odm in (odmiana_imienia(baza, plec), odmiana_nazwiska(baza, plec)):
        for p in PRZYPADKI:
            if w in odm[p]:
                return p
    return None


def odmien_pojedyncze(baza, plec, przypadek, imie=True):
    odm = odmiana_imienia(baza, plec) if imie else odmiana_nazwiska(baza, plec)
    return _wybierz(odm[przypadek], baza, przypadek, imie)
