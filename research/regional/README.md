# Norwegian area price forecasts

This is the four-component regional study. The national forecast tracker now shows [all seven models](https://teralab.no/forecasts/) and [the later combination test](https://teralab.no/forecasts/model-portfolios/#combinations).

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

Before each delivery day the four models were re-estimated on up to 1,456 earlier days, with settings chosen on the validation year from 1 December 2024 to 30 November 2025. [MODEL-LAB.md](MODEL-LAB.md#settings-and-their-sources) lists each setting and its source. Every prediction in the historical table used the input cutoffs specified below. The five areas share 370 test dates from 1 December 2025 through 5 December 2026, for 1,850 area-days.

| Area | Regional ensemble MAE | Newest area price at issue | Previous-day area market price MAE |
| --- | ---: | ---: | ---: |
| NO1 | 14.8672 | 24.5963 | 15.6583 |
| NO2 | 14.6221 | 25.6553 | 16.6356 |
| NO3 | 19.4265 | 25.8368 | 16.4272 |
| NO4 | 16.2675 | 20.8362 | 14.2791 |
| NO5 | 13.5347 | 19.6028 | 12.3800 |

The ensemble lowered mean absolute error against the newest area price at issue in all five areas. Paired 95% intervals for the reduction in EUR/MWh were 7.26 to 12.79 in NO1, 8.35 to 14.39 in NO2, 3.80 to 9.17 in NO3, 2.42 to 6.94 in NO4 and 3.68 to 8.71 in NO5. The estimates use seven consecutive days per bootstrap block and 2,500 draws. An additional comparison uses the previous delivery day's area-specific market price, recovered after delivery for this study. That more recent area price had a lower mean absolute error than the regional ensemble in NO3, NO4 and NO5, and a higher one in NO1 and NO2. Market participants with timely area auction data may have access to that stronger benchmark.

The established NO2 hourly ensemble runs under a different protocol with more recent local curves, forecast weather and a different eligible sample. It retains its original forecasts, results and prospective record. This regional study uses calendar and price inputs.

## Data and historical availability

For each settlement interval, eSett's imbalance sales price minus its reported imbalance-to-day-ahead difference reconstructs the day-ahead reference. The loader requires equal nonmissing sales and purchase prices and all intervals in all five areas. It averages hourly or quarter-hourly source observations over actual time in the Europe/Oslo delivery day. The input archive contains 1,861 complete dates from 1 November 2021 to 5 December 2026, 44,664 physical hours in each zone, five 23-hour days and five 25-hour days. There were no missing common dates. [eSett prices](https://opendata.esett.com/prices_single) · [eSett API terms](https://opendata.esett.com/terms)

An independent NO2 comparison matched Energy-Charts on all 44,664 hourly means exactly. An additional cross-check compared 263 physical hours in each of the five areas with a separate public price display. All differences were at most 0.005 EUR/MWh, consistent with the independent series' rounding. The validation report retains its audit results. [Energy-Charts](https://api.energy-charts.info/) · [Independent hourly price display](https://www.hvakosterstrommen.no/strompris-api)

For delivery day D, the historical decision time is 13.00 in Oslo on D minus two. The newest eSett delivery date available to the regional features is D minus 3. The independent NO2 auction anchor may use up to D minus one, which cleared in the auction on D minus two. The live operational window opens at 13.00 two days before the target and closes at noon the day before delivery. Although the operator can issue later within that window, the source-date cutoffs do not change.

The time on an eSett interval denotes delivery. It does not establish when an original portal record first became public. Section 5.4.5.3 of the eSett handbook permits final day-ahead prices to be delivered to eSett by noon on the 13th day after the delivery date, so a price three days old can still be revised. The live issuer reads the price eSett has published at issue and binds it to the receipt's file digest. The earlier archive does not include independently collected original vintages; later corrections may persist in the replay. The prospective receipt records the times the public source responses were actually obtained. The 8 December receipt above was issued with the earlier cutoffs: its newest regional observation was 17 November and its newest NO2 anchor 6 December. [eSett handbook, chapter 5](https://www.esett.com/handbook/) · [Handbook version 5.6, table 15](https://www.esett.com/app/uploads/2026/11/NBS-Handbook-v5.6.pdf#page=63) · [Nord Pool day-ahead timetable](https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/)

## Model specifications

The benchmark available at issue is the newest area price, three days before delivery (Lago et al. 2021, section 5.4). The other baselines in the CSV are the previous area market day and the same market weekday one week ago.

LASSO, XGBoost and LightGBM fit separate coefficients or tree ensembles for each bidding area. Each forecast is a change from the newest area price on the area hyperbolic sine scale (Uniejewski, Weron and Ziel 2018). Inputs include local lagged prices, cross-area levels, the cleared NO2 auction history through D minus one, Norwegian public holidays, weekday indicators and seasonal terms. The LASSO penalty is chosen by AIC at every fit, and its standardization uses training dates only. The original 24-hour LEAR specification is a separate model.

The fourth component uses Nixtla's upstream NBEATSx class under a pinned PyTorch release. A pooled network sees a 56-day window of each area's prices on the same scale, explicit area identity and the calendar and NO2 features already knowable at the issue. It is the mean of four members, each stopped early on the newest fifth of the calibration days (Olivares et al. 2023). All four component weights are one quarter. Data transfers and package startup are separate from the fit time recorded in `regional-study.json`.

## Reproduce and operate

Use Python 3.12 on an x86-64 CPU. The following commands reproduce the historical numbers, run the prospective receipt replay and verify the scorecard and publication guards offline after dependency installation.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python regional_study.py --daily regional-daily-latest.csv --spot spot-daily.csv --output replay --jobs 4
python regional_ledger.py replay YYYY-MM-DD --archive regional --daily regional-daily-latest.csv --spot spot-daily.csv
```

A receipt replays only with the code and price archives of the commit that published it. The 8 December receipt above was issued by the code of the first release and is included as an example of the receipt and CSV format. The two price archives in this package are the exact files behind `regional-study.json`, whose `inputSha256` field names them.

The issuer reads the published area and NO2 archives, keeps only what was public at issue and records a hash of the training rows in each receipt, so a later revision of the archive cannot change what an existing receipt was trained on.

```sh
python regional_ledger.py issue YYYY-MM-DD --archive dist/data/regional
python regional_ledger.py score YYYY-MM-DD --archive dist/data/regional
```

For a live issue, the daily job first refreshes the published eSett area prices and the NO2 auction archive over public HTTPS without an API key, and the issuer reads them. The NO2 auction comes from Energy-Charts, or from SMARD when Energy-Charts is unavailable. If eSett lacks at most an hour of a day, the mean of the published quarters stands in for that day. If more is missing, the issuer waits, and on the last run before the gate it repeats the day before for up to four days. NO2 takes the cleared auction price in both cases. The receipt lists each filled day under `filledDays`. Filled days are model inputs only and are never scored. If the cutoff has passed, the command does not publish. The same command can be retried while its input window is open. Each prospective filename is created atomically and retained across repeated invocations. The receipt is named `YYYY-MM-DD.regional.forecast.json`. Its source inputs are embedded. The public site can use `zones.NO1.forecast`, `zones.NO1.availableBaseline` and `zones.NO1.models`, with the same fields for each area.

The scorer can first run after the entire local target delivery day has ended, from midnight Oslo time on D plus one. It requires every settlement interval in every area. Its file `YYYY-MM-DD.regional.score.json` links to the original `forecastSha256` and stores the dated source hashes, the five area prices and every absolute error. It records the first complete set of references captured by the scorer. Later eSett revisions are possible. For 8 December the first potential scoring day is 9 December.

The input archive for this date range can also be fetched independently. It is retained here so that provider revisions do not prevent reproduction.

```sh
python build_regional_inputs.py --start 2021-11-01 --through 2026-12-05 --out fetched --cache cache
python prepare_anchor.py spot-daily.csv --out reconstructed-anchor.csv
```

The second command reads the primary project spot download. It selects NO2 and the frozen date range, preserving the precision of the original Energy-Charts aggregation. [Published NO2 spot archive](https://teralab.no/data/spot-daily.csv)

## Attribution

TeraLab project code uses Apache 2.0. The eSett Open Data portal declares CC0 1.0. The independent NO2 anchor's source is Bundesnetzagentur and SMARD.de through the Fraunhofer ISE Energy-Charts API. The NO2 source responses declare CC BY 4.0. The downloaded native values were combined into local delivery-day means and the model predictions are derived research outputs. Each third-party model library retains its own licence. [eSett open data](https://opendata.esett.com/) · [eSett API terms](https://opendata.esett.com/terms) · [SMARD reuse](https://www.smard.de/en/datennutzung) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Nixtla NeuralForecast](https://github.com/Nixtla/neuralforecast) · [XGBoost](https://github.com/dmlc/xgboost) · [LightGBM](https://github.com/microsoft/LightGBM) · [scikit-learn](https://github.com/scikit-learn/scikit-learn)
