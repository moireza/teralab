# Norwegian imbalance settlement and risk

Each quarter-hour has one Norwegian imbalance settlement price per bidding zone. The controlling regulation direction and the signed price difference to the day-ahead market come from eSett Oy. Subtracting the published difference from the imbalance sales price gives the historical day-ahead reference. Prices are in EUR/MWh. A positive spread means that an MWh settled at the imbalance price cost more than at the day-ahead reference. The cash effect on a participant depends on its signed imbalance.

eSett runs Nordic imbalance settlement for Energinet, Fingrid, Statnett and Svenska kraftnät. The eSett Open Data homepage dedicates the portal data to CC0. Its public API terms cover market data provided by this API, and permit subsequent corrections. The price and volume endpoints are EXP14 and EXP13 respectively. The data are historical settlement observations. [eSett Open Data](https://opendata.esett.com/) · [Terms](https://opendata.esett.com/terms) · [API schema](https://api.opendata.esett.com/openapi?format=json) · [Imbalance prices](https://opendata.esett.com/prices_single) · [Imbalance volumes](https://opendata.esett.com/iv_single) · [Nordic Settlement Handbook](https://www.esett.com/handbook/)

## Delivery periods and volume weights

UTC keys identify physical quarter-hours. The presentation groups these by the civil date in Europe/Oslo. A normal day contains 96 intervals, a short day 92 and a long day 100. Duration is 0.25 hours for every observation. Counts and unweighted price means therefore reflect elapsed delivery time. Dominant direction is taken directly from eSett. One means up, minus one means down and zero means stable. The series can have a zero spread in either regulation direction. [eSett Information Service Guide](https://www.esett.com/app/uploads/2025/09/Information-Service-Guide.pdf)

The volume-weighted absolute spread equals the sum of absolute spreads times gross settled imbalance MWh, divided by total gross settled MWh. The weight is published imbalance purchases plus sales. The script checks purchases minus sales against the published net imbalance. These are settled imbalances across parties. Activated reserve energy and national load measure different quantities. The physical weights are already given in MWh per interval.

A price quarter must contain the imbalance price and signed spread to contribute to the price statistics. A complete price day has these plus the regulation direction in all five bidding zones. Volume metrics use only matched priced quarters with both reported physical quantities and publish their denominator. Missing amounts remain blank in CSV and null in JSON. The last day with complete volumes can precede the last complete price day. The handbook sets the normal final reporting day for settlement inputs at thirteen days after delivery. [Settlement reporting schedule](https://www.esett.com/handbook/)

## Historical probability test and future issue

The event is an absolute spread of at least 50 EUR/MWh during a settlement quarter. For an issue date D, the model counts past events for its area and Oslo clock hour across D minus 42 through D minus 15, including both dates. All 14 intervening dates are excluded. The probability is (event count + 1) divided by (observations + 2). The all-hour benchmark uses the same area, same dates and same smoothing. At least 84 observations per clock hour are required. No weather, same-day prices or later settlement information enter the fitted probabilities.

For the historical replay, a new model is fitted at the start of each local delivery day. The Brier score is the mean squared difference between probability and a zero-or-one outcome. Brier skill is one minus the ratio of model Brier score to benchmark Brier score. A positive value indicates an improvement for the selected test period. Every priced quarter counts once. Pooled metrics give equal weight to each available area-quarter. Adjacent quarters and connected areas are correlated. Reported calibration uses observed frequency in fixed probability bands.

The future curve freezes its training sample at the actual issue date. The first target starts at the next physical quarter boundary, followed by 95 more intervals. For example, if the issued curve assigns 0.30 to a quarter, it estimates a 30% chance of the event. The future issue has no measured skill until its delivery periods have elapsed. After refresh, previously issued curves are scored separately as delivery completes and price differences become available. Each issue reports the number of elapsed, observed and originally forecast area-quarters. Overlapping issues are scored individually. The historical test reconstructs forecasts from the latest provider archive and does not contain immutable first-publication vintages. Provider corrections can affect replay results.

## Run and audit

```sh
python3 refresh_balancing.py --nightly --out /absolute/data/folder
```

The default requests the most recent 91 completed Oslo delivery dates. Use `--through YYYY-MM-DD` and `--days N` to rebuild a different period, and `--cache /path` to reuse downloaded closed historical weeks. Insufficient history produces empty historical scores and future forecasts. Refreshes require no credentials. Failed requests are retried, rate-limit waits are honored and incomplete upstream intervals stay visible. Substantially degraded nightly coverage retains the previous snapshot.

The interval CSV contains both source prices’ components, direction and physical MWh. The historical risk CSV reports each out-of-sample probability, benchmark probability, training cutoff and outcome. The JSON contains totals, daily and latest-quarter statistics, SHA-256 digests for the CSVs, historical scores and dated future probabilities. Previously published files are archived together under their original UTC issue timestamp when a later refresh succeeds.
