"""Static Norwegian market and Nordic system pages backed by the released data."""

import csv
from datetime import date, datetime
from functools import lru_cache

import ui
from current import current_panel, metered_now, reservoir_now

GREEN, BLUE, CORAL, GREY = ui.GREEN, ui.DARKBLUE, ui.CORAL, ui.GREY
SOURCE_NVE = "https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/"
DATA = "/data/"
GENERATION = {"hydro": "Hydro", "wind": "Wind", "solar": "Solar", "thermal": "Thermal", "other": "Other"}
SECTORS = {
    "household": "Households",
    "cabin": "Holiday homes",
    "primary": "Primary industries",
    "secondary": "Secondary industries",
    "tertiary": "Services",
}


@lru_cache(maxsize=12)
def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return tuple(csv.DictReader(stream))


def fmt(value, digits=1, unit=""):
    if value is None:
        return "Unavailable"
    return ui.snum(value, digits) + (" " + unit if unit else "")


def month(period):
    return datetime.strptime(period, "%Y-%m").strftime("%B %Y")


def week_label(p):
    return f"{p['label']} · {ui.day(p['start'])} to {ui.day(p['end'])}"


def source_url(m, key):
    return next(s["url"] for s in m["sources"] if s["id"] == key)


def navigation(items):
    return (
        '<nav class="toolnav" aria-label="On this page">'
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
        "Reservoir fill through time",
        f"{len(rows):,} weekly readings from {ui.day(rows[0][0])}. The benchmark is the median for the same ISO week in {p['medianStartYear']} to {p['medianEndYear']}.",
        rows,
        [(f"{zone} fill", GREEN), ("Seasonal median", BLUE)],
        "% of reference capacity",
        [("1 year", 52), ("5 years", 261), ("Full history", len(rows))],
        52,
        DATA + "reservoirs.csv",
    )
    metrics = ui.pairs(
        [
            ("Estimated stored energy", fmt(r["storedTwh"], 2, "TWh")),
            ("Reference capacity", fmt(r["capacityTwh"], 2, "TWh")),
            ("Weekly fill change", fmt(r["changePp"], 2, "pp")),
            ("Seasonal median", fmt(r["medianPct"], 1, "%")),
            ("Gap to seasonal median", fmt(r["gapToMedianPp"], 2, "pp")),
            (
                "Historical low to high for this week",
                fmt(r["minPct"]) + " to " + fmt(r["maxPct"], 1, "%"),
            ),
        ]
    )
    note = '<p class="footnote rule">NVE estimates stored TWh as fill multiplied by current reference capacity. It calculates national and zone estimates independently. The historical median is a retrospective reference.</p>'
    if zone == "NO1":
        note += '<p class="footnote">Three early observations exceed 100% of the current reference capacity. The archive preserves them.</p>'
    card = ui.card(
        "Water in storage",
        metrics
        + note
        + ui.linkrow(
            [("NVE methodology", SOURCE_NVE), ("NVE weekly data", source_url(m, "reservoirs"))]
        ),
        "Week ending " + ui.day(r["date"]) + ". Changes in fill are in percentage points (pp).",
    )
    return grid(curve, card, cls="start-grid")


