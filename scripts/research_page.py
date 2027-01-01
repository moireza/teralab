"""Score the research models on their replay and their dated issues, and render their page."""
import csv
from datetime import date, timedelta
import json
from statistics import fmean

from ui import DATA, card, day, disclosure, e, full, head, href, linkrow, snum, table
from reference_page import NAMES as KNOWN_NAMES, PLAIN, P_NOTE, archive_rows, gain_sentence, matched_rows, naive_note, naive_reference, pct, paired, results_table, span, summary
from research.regional.combination_rules import MODELS

PATH = "/forecasts/research-models/"
ZONES = ("NO1", "NO2", "NO3", "NO4", "NO5")
NAMES = {**KNOWN_NAMES, "lear": "LASSO-autoregresjon", "scar": "Sesongkomponent", "factor": "Timeprisfaktorer", "gam": "Additiv modell", "vst": "Normalisert autoregresjon"}
BAND = "Kvantilsnitt"
METHODS = [
    ("LASSO-autoregresjon", "Regresjon med automatisk variabelutvalg på prisene i alle fem områdene. Snitt av fire kalibreringsvinduer fra 8 uker til 4 år.", 0),
    ("Sesongkomponent", "Prisen deles i en langsom sesongkomponent, som holdes på siste verdi, og et kortsiktig avvik som følger en autoregresjon.", 1),
    ("Timeprisfaktorer", "Fem faktorer fra de 24 timeprisene i NO2 gir døgnprisen. De andre områdene legger til sin egen prisforskjell mot NO2.", 2),
    ("Additiv modell", "Glatte effekter av årstid, siste lokale pris og siste NO2-auksjon, pluss ukedagstype. Prognosen er medianen fra en kvantilregresjon på effektene.", 3),
    ("Normalisert autoregresjon", "Prisene gjøres om til normalfordelte verdier med sin egen empiriske fordeling de siste 730 døgnene, og en enkel autoregresjon med ukedager prognoserer dem.", 5),
    (BAND, "P10, median og P90 fra en kvantilregresjon på de tre første punktprognosene de siste 182 døgnene.", 4),
]
SOURCES = [
    ("Lago mfl. (2021), Applied Energy", "https://doi.org/10.1016/j.apenergy.2021.116983"),
    ("Nowotarski og Weron (2016), Energy Economics", "https://doi.org/10.1016/j.eneco.2016.05.009"),
    ("Raviv mfl. (2015), Energy Economics", "https://doi.org/10.1016/j.eneco.2015.05.014"),
    ("Gaillard mfl. (2016), International Journal of Forecasting", "https://doi.org/10.1016/j.ijforecast.2015.12.001"),
    ("Nowotarski og Weron (2015), Computational Statistics", "https://doi.org/10.1007/s00180-014-0523-0"),
    ("Uniejewski mfl. (2018), IEEE Transactions on Power Systems", "https://doi.org/10.1109/TPWRS.2017.2734563"),
]


def pinball(actual, forecast, quantile):
    return max(quantile * (actual - forecast), (quantile - 1) * (actual - forecast))


def intervals(rows):
    """Coverage, width and pinball loss of P10 to P90 on the area-days where the interval exists."""
    cells = [(float(r["actual"]), *(float(r["qra_" + q]) for q in ("p10", "p50", "p90"))) for r in rows if r["qra_p10"]]
    if not cells:
        return None
    return {"areaDays": len(cells), "coverage80": round(fmean(low <= y <= high for y, low, _, high in cells), 4),
            "meanWidth": round(fmean(high - low for _, low, _, high in cells), 3),
            "medianMae": round(fmean(abs(mid - y) for y, _, mid, _ in cells), 4),
            "pinball": round(fmean(pinball(y, v, q) for y, *band in cells for v, q in zip(band, (0.1, 0.5, 0.9))), 4)}


