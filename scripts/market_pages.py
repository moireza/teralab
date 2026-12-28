"""Static Norwegian market and Nordic system pages backed by the released data."""

import csv
from datetime import date, datetime, timedelta
from functools import lru_cache

import ui
from current import current_panel, metered_now, reservoir_now

GREEN, BLUE, CORAL, GREY = ui.GREEN, ui.DARKBLUE, ui.CORAL, ui.GREY
SOURCE_NVE = "https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/"
DATA = "/data/"
GENERATION = {"hydro": "Vannkraft", "wind": "Vindkraft", "solar": "Solkraft", "thermal": "Termisk", "other": "Annet"}
SECTORS = {
    "household": "Husholdninger",
    "cabin": "Fritidsboliger",
    "primary": "Primærnæringer",
    "secondary": "Sekundærnæringer",
    "tertiary": "Tjenesteytende næringer",
}


@lru_cache(maxsize=12)
def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return tuple(csv.DictReader(stream))


def fmt(value, digits=1, unit=""):
    if value is None:
        return "Ikke tilgjengelig"
    return ui.snum(value, digits) + (" " + unit if unit else "")


MONTH_NAMES = ("januar", "februar", "mars", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "desember")
COUNTRIES = {"Denmark": "Danmark", "Finland": "Finland", "Germany": "Tyskland", "Netherlands": "Nederland", "Sweden": "Sverige",
             "United Kingdom": "Storbritannia", "Great Britain": "Storbritannia", "Norway": "Norge"}


def month(period):
    d = datetime.strptime(period, "%Y-%m")
    return f"{MONTH_NAMES[d.month - 1]} {d.year}"


def country(name):
    return COUNTRIES.get(name, name)


def area_name(m, zone):
    return ui.ZONES.get(zone) or country(m["areas"][zone]["name"])


def iso_week(label):
    year, _, week = label.partition("-W")
    return f"uke {int(week)} {year}" if week.isdigit() else label


def week_label(p):
    return f"{iso_week(p['label'])} · {ui.day(p['start'])} til {ui.day(p['end'])}"


def flow_period(m):
    """The week of the border flows. It trails the market week when their provider was unavailable."""
    end = date.fromisoformat(m["physicalExchange"]["weekEnding"])
    year, week, _ = end.isocalendar()
    return {"label": f"{year}-W{week:02}", "start": (end - timedelta(days=6)).isoformat(), "end": end.isoformat()}


def source_url(m, key):
    return next(s["url"] for s in m["sources"] if s["id"] == key)


def navigation(items):
    return (
        '<nav class="toolnav" aria-label="På denne siden">'
        + "".join(ui.href(t, url, "") for t, url in items)
        + "</nav>"
    )


def grid(*panels, cls="cols"):
    return f'<div class="{ui.e(cls)}">' + "".join(panels) + "</div>"


def section(anchor, title, desc, body):
    if anchor != "physical-flows":
        return ui.disclosure(title, '<p class="hint">'+ui.e(desc)+'</p>'+body, anchor)
    return '<section id="' + ui.e(anchor) + '">' + ui.major(title, desc) + body + "</section>"


def reservoir_panels(m, zone):
    r = m["areas"][zone]["reservoir"]
    p = m["period"]
    rows = [
        [x["date"], float(x["fillPct"]), float(x["medianPct"]) if x["medianPct"] else None]
        for x in csv_rows(ui.DATA / "reservoirs.csv")
        if x["area"] == zone
    ]
    if len(rows) != r["observations"] or rows[-1][0] != r["date"]:
        raise ValueError(f"Reservoir release and weekly archive disagree for {zone}")
    curve = ui.chart(
        "storage-history",
        "Magasinfylling over tid",
        f"{ui.snum(len(rows), 0)} ukentlige målinger fra {ui.day(rows[0][0])}. Referansen er medianen for samme ISO-uke i {p['medianStartYear']} til {p['medianEndYear']}.",
        rows,
        [(f"Fylling {zone}", GREEN), ("Sesongmedian", BLUE)],
        "% av referansekapasitet",
        [("1 år", 52), ("5 år", 261), ("Hele historikken", len(rows))],
        52,
        DATA + "reservoirs.csv",
    )
    metrics = ui.pairs(
        [
            ("Anslått lagret energi", fmt(r["storedTwh"], 2, "TWh")),
            ("Referansekapasitet", fmt(r["capacityTwh"], 2, "TWh")),
            ("Endring i fylling siste uke", fmt(r["changePp"], 2, "pp")),
            ("Sesongmedian", fmt(r["medianPct"], 1, "%")),
            ("Avvik fra sesongmedian", fmt(r["gapToMedianPp"], 2, "pp")),
            (
                "Historisk minimum til maksimum for denne uken",
                fmt(r["minPct"]) + " til " + fmt(r["maxPct"], 1, "%"),
            ),
        ]
    )
    note = '<p class="footnote rule">NVE anslår lagret energi i TWh som fyllingsgrad ganger gjeldende referansekapasitet. Anslagene for landet og for hvert prisområde beregnes hver for seg. Den historiske medianen er en tilbakeskuende referanse.</p>'
    if zone == "NO1":
        note += '<p class="footnote">Tre tidlige observasjoner overstiger 100 prosent av gjeldende referansekapasitet. Arkivet beholder dem.</p>'
    card = ui.card(
        "Vann i magasinene",
        metrics
        + note
        + ui.linkrow(
            [("NVEs metode", SOURCE_NVE), ("NVEs ukentlige data", source_url(m, "reservoirs"))]
        ),
        "Uke som slutter " + ui.day(r["date"]) + ". Endringer i fylling er oppgitt i prosentpoeng (pp).",
    )
    return grid(curve, card, cls="start-grid")


