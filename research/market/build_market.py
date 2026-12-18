"""Build the English public-data release for the Norwegian Power Observatory.

Requires Python 3.10 or later, Poppler pdftotext and nve_reports.py in the same
directory. Paths are relative to your working copy. No API keys are required.
"""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from functools import reduce
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlencode
import csv
import gzip
import hashlib
import io
import json
import math
import statistics

from nve_reports import build_reports, cached

NAMES = {
    "NO": "Norway",
    "NO1": "Eastern Norway",
    "NO2": "Southwestern Norway",
    "NO3": "Central Norway",
    "NO4": "Northern Norway",
    "NO5": "Western Norway",
}
ZONES = list(NAMES)[1:]
COUNTRIES = {"NO": "Norway", "SE": "Sweden", "FI": "Finland", "DK": "Denmark"}
NVE_API = "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/"
ELHUB_API = "https://api.elhub.no/energy-data/v0/price-areas"
ELHUB_DOWNLOAD = "https://data.elhub.no/download/"
ELHUB_CATALOG = "https://elhub.no/data-og-innsikt/datakatalog"
NVE_DOC = "https://api.nve.no/doc/magasinstatistikk"
NVE_HYDRO = "https://www.nve.no/energi/analyser-og-statistikk/hydrologiske-data-til-kraftsituasjonsrapporten/"
EU_API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_cb_pem"
EU_TABLE = "https://ec.europa.eu/eurostat/databrowser/view/nrg_cb_pem/default/table?lang=en"
EU_TERMS = "https://ec.europa.eu/eurostat/help/copyright-notice"
NLOD = "https://data.norge.no/nlod/"
CCBY = "https://creativecommons.org/licenses/by/4.0/"
STATNETT = "https://www.statnett.no/for-aktorer-i-kraftbransjen/tall-og-data-fra-kraftsystemet/"
STATNETT_REPORT = "https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/planer-og-analyser/kraftmarkedsaret/kraftsmarkedsaret-2025_rev.pdf#page=7"
OSLO = ZoneInfo("Europe/Oslo")


def r4(x):
    return round(x, 4) if x is not None else None


def split_csv(raw):
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))


def to_csv(out, name, records):
    records = list(records)
    if not records:
        raise ValueError("Empty data in " + name)
    with (out / name).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)


def date_end(iso):
    return datetime.fromisoformat(iso).astimezone(OSLO).date().isoformat()