def settlement(archive, naive):
    """{day: {zone: row}} with the outcome and the two plain references, from the eSett archive alone.
    The replay needs every model input, so one missing day in the archive can stop it for years. The outcome does not."""
    out = {}
    for delivery, row in archive.items():
        before = archive.get(str(date.fromisoformat(delivery) - timedelta(days=1)))
        out[delivery] = {z: {"actual": float(row[z]), "previousDay": float(before[z]) if before else None,
                             "naive": naive.get((delivery, z))} for z in ZONES}
    return out


def prospective(point, settled):
    """Dated receipts, scored once the delivery day is complete in the eSett archive."""
    records = []
    for path in sorted((DATA / "research").glob("????-??-??.research.forecast.json")):
        issue = json.loads(path.read_bytes())
        tag = issue["target"]
        actual = {z: row["actual"] for z, row in settled.get(tag, {}).items()}
        records.append({"target": tag, "origin": issue["origin"], "forecastPath": "/data/research/" + path.name,
                        "zones": issue["zones"], "actuals": actual})
    return {"issuedDays": len(records), "records": records, **live_scores(records, point, settled)}


def live_scores(records, point, days=None):
    """Accuracy of the dated forecasts. A model is scored on the receipts that hold it, so a model added later
    does not need a value in earlier receipts. The references are scored on the same settled days."""
    settled = [r for r in records if r["actuals"]]
    scores = {"settledDays": len(settled), "mae": {}, "interval": None}
    cells = [(r["zones"][z], r["actuals"][z], (days or {}).get(r["target"], {}).get(z, {})) for r in settled for z in ZONES]
    for m in point:
        errors = [abs(f[m] - y) for f, y, _ in cells if f.get(m) is not None]
        # Relative MAE on the area-days where both this model and the naive reference exist.
        shared = [(abs(f[m] - y), abs(ref["naive"] - y)) for f, y, ref in cells if f.get(m) is not None and ref.get("naive") is not None]
        if errors:
            scores["mae"][m] = {"areaDays": len(errors), "mae": round(fmean(errors), 4), "naiveAreaDays": len(shared),
                                "rmae": round(fmean(a for a, _ in shared) / fmean(b for _, b in shared), 4) if shared and any(b for _, b in shared) else None}
    for name in ("previousDay", "naive"):
        errors = [abs(ref[name] - y) for _, y, ref in cells if ref.get(name) is not None]
        if errors:
            scores["mae"][name] = {"areaDays": len(errors), "mae": round(fmean(errors), 4), "naiveAreaDays": len(errors), "rmae": None}
    band = [f["qra_p10"] <= y <= f["qra_p90"] for f, y, _ in cells if f.get("qra_p10") is not None]
    if band:
        scores["interval"] = {"areaDays": len(band), "coverage80": round(fmean(band), 4)}
    return scores


def replayed_days(replay, reference, naive, point):
    """{day: {zone: row}} for the days where every area has the outcome, both references and every point model.
    A day with a hole is left out for all models, so every comparison uses the same days."""
    out = {}
    for delivery in sorted({d for d, _ in replay}):
        cells = {}
        for z in ZONES:
            r, q = replay.get((delivery, z)), reference.get((delivery, z))
            if not r or not q or not all(r.get(m) for m in point):
                break
            cells[z] = {"actual": float(r["actual"]), "previousDay": float(q["previousDay"]), "ols": float(q["ols"]), "naive": naive.get((delivery, z)),
                        **{m: float(r[m]) for m in point}}
        else:
            out[delivery] = cells
    return out


