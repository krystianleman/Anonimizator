# -*- coding: utf-8 -*-
"""Usuwanie grafik z roboczego .docx / .ods przed powstaniem wersji dla AI: logo, zdjęcia, pieczątki,
znaki wodne, obrazy tła, punktory obrazkowe i pismo odręczne – razem z plikami i relacjami.
Pola tekstowe i grupy kształtów zostają (ich tekst anonimizuje dalsza część programu).
Wykresy, SmartArt i osadzone pliki zostają: o nich decyduje użytkownik."""

import io
import posixpath
import zipfile
from urllib.parse import unquote

from lxml import etree

from .ods import _parsuj, _usun, _zapisz as _zapisz_ods

ROZSZERZENIA = tuple("." + x for x in (
    "png jpg jpeg jpe jfif gif bmp dib rle tif tiff emf wmf emz wmz svg svgz svm webp wdp jxr hdp heic heif avif "
    "jp2 j2k jpx ico cur pct pict pcx eps tga psd xbm xpm pbm pgm ppm ras cgm").split())

NS_VML = "urn:schemas-microsoft-com:vml"
NS_O = "urn:schemas-microsoft-com:office:office"
NS_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
NS_R = ("http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        "http://purl.oclc.org/ooxml/officeDocument/relationships")

NS_DRAW = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
NS_FORM = "{urn:oasis:names:tc:opendocument:xmlns:form:1.0}"
NS_MANIFEST = "{urn:oasis:names:tc:opendocument:xmlns:manifest:1.0}"
BINARNE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}binary-data"


def usun_grafiki(dane: bytes, nazwa: str):
    """Zwraca (bajty, liczba_usuniętych_grafik). Plik bez grafik wraca bez zmian; inne formaty też."""
    n = nazwa.lower()
    if n.endswith(".docx"):
        return _docx(dane)
    if n.endswith(".ods"):
        return _ods(dane)
    return dane, 0


def _lok(el):
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _ns(el):
    return el.tag[1:].split("}", 1)[0] if isinstance(el.tag, str) and el.tag.startswith("{") else ""


def _przodek(el, nazwa):
    p = el.getparent()
    while p is not None and _lok(p) != nazwa:
        p = p.getparent()
    return p


def _xml(root):
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


# ================================================================ .docx

def _zrodlo_rels(n):
    """'word/_rels/header1.xml.rels' -> ('word', 'word/header1.xml')."""
    kat, plik = posixpath.split(n)
    baza = posixpath.dirname(kat)
    return baza, posixpath.join(baza, plik[:-5])


