"""Refresh public market fundamentals independently and preserve last-good snapshots."""

# SPDX-License-Identifier: Apache-2.0
import argparse
import csv
import fcntl
import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
UTC = timezone.utc
DAY = timedelta(days=1)
ZONES = tuple("NO" + str(i) for i in range(1, 6))
NVE = "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/"
ELHUB = "https://api.elhub.no/energy-data/v0/price-areas"
UA = "Kraftobservatoriet/1.0 (+https://teralab.no/)"
SOURCE = {
    "reservoir": (
        "NVE reservoir inventory",
        NVE + "HentOffentligDataSisteUke",
        "Weekly",
        "nve-current.json",
    ),
    "metering": ("Elhub generation and end-use demand", ELHUB, "Daily", "elhub-current.json"),
    "met": (
        "MET Norway point forecasts",
        "https://api.met.no/weatherapi/locationforecast/2.0/documentation",
        "Several issues per day",
        "met-forecast-snapshot.json",
    ),
    "spot": (
        "NO2 day-ahead auction archive",
        "https://api.energy-charts.info/",
        "Day-ahead auction",
        "spot.json",
    ),
    "settlement": (
        "eSett settlement-implied area references",
        "https://opendata.esett.com/prices_single",
        "Daily, subject to settlement revisions",
        "esett-reference.json",
    ),
    "skagerrak": (
        "Energinet physical Skagerrak flow",
        "https://www.energidataservice.dk/tso-electricity/ElectricityProdex5MinRealtime",
        "Five-minute samples through the last complete day",
        "system-skagerrak.json",
    ),
    "statnett": (
        "Statnett national operating figures",
        "https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/",
        "Daily",
        "system-statnett-day.json",
    ),
    "market": (
        "Norwegian and Nordic market release",
        "https://elhub.no/data-og-innsikt/datakatalog",
        "Daily metering, weekly NVE and monthly Eurostat",
        "market.json",
    ),
}


