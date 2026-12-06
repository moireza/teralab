"""Build a complete-day, licensed NO2 day-ahead price archive using only the standard library."""

import argparse
import csv
import gzip
import json
import math
import shutil
from time import sleep
from urllib.error import HTTPError, URLError
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
START = date(2015, 1, 1)
STANDARD_CHANGE = date(2025, 10, 1)
SOURCE = "Bundesnetzagentur | SMARD.de, accessed through Fraunhofer ISE Energy-Charts"
ENDPOINT = "https://api.energy-charts.info/price"
CURRENT_ENDPOINT = "https://api.energy-charts.info/v2/price"


def stamp(epoch):
    return datetime.fromtimestamp(epoch, tz=UTC).isoformat().replace("+00:00", "Z")


def load_range(first, last, cache):
    query = "?" + urlencode({"bzn": "NO2", "start": first.isoformat(), "end": last.isoformat()})
    url = CURRENT_ENDPOINT + query
    key = cache / f"no2_{first}_{last}.json"
    if key.exists():
        raw = key.read_bytes()
    else:
        request = Request(url, headers={"User-Agent": "Kraftobservatoriet-OpenResearch/1.0"})
        for attempt in range(3):
            try:
                with urlopen(request, timeout=75) as reply:
                    raw = reply.read()
                break
            except (HTTPError, URLError, TimeoutError) as error:
                if attempt == 2 or isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504):
                    raise
                delay = error.headers.get("Retry-After", "") if isinstance(error, HTTPError) else ""
                if delay.isdecimal() and int(delay) > 30:
                    raise
                sleep(max(3 * (attempt + 1), int(delay) if delay.isdecimal() else 0))
    obj = json.loads(raw)
    if obj.get("schema_version") == "2.0":
        if obj.get("bidding_zone") != "NO2":
            raise ValueError(f"Unexpected bidding zone at {url}")
        usage = obj.get("license", "")
        timestamps = [int(datetime.fromisoformat(row["timestamp"]).timestamp()) for row in obj["data"]]
        prices = [row["values"].get("day_ahead_price") for row in obj["data"]]
    else:
        # The original historical release used v1. Cached snapshots retain their original attribution.
        url = ENDPOINT + query
        usage = obj.get("license_info", "")
        timestamps, prices = obj["unix_seconds"], obj["price"]
    if "CC BY 4.0" not in usage or "Bundesnetzagentur | SMARD.de" not in usage:
        raise ValueError(f"Review changed NO2 rights at {url}")
    if obj.get("unit", "").replace(" ", "") != "EUR/MWh":
        raise ValueError(f"Unexpected price unit at {url}")
    if len(timestamps) != len(prices) or len(set(timestamps)) != len(timestamps):
        raise ValueError("Duplicate or unmatched source intervals.")
    digest = sha256(json.dumps([timestamps, prices], separators=(",", ":")).encode()).hexdigest()
    rows = dict(zip(timestamps, prices, strict=True))
    cache.mkdir(exist_ok=True, parents=True)
    if not key.exists():
        key.write_bytes(raw)
    return rows, {
        "zone": "NO2",
        "url": url,
        "start": str(first),
        "end": str(last),
        "sha256": digest,
        "hashScope": "Canonical JSON array of source timestamps and source prices",
        "license": usage,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=START)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--cache", type=Path, default=Path("cache/spot"))
    parser.add_argument("--previous", type=Path, help="Retain older released intervals and fetch only the recent overlap plus new days")
    parser.add_argument("--out", type=Path, default=Path("dist/data"))
    args = parser.parse_args()
    if args.start > args.end:
        raise ValueError("Start must precede end.")
    first_fetch = args.start
    source_rows = {}
    requests = []
    if args.previous and (args.previous / "spot.json").is_file():
        previous = json.loads((args.previous / "spot.json").read_text())
        prior_end = date.fromisoformat(previous["end"])
        if str(args.start) != previous["requestedStart"] or args.end < prior_end:
            raise ValueError("Refresh must preserve the earlier archive and its start date")
        first_fetch = max(args.start, prior_end - timedelta(days=6))
        threshold = int(datetime.combine(first_fetch, time.min, OSLO).timestamp())
        with (args.previous / "spot-intervals.csv").open(newline="") as handle:
            for row in csv.DictReader(handle):
                ts = int(datetime.fromisoformat(row["delivery_start_utc"]).timestamp())
                if ts >= threshold:
                    continue
                if row["bidding_zone"] != "NO2" or ts in source_rows:
                    raise ValueError("Invalid retained NO2 archive")
                source_rows[ts] = float(row["eur_mwh"])
        for req in previous["requests"]:
            used_from = req.get("usedFrom", req["start"])
            used_end = min(req.get("usedThrough", req["end"]), str(first_fetch - timedelta(days=1)))
            if used_from <= used_end:
                requests.append({**req, "usedFrom": used_from, "usedThrough": used_end})
    ranges = []
    if first_fetch <= date(2021, 12, 31):
        ranges.append((first_fetch, min(args.end, date(2021, 12, 31))))
    for year in range(max(2022, first_fetch.year), args.end.year + 1):
        ranges.append((max(first_fetch, date(year, 1, 1)), min(args.end, date(year, 12, 31))))
    for start, end in ranges:
        data, info = load_range(start, end, args.cache)
        if not source_rows.keys().isdisjoint(data):
            raise ValueError("Source ranges overlap.")
        source_rows.update(data)
        requests.append(info)
    args.out.mkdir(exist_ok=True, parents=True)
    daily = []
    recent = {}
    missing = []
    n_hours = 0
    intervals = 0
    resolutions = {900: 0, 3600: 0}
    output_file = args.out / "spot-intervals.csv"
    with (
        output_file.open("w", newline="") as out_intervals,
        (args.out / "spot-daily.csv").open("w", newline="") as out_daily,
    ):
        detail = csv.writer(out_intervals)
        detail.writerow(["delivery_start_utc", "delivery_end_utc", "bidding_zone", "eur_mwh"])
        totals = csv.writer(out_daily)
        totals.writerow(
            [
                "delivery_date_oslo",
                "bidding_zone",
                "duration_hours",
                "mean_eur_mwh",
                "min_eur_mwh",
                "max_eur_mwh",
            ]
        )
        day = args.start
        while day <= args.end:
            start = int(datetime.combine(day, time.min, tzinfo=OSLO).timestamp())
            stop = int(datetime.combine(day + timedelta(days=1), time.min, tzinfo=OSLO).timestamp())
            step = 900 if day >= STANDARD_CHANGE else 3600
            native = list(range(start, stop, step))
            vals = [source_rows.get(t) for t in native]
            unexpected = any(
                t in source_rows for t in range(start, stop, 900) if t not in range(start, stop, step)
            )
            if unexpected or any(v is None or not math.isfinite(v) for v in vals):
                missing.append(str(day))
                day += timedelta(days=1)
                continue
            mean = round(math.fsum(vals) / len(vals), 5)
            datestr = str(day)
            record = [datestr, mean, min(vals), max(vals)]
            daily.append(record)
            totals.writerow([datestr, "NO2", (stop - start) // 3600, *record[1:]])
            store_recent = day >= args.end - timedelta(days=7)
            if store_recent:
                recent[datestr] = []
            for t, v in zip(native, vals, strict=True):
                detail.writerow([stamp(t), stamp(t + step), "NO2", v])
                if store_recent:
                    recent[datestr].append([t, v, step])
            n_hours += (stop - start) // 3600
            intervals += len(native)
            resolutions[step] += len(native)
            day += timedelta(days=1)
    if not daily:
        raise ValueError("No complete local delivery days are available.")
    with (
        output_file.open("rb") as inp,
        (args.out / "spot-intervals.csv.gz").open("wb") as fout,
        gzip.GzipFile(filename="spot-intervals.csv", fileobj=fout, mode="wb", mtime=0) as zipped,
    ):
        shutil.copyfileobj(inp, zipped)
    info = {
        "start": daily[0][0],
        "end": daily[-1][0],
        "requestedStart": str(args.start),
        "requestedEnd": str(args.end),
        "unit": "EUR/MWh",
        "timeZone": "Europe/Oslo",
        "source": SOURCE,
        "sourceUrl": "https://www.smard.de/en/datennutzung",
        "apiUrl": ENDPOINT,
        "license": "CC BY 4.0",
        "licenseUrl": "https://creativecommons.org/licenses/by/4.0/",
        "dailyColumns": ["date", "mean", "minimum", "maximum"],
        "intervalColumns": ["startUnixUTC", "price", "durationSeconds"],
        "daily": {"NO2": daily},
        "recent": {"NO2": recent},
        "unavailable": {"NO2": missing},
        "requests": requests,
        "counts": {
            "completeDays": len(daily),
            "nativeIntervals": intervals,
            "deliveryHours": n_hours,
            "hourlyIntervals": resolutions[3600],
            "quarterHourlyIntervals": resolutions[900],
            "recentDays": len(recent),
            "recentIntervals": sum(map(len, recent.values())),
        },
        "method": "Daily mean, minimum and maximum are calculated over a fully observed Oslo delivery day. Hourly source periods run through 30 September 2025 and quarter-hourly periods start on 1 October 2025. Transitions use actual 23- or 25-hour delivery days. Confirmed cleared auction prices are wholesale EUR/MWh before consumer taxes, tariff, retail margin or subsidies.",
        "downloadScope": {
            "spot-daily.csv": "All complete NO2 delivery days",
            "spot-intervals.csv": "All complete NO2 delivery periods, in UTC",
            "spot-intervals.csv.gz": "Gzip-compressed copy of the full interval CSV",
        },
    }
    (args.out / "spot.json").write_text(
        json.dumps(info, separators=(",", ":"), ensure_ascii=False) + "\n"
    )
    print(json.dumps({k: info[k] for k in ["start", "end", "counts", "unavailable"]}, indent=2))


if __name__ == "__main__":
    main()