def hydrology_panels(m, zone):
    h = m["areas"][zone]["hydrology"]
    observed = ui.table(
        [
            "Energiekvivalent",
            "Siste uke, TWh",
            "Faktisk, % av normalt",
            "Prognose, TWh",
            "Prognose, % av normalt",
        ],
        [
            [
                "Nyttbart tilsig",
                fmt(h["inflowTwh"]),
                fmt(h["inflowPctNormal"], 0),
                fmt(h["forecastInflowTwh"]),
                fmt(h["forecastInflowPctNormal"], 0),
            ],
            [
                "Nedbør",
                fmt(h["precipTwh"]),
                fmt(h["precipPctNormal"], 0),
                fmt(h["forecastPrecipTwh"]),
                fmt(h["forecastPrecipPctNormal"], 0),
            ],
        ],
    )
    balance = ui.pairs(
        [
            ("Hydrologisk balanse", fmt(h["balanceTwh"], 1, "TWh")),
            ("Avvik i magasinene", fmt(h["reservoirDeviationTwh"], 1, "TWh")),
            (
                "Avvik i snø, jordfuktighet og grunnvann",
                fmt(h["snowSoilGroundwaterDeviationTwh"], 1, "TWh"),
            ),
            ("Endring i balansen siste uke", fmt(h["balanceChangeTwh"], 1, "TWh")),
        ]
    )
    during_week = (
        "NVE publiserte denne prognosen "
        + ui.day(h["published"])
        + ", i uken som slutter "
        + ui.day(h["forecastWeekEnding"])
        + ". Verdier under 0,05 TWh kan avrundes til 0,0."
    )
    observations = ui.card(
        "Rapportert uke og gjeldende prognose",
        observed
        + ui.pairs(
            [
                ("Nyttbart tilsig hittil i år", fmt(h["yearToDateInflowTwh"], 1, "TWh")),
                ("Avvik i tilsig fra normalt", fmt(h["yearToDateInflowDeviationTwh"], 1, "TWh")),
                ("Nedbør hittil i år", fmt(h["yearToDatePrecipTwh"], 1, "TWh")),
            ]
        )
        + ui.linkrow(
            [("NVEs ukesrapport", h["source"]), ("Daterte rapporter (CSV)", DATA + "hydrology-reports.csv")]
        ),
        during_week,
    )
    score = h["publishedOutlookScore"]
    check = f"I {score['n']} sammenlignbare rapporter hadde NVEs tilsigsanslag for inneværende uke en gjennomsnittlig absoluttfeil (MAE) på {fmt(score['maeTwh'], 2)} TWh, mot {fmt(score['persistenceMaeTwh'], 2)} TWh med forrige ukes verdi. Neste rapport gir det første observerte anslaget."
    return grid(
        observations,
        ui.card(
            "Hydrologisk balanse",
            balance
            + '<p class="footnote rule">'
            + ui.e(check)
            + "</p>"
            + ui.cite("Kontroller alle vurderte prognoser", DATA + "hydrology-evaluation.csv"),
            "Avvik fra sesongnormalen ved utgangen av " + ui.day(h["weekEnding"]) + ".",
        ),
    )


