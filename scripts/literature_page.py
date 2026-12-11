"""A living review of published research on day-ahead price forecasts, kept apart from TeraLab's own results.

The evidence lives in dist/data/research-literature.json. Each review updates that file; this page only renders it.
"""
from statistics import median

from ui import CORAL, DARKBLUE, GREEN, GREY, bars, card, day, disclosure, e, figure, full, head, href, linkrow, major, pairs, read, snum, table

ROUTE = "/research/literature/"
DATAFILE = "research-literature.json"
# The Nord Pool 2016–2018 test set that Lago et al. (S01) and Olivares et al. (S03) share: ensemble MAE in EUR/MWh.
NP_MAE = [("LEAR · Lago", "S01", 1.738), ("DNN · Lago", "S01", 1.667), ("LEARx · Olivares", "S03", 1.74),
          ("DNN · Olivares", "S03", 1.68), ("NBEATSx · Olivares", "S03", 1.58)]


def gain(model_error, naive_error):
    """Relative improvement over the naive forecast in percent: 1 - model error / naive error."""
    return 100 * (1 - model_error / naive_error)


def label(study):
    """'Chomon og Ziel (2026)' -> 'Chomon 2026'."""
    name = study["short"].split()[0].rstrip(",")
    return name + " " + study["short"].rsplit("(", 1)[-1].rstrip(")")


def literature():
    lit = read(DATAFILE)
    studies = {s["id"]: s for s in lit["studies"]}
    link = lambda sid: href(studies[sid]["short"], studies[sid]["url"], "textlink", True)
    independent = set(lit["independentSubset"])
    cross = sorted(((row, gain(row["modelError"], row["naiveError"])) for row in lit["crossStudy"]), key=lambda item: -item[1])
    gains = [g for _, g in cross]
    zones = lit["zones"]
    local = [gain(z["lassoMae"], z["naiveMae"]) for z in zones]
    linked = [gain(z["networkLassoMae"], z["naiveMae"]) for z in zones]
    search = lit["search"]

    overall = figure("Forbedring mot naiv prognose",
                     bars([(label(studies[row["study"]]), [(g, CORAL if row["study"] in independent else GREY)]) for row, g in cross],
                          "% lavere MAE", marker=(median(gains), f"Median {snum(median(gains), 0)} %")),
                     "Prosent lavere MAE for LEAR og LASSO enn studiens egen naive prognose. Ett estimat per studie.",
                     [("Uavhengig estimat", CORAL), ("Samme modeller som Lago, eller ikke LEAR alene", GREY)])
    findings = card("Hovedfunn", pairs([
        ("LEAR og LASSO mot naiv prognose", f"{snum(min(gains), 0)}\u2060–\u2060{snum(max(gains), 0)}\u00a0%"),
        ("Samme metode i NO1–NO5", f"{snum(min(local), 0)}\u2060–\u2060{snum(max(local), 0)}\u00a0%"),
        ("Nevrale nett mot LEAR", "1\u2060–\u206012\u00a0%"),
        ("Snitt av modeller mot beste enkeltmodell", "3\u2060–\u206011\u00a0%"),
    ]) + '<p class="hint">Prosent lavere MAE. Ikke testet i Norden: LightGBM, XGBoost, kvartersoppløsning, flytbasert markedskobling og magasindata.</p>')

    by_zone = figure("NO1–NO5",
                     bars([(z["zone"], [(a, CORAL), (b, GREEN)]) for z, a, b in zip(zones, local, linked)], "% lavere MAE"),
                     "Prosent lavere MAE enn naiv prognose, timepriser okt. 2023–sep. 2025. Kilde: " + link(lit["zonesSource"]) + ", preprint.",
                     [("LASSO", CORAL), ("LASSO med naboområder", GREEN)])
    zone_mae = card("Feil i EUR/MWh", table(["", "Naiv", "LASSO", "Med naboer"],
                    [[z["zone"], snum(z["naiveMae"], 1), snum(z["lassoMae"], 1), snum(z["networkLassoMae"], 1)] for z in zones])
                    + '<p class="hint">MAE per time. Lavere er bedre.</p>')

    same_data = figure("Samme testdata, ulike modeller",
                       bars([(name, [(value, DARKBLUE)]) for name, _, value in NP_MAE], "EUR/MWh", decimals=2),
                       "MAE i EUR/MWh, Nord Pool systempris 2016–2018, snitt av flere varianter. Kilder: " + link("S01") + " og " + link("S03") + ".")
    methods = card("Metodene vi bruker", table(["Metode", "Forskningen", "Vi"], [
        ["LEAR og LASSO", f"{snum(min(gains), 0)}–{snum(max(gains), 0)}\u00a0% bedre enn naiv", "Ja"],
        ["Nevrale nett", "1–12\u00a0% bedre enn LEAR", "Ja"],
        ["Snitt av modeller", "3–11\u00a0% bedre enn beste enkeltmodell", "Ja"],
        ["LightGBM, XGBoost, CatBoost", "Ikke testet i Norden", "Ja"],
        ["Kvantilregresjon", "Ingen nordiske tall", "Ja"],
        ["Vær og hydrologi", "Bare kvalitative funn", "Vær"],
    ]))

    kinds = {"Fagfellevurdert, bare sammendraget lest": "Fagfellevurdert"}
    all_studies = disclosure(f"Alle {len(studies)} studiene", table(["Studie", "Marked", "Periode", "Type"],
        [[href(s["short"], s["url"], "textlink", True), e(s["market"]), e(s["period"]), e(kinds.get(s["status"], s["status"]))] for s in lit["studies"]],
        safe=True))
    about = disclosure("Om oversikten", pairs([
        ("Sist søkt", day(lit["searched"])),
        ("Søk", str(search["queries"])),
        ("Funnet, åpnet, tatt med", f'{search["identified"]}, {search["opened"]}, {search["included"]}'),
        ("Oppdateres", lit["frequency"].lower()),
        ("Neste gjennomgang", day(lit["nextReview"])),
    ]) + '<p class="hint">Tallene er hentet fra studiene og ikke slått sammen til ett estimat, fordi studiene bruker ulike naive referanser og ikke oppgir usikkerhet. '
        "TeraLabs egne resultater står på egne sider.</p>"
        + linkrow([("Last ned oversikten (JSON)", "/data/" + DATAFILE), ("Våre egne prognoseresultater", "/research/")]))

    body = (head("Forskning på prisprognoser.", "Hva publiserte studier finner om prognoser for døgnmarkedet i Norden. Tallene er fra forskningen, ikke fra våre modeller.")
            + '<div class="start-grid">' + overall + findings + "</div>"
            + major("Norske prisområder") + '<div class="start-grid">' + by_zone + zone_mae + "</div>"
            + major("Metodene") + '<div class="cols">' + same_data + methods + "</div>"
            + all_studies + about)
    full(ROUTE, "Forskning på prisprognoser for strøm",
         "Hva forskningen finner om prisprognoser for døgnmarkedet i Norden og NO1–NO5, i grafer og korte tabeller. Holdt adskilt fra TeraLabs egne resultater.",
         '<div class="wrap content">' + body + "</div>")
