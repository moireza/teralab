"""Publish the five-area forecast register from the original issues and settlements."""
import csv
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import math
from zoneinfo import ZoneInfo
from statistics import mean

from ui import AREA_CITIES, DATA, ZONES, card, day, disclosure, e, full, head, href, linkrow, major, pairs, read, snum, table
from workspace import oslo_time
from individual_forecasts import LABELS as INDIVIDUAL_LABELS, LIVE_RESULTS, MODELS, point_table, single_history, skill_text, times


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


def historical_accuracy():
    study = read("model-combinations.json")
    return disclosure("Historical accuracy across five areas",
        "<p>Skill is the percentage reduction in mean absolute error on the later dates. The issue-time benchmark uses prices available at release. The previous-day reference is recovered after delivery. MAE is in EUR/MWh.</p>"
        + single_history(study) + linkrow([("Combination study","/forecasts/model-portfolios/#combinations"),
                                          ("All model predictions","/data/model-lab-backtest.csv.gz")]))


def national_pages(register):
    records = register["records"]
    latest = records[-1]
    tracker=register["individualTracker"]
    modified = []
    for r in records:
        sources = [("Original model issue",r["forecastPath"])]
        if r["additional"]:
            sources.append(("Additional model issue",r["additional"]["forecastPath"]))
        if r["scorePath"]:
            sources.append(("Settlement",r["scorePath"]))
        title="Norwegian electricity price forecasts for "+day(r["target"])
        info="Individual estimates of the local daily mean in EUR/MWh."
        hashes='<p class="hash">Original SHA-256 · '+e(r["sha256"])+'</p>'
        if r["additional"]:
            hashes+='<p class="hash">Additional SHA-256 · '+e(r["additional"]["sha256"])+'</p>'
        actuals=table(["Verified price",*ZONES],[["EUR/MWh",*[price(r["zones"][z]["actual"]) for z in ZONES]]]) if r["scorePath"] else "<p>Awaiting the first complete settlement.</p>"
        body=(head(title,info)+point_table(r)+actuals+disclosure("Issue times and original records",times(r)+linkrow(sources)+hashes)
              +href("All Norwegian price forecasts","/forecasts/"))
        updated=max([r["scoredAt"] or r["issuedAt"]]+([r["additional"]["scoredAt"] or r["additional"]["origin"]] if r["additional"] else []), key=datetime.fromisoformat)
        modified.append(updated)
        full(record_url(r["target"]),title,info,'<div class="wrap content">'+body+'</div>',modified=updated)
    archive=table(["Delivery","Models issued","Settlement"],[
        [href(day(r["target"]),record_url(r["target"])),str(len(r["individuals"]["NO1"])),
         "Verified" if r["scorePath"] else "Pending"] for r in reversed(records)],safe=True)
    if tracker["missedAfterCutoff"]:
        archive+="<p>Incomplete model releases · "+e(", ".join(tracker["missedAfterCutoff"]))+"</p>"
    area_links=linkrow([(z+" · "+area,"/forecasts/"+z.lower()+"/") for z,area in ZONES.items()])
    body=(head("Norway’s price forecasts.","Our models estimate the daily wholesale price. Choose a price area to see where their forecasts agree.")
          +card("Delivery on "+day(latest["target"]),point_table(latest)+area_links,"Local daily mean · EUR/MWh")
          +linkrow([("Compare model accuracy",LIVE_RESULTS),("Dated forecasts",record_url(latest["target"])),
                    ("Download model CSV","/data/individual-price-forecasts.csv")])
          +disclosure("How are forecasts verified?",times(latest)+f'<p>Each forecast is fixed before the auction. We compare it with the first complete eSett reference after delivery. A live leader needs {tracker["minimumDaysForLeader"]} matched days across all models and five areas.</p>'
                      +linkrow([("Latest dated record",record_url(latest["target"])),("eSett Open Data","https://opendata.esett.com/")]))
          +disclosure("Forecast history",archive)+historical_accuracy()
          +disclosure("Methods and data",linkrow([("Individual live scorecard","/data/individual-price-scorecard.json"),
                             ("Model combinations","/forecasts/model-portfolios/#combinations"),("Data sources","/updates/")])))
    full("/forecasts/","Norwegian electricity price forecasts for NO1 to NO5",
         "Compare our open power price models for the five Norwegian bidding areas, their dates and verified outcomes.",
         '<div class="wrap content">'+body+'</div>',modified=max(modified,key=datetime.fromisoformat))


def area_title(code):
    return f"{code} electricity price forecast for {AREA_CITIES[code]}"


def area_answer(code, register):
    latest = register["records"][-1]
    values = latest["individuals"][code].values()
    date_label = day(latest["target"])
    location = f"{AREA_CITIES[code]} and the rest of {ZONES[code]}"
    if not values:
        return f"The daily wholesale price forecast for {location} is pending for {date_label}."
    spread = f"{price(min(values))} to {price(max(values))} EUR/MWh"
    answer = f"For delivery on {date_label}, our models put the daily wholesale price for {location} at {spread}."
    actual = latest["zones"][code]["actual"]
    return answer + (" Settlement is pending." if actual is None else f" The settlement reference was {price(actual)} EUR/MWh.")


def region_section(code,register):
    r=register["records"][-1]
    actual=r["zones"][code]["actual"]
    points=r["individuals"][code]
    rows=[[INDIVIDUAL_LABELS[m],price(points[m]) if m in points else "Awaiting issue"] for m in MODELS]
    result="Awaiting settlement" if actual is None else "Settled at "+price(actual)+" EUR/MWh"
    body=card(code+" · "+day(r["target"]),table(["Individual model","EUR/MWh"],rows),
              "Daily mean · "+result)
    body+=disclosure("Issue times and evidence",times(r)+linkrow([("Dated area forecasts",record_url(r["target"])),
                   ("Download individual estimates","/data/individual-price-forecasts.csv")]))
    tracker=register["individualTracker"]
    if tracker["settledDays"]:
        errors = tracker["byArea"][code]
        baseline = register["liveBenchmarkMaeByArea"][code]
        body+=card("Live accuracy",table(["Model","Skill vs issue time","MAE · EUR/MWh"],
                   [[INDIVIDUAL_LABELS[m],skill_text(errors[m],baseline),price(errors[m])] for m in MODELS]),
                   str(tracker["settledDays"])+" matched delivery days · Positive skill means lower error than the issue-time benchmark.")
    else:
        body+="<p class='hint space'>Live errors appear after the first settled delivery.</p>"
    return body+linkrow([("Dated forecast", record_url(r["target"])),("All price areas","/forecasts/"),
                         (code+" market data","/market/"+code.lower()+"/"),("National model accuracy",LIVE_RESULTS)])


def regional_area_pages(register):
    for code, area in ZONES.items():
        if code == "NO2":
            continue
        title = area_title(code)
        description = area_answer(code, register)
        body = head(title + ".",description) + region_section(code, register)
        full("/forecasts/" + code.lower() + "/", title, description, '<div class="wrap content">' + body + '</div>')