def research_study(individual):
    with (DATA / "research-backtest.csv").open(newline="") as source:
        reader = csv.DictReader(source)
        # Every column between the outcome and the interval is a point model, so a new model needs no change here.
        point = tuple(reader.fieldnames[3:reader.fieldnames.index("qra_p10")])
        rows = list(reader)
    replay = {(r["delivery"], r["zone"]): r for r in rows}
    with (DATA / "reference-backtest.csv").open(newline="") as source:
        reference = {(r["delivery"], r["zone"]): r for r in csv.DictReader(source)}
    naive = naive_reference()
    days = replayed_days(replay, reference, naive, point)
    # The seven models are compared on their historical test days only. Their later days are dated forecasts.
    matched, _ = matched_rows(individual)
    dated = {r["target"] for r in individual["records"] if r["actuals"]}  # every dated day, from either version
    historical = {d: {z: {**row, **{m: days[d][z][m] for m in point}} for z, row in zones.items()}
                  for d, zones in matched.items() if d in days and d not in dated}
    own, everyone = (*point, "ols", "previousDay", "naive"), (*point, "ols", "previousDay", "naive", *MODELS)
    ordered = list(days)
    leader = min(point, key=lambda m: summary(days, own)["models"][m]["mae"])
    best = min(MODELS, key=lambda m: summary(historical, everyone)["models"][m]["mae"])
    def tested(pair):
        """The leader is the best of the point models on these same days, so its p-value gets a Bonferroni adjustment."""
        return pair if pair["dmP"] is None else {**pair, "dmP": round(min(1.0, pair["dmP"] * len(point)), 4), "dmAdjustedFor": len(point)}

    study = {"type": "research_model_comparison", "unit": "EUR/MWh", "pointModels": list(point),
             "note": "Retrospective replay on the current eSett and NO2 auction archives. Each forecast is cut off at the delivery days "
                     "that were public at issue, but values revised later are used as they stand today. "
                     "The dated receipts under prospective are the test against issue time.",
             "all": summary(days, own), "rolling": {str(n): summary({d: days[d] for d in ordered[-n:]}, own) for n in (30, 90)},
             "paired": [tested(paired(days, leader, r)) for r in ("previousDay", "ols", "naive")],
             "historical": summary(historical, everyone), "pairedHistorical": tested(paired(historical, leader, best)),
             "interval": intervals(rows), "prospective": prospective(point, settlement(archive_rows(), naive))}
    (DATA / "research-scorecard.json").write_text(json.dumps(study, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    return study


def research_models_page(individual):
    study = research_study(individual)
    period, rolling, live, band = study["all"], study["rolling"], study["prospective"], study["interval"]
    leader, point = study["paired"][0]["model"], study["pointModels"]
    order = sorted(period["models"], key=lambda m: period["models"][m]["mae"])
    results = (results_table(period, NAMES)
               + '<p class="hint">Tilbakeregnet på dagens prisarkiv, så senere revisjoner av eSett-prisene kan ha påvirket tallene. '
               'Positiv prosent betyr lavere feil enn referansen. Systematisk feil er prognose minus faktisk pris. '
               'Forrige døgn og naiv referanse krever områdeprisen fra auksjonen dagen før, som ikke er åpent tilgjengelig for alle områdene ved utstedelse. '
               + e(NAMES[leader]) + ' har ' + e(", ".join(gain_sentence(p, NAMES) for p in study["paired"])) + '. ' + e(naive_note(period) + ' ' + P_NOTE + f' Den er justert for at den beste av {len(point)} modeller er valgt.') + '</p>'
               + disclosure("Siste 30 og 90 døgn", table(["MAE · EUR/MWh", *[f'Siste {n} døgn' for n in rolling]],
                            [[NAMES[m], *[snum(rolling[n]["models"][m]["mae"], 2) for n in rolling]] for m in order]))
               + disclosure("Mot de sju modellene", results_table(study["historical"], NAMES)
                            + '<p class="hint">' + e(span(study["historical"])) + '. Den historiske testperioden til de sju modellene. '
                            + e(NAMES[leader]) + ' har ' + e(gain_sentence(study["pairedHistorical"], NAMES)) + '.</p>'))
    parts = [head("Forskningsmodeller.", "Fem statistiske prismodeller og et prisintervall for NO1 til NO5, estimert på nytt hver dag."),
             card("Resultater", results, span(period) + " · Fem prisområder · Tilbakeregnet", anchor="results")]
    if band:
        parts.append(card("Prisintervall", table(["Innenfor P10–P90", "Bredde · EUR/MWh", "MAE for medianen", "Områdedøgn"],
                     [[snum(100 * band["coverage80"], 1) + " %", snum(band["meanWidth"], 2), snum(band["medianMae"], 2), snum(band["areaDays"], 0)]])
                     + '<p class="hint">Et treffsikkert 80 %-intervall inneholder prisen i 80 % av døgnene. Lavere andel betyr at intervallet er for smalt.</p>', BAND, anchor="interval"))
    if live["records"]:
        latest = live["records"][-1]
        cells = [[z, *[snum(latest["zones"][z].get(m), 2) for m in point],
                  "Venter" if latest["zones"][z]["qra_p10"] is None else snum(latest["zones"][z]["qra_p10"], 2) + " til " + snum(latest["zones"][z]["qra_p90"], 2)]
                 for z in ZONES]
        parts.append(card("Levering " + day(latest["target"]), table(["Prisområde", *[NAMES[m] for m in point], "P10–P90"], cells)
                     + '<p class="hint">Utstedt før auksjonen.</p>' + linkrow([("Datert prognose", latest["forecastPath"])]),
                     "Døgnmiddel · EUR/MWh", anchor="latest"))
        if live["settledDays"]:
            scored = table(["Modell", "MAE · EUR/MWh", "Mot naiv referanse", "Områdedøgn"],
                           [[NAMES[m], snum(s["mae"], 2), "Referanse" if m in PLAIN else "" if s["rmae"] is None else pct(100 * (1 - s["rmae"])),
                             snum(s["areaDays"], 0)] for m, s in sorted(live["mae"].items(), key=lambda kv: kv[1]["mae"])])
            scored += '<p class="hint">Kolonnen mot naiv referanse bruker områdedøgnene der både modellen og referansen finnes. Referansene er hentet i ettertid.</p>'
            if live["interval"]:
                scored += (f'<p class="hint">Prisintervallet inneholdt prisen i {snum(100 * live["interval"]["coverage80"], 1)} % '
                           f'av {snum(live["interval"]["areaDays"], 0)} områdedøgn.</p>')
        else:
            scored = f'<p>{live["issuedDays"]} utstedt. Venter på første avregning.</p>'
        parts.append(card("Løpende resultater", scored, "Daterte prognoser, utstedt før auksjonen og avregnet mot eSett", anchor="live"))
    else:
        parts.append(card("Daterte prognoser", '<p>Første daterte utgivelse kommer med neste daglige kjøring.</p>', anchor="latest"))
    method = "".join(f'<p><strong>{e(name)}</strong><sup>{n + 1}</sup> · {e(text)}</p>' for name, text, n in METHODS)
    method += ('<p class="hint">Alle modellene bruker lokal eSett-pris til og med tre døgn før levering og NO2-auksjonen til og med døgnet før. '
               'Metodene er tilpasset fra timepriser til døgnpriser.</p>')
    parts.append(card("Metode", method + linkrow([("Alle døgn i tilbakeregningen", "/data/research-backtest.csv"), ("Resultatkort", "/data/research-scorecard.json"),
                                                   ("Modellkode", "https://github.com/moireza/teralab/blob/main/research/regional/research_models.py"),
                                                   ("De sju modellene", "/forecasts/model-portfolios/")]), anchor="method"))
    parts.append('<p class="hint" id="sources">Kilder: ' + " · ".join(f'{n + 1} ' + href(label, url, "textlink", True) for n, (label, url) in enumerate(SOURCES)) + '</p>')
    stamps = [r["origin"] for r in live["records"]] or [period["through"]]
    full(PATH, "Forskningsmodeller for norske strømpriser", "Statistiske prismodeller for NO1 til NO5 med daglige prognoser, prisintervall og resultater mot referansemodellene.",
         '<div class="wrap content">' + ''.join(parts) + '</div>', modified=max(stamps))
    return study
