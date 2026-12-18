"""A matched-date scorecard from immutable forecast and auction files."""
import csv
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import math
from statistics import mean
from zoneinfo import ZoneInfo

from ui import DATA, embedded, read

MODELS = {
    "ensemble": "Modellensemble med lik vekt",
    "lear": "LEAR",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "nbeatsx": "NBEATSx",
    "persistence": "Forrige leveringsdøgn",
    "baseline": "Samme ukedag forrige uke",
}
OSLO = ZoneInfo("Europe/Oslo")
VERSION = "no2-four-model-2026-12-v2"  # releases from earlier versions stay listed but leave the ranking
MIN_SCORED = 30
START = date(2026, 12, 7)
WINDOW = 90


def metric(rows, name):
    errors = [abs(row["actual"] - row["models"][name]) for row in rows]
    base = [abs(row["actual"] - row["models"]["persistence"]) for row in rows]
    delta = [b - a for a, b in zip(errors, base, strict=True)]
    wins, losses = sum(x > 1e-8 for x in delta), sum(x < -1e-8 for x in delta)
    directional = [(r["actual"] - r["models"]["persistence"], r["models"][name] - r["models"]["persistence"]) for r in rows]
    direction_wins = sum((a > 0) == (b > 0) and b != 0 for a, b in directional if a != 0)
    direction_n = sum(a != 0 for a, _ in directional)
    return {"id": name, "label": MODELS[name], "scored": len(rows), "mae": round(mean(errors), 4) if errors else None,
            "meanBias": round(mean(r["models"][name] - r["actual"] for r in rows), 4) if rows else None,
            "wins": wins, "losses": losses, "ties": len(rows) - wins - losses,
            "winRatePct": round(100 * wins / len(rows), 2) if rows else None,
            "directionCorrect": direction_wins, "directionEligible": direction_n}


def slugs(start, stop):
    return [(start + timedelta(days=day)).isoformat() for day in range((stop - start).days + 1)]


def build_live():
    releases = []
    covered_intervals = 0
    scored_intervals = 0
    for path in sorted((DATA / "forward").glob("????-??-??.forecast.json")):
        source = path.read_bytes()
        forecast = read("forward/" + path.name)
        d = date.fromisoformat(forecast["target"])
        cutoff = datetime.combine(d - timedelta(days=1), time(12), OSLO)
        origin = datetime.fromisoformat(forecast["origin"])
        assert forecast["retrospective"] is False and origin.tzinfo and origin < cutoff
        assert path.name == f"{d}.forecast.json"
        assert all(math.isfinite(forecast["models"][name]) for name in MODELS)
        digest = sha256(source).hexdigest()
        outcome = DATA / "forward" / f"{d}.score.json"
        scored = read("forward/" + outcome.name) if outcome.exists() else None
        if scored:
            assert scored["forecastSHA256"] == digest and scored["target"] == str(d)
            assert datetime.fromisoformat(scored["scoredAt"]) >= datetime.combine(d - timedelta(days=1), time(14), OSLO)
            assert math.isfinite(scored["actual"])
        if scored and forecast.get("empiricalInterval90"):
            interval = forecast["empiricalInterval90"]
            scored_intervals += 1
            covered_intervals += interval["lower"] <= scored["actual"] <= interval["upper"]
        releases.append({"date": str(d), "version": forecast.get("modelVersion"), "issuedAt": forecast["origin"], "cutoff": cutoff.isoformat(), "models": forecast["models"],
                         "actual": scored["actual"] if scored else None, "scoredAt": scored["scoredAt"] if scored else None,
                         "forecastPath": "/data/forward/" + path.name, "scorePath": "/data/forward/" + outcome.name if scored else None,
                         "sha256": digest, "estimatedRange": forecast.get("empiricalInterval90")})
    runs = [read("runs/" + p.name) for p in sorted((DATA / "runs").glob("*.json"))]
    dates = [r["date"] for r in releases]
    outcomes = [r for r in releases if r["actual"] is not None]
    stop = max([date.fromisoformat(p["target"]) for p in runs] + [date.fromisoformat(a) for a in dates] + [START])
    all_days = slugs(START, stop)
    window_days = set(all_days[-WINDOW:])
    matched = [r for r in outcomes if r["date"] in window_days and r["version"] == VERSION]
    scoreboard = [metric(matched, m) for m in MODELS]
    winners = sorted(scoreboard[:5], key=lambda row: row["mae"] if row["mae"] is not None else math.inf)
    top = winners[0] if len(matched) >= MIN_SCORED else None
    missing = [d for d in all_days if d not in dates]
    payload = {"schema": 1, "zone": "NO2", "unit": "EUR/MWh", "calendarStart": START.isoformat(), "calendarThrough": stop.isoformat(),
               "windowCalendarDays": WINDOW, "minimumForLeader": MIN_SCORED, "eligibleWindowDates": len(window_days),
               "issued": len(releases), "scored": len(outcomes), "pending": len(releases) - len(outcomes), "missing": missing,
               "rangeCoverage": {"covered": covered_intervals, "scored": scored_intervals},
               "latest": releases[-1] if releases else None, "lastCompletedRun": runs[-1] if runs else None,
               "recentRuns": runs[-14:][::-1], "leader": top, "metrics": scoreboard, "releases": releases,
               "benchmark": "Gjennomsnittet for forrige leveringsdøgn i norsk tid, som allerede er klarert, fryst ved hver utstedelse.",
               "ranking": "Lavest gjennomsnittlig absoluttfeil over felles fremoverutfall de siste 90 datoene, fra prognosene med dagens innstillinger. Det kreves minst 30 kontrollerte datoer for å utpeke en leder.",
               "coverageRule": "Hver dato fra første offentlige utstedelse til siste planlagte måldato teller, også utstedelser som mangler. Utfall som ikke er klare, forblir synlige."}
    (DATA / "live-scorecard.json").write_text(embedded(payload) + "\n")
    with (DATA / "forward-evaluation.csv").open("w", newline="") as stream:
        cols = ["date", "issuedAt", "actual", "scoredAt", "sha256", *MODELS]
        writer = csv.DictWriter(stream, fieldnames=cols)
        writer.writeheader()
        for row in releases:
            writer.writerow({**{k: row[k] for k in cols if k in row}, **row["models"]})
    return payload
