"""Update a tracked five-area daily reference from a small recent eSett request and any missing days."""

# SPDX-License-Identifier: Apache-2.0
import argparse
import csv
import hashlib
import io
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.error import URLError

from build_regional_inputs import (
    API,
    CC0,
    DAILY_HEADER,
    DAY,
    LICENSE_PAGE,
    REVISION_DAYS,
    START,
    TERMS,
    ZONES,
    atomic,
    csv_bytes,
    dates,
    day_prices,
    decode_response,
    fetch,
    iso,
    json_bytes,
    midnight,
    oslo_today,
    physical_hours,
    query,
    sha,
    stamp,
)

LATEST = "regional-daily-latest.csv"
STATUS = "regional-daily-status.json"
SEED = "regional-daily.csv"
MAX_ABSENT = 4  # an hour of quarters: the mean of the rest was 0.8 EUR/MWh off on average, repeating the day before 16


@contextmanager
def publication_lock(directory):
    """Serialize repeated invocations for the same checkout using a host-local advisory lock."""
    token = sha(str(directory.resolve()).encode())[:32]
    lock_dir = (
        Path(tempfile.gettempdir()) / f"teralab-regional-locks-{getattr(os, 'getuid', lambda: 0)()}"
    )
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    with (lock_dir / (token + ".lock")).open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0, 2)
            if not lock.tell():
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_UN)


def read_daily(path):
    body = path.read_bytes()
    reader = csv.DictReader(io.StringIO(body.decode()))
    if reader.fieldnames != DAILY_HEADER:
        raise ValueError(f"Unexpected regional CSV header in {path}")
    rows = {}
    for raw in reader:
        day = date.fromisoformat(raw["date"])
        vals = [raw[z] for z in ZONES]
        if day in rows or day < START or int(raw["deliveryHours"]) != physical_hours(day):
            raise ValueError(f"Duplicate, invalid date or incorrect day length in {path} at {day}")
        if any(not Decimal(value).is_finite() for value in vals):
            raise ValueError(f"Non-finite area price in {path} at {day}")
        rows[day] = [str(day), physical_hours(day), *vals]
    if not rows:
        raise ValueError(f"Empty regional reference file {path}")
    return rows, sha(body)


def request_windows(existing, first, through):
    recent = through - (REVISION_DAYS - 1) * DAY
    needed = [d for d in dates(first, through + DAY) if d >= recent or d not in existing]
    windows = []
    for d in needed:
        if windows and windows[-1][1] == d and (d - windows[-1][0]).days < 30:
            windows[-1] = (windows[-1][0], d + DAY)
        else:
            windows.append((d, d + DAY))
    return windows


def published_mean(day, values):
    """Mean of the intervals eSett has published for an incomplete day. A model input only, never an outcome."""
    keys = {iso(midnight(day) + timedelta(minutes=m)) for m in range(0, 60 * physical_hours(day), 15)}
    found = {z: [values[k][z] for k in keys if z in values.get(k, {})] for z in ZONES}
    return {z: float(round(sum(v) / len(v), 6)) for z, v in found.items()}


def changed_zones(old, new):
    return [z for i, z in enumerate(ZONES, 2) if Decimal(old[i]) != Decimal(new[i])]


def publish(out, data, status):
    """The status is the commit marker. Keep the last readable CSV if a write fails."""
    csv_path, status_path = out / LATEST, out / STATUS
    old = csv_path.read_bytes() if csv_path.exists() else None
    changed = old != data
    if changed:
        atomic(csv_path, data)
    try:
        atomic(status_path, json_bytes(status))
    except BaseException:
        if changed and old is not None:
            atomic(csv_path, old)
        elif changed:
            csv_path.unlink(missing_ok=True)
        raise


