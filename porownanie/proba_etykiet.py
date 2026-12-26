# -*- coding: utf-8 -*-
"""GLiNER2 z własnymi etykietami (zawód, zdarzenie) – tylko s 1 i trudny; plus co program kryje z daty."""

import sys

import porownaj_warstwy as pw
import modele_nowe as mn
from gliner2 import GLiNER2
from huggingface_hub import snapshot_download

# co program zostawia przy dacie ze zbioru kontrolnego (bez strojenia)
for tekst, zn in pw.korpus_kontrolny.dokumenty():
    for z in zn:
        if z[3].startswith("3 lutego"):
            sp = pw.scal(pw.obecny(tekst))
            print("program kryje przy dacie:", [tekst[s:e] for s, e in sp if s < z[1] and e > z[0]])

model = GLiNER2.from_pretrained(snapshot_download(mn.GLINER, revision=mn.REWIZJE[mn.GLINER], local_files_only=True))
schemat = {"job": "zawód, stanowisko lub pełniona funkcja konkretnej osoby",
           "event": "wyjątkowe zdarzenie z życia osoby lub rodziny, po którym można ją rozpoznać",
           "school_class": "oznaczenie klasy szkolnej"}
for nazwa, zbior in (("s 1", pw.korpus), ("trudny", pw.korpus_trudny)):
    docs = zbior.dokumenty()
    prog = [pw.obecny(d) for d, _ in docs]
    _, _, z0 = pw.ocena(docs, prog)
    surowe = []
    for d, _ in docs:
        w = []
        for przes, kaw in mn.kawalki(d):
            r = model.extract_entities(kaw, schemat, threshold=0.05, include_confidence=True, include_spans=True)
            for lista in r.get("entities", {}).values():
                w += [(przes + s["start"], przes + s["end"], s["confidence"]) for s in lista or []]
        surowe.append(w)
    for prog_p in (0.3, 0.6, 0.9):
        u, f, z = pw.ocena(docs, [p + [(a, b) for a, b, c in w if c >= prog_p] for p, w in zip(prog, surowe)])
        print(f"{nazwa} próg {prog_p}: ukryte {u}, dokłada {sorted(set(z0) - set(z))}, fałszywe {f}")
