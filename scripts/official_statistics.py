"""Daily metadata-driven SSB and SCB release checks for the Norwegian system page."""

# SPDX-License-Identifier: Apache-2.0
import argparse
import copy
import csv
import fcntl
import json
import math
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from daily_fundamentals import (
    UA,
    atomic_json,
    promote,
    put,
    read,
    source_json,
    stamp,
    standard_error,
)

SSB = "https://data.ssb.no/api/pxwebapi/v2/tables"
SCB = "https://statistikdatabasen.scb.se/api/v2/tables"
SWEDEN_PAGE = (
    "https://www.scb.se/en/finding-statistics/statistics-by-subject-area/energy/"
    "energy-supply-and-use/monthly-electricity-statistics-including-switches-of-electricity-supplier/"
    "pong/tables-and-graphs/import-and-export-of-electricity-{year}/"
)
BALANCE = {
    "production": "1",
    "hydro": "1.1",
    "wind": "1.2",
    "solar": "1.3",
    "thermal": "1.4",
    "gross_imports": "2",
    "gross_exports": "3",
    "gross_consumption": "4",
    "pumped_storage": "5",
    "grid_loss_and_statistical_difference": "6",
    "consumption": "7",
    "household_use": "7.4",
}
HOUSEHOLD = {
    "energy": "KraftprisUA",
    "grid": "NettleieUA",
    "before_tax": "KraftOgNettUA",
    "gross": "KraftOgNettIA",
    "net": "KraftOgNettIUStrSt",
    "support": "StoetteMyndighet",
}
BUSINESS = {"services_energy": "2", "other_manufacturing_energy": "3", "industry_energy": "4"}
META = {
    "ssb_balance": ("Statistics Norway electricity balance", "Monthly", "system.csv"),
    "ssb_retail": (
        "Statistics Norway household and business prices",
        "Quarterly",
        "system-retail.csv",
    ),
    "scb_sweden": ("Swedish-Norwegian bilateral electricity flow", "Monthly", "system-sweden.csv"),
}


def px(base, table, selected=None):
    params = {"lang": "en"}
    if selected is None:
        path = "metadata"
    else:
        path = "data"
        params["outputFormat"] = "json-stat2"
        params.update({f"valueCodes[{dim}]": ",".join(codes) for dim, codes in selected.items()})
    url = f"{base}/{table}/{path}?" + urlencode(params)
    j = source_json(url)
    if (
        j.get("class") != "dataset"
        or "Tid" not in j["id"]
        or j["extension"]["px"]["tableid"] != table
    ):
        raise ValueError(f"Unexpected JSON-stat2 metadata for {table}")
    issue = datetime.fromisoformat(j["updated"].replace("Z", "+00:00"))
    if issue.tzinfo is None or issue > datetime.now(timezone.utc) + timedelta(minutes=2):
        raise ValueError(f"Unexpected release timestamp from table {table}")
    return j, url


def series_codes(meta, period_type):
    keys = meta["dimension"]["Tid"]["category"]["index"]
    expected = r"\d{4}M(?:0[1-9]|1[0-2])" if period_type == "month" else r"\d{4}K[1-4]"
    return sorted(k for k in keys if re.fullmatch(expected, k))


def cell(j, units, **coordinate):
    dims = j["id"]
    values = j["value"]
    n = 0
    if set(dims) != set(coordinate):
        raise ValueError("Provider dimensions differ from the selected variables")
    for dim, size in zip(dims, j["size"], strict=True):
        idx = j["dimension"][dim]["category"]["index"]
        k = idx.index(coordinate[dim]) if isinstance(idx, list) else idx[coordinate[dim]]
        n = n * size + k
    unit = j["dimension"]["ContentsCode"]["category"]["unit"][coordinate["ContentsCode"]]["base"]
    if unit.lower() != units.lower():
        raise ValueError(f"Provider unit is {unit}, expected {units}")
    value = values.get(str(n)) if isinstance(values, dict) else values[n]
    if not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError("Missing official observation for " + str(coordinate))
    return value


