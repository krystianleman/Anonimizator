# -*- coding: utf-8 -*-
"""Pomiar warstw wykrywania i ich sum na fikcyjnych opiniach (korpus.py), bez Bielika.
Uruchamiać venv-em przez porownanie\\uruchom.cmd (ustawia USERPROFILE i tryb offline)."""
import os
import sys
import time

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
sys.path.insert(0, os.path.dirname(TU))
sys.dont_write_bytecode = True

import spacy  # noqa: E402

import korpus  # noqa: E402
import korpus_trudny  # noqa: E402
import korpus_kontrolny  # noqa: E402
from porownaj import obecny, polanon_prosty, zakryte  # noqa: E402
from polanon import default_guards  # noqa: E402
from polanon.guards._fastpdn import FastPDN  # noqa: E402

SPACY = ("persName", "placeName", "geogName", "orgName")
KPWR = ("nam_liv", "nam_loc", "nam_fac", "nam_org")


def warstwy():
    w = {}
    w["program"] = obecny
    for nazwa, model in (("lg", "pl_core_news_lg"), ("md", "pl_core_news_md")):
        straz = default_guards(spacy_model=model)
        w[f"polanon+{nazwa}"] = lambda t, s=straz: polanon_prosty(s, t)
        nlp = spacy.load(model)
        w[f"spaCy {nazwa}"] = lambda t, n=nlp: [(e.start_char, e.end_char) for e in n(t).ents
                                                if e.label_ in SPACY]
    ar = default_guards(spacy_model="pl_core_news_md", arbiter=True)
    w["polanon arbiter"] = lambda t: polanon_prosty(ar, t)
    fp = FastPDN()
    w["FastPDN"] = lambda t: [(e.start, e.end) for e in fp.entities(t) if e.group.startswith(KPWR)]
    return w


SUMY = [
    ("program", "polanon+lg"),
    ("program", "polanon+lg", "FastPDN"),
    ("program", "polanon+lg", "spaCy lg"),
    ("program", "polanon+lg", "polanon+md"),
    ("program", "polanon+lg", "polanon arbiter"),
    ("program", "polanon+lg", "FastPDN", "spaCy lg"),
    ("program", "polanon+lg", "FastPDN", "spaCy lg", "polanon+md"),
    ("program", "polanon+lg", "FastPDN", "spaCy lg", "spaCy md", "polanon+md", "polanon arbiter"),
]


def scal(spany):
    w = []
    for s, e in sorted(spany):
        if w and s <= w[-1][1]:
            w[-1][1] = max(w[-1][1], e)
        else:
            w.append([s, e])
    return w


def ocena(docs, spany_dok):
    """(ukryte, falszywe[list], lista pozostałych)"""
    ukryte, falsz, zostalo = 0, [], []
    for (tekst, zn), sp in zip(docs, spany_dok):
        for z in zn:
            if zakryte(z, sp):
                ukryte += 1
            else:
                zostalo.append(f"{z[2]}:{z[3]}")
        falsz += [tekst[s:e] for s, e in scal(sp) if all(e <= a or s >= b for a, b, _k, _x in zn)]
    return ukryte, falsz, zostalo


def program():
    """Sam program (po zmianach) na obu zbiorach."""
    for nazwa, zbior in (("zbiór z s 1", korpus), ("zbiór trudny", korpus_trudny), ("zbiór kontrolny", korpus_kontrolny)):
        docs = zbior.dokumenty()
        obecny(docs[0][0])
        t = time.perf_counter()
        sp = [obecny(d) for d, _ in docs]
        u, f, z = ocena(docs, sp)
        ile = sum(len(x) for _, x in docs)
        print(f"{nazwa}: ukryte {u}/{ile} ({100 * u / ile:.0f}%), fałszywe {len(f)}, {time.perf_counter() - t:.2f} s")
        print("  zostało:", "; ".join(z))
        print("  fałszywe:", f)


