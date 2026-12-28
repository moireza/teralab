"""Test retained journal behavior without a network dependency or real scored outputs."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import live_weather as live

class Measures:
    def __init__(self, sample):
        self.sample=sample

    def get(self, zone, day):
        return self.sample.get(day.isoformat(),{}), {"archive_sha256":"f"*64,"retrieved_at":live.iso(live.now()),"url":"https://example.invalid/example.csv.gz"}


class LedgerTests(unittest.TestCase):
    def test_three_products_two_observed_fields_and_retry(self):
        utc=timezone.utc
        target=datetime(2030,1,2,12,tzinfo=utc)
        before=datetime(2030,1,1,18,tzinfo=utc)
        after=datetime(2030,1,3,18,tzinfo=utc)
        measures=Measures({"2030-01-01":{"temperature":{"value":0,"source_id":"metar"}},
                           "2030-01-02":{"temperature":{"value":3,"source_id":"metar"},"wind":{"value":4,"source_id":"ghcnh"}}})
        raw=b'{"sample":true}\n'
        model={"temperature_c":2,"wind_ms":6,"input_sha256":live.sha(raw),"raw":None}
        model2={**model,"temperature_c":4,"raw":{"temperature":1,"wind":3,"rain":0}}
        with tempfile.TemporaryDirectory() as temp:
            state=Path(temp)
            with patch.object(live, "now", return_value=before),patch.object(live,"met_fields",return_value=(model,raw)),patch.object(live,"calibrated_fields",return_value=(model2,raw)),patch.object(live,"aifs_fields",return_value=(model,raw)):
                self.assertIsNone(live.issue_one(state,"NO2","official",target,{},measures))
                self.assertIsNone(live.issue_one(state,"NO2","calibrated",target,{},measures))
                self.assertIsNone(live.issue_one(state,"NO2","aifs",target,{},measures))
                live.settle(state,measures)
                early=live.render(state,state/"dash.json",[])
                self.assertEqual(early["totals"]["issued_products"],3)
                self.assertEqual(early["totals"]["scored_fields"],0)
                originals={p:p.read_bytes() for p in state.glob("issues/*/*")}
            with patch.object(live, "now", return_value=after):
                self.assertIsNone(live.issue_one(state,"NO2","official",target,{},measures))
                self.assertEqual(originals,{p:p.read_bytes() for p in state.glob("issues/*/*")})
                live.settle(state,measures)
                measured=live.render(state,state/"dash.json",[])
                self.assertEqual(measured["totals"]["scored_fields"],6)
                self.assertEqual(measured["totals"]["observed_fields"],2)
                self.assertEqual(measured["verification"]["aifs"]["wind"]["mae"],2)
                self.assertEqual(measured["verification"]["official"]["temperature"]["mae"],1)
                self.assertEqual(measured["verification"]["official"]["temperature"]["baseline_mae_paired"],3)
                self.assertEqual(measured["verification"]["official"]["wind"]["baseline_pairs"],0)
                self.assertEqual(measured["verification"]["calibrated"]["temperature"]["raw_mae_paired"],2)
                originals={p:p.read_bytes() for p in state.glob("scores/*/*")}
                live.settle(state,Measures({}))
                self.assertEqual(originals,{p:p.read_bytes() for p in state.glob("scores/*/*")})
            file=next((state/"issues").glob("*/*"))
            rec=json.loads(file.read_text());rec["temperature_c"]=9;file.write_text(json.dumps(rec))
            with self.assertRaises(ValueError):
                live.render(state,state/"dash.json",[])

    def test_external_aifs_has_no_invented_run_and_keeps_secret_out_of_receipt(self):
        target=datetime(2030,1,2,12,tzinfo=timezone.utc)
        fixture={"utc_offset_seconds":0, "hourly_units":{"temperature_2m":"°C","wind_speed_10m":"m/s","precipitation":"mm"},
                 "hourly":{"time":["2030-01-02T12:00"],"wind_speed_10m":[2.3],"temperature_2m":[6.1],"precipitation":[0.2]}}
        raw=live.json_bytes(fixture)
        with patch.dict(live.os.environ,{"OPEN_METEO_API_KEY":"example-test-token"}), patch.object(live,"http",return_value=raw) as get:
            record,retained=live.aifs_fields("NO2",target)
        self.assertEqual(retained,raw)
        self.assertEqual(record["temperature_c"],6.1)
        self.assertEqual(record["source_model"],"ecmwf_aifs025_single")
        self.assertIsNone(record["source_issued_at"])
        self.assertIsNone(record["source_lead_hours"])
        self.assertIn("customer-api.open-meteo.com",get.call_args.args[0])
        self.assertNotIn("example-test-token",str(record))

    def test_rate_limited_provider_is_retried_once(self):
        limited=live.HTTPError("https://example.invalid/",429,"Too Many Requests",{"Retry-After":"3"},None)
        class Body:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"ok"
        with patch.object(live,"urlopen",side_effect=[limited,Body()]), patch.object(live,"sleep") as wait:
            self.assertEqual(b"ok",live.http("https://example.invalid/"))
        wait.assert_called_once_with(3)
        with patch.object(live,"urlopen",side_effect=[limited,limited]), patch.object(live,"sleep"):
            with self.assertRaisesRegex(RuntimeError,"Provider HTTP 429"):
                live.http("https://example.invalid/")
        with patch.object(live,"urlopen",side_effect=[limited]), patch.object(live,"sleep") as wait, patch.object(live,"RETRY_UNTIL",0):
            with self.assertRaisesRegex(RuntimeError,"Provider HTTP 429"):
                live.http("https://example.invalid/")
        wait.assert_not_called()

    def test_product_option_issues_only_that_product(self):
        raw=b'{}'
        before=datetime(2030,1,1,6,tzinfo=timezone.utc)
        sample={"temperature_c":1,"wind_ms":2,"input_sha256":live.sha(raw),"raw":None}
        with tempfile.TemporaryDirectory() as temp:
            state,params=Path(temp)/"state",Path(temp)/"params.json"
            params.write_bytes(raw)
            argv=["live_weather.py","issue","--product","aifs","--state-dir",str(state),"--parameters",str(params)]
            with patch("sys.argv",argv), patch.object(live,"PARAM_SHA",live.sha(raw)), patch.object(live,"now",return_value=before), \
                 patch.object(live,"Measurements",return_value=Measures({})), patch.object(live,"aifs_fields",return_value=(sample,raw)), \
                 patch.object(live,"met_fields") as official, patch.object(live,"calibrated_fields") as calibrated:
                live.main()
            official.assert_not_called()
            calibrated.assert_not_called()
            self.assertEqual([z+"-aifs.json" for z in live.CITIES],sorted(p.name for p in state.glob("issues/2030-01-02/*")))
            # The evening run still fails when no official forecast arrives, although the morning's AIFS files exist.
            evening=["live_weather.py","run","--state-dir",str(state),"--parameters",str(params)]
            with patch("sys.argv",evening), patch.object(live,"PARAM_SHA",live.sha(raw)), patch.object(live,"now",return_value=before.replace(hour=18)), \
                 patch.object(live,"Measurements",return_value=Measures({})), patch.object(live,"aifs_fields") as aifs, \
                 patch.object(live,"calibrated_fields",side_effect=RuntimeError("Provider HTTP 429")):
                with patch.object(live,"met_fields",side_effect=RuntimeError("Provider HTTP 503")), self.assertRaises(SystemExit) as failed:
                    live.main()
                self.assertEqual(2,failed.exception.code)
                with patch.object(live,"met_fields",return_value=(sample,raw)):
                    live.main()
            aifs.assert_not_called()

    def test_unavailable_station_stays_pending(self):
        utc=timezone.utc
        target=datetime(2030,1,2,12,tzinfo=utc)
        before=datetime(2030,1,1,18,tzinfo=utc)
        after=datetime(2030,1,4,18,tzinfo=utc)
        sample={"temperature_c":1,"wind_ms":2,"input_sha256":live.sha(b'{}'),"raw":None}
        with tempfile.TemporaryDirectory() as temp:
            state=Path(temp)
            with patch.object(live,"now",return_value=before), patch.object(live,"met_fields",return_value=(sample,b'{}')):
                live.issue_one(state,"NO2","official",target,{},Measures({}))
            with patch.object(live,"now",return_value=after):
                live.settle(state,Measures({}))
                snap=live.render(state,state/"dash.json",[])
                self.assertEqual(snap["totals"]["pending_fields"],2)
                self.assertIsNone(snap["verification"]["official"]["temperature"]["mae"])


if __name__=="__main__":
    unittest.main()
