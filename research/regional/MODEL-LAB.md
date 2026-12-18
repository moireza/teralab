# TeraLab model portfolios

Mohammad Allahdadi · 6 December 2026

[Live comparisons and dated forecasts](https://teralab.no/forecasts/model-portfolios/) · [Machine-readable protocol](https://teralab.no/data/model-lab-protocol.json) · [All historical forecasts](https://teralab.no/data/model-lab-backtest.csv.gz)

## What is being forecast

For each local delivery day, predict the average wholesale day-ahead price in each of Norway’s five bidding areas. Every physical settlement interval contributes its actual duration, including on the 23-hour and 25-hour clock-change days. The unit is EUR/MWh. The original trial used the mean of LASSO, XGBoost, LightGBM and NBEATSx as its reference. The current site displays all seven individual forecasts first. [Seven-model results and combination tests](https://teralab.no/data/model-comparison-method.md)

## Version 2: settings from the forecasting literature

Version 1 trained every model once, on data through November 2025, and fed it area prices that were 21 days old and NO2 prices that were two days old. It worked in EUR/MWh. In NO4, where the daily price sat near zero most of the year, that gave negative forecasts on up to a third of the days although only four daily prices in the test year were below zero. Version 2 issues from 19 December 2026 for delivery on 20 December. Older releases keep their original receipts and stay in the logs, but the live tables count version 2 only.

Every setting below was chosen on the validation year from 1 December 2024 to 30 November 2025 and locked before the test year was scored, as Lago et al. (2021, section 5.7) require. Hyperparameters moved the error far less than the information set and the transform: on the validation year the best and median tree settings were within 0.2 EUR/MWh of each other.

| Setting | Version 2 | Version 1 | Source |
| --- | --- | --- | --- |
| Recalibration | Every issue, on up to 1,456 earlier days | Once, on 1 March 2022 to 10 November 2025 | Lago et al. (2021), sections 4.2 and 5.6: daily recalibration, windows of 56, 84, 1,092 and 1,456 days |
| Newest area price | D−3, which eSett has published at issue | D−21 | The issue window, 13.00 on D−2 to noon on D−1 |
| Newest NO2 auction | D−1, cleared about 13.00 on D−2 | D−2 | Nord Pool day-ahead timetable |
| Transform | Area hyperbolic sine, each forecast a change from the newest area price | None | Uniejewski, Weron and Ziel (2018). On the validation year asinh scaled by the median and MAD gave 38 negative NO4 forecasts against 3 actual, plain asinh 1 |
| LASSO penalty | Chosen by AIC at every fit (LARS), then refitted | Fixed α = 0.7 | Lago et al. (2021), section 4.2.2 |
| XGBoost | 300 trees, depth 5, learning rate 0.03, minimum child weight 5, λ = 10, row and column sampling 0.8 and 0.5 | 190 trees, depth 3 | Validation grid of 48 settings. XGBoost documentation on subsampling |
| LightGBM | 150 trees, 15 leaves, learning rate 0.03, 20 rows per leaf, λ = 10 | 175 trees, 12 leaves | Validation grid of 48 settings. LightGBM tuning guide: fewer leaves than 2^depth, minimum rows per leaf against overfitting |
| NBEATSx | 56-day input, two layers of 128 units, Adam 0.001 halved twice, batch 256, early stopping on the newest fifth with patience of ten checks, mean of four members | 48 units, 22 fixed epochs, one member | Olivares et al. (2023), table 2 and sections 4.3.3 to 4.3.5 |
| Nordic MLP | One layer of 64 units, L2 penalty 10, early stopping on a fifth of the days, mean of four members | 48 and 24 units, 64 fixed epochs | Lago et al. (2021), section 4.3: early stopping on 42 of 208 weeks and an ensemble of four |
| Quantile forest | 300 trees, five rows per leaf, half the regressors per split | 128 trees, eight rows per leaf, depth 12 | Meinshausen (2006). Five per leaf is Breiman's regression default |
| Chronos-Bolt | 1,024 days of context, extended by the two days the NO2 auction has already priced: the newest area price moved by the NO2 change times the area's daily pass-through over 56 days, capped at one. Then one day ahead | 28 days, 21 days ahead, then moved by the NO2 change | Ansari et al. (2024), figure 11: accuracy rises with context up to 1,024. Moving the forecast afterwards counted a jump twice after a price dip and gave 1,470 EUR/MWh against 151 on 23 September 2026 in the test year |
| Benchmark at issue | The newest area price, D−3 | A seven-day mean shifted by the NO2 move | Lago et al. (2021), section 5.4: a naive reference |

The validation MAE across the five areas fell from 17.1 EUR/MWh for the weekly naive forecast to 11.1 for the boosted trees, 11.05 for NBEATSx, 11.7 for LASSO, 11.9 for the MLP and 11.6 for Chronos-Bolt. The last two validation days were not yet settled when the first test forecast was issued. The settings were chosen on the validation year as a whole. A forecast below zero is kept: the harmonised day-ahead floor is −600 EUR/MWh from 29 May 2026, so a negative price is possible, and no source recommends clipping it.

Lago et al. tune neural hyperparameters with 1,500 Bayesian trials. We tested a smaller grid on the validation year: 36 NBEATSx settings and 32 MLP settings. The test period was public when version 2 was written, so the dated forward record remains the independent test. Sources: [Lago et al. (2021)](https://doi.org/10.1016/j.apenergy.2021.116983), [Uniejewski, Weron and Ziel (2018)](https://doi.org/10.1109/TPWRS.2017.2734563), [Marcjasz, Serafin and Weron (2018)](https://doi.org/10.3390/en11092364), [Olivares et al. (2023)](https://doi.org/10.1016/j.ijforecast.2022.03.001), [Ansari et al. (2024)](https://arxiv.org/abs/2403.07815), [Meinshausen (2006)](https://www.jmlr.org/papers/v7/meinshausen06a.html), [LightGBM tuning](https://lightgbm.readthedocs.io/en/latest/Parameters-Tuning.html), [XGBoost parameters](https://xgboost.readthedocs.io/en/stable/parameter.html), [ACER decision 02/2026 on harmonised clearing prices](https://www.acer.europa.eu/).

## Why these three

| Challenger | Evidence and implementation | What the Norwegian test asks |
| --- | --- | --- |
| Nordic MLP | Lago and colleagues published a dense neural network benchmark using hourly Nord Pool prices and fundamental forecasts. Their DNN ensemble recorded 1.683 EUR/MWh MAE and the LEAR ensemble 1.738 on the historical Nordic sample. Their pairwise test did not establish a significant Nordic difference. TeraLab uses an independent scikit-learn implementation for five simultaneous daily outputs. | Can learning the five areas together beat separate regressions, tree ensembles and NBEATSx with the same price and calendar inputs? |
| Quantile forest | Meinshausen’s quantile regression forests estimate a conditional distribution. Cornell, Dinh and Pourmousavi included quantile forests in a study of volatile Australian electricity prices. TeraLab runs Zillow’s open implementation, fitting one forest per area. | How often do the 10th and 90th percentile bounds actually enclose the auction price, and how wide are they? |
| Anchored Chronos-Bolt Tiny | Amazon publishes an Apache-2.0 checkpoint with approximately 9 million parameters. Bolt directly forecasts quantiles. Its weights predate the Norwegian evaluation period. TeraLab runs the original checkpoint on CPU and adds an observable regional price adjustment. | Can a pretrained time-series model add information beyond the price of NO2 and older local settlement history? |

Sources for the three methods are the [Lago et al. paper](https://doi.org/10.1016/j.apenergy.2021.116983), [EPF Toolbox](https://github.com/jeslago/epftoolbox), [scikit-learn](https://github.com/scikit-learn/scikit-learn), [Meinshausen’s paper](https://www.jmlr.org/papers/v7/meinshausen06a.html), [Australian power study](https://arxiv.org/abs/2311.07289), [quantile-forest](https://github.com/zillow/quantile-forest), [Chronos code](https://github.com/amazon-science/chronos-forecasting) and [official Bolt checkpoint](https://huggingface.co/amazon/chronos-bolt-tiny/tree/a0e552de83495b5c28c14c71c374f3e33280b340).

### Popularity and alternatives

We checked public GitHub API counts on 6 December 2026. Scikit-learn had 68,500 stars, Google TimesFM 36,044, CatBoost 9,233, Amazon Chronos 6,428, Nixtla NeuralForecast 4,334, EPF Toolbox 422 and Zillow quantile-forest 257. Counts describe entire repositories. CatBoost already has a separate NO2 hourly trial at TeraLab. TimesFM is a candidate for a later, prospectively registered comparison against Bolt. We chose the small Bolt checkpoint for a first reproducible CPU deployment. The Nord Pool-specific evidence favours testing an independently written dense network even though the research repository is smaller. [GitHub public repository metadata](https://docs.github.com/en/rest/repos/repos#get-a-repository) · [TimesFM](https://github.com/google-research/timesfm) · [NeuralForecast](https://github.com/Nixtla/neuralforecast) · [CatBoost](https://github.com/catboost/catboost)

The forecast origin matters as much as the architecture. A Norwegian study reports strong results when predicting the next hour using recent hourly prices. That information set differs from issuing all areas before tomorrow's auction. [Norwegian five-zone study](https://arxiv.org/abs/2604.26634) · [Nord Pool auction process](https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/)

## Historical design and limitations of version 1

This section describes version 1, which issued forecasts from 8 to 19 December 2026.


The three challengers share the incumbent’s input calendar and evaluation dates. Supervised weights use 1,351 days from 1 March 2022 to 10 November 2025. The replay covers 1 December 2025 through 5 December 2026. There are 370 matched dates and 1,850 area-days, with observations from each model, the incumbent, and both benchmarks on every date. Training uses a single fixed sample. Inputs roll forward each day. There is no shuffle of dates between training and testing, test-based model selection inside the fit or holdout-based tuning. The test period and the incumbent's results were public before the new models were designed. The prospective run is the independent test.

The historical clock is 13.00 Oslo time two days before the target. The newest regional eSett reference is D minus 21, giving the reporting and revision process time. Only the last 28 such observations and eight cleared NO2 prices through D minus two enter the forecast, together with deterministic calendar variables. Earlier versions of historical source responses are unavailable. A later revision could therefore affect a historical result. Every forward addendum reuses the incumbent's exact previously captured inputs, is issued before the same auction gate and saves a separate timestamp and SHA-256. The original incumbent forecast keeps its original issue time. [eSett Open Data](https://opendata.esett.com/) · [eSett Nordic Balance Settlement Handbook](https://www.esett.com/handbook/) · [Norwegian regional study and source files](https://teralab.no/downloads/regional-study.zip)

The MLP has two hidden layers with 48 and 24 units, ReLU activation and 64 Adam epochs. Training-only means and standard deviations scale the predictors. The outputs are five residuals relative to the known regional benchmark, normalized by recent local variability. The quantile forests use the same residual definition with 128 trees per area, minimum leaf size eight, maximum depth 12 and all leaf observations for quantiles. The Chronos input is 28 unadjusted local prices through D minus 21. We take step 21 of its direct forecast and add the incumbent benchmark less the seven-day local mean at that cutoff to each quantile. Crossed output quantiles are put in increasing order. The short context and the long gap to the target are material limits. Hyperparameters, checkpoint file digests and dependency versions are released with the source.

## Reading the results

MAE is the average absolute price error in EUR/MWh. The primary win rate counts all area-days on which a model’s absolute error is strictly below the four-model mean’s. Ties stay in the denominator. All point estimates are compared at the published precision of four decimals. The 95% intervals for relative MAE resample seven consecutive days at a time with all five areas together, 2,500 draws with seed 171. These are individual descriptive intervals without adjustment for testing several challengers. Quantile forecasts also report 80% interval coverage, mean interval width and average pinball loss across P10, P50 and P90.

The reference and research tables also show the standard naive forecast from the forecasting literature: yesterday's local price for Tuesday to Friday and the price a week earlier for Saturday to Monday. Like the previous-day price it needs the area auction price of the day before, so it is recovered from eSett after delivery. The column against it is one minus the relative MAE. Each paired comparison there gives a block-bootstrap interval and a two-sided Diebold-Mariano p-value, with a Newey-West variance over seven days. On the research page the compared model is the best of the point models on the same days, so its p-values are multiplied by the number of point models.

An additional persistence benchmark uses the previous delivery day's price in the same area. A participant with timely local auction data has fresher information than the research feed. For the live comparison, we lock the rule at issue and recover the numerical reference afterwards from CC0 eSett. The separately dated reference links to the target settlement and forecast digests. A missing reference leaves those matched comparisons pending and has no effect on primary scoring. An error win against either reference measures forecast accuracy. Exchange mispricing would need evidence about a tradable instrument.

The live table includes only dated pre-auction records followed by a complete regional settlement. All models are compared on the same dates. A descriptive leader requires 30 settled delivery days, and missed issues are listed separately. A delayed or missing result never becomes a win.

## OLS reference

A plain regression is the fixed reference for the seven models. It is re-estimated at every issue on the last 365 delivery days with a known outcome. The regressors are the local eSett price three, four and seven days before delivery, the cleared NO2 auction price one and two days before delivery and six weekday indicators. Every input is public under an open licence when the forecast is issued: eSett (CC0) has published the area price for D minus three, and SMARD through Energy-Charts (CC BY 4.0) has published the NO2 auction for D minus one. Each dated receipt under `/data/reference/` stores the forecast, the coefficients, the regressor values and a hash of the training rows.

Two further references need the area auction price of the day before delivery: the previous-day local price and an OLS on lags one, two and seven. Energy-Charts restricts the NO1, NO3, NO4 and NO5 auction prices to private and internal use, so TeraLab recovers them from eSett after delivery and reports them as retrospective references. On the 188 later test days the issue-time OLS had 17.41 EUR/MWh MAE, the previous-day price 17.05, the fresh-price OLS 15.29 and LASSO 24.66. The specification was written down before it was scored, but the test period was already public, so the dated forward record is the independent test. The replay in `reference-backtest.csv` uses the current eSett archive and only appends new days. [Replay](https://teralab.no/data/reference-backtest.csv) · [Scorecard](https://teralab.no/data/reference-scorecard.json) · [Model code](https://github.com/moireza/teralab/blob/main/research/regional/reference_model.py)

The same scorecard reports interval calibration. A rolling conformal step widens P10 to P90 by the 80th percentile of the misses over the last 90 days that were known three days before delivery. In the replay it lifts quantile forest coverage from 59.9% to 77.9% and Chronos-Bolt from 73.1% to 79.9%, at the cost of wider intervals.

## Research models

Four statistical models and one price interval run beside the seven models, on their own page and scorecard. They are re-estimated at every issue and use only inputs that are public then: local eSett prices through D minus three and the cleared NO2 auction, daily and hourly, through D minus one. Each follows one published method, adapted from hourly prices to the daily area price. [Results](https://teralab.no/forecasts/research-models/) · [Replay](https://teralab.no/data/research-backtest.csv) · [Model code](https://github.com/moireza/teralab/blob/main/research/regional/research_models.py)

| Model | Method | Where it departs from the source |
| --- | --- | --- |
| LASSO autoregression | Lago et al. (2021): LASSO with the penalty chosen by AIC, median and MAD scaling with the area hyperbolic sine, and the mean of four calibration windows of 56, 84, 1,092 and 1,456 days. | Regressors are the five area prices at lags 3, 4, 5 and 7, the NO2 auction at lags 1 and 2 and weekday indicators. The source uses 24 hourly prices at lags 1, 2, 3 and 7 and load and generation forecasts. |
| Seasonal component | Nowotarski and Weron (2016): a Hodrick-Prescott trend held at its last value, plus an autoregression on the remainder with Monday, Saturday and Sunday indicators, on a 360-day window. | The area hyperbolic sine replaces the logarithm because area prices can be negative. Lags are 3, 4 and 7, the NO2 auction replaces load, the minimum-price term is left out, and the hourly penalty 5e9 is rescaled to daily data. |
| Hourly price factors | Raviv et al. (2015): five principal components of the 24 hourly prices, a vector autoregression on lags 1, 2 and 7, and the mean of the 24 hourly forecasts, on a five-year window with weekend and month indicators. | Hourly auction prices are open for NO2 only. The other areas add a regression forecast of their price difference to NO2. That step is ours. |
| Additive model | Gaillard et al. (2016), quantGAM: an additive model of penalised cubic splines with the smoothing chosen by generalised cross-validation, then a linear quantile regression on the fitted effects, trained on all earlier days. | The effects are the time of year, the local price at lag 3, the mean and the maximum of the NO2 auction at lag 1 and five day types. The source fits one model per hour with load forecasts, a forecast of the day's maximum price and seven day types with holidays. One smoothing parameter is shared by the effects, the area hyperbolic sine replaces the logarithm, and only the median is published. |
| Quantile regression averaging | Nowotarski and Weron (2015): quantile regressions of the outcome on the point forecasts, on a 182-day rolling window as in their 2018 review. | It combines the first three models above, a fixed set, and reports P10, the median and P90. It starts after 91 scored days. |

The replay starts on 1 December 2025 and only appends new days. It runs on the current archives. Earlier versions of the eSett responses are not kept, so a later revision can affect a replayed forecast. The test period was public before these models were written, so the dated forward record under `/data/research/` is the independent test. Sources: [Lago et al. (2021)](https://doi.org/10.1016/j.apenergy.2021.116983), [Nowotarski and Weron (2016)](https://doi.org/10.1016/j.eneco.2016.05.009), [Raviv et al. (2015)](https://doi.org/10.1016/j.eneco.2015.05.014), [Gaillard et al. (2016)](https://doi.org/10.1016/j.ijforecast.2015.12.001), [Nowotarski and Weron (2015)](https://doi.org/10.1007/s00180-014-0523-0) and [Nowotarski and Weron (2018)](https://doi.org/10.1016/j.rser.2017.05.234).

## Procurement case

Before each auction, a price-taking operator assigns one flat 1 MWh job to either an existing NO1 or NO2 facility. Every model sees the same job and the same decision time. The alternative is 0.5 MWh at each site. Identical predicted prices retain that split. The simulator publishes the allocation, the realized bill, gross and net savings, the fixed NO1 and fixed NO2 alternatives, and the proportion of days with positive net savings.

Net saving in EUR equals the bill for the 50/50 split minus the chosen energy bill minus EUR 1 times the MWh diverted from the split. That last input is illustrative. A full allocation moves 0.5 MWh for EUR 0.50. Both facilities must be able to run the workload, with a flat consumption profile and the same useful output. Local network charges, taxes, equipment, transaction constraints and site-specific efficiency can change the commercial result. [Daily paper allocations and costs](https://teralab.no/data/model-lab-procurement.csv.gz)

## Other Nordic products

TradeWpower publicly describes weekly energy-weather outlooks, hydrological balances, historical analogues and comparisons with futures curves. Versiro describes using forecasts for intraday decisions. A promising separate TeraLab trial would lock a weekly inflow or area-spread forecast before the latest NVE and weather releases, then compare with seasonal persistence. Statkraft and UiO's open Shyft framework is a possible hydrological component. Historical evaluation would need original publication times for reservoir reports and original weather forecast runs. These commercial services do not publish the parameters needed to reproduce their private trading systems. [TradeWpower](https://www.tradewpower.no/solutions/) · [Versiro](https://www.versiro.com/) · [Shyft](https://shyft.readthedocs.io/en/latest/content/project/what_is_shyft.html)

A futures signal needs the index and full delivery period in the contract, a bid and ask available at the decision, executable size, costs and subsequent exit or settlement. A daily area forecast cannot stand in for a Nordic system month or an EPAD. TeraLab's existing paper desk accepts user-supplied quotes. The public model portfolios report physical procurement scenarios. [Paper futures desk](https://teralab.no/tools/#trader) · [Nordic system and EPAD products](https://www.nordpoolgroup.com/en/trading/euronext-nord-pool-power-futures-market/) · [Historical quote products](https://www.euronext.com/en/products-services/nexthistory) · [Market data terms](https://www.euronext.com/en/data/real-time-data/pricing-specs-agreements/market-data-pricing-policies)

## Reproduce the experiment

Run these commands from the project root on Linux with Python 3.12. The first trial downloads about 35 MB of Apache-licensed model files and checks both SHA-256 digests. Subsequent runs reuse that local cache. The inference loader uses safetensors with remote model code disabled.

```sh
sh research/price/ensure_runtime.sh
.forecast-cache/models/bin/python research/regional/lab_study.py
.forecast-cache/models/bin/python research/regional/lab_figures.py dist/data/model-lab-months.json dist/assets
.forecast-cache/models/bin/python research/regional/lab_ledger.py replay 2026-12-08
.forecast-cache/models/bin/python research/regional/test_model_lab.py
python3 scripts/build_site.py
python3 scripts/verify_site.py
```

The scheduled publisher timestamps each challenger release and links it to the original five-area forecast. It adds the first complete outcome after delivery. The source download includes the TeraLab implementation, the fixed training data, CPU settings, chart code and every forecast and procurement decision. Each upstream dependency retains its own licence. [Source download](https://github.com/moireza/teralab/archive/refs/heads/main.zip)
