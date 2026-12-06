"""Checks for JSON-stat2 dimensions, source-level continuity and Swedish signs."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import official_statistics as stats


class StatisticalReleaseTest(unittest.TestCase):
    def test_jsonstat_coordinates_do_not_depend_on_dimension_order(self):
        data = {
            "id": ["Tid", "ContentsCode", "Land"],
            "size": [2, 1, 2],
            "dimension": {
                "Tid": {"category": {"index": ["2026M01", "2026M02"]}},
                "ContentsCode": {
                    "category": {"index": {"power": 0}, "unit": {"power": {"base": "GWh"}}}
                },
                "Land": {"category": {"index": {"A": 0, "B": 1}}},
            },
            "value": [10, 12, 20, 24],
        }
        self.assertEqual(24, stats.cell(data, "GWh", Land="B", Tid="2026M02", ContentsCode="power"))
        with self.assertRaises(ValueError):
            stats.cell(data, "MWh", Land="B", Tid="2026M02", ContentsCode="power")

    def test_swedish_published_net_remains_independent_of_rounded_in_and_out(self):
        table = stats.SwedishTable()
        page = "<table>"
        for section, first in [
            ("Total net transition (import - export)", "233"),
            ("Total import", "560"),
            ("Total export", "326"),
        ]:
            page += (
                "<tr><th>"
                + section
                + "</th></tr><tr><td>Norway</td><td>"
                + first
                + "</td>"
                + "<td>‑</td>" * 11
                + "</tr>"
            )
        table.feed(page + "</table>")
        self.assertEqual(233, table.norway["net"][0])
        self.assertEqual(234, table.norway["imports"][0] - table.norway["exports"][0])
        self.assertIsNone(table.norway["net"][1])

    def test_failed_scb_job_leaves_its_history_while_norwegian_data_can_advance(self):
        version = "2026-12-02T07:00:00Z"
        report = {
            "national": {"period": "2026-10"},
            "monthly": [{"period": "2026-10"}],
            "retail": {"period": "2026-Q3"},
            "sweden_monthly": [{"period": "2026-09", "net_exports": -261}],
            "corridors": [{"country": "Denmark", "period": "2025", "value": 8.3}],
            "sources": [
                {"id": k, "url": "https://data.example/", "published_at": "2026-11-01T07:00:00Z"}
                for k in stats.META
            ],
        }
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            (root / "system.json").write_text(json.dumps(report))
            (root / "system-sweden.csv").write_bytes(b"original Swedish observation")
            newer = {"period": "2026-11", "production": 11000}
            s = {"published_at": version, "api_url": "https://data.example/ssb"}
            with patch.object(
                stats,
                "balance",
                return_value=({"national": newer, "monthly": [newer]}, [newer], s, "2026-11"),
            ), patch.object(
                stats,
                "retail",
                return_value=({"retail": report["retail"]}, [report["retail"]], s, "2026-Q3"),
            ), patch.object(
                stats, "sweden", side_effect=TimeoutError("provider delay")
            ), redirect_stdout(
                io.StringIO()
            ):
                statuses = stats.refresh(root, root)
            stored = json.loads((root / "system.json").read_text())
            self.assertEqual("partial", statuses["status"])
            self.assertEqual("2026-11", stored["national"]["period"])
            self.assertEqual(report["sweden_monthly"], stored["sweden_monthly"])
            self.assertEqual(report["corridors"], stored["corridors"])
            self.assertEqual(
                b"original Swedish observation", (root / "system-sweden.csv").read_bytes()
            )
            scb = next(s for s in statuses["sources"] if s["id"] == "scb_sweden")
            self.assertEqual("retained", scb["status"])
            self.assertEqual("2026-09", scb["period"])


if __name__ == "__main__":
    unittest.main()
