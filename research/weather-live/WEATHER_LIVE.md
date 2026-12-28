# Prospective weather ledger

The ledger records the first successful forecast per product, Norwegian airport and UTC target date. The next-day target is always 12 UTC. Observations and errors are separate immutable files. The first release contains one prospective target date. Performance requires independent measurements after the target time.

## Products and clocks

| Product | Input | Output |
|---|---|---|
| Official | Direct MET Norway Locationforecast, with its published update time and original JSON | Temperature and wind at 12 UTC. Precipitation accumulates over the whole UTC target day. |
| Calibrated | Archived MET Nordic raw forecasts at a fixed 24-hour offset, distributed by Open-Meteo. The local model uses the frozen coefficients from the chronological historical weather evaluation. | Corrected temperature and wind at 12 UTC. Precipitation covers the one hour ending at 12 UTC. |
| AIFS | ECMWF's pretrained AIFS Single deterministic forecast. Open-Meteo serves a point forecast from its global 0.25° grid and six-hourly output. | Temperature and wind at 12 UTC. Optional precipitation is Open-Meteo's hourly amount for the hour ending at noon. |

`source_issued_at` records the official MET issue time. For the calibrated product, `source_nominal_origin` describes the archive's fixed lead convention. For AIFS, the point API omits run initialization and those fields remain null. `input_retrieved_at` shows when this process obtained the forecast values. `recorded_at` is the actual local capture time. `hours_ahead_at_recording` measures the forecast horizon available to this project. When proving that another person could have seen a forecast before its target, use an external receipt from the public repository or publication platform bearing the same issue-file hash.

Only temperature and wind are scored. The station observer uses Meteostat's hourly bulk releases and requires the original provider tags to be among NOAA ISD Lite, NOAA GHCNh, DWD POI and METAR. It converts wind from km/h to m/s. Model-filled values are rejected. An absent instrument report remains pending and can settle on later runs after the archive releases an observed value. After the first valid verification, each observation and metric remains locked even if a provider revises its archive.

Persistence is only available when the previous day's noon measurement was already present in the hourly archive by forecast capture. The model's MAE on this same subset accompanies the paired persistence result. The calibrated forecasts also support a paired comparison against their raw numerical inputs. The official source and corrected product can have different issue times, so comparing their headline MAEs requires checking horizon and common coverage.

## Running

The module uses Python 3.10 or later and POSIX filesystem locking. The supplied frozen JSON has SHA-256 `056c1e4440f601760d07bfd89c5a612c670116ccdd5b33cdccea53cf0e345c29`. A different set of calibration parameters needs its own version. The output is static and has no browser dependency on the data providers.

```sh
python live_weather.py run --state-dir state --parameters weather-parameters.json --output state/weather-forward.json
```

Run once daily after noon UTC to make all three products eligible for tomorrow's target. A run around 18 to 22 UTC leaves time for a retry before midnight. Additional runs on the same UTC date preserve earlier forecasts and can fill a missing product. Observations can be checked more often with `settle`. `issue` records forecasts only, and `--product` limits it to one product. The daily routine runs `issue --product aifs` in the morning, because Open-Meteo's rate limit applies per IP address and is often used up in the evening. A morning AIFS call is about 30 hours ahead of its target and an evening call about 18 hours, so check `hours_ahead_at_recording` before comparing MAEs. The morning call also has no paired persistence result, because the previous noon has not been measured yet. `render` verifies retained hashes and regenerates the current dashboard without network access. The initial seed files should be retained across deployments. The archive uses a descriptive User-Agent. For commercial use of Open-Meteo's hosted service, supply a subscription key through `OPEN_METEO_API_KEY`. The credential stays out of the receipts. [Hosted API terms](https://open-meteo.com/en/terms)

For automated publication, check out the current persistent state, run the command, validate results and commit new immutable records and the updated dashboard from the same working tree. Serialise overlapping CI runs on the publishing branch. The script uses a local advisory lock, atomic immutable hard-link creation and atomic dashboard replacement. Files under `issues`, `scores`, `observations` and `inputs` are append-only. Preserve historical versions via Git or object storage with retention. The ephemeral `.write-lock` can be ignored by version control.

A transient upstream failure is isolated to its product or zone. `notices` reports affected requests. A run without a single official forecast for the target exits with status 2, and a run limited by `--product` does so without a single forecast of that product. Recent sources that have gaps may leave individual verification fields pending for longer.

## Storage and dashboard

| Path beneath the state directory | Contents |
|---|---|
| `issues/YYYY-MM-DD/NO2-official.json` | Immutable original call, timestamps, validated forecast inputs and baseline availability at capture |
| `inputs/<sha256>.json` | Exact public forecast response bytes, addressable by the digest recorded on the issue |
| `observations/YYYY-MM-DD/NO2-temperature.json` | First accepted station value, source tag, retrieval time, units and original station-archive digest |
| `scores/YYYY-MM-DD/NO2-official-temperature.json` | Forecast error in physical units, with hashes linking the exact issue and measurement |
| `weather-forward.json` | Current state, counts, latest call per area and product, paired performance, recent results and source links |

The dashboard has keys `totals`, `latest`, `verification`, `recent` and `recent_scores`. File links are relative to the state root. All dates are UTC. MAE is null until at least one verified target exists. `scored_temperature` and `scored_wind` count forecast-product evaluations. `issued_station_days` counts distinct area and target combinations. Source-response digests cover the unmodified original bytes. Forecast, observation and score receipts include a SHA-256 over their canonical UTF-8 JSON without the digest field, including its terminal newline.

## Attribution

Derived from MET Norway's Locationforecast and MET Nordic weather data, ECMWF AIFS Single, Open-Meteo and Meteostat measurements drawn from national observing services, NOAA and DWD. The project selected airport points, applied its station correction only to MET Nordic, converted station wind units, aggregated MET's daily precipitation where all four six-hour intervals exist, and computed verification scores. ECMWF trained and operates AIFS. Source data use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Project code uses the site's Apache 2.0 license. [MET Norway](https://api.met.no/doc/License) · [MET Nordic fixed leads](https://open-meteo.com/en/docs/previous-runs-api) · [ECMWF open data](https://www.ecmwf.int/en/forecasts/datasets/open-data) · [Open-Meteo ECMWF data](https://open-meteo.com/en/docs/ecmwf-api) · [Meteostat source format](https://meteostat.net/docs/data/timeseries/hourly) · [Meteostat licensing](https://meteostat.net/docs/license)
