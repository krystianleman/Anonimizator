# -*- coding: utf-8 -*-
"""Pomiar odchudzania warstw: skuteczność całego programu na trzech zbiorach, czas na 10 str., ładowanie, RAM.
Każdy wariant w osobnym procesie:  uruchom.cmd porownanie\\odchudzanie.py <wariant>  (bez nazwy = lista)
Model int8 tworzy:                 uruchom.cmd porownanie\\odchudzanie.py --int8"""
import ctypes
import os
import sys
import time
from ctypes import wintypes

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TU)
sys.path.insert(0, os.path.dirname(TU))
sys.dont_write_bytecode = True

FP32 = os.path.join(os.path.dirname(TU), "modele", "fastpdn")          # oryginał, program go nie używa
INT8 = os.path.join(os.path.dirname(TU), "modele", "fastpdn_int8")     # ten jest w programie

# nazwa: (model spaCy albo None, jeden przebieg?, FastPDN: fp32 / int8 / None, HerBERT?)
WARIANTY = {
    "obecny": ("pl_core_news_lg", False, "fp32", False),
    "1x": ("pl_core_news_lg", True, "fp32", False),
    "1x-int8": ("pl_core_news_lg", True, "int8", False),
    "1x-bez": ("pl_core_news_lg", True, None, False),
    "1x-md": ("pl_core_news_md", True, "fp32", False),
    "1x-md-int8": ("pl_core_news_md", True, "int8", False),
    "1x-md-bez": ("pl_core_news_md", True, None, False),
    # bez spaCy = jedyne, co da się w całości przenieść do Rust
    "rust-fastpdn": (None, True, "fp32", False),
    "rust-int8": (None, True, "int8", False),
    "rust-herbert": (None, True, None, True),
    "rust-int8-herbert": (None, True, "int8", True),
}


def zrob_int8():
    import shutil
    from onnxruntime.quantization import QuantType, quantize_dynamic
    zr = FP32
    os.makedirs(INT8, exist_ok=True)
    quantize_dynamic(os.path.join(zr, "model.onnx"), os.path.join(INT8, "model.onnx"), weight_type=QuantType.QInt8,
                     reduce_range=True)   # 7 bitów: te same wyniki także na procesorach bez VNNI
    for n in ("config.json", "tokenizer.json", "NOTICE.txt"):
        shutil.copy2(os.path.join(zr, n), INT8)
    print("int8:", os.path.getsize(os.path.join(INT8, "model.onnx")) // 10 ** 6, "MB")


def szczyt_ram_mb():
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "a", "b", "c", "d", "e", "f")]
    p = PMC()
    p.cb = ctypes.sizeof(p)
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(p), p.cb)
    return p.PeakWorkingSetSize // 2 ** 20


class Podsluch:
    """Potok spaCy, który zapamiętuje, co znalazł – druga warstwa bierze to bez liczenia od nowa."""

    def __init__(self, nlp):
        self._nlp, self.kawalki = nlp, []

    def __call__(self, tekst):
        d = self._nlp(tekst)
        self.kawalki.append((tekst, [(e.start_char, e.end_char, e.label_) for e in d.ents]))
        return d

    def __getattr__(self, n):
        return getattr(self._nlp, n)


def zbuduj(wariant):
    """Funkcja spany(tekst) danego wariantu – podmienia warstwy.spany."""
    from polanon import Anonymizer, default_guards
    from polanon._view import detection_view
    from polanon.guards._fastpdn import FastPDN
    from polanon.types import Span
    from anonimizator import warstwy as w

    model, raz, fp, herb = WARIANTY[wariant]
    straz = default_guards(spacy_model=model) if model else default_guards(with_ner=False)
    anon = Anonymizer(straz, institutions="masked")
    nlp = ner = None
    if model:
        ner = next(g for g in straz if g.name == "spacy_ner")
        nlp = ner._get_pipeline()
        if raz:
            ner.cache_texts = 0        # z pamięci podręcznej podsłuch nic by nie dostał
            nlp = ner._nlp = Podsluch(nlp)
    fast = FastPDN(FP32 if fp == "fp32" else INT8) if fp else None
    if herb:
        import modele_nowe
        herbert = modele_nowe.herbert()

    def spany(t):
        if not t.strip():
            return []
        if raz and nlp:
            nlp.kawalki.clear()
        wyn = [(x.start, x.end, w._POLANON.get(x.entity_type, "DANE")) for x in anon.anonymize_sync(t).spans]
        if nlp and raz:
            widok, poz = detection_view(t), 0
            for kaw, ents in nlp.kawalki:
                for s, e, lab in ents:
                    if lab in w._SPACY:
                        sp = Span(poz + s, poz + e, "PERSON", 1.0, "spacy_ner")
                        sp = sp if widok is None else widok.to_original(sp)
                        wyn.append((sp.start, sp.end, w._SPACY[lab]))
                poz += len(kaw)
            assert poz == len(t if widok is None else widok.text), "kawałki nie składają się na tekst"
        elif nlp:
            wyn += [(e.start_char, e.end_char, w._SPACY[e.label_]) for e in nlp(t).ents if e.label_ in w._SPACY]
        if fast:
            for e in fast.entities(t):
                r = next((r for p, r in w._FASTPDN if e.group.startswith(p)), None)
                if r:
                    wyn.append((e.start, e.end, r))
        if herb:                       # bez rodzaju encji: do sprawdzenia, czy w ogóle coś daje
            wyn += [(a, b, "OSOBA") for a, b in herbert(t)]
        return wyn
    return spany


def main():
    if "--int8" in sys.argv:
        return zrob_int8()
    if len(sys.argv) < 2:
        return print("\n".join(["program (kod z anonimizator\\warstwy.py)", *WARIANTY]))
    wariant = sys.argv[1]
    import korpus
    import korpus_kontrolny
    import korpus_trudny
    from anonimizator import warstwy
    from porownaj import obecny
    from porownaj_warstwy import ocena

    t = time.perf_counter()
    spany = warstwy.spany if wariant == "program" else zbuduj(wariant)
    spany("Jan Kowalski mieszka w Płocku.")
    t_lad = time.perf_counter() - t
    warstwy.spany = spany

    linia, opis = [], []
    wszystko = []
    for nazwa, zb in (("s1", korpus), ("trudny", korpus_trudny), ("kontrolny", korpus_kontrolny)):
        docs = zb.dokumenty()
        wszystko += [d for d, _ in docs]
        u, f, z = ocena(docs, [obecny(d) for d, _ in docs])
        linia.append(f"{nazwa} {u}/{sum(len(x) for _, x in docs)} fał. {len(f)}")
        opis.append(f"   {nazwa} zostało: {'; '.join(z)} | fałszywe: {f}")
    dlugi, n = "", 0
    while len(dlugi) < 30000:          # 10 str.; numer w środku, żeby powtórki nie były identyczne
        dlugi += f"Strona {n}.\n" + wszystko[n % len(wszystko)] + "\n\n"
        n += 1
    czasy = []
    for _ in range(3):
        t = time.perf_counter()
        spany(dlugi)
        czasy.append(time.perf_counter() - t)
    print(f"{wariant:18} | " + " | ".join(linia) +
          f" | 10 str. {sorted(czasy)[1]:.2f} s | ładowanie {t_lad:.1f} s | RAM {szczyt_ram_mb()} MB")
    if "-v" in sys.argv:
        print("\n".join(opis))


if __name__ == "__main__":
    main()
