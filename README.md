# <img src="dist/assets/teralab-mark.svg" alt="TeraLab logo" height="34"> TeraLab

We forecast power prices across Norway’s five bidding zones. Compare the models before the auction, then check how close each forecast came after delivery. The dashboard and model code are open source, and the original forecasts stay public.

**[Explore the live forecasts](https://teralab.no/forecasts/)** · [Track model accuracy](https://teralab.no/forecasts/model-portfolios/#live-results) · [Download the Excel workbook](https://teralab.no/downloads/TeraLab.xlsx)

## What the spread means for a power buyer

For delivery on **8 December 2026** in southwestern Norway (NO2), Anchored Chronos-Bolt forecast **227.13 EUR/MWh** and NBEATSx forecast **283.17 EUR/MWh**. For a buyer budgeting 100 MWh at the daily average price, the two wholesale cost estimates differ by about **EUR 5,600**. You can inspect both forecasts as they were issued. [Open the dated record](https://teralab.no/forecasts/norway/2026-12-08/)

![Individual model forecasts of daily wholesale electricity prices in NO1 through NO5 for 8 December 2026, in EUR/MWh](docs/forecast-example.svg)

## Put the forecasts to work

| Use case | What you can do |
| --- | --- |
| **Analyse a price move** | Put regional price differences in context with NVE reservoir levels, station weather forecasts and eSett imbalance prices. [Market data](https://teralab.no/data/) · [Hourly NO2 study](https://teralab.no/forecasts/no2/#hourly-study) |
| **Plan flexible demand** | In a 365-day NO2 backtest, using the forecast to choose four hours for a 1 MWh daily load saved **2.99 EUR/MWh** in wholesale energy costs compared with choosing the hours from yesterday’s prices. [Replay the backtest](https://teralab.no/research/flexible-demand/) |
| **Compare procurement risk** | Compare routing 1 MWh each day to NO1 or NO2 with an even split. Inspect average savings and losses on the worst days for each model. [3D savings and risk profiles](https://teralab.no/forecasts/model-portfolios/#procurement-risk) |
| **Compare statistical models** | Four statistical price models and a P10 to P90 interval, re-estimated every day for all five areas and scored against the same references. [Research models](https://teralab.no/forecasts/research-models/) · [Model code](research/regional/research_models.py) |
| **Test a purchasing decision** | Compare hedge costs or stress a paper futures position using your bid, ask, depth and allocated capital. [Hedge calculator](https://teralab.no/tools/#company) · [Futures return scenarios](https://teralab.no/tools/#futures-return) |

## How the live leader is chosen

Each evening at 7.15 pm Oslo time, the publisher checks for new forecasts and settlements. Every forecast links to the inputs available at issue. [Daily run log](https://teralab.no/updates/)

<picture>
  <source media="(max-width: 600px)" srcset="dist/assets/regional-forecast-method-narrow.svg">
  <img src="dist/assets/regional-forecast-method.svg" alt="Regional model profiles and shared inputs for LASSO, XGBoost, LightGBM, quantile forest, NBEATSx, Nordic MLP and Anchored Chronos-Bolt.">
</picture>

Once all models have 30 matched delivery days across all five areas, the homepage names the model or models with the lowest mean absolute error since launch. Every matched day and area counts equally. The scorecard also shows how often each model was closer than the previous day’s local price. [Live scorecard](https://teralab.no/forecasts/model-portfolios/#live-results) · [Historical tests of model averages](research/regional/COMBINATIONS.md)

### Historical accuracy

<picture>
  <source media="(max-width: 600px)" srcset="dist/assets/regional-historical-accuracy-narrow.svg">
  <img src="dist/assets/regional-historical-accuracy.svg" alt="Forecast skill against the issue-time benchmark, paired 95% intervals and mean absolute error in EUR/MWh across the five Norwegian price areas.">
</picture>

Over 188 matched days, LASSO had **11.7% lower** mean absolute error than the benchmark available at issue and **44.7% higher** error than the previous-day local price, recovered after delivery. Both comparisons use the same 940 area-days. [Matched forecasts and outcomes](https://teralab.no/data/combination-test-decisions.csv) · [Scoring protocol](research/regional/lab_protocol.json) · [Reproduce the figures](research/regional/research_figures.py)

## Use the data

The public CSV contains one row per model, area and delivery day, with the forecast, issue time, settlement and absolute error. You can read it directly from Excel or Python without an API key. [Download CSV](https://teralab.no/data/individual-price-forecasts.csv) · [Get the JSON scorecard](https://teralab.no/data/individual-price-scorecard.json)

<details>
<summary>Read the latest NO2 forecasts with Python</summary>

```python
import csv
from io import TextIOWrapper
from urllib.request import urlopen

url = "https://teralab.no/data/individual-price-forecasts.csv"
with urlopen(url, timeout=20) as response:
    rows = csv.DictReader(TextIOWrapper(response, encoding="utf-8"))
    forecasts = [row for row in rows if row["area"] == "NO2"]

latest = max(row["delivery"] for row in forecasts)
for row in forecasts:
    if row["delivery"] == latest:
        print(latest, row["model"], row["forecast_EUR_MWh"], "EUR/MWh")
```

</details>

## Run the dashboard locally

```sh
git clone https://github.com/moireza/teralab.git
cd teralab
python3 -m http.server 8000 --directory dist
```

Open [localhost on port 8000](http://localhost:8000/) to explore the bundled release. To reproduce a result or propose a model, start with the [contribution guide](CONTRIBUTING.md) and [model specifications](research/regional/MODEL-LAB.md).

Created by [Mohammad Allahdadi](https://www.linkedin.com/in/moireza/). The original code uses Apache 2.0. Datasets and third-party materials retain their source terms. [License](LICENSE) · [Data attribution](NOTICE.md) · [Cite TeraLab](CITATION.cff)
