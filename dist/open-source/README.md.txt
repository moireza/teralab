# TeraLab

We forecast electricity prices across Norway’s five bidding zones and compare the open models we run. Every forecast has a pre-auction timestamp. When prices settle, the public register matches each estimate to its outcome.

[Live forecasts](https://teralab.no/forecasts/) · [Model scorecard](https://teralab.no/forecasts/model-portfolios/#live-results) · [Forecast CSV](https://teralab.no/data/individual-price-forecasts.csv) · [Excel workbook](https://teralab.no/downloads/TeraLab.xlsx)

![Our models and their forecasts in EUR per MWh for all five Norwegian price areas for delivery on 8 December 2026](docs/forecast-example.png)

The figure is a dated forecast for 8 December 2026. The live register includes the original values, missing issues and settlements as they arrive.

## Get the latest prices

Read the latest published NO2 forecasts with Python. The same feed covers NO1 through NO5. No API key or Python packages are required.

```python
import csv
from io import StringIO
from urllib.request import urlopen

url = "https://teralab.no/data/individual-price-forecasts.csv"
with urlopen(url, timeout=20) as response:
    rows = list(csv.DictReader(StringIO(response.read().decode("utf-8"))))

delivery = max(row["delivery"] for row in rows)
for row in rows:
    if row["delivery"] == delivery and row["area"] == "NO2":
        print(delivery, row["model"], row["forecast_EUR_MWh"], "EUR/MWh")
```

## Run the dashboard locally

```sh
git clone https://github.com/moireza/teralab.git
cd teralab
python3 -m http.server 8000 --directory dist
```

Open [localhost on port 8000](http://localhost:8000/). The published dashboard runs offline. Use Python 3.12 and Git to [rebuild and verify the release](CONTRIBUTING.md).

## Explore the project

| What you want to do | Start here |
| --- | --- |
| Compare LASSO, XGBoost, LightGBM, NBEATSx, Nordic MLP, quantile forest and Anchored Chronos-Bolt | [Live model portfolios](https://teralab.no/forecasts/model-portfolios/) · [Model specifications](research/regional/MODEL-LAB.md) |
| Check whether averaging helps | [Selection, holdout and 127 fixed subsets](research/regional/COMBINATIONS.md) |
| Inspect the separate hourly NO2 study and CatBoost challenger | [Hourly record](https://teralab.no/forecasts/no2/) · [Price research](research/price/PRICE-RESEARCH.md) |
| Explore weather, reservoirs, flows and balancing data | [Market data](https://teralab.no/data/) · [Source rights](NOTICE.md) |
| Model a flexible load, a hedge or a paper futures position | [Market tools](https://teralab.no/tools/) · [Execution assumptions](research/futures/market-method.md) |
| Reproduce an issue or verify a settlement | [Daily operations](research/price/OPERATIONS.md) · [Run receipts](https://teralab.no/updates/) |

## How scoring works

A release locks the forecast and its input hashes before the auction cutoff. The first complete regional settlement links back to that issue. Rankings use mean absolute error in EUR/MWh on the same delivery days for all models. A national live leader requires 30 complete matched days. The previous-day eSett price provides the comparison.

The individual forecasts are the main record. The original four-model mean, two separately timestamped combination rules and historical backtests have their own results. [Individual forecast register](https://teralab.no/data/individual-price-scorecard.json) · [Combination register](https://teralab.no/data/combination-scorecard.json)

## Contribute and cite

Forecast comparisons, reproducible data corrections and improvements to the market tools are welcome. [Report an issue](https://github.com/moireza/teralab/issues) · [Contribution guide](CONTRIBUTING.md) · [Citation](CITATION.cff)

Created by [Mohammad Allahdadi](https://www.linkedin.com/in/moireza/). Original code uses [Apache 2.0](LICENSE). Data, model weights, fonts and photographs carry the terms of their respective providers. [Attribution and reuse](NOTICE.md)