def stamp(moment=None):
    return (
        (moment or datetime.now(UTC))
        .astimezone(UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def read(path):
    return json.loads(path.read_bytes())


def put(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def atomic_json(path, data):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        candidate = Path(tmp) / path.name
        put(candidate, data)
        os.replace(candidate, path)


def digest(path):
    with path.open("rb") as source:
        return hashlib.sha256(source.read()).hexdigest()


def source_json(url):
    for attempt in range(3):
        try:
            with urlopen(
                Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=35
            ) as rs:
                return json.load(rs)
        except (OSError, TimeoutError) as error:
            if (
                attempt == 2
                or isinstance(error, HTTPError)
                and error.code not in (408, 429, 500, 502, 503, 504)
            ):
                raise
            time.sleep(attempt + 1)


def standard_error(error):
    if isinstance(error, HTTPError):
        return f"Provider returned HTTP {error.code}"
    # The launched public-data commands do not use secrets. Strip all URLs anyway.
    message = re.sub(r"https?://\S+", "[provider endpoint]", str(error)).replace("\n", " ")
    return (type(error).__name__ + ": " + message)[:260]


@dataclass
class Product:
    files: list
    period: str
    detail: dict = field(default_factory=dict)
    partial: bool = False
    waiting: bool = False


class Snapshot:
    def __init__(self, repo, data, cache):
        self.repo, self.data, self.cache = repo, data, cache
        self.now = datetime.now(UTC)
        self.local = self.now.astimezone(OSLO)
        self.today = self.local.date()

    def command(self, path, *args):
        result = subprocess.run(
            [sys.executable, str(self.repo / path), *map(str, args)],
            cwd=self.repo,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
            timeout=420,
        )
        if result.returncode:
            lines = (result.stderr or result.stdout).strip().splitlines()
            raise ValueError(lines[-1] if lines else f"Source fetch returned {result.returncode}")

    def helper(self, relative):
        source = self.repo / relative
        spec = importlib.util.spec_from_file_location(source.stem, source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def reservoir(self, stage):
        base, normals = source_json(NVE + "HentOffentligDataSisteUke"), source_json(
            NVE + "HentOffentligDataMinMaxMedian"
        )

        def zone(row):
            return (
                "NO"
                if (row["omrType"], row["omrnr"]) == ("NO", 0)
                else "NO" + str(row["omrnr"]) if row["omrType"] == "EL" else ""
            )

        references = {(zone(r), r["iso_uke"]): r for r in normals}
        areas = {}
        for row in base:
            area = zone(row)
            if area not in ("NO", *ZONES):
                continue
            dt = date.fromisoformat(row["dato_Id"])
            iso = dt.isocalendar()
            if (
                area in areas
                or dt > self.today
                or tuple(iso) != (row["iso_aar"], row["iso_uke"], 7)
            ):
                raise ValueError("Unexpected NVE area, delivery date or ISO week")
            frac, cap, stored = row["fyllingsgrad"], row["kapasitet_TWh"], row["fylling_TWh"]
            if cap <= 0 or stored < 0 or abs(frac * cap - stored) > 0.005:
                raise ValueError("NVE fill, capacity and estimated energy disagree")
            norm = references[area, iso.week]
            areas[area] = {
                "date": str(dt),
                "nextScheduledPublicationLocal": row.get("neste_Publiseringsdato"),
                "isoYear": iso.year,
                "week": iso.week,
                "fillPct": round(frac * 100, 4),
                "changePp": round(row["endring_fyllingsgrad"] * 100, 4),
                "estimatedStoredTwh": round(stored, 4),
                "capacityTwh": round(cap, 4),
                "medianPct": round(norm["medianFyllingsGrad"] * 100, 4),
                "minPct": round(norm["minFyllingsgrad"] * 100, 4),
                "maxPct": round(norm["maxFyllingsgrad"] * 100, 4),
            }
        dates = {v["date"] for v in areas.values()}
        if set(areas) != {"NO", *ZONES} or len(dates) != 1:
            raise ValueError("A common NVE week covering all six areas is required")
        period = dates.pop()
        put(
            stage / "nve-current.json",
            {
                "period": period,
                "areas": areas,
                "source": SOURCE["reservoir"][1],
                "terms": "https://api.nve.no/doc/magasinstatistikk",
                "license": "NLOD",
                "method": "Estimated stored energy is each area's reported filling fraction times current capacity. The national estimate is independently reported by NVE.",
            },
        )
        expected = areas["NO"]["nextScheduledPublicationLocal"]
        due = datetime.fromisoformat(expected).replace(tzinfo=OSLO) if expected else None
        return Product(
            ["nve-current.json"],
            period,
            {"areas": 6, "nextScheduledPublicationLocal": expected, "timeZone": "Europe/Oslo"},
            waiting=bool(due and self.local >= due),
        )

    def metering(self, stage):
        first, stop = self.today - 4 * DAY, self.today

        def grouped(dataset, key, group_key):
            url = (
                ELHUB
                + "?"
                + urlencode({"dataset": dataset, "startDate": str(first), "endDate": str(stop)})
            )
            payload = source_json(url)
            obs = defaultdict(lambda: defaultdict(dict))
            for area in payload["data"]:
                zone = area["id"]
                if zone not in ZONES:
                    continue
                for row in area["attributes"][key]:
                    t = datetime.fromisoformat(row["startTime"]).astimezone(UTC)
                    dt = t.astimezone(OSLO).date()
                    if not first <= dt < stop:
                        continue
                    values = obs[zone, dt][row[group_key]]
                    n = row["quantityKwh"]
                    if (
                        t in values
                        or not isinstance(n, (float, int))
                        or not math.isfinite(n)
                        or n < 0
                    ):
                        raise ValueError("Invalid Elhub interval or quantity")
                    values[t] = n
            result = {}
            for offset in range((stop - first).days):
                dt = first + offset * DAY
                a = datetime.combine(dt, datetime.min.time(), OSLO).astimezone(UTC)
                b = datetime.combine(dt + DAY, datetime.min.time(), OSLO).astimezone(UTC)
                hours = {a + timedelta(hours=i) for i in range(int((b - a).total_seconds() / 3600))}
                for z in ZONES:
                    groups = obs.get((z, dt), {})
                    if groups and all(set(group) == hours for group in groups.values()):
                        result[z, dt] = sum(sum(group.values()) for group in groups.values()) / 1e6
            return url, result

        jobs = (
            ("PRODUCTION_PER_GROUP_MBA_HOUR", "productionPerGroupMbaHour", "productionGroup"),
            ("CONSUMPTION_PER_GROUP_MBA_HOUR", "consumptionPerGroupMbaHour", "consumptionGroup"),
        )
        with ThreadPoolExecutor(2) as pool:
            p, c = [f.result() for f in [pool.submit(grouped, *j) for j in jobs]]
        common = [
            first + i * DAY
            for i in range((stop - first).days)
            if all((z, first + i * DAY) in obj for z in ZONES for obj in (p[1], c[1]))
        ]
        if not common:
            raise ValueError("No complete common Elhub day across both metrics and all five zones")
        dt = max(common)
        areas = {
            z: {"generationGwh": round(p[1][z, dt], 4), "consumptionGwh": round(c[1][z, dt], 4)}
            for z in ZONES
        }
        areas["NO"] = {
            "generationGwh": round(sum(p[1][z, dt] for z in ZONES), 4),
            "consumptionGwh": round(sum(c[1][z, dt] for z in ZONES), 4),
        }
        put(
            stage / "elhub-current.json",
            {
                "period": str(dt),
                "areas": areas,
                "sources": [p[0], c[0]],
                "license": "CC BY 4.0",
                "attribution": "Elhub AS",
                "terms": "https://elhub.no/data-og-innsikt/datakatalog",
                "units": "GWh for the local delivery day. Demand is end-use metering. Grid losses are reported separately.",
            },
        )
        return Product(
            ["elhub-current.json"],
            str(dt),
            {"areas": 5, "requestedThrough": str(stop - DAY)},
            waiting=dt < stop - DAY,
        )

    def met(self, stage):
        fetch = self.helper("research/weather/fetch_weather.py")
        name = "met-forecast-snapshot.json"
        old = read(self.data / name) if (self.data / name).exists() else {"locations": {}}
        locations = dict(old["locations"])
        per_zone = {}
        changed = False
        with ThreadPoolExecutor(3) as pool:
            tasks = {zone: pool.submit(fetch.get_official, zone, self.now) for zone in ZONES}
            for zone, task in tasks.items():
                try:
                    _, new = task.result()
                    prior = locations.get(zone, {})
                    if prior and new["issued_at"] < prior["issued_at"]:
                        raise ValueError("Earlier MET issue than the retained station")
                    if any(
                        not all(math.isfinite(v[k]) for k in ("temperature_c", "wind_ms"))
                        for v in new["daily"]
                    ):
                        raise ValueError("Invalid MET point observation")
                    changed |= new != prior
                    locations[zone] = new
                    per_zone[zone] = {
                        "status": "updated" if new != prior else "unchanged",
                        "providerIssuedAt": new["issued_at"],
                    }
                except Exception as error:
                    per_zone[zone] = {
                        "status": "retained" if zone in locations else "unavailable",
                        "reason": standard_error(error),
                        "providerIssuedAt": locations.get(zone, {}).get("issued_at"),
                    }
        if set(locations) != set(ZONES) or not any(
            s["status"] in ("unchanged", "updated") for s in per_zone.values()
        ):
            raise ValueError("No usable comparable five-station MET outlook")
        if changed:
            put(
                stage / name,
                {
                    "retrieved_at": stamp(),
                    "capture_started_at": stamp(self.now),
                    "license": fetch.LICENSE,
                    "locations": locations,
                },
            )
        period = min(v["issued_at"] for v in locations.values())[:10]
        return Product(
            [name] if changed else [],
            period,
            {
                "stations": per_zone,
                "newestProviderIssue": max(v["issued_at"] for v in locations.values()),
            },
            any(r["status"] in ("unavailable", "retained") for r in per_zone.values()),
        )

    def spot(self, stage):
        end = self.today + (DAY if self.local.hour >= 14 else timedelta(0))
        self.command("research/spot_archive.py", "--end", end, "--previous", self.data, "--out", stage, "--cache", stage/"raw")
        data = read(stage / "spot.json")
        prior = read(self.data / "spot.json") if (self.data / "spot.json").exists() else None
        new = {r[0] for r in data["daily"]["NO2"]}
        if not new or prior and not {r[0] for r in prior["daily"]["NO2"]}.issubset(new):
            raise ValueError("Complete previously published NO2 delivery days are missing")
        files = ["spot-daily.csv", "spot-intervals.csv", "spot-intervals.csv.gz", "spot.json"]
        with gzip.open(stage / files[2], "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != digest(stage / files[1]):
                raise ValueError("Compressed hourly archive does not match the CSV")
        latest = data["end"]
        return Product(
            files,
            latest,
            {
                "throughRequested": str(end),
                "completeDays": len(new),
                "nativeIntervals": data["counts"]["nativeIntervals"],
            },
            waiting=latest < str(end),
        )

    def skagerrak(self, stage):
        self.command(
            "research/system/fetch_interconnector.py",
            "--start",
            self.today - 7 * DAY,
            "--end",
            self.today,
            "--output-dir",
            stage,
        )
        r = read(stage / "system-skagerrak.json")
        # Energinet's realtime feed sometimes lacks a single reading. The fetcher fills up to an
        # hour of gaps and only then gives an energy total, so a longer gap retains the prior week.
        if r["net_energy_estimate_mwh"] is None:
            raise ValueError("Incomplete five-minute Skagerrak measurement week")
        return Product(
            ["system-skagerrak.csv", "system-skagerrak.json"],
            str(self.today - DAY),
            {
                "fiveMinuteIntervals": r["rows"],
                "missingIntervals": r["intervals_missing"],
                "latestIntervalUtc": r["last"]["interval_start_utc"],
            },
        )

    def statnett(self, stage):
        d = self.today - DAY
        fetch = self.helper("research/system/fetch_statnett_day.py")
        for attempt in range(3):
            try:
                fetch.export(d, stage)
                break
            except (HTTPError, URLError, TimeoutError) as error:
                if attempt == 2 or isinstance(error, HTTPError) and error.code not in (429,500,502,503,504):
                    raise
                retry = error.headers.get("Retry-After","") if isinstance(error, HTTPError) else ""
                if retry.isdecimal() and int(retry) > 30:
                    raise
                time.sleep(max(2**(attempt+1), int(retry) if retry.isdecimal() else 0))
        r = read(stage / "system-statnett-day.json")
        if (
            r["period"] != str(d)
            or not all(
                isinstance(r[k], (int, float)) and math.isfinite(r[k])
                for k in ("production", "consumption", "net_exports_to_denmark")
            )
            or min(r["production"], r["consumption"]) <= 0
        ):
            raise ValueError("Invalid Statnett national operating day")
        return Product(
            ["system-statnett-day.csv", "system-statnett-day.json"],
            str(d),
            {"scope": "Three attributed operating facts in MWh"},
        )

    def settlement(self, stage):
        self.command(
            "research/settlement/esett_reference.py",
            "--start",
            self.today - 7 * DAY,
            "--stop",
            self.today,
            "--out",
            stage,
        )
        r = read(stage / "esett-reference.json")
        if r["zone_count"] != 5 or r["source_rows"] != 5 * r["validation"]["compared_quarters"]:
            raise ValueError("Incomplete five-zone eSett interval coverage")
        files = ["esett-reference.csv", "esett-reference.json"]
        old_json, old_csv = self.data / files[1], self.data / files[0]
        if old_json.exists() and old_csv.exists():
            prior = read(old_json)
            prior.pop("retrieved_utc", None)
            compared = {k: v for k, v in r.items() if k != "retrieved_utc"}
            if prior == compared and digest(old_csv) == digest(stage / files[0]):
                files = []
        return Product(
            files,
            r["delivery_end"],
            {
                "areaQuarterHours": r["source_rows"],
                "independentNO2Check": r["validation"]["max_absolute_difference_eur_mwh"],
            },
        )

    def market(self, stage):
        self.command(
            "research/market/build_market.py",
            "--as-of",
            self.today,
            "--out",
            stage,
            "--cache",
            stage / "raw",
            *(["--previous", self.data] if (self.data / "market.json").exists() else []),
        )
        meta = read(stage / "market-provenance.json")
        m = read(stage / "market.json")
        if set(m["areas"]) != {"NO", *ZONES} or not m["downloads"]:
            raise ValueError("Incomplete market area coverage")
        for item in meta["outputs"]:
            if (
                Path(item["file"]).name != item["file"]
                or digest(stage / item["file"]) != item["sha256"]
            ):
                raise ValueError("Market release digest verification failed")
        old = read(self.data / "market.json") if (self.data / "market.json").exists() else None
        if old:
            for k in ("end", "meteringEnd", "nordicMonth"):
                if m["period"][k] < old["period"][k]:
                    raise ValueError(f"Older market source period for {k}")
        dates = m["period"]
        return Product(
            [i["file"] for i in meta["outputs"]] + ["market-provenance.json"],
            dates["meteringEnd"],
            {
                "nveWeekEnds": dates["end"],
                "elhubDay": dates["meteringEnd"],
                "nordicMonth": dates["nordicMonth"],
                "norgesprisDay": m["areas"]["NO"]["norgespris"]["date"],
                "flowWeekEnds": m["physicalExchange"]["weekEnding"],
            },
            # Border flows kept from an earlier week leave the release incomplete, so the next run tries again.
            m["physicalExchange"]["weekEnding"] < dates["end"],
            waiting=dates["meteringEnd"] < str(self.today - DAY),
        )


def current_period(id_, data):
    name = SOURCE[id_][3]
    p = data / name
    if p.exists():
        r = read(p)
        if id_ in ("reservoir", "metering", "statnett"):
            return r["period"]
        if id_ == "market":
            return r["period"]["meteringEnd"]
        if id_ == "spot":
            return r["end"]
        if id_ == "settlement":
            return r["delivery_end"]
        if id_ == "skagerrak":
            return str(date.fromisoformat(r["end_local_exclusive"]) - DAY)
        if id_ == "met":
            return min(v["issued_at"] for v in r["locations"].values())[:10]
    return None


def promote(stage, data, names):
    changed = [
        name
        for name in names
        if not (data / name).exists() or digest(stage / name) != digest(data / name)
    ]
    backups = stage / "prior"
    backups.mkdir()
    applied = []
    try:
        for name in changed:
            source = data / name
            if source.exists():
                os.link(source, backups / name)
            os.replace(stage / name, source)
            applied.append(name)
    except BaseException:
        for name in reversed(applied):
            p = backups / name
            if p.exists():
                os.replace(p, data / name)
            else:
                (data / name).unlink(missing_ok=True)
        raise
    return changed


def collect_one(s, id_, prior):
    name, url, cadence, _ = SOURCE[id_]
    try:
        old = current_period(id_, s.data)
    except (ValueError, KeyError, TypeError, OSError):
        old = None
    rec = {
        "id": id_,
        "name": name,
        "source": url,
        "cadence": cadence,
        "checkedAt": stamp(),
        "period": old,
        "lastSuccessfulCheck": prior.get("lastSuccessfulCheck"),
        "lastChangedAt": prior.get("lastChangedAt"),
        "detail": prior.get("detail", {}),
    }
    try:
        # Staging on the same filesystem permits atomic replacement of each file.
        with tempfile.TemporaryDirectory(prefix="." + id_ + "-", dir=s.data) as t:
            stage = Path(t)
            p = getattr(s, id_)(stage)
            if old and p.period < old:
                raise ValueError(f"Source period {p.period} precedes prior delivery {old}")
            changed = promote(stage, s.data, p.files)
        when = stamp()
        rec.update(
            status=(
                "partial"
                if p.partial
                else "awaiting-release" if p.waiting else "updated" if changed else "unchanged"
            ),
            period=p.period,
            detail=p.detail,
            changedFiles=changed,
            lastSuccessfulCheck=when,
            lastChangedAt=when if changed else rec["lastChangedAt"],
        )
    except Exception as error:
        rec.update(
            status="retained" if old else "unavailable",
            reason=standard_error(error),
            changedFiles=[],
        )
    rec["finishedAt"] = stamp()
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--data", type=Path)
    ap.add_argument("--cache", type=Path)
    ap.add_argument("--only", nargs="+", choices=SOURCE.keys(), help="Select providers to retry")
    args = ap.parse_args()
    repo = args.repo.resolve()
    data = (args.data or repo / "dist/data").resolve()
    cache = (args.cache or repo / ".forecast-cache/fundamentals").resolve()
    data.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    sys.dont_write_bytecode = True
    with (cache / "run.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        s = Snapshot(repo, data, cache)
        state = data / "fundamentals-status.json"
        prior = {r["id"]: r for r in read(state)["sources"]} if state.exists() else {}
        ids = list(dict.fromkeys(args.only or SOURCE.keys()))
        with ThreadPoolExecutor(3) as pool:
            results = {
                k: future.result()
                for k, future in [
                    (k, pool.submit(collect_one, s, k, prior.get(k, {}))) for k in ids
                ]
            }
        prior.update(results)
        sources = [prior[k] for k in SOURCE if k in prior]
        bad = {"retained", "unavailable", "partial"}
        report = {
            "schemaVersion": 1,
            "dateOslo": str(s.today),
            "startedAt": stamp(s.now),
            "finishedAt": stamp(),
            "status": "partial" if any(r["status"] in bad for r in sources) else "complete",
            "sources": sources,
        }
        atomic_json(state, report)
        print(json.dumps(report, ensure_ascii=False))
    return 1 if any(r["status"] in bad for r in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
