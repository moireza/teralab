# Weather forecasts and verification

Kraftobservatoriet fits a local correction to archived MET Nordic weather predictions at five Norwegian airports. A separate seven-day outlook shows the official MET Norway Locationforecast with its source issue time. Each airport is a point proxy within its electricity bidding zone. A catchment inflow, wind-farm production or load forecast requires spatially weighted inputs.

## Forecast targets

| Field | Valid time and unit | Verification |
|---|---|---|
| Air temperature | 12 UTC at 2 m, °C | Station observation |
| Wind speed | 12 UTC at 10 m in the numerical model, m/s | Station wind measurement |
| Precipitation | Total in the preceding hour ending at 12 UTC, mm of water equivalent | Copernicus ERA5 gridded reanalysis |

The official seven-day table gives temperature and wind at 12 UTC. Its precipitation column is the sum of four successive six-hour forecasts for the complete UTC day. A missing interval produces an empty daily total. The hour used in the backtest and the daily outlook cover different intervals.

The sites are Oslo Gardermoen (NO1), Kristiansand Kjevik (NO2), Trondheim Værnes (NO3), Tromsø Langnes (NO4) and Bergen Flesland (NO5). Station coordinates, hourly source identifiers, the corresponding MET Norway API URLs, issue times and the snapshot retrieval time accompany the release. Observed airport wind from Meteostat is converted from km/h to m/s by dividing by 3.6.

The first prospective station correction uses the fixed 24-hour source forecast for noon on 6 December, nominally originating at noon on 5 December. The project computed its correction later on 5 December. The JSON gives the actual computation time and the remaining hours until verification. Website publication can occur later still. By contrast, the independent official point outlook gives its own MET issue time and the elapsed hours from that issue to each valid noon.

## Where the information comes from

