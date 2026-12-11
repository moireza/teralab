"""A living review of published research on day-ahead price forecasts, kept apart from TeraLab's own results.

The evidence lives in dist/data/research-literature.json. Each review updates that file; this page only renders it.
"""
from statistics import median

from ui import card, day, disclosure, e, full, head, href, linkrow, major, read, snum, stats, table

ROUTE = "/research/literature/"
DATAFILE = "research-literature.json"


def gain(model_error, naive_error):
    """Relative improvement over the naive forecast in percent: 1 - model error / naive error."""
    return 100 * (1 - model_error / naive_error)


def literature():
    lit = read(DATAFILE)
    studies = {s["id"]: s for s in lit["studies"]}
    link = lambda sid: href(studies[sid]["short"], studies[sid]["url"], "textlink", True)
    cross = [(row, gain(row["modelError"], row["naiveError"])) for row in lit["crossStudy"]]
    gains = [g for _, g in cross]
    subset = [g for row, g in cross if row["study"] in lit["independentSubset"]]
    zones = lit["zones"]
    zone_gain = [gain(z["lassoMae"], z["naiveMae"]) for z in zones]
    numbered = sum(1 for s in lit["studies"] if not s["comparable"].startswith("Bakgrunn"))
    search = lit["search"]

    figures = stats([
        ("Studier", str(len(studies)), "", f"{numbered} med tall, {len(studies) - numbered} som bakgrunn"),
        ("Med NO1–NO5", "1", "studie", "Døgnmarkedet med naiv referanse"),
        ("Sist søkt", day(lit["searched"]), "", f"{search['queries']} søk, {search['included']} studier tatt med"),
        ("Neste gjennomgang", day(lit["nextReview"]), "", lit["frequency"]),
    ])

    findings = '<div class="resource-grid">' + "".join(card(title, "<p>" + e(text) + "</p>") for title, text in [
        ("LEAR og LASSO slår naive prognoser",
         f"Alle {len(gains)} estimatene vi fant, gir lavere feil enn en naiv prognose. Forbedringen er "
         f"{snum(min(gains), 0)} til {snum(max(gains), 0)} prosent, med median {snum(median(gains), 1)} prosent. "
         "Studiene bruker ulike naive referanser, så spennet er et grovt mål."),
        ("Gevinsten er mindre i Norge",
         f"Den eneste studien med NO1–NO5 i døgnmarkedet finner {snum(min(zone_gain), 0)} til {snum(max(zone_gain), 0)} "
         "prosent lavere MAE enn naiv prognose for LASSO fra oktober 2023 til september 2025. Feilen er 6 til 12 EUR/MWh, "
         "flere ganger høyere enn på Nord Pool-data fra 2016–2018."),
        ("Nevrale nett og snitt gir litt mer",
         "På Nord Pool-data fra 2016–2018 har nevrale nett (DNN) lavere feil enn LEAR i alle tre sammenligningene, med 1 til 12 prosent. "
         "Et snitt av flere varianter er 3 til 11 prosent bedre enn den beste enkeltvarianten."),
        ("Hull i forskningen",
         "Vi fant ingen studie av LightGBM, XGBoost eller CatBoost for døgnmarkedet i Norden. Ingen studie måler effekten av "
         "kvartersoppløsning fra 1. oktober 2025 eller flytbasert markedskobling fra oktober 2024, og ingen tallfester gevinsten "
         "av magasin- og tilsigsdata."),
    ]) + "</div>"

    zone_rows = [[z["zone"], snum(z["naiveMae"], 2), snum(z["lassoMae"], 2), snum(g, 1) + " %",
                  snum(z["networkLassoMae"], 2), snum(gain(z["networkLassoMae"], z["naiveMae"]), 1) + " %"]
                 for z, g in zip(zones, zone_gain)]
    zone_table = (table(["Prisområde", "Naiv prognose", "LASSO", "Forbedring", "LASSO med naboområder", "Forbedring"], zone_rows)
                  + '<p class="hint">MAE i EUR/MWh for timepriser i døgnmarkedet, oktober 2023 til september 2025. Kilde: '
                  + link(lit["zonesSource"]) + ', preprint, tabell 2. Naiv prognose: samme time dagen før, eller uken før for lørdag, '
                  'søndag og mandag. Forbedring = 1 − MAE for modellen / MAE for naiv prognose. Prisområdene har de samme dagene og er koblet, '
                  'så tallene er ikke uavhengige.</p>')

    np_rows = [
        [link("S01"), "LEAR, snitt av fire vinduer", "1,74", "0,420"],
        [link("S01"), "DNN, snitt av fire varianter", "1,67", "0,403"],
        [link("S01"), "Beste enkle LEAR", "1,95", "0,472"],
        [link("S01"), "Beste enkle DNN", "1,72", "0,415"],
        [link("S02"), "LEAR", "Ikke oppgitt", "0,482"],
        [link("S02"), "DNN med 24 utganger", "Ikke oppgitt", "0,472"],
        [link("S03"), "LEARx, snitt", "1,74", "Annen skala"],
        [link("S03"), "DNN, snitt", "1,68", "Annen skala"],
        [link("S03"), "NBEATSx-G, snitt", "1,58", "Annen skala"],
    ]
    np_table = (table(["Studie", "Modell", "MAE EUR/MWh", "rMAE"], np_rows, safe=True)
                + '<p class="hint">Nord Pool systempris, timepriser, testperiode 27. desember 2016 til 24. desember 2018. rMAE er MAE delt på MAE '
                'for samme time uken før. Olivares mfl. bruker en annen naiv referanse, så deres rMAE kan ikke sammenlignes med de andre. '
                'Marcjasz mfl. bruker de samme modellene som Lago mfl. og er ikke en uavhengig kontroll.</p>')

    cross_rows = [[link(row["study"]), e(row["estimate"]), e(row["naive"]), e(row["market"]), snum(g, 1) + " %"] for row, g in cross]
    cross_table = (table(["Studie", "Estimat", "Naiv referanse", "Marked og periode", "Forbedring"], cross_rows, safe=True)
                   + f'<p>Median {snum(median(gains), 1)} prosent over {len(gains)} estimater, spenn {snum(min(gains), 1)} til {snum(max(gains), 1)} prosent. '
                   f'Uten Marcjasz mfl. (samme modeller som Lago mfl.) og SE3-ensemblet (ikke LEAR alene) er medianen '
                   f'{snum(median(subset), 1)} prosent over {len(subset)} estimater. Alle estimatene er positive.</p>')
    pooling = disclosure("Hvorfor vi ikke slår tallene sammen til ett estimat",
                         "<p>En formell metaanalyse med tilfeldige effekter krever et usikkerhetsmål for hvert estimat. Studiene oppgir "
                         "testverdier, ikke standardfeil for forbedringen. Estimatene er heller ikke uavhengige: to studier deler modeller og "
                         "testdata, og prisområdene i samme studie deler dager. Vi fant fem ulike naive referanser, tre feilmål og seks markeder "
                         "eller perioder. Derfor viser vi spenn, median og antall positive funn, med referansen for hvert tall.</p>")

    families = table(["Metode", "Hva vi fant", "Studier", "TeraLab bruker"], [
        ["LEAR og LASSO", "Klart bedre enn naiv prognose i alle studier. I NO1–NO5 27–36 prosent lavere MAE, men bare litt bedre enn en vanlig lineær modell.", "S01–S04, S06, S07", "Ja"],
        ["Nevrale nett", "Litt bedre enn LEAR på Nord Pool-data fra 2016–2018. Ingen tall for NO1–NO5 i døgnmarkedet.", "S01–S03", "Ja"],
        ["Snitt av modeller", "Oftest bedre enn beste enkeltmodell, med 3 til 11 prosent på Nord Pool-data.", "S01, S05, S06, S10", "Ja"],
        ["LightGBM, XGBoost, CatBoost", "Ingen studie for døgnmarkedet i Norden. Én studie for neste time i NO1–NO5.", "S08", "Ja"],
        ["Kvantilregresjon", "Ingen nordiske tall. Bare oversiktsartikkel.", "S12", "Ja"],
        ["Vær og hydrologi", "Bare kvalitative funn. Magasinfyllingen forklarer prisforskjeller i NO1.", "S08, S14, S15", "Ja, vær"],
    ])

    study_rows = [[href(s["short"], s["url"], "textlink", True), e(s["status"]), e(s["market"]), e(s["period"]), e(s["result"]), e(s["comparable"])]
                  for s in lit["studies"]]
    all_studies = table(["Studie", "Status", "Marked", "Testperiode", "Hovedresultat", "Sammenlignbarhet"], study_rows, safe=True)

    method = disclosure("Slik er oversikten laget", (
        f"<p><strong>Søk.</strong> {search['queries']} søk {day(lit['searched'])} i generelt nettsøk, som fanger arXiv, MDPI, ScienceDirect og RePEc. "
        "Artiklene er åpnet direkte på arXiv, MDPI og RePEc, og DOI-ene er kontrollert mot Crossref. Google Scholar, SSRN og forlagenes egne "
        "søk ble ikke brukt direkte, så søket er systematisk, men ikke uttømmende.</p>"
        f"<p><strong>Utvalg.</strong> Omtrent {search['identified']} relevante dokumenter ble funnet og {search['opened']} åpnet. "
        f"{search['included']} er tatt med og {search['excluded']} utelatt. Vi tar med prognoser for døgnmarkedet, helst i Norden, "
        "referansestudier på Nord Pool-data og de viktigste oversiktsartiklene. Tall tas bare med når vi har sett dem i kilden. "
        "Preprints og masteroppgaver er med, men merket.</p>"
        f"<p><strong>Oppdatering.</strong> {e(lit['frequency'])}. Vi søker på nytt, legger til nye studier, bytter preprints med publiserte "
        "versjoner og kontrollerer tallene mot kilden. Neste gjennomgang er " + day(lit["nextReview"]) + ".</p>"
        "<p><strong>Skille fra våre egne tall.</strong> Tabellene her inneholder bare tall fra publisert forskning. TeraLabs egne "
        "modellresultater står på egne sider og blandes ikke inn.</p>"
        + linkrow([("Last ned hele oversikten (JSON)", "/data/" + DATAFILE), ("TeraLabs egne prognoseresultater", "/research/"),
                   ("Modellnøyaktighet i alle prisområder", "/forecasts/model-portfolios/")])))

    body = (head("Forskning på prisprognoser.",
                 "En løpende oversikt over hva forskningen finner om prognoser for døgnmarkedet, med vekt på Norden, NO1–NO5 og metodene "
                 "vi selv bruker. Tallene på denne siden kommer fra publiserte studier, ikke fra våre egne modeller.")
            + figures + major("Hva forskningen viser", "Fire funn som går igjen. Hvert tall oppgir hvilken referanse det måles mot.") + findings
            + major("NO1–NO5 i døgnmarkedet", "De eneste tallene vi fant for norske prisområder med naiv referanse.") + zone_table
            + major("Samme testdata, ulike studier", "Tre studier bruker de samme Nord Pool-dataene og kan sammenlignes direkte.") + np_table
            + major("Forbedring mot naiv prognose", "Ett estimat per studie for LEAR og LASSO, med hver studies egen naive referanse.") + cross_table + pooling
            + major("Metodene vi bruker", "Hva forskningen sier om hver metodefamilie i TeraLabs modeller.") + families
            + major("Alle studiene") + all_studies + method)
    full(ROUTE, "Forskning på prisprognoser for strøm",
         "Løpende oversikt over forskning på prisprognoser for døgnmarkedet i Norden og NO1–NO5: søk, utvalg, sammenlignbare resultater og "
         "metodene TeraLab bruker. Holdt adskilt fra TeraLabs egne resultater.",
         '<div class="wrap content">' + body + "</div>")
