# -*- coding: utf-8 -*-
"""Warstwy modeli: polanon (reguły + spaCy lg), surowy spaCy lg (z tego samego przebiegu) i FastPDN
(na karcie NVIDIA fp16, bez niej int8 na procesorze). Trafienia się sumują.
Działa lokalnie, bez sieci. Brak którejkolwiek warstwy = błąd (bez cichego zejścia do samych reguł)."""

import copy
import ctypes
import gc
import os
import sys
import threading

SPACY_MODEL = "pl_core_news_lg"

_SPACY = {"persName": "OSOBA", "placeName": "MIEJSCE", "geogName": "MIEJSCE", "orgName": "FIRMA"}
_FASTPDN = (("nam_liv", "OSOBA"), ("nam_loc", "MIEJSCE"), ("nam_fac", "MIEJSCE"), ("nam_org", "FIRMA"))
_POLANON = {"PERSON": "OSOBA", "LOCATION": "MIEJSCE", "ORG": "FIRMA", "PESEL": "PESEL", "NIP": "NIP",
            "EMAIL": "EMAIL", "PHONE": "TELEFON", "ADDRESS": "ADRES", "POSTAL_CODE": "ADRES",
            "PL_ID": "DOWOD", "IBAN": "KONTO", "BANK_ACCOUNT": "KONTO", "BIRTH_DATE": "DATA_UR",
            "DATE": "DATA"}

_blokada = threading.Lock()
_modele = None


class _Podsluch:
    """Potok spaCy, który zapamiętuje swoje trafienia: warstwa surowa bierze je bez drugiego liczenia."""

    def __init__(self, nlp):
        self._nlp = nlp
        self.kawalki = []       # [(tekst kawałka, [(start, koniec, etykieta)])]

    def __call__(self, tekst):
        dok = self._nlp(tekst)
        self.kawalki.append((tekst, [(e.start_char, e.end_char, e.label_) for e in dok.ents]))
        return dok

    def __getattr__(self, nazwa):
        return getattr(self._nlp, nazwa)


class BrakModeli(RuntimeError):
    pass


def _katalog(nazwa):
    baza = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(baza, "modele", nazwa)


def katalog_fastpdn():
    return _katalog("fastpdn_int8")