def update(out, seed=None, through=None, retrieve=fetch, today=None, checked_at=None):
    today = today or oslo_today()
    through = through or today - DAY
    checked_at = checked_at or stamp()
    if through < START or through >= today:
        raise ValueError("Choose an already finished Europe/Oslo delivery date")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with publication_lock(out):
        latest = out / LATEST
        status_file = out / STATUS
        seed = Path(seed) if seed else out / SEED
        previous = json.loads(status_file.read_bytes()) if status_file.is_file() else {}
        if not seed.is_file() and not latest.is_file():
            raise FileNotFoundError(
                f"Supply the tracked historical daily CSV via --seed, or restore {latest}"
            )
        base, seed_sha = read_daily(seed) if seed.is_file() else ({}, None)
        seed_dates = sorted(base)
        previous_hash_mismatch = False
        if latest.is_file():
            tracked, actual_hash = read_daily(latest)
            previous_hash_mismatch = bool(
                previous.get("outputSha256") and actual_hash != previous["outputSha256"]
            )
            base.update(tracked)
        if max(base) > through:
            raise ValueError(
                "Requested end date precedes a tracked data row, so the archive was retained"
            )
        first = min(base)
        windows = request_windows(base, first, through)
        requests, failures, added, revised, incomplete = [], [], [], [], []
        observations = list(previous.get("rowObservationLog", []))
        verified = 0
        for start, stop in windows:
            url = query(start, stop)
            try:
                values, source = decode_response(retrieve(url), start, stop)
            except (OSError, URLError, ValueError, KeyError, TypeError, ArithmeticError) as error:
                failures.append(
                    {
                        "from": str(start),
                        "stopExclusive": str(stop),
                        "source": url,
                        "error": f"{type(error).__name__} {str(error)[:260]}",
                    }
                )
                # The source did not answer, so what it published earlier for a missing day still stands.
                incomplete += [
                    r
                    for r in previous.get("incompleteSourceDays", [])
                    if str(start) <= r["date"] < str(stop)
                    and date.fromisoformat(r["date"]) not in base
                ]
                continue
            requests.append(source)
            for d in dates(start, stop):
                row, _, _, missing = day_prices(d, values)
                if missing:
                    incomplete.append(
                        {
                            "date": str(d),
                            "retainedPrior": d in base,
                            "absentNativeIntervalsByArea": missing,
                            **(
                                {"publishedMeanEurMWh": published_mean(d, values)}
                                if max(missing.values()) <= MAX_ABSENT
                                else {}
                            ),
                        }
                    )
                    continue
                verified += 1
                if d not in base:
                    added.append(str(d))
                    observations.append(
                        {
                            "date": str(d),
                            "seenAt": source["observedAt"],
                            "event": "first tracked complete daily row",
                            "valuesEurMWh": row[2:],
                        }
                    )
                else:
                    changed = changed_zones(base[d], row)
                    if changed:
                        revised.append(str(d))
                        observations.append(
                            {
                                "date": str(d),
                                "seenAt": source["observedAt"],
                                "event": "revised tracked daily row",
                                "zones": changed,
                                "previousValuesEurMWh": base[d][2:],
                                "valuesEurMWh": row[2:],
                            }
                        )
                base[d] = row
        sorted_dates = sorted(base)
        unpublished = [str(d) for d in dates(first, through + DAY) if d not in base]
        data = csv_bytes([DAILY_HEADER, *[base[d] for d in sorted_dates]])
        if failures and not requests:
            state = "source_unavailable"
        elif failures or incomplete or unpublished:
            state = "partial"
        else:
            state = "current"
        status = {
            "dataset": "Five-area Norwegian daily day-ahead settlement reference",
            "status": state,
            "checkedAt": checked_at,
            "lastSuccessfulSourceCheckAt": max(
                (r["observedAt"] for r in requests),
                default=previous.get("lastSuccessfulSourceCheckAt"),
            ),
            "lastCompleteVerificationAt": (
                checked_at if state == "current" else previous.get("lastCompleteVerificationAt")
            ),
            "requestedThrough": str(through),
            "firstCompleteDay": str(sorted_dates[0]),
            "lastCompleteDay": str(sorted_dates[-1]),
            "completeDays": len(base),
            "unit": "EUR/MWh",
            "zoneOrder": list(ZONES),
            "timezone": "Europe/Oslo",
            "revisionDays": REVISION_DAYS,
            "verifiedDaysThisRun": verified,
            "addedDates": added,
            "revisedDates": revised,
            "incompleteSourceDays": incomplete,
            "unpublishedDates": unpublished,
            "providerErrors": failures,
            "requests": requests,
            "seed": (
                {
                    "file": seed.name,
                    "sha256": seed_sha,
                    "firstDate": str(seed_dates[0]),
                    "lastDate": str(seed_dates[-1]),
                }
                if seed_dates
                else previous.get("seed")
            ),
            "output": LATEST,
            "outputSha256": sha(data),
            "reconciledPriorHashMismatch": previous_hash_mismatch,
            "rowObservationLog": observations,
            "description": "Completely observed days from eSett EXP14. Existing rows survive partial or unavailable provider data. The row observation log starts with additions or changes after the tracked historical seed.",
            "source": API,
            "publisherLicenseDeclaration": LICENSE_PAGE,
            "license": CC0,
            "terms": TERMS,
        }
        publish(out, data, status)
        return status


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("."))
    ap.add_argument(
        "--seed",
        type=Path,
        help="Immutable historical daily CSV, default regional-daily.csv inside --out",
    )
    ap.add_argument(
        "--through",
        type=date.fromisoformat,
        help="Last delivery day to check, default yesterday in Europe/Oslo",
    )
    ap.add_argument(
        "--require-current",
        action="store_true",
        help="Return an unsuccessful exit code if any provider request or delivery date is incomplete",
    )
    args = ap.parse_args()
    result = update(args.out, args.seed, args.through)
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "status",
                    "checkedAt",
                    "lastCompleteDay",
                    "completeDays",
                    "verifiedDaysThisRun",
                    "addedDates",
                    "revisedDates",
                    "unpublishedDates",
                    "providerErrors",
                )
            },
            indent=2,
        )
    )
    if args.require_current and result["status"] != "current":
        raise SystemExit(2)