- Forecast inputs come from MET Norway's MET Nordic model distributed by Open-Meteo. The Previous Runs API supplies a fixed 24-hour forecast offset. The release uses one value per day at 12 UTC. The origin column in the ledger is the valid time minus 24 hours. The archive does not expose a per-record first-publication or ingestion timestamp. [MET Nordic](https://github.com/metno/NWPdocs/wiki/MET-Nordic-dataset) · [Fixed lead archive](https://open-meteo.com/en/docs/previous-runs-api)
- Measurements come from Meteostat's hourly station archives. The reader accepts only source-tagged observations from NOAA ISD Lite, NOAA GHCNh, DWD POI or METAR. Observation gaps remain in the calendar. This excludes model-filled entries supplied under identifiers such as DWD MOSMIX and MET Norway forecast. [Station archive](https://meteostat.net/docs/data/timeseries/hourly) · [Meteostat data quality](https://dev.meteostat.net/quality) · [GHCNh](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly)
- Sparse precipitation gauge reports make consistent five-location gauge verification unavailable. The main precipitation target is hourly ECMWF ERA5 via Open-Meteo. ERA5 combines observations with a weather model over a grid. The JSON also gives errors on the smaller subset with both a station gauge value and an observed persistence comparator. In Tromsø that subset has zero pairs. [Copernicus dataset and DOI](https://doi.org/10.24381/cds.adbb2d47) · [Historical weather archive](https://open-meteo.com/en/docs/historical-weather-api)
- The official seven-day forecast is obtained independently from MET Norway's public point service. The model and geographical postprocessing can differ from the fixed-lead MET Nordic archive. Use each product's own issue time, horizon and source. [Locationforecast documentation](https://api.met.no/doc/locationforecast/datamodel)

## Model fit and holdout

The model is fitted once on 1 January to 15 December 2025. A one-month gap separates training from the first evaluation target on 15 January 2026. The fixed test calendar ends on 30 November 2026. Each variable uses one matched forecast and verification per station and target. Historical forecasts and later-available observations were assembled retrospectively. First-release versions of station measurements are unavailable.

For temperature and wind, calculate the station-wide median of observed value minus raw forecast, then calculate the median for each calendar month. With n valid training pairs in the month, the published adjustment is the weighted average of the monthly median with weight n and the station median with weight 12. Apply this adjustment to the raw prediction, rounding negative predicted wind speeds up to zero.

For precipitation, the pooled factor is (sum of gridded reference + 10 mm) divided by (sum of raw forecast + 10 mm). The station's monthly factor is (monthly reference total + 10 mm × pooled factor) divided by (monthly raw total + 10 mm). Multiply the raw forecast by this factor. All coefficients and per-station training counts are in the release.

For each date the baseline is the previous day's verification at 12 UTC. This is an idealized persistence benchmark. Exact station-report latency was unavailable, and ERA5 precipitation arrives with a delay. The forecast model does not consume previous-day ERA5 during the holdout. Missing forecast, verification or baseline values are marked rather than filled. Dashboard percentages compare mean absolute errors on the same subset. A win means strictly smaller absolute error, with ties counted separately. This comparison is in physical weather units.

## Held-out results

| Variable | Scored / scheduled station-days | Corrected MAE | Raw NWP MAE | Persistence MAE | Wins / losses / ties |
|---|---|---|---|---|---|
| Temperature | 1,554 / 1,600 | 1.040 °C | 1.136 °C | 2.187 °C | 1,127 / 427 / 0 |
| Wind speed | 1,554 / 1,600 | 1.277 m/s | 1.486 m/s | 2.417 m/s | 1,093 / 461 / 0 |
| Hourly precipitation against ERA5 | 1,595 / 1,600 | 0.181 mm | 0.159 mm | 0.239 mm | 504 / 250 / 841 |

Temperature MAE fell by 52.4% relative to persistence. The additional improvement over the existing numerical temperature forecast was 0.096 °C. A paired 2,000-draw bootstrap resampling ISO calendar weeks jointly across all stations gave a 95% interval from 0.067 to 0.125 °C for that additional improvement. These intervals describe variation within the tested period and assume the sampled week blocks are exchangeable. Metrics for all months and station-level best and worst cases are provided.

The rain correction increased error relative to the unadjusted numerical model. A constant zero precipitation forecast achieved 0.177 mm MAE. At a threshold of at least 1 mm in the hour the corrected model caught 31 of 78 wet station-hours and generated 43 false alarms. Unavailable ERA5 verification on 30 November is recorded for all five stations.

At Kristiansand Kjevik, on 21 February the temperature model gave 6.61 °C, station observation 7.7 °C, and persistence −1.2 °C. On 18 July the model gave 16.23 °C, the station measured 21.8 °C, and persistence gave 23.0 °C. These are the largest gain and loss against persistence for that station, selected retrospectively by the same rule.

## Reproduction

Use Python 3.10 or later. Both scripts use the standard library. Put the scripts and frozen input files in the same directory, or supply the input and output paths explicitly.

```sh
python weather_model.py --input-dir . --output-dir reproduced
```

The numerical inputs are `weather-inputs.csv` and `met-forecast-snapshot.json`. Include `weather-run.json` to preserve the original computation timestamp during replay. Each new input pair receives its own timestamp and SHA-256 fingerprint. The code regenerates `weather-ledger.csv`, `weather-parameters.json` and `weather.json`. The CSV ledger includes each planned date, location and variable, the nominal origin, source values, corrected forecast, observation or reference, baseline, and any exclusion reason. Positive `delta_abs_error` is the reduction in absolute error versus persistence.

To acquire fresh data, run `python fetch_weather.py`, then run `python weather_model.py`. The historical protocol uses fixed training and test dates, which keep its original performance comparisons reproducible. Refreshes can reflect source revisions. For an ongoing publication archive each original snapshot and the external publication receipt separately. Keep licensed hosted API access in the `OPEN_METEO_API_KEY` environment variable when applicable. The static download and offline reproduction do not call a weather service. [Open-Meteo hosted API terms](https://open-meteo.com/en/terms)

## Attribution

Based on MET Norway forecasts, Meteostat station data from national observing services, NOAA and Deutscher Wetterdienst, and Copernicus Climate Change Service / ECMWF ERA5 data delivered through Open-Meteo. The project selected locations and leads, filtered observations by source, converted wind units, calculated daily forecast precipitation totals, fitted a station correction and derived the accompanying scores. Data are supplied under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Project Python code follows the site's Apache 2.0 license. [MET Norway licensing](https://api.met.no/doc/License) · [Meteostat licensing](https://meteostat.net/docs/license) · [Open-Meteo licensing](https://open-meteo.com/en/licence) · [Copernicus ERA5 licensing and metadata](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels)
