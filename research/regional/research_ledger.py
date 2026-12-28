"""Issue the dated research-model forecasts, or extend their walk-forward replay."""
import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from research_models import DAY, KNOWN, POINT, QRA_MEMBERS, QRA_MINIMUM, QRA_WINDOW, VERSION, ZONES, load, point, qra

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "dist/data"
REPLAY_START = date(2025, 12, 1)
QUANTILES = ("p10", "p50", "p90")
COLUMNS = ("delivery", "zone", "actual", *POINT, *("qra_" + q for q in QUANTILES))


def read_replay(path):
    if not path.exists():
        return []
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def history(rows, zone, target):
    """Earlier point forecasts and outcomes for one area that were known at issue, oldest first."""
    last = str(target - KNOWN * DAY)
    seen = [r for r in rows if r["zone"] == zone and r["delivery"] <= last]
    return [([float(r[m]) for m in QRA_MEMBERS], float(r["actual"])) for r in seen[-QRA_WINDOW:]]


def forecast(inputs, rows, target):
    """{zone: {model: value}} for one delivery day. The interval is empty until enough history exists."""
    out = point(*inputs, target)
    for zone in ZONES:
        seen = history(rows, zone, target)
        band = qra(seen, [out[zone][m] for m in QRA_MEMBERS]) if len(seen) >= QRA_MINIMUM else (None,) * 3
        out[zone].update(zip(("qra_" + q for q in QUANTILES), band))
    return out


def issue(target, archive, daily, intervals, replay):
    out = archive / f"{target}.research.forecast.json"
    if out.exists():
        print("Already issued", out)
        return
    # The window check and the atomic writer are shared with the regional issuer.
    from regional_ledger import digest, issue_window, write_once
    from reference_model import published_means, stand_in
    from regional_ledger import last_chance
    issue_window(target, datetime.now(timezone.utc))
    inputs = load(daily, intervals)
    filled = stand_in(inputs[0], inputs[1], published_means(daily), target - KNOWN * DAY, last_chance(target))
    values = forecast(inputs, read_replay(replay), target)
    now = datetime.now(timezone.utc)
    cutoff = issue_window(target, now)
    body = {"schema": 1, "type": "research_forecast", "modelVersion": VERSION, "retrospective": False,
            "origin": now.isoformat(), "target": str(target), "auctionCutoff": cutoff.isoformat(), "unit": "EUR/MWh",
            "zones": {z: {m: None if v is None else round(v, 4) for m, v in values[z].items()} for z in ZONES}, "actual": None,
            "inputs": {"localPricesThrough": str(target - KNOWN * DAY), "repeatedDays": list(filled.values()).count("repeated"),
                       "filledDays": filled, "no2AuctionThrough": str(target - DAY),
                       "sha256": {p.name: digest(p) for p in (daily, intervals, replay) if p.exists()}},
            "codeSha256": {n: digest(HERE / n) for n in ("research_models.py", "research_ledger.py")}}
    if write_once(out, (json.dumps(body, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()):
        print("Issued", out, {z: v["lear"] for z, v in body["zones"].items()}, flush=True)


def backfill(daily, intervals, out):
    """Append every complete day that is missing and fill a model column that is new.
    A value that is already in the file never changes, and the file is replaced in one step."""
    inputs = load(daily, intervals)
    prices = inputs[0]
    days = {}
    for r in read_replay(out):
        days.setdefault(r["delivery"], {})[r["zone"]] = r
    if any(set(zones) != set(ZONES) for zones in days.values()):
        raise ValueError("The replay file holds an incomplete delivery day")
    day, added, filled, skipped = REPLAY_START, 0, 0, []
    while day <= max(prices):
        tag, have = str(day), days.get(str(day))
        if have is None or any(not have[z].get(m) for z in ZONES for m in POINT):
            try:
                # A hole in an archive leaves that day out. Later days still get scored.
                if have is None:
                    values = forecast(inputs, [r for d in sorted(days) for r in days[d].values()], day)
                else:
                    values = point(*inputs, day)
                actual = prices[day]
            except (KeyError, ValueError):
                skipped.append(tag)
            else:
                if have is None:
                    days[tag] = {z: {"delivery": tag, "zone": z, "actual": f"{actual[z]:.6f}",
                                     **{m: "" if v is None else f"{v:.4f}" for m, v in values[z].items()}} for z in ZONES}
                    added += 1
                else:
                    for z in ZONES:
                        have[z].update({m: f"{values[z][m]:.4f}" for m in POINT if not have[z].get(m)})
                    filled += 1
        day += DAY
    draft = out.with_name("." + out.name + ".tmp")
    with draft.open("w", newline="") as dest:
        writer = csv.DictWriter(dest, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(days[d][z] for d in sorted(days) for z in ZONES)
    os.replace(draft, out)
    print(json.dumps({"replayThrough": str(day - DAY), "addedDays": added, "filledDays": filled, "skippedDays": skipped,
                      "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("issue", "backfill"))
    p.add_argument("target", type=date.fromisoformat, nargs="?")
    p.add_argument("--archive", type=Path, default=DATA / "research")
    p.add_argument("--daily", type=Path, default=DATA / "regional-daily-latest.csv")
    p.add_argument("--intervals", type=Path, default=DATA / "spot-intervals.csv.gz")
    p.add_argument("--out", type=Path, default=DATA / "research-backtest.csv")
    args = p.parse_args()
    if args.action == "issue":
        if args.target is None:
            p.error("issue needs a delivery date")
        issue(args.target, args.archive, args.daily, args.intervals, args.out)
    else:
        backfill(args.daily, args.intervals, args.out)
