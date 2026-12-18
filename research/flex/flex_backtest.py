"""Reproduce the NO2 flexible-load purchase simulation using only the standard library."""

# SPDX-License-Identifier: Apache-2.0
import argparse
import csv
import gzip
import hashlib
import io
import json
import random
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
UTC = timezone.utc
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
BOOKS = ("ensemble", "flat", "previousDay", "oracle")
COMPARATORS = ("flat", "previousDay")
BLOCK_SIZES = (7, 14, 28)
DRAWS = 5000
SEED = 812691
QTR = Fraction(1, 4)


def numeric(value, digits=4):
    return round(float(value), digits)


def iso_utc(t):
    return t.astimezone(UTC).isoformat(timespec="minutes").replace("+00:00", "Z")


def day_hours(d):
    """Enumerate distinct physical hours using UTC, including both autumn folds."""
    start = datetime.combine(d, time.min, OSLO).astimezone(UTC)
    end = datetime.combine(d + DAY, time.min, OSLO).astimezone(UTC)
    span = (end - start) // HOUR
    if span not in (23, 24, 25):
        raise ValueError(f"Unexpected number of physical hours on {d}")
    return [start + i * HOUR for i in range(span)]


def open_csv(path):
    return (
        gzip.open(path, "rt", newline="", encoding="utf-8")
        if path.suffix == ".gz"
        else path.open(encoding="utf-8", newline="")
    )


def csv_bytes(rows, compressed=False):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    result = buf.getvalue().encode()
    if not compressed:
        return result
    stream = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as f:
        f.write(result)
    return stream.getvalue()


def read_forecasts(path):
    forecasts = defaultdict(dict)
    with open_csv(path) as f:
        for row in csv.DictReader(f):
            d = date.fromisoformat(row["date"])
            h = int(row["hourLocal"])
            if h in forecasts[d]:
                raise ValueError(f"Duplicate clock-hour forecast on {d}")
            forecasts[d][h] = (
                Fraction(row["ensemble"]),
                Fraction(row["actual"]),
                int(row["deliveryHours"]),
            )
    if not forecasts:
        raise ValueError("Forecast ledger is empty")
    return forecasts


