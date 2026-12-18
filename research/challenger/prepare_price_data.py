"""Download reproducible public NO2 spot-auction prices and archived weather forecasts."""

import argparse
import concurrent.futures
import gzip
import json
import os
import time
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

WEATHER_VARS = ["temperature_2m", "wind_speed_10m", "precipitation"]
SITES = {"Kristiansand": (58.15, 7.99), "Tonstad": (58.66, 6.72)}
PRICE_CREDIT = "Bundesnetzagentur | SMARD.de"
ZONE = "Europe/Oslo"


def get_json(url):
    for attempt in range(4):
        try:
            with urlopen(
                Request(url, headers={"User-Agent": "Kraftobservatoriet-OpenResearch/1.0"}), timeout=65
            ) as response:
                return json.load(response)
        except Exception as error:
            if attempt == 3:
                raise
            # A shared cloud address meets the provider's per-minute limit, so HTTP 429 waits the minute out.
            time.sleep(60 if getattr(error, "code", None) == 429 else 2 * (attempt + 1))


def weather(args):
    first, last, base, cache = args
    tags = [x + "_previous_day3" for x in WEATHER_VARS]
    query = {
        "latitude": "58.15,58.66",
        "longitude": "7.99,6.72",
        "hourly": ",".join(tags),
        "models": "icon_eu",
        "start_date": str(first.date()),
        "end_date": str(last.date()),
        "timezone": "GMT",
        "timeformat": "unixtime",
        "wind_speed_unit": "ms",
        "precipitation_unit": "mm",
    }
    path = cache / f"weather_{first.date()}_{last.date()}.json.gz"
    if not path.exists():
        raw = get_json(base + "?" + urlencode(query))
        with gzip.open(path, "wt") as output:
            json.dump(raw, output)
    with gzip.open(path, "rt") as src:
        raw = json.load(src)
    if not isinstance(raw, list) or len(raw) != len(SITES):
        raise ValueError(str(raw)[:350])
    frames = []
    for site, item in zip(SITES, raw, strict=True):
        h = item["hourly"]
        f = pd.DataFrame(
            {site + "_" + v: h[tag] for v, tag in zip(WEATHER_VARS, tags, strict=True)},
            index=pd.to_datetime(h["time"], unit="s", utc=True),
        )
        frames.append(f)
    return pd.concat(frames, axis=1)


def weather_or_blank(args, target):
    """(forecast weather, True). When the provider still gives none after the retries in get_json, blank columns and
    False, so the forecast is issued from prices and the calendar. Weather lowers the error by about a tenth, but a
    forecast without it is better than none."""
    try:
        found = weather(args)
        # A blank reply is an outage too. The issuers accept at most a tenth of missing weather on the delivery day.
        day = pd.date_range(target, pd.Timestamp(target) + pd.DateOffset(days=1), freq="h", inclusive="left", tz=ZONE)
        if found.reindex(day.tz_convert("UTC")).notna().mean().min() >= 0.9:
            return found, True
        raise ValueError("too few values for the delivery day")
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        print(f"Forecast weather is unavailable ({type(error).__name__} {error})")
    hours = pd.date_range(args[0], args[1] + pd.Timedelta(days=1), freq="h", inclusive="left", tz="UTC")
    return pd.DataFrame(np.nan, index=hours, columns=[f"{s}_{v}" for s in SITES for v in WEATHER_VARS]), False