def metering_panels(m, zone):
    a = m["areas"][zone]["energy"]
    p = m["period"]
    daily = [[r["date"], r["generationGwh"], r["consumptionGwh"]] for r in a["daily"]]
    plot = ui.chart(
        "metered-energy",
        "Daglig målt tilbud og forbruk",
        "Energi per fullførte lokale døgn. Nettap oppgis separat.",
        daily,
        [("Produksjon", GREEN), ("Sluttforbruk", CORAL)],
        "GWh per døgn",
        [("7 d", 7), ("28 d", len(daily))],
        len(daily),
        DATA + "energy-daily.csv",
    )
    mixes = [(k, a["generationMixGwh"].get(k)) for k in GENERATION]
    total = a["generationGwh"]
    fuel_rows = [
        [GENERATION[k], fmt(v, 2), fmt(100 * v / total, 1) if v is not None and total else "Ikke tilgjengelig"]
        for k, v in mixes
    ]
    mix = ui.card(
        "Produksjonsmiks",
        ui.table(["Kilde", "GWh", "Andel, %"], fuel_rows)
        + ui.cite("Elhub, produksjon og forbruk (CSV)", DATA + "energy-by-sector.csv"),
        week_label(p),
    )
    consumption = a["consumptionMixGwh"]
    demand = ui.card(
        "Strømforbruk per sektor",
        ui.table(
            ["Kundegruppe", "GWh", "Andel, %"],
            [
                [
                    label,
                    fmt(consumption.get(k), 2),
                    fmt(100 * consumption[k] / a["consumptionGwh"])
                    if consumption.get(k) is not None and a["consumptionGwh"]
                    else "Ikke tilgjengelig",
                ]
                for k, label in SECTORS.items()
            ],
        )
        + ui.pairs(
            [
                ("Datasentre, inkludert i sluttforbruket", fmt(a["dataCentreGwh"], 2, "GWh")),
                ("Nettap, oppgitt separat", fmt(a["gridLossGwh"], 2, "GWh")),
            ]
        ),
        week_label(p),
    )
    today = a["latest"]
    latest = ui.card(
        "Siste fullførte døgn",
        ui.pairs(
            [
                ("Driftsdøgn", ui.day(today["date"])),
                ("Målt produksjon", fmt(today["generationGwh"], 2, "GWh")),
                ("Målt sluttforbruk", fmt(today["consumptionGwh"], 2, "GWh")),
                ("Strømforbruk i husholdninger", fmt(today["householdGwh"], 2, "GWh")),
                ("Strømforbruk i fritidsboliger", fmt(today["cabinGwh"], 2, "GWh")),
            ]
        )
        + ui.cite("Elhubs offentlige datakatalog", source_url(m, "elhub-public")),
        "Elhubs målere måler produksjon og sluttforbruk. Serien for fysisk kraftflyt måler nettoeksport over grensene.",
    )
    return grid(plot, latest, cls="start-grid") + '<div class="space">' + grid(mix, demand) + "</div>"


def household_panel(m, zone):
    np = m["areas"][zone]["norgespris"]
    rows = []
    for key, label in [("household", "Husholdninger"), ("cabin", "Fritidsboliger")]:
        record = np[key]
        restricted = record["includesSuppression"]
        rows.append(
            [
                label,
                "Holdt tilbake" if restricted else fmt(record["enrolled"], 0),
                fmt(record["totalMeters"], 0),
                "Holdt tilbake" if restricted else fmt(record["enrolmentPct"], 1, "%"),
            ]
        )
    return ui.card(
        "Deltakelse i Norgespris",
        ui.table(["Målergruppe", "Påmeldt", "Målere med rett til avtalen", "Andel påmeldt"], rows)
        + '<p class="footnote rule">Elhub teller strømmålere. Små grupper holdes tilbake, så en skjult gruppe har ingen publisert deltakelsesandel her.</p>'
        + ui.linkrow(
            [
                ("Påmeldingshistorikk (CSV)", DATA + "norgespris.csv"),
                ("Elhubs katalog", source_url(m, "elhub-public")),
            ]
        ),
        f"{ui.day(np['date'])}. Norgespris er den norske ordningen med fast strømpris for husholdninger og fritidsboliger.",
    )


def area_border_panel(m, zone):
    rows = m["areas"][zone]["energy"]["reportedBorders"]
    return ui.card(
        "Målt kraftutveksling per motpart",
        ui.table(
            ["Motpart", "Import, GWh", "Eksport, GWh", "Nettoeksport, GWh", "Timer"],
            [
                [
                    r["counterparty"],
                    fmt(r["importGwh"], 2),
                    fmt(r["exportGwh"], 2),
                    fmt(r["netExportGwh"], 2),
                    f"{r['intervals']}/{r['expectedIntervals']}",
                ]
                for r in rows
            ],
        )
        + '<p class="footnote rule">Positiv nettoeksport forlater det valgte området. Elhub dekker de oppgitte målerne i denne utgivelsen. Siden om kraftsystemet dekker seks fysiske grenser mot utlandet.</p>'
        + ui.linkrow(
            [
                ("Målt kraftutveksling (CSV)", DATA + "metered-exchange.csv"),
                ("Fysisk kraftflyt i Norge", "/market/system/#physical-flows"),
            ]
        ),
        week_label(m["period"]),
    )


def zone_table(m):
    rows = []
    for z in ui.ZONES:
        a = m["areas"][z]
        r = a["reservoir"]
        energy = a["energy"]
        rows.append(
            [
                ui.href(z, ui.zone_url("market", z)),
                ui.e(area_name(m, z)),
                fmt(r["fillPct"]),
                fmt(r["gapToMedianPp"]),
                fmt(energy["generationGwh"], 1),
                fmt(energy["consumptionGwh"], 1),
            ]
        )
    return ui.card(
        "Sammenlign norske prisområder",
        ui.table(
            ["Prisområde", "Region", "Fylling, %", "Avvik fra median, pp", "Produksjon, GWh", "Sluttforbruk, GWh"],
            rows,
            safe=True,
        ),
        week_label(m["period"]),
    )


