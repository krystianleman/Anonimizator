# -*- coding: utf-8 -*-
"""Obsługa arkuszy LibreOffice Calc (.ods): odczyt tekstu i zamiana fragmentów.

.ods to archiwum zip z plikami XML. Tekst komórek, nagłówków i stopek leży w elementach
text:p / text:h (content.xml, styles.xml). Zamiana działa jak w .docx: na całym akapicie,
z zachowaniem formatowania (spany), a wstawione fragmenty dostają żółte tło.
Dodatkowo: nazwy arkuszy (bez nawiasów kwadratowych, bo są niedozwolone w nazwach arkuszy),
adresy i formuły odwołujące się do tych nazw, wartości liczbowe komórek (np. PESEL zapisany
jako liczba), a z pliku znikają komentarze, śledzone zmiany, metadane autora i miniatura."""

import copy
import io
import re
import zipfile
from html import unescape
from urllib.parse import unquote

from lxml import etree

NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    "dc": "http://purl.org/dc/elements/1.1/",
    "meta": "urn:oasis:names:tc:opendocument:xmlns:meta:1.0",
    "calcext": "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0",
    "xlink": "http://www.w3.org/1999/xlink",
}


def _q(nazwa):
    p, l = nazwa.split(":")
    return "{%s}%s" % (NS[p], l)


T_P, T_H, T_SPAN, T_A = _q("text:p"), _q("text:h"), _q("text:span"), _q("text:a")
STYL_HL = "AnonimizatorZaznaczenie"

# atrybuty z odwołaniami do nazw arkuszy / tekstem (formuły, adresy, wartości tekstowe)
ATR_ODWOLANIA = [_q(x) for x in (
    "table:formula", "table:cell-range-address", "table:print-ranges", "table:target-range-address",
    "table:base-cell-address", "table:condition", "table:expression", "table:cell-range-address",
)] + [_q("xlink:href")]
ATR_TEKST = [_q("office:string-value")]
# formuła, która łączy się z siecią albo innym plikiem (z danymi w komórkach byłaby drogą wycieku)
SIECIOWE = re.compile(r"WEBSERVICE|HYPERLINK|\bDDE\b|\bRTD\b|IMPORT(?:XML|DATA|HTML|RANGE|FEED)|[a-z][a-z0-9+.-]+://|"
                      r"mailto:|file:|\\\\", re.I)
ADRES_ZEWN = re.compile(r"[a-z][a-z0-9+.-]*:|/|\.\./|\\", re.I)
NS_SVG = "{urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0}"
NS_SKRYPT = "{urn:oasis:names:tc:opendocument:xmlns:script:1.0}"


class _Slot:
    """Jeden kawałek tekstu w akapicie: elem.text albo elem.tail."""
    __slots__ = ("el", "rodzaj")

    def __init__(self, el, rodzaj):
        self.el, self.rodzaj = el, rodzaj

    @property
    def text(self):
        return (self.el.text if self.rodzaj == "text" else self.el.tail) or ""

    @text.setter
    def text(self, v):
        if self.rodzaj == "text":
            self.el.text = v
        else:
            self.el.tail = v


def _sloty(p):
    wynik = []

    def idz(el):
        wynik.append(_Slot(el, "text"))
        for dz in el:
            if dz.tag in (T_SPAN, T_A):
                idz(dz)
            wynik.append(_Slot(dz, "tail"))

    idz(p)
    return [s for s in wynik if s.text]


def _akapity(root):
    """Akapity i nagłówki (bez zagnieżdżonych w komentarzach – te usuwamy wcześniej)."""
    return list(root.iter(T_P, T_H))


def tekst_akapitu(p):
    return "".join(s.text for s in _sloty(p))


# ---------------- zamiana w akapicie ----------------

