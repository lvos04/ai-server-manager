# ruff: noqa: E501  (lange XML-regels in het test-werkboek)
"""Tests voor tools/excel/update_excel.py (Δ-ASM-EXCEL).

Twee soorten:
- een klein, met de hand opgebouwd werkboek met dezelfde onderdelen als de echte afvinklijst (tabellen, dropdowns,
  voorwaardelijke opmaak, databar met extLst, Dashboard-formules en een samengevoegd fasenblok);
- de echte Excel uit docs/platform-v2/08_EXCEL, in een tijdelijke kopie, met de B03 2.0-invoer uit 08_EXCEL/b03/.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")
etree = pytest.importorskip("lxml.etree")

HIER = Path(__file__).resolve().parent
REPO = HIER.parents[2]
SPEC = importlib.util.spec_from_file_location("update_excel", HIER.parent / "update_excel.py")
assert SPEC and SPEC.loader
ue = importlib.util.module_from_spec(SPEC)
sys.modules["update_excel"] = ue
SPEC.loader.exec_module(ue)

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXCEL = REPO / "docs/platform-v2/08_EXCEL/TrueNAS_V2_Uitvoering_en_Afvinken.xlsx"
B03 = REPO / "docs/platform-v2/08_EXCEL/b03"

# ------------------------------------------------------------------ klein test-werkboek
NSDECL = 'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RDECL = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT_WS = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
CT_TB = "application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"
BLADEN = ["Dashboard", "Werkpakketten", "Testmatrix", "Besluiten", "Fasen", "Appoverzicht", "Releases", "Instructies"]


def _c(ref: str, waarde: str | None = None, s: str | None = None, f: str | None = None, t: str = "str") -> str:
    attr = f' r="{ref}"' + (f' s="{s}"' if s else "")
    if f is not None:
        return f'<x:c{attr} t="{t}"><x:f>{f}</x:f><x:v>{waarde or 0}</x:v></x:c>'
    if waarde is None:
        return f'<x:c{attr} t="str"/>'
    return f'<x:c{attr} t="str"><x:v>{waarde}</x:v></x:c>'


def _row(r: int, cellen: list[str], extra: str = "") -> str:
    return f'<x:row r="{r}"{extra}>' + "".join(cellen) + "</x:row>"


def _kop(r: int, namen: list[str]) -> str:
    return _row(
        r, [_c(f"{ue.col_letter(i + 1)}{r}", n, s="1") for i, n in enumerate(namen)], ' ht="30" customHeight="1"'
    )


def _blad(rows: list[str], na_data: str = "", cols: int = 8) -> str:
    colsxml = "".join(f'<x:col min="{i}" max="{i}" width="20" customWidth="1"/>' for i in range(1, cols + 1))
    return (
        f'<?xml version="1.0" encoding="utf-8"?><x:worksheet {NSDECL}><x:sheetViews><x:sheetView workbookViewId="0">'
        f'<x:pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></x:sheetView></x:sheetViews>'
        f'<x:sheetFormatPr defaultRowHeight="15"/><x:cols>{colsxml}</x:cols><x:sheetData>{"".join(rows)}</x:sheetData>'
        f"{na_data}</x:worksheet>"
    )


def _cf(sqref: str, kol: str) -> str:
    return (
        f'<x:conditionalFormatting sqref="{sqref}"><x:cfRule type="expression" dxfId="0" priority="1">'
        f'<x:formula>${kol}2="Bezig"</x:formula></x:cfRule></x:conditionalFormatting>'
    )


def _dv(sqref: str, lijst: str) -> str:
    return (
        f'<x:dataValidations count="1"><x:dataValidation type="list" sqref="{sqref}">'
        f'<x:formula1>"{lijst}"</x:formula1></x:dataValidation></x:dataValidations>'
    )


def _tabel(i: int, naam: str, ref: str, kolommen: list[str]) -> str:
    tc = "".join(f'<x:tableColumn id="{k + 1}" name="{n}"/>' for k, n in enumerate(kolommen))
    return (
        f'<?xml version="1.0" encoding="utf-8"?><x:table {NSDECL} id="{i}" name="{naam}" displayName="{naam}" '
        f'ref="{ref}" headerRowCount="1" totalsRowCount="0" totalsRowShown="0"><x:tableColumns count="{len(kolommen)}">'
        f'{tc}</x:tableColumns><x:tableStyleInfo name="TableStyleMedium2" showRowStripes="1"/></x:table>'
    )


WP_KOP = [
    "ID",
    "App / project",
    "Fase",
    "Soort",
    "Prioriteit",
    "Risico",
    "Uitvoerbare taak",
    "Wat de bouwer moet doen",
    "Concreet acceptatiecriterium",
    "Status / afvinken",
    "Bewijs / link",
    "Afhankelijkheden",
    "Document in ZIP",
    "Bron URL",
    "Validatie",
    "Blokkade / opmerking",
    "Bijgewerkt",
]
TM_KOP = [
    "Test-ID",
    "Scenario",
    "Uitvoeren",
    "Verwacht resultaat",
    "Prioriteit",
    "Status / afvinken",
    "Bewijs / link",
    "Document in ZIP",
    "Validatie",
    "Blokkade / opmerking",
    "Bijgewerkt",
]
BS_KOP = [
    "ID",
    "Ontbrekende beslissing / bron",
    "Wat vastleggen",
    "Gate",
    "Status",
    "Jouw waarde / keuze",
    "Bewijs",
    "Belangrijk voor",
    "Validatie",
    "Blokkade / opmerking",
    "Bijgewerkt",
]
FA_KOP = [
    "Fase",
    "Beschrijving",
    "Go / No-go voor volgende fase",
    "Status",
    "Bewijs / akkoord",
    "Validatie",
    "Blokkade / opmerking",
    "Bijgewerkt",
]


def _wp(r: int, rid: str, project: str, status: str, bewijs: str | None = None, validatie: str | None = None) -> str:
    cellen = [
        _c(f"A{r}", rid),
        _c(f"B{r}", project),
        _c(f"C{r}", "F1 - Kern en contracten"),
        _c(f"D{r}", "Bouwen"),
        _c(f"E{r}", "P1"),
        _c(f"F{r}", "Middel"),
        _c(f"G{r}", f"taak {rid}", s="2"),
        _c(f"H{r}", f"uitvoering {rid}", s="2"),
        _c(f"I{r}", f"acceptatie {rid}", s="2"),
        _c(f"J{r}", status),
        _c(f"K{r}", bewijs),
        _c(f"L{r}", "afh"),
        _c(f"M{r}", "doc.md"),
        _c(f"N{r}", "https://bron"),
    ]
    if validatie:
        cellen += [_c(f"O{r}", validatie), _c(f"P{r}", "opm"), _c(f"Q{r}", "2026-11-01")]
    return _row(r, cellen, ' ht="40" customHeight="1"')


def maak_werkboek(pad: Path) -> None:
    dash_rows = [
        _row(9, [_c("A9", "Werkpakketten totaal"), _c("B9", "3", f="COUNTA(Werkpakketten!$A$2:$A$4)", t="n")]),
        _row(10, [_c("A10", "Bezig"), _c("B10", "0", f='COUNTIF(Werkpakketten!$J$2:$J$4,"Bezig")', t="n")]),
        _row(11, [_c("A11", "Tests"), _c("B11", "2", f="COUNTA(Testmatrix!$A$2:$A$3)", t="n")]),
        _row(12, [_c("A12", "Voortgang"), _c("B12", "0", s="3", f="IFERROR(B10/B9,0)", t="n")]),
    ]
    for i, r in enumerate(range(26, 29)):
        dash_rows.append(
            _row(
                r,
                [_c(f"A{r}", "P", f=f"Fasen!A{2 + i}"), _c(f"B{r}", "x", f=f"Fasen!D{2 + i}")]
                + [_c(f"{k}{r}", "toelichting" if (k == "D" and r == 26) else None, s="2") for k in "DEFGH"],
            )
        )
    dashboard = _blad(dash_rows, '<x:mergeCells count="1"><x:mergeCell ref="D26:H28"/></x:mergeCells>')
    werk = _blad(
        [
            _kop(1, WP_KOP),
            _wp(2, "B01-001", "Home Control Hub", "Bezig"),
            _wp(3, "B03-001", "Universele mediaserver", "Niet gestart"),
            _wp(4, "B03-004", "Universele mediaserver", "Bezig", bewijs="bewijs-004", validatie="Sim-getest"),
        ],
        _cf("J2:J4", "J")
        + _dv("J2:J4", "Niet gestart,Bezig,Gereed,Geblokkeerd,N.v.t.")
        + '<x:tableParts count="1"><x:tablePart '
        + RDECL
        + ' r:id="rT1"/></x:tableParts>',
        cols=17,
    )
    tm_rows = [_kop(1, TM_KOP)] + [
        _row(
            r,
            [
                _c(f"A{r}", f"EX0{r - 1}"),
                _c(f"B{r}", "s", s="2"),
                _c(f"C{r}", "u", s="2"),
                _c(f"D{r}", "v", s="2"),
                _c(f"E{r}", "P1"),
                _c(f"F{r}", "Niet gestart"),
                _c(f"G{r}"),
                _c(f"H{r}", "testmatrix.md"),
            ],
            ' ht="38" customHeight="1"',
        )
        for r in (2, 3)
    ]
    test = _blad(
        tm_rows,
        _cf("F2:F3", "F")
        + _dv("F2:F3", "Niet gestart,Bezig,Geslaagd,Mislukt,Geblokkeerd,N.v.t.")
        + '<x:tableParts count="1"><x:tablePart '
        + RDECL
        + ' r:id="rT2"/></x:tableParts>',
        cols=11,
    )
    besl = _blad(
        [_kop(1, BS_KOP), _row(2, [_c("A2", "D01"), _c("B2", "TrueNAS versie"), _c("E2", "Open")])],
        _dv("E2:E2", "Open,Ingevuld,Getest,Geblokkeerd,N.v.t.")
        + '<x:tableParts count="1"><x:tablePart '
        + RDECL
        + ' r:id="rT3"/></x:tableParts>',
        cols=11,
    )
    fasen = _blad(
        [_kop(1, FA_KOP)]
        + [
            _row(
                r,
                [
                    _c(f"A{r}", fid),
                    _c(f"B{r}", f"beschrijving {fid}", s="2"),
                    _c(f"C{r}", f"go {fid}", s="2"),
                    _c(f"D{r}", "Niet gestart"),
                    _c(f"E{r}"),
                ],
                ' ht="47" customHeight="1"',
            )
            for r, fid in ((2, "P0"), (3, "P3"), (4, "P4"))
        ],
        _dv("D2:D4", "Niet gestart,Bezig,Gereed,Geblokkeerd,N.v.t."),
    )
    ext = (
        '<x:extLst><x:ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" '
        'uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}"><x14:conditionalFormattings><x14:conditionalFormatting '
        'xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:cfRule type="dataBar" id="{00000000-0000-0000-0000-000000000001}">'
        '<x14:dataBar minLength="0" maxLength="100"><x14:cfvo type="autoMin"/><x14:cfvo type="autoMax"/></x14:dataBar>'
        "</x14:cfRule><xm:sqref>F2:F2</xm:sqref></x14:conditionalFormatting></x14:conditionalFormattings></x:ext></x:extLst>"
    )
    app = _blad(
        [
            _kop(1, ["App", "Soort", "Document", "Taken", "Afgevinkt", "Voortgang"]),
            _row(
                2,
                [
                    _c("A2", "Universele mediaserver"),
                    _c("B2", "Nieuw bouwen"),
                    _c("C2", "b03.md"),
                    _c("D2", "2", f="COUNTIF(Werkpakketten!$B$2:$B$4,A2)", t="n"),
                    _c("E2", "0", f='COUNTIFS(Werkpakketten!$B$2:$B$4,A2,Werkpakketten!$J$2:$J$4,"Gereed")', t="n"),
                    _c("F2", "0", s="3", f="IFERROR(E2/D2,0)", t="n"),
                ],
            ),
        ],
        '<x:conditionalFormatting sqref="F2:F2"><x:cfRule type="dataBar" priority="1"><x:dataBar>'
        '<x:cfvo type="min"/><x:cfvo type="max"/><x:color rgb="FF2563EB"/></x:dataBar></x:cfRule>'
        "</x:conditionalFormatting>" + ext,
    )
    rel = _blad([_kop(1, ["Project", "Stand"]), _row(2, [_c("A2", "MediaGuard Ultimate"), _c("B2", "1.2.2")])])
    instr = _blad([_kop(1, ["Onderwerp", "Instructie"]), _row(2, [_c("A2", "Status"), _c("B2", "definitieve aftekening door de gebruiker")])])
    styles = (
        '<?xml version="1.0" encoding="utf-8"?><x:styleSheet ' + NSDECL + '><x:fonts count="1"><x:font><x:sz val="11"/>'
        '<x:name val="Calibri"/></x:font></x:fonts><x:fills count="2"><x:fill><x:patternFill patternType="none"/></x:fill>'
        '<x:fill><x:patternFill patternType="gray125"/></x:fill></x:fills><x:borders count="1"><x:border/></x:borders>'
        '<x:cellStyleXfs count="1"><x:xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></x:cellStyleXfs>'
        '<x:cellXfs count="4"><x:xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<x:xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<x:xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><x:alignment wrapText="1"/></x:xf>'
        '<x:xf numFmtId="9" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></x:cellXfs>'
        '<x:dxfs count="1"><x:dxf><x:fill><x:patternFill><x:bgColor rgb="FFFFEB9C"/></x:patternFill></x:fill></x:dxf>'
        "</x:dxfs></x:styleSheet>"
    )
    bladen = [dashboard, werk, test, besl, fasen, app, rel, instr]
    sheets = "".join(f'<x:sheet name="{n}" sheetId="{i + 1}" r:id="rS{i + 1}" {RDECL}/>' for i, n in enumerate(BLADEN))
    workbook = f'<?xml version="1.0" encoding="utf-8"?><x:workbook {NSDECL}><x:sheets>{sheets}</x:sheets></x:workbook>'
    wbrels = (
        '<?xml version="1.0" encoding="utf-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Type="{REL}/styles" Target="/xl/styles.xml" Id="rSt"/>'
        + "".join(
            f'<Relationship Type="{REL}/worksheet" Target="/xl/worksheets/sheet{i + 1}.xml" Id="rS{i + 1}"/>'
            for i in range(len(BLADEN))
        )
        + "</Relationships>"
    )
    ct = (
        '<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(
            f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="{CT_WS}"/>' for i in range(len(BLADEN))
        )
        + "".join(f'<Override PartName="/xl/tables/table{i}.xml" ContentType="{CT_TB}"/>' for i in (1, 2, 3))
        + "</Types>"
    )
    rootrels = (
        '<?xml version="1.0" encoding="utf-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Type="{REL}/officeDocument" Target="/xl/workbook.xml" Id="R1"/></Relationships>'
    )

    def tabelrel(i: int) -> str:
        return (
            '<?xml version="1.0" encoding="utf-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Type="{REL}/table" Target="/xl/tables/table{i}.xml" Id="rT{i}"/></Relationships>'
        )

    with zipfile.ZipFile(pad, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rootrels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wbrels)
        z.writestr("xl/styles.xml", styles)
        for i, b in enumerate(bladen):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", b)
        for i, blad in ((1, 2), (2, 3), (3, 4)):
            z.writestr(f"xl/worksheets/_rels/sheet{blad}.xml.rels", tabelrel(i))
        z.writestr("xl/tables/table1.xml", _tabel(1, "WorkItems", "A1:Q4", WP_KOP))
        z.writestr("xl/tables/table2.xml", _tabel(2, "EndToEndTests", "A1:K3", TM_KOP))
        z.writestr("xl/tables/table3.xml", _tabel(3, "DecisionsTracker", "A1:K2", BS_KOP))


def taak(rid: str, uitvoering: str = "Programmafase: P4. nieuw") -> dict:
    return {
        "ID": rid,
        "Project": "Universele mediaserver",
        "Fase": "F1 - Kern en contracten",
        "Soort": "Bouwen",
        "Taak": f"nieuwe taak {rid}",
        "Uitvoering": uitvoering,
        "Acceptatie": f"acceptatie {rid} nieuw",
        "Risico": "Hoog",
        "Prioriteit": "P0",
        "Afhankelijkheid": "B03-014",
        "Bron": "https://jellyfin.org",
        "Document": "02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md",
    }


@pytest.fixture()
def klein(tmp_path: Path) -> dict[str, Path]:
    xlsx = tmp_path / "klein.xlsx"
    maak_werkboek(xlsx)
    wp = tmp_path / "wp.json"
    wp.write_text(
        json.dumps(
            [taak("B03-004", "uitvoering B03-004 Aanvulling: meer"), taak("B03-014"), taak("B03-002"), taak("C01-001")],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    tm = tmp_path / "tm.json"
    tm.write_text(
        json.dumps(
            [
                ["JLT-01", "Scenario 1", "Doe iets", "Iets gebeurt; validatie Sim-geslaagd"],
                [
                    "JLT-06",
                    "Echte NAS",
                    "NAS nodig",
                    "tot dan Geblokkeerd met NIET GEVALIDEERD (echte NAS); NIET GEVALIDEERD (hardware)",
                ],
            ]
        ),
        encoding="utf-8",
    )
    meta = tmp_path / "meta.json"
    meta.write_text(
        json.dumps(
            {
                "per_test": {
                    "JLT-01": {"prioriteit": "P0", "startstatus": "Niet gestart"},
                    "JLT-06": {"prioriteit": "P1", "startstatus": "Geblokkeerd"},
                }
            }
        ),
        encoding="utf-8",
    )
    fa = tmp_path / "fasen.json"
    fa.write_text(
        json.dumps(
            [
                {
                    "id": "P4-0",
                    "na": "P3",
                    "beschrijving": "Upgrade naar 12.x",
                    "go_nogo": "geen verlies",
                    "status": "Niet gestart",
                }
            ]
        ),
        encoding="utf-8",
    )
    return {"xlsx": xlsx, "wp": wp, "tm": tm, "meta": meta, "fa": fa, "dir": tmp_path}


def args_voor(p: dict[str, Path], *extra: str) -> list[str]:
    return [
        "--xlsx",
        str(p["xlsx"]),
        "--werkpakketten",
        str(p["wp"]),
        "--testen",
        str(p["tm"]),
        "--testmeta",
        str(p["meta"]),
        "--testdocument",
        "02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md",
        "--fasen",
        str(p["fa"]),
        "--date",
        "2026-11-09",
        *extra,
    ]


def onderdelen(pad: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(pad) as z:
        return {n: z.read(n) for n in z.namelist()}


def blad(delen: dict[str, bytes], nr: int):
    return etree.fromstring(delen[f"xl/worksheets/sheet{nr}.xml"])


def ids(root, col: str = "A") -> list[str]:
    uit = []
    for row in root.find(X + "sheetData").findall(X + "row")[1:]:
        for c in row.findall(X + "c"):
            if re.sub(r"\d", "", c.get("r")) == col:
                uit.append(ue.cell_text(c))
    return uit


def waarde(root, ref: str) -> str:
    for c in root.iter(X + "c"):
        if c.get("r") == ref:
            return ue.cell_text(c)
    return ""


def formule(root, ref: str) -> str:
    for c in root.iter(X + "c"):
        if c.get("r") == ref:
            return c.find(X + "f").text
    return ""


def sqrefs(root) -> list[str]:
    return [el.get("sqref") for tag in ("conditionalFormatting", "dataValidation") for el in root.iter(X + tag)]


# ------------------------------------------------------------------ tests klein werkboek
def test_klein_werkboek_rijen_testrijen_en_fase(klein):
    voor = onderdelen(klein["xlsx"])
    assert ue.main(args_voor(klein)) == 0
    na = onderdelen(klein["xlsx"])
    # werkpakketten: op ID-volgorde binnen de reeks; nieuwe reeks achteraan
    wp = blad(na, 2)
    assert ids(wp) == ["B01-001", "B03-001", "B03-002", "B03-004", "B03-014", "C01-001"]
    assert etree.fromstring(na["xl/tables/table1.xml"]).get("ref") == "A1:Q7"
    assert sqrefs(wp) == ["J2:J7", "J2:J7"]
    # uitgebreide rij: inhoud vervangen, status/bewijs/validatie behouden
    assert waarde(wp, "H5") == "uitvoering B03-004 Aanvulling: meer"
    assert (waarde(wp, "J5"), waarde(wp, "K5"), waarde(wp, "O5")) == ("Bezig", "bewijs-004", "Sim-getest")
    # nieuwe rij: startstatus, stijl en rijhoogte van de buurrij
    assert waarde(wp, "J4") == "Niet gestart" and waarde(wp, "G4") == "nieuwe taak B03-002"
    rij4 = next(r for r in wp.iter(X + "row") if r.get("r") == "4")
    assert rij4.get("ht") == "40" and next(c for c in rij4 if c.get("r") == "H4").get("s") == "2"
    # testmatrix
    tm = blad(na, 3)
    assert ids(tm) == ["EX01", "EX02", "JLT-01", "JLT-06"]
    assert etree.fromstring(na["xl/tables/table2.xml"]).get("ref") == "A1:K5"
    assert sqrefs(tm) == ["F2:F5", "F2:F5"]
    assert (waarde(tm, "E4"), waarde(tm, "F4"), waarde(tm, "H4")) == (
        "P0",
        "Niet gestart",
        "02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md",
    )
    assert waarde(tm, "F5") == "Geblokkeerd"
    assert waarde(tm, "I5") == "NIET GEVALIDEERD (echte NAS); NIET GEVALIDEERD (hardware)"
    # fasen: P4-0 na P3 en vóór P4; dropdown groeit mee
    fa = blad(na, 5)
    assert ids(fa) == ["P0", "P3", "P4-0", "P4"]
    assert sqrefs(fa) == ["D2:D5"]
    # dashboard: bereiken groeien mee, fasenblok toont alle fasen, samengevoegde cel groeit mee
    db = blad(na, 1)
    assert formule(db, "B9") == "COUNTA(Werkpakketten!$A$2:$A$7)" and waarde(db, "B9") == "6"
    assert formule(db, "B11") == "COUNTA(Testmatrix!$A$2:$A$5)" and waarde(db, "B11") == "4"
    assert waarde(db, "B10") == "2"
    assert waarde(db, "B12") == repr(2 / 6)
    assert [formule(db, f"A{r}") for r in range(26, 30)] == ["Fasen!A2", "Fasen!A3", "Fasen!A4", "Fasen!A5"]
    assert [waarde(db, f"A{r}") for r in range(26, 30)] == ["P0", "P3", "P4-0", "P4"]
    assert formule(db, "B28") == "Fasen!D4" and waarde(db, "B28") == "Niet gestart"
    assert [m.get("ref") for m in db.iter(X + "mergeCell")] == ["D26:H29"]
    # appoverzicht: formules groeien mee, databar (extLst) en opmaak byte-gelijk
    app_voor, app_na = blad(voor, 6), blad(na, 6)
    assert formule(app_na, "D2") == "COUNTIF(Werkpakketten!$B$2:$B$7,A2)" and waarde(app_na, "D2") == "5"
    for tag in ("extLst", "conditionalFormatting", "cols", "sheetViews"):
        assert etree.tostring(app_voor.find(X + tag)) == etree.tostring(app_na.find(X + tag))
    # onderdelen die niet geraakt mogen worden: byte-gelijk
    for naam in (
        "xl/worksheets/sheet4.xml",
        "xl/worksheets/sheet7.xml",
        "xl/worksheets/sheet8.xml",
        "xl/tables/table3.xml",
        "xl/styles.xml",
        "xl/workbook.xml",
        "[Content_Types].xml",
        "xl/_rels/workbook.xml.rels",
    ):
        assert voor[naam] == na[naam], naam
    assert (klein["dir"] / "klein.xlsx.bak").read_bytes() != klein["xlsx"].read_bytes()


@pytest.mark.parametrize("veld", ["bewijs", "blokkade", "opmerking"])
def test_eindstatus_in_vrije_bewijstekst_wordt_bij_de_bron_gemeld(klein, veld, capsys):
    ev = _bewijs(klein["dir"], [{"id": "EX01", "status": "Bezig", veld: "Status 'Geslaagd' bij acceptatie."}])
    uit = klein["dir"] / "proef.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 2
    assert f"EX01: definitieve status in vrije tekst ({veld})" in capsys.readouterr().err
    assert not uit.exists()


def test_kolomkop_en_instructies_in_de_proefwerkmap(tmp_path):
    uit = tmp_path / "proef.xlsx"
    programma = REPO / "docs/platform-v2/EVIDENCE_PROGRAMMA.json"
    sjabloon = ue.Werkboek(EXCEL)
    ue.set_cell(ue.data_rows(sjabloon.blad("Appoverzicht"))[0], 5, "Gereed")
    oude_kopie = tmp_path / "oude-kolomkop.xlsx"
    sjabloon.schrijf(oude_kopie)
    assert ue.main(["--xlsx", str(oude_kopie), "--program", str(programma), "--out", str(uit)]) == 0
    delen = onderdelen(uit)
    assert waarde(blad(delen, 6), "E1") == "Afgevinkt"
    assert formule(blad(delen, 6), "E2") == formule(blad(onderdelen(EXCEL), 6), "E2")
    instructies = {ue.row_id(r): ue.cell_text(ue.find_cell(r, 2)) for r in ue.data_rows(blad(delen, 8))}
    for rij in json.loads(programma.read_text())["instructies"]:
        assert instructies[rij["onderwerp"]] == rij["instructie"]
    assert not any(re.search(r"\b(?:Gereed|Geslaagd)\b", v) for v in instructies.values())


def test_idempotent(klein):
    assert ue.main(args_voor(klein)) == 0
    eerste = klein["xlsx"].read_bytes()
    assert ue.main(args_voor(klein, "--date", "2030-01-01")) == 0
    assert klein["xlsx"].read_bytes() == eerste


def test_openpyxl_read_only_zelfde_structuur(klein):
    voor = openpyxl.load_workbook(klein["xlsx"], read_only=True)
    kop_voor = {n: next(voor[n].iter_rows(max_row=1, values_only=True)) for n in voor.sheetnames}
    assert ue.main(args_voor(klein)) == 0
    na = openpyxl.load_workbook(klein["xlsx"], read_only=True)
    assert na.sheetnames == voor.sheetnames == BLADEN
    assert {n: next(na[n].iter_rows(max_row=1, values_only=True)) for n in na.sheetnames} == kop_voor
    assert len(list(na["Werkpakketten"].iter_rows(values_only=True))) == 7
    assert len(list(na["Testmatrix"].iter_rows(values_only=True))) == 5


@pytest.mark.parametrize("wat", ["werkpakket", "test", "fase"])
def test_weigert_gereed_en_geslaagd(klein, wat, capsys):
    voor = klein["xlsx"].read_bytes()
    extra: list[str] = []
    if wat == "werkpakket":
        extra = ["--status-werkpakketten", "Gereed"]
    elif wat == "test":
        klein["meta"].write_text(json.dumps({"per_test": {"JLT-01": {"prioriteit": "P0", "startstatus": "Geslaagd"}}}))
    else:
        klein["fa"].write_text(
            json.dumps([{"id": "P4-0", "na": "P3", "beschrijving": "b", "go_nogo": "g", "status": "Gereed"}])
        )
    assert ue.main(args_voor(klein, *extra)) == 2
    assert "geweigerd" in capsys.readouterr().err
    assert klein["xlsx"].read_bytes() == voor
    assert not (klein["dir"] / "klein.xlsx.bak").exists()


def test_weigert_ander_formaat(klein):
    klein["wp"].write_text(json.dumps([{"ID": "B03-099", "Taak": "x"}]))
    assert ue.main(args_voor(klein)) == 2


def test_bewijs_jlt_naar_testmatrix_en_p4_0_naar_fasen(klein):
    assert ue.main(args_voor(klein)) == 0
    ev = klein["dir"] / "repo" / "docs" / "platform-v2" / "EVIDENCE.json"
    ev.parent.mkdir(parents=True)
    ev.write_text(
        json.dumps(
            [
                {
                    "id": "JLT-01",
                    "status": "Geslaagd",
                    "validatie": "Sim-geslaagd",
                    "bewijs": "run 1",
                    "bijgewerkt": "2026-11-09",
                },
                {"id": "P4-0", "status": "Bezig", "validatie": "Sim-getest", "bewijs": "b", "bijgewerkt": "2026-11-09"},
                {"id": "B03-014", "status": "Gereed", "bewijs": "x", "bijgewerkt": "2026-11-09"},
            ]
        ),
        encoding="utf-8",
    )
    uit = klein["dir"] / "uit.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 0
    na = onderdelen(uit)
    tm, fa, wp = blad(na, 3), blad(na, 5), blad(na, 2)
    assert (waarde(tm, "F4"), waarde(tm, "G4"), waarde(tm, "I4")) == ("Bezig", "run 1", "Sim-geslaagd")
    assert (waarde(fa, "A4"), waarde(fa, "D4"), waarde(fa, "F4")) == ("P4-0", "Bezig", "Sim-getest")
    assert waarde(wp, "J6") == "Bezig"  # B03-014: 'Gereed' teruggezet
    assert waarde(blad(na, 1), "B28") == "Bezig"  # Dashboard toont de status van P4-0


def test_contractpunten_en_reviews_in_eigen_overzicht(klein, capsys):
    """Contract 1.3 §11: C1.x-…- en REVIEW-…-regels krijgen geen Excel-rij maar staan in het eigen overzicht (nooit
    stil weggelaten); ook daar wordt 'Gereed' nooit doorgegeven."""
    assert ue.main(args_voor(klein)) == 0
    capsys.readouterr()
    ev = klein["dir"] / "repo2" / "docs" / "platform-v2" / "EVIDENCE.json"
    ev.parent.mkdir(parents=True)
    ev.write_text(
        json.dumps(
            [
                {"id": "C1.3-HCH-01", "status": "Bezig", "validatie": "Unit-getest", "bijgewerkt": "2026-11-10"},
                {"id": "C1.2-H5", "status": "Gereed", "validatie": "Sim-getest", "bijgewerkt": "2026-11-10"},
                {
                    "id": "REVIEW-ai-server-manager-contract-1.3",
                    "status": "Bezig",
                    "validatie": "Unit-getest",
                    "repo": "ai-server-manager",
                    "bijgewerkt": "2026-11-10",
                },
            ]
        ),
        encoding="utf-8",
    )
    uit = klein["dir"] / "uit2.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 0
    resultaat = json.loads(capsys.readouterr().out)
    overzicht = {r["id"]: r for r in resultaat["contractpunten_en_reviews"]}
    assert set(overzicht) == {"C1.3-HCH-01", "C1.2-H5", "REVIEW-ai-server-manager-contract-1.3"}
    assert overzicht["C1.2-H5"]["status"] == "Bezig"  # 'Gereed' teruggezet
    assert overzicht["C1.3-HCH-01"]["validatie"] == "Unit-getest"
    assert not [w for w in resultaat["waarschuwingen"] if "geen rij gevonden" in w]
    assert any("C1.2-H5" in w and "Gereed" in w for w in resultaat["waarschuwingen"])
    assert ue.is_extern("C1.3-ASM-15") and ue.is_extern("REVIEW-zoeken-en-persoonlijke-ai-statuspagina")
    assert not ue.is_extern("B01-001") and not ue.is_extern("JLT-12") and not ue.is_extern("C1.3")


def _vink_af(pad: Path, sheet: str, rid: str, status: str) -> None:
    """Simuleert de gebruiker die in de Excel zelf een status kiest."""
    wb = ue.Werkboek(pad)
    lay = ue.LAYOUT[sheet]
    row = next(r for r in ue.data_rows(wb.blad(sheet)) if ue.row_id(r, lay["id"]) == rid)
    ue.set_cell(row, lay["status"], status)
    wb.schrijf(pad)


def _bewijs(map_: Path, regels: list[dict]) -> Path:
    ev = map_ / "repo3" / "docs" / "platform-v2" / "EVIDENCE.json"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps(regels, ensure_ascii=False), encoding="utf-8")
    return ev


@pytest.mark.parametrize("andere_bron", [False, True])
def test_handmatige_status_zonder_eigen_bewijsregel_telt(klein, capsys, andere_bron):
    _vink_af(klein["xlsx"], "Werkpakketten", "B01-001", "Gereed")
    _vink_af(klein["xlsx"], "Testmatrix", "EX02", "Geslaagd")
    uit = klein["dir"] / "uit.xlsx"
    argv = ["--xlsx", str(klein["xlsx"]), "--out", str(uit)]
    if andere_bron:
        ev = _bewijs(klein["dir"], [{"id": "EX01", "status": "Bezig"}])
        argv.extend(["--evidence", str(ev)])
    assert ue.main(argv) == 0
    resultaat = json.loads(capsys.readouterr().out)
    assert resultaat["handmatig_afgevinkt"] == [
        {"id": "B01-001", "blad": "Werkpakketten", "status": "Gereed"},
        {"id": "EX02", "blad": "Testmatrix", "status": "Geslaagd"},
    ]
    assert resultaat["bijgewerkt_per_blad"]["handmatig_afgevinkt"] == 2
    assert _cel_xml(uit, 2, "J2") == _cel_xml(klein["xlsx"], 2, "J2")
    assert _cel_xml(uit, 3, "F3") == _cel_xml(klein["xlsx"], 3, "F3")


def test_bewijsbestanden_hebben_een_vaste_volgorde_en_inhoudscontrole(klein, capsys):
    eerste = _bewijs(klein["dir"] / "Bron-A", [{"id": "B01-001", "bewijs": "eerste bijdrage"}])
    tweede = _bewijs(klein["dir"] / "bron-b", [{"id": "B01-001", "bewijs": "tweede bijdrage"}])
    uitvoer = []
    for nummer, invoer in enumerate(((eerste, tweede), (tweede, eerste))):
        uit = klein["dir"] / f"bewijs-{nummer}.xlsx"
        assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", *map(str, invoer), "--out", str(uit)]) == 0
        uitvoer.append((uit.read_bytes(), json.loads(capsys.readouterr().out)))
    assert uitvoer[0] == uitvoer[1]
    assert uitvoer[0][1]["bewijsbronnen"] == [
        {"pad": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in (eerste, tweede)
    ]


def test_handmatig_afgevinkt_blijft_staan(klein, capsys):
    """S-P6-52 (besluit gebruiker 2026-11-23, optie 1): een 'Gereed'/'Geslaagd' van de gebruiker blijft staan; bewijs,
    validatie, blokkade en datum worden wel bijgewerkt; de rijen staan in 'handmatig_afgevinkt'."""
    _vink_af(klein["xlsx"], "Werkpakketten", "B01-001", "Gereed")
    _vink_af(klein["xlsx"], "Testmatrix", "EX01", "Geslaagd")
    ev = _bewijs(
        klein["dir"],
        [
            {
                "id": "B01-001",
                "status": "Bezig",
                "validatie": "Unit-getest",
                "bewijs": "b1",
                "bijgewerkt": "2026-11-23",
            },
            {"id": "EX01", "status": "Bezig", "validatie": "Sim-getest", "bewijs": "e1", "bijgewerkt": "2026-11-23"},
            {"id": "B03-001", "status": "Bezig", "bewijs": "b3", "bijgewerkt": "2026-11-23"},
        ],
    )
    uit = klein["dir"] / "uit.xlsx"
    argv = ["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]
    assert ue.main(argv) == 0
    resultaat = json.loads(capsys.readouterr().out)
    na = onderdelen(uit)
    wp, tm = blad(na, 2), blad(na, 3)
    assert (waarde(wp, "J2"), waarde(wp, "K2"), waarde(wp, "O2"), waarde(wp, "Q2")) == (
        "Gereed",
        "b1",
        "Unit-getest",
        "2026-11-23",
    )
    assert (waarde(tm, "F2"), waarde(tm, "G2"), waarde(tm, "I2")) == ("Geslaagd", "e1", "Sim-getest")
    assert waarde(wp, "J3") == "Bezig"  # rij zonder handmatige status volgt het bewijs
    assert resultaat["handmatig_afgevinkt"] == [
        {"id": "B01-001", "blad": "Werkpakketten", "status": "Gereed"},
        {"id": "EX01", "blad": "Testmatrix", "status": "Geslaagd"},
    ]
    assert resultaat["bijgewerkt_per_blad"]["handmatig_afgevinkt"] == 2
    assert not [w for w in resultaat["waarschuwingen"] if "tegenstrijdig" in w]
    # tweede run met dezelfde invoer verandert niets meer (idempotent)
    shutil.copy2(uit, klein["xlsx"])
    eerste = klein["xlsx"].read_bytes()
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev)]) == 0
    assert json.loads(capsys.readouterr().out)["gewijzigde_onderdelen"] == []
    assert klein["xlsx"].read_bytes() == eerste


@pytest.mark.parametrize("bewijsstatus", ["Geblokkeerd", "Mislukt"])
def test_handmatig_afgevinkt_tegenstrijdig_bewijs_waarschuwt(klein, capsys, bewijsstatus):
    _vink_af(klein["xlsx"], "Testmatrix", "EX02", "Geslaagd")
    ev = _bewijs(klein["dir"], [{"id": "EX02", "status": bewijsstatus, "bewijs": "x", "bijgewerkt": "2026-11-23"}])
    uit = klein["dir"] / "uit.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 0
    resultaat = json.loads(capsys.readouterr().out)
    assert waarde(blad(onderdelen(uit), 3), "F3") == "Geslaagd"  # het vinkje blijft; het gereedschap past het niet aan
    assert any("EX02" in w and "tegenstrijdig" in w and bewijsstatus in w for w in resultaat["waarschuwingen"])


def test_handmatige_waarde_buiten_lijst_niet_beschermd(klein, capsys):
    """Negatief: 'Klaar' staat niet in de lijst van het blad en wordt overschreven met de status uit het bewijs;
    'Geslaagd' hoort niet bij Werkpakketten en wordt dus ook niet beschermd."""
    _vink_af(klein["xlsx"], "Werkpakketten", "B01-001", "Klaar")
    _vink_af(klein["xlsx"], "Werkpakketten", "B03-001", "Geslaagd")
    ev = _bewijs(
        klein["dir"],
        [
            {"id": "B01-001", "status": "Bezig", "bijgewerkt": "2026-11-23"},
            {"id": "B03-001", "status": "Bezig", "bijgewerkt": "2026-11-23"},
        ],
    )
    uit = klein["dir"] / "uit.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 0
    resultaat = json.loads(capsys.readouterr().out)
    wp = blad(onderdelen(uit), 2)
    assert (waarde(wp, "J2"), waarde(wp, "J3")) == ("Bezig", "Bezig")
    assert resultaat["handmatig_afgevinkt"] == []


def test_zonder_handmatige_status_nooit_gereed(klein, capsys):
    """Negatief: bewijs dat 'Gereed'/'Geslaagd' vraagt, geeft op een rij zonder handmatige status nog steeds 'Bezig'."""
    ev = _bewijs(
        klein["dir"],
        [
            {"id": "B03-004", "status": "Gereed", "bijgewerkt": "2026-11-23"},
            {"id": "EX01", "status": "Geslaagd", "bijgewerkt": "2026-11-23"},
        ],
    )
    uit = klein["dir"] / "uit.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 0
    resultaat = json.loads(capsys.readouterr().out)
    na = onderdelen(uit)
    assert waarde(blad(na, 2), "J4") == "Bezig" and waarde(blad(na, 3), "F2") == "Bezig"
    assert resultaat["handmatig_afgevinkt"] == []


def _zet_cel_xml(pad: Path, sheet: str, ref: str, binnen: str, t: str | None) -> None:
    """Vervangt de inhoud van één cel door eigen XML (inline opgemaakte tekst of een formule)."""
    wb = ue.Werkboek(pad)
    rij = next(r for r in ue.data_rows(wb.blad(sheet)) if r.get("r") == re.sub(r"[A-Z]", "", ref))
    cel = ue._cell_for(rij, ue.col_index(ref))
    for kind in list(cel):
        cel.remove(kind)
    for k in ("t", "s"):
        cel.attrib.pop(k, None)
    if t:
        cel.set("t", t)
    for kind in etree.fromstring(f"<x:c {NSDECL}>{binnen}</x:c>"):
        cel.append(kind)
    wb.schrijf(pad)


def _cel_xml(pad: Path, nr: int, ref: str) -> bytes:
    return etree.tostring(next(c for c in blad(onderdelen(pad), nr).iter(X + "c") if c.get("r") == ref))


def test_handmatig_opgemaakte_tekst_blijft_staan(klein, capsys):
    """R-EERLIJK-1: 'Gereed' als inline opgemaakte tekst ('Ge' vet + 'reed') is een geldige handmatige keuze; de cel
    blijft na twee runs byte-gelijk (waarde en opmaak)."""
    opgemaakt = "<x:is><x:r><x:rPr><x:b/></x:rPr><x:t>Ge</x:t></x:r><x:r><x:t>reed</x:t></x:r></x:is>"
    _zet_cel_xml(klein["xlsx"], "Werkpakketten", "J2", opgemaakt, "inlineStr")
    cel_voor = _cel_xml(klein["xlsx"], 2, "J2")
    ev = _bewijs(klein["dir"], [{"id": "B01-001", "status": "Bezig", "bewijs": "b1", "bijgewerkt": "2026-11-23"}])
    een, twee = klein["dir"] / "een.xlsx", klein["dir"] / "twee.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(een)]) == 0
    assert json.loads(capsys.readouterr().out)["handmatig_afgevinkt"] == [
        {"id": "B01-001", "blad": "Werkpakketten", "status": "Gereed"}
    ]
    assert ue.main(["--xlsx", str(een), "--evidence", str(ev), "--out", str(twee)]) == 0
    assert json.loads(capsys.readouterr().out)["gewijzigde_onderdelen"] == []
    assert _cel_xml(een, 2, "J2") == _cel_xml(twee, 2, "J2") == cel_voor
    assert openpyxl.load_workbook(twee)["Werkpakketten"]["J2"].value == "Gereed"
    assert waarde(blad(onderdelen(twee), 2), "K2") == "b1"


@pytest.mark.parametrize("cache", ["", "Gereed"])
@pytest.mark.parametrize("bewijs", [None, "Geblokkeerd"])
def test_formule_in_statuskolom_is_geen_handmatige_keuze(klein, capsys, cache, bewijs):
    """R-EERLIJK-2: alleen een letterlijke status telt als handmatige keuze. Een formule (=B3 met 'Gereed' in B3) wordt
    door bewijs gewoon overschreven, en de herberekening schrijft nooit 'Gereed' in de cache van een statuscel."""
    _zet_cel_xml(klein["xlsx"], "Werkpakketten", "B3", "<x:v>Gereed</x:v>", "str")
    _zet_cel_xml(klein["xlsx"], "Werkpakketten", "J3", f"<x:f>B3</x:f>{'<x:v>Gereed</x:v>' if cache else ''}", "str")
    cel_voor = _cel_xml(klein["xlsx"], 2, "J3")
    regels = [{"id": "B01-001", "status": "Bezig", "bijgewerkt": "2026-11-23"}]
    if bewijs:
        regels.append({"id": "B03-001", "status": bewijs, "bewijs": "x", "bijgewerkt": "2026-11-23"})
    ev = _bewijs(klein["dir"], regels)
    uit = klein["dir"] / "uit.xlsx"
    assert ue.main(["--xlsx", str(klein["xlsx"]), "--evidence", str(ev), "--out", str(uit)]) == 0
    resultaat = json.loads(capsys.readouterr().out)
    assert resultaat["handmatig_afgevinkt"] == []
    assert not [w for w in resultaat["waarschuwingen"] if "tegenstrijdig" in w]
    cel = next(c for c in blad(onderdelen(uit), 2).iter(X + "c") if c.get("r") == "J3")
    if bewijs:
        assert cel.find(X + "f") is None and ue.cell_text(cel) == bewijs
    else:
        assert _cel_xml(uit, 2, "J3") == cel_voor  # cache niet door het gereedschap op 'Gereed' gezet
        assert any("Werkpakketten!J3" in w and "Gereed" in w for w in resultaat["waarschuwingen"])


def test_herberekening_en_verwijzingen():
    assert ue.shift_ref("$A$2:$A$306", 307, 5, True) == "$A$2:$A$311"
    assert ue.shift_ref("$A$2:$A$306", 40, 1, False) == "$A$2:$A$307"
    assert ue.shift_ref("A6", 6, 1, False) == "A7" and ue.shift_ref("A5", 6, 1, True) == "A5"
    f = 'COUNTIF(Werkpakketten!$J$2:$J$306,"Werkpakketten!A1")+Fasen!A6'
    assert (
        ue.shift_formula(f, "Werkpakketten", False, 307, 2, True)
        == 'COUNTIF(Werkpakketten!$J$2:$J$308,"Werkpakketten!A1")+Fasen!A6'
    )
    assert ue.route("JLT-12") == "Testmatrix" and ue.route("P4-0") == "Fasen" and ue.route("EX01") == "Testmatrix"
    assert ue.route("D07") == "Besluiten" and ue.route("B03-015") == "Werkpakketten"


# ------------------------------------------------------------------ test op de echte Excel (tijdelijke kopie)
@pytest.mark.skipif(not (EXCEL.exists() and B03.exists()), reason="echte Excel of B03-invoer ontbreekt")
def eindstatussen(delen: dict[str, bytes]) -> set[tuple[int, str, str]]:
    """(blad, ID, waarde) van elke statuscel met 'Gereed'/'Geslaagd' (letterlijk of als formulecache)."""
    uit = set()
    for nr, kol in ((2, 10), (3, 6), (4, 5), (5, 4)):
        for rij in blad(delen, nr).find(X + "sheetData").findall(X + "row")[1:]:
            tekst = ue.cell_text(ue.find_cell(rij, kol))
            if tekst in ue.FORBIDDEN:
                uit.add((nr, ue.row_id(rij), tekst))
    return uit


@pytest.mark.parametrize("met_vinkje", [False, True])
def test_echte_excel_in_tijdelijke_kopie(tmp_path: Path, met_vinkje: bool):
    kopie = tmp_path / "echt.xlsx"
    shutil.copy2(EXCEL, kopie)
    if met_vinkje:  # R-EERLIJK-4: een bestaande handmatige keuze van de gebruiker mag blijven staan
        eerste_id = ids(blad(onderdelen(kopie), 2))[0]
        _vink_af(kopie, "Werkpakketten", eerste_id, "Gereed")
    voor = onderdelen(kopie)
    if met_vinkje:
        assert (2, eerste_id, "Gereed") in eindstatussen(voor)
    rijen = json.loads((B03 / "werkpakketten.json").read_text(encoding="utf-8"))
    testen = json.loads((B03 / "testen.json").read_text(encoding="utf-8"))
    meta = json.loads((B03 / "EXCEL_TAKEN_PER_REPO.json").read_text(encoding="utf-8"))["per_test"]
    ids_voor = set(ids(blad(voor, 2)))
    tids_voor = set(ids(blad(voor, 3)))
    args = [
        "--xlsx",
        str(kopie),
        "--werkpakketten",
        str(B03 / "werkpakketten.json"),
        "--testen",
        str(B03 / "testen.json"),
        "--testmeta",
        str(B03 / "EXCEL_TAKEN_PER_REPO.json"),
        "--testdocument",
        "02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md",
        "--fasen",
        str(B03 / "fasen.json"),
        "--date",
        "2026-11-09",
    ]
    assert ue.main(args) == 0
    na = onderdelen(kopie)
    wp, tm, fa, db = blad(na, 2), blad(na, 3), blad(na, 5), blad(na, 1)
    wids, tids, fids = ids(wp), ids(tm), ids(fa)
    # rij-aantallen: elke rij precies één keer
    assert len(wids) == len(set(wids)) == len(ids_voor | {r["ID"] for r in rijen})
    assert len(tids) == len(set(tids)) == len(tids_voor | {t[0] for t in testen})
    assert {t[0] for t in testen} <= set(tids) and {r["ID"] for r in rijen} <= set(wids)
    assert fids.index("P4-0") == fids.index("P3") + 1 == fids.index("P4") - 1
    # tabel- en validatiebereiken lopen tot de laatste rij
    for nr, tabel, kol in ((2, "table1.xml", "J"), (3, "table2.xml", "F")):
        laatste = int(blad(na, nr).find(X + "sheetData").findall(X + "row")[-1].get("r"))
        assert etree.fromstring(na[f"xl/tables/{tabel}"]).get("ref").endswith(str(laatste))
        assert set(sqrefs(blad(na, nr))) == {f"{kol}2:{kol}{laatste}"}
    assert sqrefs(fa) == [f"D2:D{len(fids) + 1}"]
    # B03-rijen gegroepeerd, prioriteit en startstatus per testrij uit EXCEL_TAKEN_PER_REPO
    b03 = [i for i in wids if i.startswith("B03-")]
    assert wids[wids.index(b03[0]) : wids.index(b03[0]) + len(b03)] == sorted(b03)
    for rij in tm.find(X + "sheetData").findall(X + "row")[1:]:
        tid = ue.row_id(rij)
        if tid in meta:
            assert ue.cell_text(ue.find_cell(rij, 5)) == meta[tid]["prioriteit"]
    # geen nieuwe eindstatus: alleen de handmatige keuzes van vóór de run (per blad en ID) staan er nog
    assert eindstatussen(na) == eindstatussen(voor)
    # Dashboard telt alle rijen
    assert waarde(db, "B9") == str(len(wids)) and waarde(db, "B14") == str(len(tids))
    assert [waarde(db, f"A{r}") for r in range(26, 26 + len(fids))] == fids
    # ongewijzigde onderdelen
    for naam in (
        "xl/worksheets/sheet4.xml",
        "xl/worksheets/sheet7.xml",
        "xl/worksheets/sheet8.xml",
        "xl/tables/table3.xml",
        "xl/styles.xml",
        "xl/workbook.xml",
        "[Content_Types].xml",
    ):
        assert voor[naam] == na[naam], naam
    a6, b6 = blad(voor, 6), blad(na, 6)
    for tag in ("extLst", "conditionalFormatting", "cols"):
        assert etree.tostring(a6.find(X + tag)) == etree.tostring(b6.find(X + tag))
    # idempotent en leesbaar
    eerste = kopie.read_bytes()
    assert ue.main(args) == 0
    assert kopie.read_bytes() == eerste
    wb = openpyxl.load_workbook(kopie, read_only=True)
    assert wb.sheetnames == [
        "Dashboard",
        "Werkpakketten",
        "Testmatrix",
        "Besluiten",
        "Fasen",
        "Appoverzicht",
        "Releases",
        "Instructies",
    ]
    with EXCEL.open("rb") as sjabloon:
        origineel = openpyxl.load_workbook(sjabloon, read_only=True)
        for naam in wb.sheetnames:
            kop = list(next(origineel[naam].values))
            if naam == "Appoverzicht":
                kop[4] = "Afgevinkt"
            assert next(wb[naam].values) == tuple(kop)
        origineel.close()
    wb.close()
