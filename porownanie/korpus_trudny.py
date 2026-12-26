# -*- coding: utf-8 -*-
"""Trudniejsze fikcyjne teksty: samo nazwisko, małe litery, rzadkie imiona, tabelki, dopełniacze."""
from korpus import RX, pesel

SUROWE = [
"""Wywiad z matką. {{osoba|Ksawery}} od roku mieszka z dziadkami w {{miejsce|Szczutowie}}. {{osoba|Dzięcioł}} (tak nazywają go koledzy)
nie odrabia lekcji. Ojczym, {{osoba|Ryszard Wnuk}}, pracuje w {{placowka|Zakładach Mięsnych Olewnik}}.
Wychowawca p. {{osoba|Mróz}} potwierdza. Sąsiadka, {{osoba|Genowefa Zając}}, dzwoniła do poradni w {{miejsce|Żurominie}}.""",
"""obserwacja 2: {{zdrobnienie|olek}} płakał przy rozstaniu z mamą. rozmawiałam z panią {{osoba|kasią nowak}} ze świetlicy.
chłopiec mówi, że tata {{osoba|bartek}} wyjechał do {{miejsce|niemiec}}.""",
"""Uczestnicy spotkania: {{osoba|A. Kwiecień}}, {{osoba|M. Lis}}, {{osoba|J. Kos}}. Dyrektor {{osoba|Róża Baran}} prowadziła.
Omawiano sytuację uczennicy {{osoba|Dżesiki Sroki}} z klasy {{szkola|VIIa}} w {{szkola|Liceum im. Marii Konopnickiej}} w {{miejsce|Sierpcu}}.
{{zdrobnienie|Dżesia}} jest pod opieką {{placowka|Powiatowego Centrum Pomocy Rodzinie}}.""",
"""Dot. {{osoba|MAJEWSKI OSKAR}}, ur. {{id|05.09.2015}}, zam. {{adres|Kwiatowa 4 m. 2, 09-200 Sierpc}}.
Orzeczenie o potrzebie kształcenia specjalnego nr {{numer|PPP.4223.17.2025}} z dnia {{data|07.10.2025}}.
Opiekun prawny: {{osoba|Majewska-Ząbek Aldona}}, tel. {{id|24 275 11 02}}. Kurator sądowy {{osoba|Leszek Wilk}}, sygn. akt {{numer|III Nsm 214/24}}.""",
"""Po śmierci {{osoba|Kazimierza}} {{zdarzenie|w wypadku na krajowej dziesiątce}} rodzina przeniosła się do {{miejsce|Zawidza}}.
{{osoba|Malwina}} i {{osoba|Borys}} chodzą do szkoły w {{miejsce|Rościszewie}}. Ich babcia {{osoba|Stefania Król}} leczy się u dr. {{osoba|Sobczaka}}.
Zaświadczenie lekarskie nr {{numer|45/N/2026}} wystawiono {{data|2 lutego 2026 r.}}""",
"""Rozmowa telefoniczna. Dzwoniła mama {{zdrobnienie|Franka}} z {{miejsce|Mochowa}}: syn od {{data|września 2025}} nie chce chodzić
na zajęcia do {{placowka|Młodzieżowego Domu Kultury}}. Trener, pan {{osoba|Czajka}}, miał go wyśmiać. Nazwisko chłopca: {{osoba|Gołąb}}.
PESEL %s.""",
]


def dokumenty():
    wynik = []
    for s in SUROWE:
        if "%s" in s:
            s = s % ("{{id|" + pesel(15, 25, 11, 3456) + "}}")
        czesci, zn, poz, ost = [], [], 0, 0
        for m in RX.finditer(s):
            czesci.append(s[ost:m.start()])
            poz += m.start() - ost
            zn.append((poz, poz + len(m.group(2)), m.group(1), m.group(2)))
            czesci.append(m.group(2))
            poz += len(m.group(2))
            ost = m.end()
        czesci.append(s[ost:])
        wynik.append(("".join(czesci), zn))
    return wynik
