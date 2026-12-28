"""Score the reference models, calibrated intervals and a stronger flexible-load rule on matched days."""
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
import gzip
import json
from math import erf, sqrt
from random import Random
from statistics import fmean
import sys
from zoneinfo import ZoneInfo

from ui import DATA, ROOT, card, day, disclosure, e, href, linkrow, snum, table
sys.path.insert(0, str(ROOT))
from research.regional.combination_rules import LABELS, MODELS
from research.regional.reference_model import conformal_margin
from research.regional.lab_records import counted

ZONES = ("NO1", "NO2", "NO3", "NO4", "NO5")
REFERENCES = {"ols": "OLS-referanse", "olsFresh": "OLS med ferske områdepriser", "previousDay": "Forrige døgn", "naive": "Naiv referanse"}
NAMES = {**LABELS, **REFERENCES}
PLAIN = {"previousDay": "forrige døgn", "naive": "naiv referanse"}
OSLO = ZoneInfo("Europe/Oslo")
STUDY = {}


def rating(skill):
    """The owner's scale for the reduction in MAE against a reference, in per cent."""
    for floor, label in ((30, "Svært bra"), (20, "Bra"), (10, "Lovende"), (5, "Moderat"), (0, "Begrenset"), (-20, "Svak")):
        if skill >= floor:
            return label
    return "Svært svak"


def block_interval(daily, seed=171, draws=2500, block=7):
    """Mean and 95 % interval from resampling blocks of consecutive days. None marks a calendar day without a value,
    so a block never joins the days on either side of a gap."""
    count = sum(v is not None for v in daily)
    if count < block:
        return None
    rng, starts, means = Random(seed), len(daily) - block + 1, []
    for _ in range(draws):
        sample = []
        while len(sample) < count:
            start = rng.randrange(starts)
            sample += [v for v in daily[start:start + block] if v is not None]
        means.append(fmean(sample[:count]))
    means.sort()
    return [round(means[int(draws * 0.025)], 4), round(means[int(draws * 0.975) - 1], 4)]


def archive_rows():
    """{day: row} for the days in the eSett archive that have all five area prices."""
    with (DATA / "regional-daily-latest.csv").open(newline="") as source:
        return {r["date"]: r for r in csv.DictReader(source) if all(r[z] for z in ZONES)}


def naive_reference():
    """The standard naive forecast: yesterday's local price for Tuesday to Friday, the price a week earlier otherwise."""
    prices = archive_rows()
    out = {}
    for tag in prices:
        day_ = date.fromisoformat(tag)
        earlier = prices.get(str(day_ - timedelta(days=1 if day_.weekday() in (1, 2, 3, 4) else 7)))
        try:
            out.update({(tag, z): float(earlier[z]) for z in ZONES})
        except (TypeError, ValueError):
            continue  # a missing or empty day leaves the reference out for that delivery, nothing else
    return out


def dm_p(daily, lag=7):
    """Two-sided Diebold-Mariano p-value for a zero mean loss difference, with a Newey-West variance.
    None marks a calendar day without a value, so the lags follow the calendar across a gap."""
    values = [v for v in daily if v is not None]
    n = len(values)
    if n <= lag:
        return None
    mean = fmean(values)
    gap = [None if v is None else v - mean for v in daily]
    gamma = [sum(a * b for a, b in zip(gap[k:], gap) if a is not None and b is not None) / n for k in range(lag + 1)]
    variance = (gamma[0] + 2 * sum((1 - k / (lag + 1)) * gamma[k] for k in range(1, lag + 1))) / n
    return round(1 - erf(abs(mean) / sqrt(2 * variance)), 4) if variance > 0 else None