def _emituj(slot, kawalki):
    """Wstawia kawałki [(tekst, czy_podswietlic)] w miejsce slotu."""
    el = slot.el
    if slot.rodzaj == "text":
        el.text = ""
        idx, ostatni = 0, None
        rodzic = el
    else:
        rodzic = el.getparent()
        el.tail = ""
        idx, ostatni = rodzic.index(el) + 1, el
    for tx, hl in kawalki:
        if not tx:
            continue
        if hl:
            span = etree.Element(T_SPAN)
            span.set(_q("text:style-name"), STYL_HL)
            span.text = tx
            rodzic.insert(idx, span)
            idx += 1
            ostatni = span
        elif ostatni is None:
            el.text = (el.text or "") + tx
        else:
            ostatni.tail = (ostatni.tail or "") + tx


def _zamien_w_akapicie(p, regex, funkcja, zaznacz):
    sloty = _sloty(p)
    teksty = [s.text for s in sloty]
    caly = "".join(teksty)
    trafienia = [(m.start(), m.end(), funkcja(m)) for m in regex.finditer(caly)]
    trafienia = [x for x in trafienia if x[2] is not None]
    if not trafienia:
        return 0
    poczatki, pos = [], 0
    for tx in teksty:
        poczatki.append(pos)
        pos += len(tx)

    def gdzie(znak):
        for k in range(len(teksty) - 1, -1, -1):
            if poczatki[k] <= znak:
                return k
        return 0

    zakresy = {k: [] for k in range(len(sloty))}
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
        zakresy[i] = [(a + delta, b) if a > ls else (a, b) for a, b in zakresy[i]]
        zakresy[i].append((ls, len(nowy)))
    for k, (sl, tx) in enumerate(zip(sloty, teksty)):
        if sl.text == tx and not zakresy[k]:
            continue
        if zaznacz and zakresy[k]:
            kaw, pos = [], 0
            for a, b in sorted(zakresy[k]):
                kaw.append((tx[pos:a], False))
                kaw.append((tx[a:a + b], True))
                pos = a + b
            kaw.append((tx[pos:], False))
            _emituj(sl, kaw)
        else:
            sl.text = tx
    return len(trafienia)


def _dodaj_styl_zaznaczenia(styles_root):
    if styles_root is None:
        return
    auto = styles_root.find(_q("office:automatic-styles"))
    if auto is None:
        auto = etree.SubElement(styles_root, _q("office:automatic-styles"))
    if any(s.get(_q("style:name")) == STYL_HL for s in auto):
        return
    st = etree.SubElement(auto, _q("style:style"))
    st.set(_q("style:name"), STYL_HL)
    st.set(_q("style:family"), "text")
    tp = etree.SubElement(st, _q("style:text-properties"))
    tp.set(_q("fo:background-color"), "#ffff00")


# ---------------- nazwy stylów i ustawienia (LibreOffice nazywa style stron od arkusza) ----------------

_NS_CONFIG = "urn:oasis:names:tc:opendocument:xmlns:config:1.0"
ATR_NAZWY = [_q("style:name"), _q("style:display-name"), _q("style:master-page-name"),
             _q("style:next-style-name"), "{%s}name" % _NS_CONFIG]


def _dekoduj(v):
    return re.sub(r"_([0-9a-fA-F]{2})_", lambda m: chr(int(m.group(1), 16)), v)


def _koduj(v):
    return v.replace("_", "_5f_").replace(" ", "_20_")


def _zamien_nazwy(root, regex, bez_nawiasow):
    """Zamienia dane osobowe w nazwach stylów/ustawień (też w zapisie kodowanym _20_)."""
    for el in root.iter():
        for a in ATR_NAZWY:
            v = el.get(a)
            if not v:
                continue
            dek = _dekoduj(v)
            nowa = regex.sub(lambda m: bez_nawiasow(m) or m.group(0), dek)
            if nowa != dek:
                el.set(a, _koduj(nowa) if a == _q("style:name") or a == _q("style:master-page-name")
                       or a == _q("style:next-style-name") else nowa)


# ---------------- czyszczenie ----------------

def _usun(el):
    rodzic = el.getparent()
    if rodzic is None:
        return
    ogon = el.tail
    if ogon:
        poprz = el.getprevious()
        if poprz is not None:
            poprz.tail = (poprz.tail or "") + ogon
        else:
            rodzic.text = (rodzic.text or "") + ogon
    rodzic.remove(el)


