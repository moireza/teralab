"""Publish the five-area forecast register from the original issues and settlements."""
import csv
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import math
from zoneinfo import ZoneInfo
from statistics import mean

from ui import DATA, ZONES, card, day, disclosure, e, full, head, href, linkrow, major, pairs, read, snum, table
from workspace import oslo_time


FOLDER = DATA / "regional"
LABELS = {"lear": "LASSO", "lasso": "LASSO", "xgboost": "XGBoost", "lightgbm": "LightGBM", "nbeatsx": "NBEATSx"}


def record_url(target):
    return f"/forecasts/norway/{target}/"


def price(value):
    return snum(value, 2) if value is not None else "Pending"


def regional_register():
    releases = []
    for path in sorted(FOLDER.glob("????-??-??.regional.forecast.json")):
        raw = path.read_bytes()
        issue = json.loads(raw)
        target = issue["target"]
        assert path.name == target + ".regional.forecast.json" and set(issue["zones"]) == set(ZONES)
        origin = datetime.fromisoformat(issue["origin"])
        cutoff = datetime.fromisoformat(issue["auctionCutoff"])
        assert origin.tzinfo and cutoff.tzinfo and origin < cutoff and issue["retrospective"] is False
        assert cutoff.astimezone(ZoneInfo("Europe/Oslo")).date() == date.fromisoformat(target) - timedelta(days=1)
        digest = sha256(raw).hexdigest()
        score_path = FOLDER / (target + ".regional.score.json")
        score = json.loads(score_path.read_bytes()) if score_path.is_file() else None
        if score:
            assert score["forecastSha256"] == digest and score["target"] == target and set(score["zones"]) == set(ZONES)
            assert datetime.fromisoformat(score["scoredAt"]).astimezone(ZoneInfo("Europe/Oslo")).date() > date.fromisoformat(target)
        zones = {}
        for code in ZONES:
            estimate = issue["zones"][code]
            actual = score["zones"][code]["actual"] if score else None
            values = [estimate["forecast"], estimate["availableBaseline"], *estimate["models"].values()]
            assert all(math.isfinite(v) for v in values) and (actual is None or math.isfinite(actual))
            zones[code] = {"forecast": estimate["forecast"], "benchmark": estimate["availableBaseline"],
                           "models": estimate["models"], "actual": actual}
        releases.append({"target": target, "issuedAt": issue["origin"], "cutoff": issue["auctionCutoff"],
                         "forecastPath": "/data/regional/" + path.name, "scorePath": "/data/regional/" + score_path.name if score else None,
                         "scoredAt": score["scoredAt"] if score else None, "sha256": digest, "zones": zones})
    if not releases:
        raise ValueError("The national tracker needs an issued regional forecast")
    stop = date.fromisoformat(releases[-1]["target"])
    window = [r for r in releases if r["scorePath"] and date.fromisoformat(r["target"]) > stop - timedelta(days=90)]
    metrics = {}
    for code in ZONES:
        scores = [r["zones"][code] for r in window]
        measures = []
        for model in dict.fromkeys(["ensemble", *releases[-1]["zones"][code]["models"]]):
            matched = [s for s in scores if model == "ensemble" or model in s["models"]]
            errors = [abs((s["forecast"] if model == "ensemble" else s["models"][model]) - s["actual"]) for s in matched]
            margins = [abs(s["benchmark"] - s["actual"]) - err for s, err in zip(matched, errors, strict=True)]
            wins = sum(v > 1e-8 for v in margins)
            losses = sum(v < -1e-8 for v in margins)
            measures.append({"model": model, "days": len(matched), "mae": round(mean(errors), 4) if errors else None,
                             "wins": wins, "losses": losses, "ties": len(matched) - wins - losses})
        metrics[code] = measures
    register = {"unit": "EUR/MWh", "timezone": "Europe/Oslo", "issuedDeliveries": len(releases),
                "settledDeliveries": sum(bool(r["scorePath"]) for r in releases), "windowCalendarDays": 90,
                "records": releases, "metrics": metrics}
    register["missingDeliveries"] = []
    first = date.fromisoformat(releases[0]["target"])
    issued = {r["target"] for r in releases}
    for offset in range((stop - first).days + 1):
        candidate = (first + timedelta(days=offset)).isoformat()
        if candidate not in issued:
            register["missingDeliveries"].append(candidate)
    register["leader"] = None
    if len(window) >= 30:
        ranking = []
        for name in ("ensemble", *LABELS):
            group = [m for zone in metrics.values() for m in zone if m["model"] == name and m["days"] == len(window)]
            if len(group) == len(ZONES):
                ranking.append({"model": name, "mae": round(mean(s["mae"] for s in group), 4),
                                "wins": sum(s["wins"] for s in group), "areaDays": len(ZONES) * len(window), "days":len(window)})
        if ranking:
            register["leader"] = min(ranking, key=lambda r: r["mae"])
    (DATA / "regional-scorecard.json").write_text(json.dumps(register, separators=(",", ":"), allow_nan=False) + "\n")
    with (DATA / "regional-forecasts.csv").open("w", newline="") as dest:
        writer = csv.writer(dest)
        writer.writerow(["delivery", "area", "issued_at", "forecast_eur_mwh", "benchmark_eur_mwh", "actual_eur_mwh", "absolute_error_eur_mwh", "original_sha256"])
        for release in releases:
            for code, z in release["zones"].items():
                actual = z["actual"]
                writer.writerow([release["target"], code, release["issuedAt"], z["forecast"], z["benchmark"], actual,
                                 round(abs(z["forecast"] - actual),4) if actual is not None else None, release["sha256"]])
    return register