def matched_rows(individual):
    """One row per delivery day and area where the seven models, both OLS references and the outcome exist."""
    with (DATA / "reference-backtest.csv").open(newline="") as source:
        replay = {(r["delivery"], r["zone"]): r for r in csv.DictReader(source)}
    rows = {}
    with gzip.open(DATA / "model-lab-backtest.csv.gz", "rt") as source:
        for r in csv.DictReader(source):
            rows[r["delivery"], r["zone"]] = {"actual": float(r["actual"]), "previousDay": float(r["previousDayMarket"]),
                                              **{m: float(r[m]) for m in MODELS}}
    for r in individual["records"]:
        if counted(r):
            for z in ZONES:
                rows[r["target"], z] = {"actual": r["actuals"][z], **{m: r["zones"][z][m] for m in MODELS}}
    out, naive = defaultdict(dict), naive_reference()
    for (delivery, zone), row in rows.items():
        ref = replay.get((delivery, zone))
        if ref:
            row.setdefault("previousDay", float(ref["previousDay"]))
            out[delivery][zone] = {**row, "ols": float(ref["ols"]), "olsFresh": float(ref["olsFresh"]), "naive": naive.get((delivery, zone))}
    return {d: z for d, z in sorted(out.items()) if len(z) == len(ZONES)}, replay


def summary(days, models=(*REFERENCES, *MODELS)):
    """MAE, bias, skill and win share against the previous day for every model over the given days."""
    cells = [row for zones in days.values() for row in zones.values()]
    base = fmean(abs(r["previousDay"] - r["actual"]) for r in cells)
    # The naive reference is scored where its input price exists. The other columns always use every area-day.
    known = [r for r in cells if r.get("naive") is not None]
    naive = fmean(abs(r["naive"] - r["actual"]) for r in known) if known else None
    out = {}
    for m in models:
        scored = known if m == "naive" else cells
        if not scored:
            continue
        errors = [r[m] - r["actual"] for r in scored]
        mae = fmean(abs(x) for x in errors)
        wins = sum(abs(x) < abs(r["previousDay"] - r["actual"]) - 1e-8 for x, r in zip(errors, scored))
        out[m] = {"mae": round(mae, 4), "bias": round(fmean(errors), 4), "skillVsPreviousDay": round(100 * (1 - mae / base), 2),
                  "rmae": round(fmean(abs(r[m] - r["actual"]) for r in known) / naive, 4) if naive else None,
                  "winShareVsPreviousDay": None if m == "previousDay" else round(wins / len(scored), 4)}
    return {"days": len(days), "areaDays": len(cells), "naiveAreaDays": len(known), "from": min(days), "through": max(days), "models": out}


def paired(days, model, reference):
    # One value per calendar day from the first to the last, None where the day or the reference is missing.
    daily, at, last = [], date.fromisoformat(min(days)), date.fromisoformat(max(days))
    while at <= last:
        zones = days.get(str(at), {})
        known = zones and all(r.get(reference) is not None for r in zones.values())
        daily.append(fmean(abs(r[reference] - r["actual"]) - abs(r[model] - r["actual"]) for r in zones.values()) if known else None)
        at += timedelta(days=1)
    values = [v for v in daily if v is not None]
    return {"model": model, "reference": reference, "days": len(values), "gain": round(fmean(values), 4) if values else None,
            "interval95": block_interval(daily), "dmP": dm_p(daily)}


def calibrated_intervals(known=3, window=90, minimum=30):
    """Rolling conformal widening of P10 to P90, using only outcomes known three days before delivery."""
    with gzip.open(DATA / "model-lab-backtest.csv.gz", "rt") as source:
        rows = list(csv.DictReader(source))
    out = {}
    for m in ("quantile_forest", "chronos_bolt"):
        raw, fixed, width, wider = [], [], [], []
        for z in ZONES:
            scores = []
            for i, r in enumerate(x for x in rows if x["zone"] == z):
                lo, hi, y = float(r[m + "_p10"]), float(r[m + "_p90"]), float(r["actual"])
                seen = scores[max(0, i - known + 1 - window):max(0, i - known + 1)]
                if len(seen) >= minimum:
                    margin = max(0.0, conformal_margin(seen))
                    raw.append(lo <= y <= hi)
                    fixed.append(lo - margin <= y <= hi + margin)
                    width.append(hi - lo)
                    wider.append(hi - lo + 2 * margin)
                scores.append(max(lo - y, y - hi))
        out[m] = {"areaDays": len(raw), "coverage80": round(fmean(raw), 4), "calibratedCoverage80": round(fmean(fixed), 4),
                  "meanWidth": round(fmean(width), 3), "calibratedMeanWidth": round(fmean(wider), 3)}
    return {"windowDays": window, "knownLagDays": known, "minimumScores": minimum, "models": out}