def hydrology_panels(m, zone):
    h = m["areas"][zone]["hydrology"]
    observed = ui.table(
        [
            "Hydro-energy equivalent",
            "Latest week, TWh",
            "Actual, % of normal",
            "Outlook, TWh",
            "Outlook, % of normal",
        ],
        [
            [
                "Usable inflow",
                fmt(h["inflowTwh"]),
                fmt(h["inflowPctNormal"], 0),
                fmt(h["forecastInflowTwh"]),
                fmt(h["forecastInflowPctNormal"], 0),
            ],
            [
                "Precipitation",
                fmt(h["precipTwh"]),
                fmt(h["precipPctNormal"], 0),
                fmt(h["forecastPrecipTwh"]),
                fmt(h["forecastPrecipPctNormal"], 0),
            ],
        ],
    )
    balance = ui.pairs(
        [
            ("Hydrological balance", fmt(h["balanceTwh"], 1, "TWh")),
            ("Reservoir deviation", fmt(h["reservoirDeviationTwh"], 1, "TWh")),
            (
                "Snow, soil and groundwater deviation",
                fmt(h["snowSoilGroundwaterDeviationTwh"], 1, "TWh"),
            ),
            ("Weekly change in balance", fmt(h["balanceChangeTwh"], 1, "TWh")),
        ]
    )
    during_week = (
        "NVE published this outlook on "
        + ui.day(h["published"])
        + ", during the target week ending "
        + ui.day(h["forecastWeekEnding"])
        + ". Values below 0.05 TWh can round to 0.0."
    )
    observations = ui.card(
        "Reported week and current outlook",
        observed
        + ui.pairs(
            [
                ("Year-to-date usable inflow", fmt(h["yearToDateInflowTwh"], 1, "TWh")),
                ("Inflow deviation from normal", fmt(h["yearToDateInflowDeviationTwh"], 1, "TWh")),
                ("Year-to-date precipitation", fmt(h["yearToDatePrecipTwh"], 1, "TWh")),
            ]
        )
        + ui.linkrow(
            [("NVE weekly report", h["source"]), ("Dated reports CSV", DATA + "hydrology-reports.csv")]
        ),
        during_week,
    )
    score = h["publishedOutlookScore"]
    check = f"In {score['n']} matched reports, NVE’s in-week inflow estimate had a mean absolute error of {fmt(score['maeTwh'], 2)} TWh, compared with {fmt(score['persistenceMaeTwh'], 2)} TWh using the previous week. The next report supplies the first observed estimate."
    return grid(
        observations,
        ui.card(
            "Hydrological balance",
            balance
            + '<p class="footnote rule">'
            + ui.e(check)
            + "</p>"
            + ui.cite("Check every evaluated outlook", DATA + "hydrology-evaluation.csv"),
            "Deviation from the seasonal norm at the end of " + ui.day(h["weekEnding"]) + ".",
        ),
    )


def metering_panels(m, zone):
    a = m["areas"][zone]["energy"]
    p = m["period"]
    daily = [[r["date"], r["generationGwh"], r["consumptionGwh"]] for r in a["daily"]]
    plot = ui.chart(
        "metered-energy",
        "Daily metered supply and demand",
        "Energy per completed local day. Grid losses are published separately.",
        daily,
        [("Generation", GREEN), ("End use", CORAL)],
        "GWh per day",
        [("7 days", 7), ("28 days", len(daily))],
        len(daily),
        DATA + "energy-daily.csv",
    )
    mixes = [(k, a["generationMixGwh"].get(k)) for k in GENERATION]
    total = a["generationGwh"]
    fuel_rows = [
        [GENERATION[k], fmt(v, 2), fmt(100 * v / total, 1) if v is not None and total else "Unavailable"]
        for k, v in mixes
    ]
    mix = ui.card(
        "Generation mix",
        ui.table(["Source", "GWh", "Share, %"], fuel_rows)
        + ui.cite("Elhub generation and demand CSV", DATA + "energy-by-sector.csv"),
        week_label(p),
    )
    consumption = a["consumptionMixGwh"]
    demand = ui.card(
        "Electricity use by sector",
        ui.table(
            ["Customer group", "GWh", "Share, %"],
            [
                [
                    label,
                    fmt(consumption.get(k), 2),
                    fmt(100 * consumption[k] / a["consumptionGwh"])
                    if consumption.get(k) is not None and a["consumptionGwh"]
                    else "Unavailable",
                ]
                for k, label in SECTORS.items()
            ],
        )
        + ui.pairs(
            [
                ("Data centres, included in end use", fmt(a["dataCentreGwh"], 2, "GWh")),
                ("Grid losses, reported separately", fmt(a["gridLossGwh"], 2, "GWh")),
            ]
        ),
        week_label(p),
    )
    today = a["latest"]
    latest = ui.card(
        "Latest completed day",
        ui.pairs(
            [
                ("Delivery day", ui.day(today["date"])),
                ("Metered generation", fmt(today["generationGwh"], 2, "GWh")),
                ("Metered end use", fmt(today["consumptionGwh"], 2, "GWh")),
                ("Household electricity use", fmt(today["householdGwh"], 2, "GWh")),
                ("Holiday home electricity use", fmt(today["cabinGwh"], 2, "GWh")),
            ]
        )
        + ui.cite("Elhub public data catalogue", source_url(m, "elhub-public")),
        "Elhub meters measure generation and end use. The physical flow series measures net exports across borders.",
    )
    return grid(plot, latest, cls="start-grid") + '<div class="space">' + grid(mix, demand) + "</div>"


