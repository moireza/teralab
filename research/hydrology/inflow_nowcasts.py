"""Rebuild the NVE weekly useful-inflow nowcast comparison; requires pdftotext."""
import argparse
import csv
import hashlib
import json
import re
import statistics
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

INDEX = "https://www.nve.no/nytt-fra-nve/rapporter-kraftsituasjonen/"
ZONES = ("NO", "NO1", "NO2", "NO3", "NO4", "NO5")
AS_OF = date(2026, 12, 5)
AGENT = "PowerObservatory-public-research/1.0 (NVE weekly inflow report replication)"
CACHE = Path(tempfile.gettempdir()) / "power-observatory-nve-pdf"


class AnchorText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.href = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.parts = []

    def handle_data(self, text):
        if self.href:
            self.parts.append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.links.append((self.href, " ".join(" ".join(self.parts).split())))
            self.href = None


def retrieve(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"www.nve.no", "nve.no"}:
        raise ValueError(f"Unexpected source {url}")
    request = Request(url, headers={"User-Agent": AGENT})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise


def links(url):
    parser = AnchorText()
    parser.feed(retrieve(url).decode("utf-8"))
    return [(urljoin(url, ref), text) for ref, text in parser.links]


def list_reports():
    available = []
    pattern = r"Kraftsituasjonen (?:uke|veke) (\d+), (2026)\s+(\d{2}\.\d{2}\.\d{4})"
    for url, text in links(INDEX):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            week, year, stamp = match.groups()
            published = datetime.strptime(stamp, "%d.%m.%Y").date()
            if published <= AS_OF:
                available.append((int(year), int(week), published, url))
    if len({(year, week) for year, week, *_ in available}) != len(available):
        raise ValueError("Multiple reports for a single week.")
    return sorted(available)


def parse_table(text, report_week):
    text = text.replace("\u00ad", "").replace("\u00a0", " ")
    block = re.search(r"Tabell\s+3\b[^\n]*?tilsig\b(.*?)(?:Tabell\s+4\b|\Z)", text, re.I|re.S)
    if block is None:
        raise ValueError(f"Missing inflow table in week {report_week}")
    body = block.group(1)
    values = {}
    for line in body.splitlines():
        match = re.fullmatch(
            r"\s*(?:(?:Noreg|Norge)|(?:.+?\b(NO[1-5])))\s+"
            r"(-?\d+[.,]\d+)\s+\d+(?:[.,]\d+)?\s+"
            r"(-?\d+[.,]\d+)\s+\d+(?:[.,]\d+)?\s*", line.replace("−","-"), re.I
        )
        if match:
            zone, actual, forecast = match.groups()
            if (zone or "NO") in values:
                raise ValueError(f"Duplicate zone in week {report_week}")
            values[(zone or "NO").upper()] = (float(actual.replace(",", ".")), float(forecast.replace(",", ".")))
    if set(values) != set(ZONES):
        raise ValueError(f"Week {report_week}: incomplete table for {list(values)}")
    return values


def get_report(entry):
    year, week, issued, url = entry
    stem = CACHE / f"{year}-{week:02}"
    metadata, pdf = stem.with_suffix(".json"), stem.with_suffix(".pdf")
    if metadata.exists() and pdf.exists():
        pdf_url = json.loads(metadata.read_text())["pdf"]
        data = pdf.read_bytes()
    else:
        found = [(href, txt) for href, txt in links(url)
                 if urlsplit(href).path.lower().endswith(".pdf") and re.search(r"kraftsituasjon|rapport", txt, re.I)]
        if len(found) != 1:
            raise ValueError(f"Week {week}: ambiguous report links {found}")
        pdf_url = found[0][0]
        data = retrieve(pdf_url)
        if not data.startswith(b"%PDF"):
            raise ValueError(f"Invalid PDF for {url}")
        pdf.write_bytes(data)
        metadata.write_text(json.dumps({"pdf":pdf_url}))
    content = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], text=True)
    vals = parse_table(content, week)
    return {"week": week, "year": year, "issued": issued.isoformat(), "url": url, "pdf": pdf_url,
            "sha256": hashlib.sha256(data).hexdigest(), "values": vals}