def _na_karcie(wzor):
    """Kopia FastPDN licząca na karcie NVIDIA; None, gdy karty, sterownika lub bibliotek brak."""
    try:
        import onnxruntime as ort

        ctypes.WinDLL("nvcuda.dll")     # sterownik NVIDIA; bez niego nie ma po co wczytywać reszty
        if "CUDAExecutionProvider" not in ort.get_available_providers():
            return None
        cuda = os.path.join(os.path.dirname(os.path.dirname(ort.__file__)), "nvidia", "cu13", "bin", "x86_64")
        for n in ("cudart64_13.dll", "cublasLt64_13.dll", "cublas64_13.dll"):
            ctypes.WinDLL(os.path.join(cuda, n))
        opcje = ort.SessionOptions()
        opcje.log_severity_level = 3
        sesja = ort.InferenceSession(os.path.join(_katalog("fastpdn_fp16"), "model.onnx"), opcje,
                                     providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        if sesja.get_providers()[0] != "CUDAExecutionProvider":     # onnxruntime po cichu wziął procesor
            return None
        sesja.disable_fallback()
        karta = copy.copy(wzor)         # ten sam tokenizer i etykiety, inna sesja
        karta._session = sesja
        # próba na znanym zdaniu: karta ma dawać poprawne wyniki, a przy okazji się rozgrzewa
        return karta if any(e.group.startswith("nam_liv") for e in karta.entities("Jan Kowalski mieszka w Płocku.")) else None
    except Exception:
        return None


class _FastPDN:
    """FastPDN na karcie, a gdy jej brak albo zawiedzie w trakcie – na procesorze."""

    def __init__(self, procesor, karta=True):
        self.procesor = procesor
        self.karta = _na_karcie(procesor) if karta else None

    def entities(self, tekst):
        karta = self.karta
        if karta:
            try:
                return karta.entities(tekst)
            except Exception:           # np. brak pamięci karty: cały tekst jeszcze raz na procesorze
                self.karta = None
        return self.procesor.entities(tekst)

    def zwolnij_karte(self):
        self.karta = None
        gc.collect()        # sesja onnxruntime oddaje pamięć karty dopiero, gdy znika obiekt

    def wez_karte(self):
        self.karta = self.karta or _na_karcie(self.procesor)


def _zaladuj(karta=True):
    global _modele
    with _blokada:
        if _modele is None:
            try:
                from polanon import Anonymizer, default_guards
                from polanon.guards._fastpdn import FastPDN

                straznicy = default_guards(spacy_model=SPACY_MODEL)
                polanon = Anonymizer(straznicy, institutions="masked")
                ner = next(g for g in straznicy if g.name == "spacy_ner")
                nlp = ner._nlp = _Podsluch(ner._get_pipeline())
                ner.cache_texts = 0     # przy trafieniu w pamięć podręczną podsłuch nic by nie dostał
                _modele = (polanon, nlp, _FastPDN(FastPDN(katalog_fastpdn()), karta))
            except Exception as e:
                raise BrakModeli(f"Modele wykrywania nie działają, dokument nie został przeanalizowany: {e}") from e
    return _modele


def zwolnij_karte():
    """Oddaje pamięć karty; reszta modeli zostaje w RAM. Do następnego wez_karte() liczy procesor."""
    if _modele:
        _modele[2].zwolnij_karte()


def wez_karte():
    """Modele gotowe do pracy, FastPDN na karcie (gdy jest wolna). Zwraca "karta" albo "procesor"."""
    fast = _zaladuj(karta=False)[2]
    fast.wez_karte()
    return "karta" if fast.karta else "procesor"


def gotowe():
    return _modele is not None


def rozgrzej(karta=True):
    """Ładowanie w tle przy starcie programu; błąd wyjdzie przy pierwszej analizie."""
    def w_tle():
        try:
            _zaladuj(karta)
        except BrakModeli:
            pass
    threading.Thread(target=w_tle, daemon=True).start()


def _surowe(tekst, kawalki):
    """Trafienia spaCy z podsłuchu, przeliczone na pozycje w tekście."""
    from polanon._view import detection_view
    from polanon.types import Span

    # polanon czyta tekst po normalizacji (twarde spacje, znaki niewidoczne) i w kawałkach
    widok, poz, w = detection_view(tekst), 0, []
    for kawalek, trafienia in kawalki:
        for s, e, etykieta in trafienia:
            if etykieta in _SPACY:
                x = Span(poz + s, poz + e, "PERSON", 1.0, "spacy_ner")
                x = x if widok is None else widok.to_original(x)
                w.append((x.start, x.end, _SPACY[etykieta]))
        poz += len(kawalek)
    if poz != len(tekst if widok is None else widok.text):
        raise BrakModeli("spaCy nie przeczytał całego tekstu, dokument nie został przeanalizowany")
    return w


def spany(tekst):
    """[(start, koniec, rodzaj)] – wszystkie trafienia wszystkich warstw (mogą się nakładać)."""
    if not tekst.strip():
        return []
    polanon, nlp, fastpdn = _zaladuj()
    with _blokada:      # podsłuch jest wspólny, więc jeden tekst naraz
        nlp.kawalki.clear()
        trafienia = polanon.anonymize_sync(tekst).spans
        kawalki = list(nlp.kawalki)
        nlp.kawalki.clear()     # nie trzymać tekstu dokumentu w pamięci
    # DANE: pozostałe rodzaje polanon (numery, sygnatury, sekrety...)
    w = [(x.start, x.end, _POLANON.get(x.entity_type, "DANE")) for x in trafienia]
    w += _surowe(tekst, kawalki)
    for e in fastpdn.entities(tekst):
        rodzaj = next((r for p, r in _FASTPDN if e.group.startswith(p)), None)
        if rodzaj:
            w.append((e.start, e.end, rodzaj))
    return w
