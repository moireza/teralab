"""Offline known-answer and failure tests with explicitly synthetic provider responses."""

# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import build_regional_inputs as build
import refresh_regional_daily as live

D = date.fromisoformat


def fixtures(first, stop, mutate=None):
    rows = []
    for d in build.dates(first, stop):
        minutes = 15 if d >= build.QUARTER_START else 60
        t = build.midnight(d)
        while t < build.midnight(d + build.DAY):
            for i, area in enumerate(build.ZONES):
                # True derived reference takes negative, zero and positive values in the five zones.
                row = {
                    "mba": area,
                    "timestampUTC": build.iso(t),
                    "imblSalesPrice": 20 + i,
                    "imblPurchasePrice": 20 + i,
                    "imblSpotDifferencePrice": 22,
                }
                if mutate:
                    mutate(d, t, row)
                rows.append(row)
            t += timedelta(minutes=minutes)
    return json.dumps(rows).encode()


def source_factory(mutate=None, fail=None):
    calls = []

    def get(url):
        params = parse_qs(urlsplit(url).query)
        start, stop = [
            datetime.fromisoformat(params[k][0].replace("Z", "+00:00"))
            .astimezone(build.OSLO)
            .date()
            for k in ("start", "end")
        ]
        if params["mba"] != list(build.ZONES.values()):
            raise ValueError("A full five-area request is required")
        calls.append((start, stop))
        if fail and fail(start):
            raise OSError("simulated source outage")
        return fixtures(start, stop, mutate)

    return get, calls


def seed(out, first, last, omit=()):
    rows = [build.DAILY_HEADER]
    for day in build.dates(first, last + build.DAY):
        if day not in omit:
            rows.append(
                [str(day), build.physical_hours(day), *[f"{n}.000000" for n in (-2, -1, 0, 1, 2)]]
            )
    p = out / live.SEED
    p.write_bytes(build.csv_bytes(rows))
    return p


class ArchiveRefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.out = Path(self.temp.name)
        self.first, self.through, self.today = map(D, ("2026-11-01", "2026-12-05", "2026-12-06"))

    def tearDown(self):
        self.temp.cleanup()

    def run_update(self, source):
        return live.update(self.out, through=self.through, retrieve=source, today=self.today)

    def test_cold_checkout_refetches_only_fifteen_days_and_repairs_separate_hole(self):
        seedfile = seed(self.out, self.first, self.through - build.DAY, [D("2026-11-04")])
        frozen = seedfile.read_bytes()
        fetch, calls = source_factory()
        result = self.run_update(fetch)
        self.assertEqual(
            calls, [(D("2026-11-04"), D("2026-11-05")), (D("2026-11-21"), D("2026-12-06"))]
        )
        self.assertEqual(result["addedDates"], ["2026-11-04", "2026-12-05"])
        self.assertEqual(result["status"], "current")
        self.assertEqual(result["verifiedDaysThisRun"], 16)
        self.assertEqual(seedfile.read_bytes(), frozen)
        self.assertEqual(result["outputSha256"], build.sha((self.out / live.LATEST).read_bytes()))
        again, calls = source_factory()
        repeat = self.run_update(again)
        self.assertEqual(calls, [(D("2026-11-21"), D("2026-12-06"))])
        self.assertEqual(repeat["outputSha256"], result["outputSha256"])
        self.assertEqual(len(repeat["rowObservationLog"]), 2)

    def test_null_retains_existing_complete_row_and_defers_new_day(self):
        seed(self.out, self.first, self.through - build.DAY)

        def remove(d, t, row):
            if (
                d in (D("2026-12-01"), self.through)
                and t == build.midnight(d)
                and row["mba"] == "NO4"
            ):
                row["imblSpotDifferencePrice"] = None

        get, _ = source_factory(remove)
        result = self.run_update(get)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["unpublishedDates"], ["2026-12-05"])
        self.assertEqual(
            [r["retainedPrior"] for r in result["incompleteSourceDays"]], [True, False]
        )
        # One quarter is missing, so the mean of the rest is kept as a model input, also through a later outage.
        mean = {"NO1": -2.0, "NO2": -1.0, "NO3": 0.0, "NO4": 1.0, "NO5": 2.0}
        self.assertEqual(result["incompleteSourceDays"][1]["publishedMeanEurMWh"], mean)
        self.assertNotIn("2026-12-05", (self.out / live.LATEST).read_text())
        outage = self.run_update(source_factory(fail=lambda start: True)[0])
        self.assertEqual(
            [(r["date"], r["publishedMeanEurMWh"]) for r in outage["incompleteSourceDays"]],
            [("2026-12-05", mean)],
        )
        self.assertTrue(
            all(
                r["absentNativeIntervalsByArea"] == {"NO4": 1}
                for r in result["incompleteSourceDays"]
            )
        )
        self.assertEqual((self.out / live.SEED).read_bytes(), (self.out / live.LATEST).read_bytes())
        recovered, _ = source_factory()
        self.assertEqual(self.run_update(recovered)["addedDates"], ["2026-12-05"])

    def test_outage_preserves_previous_csv_and_last_check(self):
        seed(self.out, self.first, self.through)
        get, _ = source_factory()
        previous = self.run_update(get)
        failed, _ = source_factory(fail=lambda _: True)
        result = self.run_update(failed)
        self.assertEqual(result["status"], "source_unavailable")
        self.assertEqual(len(result["providerErrors"]), 1)
        self.assertEqual(result["outputSha256"], previous["outputSha256"])
        self.assertEqual(
            result["lastSuccessfulSourceCheckAt"], previous["lastSuccessfulSourceCheckAt"]
        )
        self.assertEqual(
            result["lastCompleteVerificationAt"], previous["lastCompleteVerificationAt"]
        )

    def test_failure_in_old_gap_does_not_prevent_new_data(self):
        seed(self.out, self.first, self.through - build.DAY, [D("2026-11-04")])
        get, _ = source_factory(fail=lambda d: d == D("2026-11-04"))
        res = self.run_update(get)
        self.assertEqual(res["addedDates"], ["2026-12-05"])
        self.assertEqual(res["unpublishedDates"], ["2026-11-04"])
        self.assertEqual(res["status"], "partial")

    def test_revisions_record_both_values_once(self):
        seed(self.out, self.first, self.through)

        def correction(d, t, row):
            if d == self.through and row["mba"] == "NO3":
                row["imblSpotDifferencePrice"] = 24

        get, _ = source_factory(correction)
        result = self.run_update(get)
        self.assertEqual(result["revisedDates"], ["2026-12-05"])
        entry = result["rowObservationLog"][0]
        self.assertEqual(entry["zones"], ["NO3"])
        self.assertEqual(entry["previousValuesEurMWh"][2], "0.000000")
        self.assertEqual(entry["valuesEurMWh"][2], "-2.000000")
        self.assertEqual(len(self.run_update(get)["rowObservationLog"]), 1)

    def test_dst_single_price_units_and_transition(self):
        for day, length, minutes in [
            ("2022-10-30", 25, 60),
            ("2023-05-21", 24, 60),
            ("2023-05-22", 24, 15),
            ("2026-03-29", 23, 15),
            ("2026-10-25", 25, 15),
        ]:
            d = D(day)
            vals, meta = build.decode_response(fixtures(d, d + build.DAY), d, d + build.DAY)
            row, hours, native, missing = build.day_prices(d, vals)
            self.assertEqual(missing, {})
            self.assertEqual(
                row, [day, length, "-2.000000", "-1.000000", "0.000000", "1.000000", "2.000000"]
            )
            self.assertEqual((len(hours), len(native)), (length, length * 60 // minutes))
            self.assertEqual(meta["expectedAreaRows"], len(native) * 5)

    def test_malformed_duplicate_offgrid_and_mismatched_imbalance(self):
        d = self.through
        rows = json.loads(fixtures(d, d + build.DAY))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build.decode_response(json.dumps([*rows, rows[0]]).encode(), d, d + build.DAY)
        rows[0]["timestampUTC"] = build.iso(build.midnight(d) + timedelta(minutes=1))
        with self.assertRaisesRegex(ValueError, "Off-grid"):
            build.decode_response(json.dumps(rows).encode(), d, d + build.DAY)
        rows[0]["timestampUTC"] = build.iso(build.midnight(d))
        rows[0]["imblPurchasePrice"] = 999
        vals, meta = build.decode_response(json.dumps(rows).encode(), d, d + build.DAY)
        self.assertEqual(meta["invalid"], {"sales/purchase mismatch": 1})
        self.assertEqual(build.day_prices(d, vals)[3], {"NO1": 1})

    def test_publish_restores_csv_if_manifest_write_fails(self):
        previous = b"previous good bytes"
        (self.out / live.LATEST).write_bytes(previous)
        original = build.atomic

        def interrupt(path, body):
            if path.name == live.STATUS:
                raise OSError("simulated I/O failure")
            original(path, body)

        with patch.object(live, "atomic", interrupt), self.assertRaises(OSError):
            live.publish(self.out, b"new bytes", {})
        self.assertEqual((self.out / live.LATEST).read_bytes(), previous)

    def test_future_and_backdated_refreshes_cannot_truncate_history(self):
        seed(self.out, self.first, self.through)
        get, _ = source_factory()
        with self.assertRaisesRegex(ValueError, "already finished"):
            live.update(self.out, through=self.today, today=self.today, retrieve=get)
        with self.assertRaisesRegex(ValueError, "precedes"):
            live.update(self.out, through=self.through - build.DAY, today=self.today, retrieve=get)
        self.assertFalse((self.out / live.LATEST).exists())


if __name__ == "__main__":
    unittest.main()
