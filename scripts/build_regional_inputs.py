"""Rebuild the Norwegian five-area hourly, daily and native settlement reference archives."""

# SPDX-License-Identifier: Apache-2.0
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as clock, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

UTC = timezone.utc
OSLO = ZoneInfo("Europe/Oslo")
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
API = "https://api.opendata.esett.com/EXP14/Prices"
TERMS = "https://opendata.esett.com/terms"
LICENSE_PAGE = "https://opendata.esett.com/"
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"
ZONES = {
    "NO1": "10YNO_1________2",
    "NO2": "10YNO_2________T",
    "NO3": "10YNO_3________J",
    "NO4": "10YNO_4________9",
    "NO5": "10Y1001A1001A48H",
}
START = date(2021, 11, 1)
QUARTER_START = date(2023, 5, 22)
REVISION_DAYS = 15
DAILY_HEADER = ["date", "deliveryHours", *ZONES]
AGENT = "Teralab Open Power Research (+https://kraftobservatoriet-no2.moireza.chatgpt.site/)"


def iso(t):
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def stamp():
    return iso(datetime.now(UTC))


def oslo_today():
    return datetime.now(OSLO).date()


def midnight(d):
    return datetime.combine(d, clock.min, OSLO).astimezone(UTC)


def next_month(d):
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def dates(first, stop):
    day = first
    while day < stop:
        yield day
        day += DAY


def physical_hours(d):
    return (midnight(d + DAY) - midnight(d)) // HOUR


def expected_area_rows(first, stop):
    return len(ZONES) * sum(
        physical_hours(d) * (4 if d >= QUARTER_START else 1) for d in dates(first, stop)
    )


def txt(n):
    return format(n, "f")


def csv_bytes(rows):
    s = io.StringIO(newline="")
    csv.writer(s, lineterminator="\n").writerows(rows)
    return s.getvalue().encode()


def gzip_csv(rows):
    out = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as f:
        f.write(csv_bytes(rows))
    return out.getvalue()


def sha(body):
    return hashlib.sha256(body).hexdigest()


def query(first, stop):
    def field(d):
        return midnight(d).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    return (
        API
        + "?"
        + urlencode(
            {"start": field(first), "end": field(stop), "mba": list(ZONES.values())}, doseq=True
        )
    )


def atomic(path, body):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = f.name
        try:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(), 0o644)
        except BaseException:
            os.unlink(tmp)
            raise
    try:
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def fetch(url):
    for attempt in range(5):
        try:
            request = Request(
                url,
                headers={
                    "User-Agent": AGENT,
                    "Accept": "application/json",
                    "Accept-Encoding": "gzip",
                },
            )
            with urlopen(request, timeout=55) as response:
                body = response.read()
                return (
                    gzip.decompress(body)
                    if response.headers.get("Content-Encoding") == "gzip"
                    else body
                )
        except (HTTPError, OSError, TimeoutError) as error:
            if (
                attempt == 4
                or isinstance(error, HTTPError)
                and error.code not in (429, 500, 502, 503, 504)
            ):
                raise
            retry = getattr(error, "headers", {}).get("Retry-After", "")
            time.sleep(min(55, int(retry) if str(retry).isdigit() else 2 * 2**attempt))


