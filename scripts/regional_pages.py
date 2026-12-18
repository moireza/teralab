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
    return snum(value, 2) if value is not None else "Venter"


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
        releases.append({"target": target, "version": issue.get("modelVersion"), "issuedAt": issue["origin"], "cutoff": issue["auctionCutoff"],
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
    return disclosure("Historisk treffsikkerhet i fem prisområder",
        "<p>Forbedringen er den prosentvise reduksjonen i gjennomsnittlig absoluttfeil (MAE) på de senere datoene. Referansen ved utgivelse bruker priser som var tilgjengelige da prognosen ble utgitt. Referansen fra dagen før hentes inn etter levering. MAE er oppgitt i EUR/MWh.</p>"
        + single_history(study) + linkrow([("Studie av modellkombinasjoner","/forecasts/model-portfolios/#combinations"),
                                          ("Alle modellprognoser","/data/model-lab-backtest.csv.gz")]))


def national_pages(register):
    records = register["records"]
    latest = records[-1]
    tracker=register["individualTracker"]
    modified = []
    for r in records:
        sources = [("Opprinnelig modellutgivelse",r["forecastPath"])]
        if r["additional"]:
            sources.append(("Tilleggsutgivelse fra modeller",r["additional"]["forecastPath"]))
        if r["scorePath"]:
            sources.append(("Avregning",r["scorePath"]))
        title="Prisprognoser for strøm i Norge for "+day(r["target"])
        info="Enkeltmodellenes anslag for lokalt døgnsnitt i EUR/MWh."
        hashes='<p class="hash">Opprinnelig SHA-256 · '+e(r["sha256"])+'</p>'
        if r["additional"]:
            hashes+='<p class="hash">Tilleggs-SHA-256 · '+e(r["additional"]["sha256"])+'</p>'
        actuals=table(["Verifisert pris",*ZONES],[["EUR/MWh",*[price(r["zones"][z]["actual"]) for z in ZONES]]]) if r["scorePath"] else "<p>Venter på første komplette avregning.</p>"
        body=(head(title,info)+point_table(r)+actuals+disclosure("Utgivelsestidspunkt og originalposter",times(r)+linkrow(sources)+hashes)
              +href("Alle prisprognoser for Norge","/forecasts/"))
        updated=max([r["scoredAt"] or r["issuedAt"]]+([r["additional"]["scoredAt"] or r["additional"]["origin"]] if r["additional"] else []), key=datetime.fromisoformat)
        modified.append(updated)
        full(record_url(r["target"]),title,info,'<div class="wrap content">'+body+'</div>',modified=updated)
    archive=table(["Levering","Modeller utgitt","Avregning"],[
        [href(day(r["target"]),record_url(r["target"])),str(len(r["individuals"]["NO1"])),
         "Verifisert" if r["scorePath"] else "Venter"] for r in reversed(records)],safe=True)
    if tracker["missedAfterCutoff"]:
        archive+="<p>Ufullstendige modellutgivelser · "+e(", ".join(tracker["missedAfterCutoff"]))+"</p>"
    area_links=linkrow([(z+" · "+area,"/forecasts/"+z.lower()+"/") for z,area in ZONES.items()])
    body=(head("Prisprognoser for Norge.","Modellene våre anslår engrosprisen per døgn. Velg et prisområde for å se hvor prognosene stemmer overens.")
          +card("Levering "+day(latest["target"]),point_table(latest)+area_links,"Lokalt døgnsnitt · EUR/MWh")
          +linkrow([("Sammenlign modellenes treffsikkerhet",LIVE_RESULTS),("Daterte prognoser",record_url(latest["target"])),
                    ("Last ned modell-CSV","/data/individual-price-forecasts.csv")])
          +disclosure("Hvordan verifiseres prognosene?",times(latest)+f'<p>Hver prognose låses før auksjonen. Vi sammenligner den med den første komplette eSett-referansen etter levering. For å bli løpende leder kreves {tracker["minimumDaysForLeader"]} sammenlignbare døgn for alle modeller og fem prisområder.</p>'
                      +linkrow([("Siste daterte post",record_url(latest["target"])),("eSett Open Data","https://opendata.esett.com/")]))
          +disclosure("Prognosehistorikk",archive)+historical_accuracy()
          +disclosure("Metode og data",linkrow([("Løpende resultatkort per modell","/data/individual-price-scorecard.json"),
                             ("Modellkombinasjoner","/forecasts/model-portfolios/#combinations"),("Datakilder","/updates/")])))
    full("/forecasts/","Prisprognoser for strøm i Norge, NO1 til NO5",
         "Sammenlign våre åpne kraftprismodeller for de fem norske prisområdene, med datoer og verifiserte utfall.",
         '<div class="wrap content">'+body+'</div>',modified=max(modified,key=datetime.fromisoformat))


def area_title(code):
    return f"Prisprognose for strøm i {code}, {AREA_CITIES[code]}"


def area_answer(code, register):
    latest = register["records"][-1]
    values = latest["individuals"][code].values()
    date_label = day(latest["target"])
    location = f"{AREA_CITIES[code]} og resten av {ZONES[code]}"
    if not values:
        return f"Prognosen for engrosprisen per døgn for {location} er ikke klar for {date_label}."
    spread = f"{price(min(values))} til {price(max(values))} EUR/MWh"
    answer = f"For levering {date_label} anslår modellene våre engrosprisen per døgn for {location} til {spread}."
    actual = latest["zones"][code]["actual"]
    return answer + (" Avregningen venter." if actual is None else f" Avregningsreferansen var {price(actual)} EUR/MWh.")


def region_section(code,register):
    r=register["records"][-1]
    actual=r["zones"][code]["actual"]
    points=r["individuals"][code]
    rows=[[INDIVIDUAL_LABELS[m],price(points[m]) if m in points else "Venter på utgivelse"] for m in MODELS]
    result="Venter på avregning" if actual is None else "Avregnet til "+price(actual)+" EUR/MWh"
    body=card(code+" · "+day(r["target"]),table(["Enkeltmodell","EUR/MWh"],rows),
              "Døgnsnitt · "+result)
    body+=disclosure("Utgivelsestidspunkt og dokumentasjon",times(r)+linkrow([("Daterte prognoser per prisområde",record_url(r["target"])),
                   ("Last ned enkeltmodellenes anslag","/data/individual-price-forecasts.csv")]))
    tracker=register["individualTracker"]
    if tracker["settledDays"]:
        errors = tracker["byArea"][code]
        baseline = register["liveBenchmarkMaeByArea"][code]
        body+=card("Løpende treffsikkerhet",table(["Modell","Forbedring mot referanse ved utgivelse","MAE · EUR/MWh"],
                   [[INDIVIDUAL_LABELS[m],skill_text(errors[m],baseline),price(errors[m])] for m in MODELS]),
                   str(tracker["settledDays"])+" sammenlignbare leveringsdøgn · Positiv forbedring betyr lavere feil enn referansen ved utgivelse.")
    else:
        body+="<p class='hint space'>Løpende feil vises etter første avregnede levering.</p>"
    return body+linkrow([("Datert prognose", record_url(r["target"])),("Alle prisområder","/forecasts/"),
                         ("Markedsdata for "+code,"/market/"+code.lower()+"/"),("Modellenes treffsikkerhet nasjonalt",LIVE_RESULTS)])


def regional_area_pages(register):
    for code, area in ZONES.items():
        if code == "NO2":
            continue
        title = area_title(code)
        description = area_answer(code, register)
        body = head(title + ".",description) + region_section(code, register)
        full("/forecasts/" + code.lower() + "/", title, description, '<div class="wrap content">' + body + '</div>')
