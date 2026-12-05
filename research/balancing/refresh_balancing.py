"""Refresh an open Norwegian imbalance-settlement snapshot and a chronological risk replay."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import re
import tempfile
from collections import defaultdict
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
UTC = timezone.utc
DAY = timedelta(days=1)
QUARTER = timedelta(minutes=15)
AREAS = {"NO1": "10YNO_1________2", "NO2": "10YNO_2________T", "NO3": "10YNO_3________J", "NO4": "10YNO_4________9", "NO5": "10Y1001A1001A48H"}
ENDPOINTS = {"price": "EXP14/Prices", "volume": "EXP13/ImbalancePowerVolume"}
API = "https://api.opendata.esett.com/"
THRESHOLD = 50.0
HISTORY_DAYS = 28
EMBARGO_DAYS = 14
DIRECTION = {-1: "down", 0: "stable", 1: "up"}
FIELDS = ["start_utc", "delivery_date", "area", "imbalance_eur_mwh", "day_ahead_reference_eur_mwh", "spread_eur_mwh", "direction", "purchase_mwh", "sales_mwh", "gross_mwh"]


def zulu(t, precision="seconds"):
    return t.astimezone(UTC).isoformat(timespec=precision).replace("+00:00", "Z")


def midnight(d):
    return datetime.combine(d, time(), OSLO).astimezone(UTC)


def quarters(start, stop):
    while start < stop:
        yield start
        start += QUARTER


def days_between(first, stop):
    for i in range((stop - first).days):
        yield first + i * DAY


def get_json(url):
    request = Request(url, headers={"User-Agent": "Open-Nordic-Power-Observatory/1.0", "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=60) as response:
                return [] if response.status == 204 else json.load(response)
        except (HTTPError, URLError, TimeoutError) as error:
            if isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 3:
                raise
            delay = 4 * 2**attempt
            if isinstance(error, HTTPError):
                hint = error.headers.get("Retry-After", "")
                if hint.isdigit():
                    delay = int(hint)
                else:
                    m = re.search(r"again in (\d+) seconds", error.read().decode(errors="replace"), re.I)
                    if m:
                        delay = int(m.group(1))
            sleep(delay)


def fetch_window(kind, first, stop, cache, as_of):
    params = {"start": zulu(midnight(first), "milliseconds"), "end": zulu(midnight(stop), "milliseconds"), "mba": list(AREAS.values())}
    url = API + ENDPOINTS[kind] + "?" + urlencode(params, doseq=True)
    path = cache / f"{kind}-{first}-{stop}.json.gz" if cache else None
    if path and path.exists() and stop < as_of.astimezone(OSLO).date() - 16 * DAY:
        with gzip.open(path, "rt", encoding="utf8") as stream:
            return json.load(stream)
    data = get_json(url)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
        os.replace(tmp.name, path)
    return data


def fetch(first, stop, cache, as_of):
    data = {"price": {}, "volume": {}}
    begin = first
    work = []
    while begin < stop:
        end = min(stop, begin + (7 - begin.weekday()) * DAY)
        work.extend((kind, begin, end) for kind in ENDPOINTS)
        begin = end
    # Two independent seven-day requests keep the upstream load bounded.
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [(kind, begin, end, pool.submit(fetch_window, kind, begin, end, cache, as_of)) for kind, begin, end in work]
        for kind, begin, end, job in futures:
            left, right = zulu(midnight(begin)), zulu(midnight(end))
            for row in job.result():
                key = (row["mba"], row["timestampUTC"])
                if key[0] not in AREAS or not left <= key[1] < right or key in data[kind]:
                    raise ValueError(f"Unexpected or duplicate {kind} row {key}")
                data[kind][key] = row
    return data


def number(value):
    if value is None:
        return None
    if not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f"Nonfinite source value {value!r}")
    return value


def observations(raw, first, stop):
    grouped = defaultdict(list)
    for t in quarters(midnight(first), midnight(stop)):
        stamp = zulu(t)
        local = t.astimezone(OSLO)
        for area in AREAS:
            key = (area, stamp)
            pr, vol = raw["price"].get(key, {}), raw["volume"].get(key, {})
            charge = number(pr.get("imblSalesPrice"))
            buy = number(pr.get("imblPurchasePrice"))
            spread = number(pr.get("imblSpotDifferencePrice"))
            if charge is not None and buy is not None and abs(charge - buy) > .00001:
                raise ValueError(f"Norwegian single-price check failed {key}")
            direction = number(pr.get("mainDirRegPowerPerMBA"))
            if direction is not None and direction not in DIRECTION:
                raise ValueError(f"Unknown direction {direction} at {key}")
            purchase, sales = number(vol.get("imbalancePurchase")), number(vol.get("imbalanceSales"))
            gross = None
            if purchase is not None and sales is not None:
                net = number(vol.get("imbalance"))
                if min(purchase, sales) < 0 or (net is not None and abs((purchase - sales) - net) > .001):
                    raise ValueError(f"Inconsistent imbalance MWh components {key}")
                gross = round(purchase + sales, 8)
            ref = None if charge is None or spread is None else round(charge - spread, 2)
            grouped[(local.date(), area)].append({
                "start_utc": stamp, "delivery_date": local.date().isoformat(), "area": area,
                "imbalance_eur_mwh": charge, "day_ahead_reference_eur_mwh": ref, "spread_eur_mwh": spread,
                "direction": DIRECTION.get(direction), "purchase_mwh": purchase, "sales_mwh": sales,
                "gross_mwh": gross, "hour": local.hour,
            })
    return grouped


def avg(values):
    return round(sum(values) / len(values), 5) if values else None


def extreme(rows, key, method):
    if not rows:
        return None
    row = method(rows, key=lambda r: r[key])
    return {"start_utc": row["start_utc"], "eur_mwh": row[key]}


def summary(rows):
    priced = [r for r in rows if r["day_ahead_reference_eur_mwh"] is not None]
    volumes = [r for r in priced if r["gross_mwh"] is not None]
    total_mwh = sum(r["gross_mwh"] for r in volumes)
    spreads = [r["spread_eur_mwh"] for r in priced]
    ordered = sorted(map(abs, spreads))
    counts = {direction: sum(r["direction"] == direction for r in rows) for direction in DIRECTION.values()}
    return {
        "expected_quarters": len(rows), "price_quarters": len(priced), "elapsed_price_hours": len(priced) / 4,
        "mean_imbalance_eur_mwh": avg([r["imbalance_eur_mwh"] for r in priced]),
        "mean_day_ahead_reference_eur_mwh": avg([r["day_ahead_reference_eur_mwh"] for r in priced]),
        "mean_spread_eur_mwh": avg(spreads), "mean_abs_spread_eur_mwh": avg(ordered),
        "p90_abs_spread_eur_mwh": ordered[math.ceil(.9 * len(ordered)) - 1] if ordered else None,
        "large_spread_quarters": sum(v >= THRESHOLD for v in ordered),
        "direction_quarters": counts, "direction_hours": {d: count / 4 for d, count in counts.items()},
        "min_spread": extreme(priced, "spread_eur_mwh", min), "max_spread": extreme(priced, "spread_eur_mwh", max),
        "min_imbalance": extreme(priced, "imbalance_eur_mwh", min), "max_imbalance": extreme(priced, "imbalance_eur_mwh", max),
        "matched_volume_quarters": len(volumes), "gross_settled_mwh": round(total_mwh, 4) if volumes else None,
        "volume_weighted_mean_abs_spread_eur_mwh": round(sum(abs(r["spread_eur_mwh"])*r["gross_mwh"] for r in volumes) / total_mwh, 5) if total_mwh > 0 else None,
    }


def day_event_counts(rows):
    events, counts = [0] * 24, [0] * 24
    for row in rows:
        if row["day_ahead_reference_eur_mwh"] is not None:
            h = row["hour"]
            counts[h] += 1
            events[h] += int(abs(row["spread_eur_mwh"]) >= THRESHOLD)
    return events, counts


def train(stats, area, issue_date):
    stop = issue_date - EMBARGO_DAYS * DAY
    first = stop - HISTORY_DAYS * DAY
    events, counts = [0] * 24, [0] * 24
    for d in days_between(first, stop):
        if (d, area) not in stats:
            return None
        daily_events, daily_counts = stats[(d, area)]
        for h in range(24):
            events[h] += daily_events[h]
            counts[h] += daily_counts[h]
    # Permit small settlement gaps but require at least three weeks per clock hour.
    if min(counts) < 21 * 4:
        return None
    probabilities = [(e + 1) / (n + 2) for e, n in zip(events, counts)]
    return {
        "trained_from": first.isoformat(), "trained_through": (stop - DAY).isoformat(),
        "quarters_by_hour": counts, "events_by_hour": events, "probability_by_hour": probabilities,
        "baseline": (sum(events) + 1) / (sum(counts) + 2),
    }


def scores(rows):
    if not rows:
        return {"n": 0, "events": 0, "brier": None, "baseline_brier": None, "brier_skill": None}
    brier = sum((r["probability"] - r["event"])**2 for r in rows) / len(rows)
    base = sum((r["baseline_probability"] - r["event"])**2 for r in rows) / len(rows)
    events = sum(r["event"] for r in rows)
    return {"n": len(rows), "events": events, "event_rate": round(events / len(rows), 6), "brier": round(brier, 6),
            "baseline_brier": round(base, 6), "brier_skill": round(1 - brier / base, 6) if base else None}


def risk_model(grouped, first, stop, issue):
    stats = {key: day_event_counts(rows) for key, rows in grouped.items()}
    results = []
    area_metrics = {}
    for area in AREAS:
        per_area = []
        for day in days_between(first, stop):
            fit = train(stats, area, day)
            if not fit:
                continue
            for row in grouped[(day, area)]:
                if row["day_ahead_reference_eur_mwh"] is None:
                    continue
                h = row["hour"]
                per_area.append({"start_utc": row["start_utc"], "area": area, "delivery_date": day.isoformat(),
                    "trained_through": fit["trained_through"], "probability": fit["probability_by_hour"][h],
                    "baseline_probability": fit["baseline"], "event": int(abs(row["spread_eur_mwh"]) >= THRESHOLD)})
        area_metrics[area] = scores(per_area)
        results.extend(per_area)
    results.sort(key=lambda row: (row["start_utc"], row["area"]))
    # First full quarter strictly after snapshot issuance, with the same frozen training set for all 96 periods.
    start = datetime.fromtimestamp((int(issue.timestamp()) // 900 + 1) * 900, UTC)
    future_slots = list(quarters(start, start + 24 * timedelta(hours=1)))
    forecast = {"issued_utc": zulu(issue), "start_utc": zulu(start), "end_exclusive_utc": zulu(start + DAY),
                "utc": [zulu(t) for t in future_slots], "zones": {}}
    for area in AREAS:
        fit = train(stats, area, issue.astimezone(OSLO).date())
        if fit:
            forecast["zones"][area] = {
                "trained_from": fit["trained_from"], "trained_through": fit["trained_through"],
                "baseline_probability": round(fit["baseline"], 6),
                "probability": [round(fit["probability_by_hour"][t.astimezone(OSLO).hour], 6) for t in future_slots],
                "training_quarters_by_clock_hour": fit["quarters_by_hour"],
            }
    calibration = []
    for b in range(5):
        lower, upper = b / 5, (b + 1) / 5
        subset = [r for r in results if lower <= r["probability"] < upper]
        if subset:
            calibration.append({"from": lower, "to_exclusive": upper, "n": len(subset),
                "mean_probability": avg([r["probability"] for r in subset]), "event_rate": avg([r["event"] for r in subset])})
    payload = {
        "event": "Absolute imbalance price minus day-ahead reference of at least 50 EUR/MWh",
        "threshold_eur_mwh": THRESHOLD, "lookback_days": HISTORY_DAYS, "embargo_days": EMBARGO_DAYS,
        "model": "Rolling area and local-clock-hour event frequency with add-one smoothing",
        "baseline": "Rolling all-hour event frequency in the same area with add-one smoothing",
        "historical": {"first_delivery": results[0]["delivery_date"] if results else None,
            "last_delivery": results[-1]["delivery_date"] if results else None,
            "pooled": scores(results), "zones": area_metrics, "calibration": calibration},
        "future": forecast, "previously_issued": [],
    }
    return payload, results

def make_snapshot(grouped, first, stop, issue):
    daily = []
    complete_days, physical_days = [], []
    all_rows = [row for day in days_between(first, stop) for area in AREAS for row in grouped[(day, area)]]
    for day in days_between(first, stop):
        metrics = {area: summary(grouped[(day, area)]) for area in AREAS}
        daily.append({"date": day.isoformat(), "zones": metrics})
        if all(m["price_quarters"] == m["expected_quarters"] and sum(m["direction_quarters"].values()) == m["expected_quarters"] for m in metrics.values()):
            complete_days.append(day)
        if all(m["matched_volume_quarters"] == m["expected_quarters"] for m in metrics.values()):
            physical_days.append(day)
    if not complete_days:
        raise ValueError("No date has complete price, spread and direction data for all five areas")
    latest = complete_days[-1]
    latest_rows = grouped[(latest, "NO1")]
    latest_metrics = next(d["zones"] for d in daily if d["date"] == latest.isoformat())
    latest_day = {"date": latest.isoformat(), "utc": [r["start_utc"] for r in latest_rows], "zones": {}}
    for area in AREAS:
        rows = grouped[(latest, area)]
        latest_day["zones"][area] = {"metrics": latest_metrics[area],
            "imbalance_eur_mwh": [r["imbalance_eur_mwh"] for r in rows],
            "day_ahead_reference_eur_mwh": [r["day_ahead_reference_eur_mwh"] for r in rows],
            "spread_eur_mwh": [r["spread_eur_mwh"] for r in rows], "direction": [r["direction"] for r in rows],
            "gross_mwh": [r["gross_mwh"] for r in rows]}
    risk, risk_rows = risk_model(grouped, first, stop, issue)
    window = {"from": first.isoformat(), "through": (stop - DAY).isoformat(), "calendar_days": (stop - first).days,
        "expected_area_quarters": len(all_rows),
        "price_area_quarters": sum(r["day_ahead_reference_eur_mwh"] is not None for r in all_rows),
        "volume_area_quarters": sum(r["gross_mwh"] is not None for r in all_rows),
        "complete_price_days": len(complete_days), "complete_volume_days": len(physical_days),
        "zones": {area: summary([r for day in days_between(first, stop) for r in grouped[(day, area)]]) for area in AREAS}}
    latest_physical = physical_days[-1].isoformat() if physical_days else None
    public = {"schema_version": 1, "as_of_utc": zulu(issue), "delivery_timezone": "Europe/Oslo",
        "source": {"provider": "eSett Oy", "license": "CC0 1.0", "license_url": "https://opendata.esett.com/",
                   "api": "https://api.opendata.esett.com/openapi?format=json", "terms": "https://opendata.esett.com/terms",
                   "price_table": "https://opendata.esett.com/prices_single", "volume_table": "https://opendata.esett.com/iv_single"},
        "latest_complete_date": latest.isoformat(), "latest_complete_volume_date": latest_physical, "window": window,
        "latest_day": latest_day, "daily": daily, "risk": risk}
    return public, all_rows, risk_rows


def score_prior_issues(out, previous, observations, as_of):
    """Score previously generated probabilities only where the quarter has closed and truth exists."""
    if not previous:
        return []
    truth = {(r["area"], r["start_utc"]): int(abs(r["spread_eur_mwh"]) >= THRESHOLD)
             for r in observations if r["day_ahead_reference_eur_mwh"] is not None}
    first = observations[0]["start_utc"]
    old_forecasts = [previous["risk"]["future"]]
    archive_root = out / "balancing-archive"
    # Avoid decompressing snapshots issued earlier than our current observation window.
    first_archive_day = (datetime.fromisoformat(first).date() - DAY).isoformat()
    for path in sorted(archive_root.glob("*/balancing.json.gz")):
        if path.parent.name[:10] >= first_archive_day:
            with gzip.open(path, "rt", encoding="utf8") as stream:
                old_forecasts.append(json.load(stream)["risk"]["future"])
    now = datetime.fromisoformat(as_of)
    summaries = {}
    for forecast in old_forecasts:
        if forecast["end_exclusive_utc"] <= first:
            continue
        eligible, evaluated = 0, []
        for i, stamp in enumerate(forecast["utc"]):
            if datetime.fromisoformat(stamp) + QUARTER > now:
                continue
            for area, model in forecast["zones"].items():
                eligible += 1
                y = truth.get((area, stamp))
                if y is not None:
                    evaluated.append({"event": y, "probability": model["probability"][i],
                                      "baseline_probability": model["baseline_probability"]})
        record = {"issued_utc": forecast["issued_utc"], "start_utc": forecast["start_utc"],
                  "end_exclusive_utc": forecast["end_exclusive_utc"], "eligible_area_quarters": eligible,
                  "issued_area_quarters": len(forecast["utc"]) * len(forecast["zones"]), **scores(evaluated)}
        summaries[forecast["issued_utc"]] = record
    return [summaries[k] for k in sorted(summaries)]


@contextmanager
def publication_lock(out):
    # The OS releases the lock when the refresh process exits, including after failures.
    with (out / ".balancing-write.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.tell() == 0:
                lock.write(bytes(1))
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def save_files(out, data, rows, scored, nightly):
    filenames = ["balancing.csv", "balancing-risk.csv", "balancing.json"]
    prior_file = out / "balancing.json"
    previous = json.loads(prior_file.read_text()) if prior_file.exists() else None
    if previous and data["as_of_utc"] <= previous["as_of_utc"]:
        raise ValueError("A newer snapshot was already published")
    if nightly:
        w = data["window"]
        if w["price_area_quarters"] < .9 * w["expected_area_quarters"]:
            raise ValueError("Fewer than 90 percent of expected price intervals are present")
        if previous and data["latest_complete_date"] < previous["latest_complete_date"]:
            raise ValueError("The upstream price data ends before the last successful snapshot")
    data["risk"]["previously_issued"] = score_prior_issues(out, previous, rows, data["as_of_utc"])
    with tempfile.TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        with (stage / "balancing.csv").open("w", newline="", encoding="utf8") as stream:
            writer = csv.DictWriter(stream, FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        score_fields = ["start_utc","area","delivery_date","trained_through","probability","baseline_probability","event"]
        with (stage / "balancing-risk.csv").open("w", newline="", encoding="utf8") as stream:
            writer = csv.DictWriter(stream, score_fields)
            writer.writeheader()
            writer.writerows(scored)
        data["sha256"] = {name: hashlib.sha256((stage / name).read_bytes()).hexdigest() for name in filenames[:2]}
        (stage / "balancing.json").write_text(json.dumps(data, separators=(",",":"), allow_nan=False) + "\n", encoding="utf8")
        if previous:
            archive_name = previous["as_of_utc"].replace(":", "")
            archive = out / "balancing-archive" / archive_name
            archive.mkdir(parents=True, exist_ok=True)
            for name in filenames:
                current = out / name
                destination = archive / (name + ".gz")
                if current.exists() and not destination.exists():
                    part = stage / (name + ".gz")
                    part.write_bytes(gzip.compress(current.read_bytes(), mtime=0))
                    os.replace(part, destination)
        for name in filenames:
            os.replace(stage / name, out / name)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=Path("."))
    cli.add_argument("--nightly", action="store_true", help="Keep the last usable snapshot if upstream coverage regresses")
    cli.add_argument("--days", type=int, default=91, help="Number of local delivery days including the requested end date")
    cli.add_argument("--through", type=date.fromisoformat, help="Inclusive last completed Oslo date")
    cli.add_argument("--cache", type=Path, help="Optional cache for closed historical reporting windows")
    args = cli.parse_args()
    now = datetime.now(UTC)
    today = now.astimezone(OSLO).date()
    last = args.through or today - DAY
    if last >= today or args.days < 1:
        cli.error("Choose completed local delivery dates and a positive number of days")
    stop, first = last + DAY, last - (args.days - 1) * DAY
    raw = fetch(first, stop, args.cache, now)
    public, rows, scored = make_snapshot(observations(raw, first, stop), first, stop, datetime.now(UTC))
    args.out.mkdir(parents=True, exist_ok=True)
    with publication_lock(args.out):
        save_files(args.out, public, rows, scored, args.nightly)
    print(json.dumps({"as_of_utc": public["as_of_utc"], "latest_complete_date": public["latest_complete_date"],
          "latest_complete_volume_date": public["latest_complete_volume_date"], "price_area_quarters": public["window"]["price_area_quarters"],
          "volume_area_quarters": public["window"]["volume_area_quarters"], "risk": public["risk"]["historical"]["pooled"]}))


if __name__ == "__main__":
    main()