def balance(old):
    meta, _ = px(SSB, "14091")
    months = series_codes(meta, "month")[-13:]
    if len(months) != 13:
        raise ValueError("Expected 13 national balance months")
    j, url = px(
        SSB, "14091", {"Produk2": list(BALANCE.values()), "ContentsCode": ["Kraft"], "Tid": months}
    )
    rows = []
    for mo in months:
        row = {"period": mo.replace("M", "-"), "unit": "MWh"}
        for key, code in BALANCE.items():
            v = cell(j, "MWh", Produk2=code, ContentsCode="Kraft", Tid=mo)
            if int(v) != v:
                raise ValueError("SSB balance is not expressed in whole MWh")
            row[key] = int(v)
        row["net_exports"] = row["gross_exports"] - row["gross_imports"]
        checks = [
            row["production"] - sum(row[k] for k in ("hydro", "wind", "solar", "thermal")),
            row["production"] - row["net_exports"] - row["gross_consumption"],
            row["gross_consumption"]
            - row["pumped_storage"]
            - row["grid_loss_and_statistical_difference"]
            - row["consumption"],
        ]
        if any(abs(x) > 2 for x in checks):
            raise ValueError("SSB national energy identities did not reconcile")
        rows.append(row)
    national = {
        **old["national"],
        **rows[-1],
        "published_on": j["updated"][:10],
        "published_at": j["updated"],
    }
    return (
        {"monthly": rows, "national": national},
        rows,
        {
            "api_url": url,
            "period": rows[0]["period"] + " through " + rows[-1]["period"],
            "published_on": j["updated"][:10],
            "published_at": j["updated"],
        },
        rows[-1]["period"],
    )


def retail(old):
    with ThreadPoolExecutor(2) as ex:
        a, b = [r.result()[0] for r in [ex.submit(px, SSB, t) for t in ("09387", "14491")]]
    quarter = max(set(series_codes(a, "quarter")) & set(series_codes(b, "quarter")))
    h, hu = px(SSB, "09387", {"ContentsCode": list(HOUSEHOLD.values()), "Tid": [quarter]})
    b, bu = px(
        SSB,
        "14491",
        {"Kraftpriser": list(BUSINESS.values()), "ContentsCode": ["KraftprisEA"], "Tid": [quarter]},
    )
    obs = {
        key: cell(h, "øre/kWh", ContentsCode=code, Tid=quarter) for key, code in HOUSEHOLD.items()
    }
    obs.update(
        {
            key: cell(b, "øre/kWh", Kraftpriser=code, ContentsCode="KraftprisEA", Tid=quarter)
            for key, code in BUSINESS.items()
        }
    )
    obs["taxes"] = round(obs["gross"] - obs["before_tax"], 1)
    if (
        abs(obs["energy"] + obs["grid"] - obs.pop("before_tax")) > 0.21
        or abs(obs["gross"] - obs["support"] - obs["net"]) > 0.11
    ):
        raise ValueError("SSB household bill components failed their rounding identities")
    issue = max(h["updated"], b["updated"])
    period = quarter.replace("K", "-Q")
    record = {**old["retail"], **obs, "period": period, "published_at": issue}
    return (
        {"retail": record},
        [record],
        {
            "period": period,
            "published_on": issue[:10],
            "published_at": issue,
            "api_url": hu,
            "business_api_url": bu,
            "household_published_at": h["updated"],
            "business_published_at": b["updated"],
            "tax_method": "Total bill including taxes minus total bill excluding taxes, before government support.",
        },
        period,
    )


class SwedishTable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.row = None
        self.cell = None
        self.section = None
        self.norway = {}

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if self.row is not None and tag in ("td", "th"):
            self.cell = []

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)

    def handle_endtag(self, tag):
        if self.row is not None and tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and self.row:
            first = self.row[0].lower()
            if first.startswith("total net") and "import" in first and "export" in first:
                self.section = "net"
            elif first == "total import":
                self.section = "imports"
            elif first == "total export":
                self.section = "exports"
            elif first == "norway" and self.section:
                if self.section in self.norway or len(self.row) < 13:
                    raise ValueError("Ambiguous Norway row in Statistics Sweden publication")
                values = []
                for txt in self.row[1:13]:
                    value = re.sub(r"\s", "", txt).replace("‑", "-").replace("−", "-")
                    values.append(int(value) if re.fullmatch(r"-?\d+", value) else None)
                self.norway[self.section] = values
            self.row = None


def scb_publication(year):
    url = SWEDEN_PAGE.format(year=year)
    with urlopen(Request(url, headers={"User-Agent": UA}), timeout=30) as response:
        page = response.read().decode("utf-8")
    parser = SwedishTable()
    parser.feed(page)
    if set(parser.norway) != {"net", "imports", "exports"}:
        raise ValueError(f"SCB has not published all three Norway rows for {year}")
    return parser.norway, url