def region_values(release):
    return table(["Price area", "Forecast", "Benchmark", "Settled"], [
        [href(code + " · " + area, "/forecasts/" + code.lower() + "/"), price(z["forecast"]),
         price(z["benchmark"]), price(z["actual"])] for code, area in ZONES.items()
        for z in [release["zones"][code]]], safe=True)


def historical_accuracy():
    study = read("regional-study.json")
    rows = []
    for code in ZONES:
        model = study["zones"][code]["metrics"]
        rows.append([code, price(model["ensemble"]["mae"]), price(model["availableBaseline"]["mae"]),
                     price(model["previousDayMarket"]["mae"])])
    return disclosure("Historical accuracy across five areas",
                      "<p>Mean absolute error in EUR/MWh. Lower is better. The same " +
                      str(study["period"]["days"]) + " test days are used for each area.</p>" +
                      table(["Area", "Ensemble", "Input-matched benchmark", "Previous-day price"], rows) +
                      "<p>The ensemble improved on its input-matched benchmark in this test. The previous-day area price had lower error in all five areas.</p>" +
                      linkrow([("Every forecast and outcome", "/data/regional-backtest.csv"), ("Full test results", "/data/regional-study.json"), ("Reproduce the models", "/downloads/regional-study.zip")]))


def national_pages(register):
    records = register["records"]
    latest = records[-1]
    for r in records:
        info = "Issued " + oslo_time(r["issuedAt"]) + " for the full local delivery day. All prices are in EUR/MWh."
        sources = [("Original forecast", r["forecastPath"])]
        if r["scorePath"]:
            sources.append(("Verified settlement", r["scorePath"]))
        title = "Norwegian electricity price forecasts for " + day(r["target"])
        body = (head(title, info) + region_values(r) + disclosure("Original records and integrity check",
                linkrow(sources) + '<p class="hash">SHA-256 · ' + e(r["sha256"]) + '</p>') +
                href("All Norwegian price forecasts", "/forecasts/"))
        full(record_url(r["target"]), title, info, '<div class="wrap content">' + body + '</div>', modified=r["scoredAt"] or r["issuedAt"])
    archive = table(["Delivery", "Published in Oslo", "Outcome"], [
        [href(day(r["target"]), record_url(r["target"])), e(oslo_time(r["issuedAt"])),
         "Verified" if r["scorePath"] else "Awaiting settlement"] for r in reversed(records)], safe=True)
    if register["missingDeliveries"]:
        archive += "<p>Missing forecast deliveries · " + e(", ".join(register["missingDeliveries"])) + "</p>"
    body = (head("Norway’s price forecasts.", "Day-ahead electricity price estimates for all five Norwegian bidding zones.") +
            card("Delivery on " + day(latest["target"]), region_values(latest),
                 "Local daily mean · EUR/MWh · Issued " + oslo_time(latest["issuedAt"])) +
            '<p class="hint space">EUR/MWh. Results use each area’s first complete eSett reference after delivery. The benchmark uses the same data available to the model.</p>' +
            linkrow([("Compare model portfolios","/forecasts/model-portfolios/"),("Dated forecast", record_url(latest["target"])), ("Download CSV","/data/regional-forecasts.csv")]) +
            disclosure("Forecast history", archive) + historical_accuracy() +
            disclosure("Model evidence and sources", '<p>Four price and calendar models use lagged area prices from eSett and the latest eligible NO2 auction. The regional forecasts use a 21-day lag for eSett inputs.</p><p>' + str(register["issuedDeliveries"]) + ' issued delivery days · ' +
                       str(register["settledDeliveries"]) + ' verified. The NO2 hourly study has a separate publication history.</p>' +
                       linkrow([("Regional scorecard", "/data/regional-scorecard.json"), ("NO2 hourly models", "/forecasts/no2/"),
                                ("Area price history", "/data/regional-daily-latest.csv"), ("Source dates", "/updates/")])))
    full("/forecasts/", "Norwegian electricity price forecasts for NO1 to NO5",
         "Track dated day-ahead power price forecasts for all five Norwegian bidding zones with model values, benchmark prices and later settlements.",
         '<div class="wrap content">' + body + '</div>', modified=latest["scoredAt"] or latest["issuedAt"])


