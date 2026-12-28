"""Issue the dated OLS reference forecast, or extend its walk-forward replay."""
import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

from reference_model import DAY, SPECS, VERSION, WINDOW, ZONES, features, fit, predict, published_means, read_daily, stand_in

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "dist/data"
REPLAY_START = date(2025, 12, 1)
COLUMNS = ("delivery", "zone", "actual", "ols", "olsFresh", "previousDay")


def load(path):
    with path.open(newline="") as source:
        return read_daily(csv.DictReader(source))


def issue(target, archive, daily, spot):
    out = archive / f"{target}.reference.forecast.json"
    if out.exists():
        print("Already issued", out)
        return
    # The window check, the licensed NO2 fetch and the atomic writer are shared with the regional issuer.
    from regional_ledger import canonical, digest, issue_window, last_chance, no2, rawhash, write_once
    issue_window(target, datetime.now(timezone.utc))
    prices = load(daily)
    with spot.open(newline="") as source:
        auction = {date.fromisoformat(r["delivery_date_oslo"]): float(r["mean_eur_mwh"]) for r in csv.DictReader(source)}
    filled = stand_in(prices, auction, published_means(daily), target - SPECS["ols"][2] * DAY, last_chance(target))
    cleared, source = no2(target - 2 * DAY, target - DAY)
    anchor = {d: p["NO2"] for d, p in prices.items()}
    anchor.update({date.fromisoformat(r["date"]): r["NO2"] for r in cleared})
    zones = {}
    for z in ZONES:
        zones[z] = {"forecast": round(predict(prices, anchor, z, target), 4),
                    "coefficients": [round(c, 8) for c in fit(prices, anchor, z, target, "ols")],
                    "regressors": features(prices, anchor, z, target, "ols")}
    last = target - SPECS["ols"][2] * DAY
    window = [{"date": str(d), **prices[d]} for d in (last - i * DAY for i in reversed(range(WINDOW + 7)))]
    now = datetime.now(timezone.utc)
    cutoff = issue_window(target, now)
    body = {"schema": 1, "type": "reference_forecast", "modelVersion": VERSION, "retrospective": False,
            "origin": now.isoformat(), "target": str(target), "auctionCutoff": cutoff.isoformat(), "unit": "EUR/MWh",
            "zones": zones, "actual": None,
            "specification": {"localLagsDays": SPECS["ols"][0], "no2AnchorLagsDays": SPECS["ols"][1],
                              "weekdayEffects": True, "windowDays": WINDOW, "estimation": "OLS, re-estimated at every issue"},
            "training": {"from": window[7]["date"], "through": str(last), "repeatedDays": list(filled.values()).count("repeated"),
                         "filledDays": filled, "rowsSha256": rawhash(canonical(window)),
                         "source": "eSett Open Data, CC0 1.0", "file": "/data/regional-daily-latest.csv"},
            "no2Anchor": {"rows": cleared, **source},
            "codeSha256": {n: digest(HERE / n) for n in ("reference_model.py", "reference_ledger.py")}}
    if write_once(out, (json.dumps(body, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()):
        print("Issued", out, {z: v["forecast"] for z, v in zones.items()}, flush=True)


def backfill(daily, out):
    """Append the replay for every complete day that is not in the file yet. Earlier rows never change."""
    prices = load(daily)
    anchor = {d: p["NO2"] for d, p in prices.items()}
    rows = []
    if out.exists():
        with out.open(newline="") as source:
            rows = list(csv.DictReader(source))
    done = {r["delivery"] for r in rows}
    day, added, skipped = REPLAY_START, 0, []
    while day <= max(prices):
        if str(day) not in done:
            try:
                # A hole in the archive leaves that day and the days that need it out. Later days still get scored.
                new = [{"delivery": str(day), "zone": z, "actual": f"{prices[day][z]:.6f}",
                        "ols": f"{predict(prices, anchor, z, day, 'ols'):.4f}",
                        "olsFresh": f"{predict(prices, anchor, z, day, 'olsFresh'):.4f}",
                        "previousDay": f"{prices[day - DAY][z]:.6f}"} for z in ZONES]
            except (KeyError, ValueError):
                skipped.append(str(day))
            else:
                rows.extend(new)
                added += 1
        day += DAY
    rows.sort(key=lambda r: (r["delivery"], r["zone"]))
    with out.open("w", newline="") as dest:
        writer = csv.DictWriter(dest, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"replayThrough": str(day - DAY), "addedDays": added, "skippedDays": skipped, "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("issue", "backfill"))
    p.add_argument("target", type=date.fromisoformat, nargs="?")
    p.add_argument("--archive", type=Path, default=DATA / "reference")
    p.add_argument("--daily", type=Path, default=DATA / "regional-daily-latest.csv")
    p.add_argument("--spot", type=Path, default=DATA / "spot-daily.csv")
    p.add_argument("--out", type=Path, default=DATA / "reference-backtest.csv")
    args = p.parse_args()
    if args.action == "issue":
        if args.target is None:
            p.error("issue needs a delivery date")
        issue(args.target, args.archive, args.daily, args.spot)
    else:
        backfill(args.daily, args.out)
