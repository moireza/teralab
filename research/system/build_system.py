#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the dated Norwegian market snapshot. Python 3.9+, standard library."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
AS_OF = "2026-12-05"
MONTHS = [f"2025-{month:02d}" for month in (10, 11, 12)]
MONTHS += [f"2026-{month:02d}" for month in range(1, 11)]
STATBANK = "https://www.ssb.no/en/statbank/table/14091/"
SYSTEM_METHODS = "https://www.ssb.no/en/energi-og-industri/energi/statistikk/elektrisitet/"
RETAIL_URL = "https://www.ssb.no/en/energi-og-industri/energi/statistikk/elektrisitetspriser"
REPORT = ("https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/"
          "planer-og-analyser/kraftmarkedsaret/kraftsmarkedsaret-2025_rev.pdf#page=11")
REPORT_NEWS = ("https://www.statnett.no/om-statnett/nyheter-og-pressemeldinger/"
               "nyhetsarkiv-2026/kraftmarkedsaret-2025/")
SWEDEN = ("https://www.scb.se/en/finding-statistics/statistics-by-subject-area/energy/"
          "energy-supply-and-use/monthly-electricity-statistics-including-switches-of-"
          "electricity-supplier/pong/tables-and-graphs/import-and-export-of-electricity-2026/")
CC_BY = "https://creativecommons.org/licenses/by/4.0/"
SSB_TERMS = "https://www.ssb.no/en/api"
SCB_TERMS = "https://www.scb.se/about-website?menu=open"
BALANCE_CODES = {
    "production": "1", "hydro": "1.1", "wind": "1.2", "solar": "1.3", "thermal": "1.4",
    "gross_imports": "2", "gross_exports": "3", "gross_consumption": "4",
    "pumped_storage": "5", "grid_loss_and_statistical_difference": "6",
    "consumption": "7", "household_use": "7.4",
}

# Source: Statistics Norway, table 14091, 17 November 2026 edition, CC BY 4.0.
# Column order is October 2025 through October 2026. Values in MWh.
PUBLISHED_BALANCE = {
    "production": [13205225, 14850565, 15782194, 17782573, 13519385, 12468376, 10730050, 11461738, 11374921, 10388061, 10329140, 10577936, 12745740],
    "hydro": [11531859, 13392061, 13863750, 16002328, 12127170, 10655649, 8957845, 10242965, 10229428, 9230058, 9234694, 9220862, 10737896],
    "wind": [1474789, 1234998, 1690575, 1584742, 1234874, 1617168, 1519483, 957096, 905578, 862490, 824048, 1141172, 1795608],
    "solar": [9087, 2161, 998, 868, 1995, 18374, 46035, 62924, 64152, 80590, 55806, 28791, 11404],
    "thermal": [189490, 221346, 226871, 194636, 155346, 177185, 206687, 198754, 175764, 214922, 214591, 187112, 200832],
    "gross_imports": [1242123, 1050721, 1291669, 860123, 1774033, 2374534, 2175895, 1462636, 862833, 1459134, 1468033, 1027402, 1286165],
    "gross_exports": [2804363, 2955870, 3298662, 2459712, 990609, 1780243, 1513372, 2184246, 2344959, 2377906, 1949674, 1670231, 2420275],
    "gross_consumption": [11642985, 12945416, 13775201, 16182984, 14302809, 13062667, 11392573, 10740128, 9892795, 9469289, 9847499, 9935107, 11611630],
    "pumped_storage": [130429, 40967, 75580, 13225, 8057, 41204, 61193, 149139, 273137, 55896, 55654, 73604, 89218],
    "grid_loss_and_statistical_difference": [614009, 725998, 795995, 976015, 836704, 680540, 528441, 506528, 490638, 454424, 474222, 494874, 620787],
    "consumption": [10898547, 12178451, 12903626, 15193744, 13458048, 12340923, 10802938, 10084462, 9129020, 8958969, 9317623, 9366629, 10901625],
    "household_use": [3296343, 4173298, 4656198, 6099021, 5392616, 4338180, 3451014, 2892971, 2196178, 2046076, 2227746, 2507520, 3338066],
}

RETAIL = {
    "period": "2026-Q3", "published_at": "2026-11-16T07:00:00Z",
    "unit": "øre/kWh", "energy": 117.0, "grid": 40.3, "taxes": 44.3, "support": 78.2,
    "gross": 201.6, "net": 123.4, "industry_energy": 46.3, "services_energy": 107.1,
    "other_manufacturing_energy": 104.3, "source_url": RETAIL_URL,
}

