# -*- coding: utf-8 -*-
"""Odczyt tekstu i zamiana fragmentów w plikach .docx (z zachowaniem formatowania) oraz .txt.

Word dzieli akapit na kawałki (runy) o różnym formacie; jedno nazwisko może leżeć w kilku
kawałkach. Dlatego zamiana działa na całym akapicie: łączy teksty kawałków, znajduje
fragment, a nowy tekst wstawia do pierwszego kawałka (zachowując jego format)."""

import copy
import io
import re
import zipfile
from html import unescape
from urllib.parse import unquote

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from lxml import etree

W_P, W_T, W_R = qn("w:p"), qn("w:t"), qn("w:r")
OBSLUGIWANE = (".docx", ".txt", ".md", ".ods", ".doc", ".xlsx", ".pdf")  # import ze źródeł
OD_AI = tuple(x for x in OBSLUGIWANE if x != ".pdf")             # odpowiedzi modelu (przywracanie)
DO_KONWERSJI = (".doc", ".xlsx")                                 # mają format roboczy (.docx / .ods)


# ---------------- części dokumentu ----------------

def _czesci_xml(doc):
    """Wszystkie części XML z tekstem: treść, nagłówki, stopki, przypisy, komentarze.
    Części, których python-docx nie rozbiera (przypisy, people.xml…), rozbieramy tu raz na dokument."""
    widziane = set()
    for part in doc.part.package.iter_parts():
        nazwa = str(part.partname)
        if id(part) in widziane or not nazwa.lower().endswith(".xml") or nazwa.startswith(("/docProps/", "/customXml/")):
            continue
        widziane.add(id(part))
        if hasattr(part, "_element"):
            yield nazwa, part._element
            continue
        if not hasattr(part, "_drzewo"):
            part._drzewo = parse_xml(part.blob)
        yield nazwa, part._drzewo


def _zapisz_docx(doc):
    for part in doc.part.package.iter_parts():
        if hasattr(part, "_drzewo"):
            part._blob = etree.tostring(part._drzewo, xml_declaration=True, encoding="UTF-8", standalone=True)
    bufor = io.BytesIO()
    doc.save(bufor)
    return bufor.getvalue()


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


NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_VML = "{urn:schemas-microsoft-com:vml}"
NS_OFFICE = "{urn:schemas-microsoft-com:office:office}"
# pola Worda, których treścią jest adres lub ścieżka
POLA_Z_ADRESEM = re.compile(r"\s*(?:HYPERLINK|INCLUDEPICTURE|INCLUDETEXT|LINK|DDE|DDEAUTO|DATABASE|IMPORT|INCLUDE)\b", re.I)
POLE_WEWNETRZNE = re.compile(r'\s*HYPERLINK\s+\\l\s+("[^"]*"|\S+)', re.I)