def read_prices(path, targets):
    required = set(targets) | {d - DAY for d in targets}
    data = defaultdict(dict)
    with open_csv(path) as f:
        for row in csv.DictReader(f):
            timestamp = datetime.fromisoformat(row["hour_utc"].replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                raise ValueError("Settlement source needs timezone-aware timestamps")
            instant = timestamp.astimezone(UTC)
            d = instant.astimezone(OSLO).date()
            if d not in required:
                continue
            if instant in data[d] or not row["price"]:
                raise ValueError(f"Duplicate or missing physical price at {instant}")
            data[d][instant] = Fraction(row["price"])
    for d in required:
        if set(day_hours(d)) != set(data[d]):
            raise ValueError(f"Incomplete physical price coverage on {d}")
    return data


def previous_day_curve(target, known_prices):
    """Use only the preceding local delivery day, including its DST convention."""
    previous = target - DAY
    if set(known_prices) != set(day_hours(previous)):
        raise ValueError("Persistence prices must belong to the preceding local delivery day")
    groups = defaultdict(list)
    for t, price in known_prices.items():
        groups[t.astimezone(OSLO).hour].append(price)
    scores = {h: sum(prices) / len(prices) for h, prices in groups.items()}
    if 2 not in scores:
        scores[2] = (scores[1] + scores[3]) / 2
    if set(scores) != set(range(24)):
        raise ValueError("Expected complete prior-day clock curve after DST handling")
    return scores


def choose_hours(instants, scores):
    if set(instants) != set(scores):
        raise ValueError("A score is required for every physical delivery hour")
    return frozenset(sorted(instants, key=lambda t: (scores[t], t))[:4])


def schedule_ahead(target, forecast_ledger, price_history):
    """Select the simulated delivery hours using the forecast and preceding auction."""
    instants = day_hours(target)
    persistence = previous_day_curve(target, price_history[target - DAY])
    ensemble = {t: forecast_ledger[t.astimezone(OSLO).hour][0] for t in instants}
    previous = {t: persistence[t.astimezone(OSLO).hour] for t in instants}
    return (
        instants,
        ensemble,
        previous,
        choose_hours(instants, ensemble),
        choose_hours(instants, previous),
    )


def flexible_allocation(hours, selected):
    return {t: QTR if t in selected else Fraction(0) for t in hours}


def build_ledger(forecasts, prices):
    daily, hourly = [], []
    for d in sorted(forecasts):
        ledger = forecasts[d]
        # Freeze both actionable selections before retrieving target settlement.
        hours, ensemble, previous, selected, lagged = schedule_ahead(d, ledger, prices)
        actual = prices[d]
        for h, (_, observed, weight) in ledger.items():
            values = [actual[t] for t in hours if t.astimezone(OSLO).hour == h]
            if len(values) != weight or abs(sum(values) / weight - observed) > Fraction(
                51, 1_000_000
            ):
                raise ValueError(
                    f"Physical-hour settlement disagrees with forecast ledger at {d} hour {h}"
                )
        if sum(r[2] for r in ledger.values()) != len(hours):
            raise ValueError(f"Physical and local-clock coverage disagree on {d}")
        oracle = choose_hours(hours, actual)
        # Oracle is the constrained cash-cost floor, evaluated after the auction.
        alloc = {
            "ensemble": flexible_allocation(hours, selected),
            "flat": {t: Fraction(1, len(hours)) for t in hours},
            "previousDay": flexible_allocation(hours, lagged),
            "oracle": flexible_allocation(hours, oracle),
        }
        if any(sum(a.values()) != 1 for a in alloc.values()):
            raise ValueError(f"Daily volume differs from exactly one MWh on {d}")
        cost = {b: sum(alloc[b][t] * actual[t] for t in hours) for b in BOOKS}
        if any(cost[b] < cost["oracle"] for b in BOOKS):
            raise ValueError("Constrained oracle bound violated")
        shifted = {
            b: sum(abs(alloc["ensemble"][t] - alloc[b][t]) for t in hours) / 2 for b in COMPARATORS
        }
        saves = {b: cost[b] - cost["ensemble"] for b in COMPARATORS}
        # Test the same public scheduling function with all target and later auction
        # curves withheld and every target observation field in the ledger corrupted.
        changed_ledger = {
            h: (forecast, 1 - observed, count) for h, (forecast, observed, count) in ledger.items()
        }
        swapped = schedule_ahead(d, changed_ledger, {d - DAY: prices[d - DAY]})
        if selected != swapped[3] or lagged != swapped[4]:
            raise ValueError("Target settlement changed the ex-ante selections")
        daily.append(
            {
                "d": d,
                "h": len(hours),
                "cost": cost,
                "saves": saves,
                "shifted": shifted,
                "picks": selected,
                "laggedPicks": lagged,
                "oraclePicks": oracle,
            }
        )
        for t in hours:
            hourly.append(
                {
                    "date": d.isoformat(),
                    "hourUtc": iso_utc(t),
                    "hourOslo": t.astimezone(OSLO).isoformat(timespec="minutes"),
                    "actualEurPerMwh": numeric(actual[t], 6),
                    "ensembleForecastEurPerMwh": numeric(ensemble[t], 4),
                    "previousDayScoreEurPerMwh": numeric(previous[t], 6),
                    "ensembleMwh": numeric(alloc["ensemble"][t]),
                    "previousDayMwh": numeric(alloc["previousDay"][t]),
                    "oracleMwh": numeric(alloc["oracle"][t]),
                    "flatMwh": numeric(alloc["flat"][t], 12),
                    "flatMwhExact": str(alloc["flat"][t]),
                }
            )
    return daily, hourly


def bootstrap(daily):
    """Paired moving-block intervals. Never carry a block across an omitted day."""
    segments = []
    for row in daily:
        if not segments or row["d"] != segments[-1][-1]["d"] + DAY:
            segments.append([])
        segments[-1].append(row)
    spans = []
    for seq in segments:
        prefix = {b: [0.0] for b in COMPARATORS}
        for row in seq:
            for b in COMPARATORS:
                prefix[b].append(prefix[b][-1] + float(row["saves"][b]))
        spans.append((len(seq), prefix))

    def percentile(values, probability):
        x = (len(values) - 1) * probability
        base = int(x)
        return values[base] + (x - base) * (values[min(base + 1, len(values) - 1)] - values[base])

    output = {b: {} for b in COMPARATORS}
    for length in BLOCK_SIZES:
        rng = random.Random(SEED + length)
        sampled = {b: [] for b in COMPARATORS}
        for _ in range(DRAWS):
            total = {b: 0.0 for b in COMPARATORS}
            for n, prefix in spans:
                remaining = n
                while remaining:
                    span = min(length, remaining)
                    start = rng.randrange(n - span + 1)
                    for b in COMPARATORS:
                        total[b] += prefix[b][start + span] - prefix[b][start]
                    remaining -= span
            for b in COMPARATORS:
                sampled[b].append(total[b] / len(daily))
        for b in COMPARATORS:
            distribution = sorted(sampled[b])
            output[b][str(length)] = [numeric(percentile(distribution, q)) for q in (0.025, 0.975)]
    return output


def totals(rows):
    return {b: sum(r["cost"][b] for r in rows) for b in BOOKS}


def example(row, against):
    d = row["d"]
    return {
        "date": d.isoformat(),
        "deliveryHours": row["h"],
        "against": against,
        "ensembleCostEur": numeric(row["cost"]["ensemble"]),
        "comparisonCostEur": numeric(row["cost"][against]),
        "savingEur": numeric(row["saves"][against]),
        "ensembleHoursUtc": [iso_utc(t) for t in sorted(row["picks"])],
        "ensembleHoursOslo": [
            t.astimezone(OSLO).isoformat(timespec="minutes") for t in sorted(row["picks"])
        ],
    }


def build_output(daily, hourly, forecasts_path, canonical_settlement, out):
    n = len(daily)
    cost = totals(daily)
    intervals = bootstrap(daily)
    books = {
        b: {
            "totalCostEur": numeric(cost[b]),
            "meanCostEurPerMwh": numeric(cost[b] / n),
            "negativeCostDays": sum(r["cost"][b] < 0 for r in daily),
        }
        for b in BOOKS
    }
    comparisons = {}
    for b in COMPARATORS:
        saving = cost[b] - cost["ensemble"]
        moved = sum(r["shifted"][b] for r in daily)
        cheaper = sum(r["saves"][b] > 0 for r in daily)
        comparisons[b] = {
            "grossSavingsEur": numeric(saving),
            "meanSavingsEurPerMwh": numeric(saving / n),
            "savingPctOfComparisonCost": numeric(100 * saving / cost[b]) if cost[b] > 0 else None,
            "cheaperDays": cheaper,
            "costlierDays": sum(r["saves"][b] < 0 for r in daily),
            "tieDays": sum(r["saves"][b] == 0 for r in daily),
            "cheaperDaysPct": numeric(100 * cheaper / n),
            "ci95EurPerMwh": intervals[b]["7"],
            "ci95ByBlockDaysEurPerMwh": intervals[b],
            "breakEvenPerDeliveredMwhEur": numeric(saving / n),
            "reallocatedMwh": numeric(moved),
            "breakEvenPerReallocatedMwhEur": numeric(saving / moved) if moved else None,
        }
    series, monthly = [], []
    running = {b: Fraction(0) for b in BOOKS}
    month_groups = defaultdict(list)
    for r in daily:
        for b in BOOKS:
            running[b] += r["cost"][b]
        row = {
            "date": r["d"].isoformat(),
            "deliveryHours": r["h"],
            "energyMwh": 1,
            **{b + "CostEur": numeric(r["cost"][b]) for b in BOOKS},
            "savingVsFlatEur": numeric(r["saves"]["flat"]),
            "savingVsPreviousDayEur": numeric(r["saves"]["previousDay"]),
            "cumSavingVsFlatEur": numeric(running["flat"] - running["ensemble"]),
            "cumSavingVsPreviousDayEur": numeric(running["previousDay"] - running["ensemble"]),
            "cumEnsembleCostEur": numeric(running["ensemble"]),
        }
        series.append(row)
        month_groups[r["d"].strftime("%Y-%m")].append(r)
    for label, group in month_groups.items():
        c = totals(group)
        monthly.append(
            {
                "month": label,
                "days": len(group),
                "energyMwh": len(group),
                **{b + "CostEur": numeric(c[b]) for b in BOOKS},
                "savingVsFlatEur": numeric(c["flat"] - c["ensemble"]),
                "savingVsPreviousDayEur": numeric(c["previousDay"] - c["ensemble"]),
            }
        )
    counts = Counter(r["h"] for r in daily)
    start, end = daily[0]["d"], daily[-1]["d"]
    days = {r["d"] for r in daily}
    missing = sorted(
        (start + i * DAY).isoformat()
        for i in range((end - start).days + 1)
        if start + i * DAY not in days
    )
    results = {
        "name": "Flexible load book",
        "zone": "NO2",
        "currency": "EUR",
        "period": {
            "start": str(start),
            "end": str(end),
            "days": n,
            "calendarDays": (end - start).days + 1,
            "missingDates": missing,
            "deliveryHours": sum(r["h"] for r in daily),
            "energyMwh": n,
            "timeZone": "Europe/Oslo",
        },
        "rules": {
            "decision": "10:00 Europe/Oslo on the calendar day before delivery",
            "energyMwhPerDay": 1,
            "flexibleHours": 4,
            "mwhPerSelectedHour": 0.25,
            "maximumFlexibleKw": 250,
            "flat": "1 MWh divided equally among physical delivery hours",
            "ensemble": "Four lowest hourly scores from the equal-weight four-model ensemble, re-estimated before each delivery day",
            "previousDay": "Four lowest scores from the previous calendar delivery day's clearing prices, matched by local clock hour",
            "oracle": "Four lowest realized settlement prices, used only as a hindsight cost floor",
            "tieBreak": "Earliest UTC hour first",
            "price": "One-hour average of four wholesale NO2 auction quarters, with equal consumption in those quarters",
            "costScope": "Wholesale energy before VAT, network charges, capacity tariffs, imbalance, fees and plant constraints. One price-taking buyer can freely place four nonconsecutive 250 kW hours daily.",
        },
        "books": books,
        "comparisons": comparisons,
        "hindsight": {
            "ensembleCostAboveFloorEur": numeric(cost["ensemble"] - cost["oracle"]),
            "flatCostAboveFloorEur": numeric(cost["flat"] - cost["oracle"]),
        },
        "daily": series,
        "monthly": monthly,
        "examples": {
            name: example(fn(daily, key=lambda r: r["saves"][b]), b)
            for name, b, fn in (
                ("bestVsFlat", "flat", max),
                ("worstVsFlat", "flat", min),
                ("bestVsPreviousDay", "previousDay", max),
                ("worstVsPreviousDay", "previousDay", min),
            )
        },
        "audit": {
            "volumes": "Exact rational 1 MWh per strategy, per delivery day",
            "hoursPerDay": dict(sorted(counts.items())),
            "clockChangeDays": [example(r, "flat") for r in daily if r["h"] != 24],
            "lookahead": "The ex-ante scheduler accepts the ensemble scores issued at the cutoff and the preceding calendar day's known auction curve. Target outcomes enter settlement only. Replacing target outcomes left every ex-ante selection unchanged.",
            "pointInTime": "Historical reconstruction using models re-estimated before each delivery day on an archived price snapshot. The test dates were not publicly timestamped forecasts or actual orders.",
            "bootstrap": "Paired moving-block percentile intervals with 5,000 draws, sampled within each contiguous observed run, preserving the number of dates per run. Sensitivity uses 7, 14 and 28 calendar-day blocks.",
            "bootstrapDraws": DRAWS,
            "bootstrapSeed": SEED,
            "forecastLedgerSha256": hashlib.sha256(forecasts_path.read_bytes()).hexdigest(),
            "settlementInputSha256": hashlib.sha256(canonical_settlement).hexdigest(),
        },
        "sources": [
            {
                "name": "Bundesnetzagentur | SMARD.de, via Fraunhofer ISE Energy-Charts",
                "license": "CC BY 4.0",
                "url": "https://api.energy-charts.info/",
                "terms": "https://www.smard.de/en/datennutzung",
            },
            {
                "name": "Kraftobservatoriet NO2 hourly price research, Mohammad Allahdadi",
                "file": "price-hourly-ledger.csv.gz",
            },
        ],
        "downloads": [
            {"file": "flex-daily.csv", "rows": n},
            {"file": "flex-monthly.csv", "rows": len(monthly)},
            {"file": "flex-schedules.csv.gz", "rows": len(hourly)},
        ],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "flex.json").write_text(
        json.dumps(results, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    (out / "flex-daily.csv").write_bytes(csv_bytes(series))
    (out / "flex-monthly.csv").write_bytes(csv_bytes(monthly))
    (out / "flex-schedules.csv.gz").write_bytes(csv_bytes(hourly, True))
    (out / "flex-settlement-input.csv.gz").write_bytes(canonical_settlement)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecasts", type=Path, default=Path("price-hourly-ledger.csv.gz"))
    parser.add_argument("--physical", type=Path, default=Path("flex-settlement-input.csv.gz"))
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    forecasts = read_forecasts(args.forecasts)
    prices = read_prices(args.physical, forecasts)
    source_rows = [
        {"hour_utc": iso_utc(t), "price": f"{float(p):.6f}"}
        for d in sorted(prices)
        for t, p in sorted(prices[d].items())
    ]
    snapshot = csv_bytes(source_rows, True)
    daily, hourly = build_ledger(forecasts, prices)
    result = build_output(daily, hourly, args.forecasts, snapshot, args.output)
    print(f"Scored {len(daily)} days and {len(hourly)} physical hours.")
    for b in COMPARATORS:
        print(b, result["comparisons"][b])


if __name__ == "__main__":
    main()
