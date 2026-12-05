#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reproduce three cited Norwegian operating figures on a completed day."""

import argparse
import csv
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent
API = "https://driftsdata.statnett.no/restapi/"
METHODS = "https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/"
DAY = date(2026, 12, 4)
LOCAL = ZoneInfo("Europe/Oslo")


def read_day(path, day, country=None):
    params = {"From": str(day), "To": str(day + timedelta(days=1))}
    if country:
        params["Country"] = country
    url = API + path + "?" + urlencode(params)
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Norwegian-Market-Research/1.0"})
    with urlopen(request, timeout=30) as response:
        data = json.load(response)
    stamp = int(datetime.combine(day, time.min, LOCAL).timestamp() * 1000)
    if data["StartPointUTC"] != stamp or data["EndPointUTC"] != stamp:
        raise ValueError("The provider did not return the requested Norwegian calendar day")
    if country and data.get("Country", "").upper() != country:
        raise ValueError("The provider did not return the requested physical border")
    return url, data


def export(day, output):
    production_url, balance = read_day("ProductionConsumption/GetData", day)
    flow_url, exchange = read_day("Physicalflow/GetData", day, country="DK")
    if any(len(series) != 1 for series in (
            balance["Production"], balance["Consumption"], exchange["PhysicalFlowNetExchange"])):
        raise ValueError("Unexpected Statnett time resolution")
    start = datetime.combine(day, time.min, LOCAL)
    end = datetime.combine(day + timedelta(days=1), time.min, LOCAL)
    observations = {"period": str(day), "unit": "MWh", "production": balance["Production"][0],
                    "consumption": balance["Consumption"][0],
                    "net_exports_to_denmark": exchange["PhysicalFlowNetExchange"][0]}
    result = dict(observations, provider="Statnett",
                  title="Data from the power system. Production and consumption. Imports and exports.",
                  local_timezone="Europe/Oslo",
                  interval_start_utc=start.astimezone(timezone.utc).isoformat(),
                  interval_end_utc=end.astimezone(timezone.utc).isoformat(),
                  sign="Positive net exports to Denmark are outward from Norway.",
                  scope="Three cited facts for one completed day, from Statnett's provisional operating figures. "
                        "The balance can include estimated generation. Consumption is calculated from production and cross-border flows.",
                  source_url=METHODS, production_url=production_url, exchange_url=flow_url, api_index=API,
                  license=None,
                  rights_scope="The public API index and provider download page do not specify a blanket commercial redistribution license. "
                               "This file cites three facts. It does not relicense Statnett's feed or artwork.")
    output.mkdir(parents=True, exist_ok=True)
    (output / "system-statnett-day.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output / "system-statnett-day.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=observations, lineterminator="\n")
        writer.writeheader()
        writer.writerow(observations)
    print(json.dumps(observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    export(DAY, args.output_dir)
