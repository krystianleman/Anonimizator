# -*- coding: utf-8 -*-
"""Odczyt tekstu i zamiana fragmentów w plikach .docx (z zachowaniem formatowania) oraz .txt.

Word dzieli akapit na kawałki (runy) o różnym formacie; jedno nazwisko może leżeć w kilku
kawałkach. Dlatego zamiana działa na całym akapicie: łączy teksty kawałków, znajduje
fragment, a nowy tekst wstawia do pierwszego kawałka (zachowując jego format)."""

import copy
import io
import re

from docx import Document
from docx.oxml.ns import qn

W_P, W_T, W_R = qn("w:p"), qn("w:t"), qn("w:r")
OBSLUGIWANE = (".docx", ".txt", ".md", ".ods", ".doc", ".xlsx")  # import ze źródeł
OD_AI = OBSLUGIWANE                                              # odpowiedzi modelu (przywracanie)
DO_KONWERSJI = (".doc", ".xlsx")                                 # mają format roboczy (.docx / .ods)
NIEWSPIERANE = (".pdf",)                                         # jawnie zablokowane (decyzja 2026-11-29)


# ---------------- części dokumentu ----------------

def _czesci_xml(doc):
    """Wszystkie części XML z tekstem: treść, nagłówki, stopki, przypisy, komentarze."""
    widziane = set()
    for rel_part in doc.part.package.iter_parts():
        nazwa = str(rel_part.partname)
        if not nazwa.startswith("/word/") or not hasattr(rel_part, "_element"):
            continue
        if id(rel_part) in widziane:
            continue
        widziane.add(id(rel_part))
        yield nazwa, rel_part._element


def _akapity(element):
    """Lista akapitów; dla każdego lista jego własnych w:t (bez akapitów zagnieżdżonych w polach tekstowych)."""
    wynik = []
    for p in element.iter(W_P):
        ts = []
        for t in p.iter(W_T):
            rodzic = t.getparent()
            while rodzic is not None and rodzic.tag != W_P:
                rodzic = rodzic.getparent()
            if rodzic is p:
                ts.append(t)
        if ts:
            wynik.append(ts)
    return wynik


def wyczysc_metadane_i_slady(doc):
    """Usuwa autora, komentarze i śledzone zmiany (mogą zawierać dane osobowe)."""
    cp = doc.core_properties
    for pole in ("author", "last_modified_by", "title", "subject", "keywords", "comments", "category",
                 "identifier", "content_status"):
        try:
            setattr(cp, pole, "")
        except Exception:
            pass
    # miniatura dokumentu (obrazek pierwszej strony z danymi osobowymi) – usuwamy relację z pakietu
    pakiet = doc.part.package
    for rid, rel in list(pakiet.rels.items()):
        if rel.reltype.endswith("/thumbnail"):
            del pakiet.rels[rid]
    for part in doc.part.package.iter_parts():
        nazwa = str(part.partname)
        if nazwa == "/docProps/app.xml":
            try:
                from lxml import etree
                root = etree.fromstring(part.blob)
                for el in list(root):
                    if etree.QName(el).localname in ("Company", "Manager"):
                        el.text = ""
                part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            except Exception:
                pass
    for nazwa, el in _czesci_xml(doc):
        # śledzone zmiany: usunięte fragmenty precz, wstawione – zaakceptuj
        for tag in ("w:del", "w:moveFrom"):
            for x in list(el.iter(qn(tag))):
                x.getparent().remove(x)
        for tag in ("w:ins", "w:moveTo"):
            for x in list(el.iter(qn(tag))):
                rodzic = x.getparent()
                idx = rodzic.index(x)
                for dziecko in list(x):
                    rodzic.insert(idx, dziecko)
                    idx += 1
                rodzic.remove(x)
        # komentarze
        for tag in ("w:commentRangeStart", "w:commentRangeEnd"):
            for x in list(el.iter(qn(tag))):
                x.getparent().remove(x)
        for x in list(el.iter(qn("w:commentReference"))):
            r = x.getparent()
            if r is not None and r.getparent() is not None:
                r.getparent().remove(r)
        if nazwa.endswith(("comments.xml", "people.xml", "commentsExtended.xml", "commentsIds.xml")):
            for x in list(el):
                el.remove(x)


# ---------------- tekst ----------------

def tekst_docx(dane: bytes) -> str:
    doc = Document(io.BytesIO(dane))
    linie = []
    for _n, el in _czesci_xml(doc):
        for ts in _akapity(el):
            linie.append("".join(t.text or "" for t in ts))
    return "\n".join(linie)


def tekst_pliku(dane: bytes, nazwa: str) -> str:
    if nazwa.lower().endswith(".docx"):
        return tekst_docx(dane)
    if nazwa.lower().endswith(".ods"):
        from .ods import tekst_ods
        return tekst_ods(dane)
    return dane.decode("utf-8-sig", errors="replace")


# ---------------- zamiana ----------------

