"""Add the live regional register to the original English trading workbook."""
from datetime import datetime
from io import BytesIO
from string import ascii_uppercase
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from ui import DIST
from individual_forecasts import LABELS, MODELS, live_standing

SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"


def add(tag, parent, **attrs):
    return ET.SubElement(parent, "{" + SHEET + "}" + tag, attrs)


def cell_value(node, ref, value):
    if value is None:
        return
    cell = add("c", node, r=ref)
    if isinstance(value, str):
        cell.set("t","inlineStr")
        add("t", add("is",cell)).text = value
    else:
        add("v",cell).text = str(value)


def regional_sheet(records, lab_records=()):
    challenges = {r["target"]: r for r in lab_records}
    sheet = ET.Element("{" + SHEET + "}worksheet")
    views = add("sheetViews",sheet)
    view = add("sheetView",views,workbookViewId="0")
    add("pane",view,ySplit="3",topLeftCell="A4",activePane="bottomLeft",state="frozen")
    widths = add("cols", sheet)
    for i, width in enumerate([16, 10, 27, 18, 18, 18, 18, 29, 18, 18, 18, 18, 18, 18, 18, 67], 1):
        add("col",widths,min=str(i),max=str(i),width=str(width),customWidth="1")
    data = add("sheetData",sheet)
    def row(number, values):
        node = add("row", data, r=str(number))
        for letter, value in zip(ascii_uppercase, values):
            cell_value(node,letter+str(number),value)
        return node
    row(1, ["TeraLab · Norwegian day-ahead forecasts"])
    row(2, ["All values in EUR/MWh. Settled prices are verified after delivery."])
    row(3, ["Delivery date", "Price area", "Issued in UTC", "Original four-model mean", "Benchmark", "Settled", "Original mean absolute error",
            "Challengers issued in UTC", "Nordic MLP", "Forest P10", "Forest P50", "Forest P90", "Chronos P10",
            "Chronos P50", "Chronos P90", "Challenger SHA-256"])
    index = 3
    for release in reversed(records):
        for zone, item in release["zones"].items():
            index += 1
            node = row(index,[release["target"],zone,release["issuedAt"],item["forecast"],item["benchmark"],item["actual"]])
            cell = add("c",node,r="G" + str(index))
            add("f",cell).text = f'IF(ISNUMBER(F{index}),ABS(D{index}-F{index}),"")'
            if item["actual"] is not None:
                add("v",cell).text = str(round(abs(item["forecast"] - item["actual"]), 4))
            else:
                cell.set("t","str")
                add("v",cell)
            trial=challenges.get(release["target"])
            if trial:
                models=trial["zones"][zone]
                values=[trial["origin"],models["epf_mlp"]["p50"],
                        *[models[m][q] for m in ("quantile_forest","chronos_bolt") for q in ("p10","p50","p90")],
                        trial["sha256"]]
                for letter,value in zip(ascii_uppercase[7:16],values,strict=True):
                    cell_value(node,letter+str(index),value)
    add("autoFilter",sheet,ref=f"A3:P{index}")
    return ET.tostring(sheet,encoding="utf-8",xml_declaration=True)


def individual_sheet(records, tracker=None):
    sheet=ET.Element("{"+SHEET+"}worksheet")
    view=add("sheetView",add("sheetViews",sheet),workbookViewId="0",tabSelected="1")
    add("pane",view,ySplit="3",topLeftCell="A4",activePane="bottomLeft",state="frozen")
    widths=add("cols",sheet)
    for i,width in enumerate([17,13,14,14,14,14,21,25,17,18,31,31,68,68],1):
        add("col",widths,min=str(i),max=str(i),width=str(width),customWidth="1")
    data=add("sheetData",sheet)
    def row(index,values):
        element=add("row",data,r=str(index))
        for col,v in zip(ascii_uppercase,values):
            cell_value(element,col+str(index),v)
    title = "TeraLab · Seven individual price models"
    if tracker is not None:
        heading, detail = live_standing(tracker)
        title += f"  |  {heading} · {detail}"
    row(1,[title])
    row(2,["Daily wholesale price in EUR/MWh. Blank values are awaiting issue or settlement."])
    row(3,["Delivery","Price area",*[LABELS[m] for m in MODELS],"Settled EUR/MWh",
           "First four issued, UTC","Last three issued, UTC","First issue SHA-256","Additional issue SHA-256"])
    index=3
    for rec in reversed(records):
        extra=rec["additional"]
        for z,v in rec["individuals"].items():
            index+=1
            row(index,[rec["target"],z,*[v.get(m) for m in MODELS],rec["zones"][z]["actual"],
                       rec["issuedAt"],extra["origin"] if extra else None,rec["sha256"],extra["sha256"] if extra else None])
    add("autoFilter",sheet,ref=f"A3:N{index}")
    return ET.tostring(sheet,encoding="utf-8",xml_declaration=True)