def market_page(m, zone, overview=False):
    area = m["areas"][zone]
    r = reservoir_now(m, zone)
    energy = metered_now(m, zone)
    p = m["period"]
    title = "Kraftmarkedet i " + area_name(m, zone)
    parts = [
        ui.head(
            title + ".",
            "Følg magasinfylling, NVEs vannbalanse, målt produksjon og forbruk og kraftutveksling med nabolandene.",
        ),
        '<div class="subbar">'
        + ui.zones("market", zone)
        + '<div class="inline-tabs">'
        + ui.href("Områdepriser", "/market/prices/")
        + " &nbsp; "
        + ui.href("Kraftsystemet i Norge og Norden", "/market/system/")
        + " &nbsp; " + ui.href("Priser i balansemarkedet", "/market/balancing/")
        + "</div></div>",
        navigation(
            [
                ("Magasiner", "#reservoirs"),
                ("Tilsigsprognose", "#hydrology"),
                ("Produksjon og forbruk", "#metering"),
                ("Husholdninger og kraftutveksling", "#customers"),
                ("Sammenlign prisområder", "#comparison"),
            ]
        ),
        ui.stats(
            [
                ("Magasinfylling", fmt(r["fillPct"], 1), "%", ui.day(r["date"]) + " · NVE"),
                ("Anslått energi", fmt(r["storedTwh"], 2), "TWh", "Ved gjeldende referansekapasitet"),
                ("Målt produksjon", fmt(energy["generationGwh"], 1), "GWh", ui.day(energy["date"]) + " · Elhub"),
                ("Målt sluttforbruk", fmt(energy["consumptionGwh"], 1), "GWh", ui.day(energy["date"]) + " · Elhub"),
            ]
        ),
        ui.disclosure("Sjekk hos NVE",current_panel("reservoir", zone, SOURCE_NVE, "Siste magasinstatistikk fra NVE")),
        '<section id="reservoirs">' + reservoir_panels(m, zone) + "</section>",
        section(
            "hydrology",
            "Vannbalanse og tilsig",
            "NVEs rapport regner om nyttbart tilsig og nedbør til energiekvivalent.",
            hydrology_panels(m, zone),
        ),
        section(
            "metering",
            "Produksjon og forbruk",
            f"Daglige målinger går til og med {ui.day(p['meteringEnd'])}. Ukentlige sammenligninger bruker {week_label(p)}.",
            metering_panels(m, zone),
        ),
        section(
            "customers",
            "Kunder og kraftutveksling",
            "Deltakelse per måler er en telling på ett tidspunkt. Ukentlig overføring er målt energi.",
            grid(household_panel(m, zone), area_border_panel(m, zone)),
        ),
        section(
            "comparison",
            "På tvers av de fem prisområdene",
            "Sammenlign samme uke før du bytter prisområde.",
            zone_table(m),
        ),
        ui.linkrow(
            [
                (
                    "Vær i " + zone,
                    ui.zone_url("weather", zone) if zone in ui.ZONES else "/weather/no2/",
                ),
                ("Prisprognose for " + zone, ui.zone_url("forecasts", zone)),
                ("Åpne Excel-arbeidsboken", "/downloads/TeraLab.xlsx"),
                ("Kildedata og lisenser", "/data/"),
            ]
        ),
    ]
    description = "NVEs magasiner og tilsig, målt produksjon og strømforbruk i " + zone + "."
    if overview:
        title = "Norske magasiner og kraftforsyning"
        description = "Sammenlign magasinnivå, produksjon og strømforbruk i Norges fem prisområder."
        parts[0] = ui.head("Norges fem kraftmarkeder.", description)
        current = []
        for code, region in ui.ZONES.items():
            water, power = reservoir_now(m, code), metered_now(m, code)
            current.append([ui.href(code + " · " + region, ui.zone_url("market", code)),
                            fmt(water["fillPct"], 1), ui.day(water["date"]),
                            fmt(power["generationGwh"], 1), ui.day(power["date"])])
        parts.insert(1, ui.table(["Prisområde", "Magasinfylling, %", "Uke som slutter", "Produksjon, GWh", "Måledøgn"],
                                 current, safe=True))
        parts.insert(2, ui.linkrow([("Ukentlig magasinnivå (CSV)", DATA + "reservoirs.csv"), ("NVEs magasinstatistikk", SOURCE_NVE)]))
        parts.insert(3, ui.major("Sørvest-Norge", "NO2 vises under. Velg et annet prisområde for å se lokale data."))
    path = "/market/" if overview else ui.zone_url("market", zone)
    ui.full(
        path,
        title,
        description,
        '<div class="wrap content">' + "".join(parts) + "</div>",
        "Market",
    )


def physical_panel(m):
    flow = m["physicalExchange"]
    rows = flow["rows"]
    values = [
        [
            country(r["counterparty"]),
            fmt(r["importGwh"], 2),
            fmt(r["exportGwh"], 2),
            fmt(r["netExportGwh"], 2),
            f"{r['intervals']}/{r['expectedIntervals']}",
        ]
        for r in rows
    ]
    values.append(
        [
            "Alle seks grenser",
            fmt(sum(r["importGwh"] for r in rows), 2),
            fmt(sum(r["exportGwh"] for r in rows), 2),
            fmt(flow["netExportGwh"], 2),
            "",
        ]
    )
    return ui.card(
        "Fysisk kraftflyt mellom Norge og utlandet",
        ui.table(["Motpart", "Import, GWh", "Eksport, GWh", "Nettoeksport, GWh", "Intervaller"], values)
        + '<p class="footnote rule">Positiv nettoeksport går ut av Norge. Gjennomsnittlig effekt per kvarter summeres over hvert leveringsintervall. Flyt i begge retninger vises i egne kolonner for brutto import og eksport.</p>'
        + ui.linkrow(
            [
                ("Seks grenser (CSV)", DATA + "physical-exchange.csv"),
                ("Energy-Charts fra Fraunhofer ISE", source_url(m, "flows")),
            ]
        ),
        week_label(flow_period(m)),
    )