def flex_rule(days=28, hours=4):
    """Cost of running in the four hours that were cheapest on average over the previous 28 days."""
    profile = defaultdict(dict)
    with gzip.open(DATA / "spot-intervals.csv.gz", "rt") as source:
        for r in csv.DictReader(source):
            if r["delivery_start_utc"] >= "2025-10-01":
                local = datetime.fromisoformat(r["delivery_start_utc"].replace("Z", "+00:00")).astimezone(OSLO)
                profile[local.date()].setdefault(local.hour, []).append(float(r["eur_mwh"]))
    actual = defaultdict(dict)
    with gzip.open(DATA / "flex-schedules.csv.gz", "rt") as source:
        for r in csv.DictReader(source):
            actual[r["date"]].setdefault(int(r["hourOslo"][11:13]), float(r["actualEurPerMwh"]))
    with (DATA / "flex-daily.csv").open(newline="") as source:
        model = {r["date"]: float(r["ensembleCostEur"]) for r in csv.DictReader(source)}
    costs, savings = [], []
    for tag, prices in sorted(actual.items()):
        target = date.fromisoformat(tag)
        history = defaultdict(list)
        for back in range(1, days + 1):
            for hour, values in profile.get(target - timedelta(days=back), {}).items():
                history[hour].append(fmean(values))
        # A clock-change day can lack hour 02, so only hours that exist on the delivery day can be chosen.
        ranked = sorted((h for h in history if h in prices), key=lambda h: (fmean(history[h]), h))[:hours]
        if len(ranked) < hours:
            raise ValueError("Timeprofilen for fleksibelt forbruk er ufullstendig for " + tag)
        costs.append(fmean(prices[h] for h in ranked))
        savings.append(costs[-1] - model[tag])
    return {"lookbackDays": days, "hours": hours, "days": len(costs), "meanCostEurPerMwh": round(fmean(costs), 4),
            "modelSavingEurPerMwh": round(fmean(savings), 4), "ci95EurPerMwh": block_interval(savings)}


def prospective(replay):
    """Dated reference receipts, scored against the first regional settlement or the eSett archive."""
    records = []
    for path in sorted((DATA / "reference").glob("????-??-??.reference.forecast.json")):
        issue = json.loads(path.read_bytes())
        tag = issue["target"]
        score = DATA / "regional" / (tag + ".regional.score.json")
        actual = ({z: v["actual"] for z, v in json.loads(score.read_bytes())["zones"].items()} if score.exists()
                  else {z: float(replay[tag, z]["actual"]) for z in ZONES} if (tag, "NO1") in replay else {})
        records.append({"target": tag, "origin": issue["origin"], "forecastPath": "/data/reference/" + path.name,
                        "zones": {z: issue["zones"][z]["forecast"] for z in ZONES}, "actuals": actual})
    settled = [r for r in records if r["actuals"]]
    result = {"issuedDays": len(records), "settledDays": len(settled), "records": records}
    if settled:
        result["mae"] = round(fmean(abs(r["zones"][z] - r["actuals"][z]) for r in settled for z in ZONES), 4)
        prior = [abs(float(replay[r["target"], z]["previousDay"]) - r["actuals"][z]) for r in settled for z in ZONES if (r["target"], z) in replay]
        result["previousDayMae"] = round(fmean(prior), 4) if prior else None
    return result


