# -*- coding: utf-8 -*-
"""HerBERT (supervisio) i GLiNER2 (barpec12) jako funkcje tekst -> [(start, koniec)], offline, CPU."""
import json
import os
import re

HERBERT = "supervisio/herbert-base-ner-clinical-pl"
REWIZJE = {HERBERT: "615189bf4e07230783a5c2019e77226923acd2a8"}
GLINER = "barpec12/gliner2-privacy-filter-PII-polish"
REWIZJE[GLINER] = "288d62f848aa36f5ca54ab297dcdde185135fa50"

KROTKI = ("person", "organization", "city", "street_address")
PELNY = KROTKI + ("first_name", "last_name", "state_or_region", "address", "postal_code", "date_of_birth",
                  "phone_number", "email", "pesel", "nip", "id_card_number", "iban", "bank_account",
                  "account_id", "sensitive_date")


def kawalki(tekst, maks=900):
    """(przesunięcie, fragment) – całe linie, długie linie cięte po zdaniach (modele mają 512 tokenów)."""
    pocz = kon = 0
    for m in re.finditer(r".+?(?:\n|(?<=[.!?;]) |$)", tekst, re.S):
        if m.end() - pocz > maks and kon > pocz:
            yield pocz, tekst[pocz:kon]
            pocz = kon
        kon = m.end()
    if tekst[pocz:].strip():
        yield pocz, tekst[pocz:]


def herbert():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    kat = snapshot_download(HERBERT, revision=REWIZJE[HERBERT], local_files_only=True)
    tok = AutoTokenizer.from_pretrained(kat)
    model = AutoModelForTokenClassification.from_pretrained(kat).eval()
    etyk = model.config.id2label

    def f(tekst):
        w = []
        for przes, kaw in kawalki(tekst):
            we = tok(kaw, return_tensors="pt", return_offsets_mapping=True, truncation=True, max_length=512)
            miejsca = we.pop("offset_mapping")[0].tolist()
            with torch.no_grad():
                klasy = model(**we).logits[0].argmax(-1).tolist()
            for (a, b), k in zip(miejsca, klasy):
                if etyk[k] == "O" or a == b:
                    continue
                while a > 0 and kaw[a - 1].isalnum() and kaw[a].isalnum():   # do całego słowa
                    a -= 1
                while b < len(kaw) and kaw[b].isalnum() and kaw[b - 1].isalnum():
                    b += 1
                w.append((przes + a, przes + b))
        return w
    return f


def gliner(etykiety, profile=("balanced", "privacy")):
    """{profil: funkcja}; model liczy raz, profile to tylko różne progi."""
    from gliner2 import GLiNER2
    from huggingface_hub import snapshot_download

    kat = snapshot_download(GLINER, revision=REWIZJE[GLINER], local_files_only=True)
    model = GLiNER2.from_pretrained(kat)

    def wczytaj(nazwa):
        with open(os.path.join(kat, nazwa), encoding="utf-8") as p:
            return json.load(p)

    schemat = {k: wczytaj("taxonomy.json")[k] for k in etykiety}
    progi = {p: wczytaj(f"thresholds-{p}.json") for p in profile}

    def surowe(tekst):
        w = []
        for przes, kaw in kawalki(tekst):
            r = model.extract_entities(kaw, schemat, threshold=0.05, include_confidence=True, include_spans=True)
            for nazwa, lista in r.get("entities", {}).items():
                etyk = next((k for k, v in schemat.items() if nazwa in (k, v)), nazwa)
                for s in lista or []:
                    w.append((przes + s["start"], przes + s["end"], etyk, float(s["confidence"])))
        return w

    return surowe, {p: (lambda lista, pr=pr: [(a, b) for a, b, e, c in lista if c >= pr.get(e, 0.5)])
                    for p, pr in progi.items()}