def system_meter_panel(m, op, sk, intraday):
    instant = op["period"]
    selected = [
        float(row["net_export_no2_to_dk1_mw"])
        for row in intraday
        if row["interval_start_local"][:10] == instant and row["net_export_no2_to_dk1_mw"]
    ]
    expected = int(
        (
            datetime.fromisoformat(op["interval_end_utc"])
            - datetime.fromisoformat(op["interval_start_utc"])
        ).total_seconds()
        / (60 * sk["interval_minutes"])
    )
    e_energy = sum(selected) * sk["interval_minutes"] / 60 if len(selected) == expected else None
    delta = e_energy - op["net_exports_to_denmark"] if e_energy is not None else None
    pairs = ui.pairs(
        [
            ("Produksjon (Statnett)", fmt(op["production"], 0, "MWh")),
            ("Forbruk (Statnett)", fmt(op["consumption"], 0, "MWh")),
            ("Nettoeksport til Danmark (Statnett)", fmt(op["net_exports_to_denmark"], 2, "MWh")),
            ("Nettoeksport til Danmark (Energinet)", fmt(e_energy, 3, "MWh")),
            ("Energinet minus Statnett", fmt(delta, 3, "MWh")),
            ("Samsvarende intervaller hos Energinet", f"{len(selected)} / {expected}"),
        ]
    )
    table = ui.card(
        "Norge og Danmark samme døgn",
        pairs
        + ui.linkrow(
            [
                ("Statnetts tall for døgnet (CSV)", DATA + "system-statnett-day.csv"),
                ("Statnetts driftsdata", op["source_url"]),
                ("Energinet som kilde", sk["source_url"]),
            ]
        ),
        f"{ui.day(instant)} i Oslo og København. Statnetts foreløpige systemtall kan inneholde anslag. Den danske summen er summen av målinger i MW hvert femte minutt ganger 5/60 time.",
    )
    rows = []
    for r in intraday:
        dt = datetime.fromisoformat(r["interval_start_local"])
        rows.append(
            [
                f"{dt.day}. {ui.MONTHS[dt.month - 1]} {dt:%H:%M}",
                float(r["net_export_no2_to_dk1_mw"]) if r["net_export_no2_to_dk1_mw"] else None,
            ]
        )
    chart = ui.chart(
        "skagerrak",
        "Fysisk kraftutveksling over Skagerrak",
        "Driftseffekt hvert femte minutt mellom NO2 og DK1. Positive verdier er eksport fra Norge. Tidspunktene er lokale.",
        rows,
        [("NO2 til DK1", GREEN)],
        "MW",
        [("24 timer", 288), ("3 d", 864), ("7 d", len(rows))],
        288,
        DATA + "system-skagerrak.csv",
    )
    end = (date.fromisoformat(sk["end_local_exclusive"]) - date.resolution).isoformat()
    audit = ui.card(
        "Kraftutveksling siste sju døgn",
        ui.pairs(
            [
                (
                    "Første til siste lokale døgn",
                    ui.day(sk["start_local_inclusive"]) + " til " + ui.day(end),
                ),
                ("Gjennomsnittlig eksporteffekt", fmt(sk["mean_observed_mw"], 1, "MW")),
                ("Minste effekt", fmt(sk["min_mw"], 1, "MW")),
                ("Største effekt", fmt(sk["max_mw"], 1, "MW")),
                (
                    "Netto energi i perioden",
                    fmt(sk["net_energy_estimate_mwh"] / 1000, 2, "GWh")
                    if sk["net_energy_estimate_mwh"] is not None
                    else "Ikke tilgjengelig",
                ),
                ("Registrerte femminuttsverdier", f"{ui.snum(sk['rows'], 0)} / {ui.snum(sk['intervals_expected'], 0)}"),
            ]
        )
        + ui.linkrow(
            [("Metadata for intervallene", DATA + "system-skagerrak.json"), ("Energinets vilkår", sk["terms_url"])]
        ),
        "Femminuttsmålinger fra Energinet (www.energidataservice.dk). Serien bruker oppskalerte SCADA-målinger. Energisummen er beregnet av TeraLab.",
    )
    return (
        grid(table, physical_panel(m))
        + '<div class="space">'
        + grid(chart, audit, cls="start-grid")
        + "</div>"
    )


