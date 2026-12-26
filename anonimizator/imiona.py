# -*- coding: utf-8 -*-
"""Słownik popularnych polskich imion (do wykrywania osób w tekście).
Lista wpisana ręcznie; można ją rozszerzyć np. o pełne listy GUS (dane.gov.pl)."""

MESKIE = """
Adam Adrian Albert Aleksander Alfred Alan Ambroży Andrzej Antoni Arkadiusz Artur Bartłomiej Bartosz
Benedykt Bernard Błażej Bogdan Bogusław Bolesław Borys Bronisław Cezary Czesław Damian Daniel
Dariusz Dawid Dominik Edmund Edward Emil Eryk Eugeniusz Fabian Feliks Filip Franciszek Fryderyk
Gabriel Grzegorz Gustaw Henryk Hubert Ignacy Igor Ireneusz Jacek Jakub Jan Janusz Jarosław Jerzy
Józef Julian Juliusz Kacper Kajetan Kamil Karol Kazimierz Konrad Krystian Krzysztof Ksawery Leon
Leonard Leszek Lech Lucjan Ludwik Łukasz Maciej Maksymilian Marcel Marcin Marek Marian Mariusz
Mateusz Michał Mieczysław Mikołaj Miłosz Mirosław Natan Nikodem Norbert Olaf Oliwer Oskar Patryk
Paweł Piotr Przemysław Radosław Rafał Robert Roman Ryszard Sebastian Sławomir Stanisław Stefan
Szymon Tadeusz Tomasz Tymon Tymoteusz Wacław Waldemar Wiesław Wiktor Witold Władysław
Włodzimierz Wojciech Zbigniew Zdzisław Zenon Zygmunt Kuba Barnaba Henryk Jędrzej Bogumił Dobromir
"""

ZENSKIE = """
Ada Adrianna Agata Agnieszka Aleksandra Alicja Amelia Aneta Angelika Aniela Anna Antonina Barbara
Beata Blanka Bogumiła Bożena Celina Danuta Daria Diana Dominika Dorota Edyta Eliza Elżbieta Emilia
Emma Ewa Ewelina Franciszka Gabriela Genowefa Gertruda Grażyna Halina Hanna Helena Henryka Ida
Ilona Irena Iwona Izabela Jadwiga Jagoda Janina Joanna Jolanta Jowita Julia Justyna Kamila
Karolina Katarzyna Kazimiera Kinga Klaudia Kornelia Krystyna Laura Lena Leokadia Lidia Liliana
Lucyna Ludmiła Magdalena Maja Malwina Małgorzata Maria Marianna Marta Martyna Marzena Michalina
Milena Mirosława Monika Nadia Natalia Nikola Nina Olga Oliwia Patrycja Paulina Pola Regina Renata
Roksana Rozalia Sabina Sandra Sara Seweryna Stanisława Stefania Sylwia Tamara Teresa Urszula Wanda
Weronika Wiesława Wiktoria Wioletta Wioleta Zdzisława Zofia Zuzanna Zyta Żaneta Bronisława Czesława
Władysława Jadwiga Alina Bogusława Lucja Marzanna Ewelina
"""

# Imiona męskie zakończone na -a (odmieniają się jak żeńskie)
MESKIE_NA_A = {"Kuba", "Barnaba", "Bonawentura"}


def slownik():
    """Zwraca dict: imię -> 'M' / 'K'."""
    wynik = {}
    for i in MESKIE.split():
        wynik[i] = "M"
    for i in ZENSKIE.split():
        wynik.setdefault(i, "K")
    return wynik
