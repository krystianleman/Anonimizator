# -*- coding: utf-8 -*-
"""Zbiór kontrolny: napisany PO dostrojeniu reguł, puszczony raz, bez poprawek pod wynik."""
from korpus import RX

SUROWE = [
"""Konsultacja logopedyczna. {{osoba|Igor Szczepański}} (lat 7) z {{miejsce|Gozdowa}} sepleni od przedszkola.
{{zdrobnienie|Igorek}} chodzi na terapię do {{placowka|Poradni Logopedycznej „Gaduła”}}. Mama – {{osoba|Paulina}} – pracuje w {{placowka|Urzędzie Gminy}}.
Terapię prowadzi {{osoba|Marta Cieślak}}. Karta nr {{numer|LOG-77/26}}, założona {{data|4.09.2026}}.""",
"""Superwizja przypadku. Klientka, {{osoba|pani Wróbel}}, {{zawod|sołtyska z sąsiedniej wsi}}, zgłosiła się po {{zdarzenie|rozwodzie}}.
Jej syn {{osoba|Mateusz}} mieszka z ojcem w {{miejsce|Płocku}} przy {{adres|Tumskiej 14}}. Były mąż, {{osoba|Wróbel Hieronim}}, nie płaci alimentów.
Sprawa w {{placowka|Sądzie Rejonowym w Płocku}}, sygnatura {{numer|III RC 512/25}}, rozprawa {{data|17 stycznia 2027}}.""",
"""Uczennica {{osoba|Nadia Kurek}}, kl. {{szkola|5a}}, {{szkola|Zespół Szkół w Staroźrebach}}. {{zdrobnienie|Nadzia}} unika lekcji wf.
Koleżanki {{osoba|Zuza}} i {{osoba|Liwia Pająk}} mówią o wyśmiewaniu. Pedagog szkolny {{osoba|Kornel Żak}}, telefon {{id|697 000 321}}.""",
"""Epikryza. Pacjent {{osoba|Czesław Bury}}, ur. {{id|3 lutego 1951 r.}}, przyjęty {{data|2026-10-03}} na oddział w {{placowka|Szpitalu Św. Trójcy}}.
Żona {{osoba|Leokadia}} zmarła w {{data|maju 2023}}. Opiekę sprawuje sąsiad {{osoba|Gruszka}}. Skierowanie nr {{numer|9981/2026}}.""",
]


def dokumenty():
    wynik = []
    for s in SUROWE:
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
