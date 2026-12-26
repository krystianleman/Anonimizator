# -*- coding: utf-8 -*-
"""Porównanie wykrywania na fikcyjnych opiniach (korpus.py). Programu nie zmienia.
Uruchamiać z venv, z USERPROFILE=porownanie\\dom; sędzia: llama-server na porcie 8089."""
import asyncio
import os
import shutil
import sys
import tempfile
import time
from collections import Counter

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
sys.path.insert(0, os.path.dirname(TU))
sys.dont_write_bytecode = True

from korpus import dokumenty  # noqa: E402
from anonimizator.silnik import Silnik  # noqa: E402
from polanon import Anonymizer, default_guards  # noqa: E402
from polanon.judge import RemoteJudge  # noqa: E402
import polanon.types  # noqa: E402

TYPY = getattr(polanon.types, "ENTITY_TYPES", None)


def obecny(tekst):
    kat = tempfile.mkdtemp(dir=os.path.join(TU, "tmp"))
    try:
        s = Silnik(os.path.join(kat, "sejf"))
        s.zaloz("test-porownania-123")
        plik = os.path.join(kat, "d.txt")
        with open(plik, "wb") as f:
            f.write(tekst.encode("utf-8"))
        a = s.analizuj(s.importuj_plik(plik)[0])
        mapa, _ = s.mapa_zamian(a)
        assert a.tekst == tekst, "tekst zmieniony przy wczytaniu"
        spany = [m.span() for m in s.regex_mapy(mapa).finditer(a.tekst)]
        s.zablokuj()
        return spany
    finally:
        shutil.rmtree(kat, ignore_errors=True)


def polanon_prosty(straznicy, tekst):
    an = Anonymizer(straznicy, enabled=TYPY, institutions="masked")
    return [(x.start, x.end) for x in an.anonymize_sync(tekst).spans]


def polanon_sedzia(straznicy, tekst):
    sedzia = RemoteJudge(base_url="http://127.0.0.1:8089/v1", api_key="local", model="polanon-judge")
    an = Anonymizer(straznicy, judge=sedzia, judge_fallback="block", enabled=TYPY, institutions="masked")
    w = asyncio.run(an.anonymize(tekst))
    spany = [(x.start, x.end) for x in w.spans]
    return spany, w


def zakryte(zn, spany):
    a, b, _k, napis = zn
    maska = set()
    for s, e in spany:
        maska.update(range(s, e))
    return all(i in maska for i in range(a, b) if napis[i - a].isalnum())


def main():
    docs = dokumenty()
    lg = default_guards(spacy_model="pl_core_news_lg")
    pelny = default_guards(spacy_model="pl_core_news_md", arbiter=True)  # arbiter dziala tylko z md
    nazwy = ["A obecny", "polanon sam", "B obecny+polanon", "C obecny+polanon+arbiter+sędzia"]
    ukryte = {n: [] for n in nazwy}
    falszywe, czasy, trafienia_sedziego = Counter(), Counter(), 0
    for tekst, zn in docs:
        t = time.time(); sa = obecny(tekst); czasy["A obecny"] += time.time() - t
        t = time.time(); sp = polanon_prosty(lg, tekst); czasy["polanon sam"] += time.time() - t
        t = time.time(); sc, wynik = polanon_sedzia(pelny, tekst); ts = time.time() - t
        assert not wynik.judge_failed, "sędzia nie odpowiedział"
        trafienia_sedziego += wynik.judge_hits
        warianty = {"A obecny": sa, "polanon sam": sp, "B obecny+polanon": sa + sp,
                    "C obecny+polanon+arbiter+sędzia": sa + sc}
        czasy["C obecny+polanon+arbiter+sędzia"] += ts
        for n, sp_ in warianty.items():
            ukryte[n] += [(zakryte(z, sp_), z) for z in zn]
            # fałszywe trafienie = zakryty fragment niezahaczający o żadną oznaczoną daną
            falszywe[n] += len({(s, e) for s, e in sp_ if all(e <= a or s >= b for a, b, _k, _x in zn)})
    czasy["B obecny+polanon"] = czasy["A obecny"] + czasy["polanon sam"]
    czasy["C obecny+polanon+arbiter+sędzia"] += czasy["A obecny"]

    ile = len(ukryte["A obecny"])
    print(f"Dokumentów: {len(docs)}, oznaczonych danych: {ile}, trafień sędziego: {trafienia_sedziego}")
    for n in nazwy:
        ok = sum(o for o, _ in ukryte[n])
        print(f"{n:34} ukryte {ok}/{ile} ({100 * ok / ile:.0f}%)  zostało {ile - ok}  "
              f"fałszywe {falszywe[n]}  czas {czasy[n]:.1f} s")
    print("\nKategoria: " + " | ".join(nazwy))
    for k in sorted({z[2] for _, z in ukryte["A obecny"]}):
        print(f"{k:12}" + " | ".join(
            f"{sum(o for o, z in ukryte[n] if z[2] == k)}/{sum(1 for _, z in ukryte[n] if z[2] == k)}" for n in nazwy))
    print("\nZostało w wariancie C:")
    print("; ".join(f"{z[2]}:{z[3]}" for o, z in ukryte["C obecny+polanon+arbiter+sędzia"] if not o))


if __name__ == "__main__":
    main()