def _nazwa(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _neutralne_pole(instr):
    """Treść pola bez adresu; None = pole bez adresu, zostaje jak jest."""
    if not POLA_Z_ADRESEM.match(instr):
        return None
    m = POLE_WEWNETRZNE.match(instr)
    return f" HYPERLINK \\l {m.group(1)} " if m else ' HYPERLINK "about:blank" '


def _usun_adresy_i_opisy(doc):
    """Adresy linków zewnętrznych, opisy obrazów, ścieżki szablonów i części z danymi spoza treści."""
    pakiet = doc.part.package
    for part in [pakiet] + list(pakiet.iter_parts()):
        for rid, rel in list(part.rels.items()):
            if rel.reltype.endswith(("/customXml", "/custom-properties", "/attachedTemplate", "/mailMergeSource",
                                     "/mailMergeHeaderSource", "/recipientData")):
                del part.rels[rid]
            elif rel.is_external:
                rel._target = "about:blank"
    for _nazwa_czesci, el in _czesci_xml(doc):
        for tag in ("w:attachedTemplate", "w:docVars", "w:mailMerge", "w:tblCaption", "w:tblDescription"):
            for x in list(el.iter(qn(tag))):
                x.getparent().remove(x)
        stos = []
        for x in el.iter():
            n = _nazwa(x)
            if n in ("docPr", "cNvPr"):
                for a in ("descr", "title"):
                    x.attrib.pop(a, None)
                if "name" in x.attrib:
                    x.set("name", "obiekt " + x.get("id", ""))
            elif n in ("hlinkClick", "hlinkHover"):
                x.attrib.pop("tooltip", None)
            elif n == "hyperlink":
                x.attrib.pop(qn("w:tooltip"), None)
            elif x.tag is not etree.Comment and isinstance(x.tag, str) and x.tag.startswith(NS_VML):
                for a in ("alt", "title", "href", NS_OFFICE + "title", NS_OFFICE + "href"):
                    x.attrib.pop(a, None)
            elif n == "fldSimple":
                nowe = _neutralne_pole(x.get(qn("w:instr")) or "")
                if nowe is not None:
                    x.set(qn("w:instr"), nowe)
            elif n == "fldChar":
                rodzaj = x.get(qn("w:fldCharType"))
                if rodzaj == "begin":
                    stos.append([])
                elif stos and rodzaj in ("separate", "end"):
                    kawalki = stos[-1]      # treść pola bywa podzielona na kilka kawałków
                    nowe = _neutralne_pole("".join(k.text or "" for k in kawalki)) if kawalki else None
                    if nowe is not None:
                        for k in kawalki:
                            k.text = ""
                        kawalki[0].text = nowe
                    stos[-1] = []
                    if rodzaj == "end":
                        stos.pop()
            elif n == "instrText" and stos:
                stos[-1].append(x)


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
                root = etree.fromstring(part.blob)
                for el in list(root):
                    if etree.QName(el).localname in ("Company", "Manager"):
                        el.text = ""
                    elif etree.QName(el).localname in ("Template", "HyperlinkBase", "HLinks", "TitlesOfParts", "HeadingPairs"):
                        root.remove(el)
                part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            except Exception:
                pass
    _usun_adresy_i_opisy(doc)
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
        # pozostałe ślady z autorem (zmiany formatu, wiersze i komórki tabel, zakresy przeniesień)
        for x in list(el.iter()):
            if isinstance(x.tag, str) and (x.get(qn("w:author")) is not None or x.tag.startswith(qn("w:move"))) \
                    and _nazwa(x) != "comment" and x.getparent() is not None:
                x.getparent().remove(x)
        # komentarze
        for tag in ("w:commentRangeStart", "w:commentRangeEnd"):
            for x in list(el.iter(qn(tag))):
                x.getparent().remove(x)
        for x in list(el.iter(qn("w:commentReference"))):
            r = x.getparent()
            if r is not None and r.getparent() is not None:
                r.getparent().remove(r)
        if nazwa.rsplit("/", 1)[-1].startswith(("comments", "people")):
            for x in list(el):
                el.remove(x)


# ---------------- obrazy i obiekty, których program nie czyta ----------------

def obiekty_w_pliku(dane: bytes, nazwa: str) -> list:
    """Obrazy, wykresy i osadzone pliki: program ich nie sprawdza, więc decyduje użytkownik."""
    if nazwa.lower().endswith(".ods"):
        from .ods import obiekty_ods
        return obiekty_ods(dane)
    if not nazwa.lower().endswith(".docx"):
        return []
    wynik = []
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        for n in z.namelist():
            m, krotka = n.lower(), n.rsplit("/", 1)[-1]
            if n.endswith("/") or "thumbnail" in m or m.endswith((".rels", ".odttf")) or "printersettings" in m:
                continue
            if "/media/" in m:
                wynik.append("obraz: " + krotka)
            elif re.search(r"/charts/chart[^/]*\.xml$", m):
                wynik.append("wykres: " + krotka)
            elif re.search(r"/diagrams/data[^/]*\.xml$", m):
                wynik.append("schemat SmartArt: " + krotka)
            elif "/embeddings/" in m or "afchunk" in m or not m.endswith(".xml"):
                wynik.append("osadzony plik: " + krotka)
    return wynik


# ---------------- tekst ----------------

class BladOdczytu(ValueError):
    """Komunikat jest od razu zrozumiały dla użytkownika."""


def odczytaj_tekst(dane: bytes) -> str:
    """Plik tekstowy w UTF-8, UTF-16/32 (ze znacznikiem BOM), Windows-1250 albo ISO-8859-2; inny = odmowa."""
    blad = BladOdczytu("Nie rozpoznaję kodowania tego pliku tekstowego. Zapisz go ponownie jako UTF-8 i zaimportuj jeszcze raz.")
    try:
        if dane.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
            return dane.decode("utf-32")
        if dane.startswith((b"\xff\xfe", b"\xfe\xff")):
            return dane.decode("utf-16")
        if b"\0" in dane:
            raise blad
        try:
            return dane.decode("utf-8-sig")
        except UnicodeDecodeError:
            tekst = dane.decode("cp1250")
    except UnicodeDecodeError:
        raise blad from None
    if re.search(r"[^\W\d_][±¶Ľ¦¬]|[±¶Ľ¦¬][a-ząćęłńóśźż]", tekst):      # ą, ś, ź z ISO-8859-2 czytane jako Windows-1250
        try:
            tekst = dane.decode("iso-8859-2")
        except UnicodeDecodeError:
            raise blad from None
    if re.search(r"[\x00-\x08\x0e-\x1f\x80-\x9f]|[^\W\d_][¤§©®°¸˘˝˛ˇ¨†‡‰][^\W\d_]", tekst):
        raise blad
    return tekst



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
    return odczytaj_tekst(dane)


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
    return _zapisz_docx(doc), licz, "\n".join(linie)


def zamien_plik(dane: bytes, nazwa: str, regex, funkcja, zaznacz=False, czysc=False, tlo_komorki=False):
    if nazwa.lower().endswith(".docx"):
        return zamien_docx(dane, regex, funkcja, zaznacz, czysc)
    if nazwa.lower().endswith(".ods"):
        from .ods import zamien_ods
        return zamien_ods(dane, regex, funkcja, zaznacz, czysc, tlo_komorki)
    tekst = odczytaj_tekst(dane)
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


def wymaz_wszedzie(dane: bytes, nazwa: str, regex, zamiennik="ukryte") -> bytes:
    """Ostatnia deska ratunku: wartość znika z każdego tekstu i atrybutu XML w .docx/.ods (bez relacji i spisu części)."""
    if not nazwa.lower().endswith((".docx", ".ods")):
        return dane
    wyj = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(dane)) as z, zipfile.ZipFile(wyj, "w", zipfile.ZIP_DEFLATED) as zo:
        for info in z.infolist():
            tresc = z.read(info)
            if info.filename.endswith(".xml") and info.filename not in ("[Content_Types].xml", "META-INF/manifest.xml"):
                root = etree.fromstring(tresc, etree.XMLParser(resolve_entities=False, huge_tree=True))
                zmian = 0
                for el in root.iter(etree.Element):
                    for pole in ("text", "tail"):
                        nowy, n = regex.subn(zamiennik, getattr(el, pole) or "")
                        if n:
                            setattr(el, pole, nowy)
                            zmian += n
                    for k, v in el.attrib.items():
                        nowy, n = regex.subn(zamiennik, v)
                        if n:
                            el.set(k, nowy)
                            zmian += n
                if zmian:
                    tresc = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zo.writestr(info, tresc)
    return wyj.getvalue()


