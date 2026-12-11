"""Regression checks for source isolation, date coverage, and retention."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import daily_fundamentals as d


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.s = d.Snapshot(self.data, self.data, self.data)
        self.prior = {
            "period": "2026-12-04",
            "lastSuccessfulCheck": "2026-12-05T12:00:00Z",
            "lastChangedAt": "2026-12-05T12:00:00Z",
        }
        self.target = self.data / "nve-current.json"
        d.put(self.target, {"period": "2026-12-04", "areas": {"NO": {"fillPct": 42}}})
        self.original = self.target.read_bytes()

    def test_provider_timeout_retains_prior_bytes_and_delivery_period(self):
        with patch.object(self.s, "reservoir", side_effect=TimeoutError("temporarily unavailable")):
            result = d.collect_one(self.s, "reservoir", self.prior)
        self.assertEqual("retained", result["status"])
        self.assertEqual("2026-12-04", result["period"])
        self.assertEqual(self.prior["lastSuccessfulCheck"], result["lastSuccessfulCheck"])
        self.assertEqual(self.original, self.target.read_bytes())

    def test_missing_feed_is_not_reported_as_a_retained_or_completed_one(self):
        self.target.unlink()
        with patch.object(self.s, "reservoir", side_effect=ValueError("empty response")):
            result = d.collect_one(self.s, "reservoir", {})
        self.assertEqual("unavailable", result["status"])
        self.assertIsNone(result["period"])

    def test_older_candidate_cannot_replace_more_recent_source_date(self):
        def older(stage):
            d.put(stage / self.target.name, {"period": "2026-11-29"})
            return d.Product([self.target.name], "2026-11-29")

        with patch.object(self.s, "reservoir", side_effect=older):
            result = d.collect_one(self.s, "reservoir", self.prior)
        self.assertEqual("retained", result["status"])
        self.assertEqual(self.original, self.target.read_bytes())

    def test_failed_second_file_rolls_back_first_file(self):
        first = self.data / "a.csv"
        second = self.data / "b.json"
        first.write_text("original A")
        second.write_text("original B")
        with tempfile.TemporaryDirectory(dir=self.data) as tmp:
            stage = Path(tmp)
            (stage / "a.csv").write_text("new A")
            (stage / "b.json").write_text("new B")
            move = os.replace

            def fail_once(a, b):
                if Path(a) == stage / "b.json":
                    raise OSError("simulated filesystem interruption")
                return move(a, b)

            with patch.object(d.os, "replace", side_effect=fail_once):
                with self.assertRaises(OSError):
                    d.promote(stage, self.data, ["a.csv", "b.json"])
        self.assertEqual("original A", first.read_text())
        self.assertEqual("original B", second.read_text())

    def test_weather_retains_one_failed_station_and_advances_four_others(self):
        name = "met-forecast-snapshot.json"
        old = {
            "issued_at": "2026-12-05T14:00:00Z",
            "source": "https://api.met.no/",
            "daily": [{"temperature_c": 3.0, "wind_ms": 1.25}],
        }
        fresh = {**old, "issued_at": "2026-12-06T08:00:00Z"}
        d.put(self.data / name, {"locations": {z: old for z in d.ZONES}})

        def get(zone, now):
            if zone == "NO3":
                raise TimeoutError()
            return zone, fresh

        helper = SimpleNamespace(get_official=get, LICENSE="CC BY 4.0")
        with patch.object(self.s, "helper", return_value=helper):
            result = d.collect_one(self.s, "met", {})
        self.assertEqual("partial", result["status"])
        stored = d.read(self.data / name)["locations"]
        self.assertEqual(old, stored["NO3"])
        self.assertEqual(fresh, stored["NO2"])
        self.assertEqual(old["issued_at"], result["detail"]["stations"]["NO3"]["providerIssuedAt"])

    def test_skagerrak_week_survives_an_hour_of_missing_readings_only(self):
        def week(missing):
            def fetch(path, *args):
                d.put(Path(args[-1]) / "system-skagerrak.json", {
                    "rows": 2016 - missing, "intervals_expected": 2016, "intervals_missing": missing,
                    "net_energy_estimate_mwh": None if missing > 12 else 1.0, "last": {"interval_start_utc": "2026-12-10T22:55:00Z"}})
            return fetch

        with patch.object(self.s, "command", side_effect=week(12)):
            self.assertEqual(12, self.s.skagerrak(self.data).detail["missingIntervals"])
        with patch.object(self.s, "command", side_effect=week(13)):
            with self.assertRaises(ValueError):
                self.s.skagerrak(self.data)


if __name__ == "__main__":
    unittest.main()