def reference_study(individual, later):
    days, replay = matched_rows(individual)
    test = {d: z for d, z in days.items() if later["from"] <= d <= later["through"]}
    if len(test) != later["days"]:
        raise ValueError("OLS-referansen må dekke hele den senere testperioden")
    ordered = list(days)
    best = min(MODELS, key=lambda m: summary(test)["models"][m]["mae"])
    study = {"type": "reference_model_comparison", "unit": "EUR/MWh",
             "note": "Replay on the current eSett archive. The OLS reference uses inputs available at issue. "
                     "OLS with fresh area prices and the previous day need the area auction price of the day before delivery.",
             "later": summary(test), "rolling": {str(n): summary({d: days[d] for d in ordered[-n:]}) for n in (30, 90, 365)},
             "paired": [paired(test, "ols", "previousDay"), paired(test, "ols", best), paired(test, "olsFresh", "previousDay"),
                        paired(test, "ols", "naive")],
             "intervals": calibrated_intervals(), "flexibleLoad": flex_rule(), "prospective": prospective(replay)}
    (DATA / "reference-scorecard.json").write_text(json.dumps(study, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    STUDY.clear()
    STUDY.update(study)
    return study


def pct(v):
    return ("+" if v > 0 else "") + snum(v, 1) + " %"


def results_table(period, names=NAMES):
    scores = period["models"]
    order = sorted(scores, key=lambda m: scores[m]["mae"])
    return table(["Modell", "MAE · EUR/MWh", "Mot forrige døgn", "Mot naiv referanse", "Seiersandel", "Systematisk feil", "Vurdering"],
                 [[names[m], snum(s["mae"], 2), pct(s["skillVsPreviousDay"]) if m != "previousDay" else "Referanse",
                   "Referanse" if m == "naive" else "" if s["rmae"] is None else pct(100 * (1 - s["rmae"])),
                   snum(100 * s["winShareVsPreviousDay"], 1) + " %" if m not in PLAIN else "",
                   ("+" if s["bias"] > 0 else "") + snum(s["bias"], 2),
                   rating(s["skillVsPreviousDay"]).replace(" ", "\u00a0") if m not in PLAIN else "Referanse"] for m in order for s in [scores[m]]])


def gain_sentence(p, names=NAMES):
    """One paired comparison in words: the gain, its block-bootstrap interval and the Diebold-Mariano p-value."""
    against = PLAIN.get(p["reference"], names[p["reference"]])
    if not p["interval95"]:
        return f'for få døgn til å sammenligne med {against}'
    low, high = p["interval95"]
    # Certain only when the interval excludes zero and the test, where there is one, agrees.
    sure = "" if (low > 0 or high < 0) and (p.get("dmP") is None or p["dmP"] < 0.05) else ", ikke statistisk sikkert"
    test = "" if p.get("dmP") is None else ", p < 0,001" if p["dmP"] < 0.001 else f', p = {snum(p["dmP"], 3)}'
    return (f'{snum(abs(p["gain"]), 2)} EUR/MWh {"lavere" if p["gain"] > 0 else "høyere"} feil enn {against} '
            f'(95 % {snum(low, 2)} til {snum(high, 2)} i gevinst{sure}{test})')


NAIVE_NOTE = ('Naiv referanse er lokal pris i går for tirsdag til fredag og samme dag uken før ellers, hentet fra eSett i ettertid. '
              'Kolonnen mot den er 1 minus relativ MAE.')


def naive_note(period):
    """The definition of the naive reference, and its coverage when a price it needs is missing."""
    if period["naiveAreaDays"] == period["areaDays"]:
        return NAIVE_NOTE
    return NAIVE_NOTE + f' Den dekker {snum(period["naiveAreaDays"], 0)} av {snum(period["areaDays"], 0)} områdedøgn.'
P_NOTE = 'p er fra en Diebold–Mariano-test.'


def span(period):
    return f'{day(period["from"])} til {day(period["through"])} · {period["days"]} døgn'


def reference_card(study):
    later, rolling, live = study["later"], study["rolling"], study["prospective"]
    gain = {(p["model"], p["reference"]): p for p in study["paired"]}
    against_best = next(p for p in study["paired"] if p["model"] == "ols" and p["reference"] not in PLAIN)
    body = ('<p>OLS-referansen estimeres på nytt hver dag på de siste 365 døgnene. Den bruker lokal eSett-pris 3, 4 og 7 døgn før levering, '
            'klarert NO2-pris 1 og 2 døgn før levering og ukedag. Alt er tilgjengelig ved utstedelse.</p>'
            + results_table(later)
            + '<p class="hint">Positiv prosent betyr lavere feil enn referansen. Systematisk feil er prognose minus faktisk pris. '
              f'OLS-referansen har {e(gain_sentence(against_best))}, {e(gain_sentence(gain["ols", "previousDay"]))} og {e(gain_sentence(gain["ols", "naive"]))}. '
              + naive_note(later) + ' ' + P_NOTE + ' '
              'OLS med ferske områdepriser, forrige døgn og naiv referanse krever områdeprisen fra auksjonen dagen før, som TeraLab ikke har en åpent lisensiert kilde til for alle fem områdene.</p>')
    order = sorted(later["models"], key=lambda m: later["models"][m]["mae"])
    body += disclosure("Rullerende 30, 90 og 365 døgn", table(
        ["MAE · EUR/MWh", *[f'Siste {n} døgn' for n in rolling]],
        [[NAMES[m], *[snum(rolling[n]["models"][m]["mae"], 2) for n in rolling]] for m in order])
        + '<p class="hint">Til og med ' + e(day(rolling["30"]["through"])) + '. Døgn der alle modellene og utfallet finnes. OLS-tallene er tilbakeregnet, og de sju modellene er historiske til 5. des. 2026 og daterte prognoser etter det.</p>')
    if live["settledDays"]:
        state = (f'{live["settledDays"]} avregnede døgn · MAE {snum(live["mae"], 2)} EUR/MWh'
                 + (f' mot {snum(live["previousDayMae"], 2)} for forrige døgn' if live.get("previousDayMae") else ""))
    elif live["issuedDays"]:
        state = f'{live["issuedDays"]} utstedt · venter på første avregning'
    else:
        state = "Første daterte utgivelse kommer med neste daglige kjøring"
    body += f'<p><strong>Løpende</strong> · {e(state)}</p>'
    links = [("Alle døgn i tilbakeregningen", "/data/reference-backtest.csv"), ("Resultatkort", "/data/reference-scorecard.json"), ("Forskningsmodeller", "/forecasts/research-models/")]
    if live["records"]:
        links.append(("Siste daterte OLS-prognose", live["records"][-1]["forecastPath"]))
    return card("Referansemodeller", body + linkrow(links), span(later) + " · Fem prisområder", anchor="reference-models")


def interval_table(study):
    box = study["intervals"]
    return ("<h3>Kalibrert</h3>" + table(
        ["Modell", "Innenfor P10–P90", "Etter kalibrering", "Bredde · EUR/MWh", "Bredde etter kalibrering"],
        [[LABELS[m], snum(100 * s["coverage80"], 1) + " %", snum(100 * s["calibratedCoverage80"], 1) + " %",
          snum(s["meanWidth"], 2), snum(s["calibratedMeanWidth"], 2)] for m, s in box["models"].items()])
        + f'<p class="hint">Rullerende konform kalibrering: intervallet utvides med 80-prosentilen av bommene de siste {box["windowDays"]} døgnene '
          f'som var kjent {box["knownLagDays"]} døgn før levering. Samme døgn i begge kolonner.</p>')


def overview(study):
    """Short result overview for the research page."""
    later = study["later"]
    return ('<section class="research-result"><header class="major"><h2 id="resultatoversikt">Resultatoversikt for fem prisområder</h2><p>'
            + e(span(later)) + '. Lavere MAE er bedre.</p></header>' + results_table(later)
            + '<p class="hint">Vurderingen følger reduksjonen i MAE mot lokal pris fra forrige døgn. ' + naive_note(later) + '</p>'
            + href("Referansemodeller, rullerende vinduer og løpende resultater", "/forecasts/model-portfolios/#reference-models") + '</section>')
