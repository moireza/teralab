"""Prepare the frozen NO2 level extract and pair it with the preceding bulletin schedule."""

import argparse
import csv
import datetime as dt
import json
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE = (
    "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/HentOffentligData"
)
START = "2023-11-01"
END = "2026-11-29"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source-json",
        type=Path,
        help="Previously downloaded official HentOffentligData JSON",
    )
    parser.add_argument(
        "--reservoir-csv",
        type=Path,
        help="Optional published Kraftobservatoriet multi-area extract for checking levels",
    )
    parser.add_argument("--out", type=Path, default=Path("no2-reservoir-input.csv"))
    args = parser.parse_args()
    if args.source_json:
        source = args.source_json.read_bytes()
    else:
        with urlopen(
            Request(SOURCE, headers={"User-Agent": "Kraftobservatoriet open research"}),
            timeout=90,
        ) as resp:
            source = resp.read()
    rows = [r for r in json.loads(source) if r["omrType"] == "EL" and r["omrnr"] == 2]
    records = {dt.date.fromisoformat(r["dato_Id"]): r for r in rows}
    if len(records) != len(rows):
        raise ValueError("Duplicate NVE observation dates")
    published = None
    if args.reservoir_csv:
        with args.reservoir_csv.open() as source_csv:
            published = {
                r["date"]: float(r["fillPct"])
                for r in csv.DictReader(source_csv)
                if r["area"] == "NO2"
            }
    with args.out.open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "week_ending",
                "fill_percent",
                "prior_report_next_scheduled_publication_oslo",
            ]
        )
        for ending, record in sorted(records.items()):
            day = ending.isoformat()
            if day < START or day > END:
                continue
            if ending.isoweekday() != 7:
                raise ValueError("Invalid NVE Sunday close")
            level = round(record["fyllingsgrad"] * 100, 4)
            if published is not None and abs(published[day] - level) > 0.000051:
                raise ValueError("Published data disagree with official source")
            prior = records[ending - dt.timedelta(days=7)]
            writer.writerow(
                [day, format(level, ".4f"), prior["neste_Publiseringsdato"]]
            )


if __name__ == "__main__":
    main()