def nowe():
    """Sam program oraz HerBERT i GLiNER2 osobno i w sumie z programem; wszystkie trzy zbiory."""
    import modele_nowe as mn
    from anonimizator import warstwy as wp

    zrodla = {}                       # nazwa -> (liczenie, filtr)
    zrodla["HerBERT"] = (mn.herbert(), lambda x: x)
    for skrot, etyk in (("krótki", mn.KROTKI), ("pełny", mn.PELNY)):
        surowe, filtry = mn.gliner(etyk)
        for profil, f in filtry.items():
            zrodla[f"GLiNER2 {skrot} {profil}"] = (surowe, f)
    rozgrzewka = korpus.dokumenty()[0][0]
    obecny(rozgrzewka), wp.spany(rozgrzewka)
    for licz, _ in zrodla.values():
        licz(rozgrzewka)

    for nazwa, zbior in (("zbiór z s 1", korpus), ("zbiór trudny", korpus_trudny), ("zbiór kontrolny", korpus_kontrolny)):
        docs = zbior.dokumenty()
        ile = sum(len(z) for _, z in docs)
        prog = [obecny(d) for d, _ in docs]
        t = time.perf_counter()
        for d, _ in docs:
            wp.spany(d)
        t_warstw = time.perf_counter() - t
        pamiec, czasy, wyn = {}, {}, {}
        for n, (licz, filtr) in zrodla.items():
            if licz not in pamiec:
                t = time.perf_counter()
                surowe = [licz(d) for d, _ in docs]
                pamiec[licz] = (surowe, time.perf_counter() - t)
            surowe, czasy[n] = pamiec[licz]
            wyn[n] = [filtr(x) for x in surowe]
        u0, f0, z0 = ocena(docs, prog)

        def wiersz(opis, spany, czas):
            u, f, z = ocena(docs, spany)
            print(f"  {opis:44} {u:3}/{ile} {100 * u / ile:3.0f}%  fałszywe {len(f):2}  {czas:5.2f} s")
            return f, z

        print(f"\n== {nazwa} ({len(docs)} dok.)")
        wiersz("program (czas = same warstwy modeli)", prog, t_warstw)
        print("      zostało:", "; ".join(z0))
        print("      fałszywe:", f0)
        for n in zrodla:
            wiersz(n, wyn[n], czasy[n])
        sumy = [("HerBERT",)] + [(g,) for g in zrodla if g != "HerBERT"] + \
               [("HerBERT", g) for g in zrodla if g != "HerBERT"]
        for s in sumy:
            f, z = wiersz("program + " + " + ".join(s),
                          [prog[i] + sum((wyn[k][i] for k in s), []) for i in range(len(docs))],
                          t_warstw + sum(czasy[k] for k in s))
            print("      dokłada:", "; ".join(sorted(set(z0) - set(z))) or "nic",
                  "| nowe fałszywe:", sorted(set(f) - set(f0)) or "brak")


def main():
    if "--nowe" in sys.argv:
        return nowe()
    if "--program" in sys.argv:
        return program()
    zbior = korpus_trudny if "--trudny" in sys.argv else korpus
    docs = zbior.dokumenty()
    ile = sum(len(z) for _, z in docs)
    w = warstwy()
    for f in w.values():     # rozgrzanie: modele ładują się przed pomiarem
        f(docs[0][0])
    wyniki, czasy = {}, {}
    for n, f in w.items():
        t = time.perf_counter()
        wyniki[n] = [f(d) for d, _ in docs]
        czasy[n] = time.perf_counter() - t
    print(f"Dokumentów: {len(docs)}, oznaczonych: {ile}")

    def wiersz(nazwa, klucze):
        sp = [sum((wyniki[k][i] for k in klucze), []) for i in range(len(docs))]
        u, f, z = ocena(docs, sp)
        print(f"{nazwa:75} {u:3}/{ile} {100 * u / ile:3.0f}%  fałszywe {len(f):2}  {sum(czasy[k] for k in klucze):5.2f} s")
        return f, z

    for n in w:
        wiersz(n, (n,))
    print()
    for s in SUMY:
        f, z = wiersz(" + ".join(s), s)
    if "-v" in sys.argv:
        for s in (SUMY[0], SUMY[-1]):
            f, z = wiersz(" + ".join(s), s)
            print("  zostało:", "; ".join(z))
            print("  fałszywe:", f)


if __name__ == "__main__":
    main()
