# Reproducing the NO2 price experiment

> Version 1, the frozen release. From delivery on 20 December 2026 the four models are re-estimated at every issue on the last 728 days. See "Version 2" below.

Model design and implementation by Mohammad Allahdadi's Kraftobservatoriet project. This release evaluates the mean auction price of a local delivery day in southwestern Norway, in EUR/MWh before VAT. It includes the source snapshot, four fitted model specifications, a CSV of predictions on matched delivery days and a separate prospective record.

## Run the frozen release

Use Python 3.12 on an x86-64 CPU. These commands reproduce the dated snapshot in the current directory.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-price.txt
python run_price_models.py --inputs delivery_inputs.csv.gz --output results --frozen-at 2026-12-05T22:21:41Z
```

The last timestamp identifies the archived model run. A replay performed at a later date preserves that original timestamp. A pip installation can require internet access. Running the models from the bundled snapshot requires none.

To retrieve source data again, run the following command. The upstream archive can change through revisions. A SHA-256 digest binds each output to the input file actually used.

```sh
python prepare_price_data.py --cache cache --out refreshed_inputs.csv.gz
```

## Issue new forecasts and record outcomes

Use the daily command for an upcoming local delivery date after the preceding delivery day's auction has cleared and before the target auction noon deadline. The actual UTC completion time is stamped automatically. The command checks the deadline both before and after training. It fetches only the preceding seven NO2 auction curves and the eight required days of fixed-lead weather. It uses the unmodified bundled training sample. An exact re-fetch and refit via Energy-Charts v2 independently reproduced every model prediction in the initial 7 December release.

```sh
python forward_ledger.py issue YYYY-MM-DD --archive forward
python forward_ledger.py score YYYY-MM-DD --archive forward
```

Replace `YYYY-MM-DD` with the same calendar date in both commands. Run the scoring command after 14.00 Oslo time on the target auction day, once the complete cleared curve exists. Both commands are retryable. They create separate immutable forecast and score files, enforce a complete market day, and do not overwrite an earlier publication. The score links to the SHA-256 digest of the original forecast. Publish the first forecast file with an independently verifiable timestamp before its auction. A local file timestamp alone cannot prove prior publication. Keep that original public version when adding the later score. The initial dated forecast can be imported into an empty ledger by naming a copy `2026-12-07.forecast.json`.

## Model and cutoff

The rolling information set is frozen at 10.00 Oslo time on the day before each historical delivery. Prices from the previous delivery day were already fixed in the preceding auction. Weather features use full hourly 72-hour fixed-lead ICON-EU forecasts at Kristiansand and Tonstad, including temperature, wind and precipitation. Each valid delivery hour receives its own archived 72-hour forecast. The last valid hour of the day therefore has the most recent allowable underlying weather issue. The source archives do not retain independent application receipt-time evidence for the backtest. [Nord Pool auction timetable](https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/) · [Open-Meteo fixed leads](https://open-meteo.com/en/docs/previous-runs-api)

LEAR uses a separately standardized LASSO for each local clock hour and curve lags from one, two, three and seven days earlier. The normalization expresses each curve around the most recently published day mean. XGBoost and LightGBM use pooled hourly regressions and predict a residual from the preceding delivery-day mean. NBEATSx is the upstream NeuralForecast 3.1.2 PyTorch architecture with an exogenous basis, two generic residual stacks, a seven-day price lookback and 24 forecasts. A fixed-seed training loop fits it for 45 epochs. All four specifications are frozen before the test. Refitting them with calendar and price data on the identical sample measures the incremental contribution of the archived weather. The four-way arithmetic average uses fixed equal weights. [Nixtla NBEATSx](https://nixtlaverse.nixtla.io/neuralforecast/models.nbeatsx.html)

Prices after September 2025 require all four source quarters per hour. An eligible delivery day requires a complete observed curve, complete price curves over the preceding seven days and at least 90% target-day coverage in each weather field. The two autumn hours sharing a clock hour are averaged in model space and count twice when forming the actual daily mean. The nonexistent spring clock hour has zero weight. Only past complete curves may interpolate that nonexistent input slot. The model never fills a missing realized price period to create a score.

The test covers 370 scheduled days from 1 December 2025 through 5 December 2026. Five dates from 7 through 11 April 2026 had insufficient target-day weather coverage. The 365 eligible dates represent 8,760 actual delivery hours. Training used 669 daily curves from 1 February 2024 through 30 November 2025. During the evaluation, each successive historical auction result may update earlier-price inputs while model weights remain frozen.

## Interpreting outputs

- `price.json` contains model metrics, monthly breakdowns, coverage, training and scoring rules, the weather ablation, objective best and worst cases, and results for every matched day.
- `price-ledger.csv` contains all matched daily forecasts and realized means. It also includes the previous delivery day's mean and the same weekday one week earlier.
- `price-hourly-ledger.csv.gz` contains forecasts and observed prices for each local clock slot scored, with its physical delivery-hour weight.
- `price-forecast-2026-12-07.json` is the separate 7 December forecast record. The 5 December issue used all 96 auction quarters already published for 6 December. The input file excludes the 7 December auction price. The newest target-day weather initialization bound is 4 December at 22.00 UTC.
- The empirical interval uses the trailing 90 absolute errors. Its half-width is the 82nd smallest of those 90 values. The test of interval coverage begins after 90 realized holdout errors have become available. Coverage can change when price volatility shifts.

Historical MAE uses absolute errors in daily mean price. The directional hit rate compares each model's up or down call with the realized change from the preceding delivery-day price. A win against a comparator is a strictly smaller absolute error. The weekly moving-block intervals describe uncertainty in the retrospective mean absolute-error difference. Futures returns would require matching contract data, executable quotes, quantities, costs and a different strategy test.

## Data and licences

The NO2 price series is credited to **Bundesnetzagentur | SMARD.de** via the Fraunhofer ISE Energy-Charts API. Every downloaded NO2 response declared CC BY 4.0. The snapshot converts hourly and quarter-hourly observations to hourly averages. Other bidding zones can have different source restrictions. The two sets of 72-hour archived weather fields are credited to **Deutscher Wetterdienst and Open-Meteo**. They are aggregated to a local-clock grid for modelling. The downloadable data carry their source CC BY 4.0 terms. The public Open-Meteo API is for non-commercial use and commercial automation requires a suitable service or self-hosting. `--weather-base` or `WEATHER_API_BASE` selects a different authorized endpoint. [SMARD data use](https://www.smard.de/en/datennutzung) · [Energy-Charts API](https://api.energy-charts.info/) · [Open-Meteo terms](https://open-meteo.com/en/terms) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Original project code is available under Apache 2.0. Third-party library licences apply to their own software. Reproducibility can depend on library versions, CPU implementation, random seeds, archive revisions and floating-point operations. The delivered results were tested on the bundled input snapshot with two CPU threads.

## Version 2

From delivery on 20 December 2026 the four models are re-estimated at every issue on the last 728 delivery days that are known at issue, as Lago et al. (2021, section 5.6) recommend. LEAR and LightGBM work on the hyperbolic sine of prices scaled by the median and the median absolute deviation of that window, and LEAR chooses its penalty for each clock hour by AIC (section 4.2). XGBoost and NBEATSx keep the price scale. These choices were made on the validation period from 1 March to 30 November 2025, with forecasts refitted every 28 days:

| Model | Version 1, fitted once | Re-estimated, price scale | Re-estimated, scaled asinh |
| --- | ---: | ---: | ---: |
| LEAR | 9.38 | 8.97 (fixed penalty), 9.00 (AIC) | 8.36 |
| LightGBM | 9.55 | 8.95 | 8.75 |
| XGBoost | 9.19 | 8.81 | 8.93 |
| CatBoost challenger | 9.02 | 8.84 | 9.05 |

The values are MAE in EUR/MWh over 275 days. The previous-day price had 12.50. The days after 1 December 2026 are fetched at each issue: prices through `research/no2_prices.py` and forecast weather from Open-Meteo. Without weather before the gate closes, the models issue from prices and the calendar. Each receipt records `modelVersion`, the number of training days and the price provider.