def decode_response(body, first, stop):
    rows = json.loads(body, parse_float=Decimal)
    if not isinstance(rows, list):
        raise ValueError("Unexpected eSett response type")
    start_utc, stop_utc = midnight(first), midnight(stop)
    seen = set()
    grouped = defaultdict(dict)
    invalid = Counter()
    for row in rows:
        zone = row["mba"]
        u = datetime.fromisoformat(row["timestampUTC"].replace("Z", "+00:00"))
        if u.tzinfo is None or u.utcoffset() != timedelta(0) or not start_utc <= u < stop_utc:
            raise ValueError(f"Unexpected UTC source timestamp {u}")
        u = u.astimezone(UTC)
        step = 15 if u.astimezone(OSLO).date() >= QUARTER_START else 60
        if u.minute % step or u.second or u.microsecond:
            raise ValueError(f"Off-grid source timestamp {u}")
        key = (zone, u)
        if zone not in ZONES or key in seen:
            raise ValueError(f"Duplicate or unknown area at {zone} {u}")
        seen.add(key)
        fields = ("imblSalesPrice", "imblPurchasePrice", "imblSpotDifferencePrice")
        if any(row.get(k) is None for k in fields):
            invalid["null input"] += 1
            continue
        if row[fields[0]] != row[fields[1]]:
            invalid["sales/purchase mismatch"] += 1
            continue
        price = Decimal(row[fields[0]]) - Decimal(row[fields[2]])
        if not price.is_finite():
            raise ValueError("Non-finite eSett reference")
        grouped[iso(u)][zone] = price
    usable = sum(map(len, grouped.values()))
    expected = expected_area_rows(first, stop)
    meta = {
        "from": str(first),
        "stopExclusive": str(stop),
        "observedAt": stamp(),
        "source": query(first, stop),
        "sourceSha256": sha(body),
        "sourceAreaRows": len(rows),
        "usableAreaRows": usable,
        "expectedAreaRows": expected,
        "allExpected": usable == expected,
        "invalid": dict(invalid),
    }
    return grouped, meta


def fetch_chunk(job):
    first, stop, cache = job
    name = f"{first}_{stop}"
    data_path, meta_path = cache / (name + ".csv.gz"), cache / (name + ".json")
    if data_path.exists() and meta_path.exists() and stop <= oslo_today() - REVISION_DAYS * DAY:
        meta = json.loads(meta_path.read_bytes())
        expected = expected_area_rows(first, stop)
        if (
            meta["usableAreaRows"] == expected
            and meta["sourceAreaRows"] == expected
            and sha(data_path.read_bytes()) == meta["derivedSha256"]
        ):
            meta.update(expectedAreaRows=expected, allExpected=True)
            return data_path, meta
    grouped, meta = decode_response(fetch(query(first, stop)), first, stop)
    packed = gzip_csv(
        [
            ["interval_utc", *ZONES],
            *[
                [t, *[txt(values[z]) if z in values else "" for z in ZONES]]
                for t, values in sorted(grouped.items())
            ],
        ]
    )
    meta["derivedSha256"] = sha(packed)
    atomic(data_path, packed)
    atomic(meta_path, json_bytes(meta))
    print(f'{first} {stop} {meta["usableAreaRows"]}/{meta["expectedAreaRows"]}', flush=True)
    return data_path, meta


def day_prices(day, values):
    """Require every native source interval in all five areas on this Oslo delivery date."""
    start = midnight(day)
    hours = physical_hours(day)
    step = 15 if day >= QUARTER_START else 60
    native_rows, hour_rows = [], []
    missing = Counter()
    for h in range(hours):
        hour = start + h * HOUR
        parts = []
        for m in range(0, 60, step):
            t = iso(hour + timedelta(minutes=m))
            sample = values.get(t, {})
            for z in ZONES:
                if z not in sample:
                    missing[z] += 1
            parts.append(sample)
            if len(sample) == len(ZONES):
                native_rows.append([t, step, *[txt(sample[z]) for z in ZONES]])
        if all(len(part) == len(ZONES) for part in parts):
            hour_rows.append(
                (iso(hour), [sum(part[z] for part in parts) / len(parts) for z in ZONES])
            )
    if missing:
        return None, [], [], dict(missing)
    daily_values = [
        txt((sum(prices[i] for _, prices in hour_rows) / hours).quantize(Decimal(".000001")))
        for i in range(len(ZONES))
    ]
    return [str(day), hours, *daily_values], hour_rows, native_rows, {}


