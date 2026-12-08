"""Compare the delivery issued by this checkout's newest run with another publisher's CSV during a handover.

The ChatGPT Site keeps running in parallel until two daily runs, for two different deliveries, match. Usage:
    python3 scripts/compare_publishers.py [CSV URL] [--tolerance EUR/MWh]
Exit status 0 means all five areas and all seven models are present on both sides and equal (or within an
explicitly given tolerance). Record the printed delivery date for each run.
"""
import argparse
import csv
from io import TextIOWrapper
from pathlib import Path
import json
from urllib.request import Request, urlopen

from individual_forecasts import MODELS, ZONES

OTHER = "https://kraftobservatoriet-no2.moireza.chatgpt.site/data/individual-price-forecasts.csv"
DATA = Path(__file__).resolve().parents[1] / "dist/data"
OURS = DATA / "individual-price-forecasts.csv"


def forecasts(lines):
    return {(r["delivery"], r["area"], r["model"]): float(r["forecast_EUR_MWh"]) for r in csv.DictReader(lines)}


def compare(ours, other, tolerance, delivery):
    mine = {k: v for k, v in ours.items() if k[0] == delivery}
    theirs = {k: v for k, v in other.items() if k[0] == delivery}
    expected = {(delivery, zone, model) for zone in ZONES for model in MODELS}
    problems = [f"{k[1]} {k[2]}: missing in {side}" for side, rows in (("ours", mine), ("theirs", theirs))
                for k in sorted(expected - rows.keys())]
    problems += [f"{k[1]} {k[2]}: unexpected row" for k in sorted((mine.keys() | theirs.keys()) - expected)]
    gaps = {k: abs(mine[k] - theirs[k]) for k in mine.keys() & theirs.keys()}
    problems += [f"{k[1]} {k[2]}: {mine[k]} vs {theirs[k]}" for k, gap in sorted(gaps.items()) if gap > tolerance]
    return delivery, len(gaps), max(gaps.values(), default=0.0), problems


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("url", nargs="?", default=OTHER)
    args.add_argument("--tolerance", type=float, default=0.0)
    options = args.parse_args()
    with urlopen(Request(options.url, headers={"User-Agent": "TeraLab-publication/1.0"}), timeout=30) as response:
        other = forecasts(TextIOWrapper(response, encoding="utf-8"))
    # Tie the check to the newest run receipt, so an old delivery is never counted as a new match.
    receipt = json.loads(max((DATA / "runs").glob("*.json")).read_text(encoding="utf-8"))
    delivery = receipt["target"]
    print(f"Newest run finished {receipt['finishedAt']} ({receipt['operator']}, {receipt['status']}).")
    with OURS.open(encoding="utf-8") as handle:
        delivery, compared, worst, problems = compare(forecasts(handle), other, options.tolerance, delivery)
    print(f"Delivery {delivery}: {compared} forecasts compared, largest difference {worst:.4f} EUR/MWh.")
    print("\n".join(problems) or f"Identical within {options.tolerance} EUR/MWh.")
    raise SystemExit(1 if problems else 0)