def sweden(old):
    meta, _ = px(SCB, "TAB5930")
    months = series_codes(meta, "month")
    if not months:
        raise ValueError("Statistics Sweden has no monthly release")
    existing = {r["period"]: r for r in old["sweden_monthly"]}
    last_year = int(months[-1][:4])
    start = max(
        min(existing).replace("-", "M") if existing else months[-1][:4] + "M01",
        str(last_year - 1) + "M01",
    )
    months = [m for m in months if m >= start]
    j, api = px(
        SCB,
        "TAB5930",
        {"Land": ["ImportNorge", "ExportNorge"], "ContentsCode": ["000005J8"], "Tid": months},
    )
    pages = {y: scb_publication(y) for y in sorted({m[:4] for m in months})}
    for mo in months:
        parsed, _ = pages[mo[:4]]
        i = int(mo[-2:]) - 1
        imp = cell(j, "GWh", Land="ImportNorge", ContentsCode="000005J8", Tid=mo)
        exp = cell(j, "GWh", Land="ExportNorge", ContentsCode="000005J8", Tid=mo)
        net = parsed["net"][i]
        if (
            net is None
            or parsed["imports"][i] != imp
            or parsed["exports"][i] != exp
            or abs(imp - exp - net) > 1
        ):
            raise ValueError(
                f"SCB API and independently published bilateral table disagree for {mo}"
            )
        period = mo.replace("M", "-")
        existing[period] = {
            "period": period,
            "country": "Sweden",
            "unit": "GWh",
            "gross_exports": imp,
            "gross_imports": exp,
            "net_exports": net,
        }
    rows = [existing[t] for t in sorted(existing)]
    period = rows[-1]["period"]
    published = j["updated"]
    return (
        {"sweden_monthly": rows},
        rows,
        {
            "url": pages[str(last_year)][1],
            "api_url": api,
            "period": rows[0]["period"] + " through " + period,
            "published_at": published,
            "published_on": published[:10],
            "license": "CC BY 4.0 for the publication table, CC0 for the statistical database",
            "terms_url": "https://www.scb.se/om-scb/om-scb.se-och-anvandningsvillkor",
            "attribution": "Source: Statistics Sweden. Swedish Energy Agency is the statistical authority for TAB5930. Gross values are reoriented to Norway. The separately rounded published net is retained.",
        },
        period,
    )


def stored_period(id_, s):
    return (
        s["national"]["period"]
        if id_ == "ssb_balance"
        else s["retail"]["period"] if id_ == "ssb_retail" else s["sweden_monthly"][-1]["period"]
    )


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def refresh(data, cache):
    started = stamp()
    old = read(data / "system.json")
    new = copy.deepcopy(old)
    sources = {s["id"]: s for s in new["sources"]}
    state = data / "official-statistics-status.json"
    last = {r["id"]: r for r in read(state)["sources"]} if state.exists() else {}
    funcs = {"ssb_balance": balance, "ssb_retail": retail, "scb_sweden": sweden}
    checks = []
    with tempfile.TemporaryDirectory(prefix=".statistics-", dir=data) as tmp, ThreadPoolExecutor(
        3
    ) as pool:
        stage = Path(tmp)
        files = []
        jobs = {k: pool.submit(f, old) for k, f in funcs.items()}
        for k, job in jobs.items():
            prior = last.get(k, {})
            name, cadence, filename = META[k]
            rec = {
                "id": k,
                "name": name,
                "cadence": cadence,
                "period": stored_period(k, old),
                "providerPublishedAt": sources[k].get(
                    "published_at", sources[k].get("published_on")
                ),
                "checkedAt": stamp(),
                "lastSuccessfulCheck": prior.get("lastSuccessfulCheck"),
                "lastObservationChange": prior.get("lastObservationChange"),
                "source": sources[k]["url"],
            }
            try:
                fields, rows, src, period = job.result()
                if period < rec["period"]:
                    raise ValueError("Latest source period moved backwards")
                changed = any(old[field] != v for field, v in fields.items())
                write_csv(stage / filename, rows)
                files.append(filename)
                new.update(fields)
                sources[k].update(src)
                rec.update(
                    status="updated" if changed else "unchanged",
                    period=period,
                    providerPublishedAt=src["published_at"],
                    lastSuccessfulCheck=stamp(),
                    lastObservationChange=stamp() if changed else rec["lastObservationChange"],
                    source=sources[k]["url"],
                    api=src["api_url"],
                )
            except Exception as error:
                rec.update(status="retained", reason=standard_error(error))
            checks.append(rec)
        if any(c["status"] == "updated" for c in checks):
            new["as_of"] = stamp()[:10]
        put(stage / "system.json", new)
        files.append("system.json")
        promote(stage, data, files)
    result = {
        "schemaVersion": 1,
        "startedAt": started,
        "finishedAt": stamp(),
        "status": "partial" if any(r["status"] == "retained" for r in checks) else "complete",
        "sources": checks,
    }
    atomic_json(state, result)
    print(json.dumps(result, ensure_ascii=False))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--data", type=Path)
    ap.add_argument("--cache", type=Path)
    args = ap.parse_args()
    data = (args.data or args.repo / "dist/data").resolve()
    cache = (args.cache or args.repo / ".forecast-cache/fundamentals").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "statistics.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        report = refresh(data, cache)
    return int(report["status"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
