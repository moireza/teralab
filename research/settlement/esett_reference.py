"""Rebuild Norwegian settlement-implied day-ahead references from eSett Open Data."""
import argparse
import csv
import json
from time import sleep
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

AREAS = {
    "NO1": "10YNO_1________2",
    "NO2": "10YNO_2________T",
    "NO3": "10YNO_3________J",
    "NO4": "10YNO_4________9",
    "NO5": "10Y1001A1001A48H",
}
OSLO = ZoneInfo("Europe/Oslo")
OPEN_DATA = "https://api.opendata.esett.com/EXP14/Prices"
TERMS = "https://opendata.esett.com/terms"
EDATA = "https://api.energidataservice.dk/dataset/DayAheadPrices"
QUARTER = timedelta(minutes=15)


def get_json(url):
    request = Request(url, headers={"User-Agent": "Nordic-Power-Research/1.0", "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=45) as response:
                return json.load(response, parse_float=Decimal)
        except HTTPError as exc:
            if exc.code not in (429, 502, 503, 504) or attempt == 3:
                raise
            retry_after = exc.headers.get("Retry-After", "")
            delay = int(retry_after) if retry_after.isdecimal() else 15 * (attempt + 1)
            sleep(delay)


def utc_string(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def get_rows(first, stop):
    """Half-open range of Oslo delivery dates. Require exactly one real row per area per quarter."""
    start = datetime.combine(first, time(), OSLO).astimezone(timezone.utc)
    end = datetime.combine(stop, time(), OSLO).astimezone(timezone.utc)
    if end <= start:
        raise ValueError("The stop date must be later than the start date")
    expected = []
    instant = start
    while instant < end:
        expected.append(utc_string(instant))
        instant += QUARTER
    rows = {area: {} for area in AREAS}
    # A week of five areas stays below typical API response-size limits.
    window_start = start
    while window_start < end:
        window_end = min(window_start + timedelta(days=7), end)
        query = urlencode({
            "start": window_start.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "end": window_end.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "mba": list(AREAS.values()),
        }, doseq=True)
        for raw in get_json(f"{OPEN_DATA}?{query}"):
            area, stamp = raw["mba"], raw["timestampUTC"]
            sales, buys, spread = (raw[k] for k in ("imblSalesPrice", "imblPurchasePrice", "imblSpotDifferencePrice"))
            if area not in rows or stamp in rows[area] or None in (sales, buys, spread) or sales != buys:
                raise ValueError(f"Invalid or incomplete {area} single-price record at {stamp}")
            rows[area][stamp] = (sales, spread, sales - spread)
        window_start = window_end
    expected_set = set(expected)
    for area, series in rows.items():
        if expected_set != series.keys():
            missing = sorted(expected_set - series.keys())
            raise ValueError(f"{area} has incomplete or unexpected coverage. Earliest missing interval {missing[:1]}")
    return expected, rows


def check_no2(first, stop, rows):
    # Energinet time range is in Danish local time for this dataset, identical to Oslo on these dates.
    query = urlencode({"start": first.isoformat(), "end": stop.isoformat(), "filter": json.dumps({"PriceArea": ["NO2"]}), "limit": 0})
    data = get_json(f"{EDATA}?{query}")
    comparison = {row["TimeUTC"] + "Z": row["DayAheadPriceEUR"] for row in data["records"]}
    if comparison.keys() != rows["NO2"].keys():
        raise ValueError("NO2 validation source does not cover identical intervals")
    deviations = [abs(value - rows["NO2"][stamp][2]) for stamp, value in comparison.items()]
    maximum = max(deviations)
    if maximum > Decimal("0.011"):
        raise ValueError(f"NO2 differs by {maximum} EUR/MWh from Energinet")
    return {"zone": "NO2", "provider": "Energinet", "source": "https://www.energidataservice.dk/tso-electricity/DayAheadPrices", "compared_quarters": len(deviations), "max_absolute_difference_eur_mwh": float(maximum)}


def write_outputs(first, stop, dest):
    stamps, rows = get_rows(first, stop)
    crosscheck = check_no2(first, stop, rows)
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / "esett-reference.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["start_utc", "area", "imbalance_eur_mwh", "imbalance_minus_spot_eur_mwh", "day_ahead_reference_eur_mwh"])
        for stamp in stamps:
            for area in AREAS:
                writer.writerow([stamp,area,*[f"{v:.2f}" for v in rows[area][stamp]]])
    daily = defaultdict(lambda: defaultdict(list))
    for stamp in stamps:
        day = datetime.fromisoformat(stamp).astimezone(OSLO).date().isoformat()
        for area in AREAS:
            daily[day][area].append(rows[area][stamp][2])
    result = {
        "source": "eSett Open Data, Nordic Imbalance Settlement",
        "license": "CC0 1.0",
        "license_source": "https://opendata.esett.com/",
        "terms": TERMS,
        "source_url": "https://opendata.esett.com/prices_single",
        "field_definition": "Published imbalance sales price less published imbalance-to-spot difference",
        "currency_unit": "EUR/MWh", "interval_minutes": 15, "delivery_timezone": "Europe/Oslo",
        "delivery_start": first.isoformat(), "delivery_end": (stop-timedelta(days=1)).isoformat(),
        "zone_count": len(AREAS), "source_rows": sum(map(len,rows.values())),
        "retrieved_utc": utc_string(datetime.now(timezone.utc)), "validation": crosscheck,
        "utc": stamps,
        "zones": {area:[float(rows[area][stamp][2]) for stamp in stamps] for area in AREAS},
        "daily": [{"date":day,"quarters":len(zones["NO1"]),"mean_eur_mwh":{area: round(float(sum(values)/len(values)),4) for area,values in zones.items()}} for day,zones in daily.items()]
    }
    (dest / "esett-reference.json").write_text(json.dumps(result,separators=(",",":"),allow_nan=False)+"\n",encoding="utf-8")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--start", type=date.fromisoformat, required=True, help="First Oslo delivery date")
    cli.add_argument("--stop", type=date.fromisoformat, required=True, help="Exclusive Oslo delivery date")
    cli.add_argument("--out", type=Path, default=Path("."))
    args = cli.parse_args()
    data = write_outputs(args.start, args.stop, args.out)
    print(data["source_rows"], "observations", data["validation"])
