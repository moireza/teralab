# A fifth open day-ahead price model for NO2

Kraftobservatoriet, by Mohammad Allahdadi, tested Nixtla MLForecast 1.1.0 with CatBoost 1.2.10 against its existing four-model ensemble. The new model reduced mean absolute error by 26.22% versus carrying forward the previous day's price. Its error was 11.43% higher than the ensemble. The comparison covers 365 matched NO2 delivery days in EUR/MWh before taxes, network fees and retail margins.

| Historical forecast | Mean absolute error | Root mean squared error | Median absolute error |
| --- | ---: | ---: | ---: |
| Four-model ensemble | 11.000 | 16.360 | 7.488 |
| LEAR | 11.491 | 16.770 | 8.144 |
| MLForecast with CatBoost | 12.257 | 18.156 | 8.330 |
| Previous delivery day | 16.612 | 24.864 | 11.168 |
| Same weekday one week earlier | 25.927 | 36.004 | 18.750 |

The challenger had a lower absolute error than the ensemble on 143 days and a higher error on 222. The mean error reduction relative to the ensemble was −1.257 EUR/MWh. A 95% paired bootstrap interval ranged from −1.764 to −0.626 EUR/MWh. Against previous-day persistence, the corresponding gain was 4.355 EUR/MWh, with an interval of 2.997 to 5.163. These intervals use 4,000 draws of seven-day consecutive blocks and respect the gap in April weather coverage. This follow-up was designed after the first four-model results were available. Evidence on a new forward sample is more informative for any replacement decision.

On 1 November 2026, the actual daily mean was 197.457 EUR/MWh. The challenger predicted 189.037 and the incumbent ensemble predicted 173.345. That was the challenger’s biggest reduction in error relative to the incumbent, 15.692 EUR/MWh. Its largest relative loss came on 9 January. The actual price was 81.650, the challenger predicted 120.873 and the ensemble predicted 89.541. The challenger increased the error by 31.332 EUR/MWh. All 365 paired observations appear in `challenger-daily.csv`.

## The historical experiment

