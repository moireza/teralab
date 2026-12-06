# TeraLab

Created by **Mohammad Allahdadi, PhD in Finance**. Open electricity price forecasts for all five Norwegian bidding zones, with reservoirs, weather and paper trading tools.

[Open TeraLab](https://teralab.no/)

[Model portfolios](https://teralab.no/forecasts/model-portfolios/) compares a Nordic MLP, a quantile forest and an anchored Chronos-Bolt checkpoint with the regional four-model mean. Each trial publishes a separately timed price forecast and a paper procurement decision across two existing facilities. [Reproduce the historical test and the daily releases](research/regional/MODEL-LAB.md).

## Norwegian price forecasts

The national desk publishes one local daily mean in EUR/MWh for each of NO1 to NO5. Both the four regional models and the separate hourly NO2 experiment record their inputs and estimates before the target auction. The national register and its CSV distinguish open calls from verified outcomes. The English TeraLab workbook includes the five-area register alongside the original trading sheets.

## Run the entire site

Python 3.11 or later builds all HTML using only the standard library. The full released observations and models' test outputs are bundled. Start from the directory containing this file.

```sh
python3 scripts/build_site.py
python3 scripts/package_release.py
python3 -m http.server 8000 --directory dist
```

Open `http://localhost:8000/`. The catalogue, graphs and calculators run without an API key. The optional latest-provider buttons fetch public data when the reader chooses to refresh. All numeric quote and scenario inputs stay in the browser. No orders are sent.

The archive contains the editable source and a ready-to-serve `dist` directory. `package_release.py` recreates the source download, downloadable Git bundle and read-only Git clone endpoint using standard Git. The daily publisher verifies the HTTPS identity of teralab.no before selecting it as the canonical host. Forks can set `OBSERVATORY_URL` before building. The HTML and asset URLs assume the root of a domain.

## Clone the public code

```sh
git clone https://teralab.no/source.git teralab
```

Alternatively, download `norway-power-observatory.bundle` from the catalogue and use `git clone TeraLab.bundle teralab`. The commit uses an `.invalid` address to avoid publishing a personal email address.

## What the release measures

- Native NO2 auctions span 4,357 complete Oslo delivery days. Four price models were trained once on the same 669-day training sample. The historical holdout contains 365 eligible days between 1 December 2025 and 5 December 2026. All 8,760 physical hours are retained.
- A frozen forecast for 7 December 2026 starts the prospective register. Historical simulations and forecasts timestamped at issue have separate archives. Each later outcome keeps the original record intact.
- Temperature, wind and rain have five point forecasts and explicit observation sources. The separate official seven-day MET Norway outlook preserves its issue time. On-demand provider observations never replace the original verification data.
- Reservoir stocks include 1,665 weekly periods for five zones and a separate national series. NVE estimates stored TWh using fill and capacity. Measurement and publication dates, hydrological reference years and grid or metering scope are documented.
- The flexible-load book is a retrospective experiment with one MWh per eligible delivery day. Futures tools use user-supplied, hypothetical executable quotes and contract specifications. Forecast accuracy alone does not measure futures returns.

## Reproduce a calculation

| Module | Entry point or instructions |
| --- | --- |
| Fit four price models and reproduce the holdout | [Price methods and dependencies](research/price/PRICE-RESEARCH.md) |
| Issue future prices or score an existing receipt | [Append-only publisher](research/price/forward_ledger.py) |
| Rebuild the forecast calibration and weather ledger | [Weather research](research/weather/WEATHER.md) |
| Evaluate load scheduling | [Flexible demand methods](research/flex/FLEXIBLE-LOAD.md) |
| Refresh metering, reservoirs and hydrology | [Market data](research/market/MARKET-DATA.md) |
| Test whether reservoir inputs improve LEAR | [Reservoir ablation](research/storage/README.md) |
| Rebuild the NVE midweek inflow score | [Inflow parser and ledger generator](research/hydrology/inflow_nowcasts.py) |
| Retrieve the official power balance and physical flow | [System data](research/system/README.md) |
| Reconstruct historical day-ahead area references | [Settlement data](research/settlement/esett-reference.md) |
| Test a dated private futures quote | [Quote timing and settlement rules](research/futures/market-method.md) |
| Rebuild and verify the English Excel file | [Workbook source](research/workbook/README.md) |

```sh
python3 research/weather/weather_model.py --input-dir research/weather --output-dir /tmp/observatory-weather
python3 research/flex/flex_backtest.py --forecasts dist/data/price-hourly-ledger.csv.gz --physical research/flex/flex-settlement-input.csv.gz --output /tmp/observatory-flex
python3 research/workbook/build_workbook.py --output /tmp/Power-Observatory.xlsx
python3 research/workbook/verify_release.py /tmp/Power-Observatory.xlsx
```

The price replay uses Python 3.12 and the pinned scientific packages in its own method note. Weather, finance and market downloads identify their own review periods. The main website build does not retrain the models.

## Daily publication and prospective evidence

The production dashboard gives priority to the matched forward record and discloses missing targets. Launch a daily run after the afternoon auction with `python3 scripts/update_forecasts.py`. The model writer and run health, archived inputs and failed-source handling are documented in [Daily operations](research/price/OPERATIONS.md). The schedule is set in Oslo time. Native Site publication and an optional GitHub Actions mirror can run the same code. A fresh forecast is issued once. An outcome later links to the original hash.

Five Norwegian areas have a nightly weather register and eSett balancing panel. Temperatures and winds are verified independently at airport stations. Balancing prices and volumes retain their distinct release dates. The probability benchmark and each future issue are downloadable. Market quote tests for futures remain user-supplied unless an eligible source provides public executable prices and depth.

## Code and data rights

Original code is released under the [Apache License 2.0](LICENSE). Third-party research libraries retain upstream licences. Observations, release tables, fonts and photographs retain their own terms. [Attribution and source rights](NOTICE.md) and the site data catalogue identify the sources. [Dataset manifest](dist/data/manifest.json) contains SHA-256 checksums for the public data files. No proprietary market quote feed is included.

## Market workspace

The published dashboard opens on the current price forecast, reservoir filling and imbalance spread. Each reading carries its own observation or delivery date. Search the desks with Command K on macOS or Control K on Windows and Linux. The update log at `/updates/` shows the last run, provider periods and original receipts.

The daily publisher refreshes current market inputs, 5 station outlooks, forecast registers and 5 balancing zones. It checks national and regional hydrology, Elhub metering, auction and settlement series, Statnett operating data, Energinet flows, the Norwegian and Nordic release, monthly SSB and SCB electricity statistics and quarterly SSB retail prices. Last-good snapshots survive provider delays. The dated model research and example workbook preserve their original samples. Run `python -m unittest discover -s scripts -p 'test_*.py'` for collector integrity checks.