def national_balance(s):
    national = s["national"]
    monthly = s["monthly"]
    unit = "GWh"
    rows = [
        [v["period"], v["production"] / 1000, v["gross_consumption"] / 1000, v["consumption"] / 1000]
        for v in monthly
    ]
    trend = ui.chart(
        "national-balance",
        "Månedlig produksjon og forbruk",
        "Tallene for landet inkluderer Svalbard. Netto sluttforbruk er bruttoforbruket minus pumping, nettap og statistisk differanse.",
        rows,
        [("Produksjon", GREEN), ("Bruttoforbruk", BLUE), ("Netto sluttforbruk", CORAL)],
        "GWh per måned",
        [("6 mnd.", 6), ("13 mnd.", len(rows))],
        len(rows),
        DATA + "system.csv",
    )
    detail = ui.card(
        "Strømbalansen for Norge",
        ui.pairs(
            [
                (label, fmt(national[k] / 1000, 1, unit))
                for k, label in [
                    ("production", "Produksjon"),
                    ("gross_imports", "Brutto import"),
                    ("gross_exports", "Brutto eksport"),
                    ("net_exports", "Nettoeksport"),
                    ("gross_consumption", "Bruttoforbruk"),
                    ("pumped_storage", "Pumping"),
                    ("grid_loss_and_statistical_difference", "Nettap og statistisk differanse"),
                    ("consumption", "Netto sluttforbruk"),
                    ("household_use", "Husholdninger, inkludert i sluttforbruket"),
                ]
            ]
        )
        + ui.linkrow(
            [
                ("SSB, tabell 14091", national["source_url"]),
                ("Månedlig balanse (CSV)", DATA + "system.csv"),
            ]
        ),
        month(national["period"]) + " · utgitt " + ui.day(national["published_on"]) + ".",
    )
    fields = [("hydro", "Vannkraft"), ("wind", "Vindkraft"), ("solar", "Solkraft"), ("thermal", "Termisk")]
    fuel_rows = [
        [label, fmt(national[k] / 1000, 2), fmt(100 * national[k] / national["production"], 2)]
        for k, label in fields
    ]
    mix = ui.card(
        "Produksjonsmiks i Norge",
        ui.table(["Kilde", "Produksjon, GWh", "Andel, %"], fuel_rows)
        + ui.cite("Månedlige data og definisjoner", national["source_url"]),
        month(national["period"]) + " · SSB",
    )
    retail = s["retail"]
    bill = ui.table(
        ["Komponent i husholdningenes strømregning", "øre/kWh"],
        [
            [label, fmt(retail[k], 1)]
            for k, label in [
                ("energy", "Energi"),
                ("grid", "Nettleie"),
                ("taxes", "Avgifter"),
                ("gross", "Regning før støtte"),
                ("support", "Fratrukket støtte"),
                ("net", "Regning etter støtte"),
            ]
        ],
    )
    retail_card = ui.card(
        "Priser for husholdninger og næringsliv",
        bill
        + ui.pairs(
            [
                (label, fmt(retail[k], 1, "øre/kWh"))
                for k, label in [
                    ("industry_energy", "Kraftkrevende industri"),
                    ("other_manufacturing_energy", "Annen industri"),
                    ("services_energy", "Tjenesteytende næringer"),
                ]
            ]
        )
        + '<p class="footnote rule">Husholdningenes støtte omfatter både den ordinære ordningen og Norgespris. Energiprisene for næringsliv er uten nettleie og avgifter. Hundre øre er én krone.</p>'
        + ui.linkrow(
            [
                ("Sluttbrukerpriser (CSV)", DATA + "system-retail.csv"),
                ("SSBs prisstatistikk", retail["source_url"]),
            ]
        ),
        retail["period"] + " · landsgjennomsnitt utgitt " + ui.day(retail["published_at"]) + ".",
    )
    return (
        grid(trend, detail, cls="start-grid") + '<div class="space">' + grid(mix, retail_card) + "</div>"
    )


def nordic_comparison(m, s):
    records = m["nordic"]
    common = month(m["period"]["nordicMonth"])
    rows = [
        [
            country(a["name"]),
            fmt(a["totalGwh"], 1),
            fmt(a["hydroGwh"], 1),
            fmt(a["windGwh"], 1),
            fmt(a["solarGwh"], 1),
            fmt(a["renewablesGwh"], 1),
            fmt(a["fossilGwh"], 1),
            fmt(a["nuclearAndOtherGwh"], 1),
        ]
        for a in records
    ]
    headline = ui.card(
        "Kraftproduksjon i Norden",
        ui.table(
            [
                "Land",
                "Nettoproduksjon",
                "Vannkraft",
                "Vindkraft",
                "Solkraft",
                "All fornybar kraft",
                "Fossil",
                "Kjernekraft og annet",
            ],
            rows,
        )
        + '<p class="footnote rule">Alle tall er i GWh. Vannkraft, vindkraft og solkraft inngår i delsummen for fornybar kraft. De fire landene har felles rapporteringsmåned. Dette utdraget fra Eurostat har ingen serie for Island.</p>'
        + ui.linkrow(
            [
                ("Produksjon etter energikilde (CSV)", DATA + "nordic-generation.csv"),
                ("Eurostat, månedlige data", source_url(m, "eurostat")),
            ]
        ),
        common + " · nettoproduksjon etter kraftverkenes eget forbruk.",
    )
    series = {
        country(x["name"]): {
            row["month"]: row["totalGwh"]
            for row in x["history"]
            if row["month"] <= m["period"]["nordicMonth"]
        }
        for x in records
    }
    periods = sorted(set.intersection(*(set(v) for v in series.values())))
    trend = ui.chart(
        "nordic-generation",
        "Månedlig kraftproduksjon i Norden",
        "Netto kraftproduksjon i månedene som er tilgjengelige for alle fire land.",
        [[p] + [v[p] for v in series.values()] for p in periods],
        list(zip(series, (GREEN, BLUE, CORAL, GREY))),
        "GWh per måned",
        [("12 mnd.", 12), ("Hele perioden", len(periods))],
        12,
        DATA + "nordic-generation.csv",
    )
    sweden = s["sweden_monthly"]
    terms = next(x for x in s["sources"] if x["id"] == "scb_sweden")
    rows = [
        [
            month(z["period"]),
            fmt(z["gross_imports"], 0),
            fmt(z["gross_exports"], 0),
            fmt(z["net_exports"], 0),
        ]
        for z in reversed(sweden)
    ]
    bilateral = ui.card(
        "Norge og Sverige",
        ui.table(["Leveringsmåned", "Import til Norge", "Eksport fra Norge", "Nettoeksport"], rows)
        + '<p class="footnote rule">Foreløpig kraftflyt mellom landene i GWh fra Statistiska centralbyrån. Fortegnene følger Norges perspektiv. Brutto verdier som er avrundet hver for seg, kan avvike fra publisert nettoeksport med 1 GWh.</p>'
        + ui.linkrow(
            [("Kraftflyt mellom Norge og Sverige (CSV)", DATA + "system-sweden.csv"), ("Statistiska centralbyrån", terms["url"])]
        ),
        month(sweden[0]["period"]) + " til " + month(sweden[-1]["period"]) + ".",
    )
    return headline + '<div class="space">' + grid(trend, bilateral, cls="start-grid") + "</div>"