The target is the duration-weighted mean of all cleared NO2 auction intervals in a local delivery day. The historical decision clock is 10.00 in Oslo the day before delivery. Inputs comprise earlier cleared day-ahead curves, known calendar features and archived 72-hour ICON-EU forecasts for temperature, wind and precipitation at Kristiansand and Tonstad. The weather values are genuine fixed-lead model forecasts. The newest weather run for any target corresponds to the final target hour minus 72 hours. Market data are historical source snapshots and may include revisions. [Nord Pool day-ahead market](https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/) · [Open-Meteo previous runs](https://open-meteo.com/en/docs/previous-runs-api)

The 24 local clock hours are treated as 24 daily series. One pooled CatBoost regressor fits hourly price deviations from the previous delivery day's known mean. MLForecast creates lagged deviations from the preceding one, two and three delivery days. Dynamic regressors also include the complete earlier hourly curves at lags one, two, three and seven days. These transformations use the same seven-day price history available to the four models. Like them, the challenger is re-estimated before every delivery day, on a 728-day window (Marcjasz, Serafin and Weron 2018) and the three days that start its lags. On the validation period from March to November 2025 the price scale fitted better than the scaled hyperbolic sine, 8.84 against 9.05 EUR/MWh. The tree specification was set before this replay. It uses 550 iterations, depth six, a learning rate of 0.05, an L2 leaf penalty of five, 128 candidate split borders and seed 171. Each one-day forecast calls MLForecast's native prediction interface with the three preceding observed hourly histories and 24 rows of target-day exogenous information. The target price is excluded from both inputs to that call. [Nixtla MLForecast](https://github.com/Nixtla/mlforecast) · [Nixtla exogenous features](https://nixtlaverse.nixtla.io/mlforecast/docs/how-to-guides/exogenous_features.html) · [CatBoost](https://github.com/catboost/catboost)

The first test day was trained on the 669 complete local days from 1 February 2024 through 30 November 2025. The window then grows to 728 days, with the three days before it only starting the lags, and rolls forward one day at a time. Three January dates provide lag initialization only. Of 370 scheduled test dates through 5 December 2026, five had insufficient forecast-weather coverage, 7–11 April 2026. The 365 eligible dates cover 8,760 delivery hours. Weights are zero for the nonexistent spring clock hour and two for a repeated autumn clock hour. Lagged inputs can interpolate the missing spring clock slot so that the previous daily curve has 24 model positions. Each scored realized daily mean requires the entire delivered price curve. The incumbent LEAR and ensemble forecasts come from their public four-decimal ledger. Persistence and same-weekday prices are calculated directly from the historical input.

## A separate prospective forecast

The challenger’s original receipt for 7 December 2026, issued with the settings of that release, estimates **249.1434 EUR/MWh**, against a known previous-day mean of 228.1827. It was generated at 23.33 UTC on 5 December, or 00.33 Oslo time on 6 December. The target auction deadline was noon in Oslo on 6 December. The most recent permitted weather model issue was 4 December at 22.00 UTC. The live invocation retrieved 960 cleared quarters ending 6 December. It did not request the target auction price. The receipt contains the actual issue time, 24 clock estimates, feature and source hashes, code hashes and a null outcome. Confirm the external publication time against the original public repository history when auditing a prospective claim.

The dated hourly input for that issue is included in `forward/2026-12-07.challenger.inputs.csv.gz`. Its decompressed SHA-256 must equal the receipt’s `recentWindowSHA256`. The historical scores in this research note do not include 7 December.

## Runtime and reproduction

In the published replay, re-estimating the model before one delivery day took a median of 43.2 seconds on two CPU threads while eleven replays shared the machine. Predicting and aggregating 24 clock estimates took a median of 145 milliseconds, with a 95th percentile of 277. Reading the source data took 5.6 seconds. Download, interpreter startup, publication and settlement are separate operations. The live run recorded its own timing in its receipt. These measurements describe one Windows x86-64 machine.

Use Python 3.12 on an x86-64 CPU and install the supplied dependencies. Running from the bundled snapshots requires no network access after installation.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python run_challenger.py --output replay --jobs 4
python run_challenger.py --replay-date 2026-12-05
```

The first command after installation writes `challenger.json` and `challenger-daily.csv`. The second prints a historical single-date model replay with the same re-estimation. The 5 December prediction reproduces to the published precision when every target-day price is masked in advance. Timings vary by run.

## Daily prospective operation

Pass the same archive directory to the incumbent and challenger commands. Each uses distinct filenames. Run the issuer after the previous delivery day's auction has cleared and before noon Oslo time on the day preceding the target. The command downloads only earlier prices and fixed-lead forecast weather. It validates the issuance window before and after training and rejects any cleared target-day price. It re-estimates the model on the last 728 delivery days known at issue and the three that start its lags: the bundled snapshot before 1 December 2026 and, from then on, the published NO2 auction archive and fixed-lead weather fetched at issue. The NO2 auction comes from Energy-Charts, or from SMARD when Energy-Charts is unavailable, and without forecast weather before the gate the model issues from prices and the calendar. A complete existing receipt survives an overlapping or repeated run. If a source request fails, repeat the same command while the window is still open.

```sh
python issue_challenger.py issue YYYY-MM-DD --archive forward
python issue_challenger.py score YYYY-MM-DD --archive forward
```

Publish the immutable dated forecast before its auction if it is to contribute to a publicly verifiable track record. Scoring opens at 14.00 Oslo time on the auction day. If the incumbent's `YYYY-MM-DD.score.json` exists, the challenger uses the same realized daily price and links its SHA-256. A different existing settlement file can be passed with `--outcome`. If no shared score exists and none is specifically requested, the script downloads the full official-source auction curve. It writes the model’s absolute error and the original forecast SHA-256 into `YYYY-MM-DD.challenger.score.json`. Settlement is separate from the original forecast file.

An operator with an authorized feed can set `WEATHER_API_BASE` or supply `--weather-base`. The optional `--recent-inputs` accepts an hourly source CSV containing the ten recently cleared days and target-day forecast weather. It rejects target-day clearing prices. The ten days provide the seven allowed lag curves for each of the three preceding forecast-history rows. No older price date contributes to a target-day feature other than through the fitted model parameters.

## Attribution

Project code uses Apache 2.0. Nixtla MLForecast and CatBoost are available under Apache 2.0 in their respective repositories. No third-party binary libraries are distributed in this package. [MLForecast licence](https://github.com/Nixtla/mlforecast/blob/main/LICENSE) · [CatBoost licence](https://github.com/catboost/catboost/blob/master/LICENSE)

NO2 prices are credited to Bundesnetzagentur and SMARD.de through Energy-Charts at Fraunhofer ISE. The retrieved NO2 responses declared CC BY 4.0. Hourly observations include duration-weighted aggregates of the native auction quarters. Hourly 72-hour weather forecasts are credited to Deutscher Wetterdienst and Open-Meteo under CC BY 4.0. Inputs were aligned to Norwegian delivery days for modelling. Open-Meteo's public service has non-commercial API access terms. Commercial callers can use an authorized endpoint or self-host the service. [Energy-Charts API](https://api.energy-charts.info/) · [SMARD reuse](https://www.smard.de/en/datennutzung) · [Open-Meteo terms](https://open-meteo.com/en/terms) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