def hours_on_day(day):
    start = datetime.combine(date.fromisoformat(day), time(), OSLO)
    end = datetime.combine(start.date() + timedelta(days=1), time(), OSLO)
    return (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() / 3600


def inputs(cutoff):
    a = cutoff.isoformat()
    start = (cutoff - timedelta(days=30)).isoformat()

    def hub_api(ds):
        return ELHUB_API + "?" + urlencode({"dataset": ds, "startDate": start, "endDate": a})

    def hub_file(ds):
        return f"{ELHUB_DOWNLOAD}{ds}/{ds}-all-en-0000-00-00.csv"

    res = {
        "reservoir": NVE_API + "HentOffentligData",
        "seasonalReferences": NVE_API + "HentOffentligDataMinMaxMedian",
        "power": hub_api("PRODUCTION_PER_GROUP_MBA_HOUR"),
        "demand": hub_api("CONSUMPTION_PER_GROUP_MBA_HOUR"),
        "exchange": hub_api("EXCHANGE_PER_MBA_HOUR"),
        "norgespris": hub_file("norgespris_count_per_mba_consumption_group"),
        "datacentre": hub_file("consumption_datacenter_per_mba_day"),
        "gridloss": hub_file("gridloss_per_hour_mba"),
    }
    for code in COUNTRIES:
        res["eurostat_" + code] = (
            EU_API
            + "?"
            + urlencode({"geo": code, "sinceTimePeriod": f"{cutoff.year-1}-01", "lang": "EN"})
        )
    return res


def storage(records, official_norms, reference_year, latest_end, out):
    rows = defaultdict(list)
    for raw in records:
        area = (
            "NO"
            if (raw["omrType"], raw["omrnr"]) == ("NO", 0)
            else "NO" + str(raw["omrnr"]) if raw["omrType"] == "EL" else None
        )
        if area not in NAMES or raw["dato_Id"] > latest_end:
            continue
        iso = date.fromisoformat(raw["dato_Id"]).isocalendar()
        if (iso.year, iso.week) != (raw["iso_aar"], raw["iso_uke"]) or iso.weekday != 7:
            raise ValueError("Unrecognised NVE reservoir week")
        filled, capacity, share = raw["fylling_TWh"], raw["kapasitet_TWh"], raw["fyllingsgrad"]
        if (
            capacity <= 0
            or filled < 0
            or not math.isfinite(share)
            or abs(filled / capacity - share) > 0.00005
        ):
            raise ValueError("Reservoir units disagree")
        rows[area].append(
            dict(
                date=raw["dato_Id"],
                isoYear=iso.year,
                week=iso.week,
                fillPct=r4(share * 100),
                storedTwh=r4(filled),
                capacityTwh=r4(capacity),
                changePp=r4(raw["endring_fyllingsgrad"] * 100),
            )
        )
    if set(rows) != set(NAMES):
        raise ValueError("Missing a reservoir area")
    archive = []
    current = {}
    published = {}
    for item in official_norms:
        kind, number = item["omrType"], item["omrnr"]
        zone = "NO" if (kind, number) == ("NO", 0) else "NO" + str(number) if kind == "EL" else None
        if zone in NAMES:
            published[zone, item["iso_uke"]] = dict(
                medianPct=r4(item["medianFyllingsGrad"] * 100),
                minPct=r4(item["minFyllingsgrad"] * 100),
                maxPct=r4(item["maxFyllingsgrad"] * 100),
            )
    for area, series in rows.items():
        series.sort(key=lambda r: r["date"])
        if len({r["date"] for r in series}) != len(series):
            raise ValueError("Duplicate reservoir area/week")
        norms = defaultdict(list)
        for row in series:
            if reference_year - 20 <= row["isoYear"] < reference_year:
                norms[row["week"]].append(row["fillPct"])
        by_week = {(r["isoYear"], r["week"]): r["fillPct"] for r in series}
        for year in range(reference_year - 20, reference_year):
            if (year, 53) not in by_week and (year, 52) in by_week and (year + 1, 1) in by_week:
                norms[53].append((by_week[year, 52] + by_week[year + 1, 1]) / 2)
        # The API only publishes the current reference period. Identify matching
        # years explicitly so that older reconstructed snapshots retain their own normals.
        matches_current_period = all(
            (area, week) in published
            and abs(statistics.median(norms[week]) - published[area, week]["medianPct"]) < 0.002
            for week in range(1, 54)
        )
        with_norms = []
        for row in series:
            comparable = norms[row["week"]]
            # The reference is retrospective for dates before the end of that 20-year period.
            envelope = (
                published[area, row["week"]]
                if matches_current_period
                else dict(
                    medianPct=r4(statistics.median(comparable)),
                    minPct=r4(min(comparable)),
                    maxPct=r4(max(comparable)),
                )
            )
            full = dict(row, **envelope, referenceYears=len(comparable))
            archive.append(dict(area=area, **full))
            with_norms.append(full)
        last = with_norms[-1].copy()
        last.update(
            gapToMedianPp=r4(last["fillPct"] - last["medianPct"]),
            history=with_norms[-52:],
            observations=len(series),
            historySince=series[0]["date"],
        )
        current[area] = last
    to_csv(out, "reservoirs.csv", sorted(archive, key=lambda r: (r["date"], r["area"])))
    return current, len(archive)


def hydro(reports, out):
    rows = []
    latest = {}
    for n, report in enumerate(reports):
        for area, z in report["areas"].items():
            rec = dict(
                area=area,
                weekEnding=report["weekEnding"],
                published=report["published"],
                forecastWeekEnding=report["forecastWeekEnding"],
                source=report["source"],
                **z,
            )
            rows.append(rec)
            if n == len(reports) - 1:
                latest[area] = dict(rec)
    to_csv(out, "hydrology-reports.csv", rows)
    matches = []
    for previous, current in zip(reports, reports[1:]):
        if previous["forecastWeekEnding"] != current["weekEnding"]:
            continue
        for area in NAMES:
            prior = previous["areas"][area]
            actual = current["areas"][area]["inflowTwh"]
            forecast = prior["forecastInflowTwh"]
            baseline = prior["inflowTwh"]
            if any(v is None for v in (actual, forecast, baseline)):
                continue
            e = round(abs(actual - forecast), 3)
            eb = round(abs(actual - baseline), 3)
            matches.append(
                dict(
                    area=area,
                    weekEnding=current["weekEnding"],
                    issued=previous["published"],
                    observedPublished=current["published"],
                    estimatedActualTwh=actual,
                    inflowOutlookTwh=forecast,
                    priorWeekTwh=baseline,
                    absoluteErrorTwh=e,
                    persistenceAbsoluteErrorTwh=eb,
                    outcome="win" if e < eb else "loss" if e > eb else "tie",
                    forecastSource=previous["source"],
                    actualSource=current["source"],
                )
            )
    to_csv(out, "hydrology-evaluation.csv", matches)
    for area in NAMES:
        tests = [r for r in matches if r["area"] == area]
        latest[area]["history"] = [
            {
                k: r[k]
                for k in (
                    "weekEnding",
                    "published",
                    "balanceTwh",
                    "inflowTwh",
                    "inflowPctNormal",
                    "precipTwh",
                    "forecastInflowTwh",
                    "forecastWeekEnding",
                    "source",
                )
            }
            for r in rows
            if r["area"] == area
        ]
        latest[area]["publishedOutlookScore"] = dict(
            n=len(tests),
            maeTwh=r4(statistics.mean(t["absoluteErrorTwh"] for t in tests)),
            persistenceMaeTwh=r4(statistics.mean(t["persistenceAbsoluteErrorTwh"] for t in tests)),
            wins=sum(t["outcome"] == "win" for t in tests),
            losses=sum(t["outcome"] == "loss" for t in tests),
            ties=sum(t["outcome"] == "tie" for t in tests),
        )
    return latest


def metric_series(payload, area_attr, group_attr):
    store = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for zone in payload["data"]:
        area = zone["id"]
        if area not in ZONES:
            continue
        for row in zone["attributes"][area_attr]:
            instant = datetime.fromisoformat(row["startTime"])
            day = instant.astimezone(OSLO).date().isoformat()
            key = instant.astimezone(timezone.utc).isoformat()
            group = row[group_attr]
            points = store[area][day][group]
            if key in points:
                raise ValueError("Duplicate Elhub interval")
            points[key] = row["quantityKwh"]
    daily = {}
    for area, days in store.items():
        daily[area] = {}
        for date_, groups in sorted(days.items()):
            expected = hours_on_day(date_)
            if any(len(hours) != expected for hours in groups.values()):
                raise ValueError(f"Incomplete Elhub day {area} {date_}")
            daily[area][date_] = {g: sum(hour.values()) / 1e6 for g, hour in sorted(groups.items())}
    return daily


def sum_groups(rows):
    out = defaultdict(float)
    for r in rows:
        for g, v in r.items():
            out[g] += v
    return dict(sorted(out.items()))


def border_energy(payload, first, last):
    sums = defaultdict(lambda: [0.0, 0.0, set()])
    for zone in payload["data"]:
        area = zone["id"]
        if area not in ZONES:
            continue
        for row in zone["attributes"]["exchangePerMbaHour"]:
            instant = row["startTime"]
            day = date_end(instant)
            other = row["adjacentPriceArea"]
            if not first <= day <= last or other in (area, "*"):
                continue
            v = sums[area, other]
            if instant in v[2]:
                raise ValueError("Duplicate exchange interval")
            v[0] += row["exchangeInQuantityKwh"] / 1e6
            v[1] += row["exchangeOutQuantityKwh"] / 1e6
            v[2].add(instant)
    required = sum(
        hours_on_day((date.fromisoformat(first) + timedelta(days=i)).isoformat())
        for i in range((date.fromisoformat(last) - date.fromisoformat(first)).days + 1)
    )

    def rows(k, items):
        return [
            dict(
                area=k,
                counterparty=adj,
                importGwh=r4(vol[0]),
                exportGwh=r4(vol[1]),
                netExportGwh=r4(vol[1] - vol[0]),
                intervals=len(vol[2]),
                expectedIntervals=int(required),
            )
            for adj, vol in sorted(items.items())
        ]

    national = defaultdict(lambda: [0.0, 0.0, set()])
    for (area, other), vol in sums.items():
        if other in ZONES:
            continue
        n = national[other]
        n[0] += vol[0]
        n[1] += vol[1]
        n[2].update(vol[2])
    return {
        area: rows(area, {adj: v for (aa, adj), v in sums.items() if aa == area}) for area in ZONES
    } | {"NO": rows("NO", national)}


def period_energy(raw, first, last, out):
    gen = metric_series(json.loads(raw["power"]), "productionPerGroupMbaHour", "productionGroup")
    con = metric_series(json.loads(raw["demand"]), "consumptionPerGroupMbaHour", "consumptionGroup")
    if set(gen) != set(ZONES) or set(con) != set(ZONES):
        raise ValueError("Missing zone from Elhub")
    days = sorted(set(gen["NO1"]))
    if any(sorted(gen[a]) != days or sorted(con[a]) != days for a in ZONES):
        raise ValueError("Gaps in regional coverage")
    # Elhub can publish yesterday's meter data after the daily check. Retain the
    # latest 28 observed local days while waiting for a new complete delivery day.
    days = days[-28:]
    if len(days) != 28:
        raise ValueError("Elhub has fewer than 28 jointly observed days in the requested window")
    for dataset in [gen, con]:
        dataset["NO"] = {day: sum_groups([dataset[a][day] for a in ZONES]) for day in days}
    loss = defaultdict(list)
    for row in split_csv(raw["gridloss"]):
        day = date_end(row["START_TIME"])
        area = row["PRICE_AREA"]
        if day in days and area in ZONES:
            loss[area, day].append(float(row["GRIDLOSS_MWH"]) / 1000)
    dcent = {}
    for row in split_csv(raw["datacentre"]):
        day = row["USAGE_DATE"]
        area = row["PRICE_AREA"]
        if day in days and area in ZONES:
            dcent[area, day] = float(row["VOLUME_KWH"]) / 1e6

    def extra(a, d, which):
        areas = ZONES if a == "NO" else [a]
        if which == "grid":
            vals = [
                sum(loss[k, d]) if len(loss.get((k, d), [])) == hours_on_day(d) else None
                for k in areas
            ]
        else:
            vals = [dcent.get((k, d)) for k in areas]
        return None if any(v is None for v in vals) else r4(sum(vals))

    flows = border_energy(json.loads(raw["exchange"]), first, last)
    all_rows = []
    mix = []
    snapshot = {}
    borders = []
    for a in NAMES:
        daily = []
        for day in days:
            g, c = gen[a][day], con[a][day]
            row = dict(
                date=day,
                generationGwh=r4(sum(g.values())),
                consumptionGwh=r4(sum(c.values())),
                householdGwh=r4(c.get("household")),
                cabinGwh=r4(c.get("cabin")),
                hydroGwh=r4(g.get("hydro")),
                windGwh=r4(g.get("wind")),
                solarGwh=r4(g.get("solar")),
                gridLossGwh=extra(a, day, "grid"),
                dataCentreGwh=extra(a, day, "dc"),
            )
            daily.append(row)
            all_rows.append(dict(area=a, **row))
            for kind, values in [("consumption", c), ("generation", g)]:
                mix.extend(
                    dict(area=a, date=day, metric=kind, group=group, energyGwh=r4(v))
                    for group, v in values.items()
                )
        sel = [d for d in days if first <= d <= last]
        if len(sel) != 7:
            raise ValueError("Missing dates in the report week")
        g = sum_groups(gen[a][d] for d in sel)
        c = sum_groups(con[a][d] for d in sel)

        def weekly(key):
            vals = [r[key] for r in daily if r["date"] in sel]
            return round(sum(vals), 4) if all(v is not None for v in vals) else None

        snapshot[a] = dict(
            generationGwh=r4(sum(g.values())),
            consumptionGwh=r4(sum(c.values())),
            generationMixGwh={k: r4(v) for k, v in g.items()},
            consumptionMixGwh={k: r4(v) for k, v in c.items()},
            gridLossGwh=weekly("gridLossGwh"),
            dataCentreGwh=weekly("dataCentreGwh"),
            reportedBorders=flows[a],
            daily=daily,
            latest=daily[-1],
        )
        borders.extend(dict(weekEnding=last, **r) for r in flows[a])
    to_csv(out, "energy-daily.csv", all_rows)
    to_csv(out, "energy-by-sector.csv", mix)
    to_csv(out, "metered-exchange.csv", borders)
    return snapshot


def norgepris(raw, cutoff, out):
    rows = []
    for item in split_csv(raw):
        if item["PRICE_AREA"] not in ZONES or item["DATE"] > cutoff.isoformat():
            continue
        rows.append(
            dict(
                date=item["DATE"],
                area=item["PRICE_AREA"],
                group=(
                    "household"
                    if item["CONSUMPTION_GROUP"] == "Household"
                    else (
                        "cabin"
                        if item["CONSUMPTION_GROUP"] == "Cabins and holiday properties"
                        else item["CONSUMPTION_GROUP"]
                    )
                ),
                reportedCount=int(item["COUNT_NORWAYPRICE"]),
                totalMeters=int(item["COUNT"]),
            )
        )
    to_csv(out, "norgespris.csv", rows)
    day = max(r["date"] for r in rows)
    snap = {}
    for zone in NAMES:
        details = {}
        for group in ("cabin", "household"):
            subset = [
                r
                for r in rows
                if r["date"] == day and r["group"] == group and (zone == "NO" or r["area"] == zone)
            ]
            if not subset:
                continue
            count = sum(r["reportedCount"] for r in subset)
            total = sum(r["totalMeters"] for r in subset)
            suppressed = any(r["reportedCount"] == 0 for r in subset)
            details[group] = dict(
                enrolled=None if suppressed else count,
                totalMeters=total,
                enrolmentPct=None if suppressed else r4(count / total * 100),
                includesSuppression=suppressed,
                visibleEnrolledCount=count,
            )
        snap[zone] = dict(date=day, **details)
    return snap


def eurostat(raw, cutoff, out):
    values = {}
    rows = []
    fuels = {
        "total": "TOTAL",
        "hydro": "RA100",
        "wind": "RA300",
        "solar": "RA400",
        "renewables": "RA000",
        "fossil": "FE",
        "nuclearAndOther": "N9000",
    }
    for code, name in COUNTRIES.items():
        v = json.loads(raw["eurostat_" + code])
        dims = v["id"]
        idx = {k: v["dimension"][k]["category"]["index"] for k in dims}
        country = {}
        for month in sorted(idx["time"]):
            if month >= cutoff.strftime("%Y-%m"):
                continue
            metrics = {}
            for short, eu_code in fuels.items():
                keys = dict(freq="M", geo=code, time=month, unit="GWH", siec=eu_code)
                flat = reduce(
                    lambda n, item: n * item[1] + idx[item[0]][keys[item[0]]],
                    zip(dims, v["size"]),
                    0,
                )
                metrics[short + "Gwh"] = v["value"].get(str(flat))
            if metrics["totalGwh"] is not None:
                country[month] = metrics
                rows.append(dict(country=code, month=month, **metrics))
        values[code] = country
    common = set.intersection(*(set(v) for v in values.values()))
    month = max(common)
    data = [
        dict(
            country=code,
            name=COUNTRIES[code],
            month=month,
            **by_month[month],
            history=[
                dict(month=m, totalGwh=by_month[m]["totalGwh"])
                for m in sorted(by_month)
                if m <= month
            ],
        )
        for code, by_month in values.items()
    ]
    to_csv(out, "nordic-generation.csv", rows)
    return data


def physical_exchange(payload, first, last, out):
    if (
        payload["unit"] != "GW"
        or payload["attributes"]["sign_convention"] != "positive = import, negative = export"
        or "CC BY 4.0" not in payload["license"]
    ):
        raise ValueError("Check Energy-Charts physical-flow units, sign and reuse terms")
    minutes = payload["interval_minutes"]
    instants = [
        datetime.fromisoformat(r["timestamp"]).astimezone(timezone.utc) for r in payload["data"]
    ]
    if len(instants) != len(set(instants)):
        raise ValueError("Duplicate physical-flow intervals")
    first_dt = datetime.combine(date.fromisoformat(first), time(), OSLO).astimezone(timezone.utc)
    last_dt = datetime.combine(
        date.fromisoformat(last) + timedelta(days=1), time(), OSLO
    ).astimezone(timezone.utc)
    expected = int((last_dt - first_dt).total_seconds() / (60 * minutes))
    if any(i < first_dt or i >= last_dt for i in instants):
        raise ValueError("Unexpected physical-flow delivery date")
    result = []
    total_border_energy = []
    for series in payload["series"]:
        key = series["id"]
        if key == "sum":
            continue
        # Average GW multiplied by interval hours yields GWh directly.
        values = [
            r["values"][key] * minutes / 60
            for r in payload["data"]
            if r["values"].get(key) is not None
        ]
        total_border_energy.append(-math.fsum(values))
        result.append(
            dict(
                counterparty=series["name"],
                weekEnding=last,
                importGwh=r4(sum(v for v in values if v > 0)),
                exportGwh=r4(-sum(v for v in values if v < 0)),
                netExportGwh=r4(-sum(values)),
                intervals=len(values),
                expectedIntervals=expected,
            )
        )
    net_export = (
        r4(math.fsum(total_border_energy))
        if all(r["intervals"] == expected for r in result)
        else None
    )
    aggregate = [r["values"].get("sum") for r in payload["data"]]
    if (
        net_export is not None
        and len(aggregate) == expected
        and all(v is not None for v in aggregate)
    ):
        total_gwh = -sum(aggregate) * minutes / 60
        # The source independently rounds each individual border and its net aggregate in GW.
        rounding_tolerance_gwh = expected * minutes / 60 * 0.0005 * (len(result) + 1)
        if abs(total_gwh - net_export) > rounding_tolerance_gwh:
            raise ValueError(
                "Summed border GWh disagree with the provider's separate net-flow series"
            )
    to_csv(out, "physical-exchange.csv", result)
    return dict(
        weekEnding=last,
        intervalMinutes=minutes,
        rows=result,
        netExportGwh=net_export,
        source="Fraunhofer ISE Energy-Charts",
        license=payload["license"],
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 12, 5))
    parser.add_argument("--out", type=Path, default=Path("release"))
    parser.add_argument("--cache", type=Path, default=Path(".market-cache"))
    parser.add_argument("--previous", type=Path, help="Published release whose border flows are kept when their provider is unavailable")
    args = parser.parse_args()
    cutoff, out, cache = args.as_of, args.out, args.cache
    cache.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    cache_date = cache / "snapshot-date.txt"
    if cache_date.exists() and cache_date.read_text().strip() != cutoff.isoformat():
        raise ValueError("Choose a separate cache directory for each snapshot date")
    cache_date.write_text(cutoff.isoformat() + "\n")
    urls = inputs(cutoff)
    with ThreadPoolExecutor(max_workers=4) as pool:
        raw = dict(
            pool.map(lambda it: (it[0], cached(it[1], cache, it[0] + ".source")), urls.items())
        )
    reports = build_reports(cache, cutoff)
    latest = reports[-1]
    end = latest["weekEnding"]
    first = (date.fromisoformat(end) - timedelta(days=6)).isoformat()
    if date.fromisoformat(end) > cutoff:
        raise ValueError("report period falls after cutoff")
    ref_year = date.fromisoformat(end).isocalendar().year
    res, storage_count = storage(
        json.loads(raw["reservoir"]), json.loads(raw["seasonalReferences"]), ref_year, end, out
    )
    if any(a["date"] != end for a in res.values()):
        raise ValueError("Reservoir and hydrology periods disagree")
    hydro_data = hydro(reports, out)
    energy = period_energy(raw, first, end, out)
    scheme = norgepris(raw["norgespris"], cutoff, out)
    region = eurostat(raw, cutoff, out)
    flow_url = "https://api.energy-charts.info/v2/cbpf?" + urlencode(
        dict(country="no", start=first, end=end)
    )
    flow_file = f"physical-{first}-{end}.json"
    flow_status = "Downloaded"
    try:
        flow_bytes = cached(flow_url, cache, flow_file)
        physical = physical_exchange(json.loads(flow_bytes), first, end, out)
        urls["physicalFlow"] = flow_url
        raw["physicalFlow"] = flow_bytes
    except (OSError, ValueError, KeyError) as error:
        # No open source has all six borders, so keep the last published week under its own date.
        if args.previous is None:
            raise
        print(f"Kept the published border flows ({type(error).__name__})")
        published = json.loads((args.previous / "market.json").read_text(encoding="utf-8"))
        physical = published["physicalExchange"]
        flow_url = next(s["api"] for s in published["sources"] if s["id"] == "flows")
        flow_status = "Retained"
        to_csv(out, "physical-exchange.csv", physical["rows"])
    areas = {}
    for area, title in NAMES.items():
        areas[area] = dict(
            name=title,
            reservoir=res[area],
            hydrology=hydro_data[area],
            energy=energy[area],
            norgespris=scheme[area],
        )
    sources = [
        dict(
            id="reservoirs",
            name="NVE reservoir statistics",
            source="Norwegian Water Resources and Energy Directorate",
            coverage="Weekly reservoir fill, estimated stored energy and current capacity for Norway and five bidding zones",
            url=NVE_DOC,
            api=urls["reservoir"],
            method="https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/",
            license="NLOD",
            terms=NVE_DOC,
            status="Downloaded",
        ),
        dict(
            id="hydrology",
            name="NVE hydroclimate and water balance",
            source="Norwegian Water Resources and Energy Directorate",
            coverage="Weekly hydrological balance, precipitation energy and usable inflow in six regions. Fourteen dated reports include forecasts for the following numbered week.",
            url=NVE_HYDRO,
            api=latest["source"],
            license="NLOD",
            terms=NVE_HYDRO,
            status="Downloaded",
        ),
        dict(
            id="elhub",
            name="Elhub metered electricity",
            source="Elhub AS",
            coverage="Hourly area load and generation by sector plus metered exchanges to the counterparties in Elhub’s dataset",
            url="https://api.elhub.no/energy-data-api/price-areas",
            api=ELHUB_API,
            license="CC BY 4.0",
            terms=ELHUB_CATALOG,
            status="Downloaded",
        ),
        dict(
            id="elhub-public",
            name="Elhub public data catalogue",
            source="Elhub AS",
            coverage="Grid losses, data-centre consumption and household and cabin participation in the Norgespris scheme",
            url=ELHUB_CATALOG,
            api=urls["norgespris"],
            license="CC BY 4.0",
            terms=ELHUB_CATALOG,
            status="Downloaded",
        ),
        dict(
            id="eurostat",
            name="Eurostat net electricity generation",
            source="Eurostat",
            coverage="Monthly net generation by fuel for Denmark, Finland, Norway and Sweden. Last common month is selected. Country totals exclude station own use.",
            url=EU_TABLE,
            api=EU_API,
            license="Eurostat reuse with source acknowledgement",
            terms=EU_TERMS,
            status="Downloaded",
        ),
        dict(
            id="flows",
            name="Norwegian cross-border physical flows",
            source="Fraunhofer ISE Energy-Charts",
            coverage="Norwegian physical exchange with Denmark, Finland, Germany, the Netherlands, Sweden and the UK. Positive source power denotes imports.",
            url="https://www.energy-charts.info/",
            api=flow_url,
            license="CC BY 4.0",
            terms="https://api.energy-charts.info/",
            status=flow_status,
        ),
        dict(
            id="statnett",
            name="Statnett system operation",
            source="Statnett SF",
            coverage="Operational flow, frequency, reserves and national production and consumption. The 2025 annual facts are credited individually.",
            url=STATNETT,
            api="https://driftsdata.statnett.no/restapi/",
            license="Official reference links and attributed annual facts",
            terms=STATNETT,
            status="Linked source",
        ),
        dict(
            id="entsoe",
            name="ENTSO-E Transparency Platform",
            source="ENTSO-E and reporting TSOs",
            coverage="Nordic generation, load, cross-border flow and outages. Reuse depends on the data item.",
            url="https://transparency.entsoe.eu/",
            terms="https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions",
            license="Item-specific",
            status="Linked source",
        ),
        dict(
            id="capacity",
            name="Nordic RCC, JAO and NUCS",
            source="Nordic Regional Coordination Centre",
            coverage="Published transmission-capacity domains and outage notices. Flow and commercial capacity have different meanings.",
            url="https://nordic-rcc.net/flow-based/data-tools/",
            terms="https://nordic-rcc.net/flow-based/data-tools/",
            license="Check the provider and product",
            status="Linked source",
        ),
        dict(
            id="svk",
            name="Swedish system operations",
            source="Svenska kraftnät",
            coverage="Swedish load, generation and exchange by bidding zone",
            url="https://www.svk.se/om-kraftsystemet/kontrollrummet/",
            terms="https://www.svk.se/aktorsportalen/marknadsinformation/",
            license="Check dataset terms",
            status="Linked source",
        ),
        dict(
            id="fingrid",
            name="Finnish wind forecasts",
            source="Fingrid",
            coverage="Forecasts covering 72 hours, updated every 15 minutes. Day-ahead market prices enter later forecast updates.",
            url="https://data.fingrid.fi/en/datasets/245",
            terms="https://data.fingrid.fi/en/datasets/245",
            license="CC BY",
            status="Linked source",
        ),
        dict(
            id="energinet",
            name="Danish energy data",
            source="Energinet",
            coverage="Danish market and system data",
            url="https://www.energidataservice.dk/",
            terms="https://www.energidataservice.dk/",
            license="Check dataset terms",
            status="Linked source",
        ),
        dict(
            id="esett",
            name="Nordic imbalance settlement",
            source="eSett",
            coverage="Imbalance prices and volumes for settlement analysis",
            url="https://opendata.esett.com/",
            terms="https://www.esett.com/esett-api/",
            license="Check dataset terms",
            status="Linked source",
        ),
    ]
    downloads = [
        {"file": "reservoirs.csv", "label": "Weekly reservoir archive", "rows": storage_count},
        {
            "file": "hydrology-reports.csv",
            "label": "Dated hydrology reports",
            "rows": len(reports) * len(NAMES),
        },
        {"file": "hydrology-evaluation.csv", "label": "Official inflow outlook evaluation"},
        {"file": "energy-daily.csv", "label": "Daily generation, load, losses and data centres"},
        {"file": "energy-by-sector.csv", "label": "Generation and demand by sector"},
        {
            "file": "metered-exchange.csv",
            "label": "Weekly metered exchange by recorded counterparty",
        },
        {
            "file": "norgespris.csv",
            "label": "Norgespris participation by region and household group",
        },
        {
            "file": "physical-exchange.csv",
            "label": "National physical flows by international border",
        },
        {"file": "nordic-generation.csv", "label": "Nordic monthly net generation by fuel"},
    ]
    for item in downloads:
        if "rows" not in item:
            with (out / item["file"]).open(encoding="utf-8") as f:
                item["rows"] = sum(1 for _ in f) - 1
    product = {
        "schemaVersion": 1,
        "asOf": cutoff.isoformat(),
        "period": {
            "label": latest["week"],
            "start": first,
            "end": end,
            "nvePublished": latest["published"],
            "forecastWeekEnding": latest["forecastWeekEnding"],
            "medianStartYear": ref_year - 20,
            "medianEndYear": ref_year - 1,
            "meteringStart": energy["NO"]["daily"][0]["date"],
            "meteringEnd": energy["NO"]["daily"][-1]["date"],
            "nordicMonth": region[0]["month"],
            "timeZone": "Europe/Oslo",
        },
        "areas": areas,
        "nordic": region,
        "physicalExchange": physical,
        "sources": sources,
        "downloads": downloads,
        "statnett": {
            "period": "2025",
            "source": STATNETT_REPORT,
            "generationTwh": 161.9,
            "consumptionTwh": 139.2,
            "netExportTwh": 22.9,
            "productionSurplusTwh": 22.7,
            "units": "TWh",
            "method": "Statnett reports cross-border net exports from measured exchange and computes the production surplus from national production and consumption.",
        },
        "notes": [
            "NVE measures water levels in a sample and publishes weekly fill. Its stored TWh field is an illustrative energy estimate equal to fill times current capacity. National and individual area estimates are calculated separately. The seasonal range uses the previous 20 calendar years. For years without an ISO week 53, NVE interpolates between weeks 52 and 1. Historical charts use this retrospective reference. Three early NO1 observations exceed 100 percent of reference capacity in the data.",
            "Elhub covers metered generation and end-use consumption. Grid losses are reported separately. The difference between these two series alone does not measure net exports. Daily data-centre use is part of total consumption and should not be added to it.",
            "Elhub reported exchanges are meter-based settlement data. Tables exclude self-area entries and show only recorded named counterparties. Elhub does not enumerate all foreign NO2 cables here. National rows count foreign counterparties only. The separate Energy-Charts national physical flow table covers six international borders and uses quarter-hour averaged power.",
            "NVE precipitation is the hydro-energy equivalent of precipitation in TWh. Usable inflow and hydrological balance are calculated quantities. Dry-weather values rounded to 0.0 TWh can still have a positive percentage of normal. Blank values are preserved.",
            "NVE inflow outlooks are published during the target week. Their evaluation uses the next report's first published estimate and prior-week persistence. This is an evaluation of NVE in-week outlooks, not independently issued seven-day-ahead forecasts.",
            "Norgespris counts meters and the denominator is Elhub's eligible group total as reported. Under 100 individuals can be suppressed as zero by the source. Aggregate shares with suppression are withheld.",
            "The Nordic table uses the latest available common calendar month. Eurostat national net generation and Elhub metering differ in coverage and period. Iceland had no values in this Eurostat monthly extract.",
            "Data are released as dated snapshots. Provider APIs can revise earlier records. A current re-download cannot establish what a model knew on a historical decision date.",
        ],
    }
    (out / "market.json").write_text(
        json.dumps(product, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    )
    export_paths = [out / "market.json"] + [out / d["file"] for d in downloads]
    source_manifest = {
        "snapshot": cutoff.isoformat(),
        "note": "API revisions can change future re-downloads. Original PDF publications remain linked.",
        "files": [
            dict(id=id_, url=url, sha256=hashlib.sha256(raw[id_]).hexdigest())
            for id_, url in urls.items()
        ],
        "reports": [{k: r[k] for k in ("week", "published", "source", "sha256")} for r in reports],
        "outputs": [
            {
                "file": name.name,
                "bytes": name.stat().st_size,
                "sha256": hashlib.sha256(name.read_bytes()).hexdigest(),
            }
            for name in sorted(export_paths)
        ],
    }
    (out / "market-provenance.json").write_text(
        json.dumps(source_manifest, indent=2, ensure_ascii=False) + "\n"
    )
    print(
        f"Exported {storage_count:,} reservoir observations, {len(reports)} NVE reports and {len(energy['NO']['daily'])} metering days across five zones."
    )


if __name__ == "__main__":
    main()
