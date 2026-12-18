# Seven individual Norwegian power price forecasts

Mohammad Allahdadi · TeraLab · 6 December 2026

[Published forecasts and results](https://teralab.no/forecasts/model-portfolios/) · [Dated individual forecast CSV](https://teralab.no/data/individual-price-forecasts.csv) · [Study data](https://teralab.no/data/model-combinations.json)

## Why there was a mean

The national project first issued LASSO, XGBoost, LightGBM and NBEATSx. Its published summary gave them a quarter of the weight each. When some estimates are high and others are low for the same area and day, part of their errors cancels. Across the 1,850 matched area-days, 571 actual prices lay strictly between the lowest and highest of these four estimates. Averaging their four separate MAEs gives 16.60 EUR/MWh. Averaging their predicted prices first gives a forecast with MAE of 15.74 EUR/MWh. An average of the price estimates can still be worse than a particular individual. On the full period its margin over LASSO was 2.63 EUR/MWh, with a paired 95% interval from 2.03 to 3.40. NBEATSx had a lower full-period MAE than the average in NO1, NO2, NO3 and NO5, and LASSO in NO4 by 0.001 EUR/MWh.

Work on other electricity markets also found that equal weights can be competitive while rankings change with the market and period. The open Nord Pool benchmark studied ensembles of variants within LEAR and within its neural network family. Neither result identifies the best members for this dataset. [Nowotarski, Raviv, Trück and Weron](https://ideas.repec.org/a/eee/eneeco/v46y2014icp395-412.html) · [Lago, Marcjasz, De Schutter and Weron](https://doi.org/10.1016/j.apenergy.2021.116983)

## What was selected and when

The model pool contains LASSO, XGBoost, LightGBM, NBEATSx, a quantile forest, Anchored Chronos-Bolt and Nordic MLP. Each predicts the elapsed-time mean day-ahead price for the local delivery day in each Norwegian price area. Every model is re-estimated before each delivery day on up to 1,456 earlier days. The forecasts, precision, target, equal zone weight and information cutoffs are the same for every comparison. The previous local price is an ex-post market reference. The issue-time inputs, area prices through D minus three and the NO2 auction through D minus one, are documented in the regional methods. [Model methods](https://teralab.no/data/model-lab-method.md)

1. Select on 161 days from 1 December 2025 through 10 May 2026 using pooled mean absolute error. Consider every nonempty subset of seven models, including seven singletons and 120 multi-model means. Allocate the same weight to each included model. Break equal selection losses by smaller subset size, then lexical component identifiers.
2. Leave out 11 through 31 May. This 21-day gap is longer than the three-day settlement lag, so the last selection outcome is known before the first forecast in June.
3. Evaluate the locked selection on 188 later days from 1 June through 5 December 2026, spanning 940 area-days. The tested alternatives are the best single selected on the early sample, one winner per size, the overall selected mean and a price-range rule. We keep the historical four-model reference at the precision of its original issue.
4. For the range rule, use the maximum minus the minimum of eight already-observable NO2 daily prices from D minus eight through D minus one. Freeze the median range from the 161 selection days (37.59896 EUR/MWh). Above that threshold use the high-range subset, otherwise use the low-range subset. Each subset is selected within its own early observations using the same criterion.

The seven-model ledger and the full-period errors were already public. The later window tests the selection procedure chronologically. It is a historical reconstruction on a partially seasonal sample. Archived prices can contain revisions. New dated forecasts provide the genuinely prospective check.

## What the comparison showed

The three selected models were Anchored Chronos-Bolt, quantile forest and XGBoost. The later error was 16.66 EUR/MWh. The single model chosen on the selection period, quantile forest, recorded 16.37. The difference was −0.29 EUR/MWh with a paired 95% interval of −0.81 to 0.10, so the selected mean did not beat the selected single model. Against the original four-model mean at 16.58, the gain was −0.08 with interval −0.64 to 0.47. NBEATSx achieved the lowest later MAE among the seven individual models at 15.98. Carrying forward the previous area price gave 17.05. NBEATSx was identified as the later leader after observing the outcomes.

The low-range rule selected Anchored Chronos-Bolt, LASSO and quantile forest. The high-range rule selected Anchored Chronos-Bolt and LightGBM. The high range occurred on 80 of the 161 selection days and 170 of the 188 later days. The switching rule's later MAE was 17.10, 0.52 EUR/MWh worse than the original four-model mean with interval −1.11 to −0.02. Both fixed and switching rules have a daily forward record.

The paired intervals use 2,500 overlapping moving-block bootstrap draws with seven consecutive delivery days per block and seed 171. The five-area vector stays together on a day. A positive gain equals the reference error minus the candidate error. The intervals describe individual contrasts without adjustment across all subsets. A win rate is the fraction of matched area-days with strictly smaller absolute error than its named reference. Ties stay in the denominator. Population-wide averages weight the five areas equally, independently of consumption or tradable volume. [All 127 subsets](https://teralab.no/data/combination-subsets.csv) · [All later predictions and realized prices](https://teralab.no/data/combination-test-decisions.csv)

## Forward records

Each component retains its actual pre-auction issue time and source SHA-256. The seven-model CSV links every row to its original file. A subsequently issued combination carries its own timestamp, fixed membership and policy digest, plus the digests of both component releases. An incomplete forecast group stays visible as awaiting issue. A matched individual ranking requires 30 complete delivery days. A late release cannot be filled in retrospectively. The individual forecasts and both combination trials use the same existing daily publisher. [Individual scorecard](https://teralab.no/data/individual-price-scorecard.json) · [Combination scorecard](https://teralab.no/data/combination-scorecard.json) · [Selection rules](https://teralab.no/data/combination-policy-v2.json)

Run the research replay from the project root with Python, NumPy and Matplotlib.

```sh
python3 research/regional/combination_study.py
python3 research/regional/lab_figures.py dist/data/individual-months.json dist/assets
python3 scripts/build_site.py
python3 scripts/verify_site.py
```