def crosschecks(m, system, operation):
    national = m["areas"]["NO"]["energy"]
    day_meter = next((row for row in national["daily"] if row["date"] == operation["period"]), {})
    swedish_meters = [r for r in national["reportedBorders"] if r["counterparty"].startswith("SE")]
    border = next(r for r in m["physicalExchange"]["rows"] if r["counterparty"] == "Sweden")
    euro = next(r for r in m["nordic"] if r["country"] == "NO")
    ssb = next((r for r in system["monthly"] if r["period"] == euro["month"]), {})
    measurements = [
        (
            "Produksjon i Norge",
            ui.day(operation["period"]),
            "Statnett",
            operation["production"] / 1000,
            "Elhub",
            day_meter.get("generationGwh"),
        ),
        (
            "Nettoeksport til Sverige",
            iso_week(flow_period(m)["label"]),
            "Fysisk kraftflyt",
            border["netExportGwh"],
            "Elhub, målere",
            # The meters cover the market week, so they match only flows of the same week.
            sum(r["netExportGwh"] for r in swedish_meters) if flow_period(m)["end"] == m["period"]["end"] else None,
        ),
        (
            "Produksjon i Norge",
            month(euro["month"]),
            "SSB",
            ssb["production"] / 1000 if ssb else None,
            "Eurostat",
            euro["totalGwh"],
        ),
    ]
    rows = [
        [measure, period, provider_a, fmt(a, 3), provider_b, fmt(b, 3), fmt(a - b, 3) if a is not None and b is not None else "Venter"]
        for measure, period, provider_a, a, provider_b, b in measurements
    ]
    counterparties = ", ".join(r["counterparty"] for r in swedish_meters)
    explanation = (
        "Statnetts driftsdata for produksjon kan inneholde anslag. Elhub bruker målere. "
        f"Summen av svenske målepunkt dekker {counterparties}, mens tallet for fysisk flyt dekker hele landegrensen. "
        "De månedlige statistikkseriene kan bygge på de samme underliggende dataene."
    )
    return ui.card(
        "Kontroll mellom kilder for samme periode",
        ui.table(
            ["Størrelse", "Periode", "Første kilde", "GWh", "Andre kilde", "GWh", "Differanse, GWh"], rows
        )
        + '<p class="footnote rule">'
        + ui.e(explanation)
        + "</p>"
        + ui.linkrow(
            [
                ("Daglige målinger (CSV)", DATA + "energy-daily.csv"),
                ("Målere på grensene (CSV)", DATA + "metered-exchange.csv"),
                ("Fysisk kraftflyt (CSV)", DATA + "physical-exchange.csv"),
                ("Nasjonal statistikk (CSV)", DATA + "system.csv"),
            ]
        ),
        "Alle verdier gjelder perioden i raden. Differansen er første serie minus andre serie.",
    )


