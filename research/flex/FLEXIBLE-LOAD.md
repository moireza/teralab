# Flexible load book for NO2

Mohammad Allahdadi’s Kraftobservatoriet project reconstructed the wholesale purchase cost of a customer using 1 MWh every eligible day in southwestern Norway. Four hours at 250 kW cost €32,297.93 across 365 delivery days when chosen with the frozen four-model ensemble. The same operating rule using yesterday's auction curve cost €33,389.49. Uniform demand across each day cost €42,884.94. Savings measure avoided procurement expenditure in euros. The test used hypothetical schedules and placed no orders.

## Cost comparison

| Schedule | Total wholesale cost | Mean cost per MWh | Cost difference from ensemble |
| --- | ---: | ---: | ---: |
| Ensemble, four forecast hours | €32,297.93 | €88.49 | €0.00 |
| Previous day, four forecast hours | €33,389.49 | €91.48 | €1,091.56 higher |
| Flat hourly demand | €42,884.94 | €117.49 | €10,587.01 higher |
| Four cheapest actual hours, known in hindsight | €30,885.59 | €84.62 | €1,412.34 lower |

Most of the improvement over a flat schedule was also available from the simple prior-day rule. It saved €9,495.45 against flat consumption. Comparing the two schedules with the same operating flexibility isolates the model's additional €1,091.56 over this sample.

| Compared with | Cheaper days | Costlier days | Equal days | Saving per delivered MWh | Seven-day block 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous-day schedule | 182 | 90 | 93 | €2.99 | €2.05 to €4.30 |
| Flat demand | 358 | 7 | 0 | €29.01 | €25.55 to €32.17 |

On 6 September 2026 the ensemble spent €7.35 while prior-day timing cost €129.54, the largest saving against that benchmark. The largest loss was 26 March, when the ensemble cost €73.03 and prior-day timing cost €61.67. Its worst result against flat demand was 10 October, €95.67 against €81.94. These dates are selected by a fixed maximum or minimum over all eligible dates. Every outcome appears in the daily ledger.

## Scheduling and settlement

The decision cutoff was 10.00 Europe/Oslo on the calendar day preceding delivery. The equal-weight ensemble combines LEAR, XGBoost, LightGBM and NBEATSx using the parent research ledger's fixed hourly forecasts. Model fitting ended with delivery data through 30 November 2025. The historical test covers 1 December 2025 to 5 December 2026. It scores the same 365 eligible dates as the parent forecast experiment. No costs, volume or savings accrue during the five omitted dates from 7 through 11 April 2026.

The load can run four nonconsecutive physical hours each day. The model takes the four lowest forecast scores and allocates 0.25 MWh to each selected hour. The prior-day rule uses the preceding calendar delivery day's published auction prices for the same local clock hours. Those auction prices had cleared before the assumed decision cutoff. Both rules resolve tied scores using the earlier UTC hour. Flat demand receives exactly 1 divided by the number of delivery hours in MWh in each interval. The hindsight schedule uses the four lowest actual hourly prices and gives the constrained cost floor.

Realized cost is the sum of hourly energy in MWh multiplied by the cleared NO2 price in EUR/MWh. A selected hour consumes a constant 250 kW, or 0.0625 MWh in each quarter. The average of its four quarter-hour prices gives the exact hourly energy cost under that assumption. The calculation uses fractional arithmetic and rounds only for reporting. All strategies consume exactly 365 MWh across 8,760 distinct physical hours.

The spring transition had 23 hours and the autumn transition had 25. For a target with two local 02.00 hours, the model assigns both the same forecast, ranks them as distinct UTC hours and settles them at their own separate price. On 25 October 2026 these prices were €55.5725 and €32.1725 per MWh. When yesterday's autumn curve is used to rank today's times, its two 02.00 prices are averaged. When yesterday had no 02.00, the rule takes the average of its known 01.00 and 03.00 prices for that clock slot.

