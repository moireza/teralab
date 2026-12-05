"""Verify the release workbook using Python 3.9+ and the standard library."""
import argparse
import json
import math
import statistics
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
MODELS = ("baseline", "persistence", "lear", "xgboost", "lightgbm", "nbeatsx", "ensemble")
ZONES = ("NO", "NO1", "NO2", "NO3", "NO4", "NO5")
EPOCH = date(1899, 12, 30)


def worksheet(archive, number):
    tree = ET.fromstring(archive.read(f"xl/worksheets/sheet{number}.xml"))
    result = {}
    for cell in tree.findall(".//m:c", NS):
        ref = cell.attrib["r"]
        if cell.get("t") == "e":
            raise ValueError(f"Formula error on sheet {number} at {ref}")
        v = cell.findtext("m:v", namespaces=NS)
        if v is not None:
            result[ref] = float(v) if cell.get("t", "n") == "n" else v
    return result


def equal(actual, expected, tolerance=1e-7):
    if not math.isclose(actual, expected, abs_tol=tolerance, rel_tol=1e-12):
        raise ValueError(f"Expected {expected} but found {actual}")


def day(serial):
    return (EPOCH + timedelta(days=int(serial))).isoformat()


def price_checks(score, ledger, data):
    count = int(score['C7'])
    reference_errors = []
    source = data["history"] if data else None
    if source and count != len(source):
        raise ValueError("Price observations differ from the input ledger")
    for i, model in enumerate(MODELS):
        prices, errors = [], []
        for idx in range(count):
            row = 10 + idx
            actual = ledger[f'C{row}']
            estimate = ledger[f'{chr(68+i)}{row}']
            prices.append(actual)
            errors.append(abs(actual - estimate))
            equal(ledger[f'{chr(75+i)}{row}'], errors[-1])
            if source:
                obs = source[idx]
                if day(ledger[f'B{row}']) != obs['date']:
                    raise ValueError(f"Price date mismatch at row {row}")
                equal(actual, obs['actual'])
                equal(estimate, obs[model])
        if not any(prices):
            raise ValueError("Empty price ledger")
        if i == 0:
            reference_errors = errors
        margin = [round(ref - err, 8) for ref, err in zip(reference_errors, errors)]
        if i > 0:
            for idx, value in enumerate(margin):
                equal(ledger[f'{chr(81+i)}{10+idx}'], value)
        metrics = [statistics.mean(errors), math.sqrt(statistics.mean(x*x for x in errors)),
                   sum(v > 0 for v in margin), sum(v == 0 for v in margin), sum(v < 0 for v in margin)]
        for col, value in zip('CDEFG', metrics):
            equal(score[f'{col}{12+i}'], value)
        equal(score[f'H{12+i}'], 1 - metrics[0] / statistics.mean(reference_errors))
        if data:
            reported = next(item for item in data['models'] if item['id'] == model)
            for key, value in zip(('mae', 'rmse', 'wins', 'ties', 'losses'), metrics):
                equal(reported[key], value, tolerance=0.001)
            equal(score[f'{chr(66+i)}31'], data['forecast']['models'][model])
    print(f"Verified {count} dates across {len(MODELS)} forecasts and benchmarks")


def reservoir_checks(snapshot, history, data):
    dates = {ref: day(value) for ref, value in history.items() if ref[0] == 'B' and ref[1:].isdigit() and int(ref[1:]) >= 10}
    week_end = day(snapshot['C7'])
    if list(dates.values()) != sorted(set(dates.values())) or max(dates.values()) != week_end:
        raise ValueError("Reservoir dates are incomplete or out of order")
    observations = {}
    if data:
        for row in data:
            if row['omrType'] == 'NO' and row['omrnr'] == 0:
                zone = 'NO'
            elif row['omrType'] == 'EL' and 1 <= row['omrnr'] <= 5:
                zone = f"NO{row['omrnr']}"
            else:
                continue
            if row['dato_Id'] <= week_end:
                observations[(row['dato_Id'], zone)] = row
        if len(observations) != len(dates) * len(ZONES):
            raise ValueError("Reservoir observations differ from the source count")
    for i, zone in enumerate(ZONES):
        offset = 67 + i * 3
        for ref, stamp in dates.items():
            row = ref[1:]
            fill, energy, capacity = [history[f'{chr(col)}{row}'] for col in range(offset, offset + 3)]
            if observations:
                obs = observations[(stamp, zone)]
                for value, key in zip((fill, energy, capacity), ('fyllingsgrad', 'fylling_TWh', 'kapasitet_TWh')):
                    equal(value, obs[key])
            if stamp == week_end:
                equal(snapshot[f'D{12+i}'], energy)
                equal(snapshot[f'E{12+i}'], capacity)
                equal(snapshot[f'F{12+i}'], fill)
    print(f"Verified {len(dates)} reservoir weeks in {len(ZONES)} areas through {week_end}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--price-json", type=Path, help="Model output from the price experiment")
    parser.add_argument("--nve-json", type=Path, help="NVE HentOffentligData API response")
    args = parser.parse_args()
    with ZipFile(args.workbook) as archive:
        futures, _, journal, storage, history, score, ledger = [worksheet(archive, i) for i in range(1, 8)]
    if futures['F15'] != 'Buy' or futures['F26'] != 'Filled':
        raise ValueError("Default simulated trade differs from the example")
    equal(futures['F29'], 650.4)
    equal(journal['C7'], -8.4)
    price_checks(score, ledger, json.loads(args.price_json.read_text()) if args.price_json else None)
    reservoir_checks(storage, history, json.loads(args.nve_json.read_text()) if args.nve_json else None)


if __name__ == '__main__':
    main()
