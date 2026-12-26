# -*- coding: utf-8 -*-
"""Fikcyjne opinie psychologiczne. Dane do ukrycia oznaczone {{kategoria|napis}}."""
import re


def pesel(rr, mm, dd, seria):
    p = f"{rr:02d}{mm:02d}{dd:02d}{seria:04d}"
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    return p + str((10 - sum(int(p[i]) * w[i] for i in range(10)) % 10) % 10)


P1, P2, P3 = pesel(16, 23, 14, 1235), pesel(19, 30, 2, 4568), pesel(12, 27, 21, 7893)

SUROWE = [
# 1 – poradnia, z etykietą
"""OPINIA PSYCHOLOGICZNA nr {{numer|214/2025/2026}}
Imię i nazwisko: {{osoba|Stanisław Wróblewski}}
PESEL: {{id|%s}}, data urodzenia: {{id|14.03.2016}}
Adres: {{adres|ul. Brzozowa 12/3, 09-500 Gostynin}}
Telefon matki: {{id|601 234 567}}, e-mail: {{id|a.wroblewska@poczta.pl}}
Uczeń klasy {{szkola|3b}} {{szkola|Szkoły Podstawowej nr 3}} w {{miejsce|Gostyninie}}.
Zgłoszenia dokonała matka, pani {{osoba|Jolanta}}. {{zdrobnienie|Staś}} chętnie nawiązuje kontakt.
W rozmowie ze {{zdrobnienie|Stasiem}} poruszono temat pożaru – {{zdarzenie|rodzina straciła dom w pożarze w marcu 2024}}.
Ojciec, {{osoba|Dariusz}}, jest {{zawod|maszynistą w PKP Cargo}}. Wychowawczyni, {{osoba|Bożena Kwiatkowska}}, zgłasza trudności z koncentracją.
{{osoba|Wróblewski}} uzyskał w skali WISC-V wynik przeciętny. Badanie przeprowadziła mgr {{osoba|Halina Sroka}}, PWZ {{numer|PS-04412}}.""" % P1,
# 2 – przedszkole, bez etykiet, rzadkie imię
"""Informacja o funkcjonowaniu dziecka
{{osoba|Nela Okoń-Rybarczyk}} uczęszcza do {{szkola|Przedszkola „Tęczowa Dolina”}} w {{miejsce|Bulkowie}}, grupa {{szkola|„Biedronki”}}.
{{zdrobnienie|Nelka}} ma sześć lat. PESEL {{id|%s}}. Mama, pani {{osoba|Sylwia}}, jest {{zawod|radną miejską i prowadzi aptekę przy rynku}}.
Od kiedy {{zdarzenie|brat bliźniak zmarł}}, {{zdrobnienie|Nelcia}} źle sypia. Państwo {{osoba|Okoń-Rybarczykowie}} korzystali z pomocy
poradni w {{miejsce|Mławie}}. Dziadek, {{osoba|Zenon}}, odbiera dziewczynkę w piątki. Kontakt: {{id|512-998-411}}.
Sporządziła: {{osoba|Iwona Bąk}}, nauczycielka.""" % P2,
# 3 – zespół orzekający, patron szkoły
"""Opinia dla zespołu orzekającego. Dotyczy: {{osoba|Kowalczyk Brajan}}, ur. {{id|21.07.2012}}.
Chłopiec uczy się w {{szkola|Szkole Podstawowej im. Leokadii Bergerowej}} w {{miejsce|Płońsku}}.
{{osoba|Brajan}} jest {{zdarzenie|wicemistrzem województwa juniorów w zapasach}}. {{zdarzenie|Nagranie z szatni krążyło w mediach}} jesienią.
{{zdrobnienie|Brajanek}}, jak mówi o nim babcia, mieszka przy {{adres|Leśnej 7}}. Ojciec przebywa {{zawod|jako żołnierz na misji w Libanie}}.
{{osoba|Kowalczyk}} jest jedynym synem. Matka, {{osoba|Kowalczyk Renata}}, wyraziła zgodę na badanie. Pedagog {{osoba|Tomasz Gil}} potwierdza.
PESEL chłopca: {{id|%s}}.""" % P3,
# 4 – notatka potoczna
"""Notatka z konsultacji, {{data|12 listopada 2026}}.
Przyszli rodzice {{zdrobnienie|Zosi}} – państwo {{osoba|Lewandowscy}}. {{zdrobnienie|Zosia}} od września chodzi do {{szkola|zerówki przy ulicy Polnej}}.
Mówią, że w domu z {{zdrobnienie|Zośką}} trudno się dogadać. Tata, pan {{osoba|Marek}}, pracuje jako {{zawod|komendant straży pożarnej w Sierpcu}}.
Starsza siostra, {{osoba|Julia Lewandowska}}, leczy się w {{placowka|Centrum Zdrowia Dziecka}}. Numer telefonu do mamy {{id|+48 698 111 222}}.
Umówiono termin u dr {{osoba|Pawła Mazura}}.""",
# 5 – dorosły pacjent, historia leczenia
"""Karta wywiadu. Pacjentka: {{osoba|Grażyna Pietrzak}}, lat 54, zam. {{adres|Rynek 5, 06-500 Mława}}.
Dowód osobisty: {{id|ABS123458}}. NIP {{id|7740001454}}. Konto do zwrotu: {{id|61 1090 1014 0000 0712 1981 2874}}.
Pani {{osoba|Grażyna}} była hospitalizowana w {{placowka|szpitalu w Gostyninie}} od {{data|3 maja 2025}}.
Jest {{zawod|jedyną notariuszką w Raciążu}}. Mąż {{osoba|Wiesław}} zginął w {{zdarzenie|katastrofie autokaru pod Sierpcem}}.
Córka {{osoba|Oliwia}} studiuje w {{miejsce|Toruniu}}. {{osoba|Pietrzakowa}} – tak mówią o niej sąsiedzi.""",
# 6 – krótki raport z obserwacji
"""Obserwacja w klasie. {{osoba|Kacper}} siedzi w pierwszej ławce. {{zdrobnienie|Kacperek}} przerywa nauczycielce, pani {{osoba|Zawadzkiej}}.
Kolega {{osoba|Antek Borkowski}} skarży się na zaczepki. W rozmowie {{osoba|Kacpra Nowickiego}} z pedagogiem padło, że po {{zdarzenie|aresztowaniu ojca}}
mieszka u ciotki w {{miejsce|Drobinie}}. {{osoba|Nowicki}} ma orzeczenie nr {{numer|88/2024}}. Legitymacja uczniowska nr {{numer|1204/SP}}.""",
]

RX = re.compile(r"\{\{(\w+)\|(.+?)\}\}", re.S)


def dokumenty():
    """[(tekst, [(start, koniec, kategoria, napis)])]"""
    wynik = []
    for s in SUROWE:
        czesci, znaczniki, poz, ost = [], [], 0, 0
        for m in RX.finditer(s):
            czesci.append(s[ost:m.start()])
            poz += m.start() - ost
            znaczniki.append((poz, poz + len(m.group(2)), m.group(1), m.group(2)))
            czesci.append(m.group(2))
            poz += len(m.group(2))
            ost = m.end()
        czesci.append(s[ost:])
        wynik.append(("".join(czesci), znaczniki))
    return wynik
