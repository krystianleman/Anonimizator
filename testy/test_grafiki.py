# -*- coding: utf-8 -*-
"""Usuwanie grafik z wersji dla AI na FIKCYJNYCH dokumentach (.docx, .doc, .ods, .xlsx).
Uruchom: porownanie\\uruchom_gpu.cmd testy\\test_grafiki.py [katalog_na_wyniki]"""

import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document  # noqa: E402
from docx.oxml import parse_xml  # noqa: E402
from docx.shared import Inches  # noqa: E402

from anonimizator import dokumenty as D, grafiki as G, ods as O  # noqa: E402
from anonimizator.konwersja import konwertuj, srodowisko, znajdz_soffice  # noqa: E402
from anonimizator.tryby import SilnikAnonimowy, SilnikBezSejfu  # noqa: E402

WYNIKI = []


def sprawdz(nazwa, warunek, szczegol=""):
    WYNIKI.append(bool(warunek))
    print(("PASS " if warunek else "FAIL ") + nazwa + (f"  [{szczegol}]" if szczegol and not warunek else ""))


def pesel(rdzen):
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    return rdzen + str((10 - sum(int(c) * k for c, k in zip(rdzen, w)) % 10) % 10)


P = pesel("1903251234")


def png(r=200):
    def blok(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    wiersz = b"\0" + bytes((r, 40, 40)) * 32
    return b"\x89PNG\r\n\x1a\n" + blok(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0)) \
        + blok(b"IDAT", zlib.compress(wiersz * 32)) + blok(b"IEND", b"")


NSW = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
       'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
       'xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup" '
       'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
       'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office"')


def pole(tekst, wypelnienie="<a:noFill/>"):
    return (f'<wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="2500000" cy="500000"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{wypelnienie}</wps:spPr><wps:txbx><w:txbxContent><w:p><w:r>'
            f'<w:t>{tekst}</w:t></w:r></w:p></w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp>')