def build_workbook(records, lab_records=(), tracker=None):
    root = DIST / "downloads"
    dest = BytesIO()
    with ZipFile(root / "Power-Observatory.xlsx") as base, ZipFile(dest,"w",ZIP_DEFLATED) as out:
        book = ET.fromstring(base.read("xl/workbook.xml"))
        sheets = book.find("{*}sheets")
        number = max(int(s.get("sheetId")) for s in sheets) + 1
        name = f"xl/worksheets/sheet{number}.xml"
        assert name not in base.namelist()
        bookviews = book.find("{*}bookViews")
        if bookviews is None:
            bookviews = ET.Element("{" + SHEET + "}bookViews")
            book.insert(list(book).index(sheets), bookviews)
        view = bookviews.find("{*}workbookView")
        if view is None:
            view = add("workbookView",bookviews)
        view.set("activeTab", str(len(sheets)+1))
        tab = add("sheet",sheets,name="Norway prices",sheetId=str(number))
        tab.set("{" + REL + "}id","rIdTeraLabAreas")
        rels = ET.fromstring(base.read("xl/_rels/workbook.xml.rels"))
        ET.SubElement(rels,"{" + PACKAGE + "}Relationship",Id="rIdTeraLabAreas",Type=REL+"/worksheet",Target="/" + name)
        types = ET.fromstring(base.read("[Content_Types].xml"))
        ET.SubElement(types,"{" + TYPES + "}Override",PartName="/" + name,
                      ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        individual_path=f"xl/worksheets/sheet{number+1}.xml"
        individual=add("sheet",sheets,name="Individual forecasts",sheetId=str(number+1))
        individual.set("{"+REL+"}id","rIdTeraLabIndividual")
        ET.SubElement(rels,"{"+PACKAGE+"}Relationship",Id="rIdTeraLabIndividual",Type=REL+"/worksheet",Target="/"+individual_path)
        ET.SubElement(types,"{"+TYPES+"}Override",PartName="/"+individual_path,
                      ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        replacements = {path:ET.tostring(doc,encoding="utf-8",xml_declaration=True) for path,doc in
                        (("xl/workbook.xml",book),("xl/_rels/workbook.xml.rels",rels),("[Content_Types].xml",types))}
        for item in base.infolist():
            value = replacements.get(item.filename)
            if value is None:
                value = base.read(item)
                if item.filename in ("docProps/core.xml","xl/worksheets/sheet1.xml"):
                    value = value.replace(b"the Norwegian Power Observatory",b"TeraLab").replace(b"Norwegian Power Observatory",b"TeraLab")
            out.writestr(item,value)
        stamp = datetime.fromisoformat(max([r["scoredAt"] or r["issuedAt"] for r in records] +
                                           [r["scoredAt"] or r["origin"] for r in lab_records]))
        part = ZipInfo(name, stamp.timetuple()[:6])
        out.writestr(part,regional_sheet(records,lab_records),compress_type=ZIP_DEFLATED)
        out.writestr(ZipInfo(individual_path,stamp.timetuple()[:6]),individual_sheet(records,tracker),compress_type=ZIP_DEFLATED)
    temporary = root / "TeraLab.xlsx.tmp"
    temporary.write_bytes(dest.getvalue())
    temporary.replace(root / "TeraLab.xlsx")