def _wyczysc_tresc(root):
    for tag in ("office:annotation", "office:annotation-end", "text:tracked-changes", "text:change",
                "text:change-start", "text:change-end"):
        for x in list(root.iter(_q(tag))):
            _usun(x)


def _wyczysc_adresy(root):
    """Adresy linków i plików zewnętrznych, opisy obrazów."""
    for tag in (NS_SVG + "title", NS_SVG + "desc", _q("table:cell-range-source"), _q("table:table-source")):
        for x in list(root.iter(tag)):
            _usun(x)
    for x in root.iter(etree.Element):
        href = x.get(_q("xlink:href"))
        if href and not x.tag.startswith(NS_SKRYPT) and ADRES_ZEWN.match(href):
            x.set(_q("xlink:href"), "#")
        if x.tag == T_A:
            for a in ("office:title", "office:name"):
                x.attrib.pop(_q(a), None)


def _usun_formuly_sieciowe(root):
    """Zostaje ostatnia wartość komórki, znika sama formuła."""
    for x in root.iter(etree.Element):
        if SIECIOWE.search(x.get(_q("table:formula")) or ""):
            del x.attrib[_q("table:formula")]


def _wyczysc_meta(root):
    for x in list(root.iter(_q("meta:template"))):
        _usun(x)
    for tag in ("dc:creator", "meta:initial-creator", "dc:title", "dc:subject", "meta:keyword", "dc:description",
                "meta:printed-by", "meta:user-defined", "dc:language"):
        for x in list(root.iter(_q(tag))):
            if tag == "dc:language":
                continue
            x.text = ""
            for a in list(x.attrib):
                if a.endswith("}name"):
                    del x.attrib[a]
    for x in root.iter(_q("meta:generator")):
        x.text = ""


# ---------------- plik ----------------

def _wczytaj(dane):
    z = zipfile.ZipFile(io.BytesIO(dane))
    return z, {n: z.read(n) for n in z.namelist()}


def _parsuj(b):
    return etree.fromstring(b, etree.XMLParser(resolve_entities=False, remove_blank_text=False))


def _zapisz(zrodlo_zip, czesci):
    wyj = io.BytesIO()
    with zipfile.ZipFile(wyj, "w") as zo:
        # mimetype musi być pierwszy i nieskompresowany
        if "mimetype" in czesci:
            zo.writestr(zipfile.ZipInfo("mimetype"), czesci["mimetype"], compress_type=zipfile.ZIP_STORED)
        for info in zrodlo_zip.infolist():
            n = info.filename
            if n == "mimetype" or n not in czesci:
                continue
            zo.writestr(n, czesci[n], compress_type=zipfile.ZIP_DEFLATED)
    return wyj.getvalue()


def obiekty_ods(dane: bytes) -> list:
    """Obrazy i osadzone obiekty (wykresy, pliki), których program nie czyta."""
    _z, czesci = _wczytaj(dane)
    wynik, obiekty = [], set()
    for n in czesci:
        gora = n.split("/", 1)[0]
        if n.endswith("/") or n in ("mimetype", "layout-cache") or gora in (
                "Thumbnails", "Configurations2", "ObjectReplacements", "META-INF"):
            continue
        if gora == "Pictures":
            wynik.append("obraz: " + n.rsplit("/", 1)[-1])
        elif gora.startswith("Object "):
            if gora not in obiekty:
                obiekty.add(gora)
                wynik.append("wykres lub osadzony obiekt: " + gora)
        elif not n.endswith((".xml", ".rdf")):
            wynik.append("osadzony plik: " + n)
    if b"binary-data" in czesci.get("content.xml", b""):
        wynik.append("obraz wbudowany w arkusz")
    return wynik


def _akapity_pliku(czesci):
    """Zwraca listę (nazwa_pliku, root) dla content.xml i styles.xml."""
    wynik = []
    for n in ("content.xml", "styles.xml"):
        if n in czesci:
            wynik.append((n, _parsuj(czesci[n])))
    return wynik


