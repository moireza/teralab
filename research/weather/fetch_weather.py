"""Fetch point forecasts and observation-only station measurements for an open weather audit."""
import argparse
import csv
import datetime as dt
import gzip
import io
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

LOCATIONS = {
    "NO1": ("Oslo / Gardermoen", "01384", 60.2, 11.0833),
    "NO2": ("Kristiansand / Kjevik", "01452", 58.2, 8.0833),
    "NO3": ("Trondheim / Værnes", "01271", 63.4667, 10.9333),
    "NO4": ("Tromsø / Langnes", "01025", 69.6833, 18.9167),
    "NO5": ("Bergen / Flesland", "01311", 60.2833, 5.2333),
}
FIELDS = {"temperature": ("temperature_2m", "temp"), "wind": ("wind_speed_10m", "wspd"),
          "rain": ("precipitation", "prcp")}
OBSERVED = {"isd_lite", "metar", "dwd_poi", "ghcnh"}
UA = "Kraftobservatoriet/1.0 (+https://kraftobservatoriet-no2.moireza.chatgpt.site/)"
ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".weather-cache"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"


def download(url, cache=None, max_age_seconds=None):
    if cache and cache.exists() and (max_age_seconds is None or time.time()-cache.stat().st_mtime <= max_age_seconds):
        return cache.read_bytes()
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": UA}), timeout=75) as response:
                body = response.read()
            if cache:
                cache.parent.mkdir(exist_ok=True)
                cache.write_bytes(body)
            return body
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            delay = int(exc.headers.get("Retry-After", "8"))
            time.sleep(min(delay, 60))


def get_observations(zone, year):
    station = LOCATIONS[zone][1]
    url = f"https://data.meteostat.net/hourly/{year}/{station}.csv.gz"
    active_year = dt.datetime.now(dt.timezone.utc).year
    body = download(url, CACHE / f"{station}-{year}.csv.gz",
                    max_age_seconds=12 * 3600 if year >= active_year - 1 else None)
    source = csv.DictReader(io.StringIO(gzip.decompress(body).decode("utf-8-sig")))
    result = {}
    for line in source:
        if int(line["hour"]) != 12:
            continue
        day = dt.date(int(line["year"]), int(line["month"]), int(line["day"])).isoformat()
        result[day] = row = {}
        for key, (_, variable) in FIELDS.items():
            tag = line.get(f"{variable}_source", "")
            tags = set(tag.split())
            value = line.get(variable, "")
            if value != "" and tags and tags <= OBSERVED:
                measured = float(value)
                if key == "wind":
                    measured /= 3.6
                row[f"{key}_observed"] = round(measured, 6)
                row[f"{key}_source"] = tag
    return zone, year, result


def get_archived_forecasts(zone, start, end, commercial_key=None):
    _, _, lat, lon = LOCATIONS[zone]
    codes = [var + "_previous_day1" for var, _ in FIELDS.values()]
    params = {"latitude": lat, "longitude": lon, "models": "metno_nordic", "timezone": "GMT",
              "start_date": start, "end_date": end, "wind_speed_unit": "ms", "hourly": ",".join(codes)}
    base = "https://previous-runs-api.open-meteo.com/v1/forecast"
    if commercial_key:
        base = "https://customer-previous-runs-api.open-meteo.com/v1/forecast"
        params["apikey"] = commercial_key
    raw = download(base + "?" + urlencode(params), CACHE / f"forecast-{zone}-{start}-{end}.json")
    data = json.loads(raw)
    if data.get("error"):
        raise ValueError(data.get("reason", "Archive download failed"))
    values = data["hourly"]
    rows = {}
    for index, stamp in enumerate(values["time"]):
        if not stamp.endswith("T12:00"):
            continue
        rows[stamp[:10]] = {
            key + "_raw": values[code][index] for key, code in zip(FIELDS, codes)
            if values[code][index] is not None}
    return zone, rows


def get_rain_reference(zone, start, end, commercial_key=None):
    _, _, lat, lon = LOCATIONS[zone]
    params = {"latitude": lat, "longitude": lon, "models": "era5", "timezone": "GMT",
              "start_date": start, "end_date": end, "hourly": "precipitation"}
    base = "https://archive-api.open-meteo.com/v1/archive"
    if commercial_key:
        base = "https://customer-archive-api.open-meteo.com/v1/archive"
        params["apikey"] = commercial_key
    raw = download(base + "?" + urlencode(params), CACHE / f"era5-{zone}-{start}-{end}.json")
    source = json.loads(raw)["hourly"]
    return zone, {stamp[:10]: value for stamp, value in zip(source["time"], source["precipitation"])
                  if stamp.endswith("T12:00") and value is not None}