def accuracy(rows, zone):
    errors, baselines, wins, ties = [], [], 0, 0
    for row in rows:
        values = {k:Decimal(str(v)) for k,v in row["zones"][zone].items()}
        error = abs(values["forecast"]-values["actual"])
        baseline = abs(values["baseline"]-values["actual"])
        errors.append(error)
        baselines.append(baseline)
        wins += error < baseline
        ties += error == baseline
    m, b = statistics.mean(errors), statistics.mean(baselines)
    return {"n":len(errors), "mae":round(float(m),4), "baselineMae":round(float(b),4),
            "skillPct":round(100*float(1-m/b),2) if b else None, "wins":wins,
            "ties":ties,"losses":len(errors)-wins-ties}


def build(reports):
    by_start = {date.fromisocalendar(r["year"], r["week"], 1):r for r in reports}
    rows = []
    pending = None
    for day, source in sorted(by_start.items()):
        next_monday = day + timedelta(days=7)
        target_year, target_week, _ = next_monday.isocalendar()
        issued = date.fromisoformat(source["issued"])
        if not next_monday <= issued <= next_monday+timedelta(days=6):
            raise ValueError(f"Not a midweek issue for {target_year}-W{target_week}: {issued}")
        next_report = by_start.get(next_monday)
        code = f"{target_year}-W{target_week:02}"
        rec = {"week":code, "issued":source["issued"], "forecastSource":source["pdf"], "zones":{}}
        if next_report is not None:
            if next_report["issued"] <= source["issued"]:
                raise ValueError(f"Outcome precedes issue for {code}")
            rec.update(verified=next_report["issued"], verificationSource=next_report["pdf"])
        for zone in ZONES:
            baseline, forecast = source["values"][zone]
            rec["zones"][zone] = {"forecast":forecast,"baseline":baseline}
            if next_report:
                rec["zones"][zone]["actual"] = next_report["values"][zone][0]
        if next_report:
            rows.append(rec)
        elif day == max(by_start):
            pending = rec
    return {
        "asOf":AS_OF.isoformat(), "unit":"TWh", "target":"NVE weekly useful hydropower inflow",
        "method":"The NVE bulletin published inside the target week reports a nowcast for that Monday to Sunday. Compare it with the next bulletin's estimate for the same week. Persistence carries forward the previous week's inflow estimate from the very same issue.",
        "precision":"Source values are rounded to 0.1 TWh. Equal absolute errors count as ties. Areas share the same weather and should be reported separately. National values use the source national figure.",
        "provenance":"Data and nowcasts by the Norwegian Water Resources and Energy Directorate (NVE). Target values are NVE's subsequent estimates based on production and changes in reservoir energy storage. Fraction of last-week persistence MAE removed is reported as percentage skill.",
        "license":"Norwegian Licence for Open Government Data (NLOD), as specified by NVE for these hydrological data.",
        "source":INDEX,"details":"https://www.nve.no/energi/analyser-og-statistikk/hydrologiske-data-til-kraftsituasjonsrapporten/",
        "summary":{zone:accuracy(rows,zone) for zone in ZONES}, "rows":rows,"pending":pending,
        "reports":[{k:v for k,v in r.items() if k!="values"} for r in reports]
    }


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=Path,default=Path(__file__).resolve().parent)
    args=ap.parse_args()
    CACHE.mkdir(exist_ok=True,parents=True)
    available=list_reports()
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports=list(pool.map(get_report, available))
    result=build(reports)
    args.out.mkdir(parents=True,exist_ok=True)
    dest=args.out/"inflow-nowcasts.json"
    dest.write_text(json.dumps(result,ensure_ascii=False,separators=(",",":"))+"\n")
    with (args.out/"inflow-nowcasts.csv").open("w",newline="") as out:
        writer=csv.writer(out)
        writer.writerow(["target_week","zone","issue_date","verification_date","forecast_twh","persistence_twh","later_estimate_twh","issue_report","verification_report"])
        for row in result["rows"]+[result["pending"]]:
            for zone,v in row["zones"].items():
                writer.writerow([row["week"],zone,row["issued"],row.get("verified",""),v["forecast"],v["baseline"],v.get("actual",""),row["forecastSource"],row.get("verificationSource","")])
    print(json.dumps(result["summary"],indent=2))
    print("Pending:",result["pending"]["week"],result["pending"]["issued"])


if __name__=="__main__":
    main()