def _zamien_w_akapicie(ts, regex, funkcja, zaznacz):
    teksty = [t.text or "" for t in ts]
    caly = "".join(teksty)
    trafienia = [(m.start(), m.end(), funkcja(m)) for m in regex.finditer(caly)]
    trafienia = [x for x in trafienia if x[2] is not None]
    if not trafienia:
        return 0
    poczatki = []
    pos = 0
    for tx in teksty:
        poczatki.append(pos)
        pos += len(tx)

    def gdzie(znak):
        for k in range(len(teksty) - 1, -1, -1):
            if poczatki[k] <= znak:
                return k
        return 0

    zakresy = {k: [] for k in range(len(ts))}   # wstawione fragmenty do podświetlenia
    for s, e, nowy in reversed(trafienia):
        i, j = gdzie(s), gdzie(e - 1)
        ls = s - poczatki[i]
        if i == j:
            le = e - poczatki[i]
            stary_len = le - ls
            teksty[i] = teksty[i][:ls] + nowy + teksty[i][le:]
        else:
            stary_len = len(teksty[i]) - ls
            teksty[i] = teksty[i][:ls] + nowy
            for k in range(i + 1, j):
                teksty[k] = ""
            teksty[j] = teksty[j][e - poczatki[j]:]
        delta = len(nowy) - stary_len
        zakresy[i] = [(p + delta, d) if p > ls else (p, d) for p, d in zakresy[i]]
        zakresy[i].append((ls, len(nowy)))
    for t, tx in zip(ts, teksty):
        if t.text != tx:
            t.text = tx
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    if zaznacz:
        for k, zak in zakresy.items():
            if zak:
                _podswietl(ts[k], sorted(zak))
    return len(trafienia)


def _podswietl(t, zakresy):
    """Dzieli kawałek tekstu tak, by wstawione fragmenty miały żółte tło."""
    r = t.getparent()
    if r is None or r.tag != W_R or len(r.findall(W_T)) != 1:
        return
    tekst = t.text or ""
    odcinki, pos = [], 0
    for p, d in zakresy:
        if p > pos:
            odcinki.append((tekst[pos:p], False))
        odcinki.append((tekst[p:p + d], True))
        pos = p + d
    if pos < len(tekst):
        odcinki.append((tekst[pos:], False))
    rodzic = r.getparent()
    idx = rodzic.index(r)
    for tx, hl in odcinki:
        if not tx:
            continue
        nr = copy.deepcopy(r)
        nt = nr.find(W_T)
        nt.text = tx
        nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        if hl:
            rpr = nr.find(qn("w:rPr"))
            if rpr is None:
                rpr = nr.makeelement(qn("w:rPr"), {})
                nr.insert(0, rpr)
            for stary in rpr.findall(qn("w:highlight")):
                rpr.remove(stary)
            h = rpr.makeelement(qn("w:highlight"), {qn("w:val"): "yellow"})
            rpr.append(h)
        idx += 1
        rodzic.insert(idx, nr)
    rodzic.remove(r)


def zamien_docx(dane: bytes, regex, funkcja, zaznacz=False, czysc=False):
    """Zwraca (nowe_bajty, liczba_zamian, tekst_po_zmianie)."""
    doc = Document(io.BytesIO(dane))
    if czysc:
        wyczysc_metadane_i_slady(doc)
    licz = 0
    linie = []
    for _n, el in _czesci_xml(doc):
        for ts in _akapity(el):
            licz += _zamien_w_akapicie(ts, regex, funkcja, zaznacz)
            linie.append("".join(t.text or "" for t in ts))
    bufor = io.BytesIO()
    doc.save(bufor)
    return bufor.getvalue(), licz, "\n".join(linie)


def zamien_plik(dane: bytes, nazwa: str, regex, funkcja, zaznacz=False, czysc=False, tlo_komorki=False):
    if nazwa.lower().endswith(".docx"):
        return zamien_docx(dane, regex, funkcja, zaznacz, czysc)
    if nazwa.lower().endswith(".ods"):
        from .ods import zamien_ods
        return zamien_ods(dane, regex, funkcja, zaznacz, czysc, tlo_komorki)
    tekst = dane.decode("utf-8-sig", errors="replace")
    licz = 0

    def f(m):
        nonlocal licz
        w = funkcja(m)
        if w is None:
            return m.group(0)
        licz += 1
        return w

    nowy = regex.sub(f, tekst)
    return nowy.encode("utf-8"), licz, nowy


def wszystkie_teksty_docx(dane: bytes) -> str:
    """Surowy tekst ze WSZYSTKICH części XML pliku (do kontroli szczelności)."""
    import zipfile
    wynik = []
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        for n in z.namelist():
            if "thumbnail" in n.lower():
                wynik.append("MINIATURA_W_PLIKU")
            if n.endswith((".xml", ".rels")):
                xml = z.read(n).decode("utf-8", errors="replace")
                wynik.append(re.sub(r"<[^>]+>", " ", xml))
                wynik.append(re.sub(r"<[^>]+>", "", xml))
    return "\n".join(wynik)