# Original observations from the three Norway rows presented by Statistics Sweden.
# Column order is Sweden's imports, exports, and net imports.
# Relabeling the direction preserves all reported values, including separate rounding.
SWEDISH_OBSERVATIONS = [
    ("2026-01", 560, 326, 233), ("2026-02", 309, 337, -28),
    ("2026-03", 39, 1255, -1216), ("2026-04", 88, 1014, -926),
    ("2026-05", 221, 643, -422), ("2026-06", 317, 182, 135),
    ("2026-07", 240, 568, -328), ("2026-08", 51, 634, -583),
    ("2026-09", 105, 366, -261),
]


def balance_api_url():
    """Create SSB's documented PxWebApi v2 GET for the pinned observation window."""
    params = {"lang": "en", "valueCodes[Produk2]": ",".join(BALANCE_CODES.values()),
              "valueCodes[ContentsCode]": "Kraft",
              "valueCodes[Tid]": ",".join(period.replace("-", "M") for period in MONTHS),
              "outputFormat": "json-stat2"}
    return "https://data.ssb.no/api/pxwebapi/v2/tables/14091/data?" + urlencode(params)


def parse_api(dataset):
    """Index a JSON-stat2 array using its dimension IDs, sizes and category indices."""
    dimensions = dataset["id"]
    if set(dimensions) != {"Produk2", "ContentsCode", "Tid"}:
        raise ValueError("The dimensions of Statistics Norway table 14091 have changed")
    indices = {}
    for dimension in dimensions:
        index = dataset["dimension"][dimension]["category"]["index"]
        indices[dimension] = {value: i for i, value in enumerate(index)} if isinstance(index, list) else index
    output = {}
    for field, code in BALANCE_CODES.items():
        output[field] = []
        for period in MONTHS:
            coordinate = {"Produk2": code, "ContentsCode": "Kraft", "Tid": period.replace("-", "M")}
            position = 0
            for dimension, size in zip(dimensions, dataset["size"]):
                position = position * size + indices[dimension][coordinate[dimension]]
            values = dataset["value"]
            value = values.get(str(position)) if isinstance(values, dict) else values[position]
            if not isinstance(value, (float, int)) or int(value) != value:
                raise ValueError(f"Missing or non-integer MWh for {field} in {period}")
            output[field].append(int(value))
    return output


def read_remote():
    request = Request(balance_api_url(), headers={"Accept": "application/json",
                      "User-Agent": "Norwegian-Market-Research/1.0"})
    with urlopen(request, timeout=30) as response:
        return parse_api(json.load(response))


