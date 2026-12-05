"""Retrieve dated NVE reports and parse open NVE hydrological indicators.

Rebuilding requires Python 3.10+, pdftotext (Poppler) and internet access.
National energy equivalents use TWh, not precipitation depth in mm.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen
import html
import hashlib
import json
import re
import subprocess
import sys
import time

INDEX = "https://www.nve.no/nytt-fra-nve/rapporter-kraftsituasjonen/"
NVE = "https://www.nve.no"
URL_PATTERN = re.compile(
    r'<li>\s*<a href="([^"]*kraftsituasjonen[^"]+)"[^>]*>.+?<h3[^>]*>([^<]*)</h3>.+?n-pagelist-item-content-meta">\s*(\d{2}\.\d{2}\.\d{4})',
    re.S,
)
FIELDS = {
    2: ["precipTwh", "precipPctNormal", "forecastPrecipTwh", "forecastPrecipPctNormal"],
    3: ["inflowTwh", "inflowPctNormal", "forecastInflowTwh", "forecastInflowPctNormal"],
    4: [
        "yearToDatePrecipTwh",
        "yearToDatePrecipDeviationTwh",
        "yearToDateInflowTwh",
        "yearToDateInflowDeviationTwh",
    ],
    5: [
        "balanceTwh",
        "reservoirDeviationTwh",
        "snowSoilGroundwaterDeviationTwh",
        "balanceChangeTwh",
    ],
}


def cached(url, cache, filename):
    path = cache / filename
    if path.exists():
        return path.read_bytes()
    for attempt in range(3):
        try:
            with urlopen(
                Request(url, headers={"User-Agent": "Kraftobservatoriet public data research"}),
                timeout=45,
            ) as response:
                body = response.read()
            path.write_bytes(body)
            return body
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(0.6 * (attempt + 1))


def parse_tables(text):
    result = {}
    for number, columns in FIELDS.items():
        start = re.search(rf"(?im)^\s*Tabell {number}\b", text)
        if not start:
            raise ValueError(f"Missing NVE table {number}")
        rest = text[start.end() :]
        stop = re.search(r"(?im)^\s*(?:Tabell|Figur)\s+\d+\b", rest)
        section = rest[: stop.start()] if stop else rest
        values = {}
        for line in section.splitlines():
            match = re.match(r"^\s*(Noreg|Norge|.*?\bNO[1-5])\s+([-−0-9].*?)\s*$", line)
            if not match:
                continue
            area = "NO" if match[1] in ("Noreg", "Norge") else match[1][-3:]
            fields = match[2].replace("−", "-").replace(",", ".").split()
            if area in values or len(fields) != 4:
                continue
            try:
                values[area] = dict(
                    zip(
                        columns, (None if value in ("-", "–") else float(value) for value in fields)
                    )
                )
            except ValueError:
                continue
            if len(values) == 6:
                break
        if len(values) != 6:
            raise ValueError(f"Incomplete NVE table {number}: {values.keys()}")
        for area, metrics in values.items():
            result.setdefault(area, {}).update(metrics)
    return result


def build_reports(cache, cutoff):
    cache.mkdir(parents=True, exist_ok=True)
    index = cached(INDEX, cache, "reports-index.html").decode("utf-8")
    entries = []
    for partial, name, release in URL_PATTERN.findall(index):
        m = re.search(r"\b(?:veke|uke)\s+(\d+)\s*,\s*(\d{4})", name, re.I)
        if not m:
            continue
        week, year = int(m[1]), int(m[2])
        published = datetime.strptime(release, "%d.%m.%Y").date()
        if published <= cutoff and year == cutoff.isocalendar().year:
            entries.append((year, week, published.isoformat(), urljoin(NVE, partial)))
    chosen = sorted(entries, reverse=True)[:14]
    if not chosen:
        raise ValueError("No weekly report matched the cutoff")

    def fetch(entry):
        year, week, published, page = entry
        name = f"{year}-W{week:02}"
        webpage = cached(page, cache, name + ".html").decode("utf-8")
        hrefs = [
            html.unescape(u)
            for u in re.findall(r'href="([^"]+\.pdf(?:\?[^"]*)?)"', webpage, re.I)
            if "kraftsitua" in u.lower() and "/media/" in u
        ]
        if len(set(hrefs)) != 1:
            raise ValueError(f"Ambiguous PDF for {name}: {hrefs}")
        pdf = urljoin(NVE, hrefs[0])
        document = cached(pdf, cache, name + ".pdf")
        content = subprocess.check_output(
            ["pdftotext", "-layout", str(cache / (name + ".pdf")), "-"]
        ).decode("utf-8")
        asof = date.fromisocalendar(year, week, 7)
        nextweek = asof.toordinal() + 7
        return dict(
            week=name,
            weekEnding=asof.isoformat(),
            published=published,
            forecastWeekEnding=date.fromordinal(nextweek).isoformat(),
            source=pdf,
            sha256=hashlib.sha256(document).hexdigest(),
            areas=parse_tables(content),
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        return sorted(pool.map(fetch, chosen), key=lambda r: r["weekEnding"])


if __name__ == "__main__":
    root = Path(sys.argv[1])
    reports = build_reports(root, date.fromisoformat(sys.argv[2]))
    (root / "hydrology-reports.json").write_text(json.dumps(reports))
    print("Collected", len(reports), "dated NVE reports.")
