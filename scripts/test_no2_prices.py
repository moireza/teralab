"""The NO2 price source: SMARD must take over, with the same prices, whenever Energy-Charts cannot answer in full."""
from datetime import UTC, date, datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.append(str(Path(__file__).resolve().parents[1] / "research"))
import no2_prices as n

DAY = date(2026, 12, 18)


def price(moment):
    return float(moment.timestamp() // 900 % 97)


def energy_charts(first, last, skip=0, licence="CC BY 4.0 from Bundesnetzagentur | SMARD.de"):
    moments = list(n.instants(first, last))
    return {"bidding_zone": "NO2", "unit": "EUR / MWh", "license": licence,
            "data": [{"timestamp": t.isoformat(), "values": {"day_ahead_price": price(t)}} for t in moments[:len(moments) - skip]]}


class Provider:
    """Answers like the two providers. `down` lists the hosts that return HTTP 503."""

    def __init__(self, *down, **reply):
        self.down, self.reply, self.urls = down, reply, []

    def __call__(self, url, attempts=3):
        self.urls.append(url)
        if any(host in url for host in self.down):
            raise HTTPError(url, 503, "Service Unavailable", {}, None)
        if "energy-charts" in url:
            return json.dumps(energy_charts(DAY, DAY, **self.reply)).encode()
        weeks = [int(datetime(2026, 12, d, tzinfo=n.OSLO).timestamp() * 1000) for d in (7, 14)]
        if "index" in url:
            return json.dumps({"timestamps": weeks}).encode()
        week = int(url.rsplit("_", 1)[1].removesuffix(".json"))
        stop = week + 7 * 86_400_000
        series = [[t, price(datetime.fromtimestamp(t / 1000, UTC)) if t < stop - 86_400_000 else None] for t in range(week, stop, 900_000)]
        return json.dumps({"meta_data": {"created": week}, "series": series}).encode()


class FallbackTest(unittest.TestCase):
    def ask(self, provider, **options):
        with patch.object(n, "download", provider):
            return n.report(DAY, DAY, **options)

    def test_energy_charts_is_used_alone_when_it_answers(self):
        provider = Provider()
        self.assertEqual("Energy-Charts", self.ask(provider)[0]["provider"])
        self.assertEqual(1, len(provider.urls))

    def test_smard_gives_the_same_prices_when_energy_charts_is_down(self):
        first, _, _ = self.ask(Provider())
        found, url, _ = self.ask(Provider("energy-charts"))
        self.assertEqual("SMARD", found["provider"])
        self.assertIn("smard.de", url)
        rows = [{datetime.fromisoformat(r["timestamp"]): r["values"]["day_ahead_price"] for r in d["data"]} for d in (first, found)]
        self.assertEqual(96, len(rows[0]))
        self.assertEqual(*rows)

    def test_smard_takes_over_from_an_incomplete_or_relicensed_answer(self):
        for reply in ({"skip": 1}, {"licence": "All rights reserved"}):
            self.assertEqual("SMARD", self.ask(Provider(**reply))[0]["provider"])

    def test_an_outage_at_both_names_both(self):
        with self.assertRaisesRegex(ValueError, "energy_charts.*503.*smard.*503"):
            self.ask(Provider("energy-charts", "smard"))

    def test_a_missing_interval_stops_a_forecast_but_not_the_archive(self):
        provider = Provider("smard", skip=4)
        with self.assertRaises(ValueError):
            self.ask(provider)
        self.assertEqual(92, len(self.ask(provider, partial=True)[0]["data"]))

    def test_the_archive_gets_the_answer_with_fewest_gaps(self):
        provider = Provider(skip=8)
        real = provider.__call__
        def smard_short(url, attempts=3):
            body = real(url, attempts)
            if "quarterhour_" in url:
                data = json.loads(body)
                data["series"] = [[t, None if i == 0 else v] for i, (t, v) in enumerate(data["series"])]
                body = json.dumps(data).encode()
            return body
        with patch.object(n, "download", smard_short):
            found = n.report(DAY, DAY, partial=True)[0]
        self.assertEqual("SMARD", found["provider"])

    def test_clock_changes_and_the_hourly_era(self):
        self.assertEqual(92, len(list(n.instants(date(2026, 3, 29), date(2026, 3, 29)))))
        self.assertEqual(100, len(list(n.instants(date(2026, 10, 25), date(2026, 10, 25)))))
        self.assertEqual(24 + 96, len(list(n.instants(date(2025, 9, 30), date(2025, 10, 1)))))


if __name__ == "__main__":
    unittest.main()