def tekst_ods(dane: bytes) -> str:
    _z, czesci = _wczytaj(dane)
    linie = []
    for n, root in _akapity_pliku(czesci):
        if n == "content.xml":
            for t in root.iter(_q("table:table")):
                linie.append(t.get(_q("table:name")) or "")
        for p in _akapity(root):
            tx = tekst_akapitu(p)
            if tx:
                linie.append(tx)
    return "\n".join(linie)


def _styl_komorki_zaznaczonej(root, cache, nazwa):
    """Nowy styl komórki = styl oryginalny + żółte tło (tło komórki przeżywa konwersję do .xlsx,
    w odróżnieniu od podświetlenia tekstu)."""
    if nazwa in cache:
        return cache[nazwa]
    auto = root.find(_q("office:automatic-styles"))
    nowa = "AnonKom_" + (nazwa or "domyslny")
    zr = next((s for s in auto if s.get(_q("style:name")) == nazwa and s.get(_q("style:family")) == "table-cell"),
              None) if nazwa else None
    if zr is not None:
        st = copy.deepcopy(zr)
        st.set(_q("style:name"), nowa)
    else:
        st = etree.Element(_q("style:style"))
        st.set(_q("style:name"), nowa)
        st.set(_q("style:family"), "table-cell")
        st.set(_q("style:parent-style-name"), nazwa or "Default")
    tp = st.find(_q("style:table-cell-properties"))
    if tp is None:
        tp = etree.SubElement(st, _q("style:table-cell-properties"))
        if st.find(_q("style:text-properties")) is not None:
            st.remove(tp)
            st.insert(list(st).index(st.find(_q("style:text-properties"))), tp)
    tp.set(_q("fo:background-color"), "#ffff00")
    auto.append(st)
    cache[nazwa] = nowa
    return nowa