def recent_inputs(first, target, base, cache, archive_end):
    """Hourly NO2 prices from the archive end through the day before target, and forecast weather through target.

    The models are re-estimated at every issue, so the days after the frozen file are read here: from the published
    NO2 archive, which the publisher refreshes first, else from Energy-Charts or SMARD (research/no2_prices.py).
    Returns (frame, has_weather, price source).
    """
    import sys
    sys.path.append(str(Path(__file__).resolve().parents[1]))
    from no2_prices import instants, report

    start, last = min(first, archive_end), target - pd.Timedelta(days=1).to_pytimedelta()
    want = pd.DatetimeIndex(list(instants(start, last)))
    archive = Path(__file__).resolve().parents[2] / "dist/data/spot-intervals.csv.gz"
    native = None
    if archive.is_file():
        rows = pd.read_csv(archive, usecols=["delivery_start_utc", "eur_mwh"])
        native = rows.set_index(pd.to_datetime(rows.pop("delivery_start_utc"), utc=True))["eur_mwh"].reindex(want)
        found = {"provider": "TeraLab NO2 archive", "license": "CC BY 4.0 from Bundesnetzagentur | SMARD.de"}
        url = "/data/spot-intervals.csv.gz"
    if native is None or native.isna().any():
        found, url, raw = report(start, last)
        native = pd.Series([r["values"]["day_ahead_price"] for r in found["data"]],
                           index=pd.to_datetime([r["timestamp"] for r in found["data"]], utc=True), dtype=float)
        if native.index.has_duplicates:
            raise ValueError("Duplicate auction interval")
    price = native.resample("h").mean().rename("price")
    # ponytail: the request grows by a day each day; cut the frozen file forward when it reaches a few months.
    wx, has_weather = weather_or_blank((pd.Timestamp(start) - pd.Timedelta(days=1), pd.Timestamp(target), base, cache), target)
    source = {"provider": found["provider"], "url": url, "license": found["license"], "sourceGeneratedAt": found.get("generated_at"),
              "firstDelivery": start.isoformat(), "lastDeliveryDate": (target - pd.Timedelta(days=1).to_pytimedelta()).isoformat()}
    return pd.concat([price, wx], axis=1), has_weather, source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=Path("cache"))
    parser.add_argument("--out", type=Path, default=Path("delivery_inputs.csv.gz"))
    parser.add_argument("--price-end", default="2026-12-06")
    parser.add_argument("--weather-end", default="2026-12-07")
    parser.add_argument(
        "--weather-base",
        default=os.environ.get(
            "WEATHER_API_BASE", "https://previous-runs-api.open-meteo.com/v1/forecast"
        ),
    )
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    price_frames = []
    for year in range(2024, int(args.price_end[:4]) + 1):
        end = min(args.price_end, f"{year}-12-31")
        start = f"{year}-01-01"
        path = args.cache / f"spot_{start}_{end}.json"
        if not path.exists():
            url = "https://api.energy-charts.info/price?" + urlencode(
                {"bzn": "NO2", "start": start, "end": end}
            )
            path.write_text(json.dumps(get_json(url)))
        j = json.loads(path.read_text())
        if not ("CC BY 4.0" in j["license_info"] and PRICE_CREDIT in j["license_info"]):
            raise ValueError("Unexpected data-use terms, check before redistribution.")
        stamps = pd.to_datetime(j["unix_seconds"], unit="s", utc=True)
        p = pd.Series(j["price"], index=stamps, name="price", dtype=float)
        # Before October 2025 the source records hourly prices, then quarter-hours.
        expected = pd.DatetimeIndex(
            [
                t
                for t in pd.date_range(
                    pd.Timestamp(start, tz=ZONE),
                    pd.Timestamp(end, tz=ZONE) + pd.DateOffset(days=1),
                    freq="15min",
                    inclusive="left",
                ).tz_convert("UTC")
                if t >= pd.Timestamp("2025-10-01", tz=ZONE) or t.minute == 0
            ]
        )
        p = p.reindex(expected)
        hourly = p.resample("h").mean()
        counts = p.resample("h").count()
        hourly[counts != np.where(hourly.index >= pd.Timestamp("2025-10-01", tz=ZONE), 4, 1)] = np.nan
        price_frames.append(hourly)
    price = pd.concat(price_frames)
    limit = pd.Timestamp(args.weather_end) + pd.Timedelta(days=1)
    starts = pd.date_range("2024-01-01", limit, freq="QS")
    jobs = [
        (a, min(a + pd.DateOffset(months=3) - pd.Timedelta(days=1), limit), args.weather_base, args.cache)
        for a in starts
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        weather_frames = list(pool.map(weather, jobs))
    output = pd.concat([price, pd.concat(weather_frames)], axis=1).sort_index()
    output.index.name = "hour_utc"
    output = output.loc[
        (output.index >= pd.Timestamp("2024-01-01", tz=ZONE))
        & (output.index < pd.Timestamp(args.weather_end, tz=ZONE) + pd.DateOffset(days=1))
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(args.out, compression={"method": "gzip", "mtime": 0}, float_format="%.6f")
    print(str(args.out), len(output), "UTC hours. Nonmissing counts:", output.count().to_dict())


if __name__ == "__main__":
    main()
