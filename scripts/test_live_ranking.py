"""Exercise the seven-model standings with dated receipts in a temporary archive."""
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import individual_forecasts as individuals
import model_lab_page as portfolio
import regional_pages as regional
from home import live_band
from market_workbook import individual_sheet
from research.regional.lab_records import OSLO, bounds
from research.regional.combination_rules import LIVE_VERSION


def write_json(path, value):
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def add_delivery(folder, target, lasso_error, mlp_error, settled=True, comparator=False):
    start, cutoff = bounds(target)
    times = {"target": str(target), "origin": start.isoformat(), "auctionCutoff": cutoff.isoformat(), "retrospective": False}
    actuals = {z: i*25 for i, z in enumerate(individuals.ZONES)}
    parent, extra = {}, {}
    for z, actual in actuals.items():
        core = {m: actual + (lasso_error if m == "lasso" else 10) for m in individuals.CORE}
        core["ensemble"] = mean(core.values())
        parent[z] = {"models": core, "forecast": core["ensemble"], "availableBaseline": actual+4}
        band = {"p10": actual+9, "p50": actual+10, "p90": actual+11}
        extra[z] = {"quantile_forest": band, "chronos_bolt": band, "epf_mlp": {"p50": actual+mlp_error}}
    inputs_hash = sha256(b"{}\n").hexdigest()
    base = write_json(folder/"regional"/f"{target}.regional.forecast.json", dict(times, type="regional_forecast", modelVersion=LIVE_VERSION,
        inputSha256=inputs_hash, inputs={}, sourceTimestamps={}, zones=parent))
    lab = folder/"model-lab"
    issue = write_json(lab/f"{target}.lab.forecast.json", dict(times, type="model_lab_forecast", origin=(start+timedelta(minutes=1)).isoformat(),
        parentPath=f"/data/regional/{target}.regional.forecast.json", parentSha256=base, inputSha256=inputs_hash,
        zones=extra, paperShareNO1={m: 1.0 for m in individuals.EXTRA}))
    if settled:
        when = datetime.combine(target+timedelta(days=1), time.min, OSLO).isoformat()
        reference = write_json(folder/"regional"/f"{target}.regional.score.json", dict(type="regional_score", target=str(target),
            forecastSha256=base, scoredAt=when, zones={z: {"actual": a} for z,a in actuals.items()}))
        write_json(lab/f"{target}.lab.score.json", dict(type="model_lab_score", target=str(target),
            forecastSha256=issue, settlementSha256=reference, scoredAt=when, actuals=actuals))
        if comparator:
            write_json(lab/f"{target}.lab.reference.json", dict(type="previous_day_market_reference", target=str(target),
                forecastSha256=issue, settlementSha256=reference, referenceDay=str(target-timedelta(days=1)),
                observedAt=when, prices={z: a+4 for z,a in actuals.items()}))


class NationalStandings(unittest.TestCase):
    def test_threshold_ties_changes_and_delayed_outcomes(self):
        protocol = json.loads((portfolio.RESEARCH/"lab_protocol.json").read_bytes())
        first = date(2027, 1, 1)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"regional").mkdir()
            (folder/"model-lab").mkdir()
            self.enterContext(patch.multiple(regional, DATA=folder, FOLDER=folder/"regional"))
            self.enterContext(patch.object(portfolio, "DATA", folder))
            self.enterContext(patch.object(individuals, "DATA", folder))
            for i in range(29):
                add_delivery(folder, first+timedelta(days=i), 1, 2, comparator=i == 0)
            add_delivery(folder, first+timedelta(days=35), 0, 0, settled=False)
            for days, leaders in [(29, []), (30, ["lasso"]), (31, ["epf_mlp", "lasso"]), (32, ["epf_mlp"])]:
                if days > 29:
                    lasso, mlp = {30: (1,2), 31: (32,2), 32: (3,0)}[days]
                    add_delivery(folder, first+timedelta(days=days-1), lasso, mlp)
                country = regional.regional_register()
                lab = portfolio.register(country, protocol)
                tracker, _ = individuals.attach_individuals(country, lab)
                self.assertEqual((tracker["settledDays"], tracker["completeDays"], tracker["areaDays"]), (days,days+1,5*days))
                self.assertEqual(tracker["leaders"], leaders)
                self.assertEqual(tracker["againstPreviousDay"]["lasso"]["areaDays"], 5)
                title, detail = individuals.live_standing(tracker)
                live_page = portfolio.live_results(tracker, lab)
                for surface in (live_band(country), live_page, individual_sheet(country["records"],tracker).decode()):
                    self.assertIn(detail, surface)
                    if leaders:
                        self.assertIn(title, surface)
                self.assertIn("Feil per leveringsdøgn", live_page)
                # Only the first day has a previous-day reference, even as the live leaderboard changes.
                self.assertIn("+75,00 %</td>", live_page)
                self.assertIn("dekker 5 av dem", live_page)
                if days == 31:
                    self.assertIn("<td>LASSO</td><td>+50,00 %</td><td>+75,00 %</td>", live_page)
                    forward = portfolio.paper(lab, individuals.LABELS, tracker["records"])
                    self.assertIn("31 avregnede dager", forward)
                    self.assertIn("tilsvarer 1,55 dager", forward)
                    self.assertIn("95 % ES · EUR/MWh", forward)

    def test_skill_for_a_missing_or_perfect_reference(self):
        self.assertEqual(individuals.skill_text(None, 1), "Venter")
        self.assertEqual(individuals.skill_text(1, None), "Venter")
        self.assertEqual(individuals.skill_text(1, 0), "Udefinert")
        self.assertEqual(individuals.skill_text(2, 1), "−100,00 %")
        self.assertEqual(individuals.skill_text(0, 1), "+100,00 %")

    def test_shortfall_weights_only_the_fraction_of_a_day_inside_the_tail(self):
        self.assertEqual(portfolio.expected_shortfall([-100, -40] + [10]*28), 80)
        self.assertEqual(portfolio.expected_shortfall([0]*60), 0)
