# -*- coding: utf-8 -*-
"""Uruchomienie Anonimizatora (podwójne kliknięcie, bez czarnego okna)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def sprawdz_modele(wynik):
    """Samokontrola .exe: modele na fikcyjnym zdaniu przy zablokowanej sieci, raport do pliku."""
    import socket

    def bez_sieci(*_a, **_k):
        raise OSError("sieć zablokowana na czas samokontroli")

    socket.socket.connect = socket.create_connection = socket.getaddrinfo = bez_sieci
    try:
        from anonimizator.wykrywanie import analizuj_tekst
        osoby, ids = analizuj_tekst("Opinia nr 12/2026. Nela Okoń mieszka w Gostyninie. "
                                    "Nelka chodzi do Przedszkola „Tęczowa Dolina” od 3 maja 2025.")
        from anonimizator import proces_modeli
        gdzie = proces_modeli.wez_karte()
        proces_modeli.zamknij()
        tekst = "\n".join(["OK", "FastPDN: " + gdzie] + [f"OSOBA {o.nazwa}" for o in osoby] + [f"{i.typ} {i.tekst}" for i in ids])
    except Exception as e:
        tekst = f"BLAD {e!r}"
    with open(wynik, "w", encoding="utf-8") as f:
        f.write(tekst)


if len(sys.argv) == 3 and sys.argv[1] == "--sprawdz-modele":
    sprawdz_modele(sys.argv[2])
elif sys.argv[1:] == ["--modele"]:
    from anonimizator.proces_modeli import main
    main()
elif sys.argv[1:] == ["--straznik"]:
    from anonimizator.reset import straznik
    straznik()
elif sys.argv[1:2] == ["--api"]:
    from anonimizator.api import main
    sys.exit(main(sys.argv[2:]))
else:
    from anonimizator.gui import main
    main()