def _docx(dane):
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        nazwy = [i.filename for i in z.infolist()]
        czesci = {n: z.read(n) for n in nazwy}

    typy = _parsuj(czesci["[Content_Types].xml"])
    domyslne = {(e.get("Extension") or "").lower(): (e.get("ContentType") or "").lower()
                for e in typy if _lok(e) == "Default"}
    nadpisane = {(e.get("PartName") or "").lstrip("/").lower(): (e.get("ContentType") or "").lower()
                 for e in typy if _lok(e) == "Override"}

    def typ(n):
        return nadpisane.get(n.lower()) or domyslne.get(n.rsplit(".", 1)[-1].lower(), "")

    grafiki = {n.lower() for n in czesci if not n.endswith(("/", ".rels")) and
               (n.lower().endswith(ROZSZERZENIA) or typ(n).startswith("image/") or typ(n) == "application/inkml+xml")}
    rels = {n: _parsuj(czesci[n]) for n in czesci if n.endswith(".rels")}

    def cel(baza, r):
        t = unquote(r.get("Target") or "")
        return (t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(baza, t))).lower()

    for n, root in rels.items():          # części wskazane jako obraz, choć nazwa i typ tego nie mówią
        baza, _z = _zrodlo_rels(n)
        grafiki |= {cel(baza, r) for r in root
                    if (r.get("Type") or "").endswith(("/image", "/hdphoto")) and r.get("TargetMode") != "External"}

    usuniete_rid, zewnetrzne = {}, set()
    for n, root in rels.items():
        baza, zrodlo = _zrodlo_rels(n)
        for r in list(root):
            obraz = (r.get("Type") or "").endswith(("/image", "/hdphoto"))
            zewn = r.get("TargetMode") == "External"
            if obraz if zewn else cel(baza, r) in grafiki:
                if zewn:
                    zewnetrzne.add(r.get("Target"))
                usuniete_rid.setdefault(zrodlo.lower(), set()).add(r.get("Id"))
                root.remove(r)
                czesci[n] = _xml(root)

    znaki_wodne, zmienione = 0, False
    for n in list(czesci):
        m = n.lower()
        if not m.endswith((".xml", ".vml")) or m == "[content_types].xml" or m in grafiki:
            continue
        try:
            root = _parsuj(czesci[n])
        except etree.XMLSyntaxError:
            continue
        zmiana, wodne = _oczysc_docx_xml(root, usuniete_rid.get(m, set()))
        znaki_wodne += wodne
        if zmiana:
            czesci[n] = _xml(root)
            zmienione = True

    do_usuniecia = [n for n in czesci if n.lower() in grafiki]
    if not (do_usuniecia or usuniete_rid or zmienione):
        return dane, 0
    for n in do_usuniecia:
        del czesci[n]
        kat, plik = posixpath.split(n)
        czesci.pop(posixpath.join(kat, "_rels", plik + ".rels"), None)
    for e in list(typy):
        if _lok(e) == "Override" and (e.get("PartName") or "").lstrip("/").lower() in grafiki:
            typy.remove(e)
    czesci["[Content_Types].xml"] = _xml(typy)

    wyj = io.BytesIO()
    with zipfile.ZipFile(wyj, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in nazwy:
            if n in czesci:
                zo.writestr(n, czesci[n])
    liczba = sum("thumbnail" not in n.lower() for n in do_usuniecia) + len(zewnetrzne) + znaki_wodne
    return wyj.getvalue(), liczba


def _oczysc_docx_xml(root, rid):
    """Usuwa grafiki z jednej części. Zwraca (czy_zmieniono, liczba_tekstowych_znaków_wodnych)."""
    zmiany, przebiegi = [0], []

    def precz(el):
        rodzic = el.getparent()
        if rodzic is None:
            return
        r = el if _lok(el) == "r" else _przodek(el, "r")
        if r is not None:
            przebiegi.append(r)
        rodzic.remove(el)
        zmiany[0] += 1

    def wszystkie(*nazwy):
        return [e for e in root.iter(etree.Element) if _lok(e) in nazwy]

    # 1) tekstowe znaki wodne (napis w tle strony)
    wodne = 0
    for x in wszystkie("textpath"):
        ksztalt = x.getparent()
        if ksztalt is None or _ns(x) != NS_VML or _lok(ksztalt) == "shapetype":
            continue
        if "watermark" in ((ksztalt.get("id") or "") + (ksztalt.get("{%s}spid" % NS_O) or "")).lower():
            precz(ksztalt)
            wodne += 1
    # 2) obrazy i pismo odręczne (DrawingML); w grupie i na kanwie znika sam obraz
    for x in wszystkie("pic", "contentPart"):
        if _lok(x) == "pic" and not _ns(x).endswith("/picture"):
            continue
        rodzic = x.getparent()
        if rodzic is None:
            continue
        rysunek = _przodek(x, "drawing") if _lok(rodzic) == "graphicData" else None
        precz(x if rysunek is None else rysunek)
    # 3) obraz jako wypełnienie kształtu lub punktor: kształt z tekstem zostaje
    for x in wszystkie("blipFill", "buBlip"):
        rodzic = x.getparent()
        if rodzic is None or "drawingml" not in _ns(x):
            continue
        zamiennik = rodzic.makeelement("{%s}%s" % (_ns(x), "noFill" if _lok(x) == "blipFill" else "buNone"), {})
        rodzic.replace(x, zamiennik)
        zmiany[0] += 1
    # 4) VML (starsze obrazy, logo w nagłówku, znaki wodne)
    for x in wszystkie("imagedata", "image"):
        if _ns(x) != NS_VML:
            continue
        ksztalt = x if _lok(x) == "image" else x.getparent()
        if _lok(x) == "imagedata":
            precz(x)
        # podgląd osadzonego obiektu zostawia ramkę (obiekt wskazuje ją po nazwie)
        if ksztalt is None or ksztalt.getparent() is None or _przodek(ksztalt, "object") is not None:
            continue
        if _lok(x) == "image" or not any(_lok(e) in ("textbox", "textpath") for e in ksztalt.iter(etree.Element)):
            precz(ksztalt)
    for x in wszystkie("fill", "stroke"):
        rodzic = x.getparent()
        if rodzic is None or _ns(x) != NS_VML or _lok(rodzic) == "shapetype":
            continue
        if x.get("{%s}relid" % NS_O) or any(x.get("{%s}id" % ns) for ns in NS_R):
            rodzic.set("filled" if _lok(x) == "fill" else "stroked", "f")
            precz(x)
    # 5) obrazkowe punktory list
    for x in wszystkie("numPicBullet", "lvlPicBulletId"):
        precz(x)
    if not (zmiany[0] or rid):
        return False, 0
    # 6) rysunki i grupy, w których zostały same ramki po obrazach
    for x in wszystkie("drawing"):
        grupy = [e for e in x.iter(etree.Element) if _lok(e) in ("wgp", "wpc")]
        if grupy and not any(_lok(e) in ("wsp", "pic", "graphicFrame", "contentPart", "chart")
                             for e in x.iter(etree.Element)):
            precz(x)
    for x in reversed(wszystkie("group")):
        if _ns(x) == NS_VML and not any(_ns(e) == NS_VML and _lok(e) in
                                        ("shape", "rect", "roundrect", "oval", "line", "polyline", "group")
                                        for e in x):
            precz(x)
    # 7) żadne odwołanie do usuniętej relacji nie może zostać (Word uznałby plik za uszkodzony)
    for el in root.iter(etree.Element):
        for a, v in list(el.attrib.items()):
            if v in rid and (a == "{%s}relid" % NS_O or a.startswith(tuple("{%s}" % ns for ns in NS_R))):
                del el.attrib[a]
                zmiany[0] += 1
    # 8) puste opakowania
    typy_w_uzyciu = {(e.get("type") or "").lstrip("#") for e in root.iter(etree.Element)}
    for x in wszystkie("pict"):
        if all(_lok(e) == "shapetype" and e.get("id") not in typy_w_uzyciu for e in x):
            precz(x)
    for x in reversed(wszystkie("AlternateContent")):
        if _ns(x) == NS_MC and all(len(galaz) == 0 for galaz in x):
            precz(x)
    for r in przebiegi:
        if r.getparent() is not None and all(_lok(e) == "rPr" for e in r):
            r.getparent().remove(r)
    return bool(zmiany[0]), wodne


# ================================================================ .ods

def _ods(dane):
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        czesci = {n: z.read(n) for n in z.namelist()}
        zrodlo = z
    manifest = _parsuj(czesci["META-INF/manifest.xml"]) if "META-INF/manifest.xml" in czesci else None
    obrazy_wg_typu = set()
    if manifest is not None:
        obrazy_wg_typu = {e.get(NS_MANIFEST + "full-path") for e in manifest
                          if (e.get(NS_MANIFEST + "media-type") or "").startswith("image/")}
    pliki = [n for n in czesci if not n.endswith("/") and (
        n.startswith(("Pictures/", "ObjectReplacements/", "Thumbnails/")) or n.lower().endswith(ROZSZERZENIA)
        or n in obrazy_wg_typu)]

    wbudowane, zmienione = 0, False
    for n in list(czesci):
        if not n.endswith(".xml") or posixpath.basename(n) not in ("content.xml", "styles.xml") or n in pliki:
            continue
        root = _parsuj(czesci[n])
        zmiana, ile = _oczysc_ods_xml(root)
        wbudowane += ile
        if zmiana:
            czesci[n] = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
            zmienione = True

    liczba = sum(not n.startswith(("ObjectReplacements/", "Thumbnails/")) for n in pliki) + wbudowane
    if not (zmienione or any(not n.startswith("Thumbnails/") for n in pliki)):
        return dane, 0
    for n in pliki:
        del czesci[n]
    if manifest is not None:
        for e in list(manifest):
            sc = e.get(NS_MANIFEST + "full-path") or ""
            if sc in pliki or sc in ("Pictures/", "ObjectReplacements/", "Thumbnails/"):
                manifest.remove(e)
        czesci["META-INF/manifest.xml"] = etree.tostring(manifest, xml_declaration=True, encoding="UTF-8")
    return _zapisz_ods(zrodlo, czesci), liczba


def _oczysc_ods_xml(root):
    """Zwraca (czy_zmieniono, liczba_obrazów_zapisanych_wprost_w_XML)."""
    zmiany, wbudowane = 0, 0
    for img in list(root.iter(NS_DRAW + "image")):
        ramka = img.getparent()
        if ramka is None:
            continue
        podglad = any(e.tag in (NS_DRAW + "object", NS_DRAW + "object-ole") for e in ramka)
        if img.find(BINARNE) is not None and not podglad:
            wbudowane += 1
        zmiany += 1
        if not podglad and "".join(t for e in img if e.tag != BINARNE for t in e.itertext()).strip():
            pole = img.makeelement(NS_DRAW + "text-box", {})     # tekst napisany na obrazie zostaje
            for e in list(img):
                if e.tag != BINARNE:
                    pole.append(e)
            ramka.replace(img, pole)
            continue
        _usun(img)
        if ramka.tag == NS_DRAW + "frame" and not any(
                _lok(e) in ("text-box", "object", "object-ole", "image", "plugin", "applet", "floating-frame",
                            "table") for e in ramka):
            _usun(ramka)
    for x in list(root.iter(etree.Element)):
        if _lok(x) in ("fill-image", "background-image", "list-level-style-image"):
            _usun(x)
            zmiany += 1
            continue
        if x.get(NS_DRAW + "fill") == "bitmap":
            x.set(NS_DRAW + "fill", "none")
            x.attrib.pop(NS_DRAW + "fill-image-name", None)
            zmiany += 1
        if x.attrib.pop(NS_FORM + "image-data", None) is not None:
            zmiany += 1
    return bool(zmiany), wbudowane