def system_page(m):
    if "areas" in m:
        system = ui.read("system.json")
    else:
        system = m
        m = ui.read("market.json")
    p = m["period"]
    n = system["national"]
    r = m["areas"]["NO"]["reservoir"]
    f = m["physicalExchange"]
    annual = m["statnett"]
    operation = ui.read("system-statnett-day.json")
    denmark = ui.read("system-skagerrak.json")
    intervals = csv_rows(ui.DATA / "system-skagerrak.csv")
    corridors = system["corridors"]
    annual_card = ui.card(
        "Statnetts årlige driftstall",
        ui.pairs(
            [
                (title, fmt(annual[key], 1, "TWh"))
                for key, title in [
                    ("generationTwh", "Produksjon"),
                    ("consumptionTwh", "Forbruk"),
                    ("netExportTwh", "Målt nettoeksport"),
                    ("productionSurplusTwh", "Produksjon minus forbruk"),
                ]
            ]
        )
        + ui.cite("Statnetts årsrapport", annual["source"]),
        annual["period"]
        + " · Norge. Målt kraftutveksling og produksjonsoverskudd oppgis hver for seg.",
    )
    corridors_card = ui.card(
        "Utvalgte utenlandsforbindelser",
        ui.table(
            ["Land", "Utenlandsforbindelse", "Brutto eksport, TWh"],
            [[country(c["country"]), c["interconnector"], fmt(c["value"], 1)] for c in corridors],
        )
        + ui.linkrow(
            [
                ("Årlige tall per forbindelse (CSV)", DATA + "system-corridors.csv"),
                ("Statnetts årsrapport, side 11", corridors[0]["source_url"]),
            ]
        ),
        corridors[0]["period"]
        + " · brutto eksport i sentralnettet. Summen for Danmark omfatter alle fire Skagerrak-forbindelsene.",
    )
    parts = [
        ui.head(
            "Kraftsystemet i Norge.",
            "Følg strømmen fra vann i magasinene til målt produksjon, kraftutveksling med utlandet og husholdningenes strømregning.",
        ),
        '<div class="subbar">'
        + ui.zones("market", None)
        + ui.href("Sammenlign engrospriser", "/market/prices/")
        + "</div>",
        navigation(
            [
                ("Fysisk kraftflyt", "#physical-flows"),
                ("Magasiner", "#national-reservoirs"),
                ("Nasjonal balanse", "#national-statistics"),
                ("Produksjon i Norden", "#nordic-mix"),
                ("Årlig kraftutveksling", "#annual"),
            ]
        ),
        ui.stats(
            [
                ("Magasinfylling i Norge", fmt(r["fillPct"], 1), "%", ui.day(r["date"]) + " · NVE"),
                (
                    "Ukentlig nettoeksport",
                    fmt(f["netExportGwh"], 2),
                    "GWh",
                    iso_week(flow_period(m)["label"]) + " · seks grenser mot utlandet",
                ),
                (
                    "Månedlig produksjon",
                    fmt(n["production"] / 1_000_000, 2),
                    "TWh",
                    month(n["period"]) + " · SSB",
                ),
                (
                    "Daglig produksjon",
                    fmt(operation["production"] / 1000, 1),
                    "GWh",
                    ui.day(operation["period"]) + " · Statnett",
                ),
            ]
        ),
        section(
            "physical-flows",
            "Kraft over grensen",
            "Sammenlign driftsdata for ett felles driftsdøgn, og se deretter en hel uke for hver grense mot utlandet.",
            system_meter_panel(m, operation, denmark, intervals)
            + '<div class="space">'
            + crosschecks(m, system, operation)
            + "</div>",
        ),
        section(
            "national-reservoirs",
            "Vannressurser i Norge",
            "Landet og hvert prisområde har hver sin publiserte fylling og anslåtte energi.",
            reservoir_panels(m, "NO") + '<div class="space">' + hydrology_panels(m, "NO") + "</div>",
        ),
        section(
            "national-metering",
            "Målinger i Norge",
            "Elhub måler produksjon, sluttforbruk og deltakelse i Norgespris i de norske prisområdene.",
            metering_panels(m, "NO")
            + '<div class="space">'
            + grid(household_panel(m, "NO"), area_border_panel(m, "NO"))
            + "</div>",
        ),
        section(
            "national-statistics",
            "Månedlig kraftbalanse og sluttbrukerpriser",
            "Nettap og pumping forklarer deler av forskjellen mellom bruttoforbruk og strøm levert til sluttbrukere.",
            national_balance(system),
        ),
        section(
            "nordic-mix",
            "Produksjonsmiksen i Norden",
            "En felles utgivelse fra Eurostat gjør summene per energikilde sammenlignbare mellom landene. Serien for kraftflyt mellom Norge og Sverige bruker en egen kilde og rapporteringsplan.",
            nordic_comparison(m, system),
        ),
        section(
            "annual",
            "Årlig kraftutveksling i sentralnettet",
            "Sammenlign utvalgte eksportforbindelser med Statnetts kraftbalanse for hele året.",
            grid(annual_card, corridors_card),
        ),
        ui.linkrow(
            [
                ("Dokumentasjon av spotprismodellen for NO2", "/models/"),
                ("Værvarsel for Sørvest-Norge", "/weather/no2/"),
                ("Arbeidsbok for kraft", "/downloads/TeraLab.xlsx"),
                ("Forskningsdata og kilder", "/data/"),
            ]
        ),
    ]
    ui.full(
        "/market/system/",
        "Kraftsystemet i Norge og kraftdata for Norden",
        "Magasiner, produksjon, målt forbruk og kraftflyt over grensene i Norge, og produksjonsdata for Norden fra NVE, Elhub, Statnett, SSB, SCB, Eurostat og Energinet.",
        '<div class="wrap content">' + "".join(parts) + "</div>",
        "Market",
    )