def region_section(code, register):
    r = register["records"][-1]
    z = r["zones"][code]
    result = z["actual"]
    detail = [("Published in Oslo", oslo_time(r["issuedAt"])), ("Available benchmark", price(z["benchmark"]) + " EUR/MWh"),
              ("Verified settlement", "Pending" if result is None else price(result) + " EUR/MWh")]
    values = table(["Model", "EUR/MWh"], [(LABELS.get(name, name), price(value)) for name, value in z["models"].items() if name != "ensemble"])
    body = (card(code + " · " + day(r["target"]), '<p class="forecast-big">' + price(z["forecast"]) + ' <small>EUR/MWh</small></p>' +
                 pairs(detail) + href("Dated national record", record_url(r["target"])), "Regional ensemble · Local daily mean") +
            disclosure("Individual model forecasts", values))
    metrics = register["metrics"][code]
    if metrics[0]["days"]:
        rows = [[LABELS.get(m["model"], m["model"].capitalize()), str(m["days"]), price(m["mae"]),
                 str(m["wins"]), str(m["losses"]), str(m["ties"])] for m in metrics]
        body += card("Live results", table(["Model", "Days", "MAE, EUR/MWh", "Wins", "Losses", "Ties"], rows),
                     "Matched days in the last 90 calendar days. A win is a lower absolute error than the archived benchmark.")
    else:
        body += '<p class="hint space">Live accuracy will appear after the first matched settlement.</p>'
    return body + href("All five price areas", "/forecasts/")


def regional_area_pages(register):
    for code, area in ZONES.items():
        if code == "NO2":
            continue
        title = code + " electricity price forecast"
        description = "Track day-ahead prices in " + area + ". Compare TeraLab’s local estimates with subsequent settlement."
        body = head(title + ".",description) + region_section(code, register)
        full("/forecasts/" + code.lower() + "/", title, description, '<div class="wrap content">' + body + '</div>')