def obraz_dml(rid, nr):
    return (f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{nr}" name="o{nr}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            f'<a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            '<a:ext cx="400000" cy="400000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>')


def rysunek(nr, uri, tresc):
    return (f'<w:drawing><wp:inline><wp:extent cx="3000000" cy="600000"/><wp:docPr id="{nr}" name="r{nr}"/>'
            f'<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/{uri}">{tresc}'
            '</a:graphicData></a:graphic></wp:inline></w:drawing>')


def docx_z_grafikami(napis_wodny=True):
    """Logo w nagłówku i w treści, pole tekstowe z nazwiskiem (z obrazem w tle i kopią VML), grupa
    logo+tekst, znak wodny obrazkowy i tekstowy (VML), logo w stopce."""
    d = Document()
    sek = d.sections[0]
    sek.header.paragraphs[0].add_run().add_picture(io.BytesIO(png(10)), width=Inches(1))
    sek.header.paragraphs[0].add_run(" Przedszkole Słoneczko – dokumentacja")
    sek.footer.paragraphs[0].add_run().add_picture(io.BytesIO(png(20)), width=Inches(0.5))
    d.add_picture(io.BytesIO(png(30)), width=Inches(1))
    d.add_paragraph(f"Dziecko: Antek Malinowski, PESEL {P}")

    rid, _ = d.part.get_or_add_image(io.BytesIO(png(40)))
    tlo = f'<a:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></a:blipFill>'
    pole_xml = (f'<w:r {NSW}><mc:AlternateContent><mc:Choice Requires="wps">'
                + rysunek(901, "wordprocessingShape", pole("Opiekun: Barbara Malinowska", tlo))
                + '</mc:Choice><mc:Fallback><w:pict><v:shape id="p1" style="width:200pt;height:40pt">'
                f'<v:fill r:id="{rid}" type="frame"/><v:textbox><w:txbxContent><w:p><w:r><w:t>Opiekun: Barbara Malinowska</w:t>'
                '</w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback></mc:AlternateContent></w:r>')
    d.add_paragraph()._p.append(parse_xml(pole_xml))

    rid2, _ = d.part.get_or_add_image(io.BytesIO(png(50)))
    grupa = ('<wpg:wgp><wpg:cNvGrpSpPr/><wpg:grpSpPr/>' + obraz_dml(rid2, 903)
             + pole("Wychowawca: Celina Wiśniewska") + '</wpg:wgp>')
    d.add_paragraph()._p.append(parse_xml(f'<w:r {NSW}>' + rysunek(902, "wordprocessingGroup", grupa) + '</w:r>'))

    nagl = sek.header
    rid3, _ = nagl.part.get_or_add_image(io.BytesIO(png(60)))
    nagl.paragraphs[0]._p.append(parse_xml(
        f'<w:r {NSW}><w:pict><v:shapetype id="_x0000_t75" coordsize="21600,21600" o:spt="75"/>'
        f'<v:shape id="WordPictureWatermark1" type="#_x0000_t75" style="width:300pt;height:300pt">'
        f'<v:imagedata r:id="{rid3}" o:title="logo Antek Malinowski"/></v:shape></w:pict></w:r>'))
    if napis_wodny:
        nagl.paragraphs[0]._p.append(parse_xml(
            f'<w:r {NSW}><w:pict><v:shape id="PowerPlusWaterMarkObject1" style="width:400pt;height:100pt">'
            '<v:textpath style="font-family:Calibri" string="Antek Malinowski"/></v:shape></w:pict></w:r>'))
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def pliki_graficzne(dane):
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        return [n for n in z.namelist() if not n.endswith("/") and (
            n.lower().endswith(G.ROZSZERZENIA) or "/media/" in n.lower() or n.startswith(("Pictures/", "ObjectReplacements/"))
            or z.read(n)[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"GIF8"))]


def czesci_xml(dane):
    with zipfile.ZipFile(io.BytesIO(dane)) as z:
        return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xml", ".rels"))}


def zrob_ods(sc):
    """.ods z LibreOffice (komórki, obraz, nagłówek), do którego dopisujemy ramkę z obrazem, ramkę z polem
    tekstowym z nazwiskiem, obraz z napisem i tło strony z obrazka."""
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as Obraz
    wb = Workbook()
    ws = wb.active
    ws["A1"] = f"Dziecko: Antek Malinowski, PESEL {P}"
    kat = os.path.dirname(sc)
    logo = os.path.join(kat, "_logo.png")
    open(logo, "wb").write(png(70))
    ws.add_image(Obraz(logo), "C3")
    tmp = os.path.join(kat, "_a.xlsx")
    wb.save(tmp)
    subprocess.run([znajdz_soffice(), "--headless", "--convert-to", "ods", "--outdir", kat, tmp],
                   capture_output=True, timeout=180, env=srodowisko())
    os.remove(logo)
    os.remove(tmp)
    zr = zipfile.ZipFile(os.path.join(kat, "_a.ods"))
    ramki = ('<draw:frame draw:name="pole" svg:width="6cm" svg:height="1cm"><draw:text-box><text:p>Opiekun: Barbara Malinowska'
             '</text:p></draw:text-box></draw:frame><draw:frame draw:name="napis" svg:width="3cm" svg:height="1cm">'
             '<draw:image xlink:href="Pictures/napis.svg" xlink:type="simple"><text:p>Wychowawca: Celina Wiśniewska</text:p>'
             '</draw:image></draw:frame>')
    with zipfile.ZipFile(sc, "w") as zo:
        for i in zr.infolist():
            b = zr.read(i.filename)
            if i.filename == "content.xml":
                t = b.decode("utf-8")
                assert "<draw:frame" in t
                t = t.replace("<draw:frame", ramki + "<draw:frame", 1)
                b = t.encode("utf-8")
            elif i.filename == "styles.xml":
                t = b.decode("utf-8")
                t = re.sub(r"(<style:page-layout-properties[^>]*?)/>",
                           r'\1><style:background-image xlink:href="Pictures/tlo.png" xlink:type="simple"/>'
                           r'</style:page-layout-properties>', t, count=1)
                b = t.encode("utf-8")
            elif i.filename == "META-INF/manifest.xml":
                b = b.decode("utf-8").replace("</manifest:manifest>", "".join(
                    f'<manifest:file-entry manifest:full-path="Pictures/{n}" manifest:media-type="image/{t}"/>'
                    for n, t in (("napis.svg", "svg+xml"), ("tlo.png", "png"))) + "</manifest:manifest>").encode("utf-8")
            zo.writestr(i, b, compress_type=i.compress_type)
        zo.writestr("Pictures/napis.svg", '<svg xmlns="http://www.w3.org/2000/svg"/>')
        zo.writestr("Pictures/tlo.png", png(80))
    zr.close()
    os.remove(os.path.join(kat, "_a.ods"))


def zrob_xlsx(sc, kat):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as Obraz
    wb = Workbook()
    ws = wb.active
    ws["A1"] = f"Dziecko: Antek Malinowski, PESEL {P}"
    logo = os.path.join(kat, "_logo_x.png")
    open(logo, "wb").write(png(90))
    ws.add_image(Obraz(logo), "C3")
    wb.save(sc)


NAZWISKA = ("Malinowsk", "Wiśniewsk", P)


def main():
    baza = tempfile.mkdtemp(prefix="anon_grafiki_")
    wyniki_kat = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        zr = os.path.join(baza, "zr")
        os.makedirs(zr)
        docx = docx_z_grafikami()
        open(os.path.join(zr, "dziecko.docx"), "wb").write(docx)
        tmp = os.path.join(baza, "dziecko_doc.docx")
        open(tmp, "wb").write(docx)
        subprocess.run([znajdz_soffice(), "--headless", "--convert-to", "doc", "--outdir", zr, tmp],
                       capture_output=True, timeout=180, env=srodowisko())
        zrob_ods(os.path.join(zr, "arkusz.ods"))
        zrob_xlsx(os.path.join(zr, "tabela.xlsx"), baza)
        sprawdz("fikcyjne źródła zawierają grafiki (docx, ods)", len(pliki_graficzne(docx)) >= 6
                and len(pliki_graficzne(open(os.path.join(zr, "arkusz.ods"), "rb").read())) >= 3,
                str(pliki_graficzne(docx)))

        s = SilnikBezSejfu(os.path.join(baza, "praca"))
        gotowe = {}
        for n in sorted(os.listdir(zr)):
            fid, _ = s.importuj_plik(os.path.join(zr, n))
            a = s.analizuj(fid)
            st, wzgl, lista = s.zatwierdz(a)
            sprawdz(f"{n}: wersja dla AI powstaje bez pytania", st == "gotowy", f"{st} {lista}")
            if st != "gotowy":
                continue
            sc = os.path.join(s.kat_ai, wzgl)
            gotowe[n] = sc
            ext = os.path.splitext(n)[1]
            dane = open(sc, "rb").read()
            ile = s.dane["pliki"][fid].get("usuniete_grafiki", 0)
            sprawdz(f"{n}: liczba usuniętych grafik w rejestrze (dziennik)", ile > 0, str(ile))
            print(f"     {n}: usunięto grafik: {ile}")
            rob = {".doc": ".docx", ".xlsx": ".ods"}.get(ext, ext)
            robocze = konwertuj(dane, ext, rob)
            sprawdz(f"{n}: brak plików graficznych w wersji dla AI",
                    not [x for x in pliki_graficzne(robocze) if ext == rob or not x.startswith("Thumbnails/")]  # miniaturę dodaje sama konwersja kontrolna
                    and (ext == ".doc" or not pliki_graficzne(dane)),
                    str(pliki_graficzne(robocze)))
            tekst = D.tekst_pliku(robocze, "x" + rob)
            caly = D.wszystkie_teksty_docx(robocze) if rob == ".docx" else O.wszystkie_teksty_ods(robocze)
            sprawdz(f"{n}: brak danych osobowych w całym pliku", not [x for x in NAZWISKA if x in caly],
                    str([x for x in NAZWISKA if x in caly]))
            if ext in (".docx", ".doc"):
                sprawdz(f"{n}: tekst z pola tekstowego i grupy został i jest zanonimizowany",
                        "Opiekun: [" in tekst and "Wychowawca: [" in tekst, tekst)
                sprawdz(f"{n}: tekst nagłówka został", "dokumentacja" in tekst, tekst)
            elif ext == ".ods":
                sprawdz(f"{n}: tekst z pola i z obrazu został i jest zanonimizowany",
                        "Opiekun: [" in tekst and "Wychowawca: [" in tekst, tekst)
            if ext == ".docx":
                Document(io.BytesIO(dane))
                x = czesci_xml(dane)
                sprawdz(f"{n}: brak obrazów w XML (pic, imagedata, blip, znak wodny) i relacji do nich",
                        not [k for k, v in x.items() if re.search(r"<pic:pic|<v:imagedata|<a:blip |WaterMark|relationships/image", v)])
                odwolania = set()
                for k, v in x.items():
                    if k.endswith(".rels"):
                        continue
                    r = k.rsplit("/", 1)
                    rels = x.get(f"{r[0]}/_rels/{r[1]}.rels", "") if len(r) == 2 else ""
                    odwolania |= {(k, i) for i in re.findall(r'(?:r:embed|r:id|r:link|o:relid)="([^"]+)"', v)
                                  if f'Id="{i}"' not in rels}
                sprawdz(f"{n}: żadnych odwołań do usuniętych relacji", not odwolania, str(odwolania))

        # wyłączona opcja: jak dotąd (pytanie o obrazy, po zgodzie obrazy zostają)
        s2 = SilnikAnonimowy(os.path.join(baza, "bez_opcji"))
        s2.usun_grafiki = False
        bez_napisu = os.path.join(baza, "logo.docx")      # tekstowy znak wodny z nazwiskiem słusznie daje „wyciek”
        open(bez_napisu, "wb").write(docx_z_grafikami(napis_wodny=False))
        for sc_we in (bez_napisu, os.path.join(zr, "arkusz.ods")):
            n = os.path.basename(sc_we)
            fid, _ = s2.importuj_plik(sc_we)
            st, _w, lista = s2.zatwierdz(s2.analizuj(fid))
            sprawdz(f"{n}: opcja wyłączona -> do decyzji, lista obrazów",
                    st == "do_decyzji" and any(x.startswith("obraz") for x in lista), f"{st} {lista}")
            st, wzgl, _l = s2.zatwierdz(s2.analizuj(fid), zgoda_obiekty=True)
            sprawdz(f"{n}: opcja wyłączona, po zgodzie obrazy zostają",
                    st == "gotowy" and pliki_graficzne(open(os.path.join(s2.kat_ai, wzgl), "rb").read()), st)

        # wykres/osadzony plik nadal wymaga decyzji; dokument bez grafik wraca bez zmian
        d = Document()
        d.add_paragraph("Bez grafik")
        b = io.BytesIO()
        d.save(b)
        czysty = G.usun_grafiki(G.usun_grafiki(b.getvalue(), "a.docx")[0], "a.docx")
        sprawdz("dokument po oczyszczeniu nie zmienia się przy drugim przebiegu", czysty[1] == 0)
        ole = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(docx)) as z, zipfile.ZipFile(ole, "w") as zo:
            for n in z.namelist():
                zo.writestr(n, z.read(n))
            zo.writestr("word/embeddings/oleObject1.bin", b"\xd0\xcfabc")
        sprawdz("osadzony plik nadal na liście do decyzji",
                D.obiekty_w_pliku(G.usun_grafiki(ole.getvalue(), "a.docx")[0], "a.docx")
                == ["osadzony plik: oleObject1.bin"])

        if wyniki_kat:
            os.makedirs(wyniki_kat, exist_ok=True)
            for n, sc in gotowe.items():
                shutil.copy(sc, os.path.join(wyniki_kat, "ai_" + n))
    finally:
        shutil.rmtree(baza, ignore_errors=True)
    print(f"WYNIK: {sum(WYNIKI)}/{len(WYNIKI)} PASS")
    sys.exit(not all(WYNIKI))


if __name__ == "__main__":
    main()