def zamien_ods(dane: bytes, regex, funkcja, zaznacz=False, czysc=False, tlo_komorki=False):
    """Zwraca (nowe_bajty, liczba_zamian, tekst_po_zmianie). tlo_komorki: dodatkowo żółte tło komórek ze zmianą."""
    zr, czesci = _wczytaj(dane)
    licz = 0
    linie = []
    drzewa = dict(_akapity_pliku(czesci))
    if czysc:
        for root in drzewa.values():
            _wyczysc_tresc(root)
            _wyczysc_adresy(root)
        if "meta.xml" in czesci:
            m = _parsuj(czesci["meta.xml"])
            _wyczysc_meta(m)
            czesci["meta.xml"] = etree.tostring(m, xml_declaration=True, encoding="UTF-8")
        for n in [n for n in czesci if n.startswith("Thumbnails/")]:
            del czesci[n]
        if "META-INF/manifest.xml" in czesci:
            mf = _parsuj(czesci["META-INF/manifest.xml"])
            for fe in list(mf):
                if (fe.get("{urn:oasis:names:tc:opendocument:xmlns:manifest:1.0}full-path") or "").startswith(
                        "Thumbnails/"):
                    mf.remove(fe)
            czesci["META-INF/manifest.xml"] = etree.tostring(mf, xml_declaration=True, encoding="UTF-8")

    # też przy przywracaniu: formuła z odpowiedzi AI mogłaby wysłać dane z sąsiednich komórek
    for root in drzewa.values():
        _usun_formuly_sieciowe(root)

    def bez_nawiasow(m):
        w = funkcja(m)
        # nazwa arkusza nie może mieć dwukropka, więc dopisek formy odpada
        return None if w is None else re.sub(r"^\[([A-Z_]+_N?\d+(?:_\d+)?)[^\]]*\]$", r"\1", w).replace("[", "").replace("]", "")

    for n, root in drzewa.items():
        if n == "content.xml":
            # komórki: zmiana wartości liczbowych/formuł, gdy zmienił się ich wyświetlany tekst
            styl_cache = {}
            for kom in root.iter(_q("table:table-cell"), _q("table:covered-table-cell")):
                kom_licz = sum(_zamien_w_akapicie(p, regex, funkcja, zaznacz) for p in kom.iter(T_P))
                licz += kom_licz
                typ = kom.get(_q("office:value-type"))
                zmienione = kom_licz > 0
                if zmienione and tlo_komorki:
                    kom.set(_q("table:style-name"),
                            _styl_komorki_zaznaczonej(root, styl_cache, kom.get(_q("table:style-name"))))
                if zmienione and typ in ("float", "percentage", "currency", "date", "time", "boolean"):
                    kom.set(_q("office:value-type"), "string")
                    kom.set(_q("calcext:value-type"), "string")
                    for a in ("office:value", "office:date-value", "office:time-value", "office:boolean-value",
                              "office:currency"):
                        if _q(a) in kom.attrib:
                            del kom.attrib[_q(a)]
                    kom.attrib.pop(_q("table:formula"), None)
                    sv = "".join(tekst_akapitu(p) for p in kom.iter(T_P))
                    kom.set(_q("office:string-value"), sv)
                elif zmienione and _q("table:formula") in kom.attrib:
                    del kom.attrib[_q("table:formula")]
            # reszta akapitów poza komórkami (opisy, pola tekstowe)
            for p in _akapity(root):
                rodzic, w_komorce = p.getparent(), False
                while rodzic is not None:
                    if rodzic.tag in (_q("table:table-cell"), _q("table:covered-table-cell")):
                        w_komorce = True
                        break
                    rodzic = rodzic.getparent()
                if not w_komorce:
                    licz += _zamien_w_akapicie(p, regex, funkcja, zaznacz)
            # nazwy arkuszy i odwołania do nich
            for t in root.iter(_q("table:table")):
                nazwa = t.get(_q("table:name"))
                if nazwa:
                    nowa = regex.sub(lambda m: bez_nawiasow(m) or m.group(0), nazwa)
                    if nowa != nazwa:
                        licz += 1
                        t.set(_q("table:name"), nowa)
            for el in root.iter():
                for a in ATR_ODWOLANIA + ATR_TEKST:
                    v = el.get(a)
                    if v and (czysc or a != _q("xlink:href") and not SIECIOWE.search(v)):
                        nowa = regex.sub(lambda m: bez_nawiasow(m) or m.group(0), v)
                        if nowa != v:
                            el.set(a, nowa)
            for p in _akapity(root):
                linie.append(tekst_akapitu(p))
        else:
            for p in _akapity(root):
                licz += _zamien_w_akapicie(p, regex, funkcja, zaznacz)
                linie.append(tekst_akapitu(p))
    for root in drzewa.values():
        _zamien_nazwy(root, regex, bez_nawiasow)
    if "settings.xml" in czesci:
        ust = _parsuj(czesci["settings.xml"])
        _zamien_nazwy(ust, regex, bez_nawiasow)
        czesci["settings.xml"] = etree.tostring(ust, xml_declaration=True, encoding="UTF-8")
    if zaznacz:
        for n in ("content.xml", "styles.xml"):
            if n in drzewa:
                _dodaj_styl_zaznaczenia(drzewa[n])
    for n, root in drzewa.items():
        czesci[n] = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    return _zapisz(zr, czesci), licz, "\n".join(linie)


def wszystkie_teksty_ods(dane: bytes) -> str:
    """Surowy tekst ze WSZYSTKICH części XML (także wartości atrybutów) – do kontroli szczelności."""
    wynik = []
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        for n in z.namelist():
            if n.endswith((".xml", ".rdf")):
                xml = z.read(n).decode("utf-8", errors="replace")
                wynik.append(re.sub(r"[<>\"=]", " ", xml))
                wynik.append(re.sub(r"[<>\"=]", " ", unquote(unescape(xml))))
                wynik.append(re.sub(r"<[^>]+>", "", xml))
            elif n.startswith("Thumbnails/"):
                wynik.append("MINIATURA_W_PLIKU")
    return "\n".join(wynik)