def get_official(zone, now):
    name, _, lat, lon = LOCATIONS[zone]
    url = "https://api.met.no/weatherapi/locationforecast/2.0/compact?" + urlencode({"lat": lat, "lon": lon})
    data = json.loads(download(url))
    source = data["properties"]
    updated = dt.datetime.fromisoformat(source["meta"]["updated_at"].replace("Z", "+00:00"))
    if updated > now or now - updated > dt.timedelta(days=1):
        raise ValueError(f"Unexpected MET update time for {name}: {updated}")
    items = {row["time"][:13]: row["data"] for row in source["timeseries"]}
    horizon = []
    for offset in range(1, 8):
        date = (now.date() + dt.timedelta(days=offset)).isoformat()
        point = items.get(date + "T12")
        if not point:
            continue
        details = point["instant"]["details"]
        rain = []
        for hour in ("00", "06", "12", "18"):
            block = items.get(date + "T" + hour, {}).get("next_6_hours", {}).get("details", {})
            if block.get("precipitation_amount") is not None:
                rain.append(block["precipitation_amount"])
        horizon.append({"date": date, "temperature_c": details["air_temperature"],
                        "wind_ms": details["wind_speed"],
                        "precipitation_24h_mm": round(sum(rain), 2) if len(rain) == 4 else None})
    if len(horizon) < 4:
        raise ValueError(f"Incomplete MET forecast for {name}")
    return zone, {"issued_at": source["meta"]["updated_at"], "source": url, "daily": horizon}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--through", help="Final archived valid day, defaults to tomorrow UTC")
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.through) if args.through else now.date() + dt.timedelta(days=1)
    directory = args.output_dir
    directory.mkdir(parents=True, exist_ok=True)
    fields = ["date", "zone"] + [key + suffix for key in FIELDS
                                 for suffix in ("_raw", "_observed", "_source")] + ["rain_gauge", "rain_gauge_source"]
    table = {(zone, (start + dt.timedelta(days=i)).isoformat()): {}
             for zone in LOCATIONS for i in range((end - start).days + 1)}
    key = os.environ.get("OPEN_METEO_API_KEY")
    years = list(range(start.year, end.year + 1))
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(get_observations, zone, year) for year in years for zone in LOCATIONS]
        for job in jobs:
            zone, _, rows = job.result()
            for day, values in rows.items():
                if (zone, day) in table and day < now.date().isoformat():
                    table[zone, day].update(values)
    for year in years:
        first = max(start, dt.date(year, 1, 1)).isoformat()
        last = min(end, dt.date(year, 12, 31)).isoformat()
        # Limit concurrent upstream requests and keep each original response separately.
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(get_archived_forecasts, zone, first, last, key) for zone in LOCATIONS]
            for job in jobs:
                zone, rows = job.result()
                for day, values in rows.items():
                    if (zone, day) in table and dt.date.fromisoformat(day) <= now.date() + dt.timedelta(days=1):
                        table[zone, day].update(values)
        reference_end = min(dt.date.fromisoformat(last), now.date() - dt.timedelta(days=1)).isoformat()
        if first <= reference_end:
            with ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(get_rain_reference, zone, first, reference_end, key) for zone in LOCATIONS]
                for job in jobs:
                    zone, rows = job.result()
                    for (zid, day), values in table.items():
                        if zid != zone or not first <= day <= last:
                            continue
                        values["rain_gauge"] = values.pop("rain_observed", None)
                        values["rain_gauge_source"] = values.pop("rain_source", "")
                        if day in rows:
                            values["rain_observed"] = rows[day]
                            values["rain_source"] = "copernicus_era5_reanalysis"
    with (directory / "weather-inputs.csv").open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for (zone, day), values in sorted(table.items(), key=lambda t: (t[0][1], t[0][0])):
            writer.writerow({"date": day, "zone": zone, **values})
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(get_official, zone, now) for zone in LOCATIONS]
        issued = dict(job.result() for job in jobs)
    completed = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    stamp = completed.isoformat().replace("+00:00", "Z")
    (directory / "met-forecast-snapshot.json").write_text(
        json.dumps({"retrieved_at": stamp, "capture_started_at": now.isoformat().replace("+00:00","Z"),
                    "license": LICENSE, "locations": issued},
                   ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Saved {len(table)} station-days and {len(issued)} issued point forecasts, {stamp}")


if __name__ == "__main__":
    main()