def household_panel(m, zone):
    np = m["areas"][zone]["norgespris"]
    rows = []
    for key, label in [("household", "Households"), ("cabin", "Holiday homes")]:
        record = np[key]
        restricted = record["includesSuppression"]
        rows.append(
            [
                label,
                "Withheld" if restricted else fmt(record["enrolled"], 0),
                fmt(record["totalMeters"], 0),
                "Withheld" if restricted else fmt(record["enrolmentPct"], 1, "%"),
            ]
        )
    return ui.card(
        "Norgespris participation",
        ui.table(["Meter group", "Enrolled", "Eligible meters", "Enrolled share"], rows)
        + '<p class="footnote rule">Elhub counts electricity meters. It withholds small groups, so a suppressed group has no published participation percentage here.</p>'
        + ui.linkrow(
            [
                ("Enrolment history CSV", DATA + "norgespris.csv"),
                ("Elhub catalogue", source_url(m, "elhub-public")),
            ]
        ),
        f"{ui.day(np['date'])}. Norgespris is Norway’s fixed-price electricity scheme for households and holiday homes.",
    )


def area_border_panel(m, zone):
    rows = m["areas"][zone]["energy"]["reportedBorders"]
    return ui.card(
        "Metered exchange by counterparty",
        ui.table(
            ["Counterparty", "Import, GWh", "Export, GWh", "Net export, GWh", "Hours"],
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
        + '<p class="footnote rule">Positive net exports leave the selected area. Elhub covers the named meters in this release. The national system page covers six physical international borders.</p>'
        + ui.linkrow(
            [
                ("Metered exchanges CSV", DATA + "metered-exchange.csv"),
                ("National physical flows", "/market/system/#physical-flows"),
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
                ui.e(a["name"]),
                fmt(r["fillPct"]),
                fmt(r["gapToMedianPp"]),
                fmt(energy["generationGwh"], 1),
                fmt(energy["consumptionGwh"], 1),
            ]
        )
    return ui.card(
        "Compare Norwegian bidding zones",
        ui.table(
            ["Area", "Region", "Fill, %", "Gap to median, pp", "Generation, GWh", "End use, GWh"],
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
    title = area["name"] + " power market"
    parts = [
        ui.head(
            title + ".",
            "Follow reservoir fill, the NVE water balance, metered supply and demand, and exchange with neighbouring areas.",
        ),
        '<div class="subbar">'
        + ui.zones("market", zone)
        + '<div class="inline-tabs">'
        + ui.href("Area clearing prices", "/market/prices/")
        + " &nbsp; "
        + ui.href("National and Nordic system", "/market/system/")
        + " &nbsp; " + ui.href("Balancing prices", "/market/balancing/")
        + "</div></div>",
        navigation(
            [
                ("Reservoirs", "#reservoirs"),
                ("Inflow outlook", "#hydrology"),
                ("Supply and demand", "#metering"),
                ("Households and exchange", "#customers"),
                ("Compare zones", "#comparison"),
            ]
        ),
        ui.stats(
            [
                ("Reservoir fill", fmt(r["fillPct"], 1), "%", ui.day(r["date"]) + " · NVE"),
                ("Estimated energy", fmt(r["storedTwh"], 2), "TWh", "At current reference capacity"),
                ("Metered generation", fmt(energy["generationGwh"], 1), "GWh", ui.day(energy["date"]) + " · Elhub"),
                ("Metered end use", fmt(energy["consumptionGwh"], 1), "GWh", ui.day(energy["date"]) + " · Elhub"),
            ]
        ),
        ui.disclosure("Check NVE directly",current_panel("reservoir", zone, SOURCE_NVE, "Latest NVE reservoir release")),
        '<section id="reservoirs">' + reservoir_panels(m, zone) + "</section>",
        section(
            "hydrology",
            "Water balance and inflow",
            "The NVE report converts usable inflow and precipitation into their hydro-energy equivalent.",
            hydrology_panels(m, zone),
        ),
        section(
            "metering",
            "Generation and consumption",
            f"Daily metering runs through {ui.day(p['meteringEnd'])}. Weekly comparisons use {week_label(p)}.",
            metering_panels(m, zone),
        ),
        section(
            "customers",
            "Customers and exchange",
            "Meter participation is a point-in-time count. Weekly transfers are measured energy.",
            grid(household_panel(m, zone), area_border_panel(m, zone)),
        ),
        section(
            "comparison",
            "Across the five zones",
            "Compare the same week before changing bidding zone.",
            zone_table(m),
        ),
        ui.linkrow(
            [
                (
                    "Weather in " + zone,
                    ui.zone_url("weather", zone) if zone in ui.ZONES else "/weather/no2/",
                ),
                ("Price forecast for " + zone, ui.zone_url("forecasts", zone)),
                ("Open Excel workbook", "/downloads/TeraLab.xlsx"),
                ("Source data and licences", "/data/"),
            ]
        ),
    ]
    description = "NVE reservoirs, inflows, metered generation and electricity demand in " + zone + "."
    if overview:
        title = "Norwegian reservoirs and power supply"
        description = "Compare reservoir levels, generation and electricity use across Norway’s five bidding zones."
        parts[0] = ui.head("Norway’s five power markets.", description)
        current = []
        for code, region in ui.ZONES.items():
            water, power = reservoir_now(m, code), metered_now(m, code)
            current.append([ui.href(code + " · " + region, ui.zone_url("market", code)),
                            fmt(water["fillPct"], 1), ui.day(water["date"]),
                            fmt(power["generationGwh"], 1), ui.day(power["date"])])
        parts.insert(1, ui.table(["Price area", "Reservoir fill, %", "Week ending", "Generation, GWh", "Metered day"],
                                 current, safe=True))
        parts.insert(2, ui.linkrow([("Weekly reservoir levels (CSV)", DATA + "reservoirs.csv"), ("NVE reservoir statistics", SOURCE_NVE)]))
        parts.insert(3, ui.major("Southwestern Norway", "NO2 is shown below. Select another area to explore its local data."))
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
            r["counterparty"],
            fmt(r["importGwh"], 2),
            fmt(r["exportGwh"], 2),
            fmt(r["netExportGwh"], 2),
            f"{r['intervals']}/{r['expectedIntervals']}",
        ]
        for r in rows
    ]
    values.append(
        [
            "All six borders",
            fmt(sum(r["importGwh"] for r in rows), 2),
            fmt(sum(r["exportGwh"] for r in rows), 2),
            fmt(flow["netExportGwh"], 2),
            "",
        ]
    )
    return ui.card(
        "Norwegian international physical flows",
        ui.table(["Counterparty", "Import, GWh", "Export, GWh", "Net export, GWh", "Intervals"], values)
        + '<p class="footnote rule">Positive net exports flow out of Norway. Quarter-hour mean power is integrated over each delivery interval. Bidirectional flows appear in separate gross import and export columns.</p>'
        + ui.linkrow(
            [
                ("Six-border CSV", DATA + "physical-exchange.csv"),
                ("Fraunhofer ISE Energy-Charts", source_url(m, "flows")),
            ]
        ),
        week_label(m["period"]),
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
            ("Statnett generation", fmt(op["production"], 0, "MWh")),
            ("Statnett consumption", fmt(op["consumption"], 0, "MWh")),
            ("Net export to Denmark, Statnett", fmt(op["net_exports_to_denmark"], 2, "MWh")),
            ("Net export to Denmark, Energinet", fmt(e_energy, 3, "MWh")),
            ("Energinet less Statnett", fmt(delta, 3, "MWh")),
            ("Matched Energinet intervals", f"{len(selected)} / {expected}"),
        ]
    )
    table = ui.card(
        "Norway and Denmark on the same day",
        pairs
        + ui.linkrow(
            [
                ("Direct Statnett facts CSV", DATA + "system-statnett-day.csv"),
                ("Statnett operating data", op["source_url"]),
                ("Energinet source", sk["source_url"]),
            ]
        ),
        f"{ui.day(instant)} in Oslo and Copenhagen. Statnett’s provisional system figures may contain estimates. The Danish total sums five-minute MW readings times 5/60 hours.",
    )
    rows = []
    for r in intraday:
        dt = datetime.fromisoformat(r["interval_start_local"])
        rows.append(
            [
                dt.strftime("%d %b %H:%M"),
                float(r["net_export_no2_to_dk1_mw"]) if r["net_export_no2_to_dk1_mw"] else None,
            ]
        )
    chart = ui.chart(
        "skagerrak",
        "Skagerrak physical exchange",
        "Five-minute operating power between NO2 and DK1. Positive readings are exports from Norway. Times are local.",
        rows,
        [("NO2 to DK1", GREEN)],
        "MW",
        [("24 hours", 288), ("3 days", 864), ("7 days", len(rows))],
        288,
        DATA + "system-skagerrak.csv",
    )
    end = (date.fromisoformat(sk["end_local_exclusive"]) - date.resolution).isoformat()
    audit = ui.card(
        "Seven-day exchange",
        ui.pairs(
            [
                (
                    "First through last local day",
                    ui.day(sk["start_local_inclusive"]) + " to " + ui.day(end),
                ),
                ("Mean export power", fmt(sk["mean_observed_mw"], 1, "MW")),
                ("Minimum power", fmt(sk["min_mw"], 1, "MW")),
                ("Maximum power", fmt(sk["max_mw"], 1, "MW")),
                (
                    "Net energy over the interval",
                    fmt(sk["net_energy_estimate_mwh"] / 1000, 2, "GWh")
                    if sk["net_energy_estimate_mwh"] is not None
                    else "Unavailable",
                ),
                ("Recorded five-minute values", f"{sk['rows']:,} / {sk['intervals_expected']:,}"),
            ]
        )
        + ui.linkrow(
            [("Interval metadata", DATA + "system-skagerrak.json"), ("Energinet terms", sk["terms_url"])]
        ),
        "Five-minute measurements from Energinet (www.energidataservice.dk). The series uses upscaled SCADA readings. This observatory calculated the energy total.",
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
        "Monthly generation and use",
        "National coverage includes Svalbard. Net end use deducts pumping, grid losses and statistical difference from gross consumption.",
        rows,
        [("Generation", GREEN), ("Gross use", BLUE), ("Net end use", CORAL)],
        "GWh per month",
        [("6 months", 6), ("13 months", len(rows))],
        len(rows),
        DATA + "system.csv",
    )
    detail = ui.card(
        "National electricity balance",
        ui.pairs(
            [
                (label, fmt(national[k] / 1000, 1, unit))
                for k, label in [
                    ("production", "Generation"),
                    ("gross_imports", "Gross imports"),
                    ("gross_exports", "Gross exports"),
                    ("net_exports", "Net exports"),
                    ("gross_consumption", "Gross consumption"),
                    ("pumped_storage", "Pumping"),
                    ("grid_loss_and_statistical_difference", "Grid losses and statistical difference"),
                    ("consumption", "Net end use"),
                    ("household_use", "Households, included in end use"),
                ]
            ]
        )
        + ui.linkrow(
            [
                ("Statistics Norway table 14091", national["source_url"]),
                ("Monthly balance CSV", DATA + "system.csv"),
            ]
        ),
        month(national["period"]) + " · released " + ui.day(national["published_on"]) + ".",
    )
    fields = [("hydro", "Hydro"), ("wind", "Wind"), ("solar", "Solar"), ("thermal", "Thermal")]
    fuel_rows = [
        [label, fmt(national[k] / 1000, 2), fmt(100 * national[k] / national["production"], 2)]
        for k, label in fields
    ]
    mix = ui.card(
        "National generation mix",
        ui.table(["Source", "Generation, GWh", "Share, %"], fuel_rows)
        + ui.cite("Monthly data and definitions", national["source_url"]),
        month(national["period"]) + " · Statistics Norway",
    )
    retail = s["retail"]
    bill = ui.table(
        ["Household component", "øre/kWh"],
        [
            [label, fmt(retail[k], 1)]
            for k, label in [
                ("energy", "Energy"),
                ("grid", "Grid rent"),
                ("taxes", "Taxes"),
                ("gross", "Bill before support"),
                ("support", "Support deducted"),
                ("net", "Bill after support"),
            ]
        ],
    )
    retail_card = ui.card(
        "Household and business prices",
        bill
        + ui.pairs(
            [
                (label, fmt(retail[k], 1, "øre/kWh"))
                for k, label in [
                    ("industry_energy", "Energy-intensive manufacturing"),
                    ("other_manufacturing_energy", "Other manufacturing"),
                    ("services_energy", "Services"),
                ]
            ]
        )
        + '<p class="footnote rule">Household support combines the ordinary scheme and Norgespris. Business energy prices exclude network rent and taxes. One hundred øre equal one Norwegian krone.</p>'
        + ui.linkrow(
            [
                ("Retail data CSV", DATA + "system-retail.csv"),
                ("Statistics Norway price release", retail["source_url"]),
            ]
        ),
        retail["period"] + " · national averages released " + ui.day(retail["published_at"]) + ".",
    )
    return (
        grid(trend, detail, cls="start-grid") + '<div class="space">' + grid(mix, retail_card) + "</div>"
    )


def nordic_comparison(m, s):
    records = m["nordic"]
    common = month(m["period"]["nordicMonth"])
    rows = [
        [
            a["name"],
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
        "Nordic electricity generation",
        ui.table(
            [
                "Country",
                "Net generation",
                "Hydro",
                "Wind",
                "Solar",
                "All renewables",
                "Fossil",
                "Nuclear and other",
            ],
            rows,
        )
        + '<p class="footnote rule">All figures in GWh. Hydro, wind and solar are included in the renewables subtotal. The four countries share a common reporting month. This Eurostat extract has no Iceland series.</p>'
        + ui.linkrow(
            [
                ("Generation by fuel CSV", DATA + "nordic-generation.csv"),
                ("Eurostat monthly data", source_url(m, "eurostat")),
            ]
        ),
        common + " · net generation after power station own use.",
    )
    series = {
        x["name"]: {
            row["month"]: row["totalGwh"]
            for row in x["history"]
            if row["month"] <= m["period"]["nordicMonth"]
        }
        for x in records
    }
    periods = sorted(set.intersection(*(set(v) for v in series.values())))
    trend = ui.chart(
        "nordic-generation",
        "Monthly Nordic generation",
        "Net electricity output in the months available for all four countries.",
        [[p] + [v[p] for v in series.values()] for p in periods],
        list(zip(series, (GREEN, BLUE, CORAL, GREY))),
        "GWh per month",
        [("12 months", 12), ("Full period", len(periods))],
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
        "Norway and Sweden",
        ui.table(["Delivery month", "Imports to Norway", "Exports from Norway", "Net exports"], rows)
        + '<p class="footnote rule">Preliminary bilateral flows in GWh from Statistics Sweden. The signs follow Norway’s perspective. Independently rounded gross values can differ from published net exports by 1 GWh.</p>'
        + ui.linkrow(
            [("Bilateral CSV", DATA + "system-sweden.csv"), ("Statistics Sweden", terms["url"])]
        ),
        month(sweden[0]["period"]) + " to " + month(sweden[-1]["period"]) + ".",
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
            "Norwegian generation",
            ui.day(operation["period"]),
            "Statnett",
            operation["production"] / 1000,
            "Elhub",
            day_meter.get("generationGwh"),
        ),
        (
            "Net export to Sweden",
            m["period"]["label"],
            "Physical flow",
            border["netExportGwh"],
            "Elhub meters",
            sum(r["netExportGwh"] for r in swedish_meters),
        ),
        (
            "Norwegian generation",
            month(euro["month"]),
            "Statistics Norway",
            ssb["production"] / 1000 if ssb else None,
            "Eurostat",
            euro["totalGwh"],
        ),
    ]
    rows = [
        [measure, period, provider_a, fmt(a, 3), provider_b, fmt(b, 3), fmt(a - b, 3) if a is not None and b is not None else "Pending"]
        for measure, period, provider_a, a, provider_b, b in measurements
    ]
    counterparties = ", ".join(r["counterparty"] for r in swedish_meters)
    explanation = (
        "Statnett’s operational generation can include estimates. Elhub uses meters. "
        f"The Swedish metered total covers {counterparties}, while the physical figure covers the national border. "
        "The monthly statistical series can share upstream records."
    )
    return ui.card(
        "Same-period source checks",
        ui.table(
            ["Measure", "Period", "First source", "GWh", "Second source", "GWh", "Difference, GWh"], rows
        )
        + '<p class="footnote rule">'
        + ui.e(explanation)
        + "</p>"
        + ui.linkrow(
            [
                ("Daily metering CSV", DATA + "energy-daily.csv"),
                ("Border meters CSV", DATA + "metered-exchange.csv"),
                ("Physical flows CSV", DATA + "physical-exchange.csv"),
                ("National statistics CSV", DATA + "system.csv"),
            ]
        ),
        "All values refer to the period in their row. Difference is the first series minus the second.",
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
        "Statnett annual operating totals",
        ui.pairs(
            [
                (title, fmt(annual[key], 1, "TWh"))
                for key, title in [
                    ("generationTwh", "Generation"),
                    ("consumptionTwh", "Consumption"),
                    ("netExportTwh", "Measured net exports"),
                    ("productionSurplusTwh", "Production less consumption"),
                ]
            ]
        )
        + ui.cite("Statnett annual review", annual["source"]),
        annual["period"]
        + " · Norway. Measured exchange and the production surplus are reported separately.",
    )
    corridors_card = ui.card(
        "Selected international links",
        ui.table(
            ["Destination", "Interconnector", "Gross export, TWh"],
            [[c["country"], c["interconnector"], fmt(c["value"], 1)] for c in corridors],
        )
        + ui.linkrow(
            [
                ("Annual corridor facts CSV", DATA + "system-corridors.csv"),
                ("Statnett annual review, page 11", corridors[0]["source_url"]),
            ]
        ),
        corridors[0]["period"]
        + " · transmission-grid gross exports. The Denmark total aggregates all four Skagerrak links.",
    )
    parts = [
        ui.head(
            "The Norwegian power system.",
            "Trace electricity from water in storage to metered production, cross-border exchange and the household bill.",
        ),
        '<div class="subbar">'
        + ui.zones("market", None)
        + ui.href("Compare wholesale clearing prices", "/market/prices/")
        + "</div>",
        navigation(
            [
                ("Physical flows", "#physical-flows"),
                ("Reservoirs", "#national-reservoirs"),
                ("National balance", "#national-statistics"),
                ("Nordic generation", "#nordic-mix"),
                ("Annual exchanges", "#annual"),
            ]
        ),
        ui.stats(
            [
                ("National reservoir fill", fmt(r["fillPct"], 1), "%", ui.day(r["date"]) + " · NVE"),
                (
                    "Weekly net exports",
                    fmt(f["netExportGwh"], 2),
                    "GWh",
                    p["label"] + " · six international borders",
                ),
                (
                    "Monthly generation",
                    fmt(n["production"] / 1_000_000, 2),
                    "TWh",
                    month(n["period"]) + " · Statistics Norway",
                ),
                (
                    "Daily generation",
                    fmt(operation["production"] / 1000, 1),
                    "GWh",
                    ui.day(operation["period"]) + " · Statnett",
                ),
            ]
        ),
        section(
            "physical-flows",
            "Power crossing the border",
            "Compare operating records for one matched delivery day, then inspect a complete week on each international border.",
            system_meter_panel(m, operation, denmark, intervals)
            + '<div class="space">'
            + crosschecks(m, system, operation)
            + "</div>",
        ),
        section(
            "national-reservoirs",
            "National water resources",
            "The country and each bidding zone have independently published fill and estimated energy.",
            reservoir_panels(m, "NO") + '<div class="space">' + hydrology_panels(m, "NO") + "</div>",
        ),
        section(
            "national-metering",
            "Norwegian meter readings",
            "Elhub measures generation, end use and participation in Norgespris across Norwegian bidding zones.",
            metering_panels(m, "NO")
            + '<div class="space">'
            + grid(household_panel(m, "NO"), area_border_panel(m, "NO"))
            + "</div>",
        ),
        section(
            "national-statistics",
            "Monthly power balance and retail prices",
            "Distribution losses and pumping explain part of the difference between gross consumption and electricity delivered to end users.",
            national_balance(system),
        ),
        section(
            "nordic-mix",
            "The Nordic generation mix",
            "A common Eurostat release makes national fuel totals comparable. The Swedish bilateral series uses a separate source and reporting schedule.",
            nordic_comparison(m, system),
        ),
        section(
            "annual",
            "Annual transmission exchange",
            "Compare selected export corridors with Statnett’s full-year Norwegian system balance.",
            grid(annual_card, corridors_card),
        ),
        ui.linkrow(
            [
                ("NO2 spot model evidence", "/models/"),
                ("Southwestern weather outlook", "/weather/no2/"),
                ("Power workbook", "/downloads/TeraLab.xlsx"),
                ("Research data and sources", "/data/"),
            ]
        ),
    ]
    ui.full(
        "/market/system/",
        "Norwegian power system and Nordic electricity data",
        "National reservoirs, generation, metered demand, cross-border flows and Nordic generation data from NVE, Elhub, Statnett, SSB, SCB, Eurostat and Energinet.",
        '<div class="wrap content">' + "".join(parts) + "</div>",
        "Market",
    )