The daily ledger adds savings in euros over time. It uses no capital base, leverage, reinvestment, futures fills, margin accounts or compounding. The simulation assumes a price-taking buyer with perfect ability to follow its schedule. Wholesale costs exclude VAT, grid and capacity charges, degradation, labour, lost output, imbalance settlement, supplier fees and operating constraints. A flat consumer uses approximately 40 to 43.5 kW, so a real increase to 250 kW can materially change capacity charges.

## Operating cost break-even

Relative to previous-day scheduling, the total additional forecast-led operating charge that would exhaust the sample saving is €1,091.56, or €2.99 per delivered MWh across all 365 MWh. Some facilities incur a cost only on volume actually moved from the comparison schedule. The shifted volume is one half of the sum of the absolute hourly volume changes. This counts each moved MWh once. Against the prior-day rule the ensemble moved 118.25 MWh, giving €9.23 per reallocated MWh. Against flat demand it moved 304.1661 MWh, giving €34.81 per reallocated MWh. These thresholds describe additional costs relative to the specified alternative.

## Uncertainty and timing

The paired bootstrap samples 5,000 sets of contiguous seven-day calendar blocks with replacement. It samples independently inside each continuous run of scored dates, preserving its observation count and keeping blocks away from the April gap. The final draw in each run is shortened to the required remaining length. The reported interval spans empirical percentiles 2.5 and 97.5 of the mean daily cost saving. Fourteen-day and 28-day blocks give €2.15 to €4.34 and €2.10 to €4.41 per delivered MWh against prior-day timing. Against flat demand those intervals are €24.87 to €32.90 and €23.95 to €33.36. These estimates condition on the observed NO2 sample and this particular consumer.

The historical auction archive and model run reconstruct what earlier decisions could have used. Original receipt timestamps and all earlier data revisions are unavailable. The test therefore establishes a historical cost comparison. Prospective performance requires forecasts published before the relevant auction and a later settlement record. The model scheduler can run with all target and later prices removed. The script checks that replacing target observations in its forecast ledger also leaves both usable strategies' selected hours unchanged across all scored dates.

## Reproduce and inspect

The ZIP contains the exact two inputs, the standalone script and output ledgers. Run from its extracted directory with Python 3.10 or later and IANA time-zone data installed.

```sh
python3 flex_backtest.py --output replay
```

| File | Contents |
| --- | --- |
| `price-hourly-ledger.csv.gz` | Frozen model forecasts and original clock-hour scoring fields |
| `flex-settlement-input.csv.gz` | The 8,808 physical UTC-hour prices required for the test and the preceding calendar days |
| `flex.json` | Rules, books, comparisons, interval sensitivity, examples, daily and monthly series |
| `flex-daily.csv` | 365 daily outcomes and cumulative nominal savings in euros |
| `flex-monthly.csv` | 13 calendar-month summaries with actual included day counts |
| `flex-schedules.csv.gz` | All 8,760 physical delivery hours, UTC and Oslo timestamps, realized price, scores and allocations |
| `SHA256SUMS.txt` | Download digests for the bundled research files |

The input price excerpt was taken from the archived dataset distributed with the project’s NO2 price research. Rebuilding directly from that archive is also supported by supplying its `delivery_inputs.csv.gz` file with `--physical`. The audit records the frozen forecast ledger and compact price-input digests. Scores in the public model ledger have four decimal places. UTC tie-breaking makes ranking reproducible at this published precision.

Original code is available under Apache 2.0 from the Kraftobservatoriet project. The wholesale auction data are credited to **Bundesnetzagentur | SMARD.de**, via Fraunhofer ISE Energy-Charts, under CC BY 4.0 as declared for this NO2 snapshot. Changes comprise hourly aggregation, filtering, rankings and cost calculations. Model provenance and archived forecast inputs are documented in the separate price research package. [SMARD data use](https://www.smard.de/en/datennutzung) · [Energy-Charts API](https://api.energy-charts.info/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Nord Pool day-ahead price calculation](https://www.nordpoolgroup.com/en/trading/Day-ahead-trading/Price-calculation/)
