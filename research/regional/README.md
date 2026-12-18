# Norwegian area price forecasts

> Version 1. From delivery on 20 December 2026 the regional models are re-estimated at every issue with newer prices. See [version 2 in MODEL-LAB.md](MODEL-LAB.md#version-2-settings-from-the-forecasting-literature).

This is the original four-component research release. The national forecast tracker now shows [all seven models](https://teralab.no/forecasts/) and [the later combination test](https://teralab.no/forecasts/model-portfolios/#combinations).

TeraLab by Mohammad Allahdadi publishes a separate daily wholesale forecast for each of Norway's five bidding areas. Each number predicts the time-weighted mean day-ahead price for one local delivery day, in EUR/MWh before taxes, network tariffs and retail charges.

## Forecast for 8 December 2026

| Bidding area | Regional four-model mean | Benchmark available at issue |
| --- | ---: | ---: |
| NO1, eastern Norway | 226.7865 | 218.3070 |
| NO2, southwestern Norway | 260.3210 | 228.1827 |
| NO3, central Norway | 155.2531 | 144.0846 |
| NO4, northern Norway | 51.6560 | 20.2899 |
| NO5, western Norway | 222.0421 | 221.0660 |

The forecast receipt was created at 12.22.47 UTC on 6 December 2026, ahead of the scheduled noon auction cutoff in Oslo on 7 December. Every area has its own four forecasts and a separate equal-weight average. The same receipt includes the exact numerical inputs, source retrieval times, source response hashes and code hashes. The complete source inputs can be replayed offline, including after the providers revise their archives. The accompanying five-row CSV contains the issue time and source cutoffs for each area. Generate it from the receipt with `python export_regional.py regional/2026-12-08.regional.forecast.json --out forecast.csv`. The original SHA-256 is `e430120ff3db0a1dcdaec827bd186698f788ef010fb23f589e7586921e928ff2`. Publication time can be independently checked against the public repository or site release that first carried that digest.

## Historical performance

The model weights were fitted once on 1,351 daily targets from 1 March 2022 through 10 November 2025. Every prediction in the historical table was made using the input cutoffs specified below. The fitted parameters were frozen as the information set advanced from day to day. The five areas share 370 test dates from 1 December 2025 through 5 December 2026, for 1,850 area-days.

| Area | Regional ensemble MAE | Benchmark available at issue | Last eligible eSett level MAE | Previous-day area market price MAE |
| --- | ---: | ---: | ---: | ---: |
| NO1 | 21.1362 | 23.2513 | 27.5293 | 15.6583 |
| NO2 | 18.2917 | 23.2371 | 27.0363 | 16.6356 |
| NO3 | 27.6616 | 29.2241 | 30.3436 | 16.4272 |
| NO4 | 23.1010 | 25.5321 | 26.0110 | 14.2791 |
| NO5 | 22.5167 | 23.1652 | 27.6758 | 12.3800 |

The ensemble lowered mean absolute error against the contemporaneous model benchmark in all five areas. Paired 95% intervals for the reduction in EUR/MWh were 0.23 to 4.29 in NO1, 3.41 to 6.82 in NO2, −1.87 to 5.10 in NO3, 0.72 to 4.23 in NO4 and −1.50 to 3.04 in NO5. The estimates use seven consecutive days per bootstrap block and 2,500 draws. An additional comparison uses the previous delivery day's area-specific market price, recovered after delivery for this study. That more recent area price had lower mean absolute error than the regional ensemble in every zone. Market participants with timely area auction data may have access to that stronger benchmark.

The established NO2 hourly ensemble runs under a different protocol with more recent local curves, forecast weather and a different eligible sample. It retains its original forecasts, results and prospective record. This regional study uses calendar and price inputs.

## Data and historical availability

For each settlement interval, eSett's imbalance sales price minus its reported imbalance-to-day-ahead difference reconstructs the day-ahead reference. The loader requires equal nonmissing sales and purchase prices and all intervals in all five areas. It averages hourly or quarter-hourly source observations over actual time in the Europe/Oslo delivery day. The input archive contains 1,861 complete dates from 1 November 2021 to 5 December 2026, 44,664 physical hours in each zone, five 23-hour days and five 25-hour days. There were no missing common dates. [eSett prices](https://opendata.esett.com/prices_single) · [eSett API terms](https://opendata.esett.com/terms)

An independent NO2 comparison matched Energy-Charts on all 44,664 hourly means exactly. An additional cross-check compared 263 physical hours in each of the five areas with a separate public price display. All differences were at most 0.005 EUR/MWh, consistent with the independent series' rounding. The validation report retains its audit results. [Energy-Charts](https://api.energy-charts.info/) · [Independent hourly price display](https://www.hvakosterstrommen.no/strompris-api)

For delivery day D, the historical decision time is 13.00 in Oslo on D minus two. The newest eSett delivery date available to the regional features is D minus 21. The independent NO2 auction anchor may use up to D minus two. That anchor was originally cleared in the preceding delivery-day auction on D minus three. The live operational window opens at 13.00 two days before the target and closes at noon the day before delivery. Although the operator can issue later within that window, the source-date cutoffs do not change.

The time on an eSett interval denotes delivery. It does not establish when an original portal record first became public. Section 5.4.5.3 of the eSett handbook permits final day-ahead prices to be delivered to eSett by noon on the 13th day after the delivery date. The 21-day feature delay provides room for those changes and the following reporting process. This is a conservative historical availability rule. The earlier archive does not include independently collected original vintages; later corrections may persist. The prospective receipt records the times the public source responses were actually obtained. For 8 December the newest regional observation was 17 November and the newest NO2 anchor was 6 December. [eSett handbook, chapter 5](https://www.esett.com/handbook/) · [Handbook version 5.6, table 15](https://www.esett.com/app/uploads/2026/11/NBS-Handbook-v5.6.pdf#page=63) · [Nord Pool day-ahead timetable](https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/)

## Model specifications

The current-information benchmark responds to the recent movement of the separately licensed NO2 auction anchor. For area A, it equals the seven-day mean area price at the eSett cutoff plus beta times the difference between the recent NO2 anchor and the corresponding seven-day NO2 mean. Beta uses 28 contiguous eSett days ending at the same cutoff. It is the covariance of area and NO2 prices divided by the NO2 variance plus 25, constrained to 0 through 1.25. For NO2, beta is one by definition. The other baselines in the CSV are the last allowable settlement area price, the previous area's market day and the same market weekday one week ago.

LASSO, XGBoost and LightGBM fit separate coefficients or tree ensembles for each bidding area. They estimate the residual around the available benchmark. Inputs include local lagged prices, cross-area levels and averages available by the eSett cutoff, the cleared NO2 anchor history, Norwegian public holidays, weekday indicators and seasonal terms. Standardization for the LASSO is fitted on training dates only. The original 24-hour LEAR specification is a separate model.

The fourth component uses Nixtla's upstream NBEATSx class under a pinned PyTorch release. A pooled network sees a 28-day regional price window ending D minus 21, explicit area identity and exogenous calendar and anchor features already knowable at the issue. Its 21-step output grid spans the unobserved gap. The training objective uses only the last output, the actual target date, and no intermediate delivery outcomes as conditioning information. Scaling of external features uses the training dates only. All four component weights are one quarter, fixed for the study. In the published run, fitting and computing all calibration and holdout predictions took approximately 7.6 seconds on two CPU threads. Data transfers and package startup are separate.

## Reproduce and operate

Use Python 3.12 on an x86-64 CPU. The following commands reproduce the historical numbers, run the prospective receipt replay and verify the scorecard and publication guards offline after dependency installation.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python regional_study.py --output replay
python regional_ledger.py replay 2026-12-08 --archive regional
python verify_regional.py
```

Keep the two frozen training files beside the model code. The issuer checks their hashes and independently fetches its recent eSett and NO2 windows. This means that the general public data archive may evolve without changing the training sample for existing receipts.

```sh
python regional_ledger.py issue YYYY-MM-DD --archive dist/data/regional
python regional_ledger.py score YYYY-MM-DD --archive dist/data/regional
```

For a live issue, the service downloads all five eSett prices and the recent eight-day NO2 curve over public HTTPS without an API key. If a required interval is missing, a provider is unreachable or the cutoff has passed, the command does not publish a partial issue. The same command can be retried while its input window is open. Each prospective filename is created atomically and retained across repeated invocations. The receipt is named `YYYY-MM-DD.regional.forecast.json`. Its source inputs are embedded. The public site can use `zones.NO1.forecast`, `zones.NO1.availableBaseline` and `zones.NO1.models`, with the same fields for each area.

The scorer can first run after the entire local target delivery day has ended, from midnight Oslo time on D plus one. It requires every settlement interval in every area. Its file `YYYY-MM-DD.regional.score.json` links to the original `forecastSha256` and stores the dated source hashes, the five area prices and every absolute error. It records the first complete set of references captured by the scorer. Later eSett revisions are possible. For 8 December the first potential scoring day is 9 December.

The input archive for this date range can also be fetched independently. It is retained here so that provider revisions do not prevent reproduction.

```sh
python build_regional_inputs.py --start 2021-11-01 --through 2026-12-05 --out fetched --cache cache
python prepare_anchor.py spot-daily.csv --out reconstructed-anchor.csv
```

The second command reads the primary project spot download. It selects NO2 and the frozen date range, preserving the precision of the original Energy-Charts aggregation. [Published NO2 spot archive](https://teralab.no/data/spot-daily.csv)

## Attribution

TeraLab project code uses Apache 2.0. The eSett Open Data portal declares CC0 1.0. The independent NO2 anchor's source is Bundesnetzagentur and SMARD.de through the Fraunhofer ISE Energy-Charts API. The NO2 source responses declare CC BY 4.0. The downloaded native values were combined into local delivery-day means and the model predictions are derived research outputs. Each third-party model library retains its own licence. [eSett open data](https://opendata.esett.com/) · [eSett API terms](https://opendata.esett.com/terms) · [SMARD reuse](https://www.smard.de/en/datennutzung) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Nixtla NeuralForecast](https://github.com/Nixtla/neuralforecast) · [XGBoost](https://github.com/dmlc/xgboost) · [LightGBM](https://github.com/microsoft/LightGBM) · [scikit-learn](https://github.com/scikit-learn/scikit-learn)