def build_snapshot():
    monthly = []
    for index, period in enumerate(MONTHS):
        row = {"period": period, "unit": "MWh"}
        row.update({key: values[index] for key, values in PUBLISHED_BALANCE.items()})
        row["net_exports"] = row["gross_exports"] - row["gross_imports"]
        if abs(row["production"] - sum(row[key] for key in ("hydro", "wind", "solar", "thermal"))) > 2:
            raise ValueError(f"Unreconciled generation for {period}")
        if abs(row["production"] - row["net_exports"] - row["gross_consumption"]) > 2:
            raise ValueError(f"Unreconciled energy balance for {period}")
        if abs(row["gross_consumption"] - row["pumped_storage"]
               - row["grid_loss_and_statistical_difference"] - row["consumption"]) > 2:
            raise ValueError(f"Unreconciled end use for {period}")
        monthly.append(row)
    national = dict(monthly[-1], source_url=STATBANK, published_on="2026-11-17",
                    published_at="2026-11-17T07:00:00Z",
                    consumption_basis="Net end use after pumped storage and grid losses/statistical difference")
    corridors = [
        {"country": country, "interconnector": name, "direction": "Export from Norway",
         "value": value, "unit": "TWh", "period": "2025", "source_url": REPORT}
        for country, name, value in [
            ("Great Britain", "North Sea Link", 9.8), ("Denmark", "Skagerrak 1–4", 8.3),
            ("Germany", "NordLink", 8.0)]
    ]
    sweden = [
        {"period": period, "country": "Sweden", "unit": "GWh",
         "gross_exports": exports, "gross_imports": imports, "net_exports": net}
        for period, exports, imports, net in SWEDISH_OBSERVATIONS
    ]
    for row in sweden:
        if abs(row["gross_exports"] - row["gross_imports"] - row["net_exports"]) > 1:
            raise ValueError(f"Swedish flow rounding larger than one GWh in {row['period']}")
    if round(RETAIL["energy"] + RETAIL["grid"] + RETAIL["taxes"] - RETAIL["support"], 1) != RETAIL["net"]:
        raise ValueError("Household average price does not reconcile")
    return {
        "as_of": AS_OF, "national": national, "monthly": monthly, "corridors": corridors,
        "sweden_monthly": sweden, "retail": RETAIL,
        "notes": {
            "periods": "Entire local calendar month, quarter or year. Norway uses Europe/Oslo and Sweden uses Europe/Stockholm. An energy total is not an instantaneous flow.",
            "national": "Norway including Svalbard. Generation and use come from Elhub and SSB's Svalbard survey. Statnett reports cross-border imports and exports monthly to SSB.",
            "flows": "Net exports are positive out of Norway. Gross imports and exports are nonnegative. Domestic consumption is available gross or net of pumping, grid losses and statistical difference.",
            "corridors": "Three selected 2025 gross export facts from Statnett's transmission-grid meter series, which excludes regional-grid interchanges. Denmark aggregates four Skagerrak links.",
            "sweden_monthly": "Bilateral, all Norway-Sweden links, preliminary. Reoriented from Sweden's reporting side. Published net is preserved. Independently rounded gross amounts can differ from net by 1 GWh.",
            "retail": "Norwegian national quarterly averages. Household energy and grid are exclusive of taxes, support is the weighted reduction across the two government schemes. Industry means energy-intensive manufacturing. Business energy prices exclude grid rent and taxes.",
        },
        "sources": [
            {"id": "ssb_balance", "title": "Statistics Norway. Electricity balance, table 14091",
             "url": STATBANK, "methods_url": SYSTEM_METHODS, "api_url": balance_api_url(), "published_on": "2026-11-17", "published_at": "2026-11-17T07:00:00Z",
             "period": "2025-10 through 2026-10", "license": "CC BY 4.0", "license_url": CC_BY,
             "terms_url": SSB_TERMS, "attribution": "Source: Statistics Norway, table 14091. Net exports calculated as exports less imports."},
            {"id": "ssb_retail", "title": "Statistics Norway. Electricity prices, tables 09387 and 14491",
             "url": RETAIL_URL, "published_at": RETAIL["published_at"], "period": RETAIL["period"],
             "license": "CC BY 4.0", "license_url": CC_BY, "terms_url": SSB_TERMS,
             "attribution": "Source: Statistics Norway, tables 09387 and 14491."},
            {"id": "scb_sweden", "title": "Statistics Sweden. Import and export of electricity 2026",
             "url": SWEDEN, "published_on": "2026-11-12", "period": "2026-01 through 2026-09",
             "license": "CC BY 4.0", "license_url": CC_BY, "terms_url": SCB_TERMS,
             "attribution": "Source: Statistics Sweden. Original published figures. Direction labels expressed from Norway's perspective."},
            {"id": "statnett_corridors", "title": "Statnett. Kraftmarkedsåret 2025, page 11",
             "url": REPORT, "announcement_url": REPORT_NEWS, "published_at": "2026-04-17T10:11:00+02:00",
             "revised_on": "2026-04-20", "period": "2025", "license": None,
             "scope": "Three cited numeric facts from the report. No report illustrations, prose or raw operational feed are redistributed. An open license for the report or live API has not been verified."},
        ],
    }


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def compare_published(old, new):
    return [
        {"period": period, "field": field, "pinned": old[field][i], "current": new[field][i]}
        for field in BALANCE_CODES for i, period in enumerate(MONTHS) if old[field][i] != new[field][i]
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    parser.add_argument("--verify-ssb", action="store_true",
                        help="Compare the pinned series to the current SSB API; report revisions and exit")
    parser.add_argument("--api-url", action="store_true", help="Print the reproducible SSB query and exit")
    args = parser.parse_args()
    if args.api_url:
        print(balance_api_url())
        return
    if args.verify_ssb:
        differences = compare_published(PUBLISHED_BALANCE, read_remote())
        print(json.dumps({"field_months_compared": len(BALANCE_CODES) * len(MONTHS),
                          "revisions": differences}, indent=2))
        return
    result = build_snapshot()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    result_file = args.output_dir / "system.json"
    result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_csv(args.output_dir / "system.csv", result["monthly"])
    write_csv(args.output_dir / "system-sweden.csv", result["sweden_monthly"])
    write_csv(args.output_dir / "system-corridors.csv", result["corridors"])
    write_csv(args.output_dir / "system-retail.csv", [result["retail"]])
    print(f"{len(MONTHS)} monthly power balances. sha256 {hashlib.sha256(result_file.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