# znaczniki dzielące akapit na kawałki: tekst po obu stronach to jeden ciąg, tak jak przy ukrywaniu
_KAWALKI = re.compile(r"</?(?:w:(?:r|t|rPr|proofErr|bookmarkStart|bookmarkEnd|hyperlink|smartTag|sdt|sdtContent|lastRenderedPageBreak|"
                      r"noProof|lang|b|bCs|i|iCs|u|strike|color|sz|szCs|rFonts|rStyle|highlight|shd|vertAlign|spacing|kern|"
                      r"position|w|caps|smallCaps)|a:(?:r|t|rPr))(?:\s[^<>]*)?/?>")


# atrybuty techniczne: nazwy czcionek i stylów Worda („Times New Roman”) to nie dane osobowe
_BEZ_ATRYBUTOW = {"rFonts", "font", "lsdException", "latin", "ea", "cs", "sym", "pStyle", "rStyle", "tblStyle", "basedOn",
                  "next", "link", "lang", "altName"}


def _wartosci_atrybutow(xml: bytes) -> str:
    try:
        root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, huge_tree=True))
    except etree.XMLSyntaxError:
        return unescape(xml.decode("utf-8", errors="replace"))
    wynik = []
    for el in root.iter():
        n = _nazwa(el)
        if not n or n in _BEZ_ATRYBUTOW or (n in ("name", "style") and el.getparent() is not None and not any(
                e.get(qn("w:customStyle")) for e in (el, el.getparent()))):
            continue
        for a, v in el.attrib.items():
            if n.startswith("rsid") or etree.QName(a).localname.startswith(("rsid", "paraId", "textId")):
                continue        # losowe numery edycji Worda
            wynik.append(v)
            if "%" in v:
                wynik.append(unquote(v))
    return "\n".join(wynik)


def wszystkie_teksty_docx(dane: bytes) -> str:
    """Tekst i wartości atrybutów ze WSZYSTKICH części XML pliku (do kontroli szczelności)."""
    wynik = []
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        for n in z.namelist():
            if "thumbnail" in n.lower():
                wynik.append("MINIATURA_W_PLIKU")
            if n.endswith((".xml", ".rels")):
                surowe = z.read(n)
                xml = surowe.decode("utf-8", errors="replace")
                wynik.append(unescape(re.sub(r"<[^>]+>", " ", _KAWALKI.sub("", xml))))
                wynik.append(unescape(re.sub(r"<[^>]+>", "", xml)))
                if "/theme/" not in n:
                    wynik.append(_wartosci_atrybutow(surowe))
    return "\n".join(wynik)
