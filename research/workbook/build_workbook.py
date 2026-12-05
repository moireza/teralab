"""Build Power-Observatory.xlsx from Open XML layouts and editable cell tables.

Python 3.9+ and its standard library are sufficient. Rows are stored in TSV
files inside workbook-tables.zip, in worksheet order. To edit, extract the ZIP
and pass the extracted folder to --source. Formulas use ordinary Excel syntax.
"""
import argparse
import csv
import io
import json
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
TAG = lambda name: f"{{{NS}}}{name}"


def workbook_from_directory(source, output):
    spec = json.loads((source / "sheets.json").read_text(encoding="utf-8"))
    layout = source / "layout"
    generated = {}
    for sheet in spec:
        xml = ET.parse(layout / sheet["part"])
        rows = {int(n.attrib["r"]): n for n in xml.getroot().find("m:sheetData", {"m": NS})}
        with (source / sheet["cells"]).open(encoding="utf-8", newline="") as stream:
            for item in csv.DictReader(stream, delimiter="\t"):
                attr = {"r": item["cell"]}
                if item["style"]:
                    attr["s"] = item["style"]
                if item["type"]:
                    attr["t"] = item["type"]
                row_num = int(item["row"])
                cell = ET.SubElement(rows[row_num], TAG("c"), attr)
                if item["formula"]:
                    ET.SubElement(cell, TAG("f")).text = item["formula"].removeprefix("=")
                if item["type"] == "inlineStr":
                    container = ET.SubElement(cell, TAG("is"))
                    ET.SubElement(container, TAG("t")).text = item["value"]
                elif item["value"] != "" or item["has_cached_value"] == "1":
                    ET.SubElement(cell, TAG("v")).text = item["value"]
        generated[sheet["part"]] = ET.tostring(xml.getroot(), encoding="utf-8", xml_declaration=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for member in sorted(layout.rglob("*")):
            if member.is_file():
                part = member.relative_to(layout).as_posix()
                archive.writestr(part, generated.get(part, member.read_bytes()))


def main():
    this_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=this_dir / "workbook-tables.zip")
    parser.add_argument("--output", type=Path, default=Path("Power-Observatory.xlsx"))
    args = parser.parse_args()
    if args.source.is_dir():
        workbook_from_directory(args.source, args.output)
    else:
        with tempfile.TemporaryDirectory() as temp:
            with ZipFile(args.source) as archive:
                root = Path(temp).resolve()
                for name in archive.namelist():
                    if not (root / name).resolve().is_relative_to(root):
                        raise ValueError("Invalid path in workbook source")
                archive.extractall(root)
            workbook_from_directory(root, args.output)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
