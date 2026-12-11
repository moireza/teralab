#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Download observed five-minute Norwegian exports to Denmark from Energinet."""

import argparse
import csv
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from time import sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent
DATASET = "ElectricityProdex5MinRealtime"
BASE = "https://api.energidataservice.dk/dataset/" + DATASET
METADATA = "https://api.energidataservice.dk/meta/Dataset/" + DATASET
LOCAL = ZoneInfo("Europe/Copenhagen")


def fetch_json(url):
    request = Request(url, headers={"Accept": "application/json",
                                  "User-Agent": "Norwegian-Market-Research/1.0"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as error:
            # Energinet answers bursts with 429 and a Retry-After in seconds.
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            retry = error.headers.get("Retry-After", "")
            sleep(min(30, int(retry) if retry.isdecimal() else 10 * (attempt + 1)))


def query_url(start, end):
    return BASE + "?" + urlencode({
        "start": start.isoformat(), "end": end.isoformat(), "limit": 0,
        "filter": json.dumps({"PriceArea": ["DK1"]}, separators=(",", ":")),
        "columns": "Minutes5UTC,Minutes5DK,PriceArea,ExchangeNorway", "sort": "Minutes5UTC asc",
    })


def read_exchange(start, end):
    metadata = fetch_json(METADATA)
    column = next(c for c in metadata["columns"] if c["dbColumn"] == "ExchangeNorway")
    direction = column["comment"].lower()
    if "import of electricity to denmark" not in direction:
        raise ValueError("Energinet has changed its exchange-direction metadata")
    url = query_url(start, end)
    records = fetch_json(url)["records"]
    begin_utc = datetime.combine(start, time.min, LOCAL).astimezone(timezone.utc)
    end_utc = datetime.combine(end, time.min, LOCAL).astimezone(timezone.utc)
    expected = int((end_utc - begin_utc).total_seconds() // 300)
    rows = []
    seen = set()
    for record in records:
        timestamp = datetime.fromisoformat(record["Minutes5UTC"]).replace(tzinfo=timezone.utc)
        local_stamp = timestamp.astimezone(LOCAL)
        if not begin_utc <= timestamp < end_utc or record["PriceArea"] != "DK1":
            raise ValueError(f"Unexpected provider period or area at {timestamp}")
        if timestamp in seen:
            raise ValueError(f"Duplicate provider period at {timestamp}")
        if local_stamp.replace(tzinfo=None) != datetime.fromisoformat(record["Minutes5DK"]):
            raise ValueError(f"Provider UTC and Copenhagen timestamp differ at {timestamp}")
        seen.add(timestamp)
        if record["ExchangeNorway"] is not None:
            rows.append({"interval_start_utc": timestamp.isoformat().replace("+00:00", "Z"),
                         "interval_start_local": local_stamp.isoformat(),
                         "net_export_no2_to_dk1_mw": record["ExchangeNorway"]})
    rows.sort(key=lambda row: row["interval_start_utc"])
    if not rows:
        raise ValueError("Energinet supplied no observations for this period")
    return rows, expected, url


def export(start, end, output):
    rows, expected, api_url = read_exchange(start, end)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "system-skagerrak.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    values = [row["net_export_no2_to_dk1_mw"] for row in rows]
    summary = {
        "start_local_inclusive": str(start), "end_local_exclusive": str(end),
        "timezone": "Europe/Copenhagen", "interconnector": "Skagerrak", "from": "NO2", "to": "DK1",
        "interval_minutes": 5, "rows": len(rows), "intervals_expected": expected,
        "intervals_missing": expected - len(rows), "last": rows[-1],
        "min_mw": min(values), "max_mw": max(values), "mean_observed_mw": round(sum(values) / len(values), 3),
        "net_energy_estimate_mwh": round(sum(values) / len(values) * expected / 12, 3) if expected - len(values) <= 12 else None,
        "source": "Energinet, Electricity Production and Exchange 5 min Realtime",
        "attribution": "Source: Energinet (www.energidataservice.dk). Calculated summary, original 5-minute MW values selected for DK1.",
        "source_url": "https://www.energidataservice.dk/tso-electricity/ElectricityProdex5MinRealtime",
        "metadata_url": METADATA, "query_url": api_url,
        "terms_url": "https://www.energidataservice.dk/terms-and-conditions",
        "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "sign": "Positive values are imports to Denmark from Norway. Negative values are imports to Norway.",
        "measurement": "Energinet's upscaled operational SCADA readings in MW at five-minute resolution. Values can contain uncorrected errors.",
        "derivation": "Energy estimate sums the five-minute readings multiplied by 5/60 hours. Up to twelve missing readings (one hour) are filled with the observed mean and counted in intervals_missing; a larger gap leaves it empty. It was earlier provided only when all expected intervals had readings. The mean is over observed intervals.",
    }
    (output / "system-skagerrak.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(rows), "missing": expected - len(rows), "last": rows[-1]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 28),
                        help="Local date, inclusive")
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 5),
                        help="Local date, exclusive")
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    if not timedelta(0) < args.end - args.start <= timedelta(days=90):
        parser.error("Choose a period of one to ninety local calendar days")
    export(args.start, args.end, args.output_dir)