def build(args):
    start, through = args.start, args.through or oslo_today() - DAY
    if start < START or through < start or through >= oslo_today():
        raise ValueError("Choose finished Oslo delivery dates on or after 1 November 2021")
    cache, out = args.cache, args.out
    cache.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    windows = []
    d = start
    while d <= through:
        stop = min(next_month(d), through + DAY)
        windows.append((d, stop, cache))
        d = stop
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        chunks = list(pool.map(fetch_chunk, windows))
    hourly, daily = [["hour_utc", *ZONES]], [DAILY_HEADER]
    native, sources, missing = [], [], []
    counts = Counter()
    for path, meta in chunks:
        sources.append(meta)
        with gzip.open(path, "rt") as f:
            vals = {
                r["interval_utc"]: {z: Decimal(r[z]) for z in ZONES if r[z]}
                for r in csv.DictReader(f)
            }
        for day in dates(
            date.fromisoformat(meta["from"]), date.fromisoformat(meta["stopExclusive"])
        ):
            row, hour_rows, native_rows, absent = day_prices(day, vals)
            if absent:
                missing.append({"date": str(day), "absentNativeIntervalsByArea": absent})
                continue
            daily.append(row)
            counts[str(row[1])] += 1
            hourly.extend([[t, *map(txt, prices)] for t, prices in hour_rows])
            native.extend(native_rows)
    if len(daily) < 2:
        raise ValueError("No complete all-zone delivery day available")
    products = {
        "regional-hourly.csv.gz": gzip_csv(hourly),
        "regional-native.csv.gz": gzip_csv([["interval_utc", "durationMinutes", *ZONES], *native]),
        "regional-daily.csv": csv_bytes(daily),
    }
    prior = out / "regional-daily.csv"
    if prior.exists():
        with prior.open() as f:
            prior_dates = {r["date"] for r in csv.DictReader(f)}
        if not prior_dates.issubset({r[0] for r in daily[1:]}):
            raise ValueError(
                "Previously usable all-zone dates disappeared; keep the published archive"
            )
    meta = {
        "dataset": "Norwegian day-ahead settlement reference",
        "source": "eSett Oy Open Data, EXP14 Prices",
        "license": "CC0 1.0 Universal as declared on eSett Open Data",
        "publisherLicenseDeclaration": LICENSE_PAGE,
        "licenseUrl": CC0,
        "terms": TERMS,
        "schema": "https://api.opendata.esett.com/openapi.json",
        "zoneOrder": list(ZONES),
        "unit": "EUR/MWh",
        "timeZone": "Europe/Oslo",
        "createdAt": stamp(),
        "requestedStart": str(start),
        "requestedThrough": str(through),
        "firstCompleteDay": daily[1][0],
        "lastCompleteDay": daily[-1][0],
        "completeDays": len(daily) - 1,
        "physicalHours": len(hourly) - 1,
        "nativeIntervalsPerZone": len(native),
        "hoursPerDayCounts": dict(counts),
        "missingDays": missing,
        "recentMutableDays": REVISION_DAYS,
        "outputs": {n: sha(b) for n, b in products.items()},
        "sources": sources,
        "formula": "Imbalance sales price minus published imbalance-to-day-ahead difference. A source interval requires equal, non-null imbalance sales and purchase prices. Full days require all fields for all five areas.",
        "time": "Derived from post-delivery settlement reports. Source timestamps denote delivery. Historical publication and revision vintages are unavailable.",
    }
    for name, body in products.items():
        atomic(out / name, body)
    atomic(out / "regional-inputs.json", json_bytes(meta))
    print(
        {
            k: meta[k]
            for k in (
                "firstCompleteDay",
                "lastCompleteDay",
                "completeDays",
                "physicalHours",
                "nativeIntervalsPerZone",
                "hoursPerDayCounts",
            )
        },
        flush=True,
    )
    print("excluded days", len(missing), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", type=date.fromisoformat, default=START)
    ap.add_argument("--through", type=date.fromisoformat)
    ap.add_argument("--out", type=Path, default=Path("."))
    ap.add_argument("--cache", type=Path, default=Path(".regional-cache"))
    ap.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    build(ap.parse_args())
