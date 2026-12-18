# Power Observatory workbook

Created by Mohammad Allahdadi. This English workbook combines observed Norwegian reservoir data, a historical NO2 price forecast test, a dated forward forecast and a weekly futures simulator. Open `Power-Observatory.xlsx` in Excel or LibreOffice Calc. Yellow cells on the scenario sheets accept inputs.

## Rebuild and verify

Python 3.9 or later is the only dependency. Run these commands in this directory with no network connection.

```sh
python3 build_workbook.py --output Power-Observatory.xlsx
python3 verify_release.py Power-Observatory.xlsx
```

`workbook-tables.zip` contains one UTF-8 TSV for each worksheet. Each row identifies a cell, its type, its last calculated value, its Excel formula and its layout style. The `layout` directory contains the Open XML theme, styles, formulas for controls, workbook metadata, source hyperlinks and empty worksheet row layouts. The `sheets.json` manifest maps sheets to their files. All formulas and source data can be inspected without Excel.

To edit the source, unpack `workbook-tables.zip`, modify the relevant TSV with a tab-aware editor, and run `python3 build_workbook.py --source path/to/extracted-directory --output Power-Observatory.xlsx`. Open and save the edited workbook in Excel or LibreOffice to update stored formula results. The builder writes the supplied cached results. Formula recalculation happens in the spreadsheet application. The checker validates the original release snapshot.

The verifier recalculates the scorecard from all daily forecasts, checks its win and loss counts, and checks that the storage summary agrees with the historical sheet. To compare all 365 delivery days and all 9,990 area-week observations to independent files, pass `--price-json path/to/price.json --nve-json path/to/HentOffentligData.json` to the verifier. Later revisions to the upstream archive can change values.

## How to use the seven sheets

| Sheet | Purpose |
| --- | --- |
| Futures | Enter a decision timestamp, forecast, two bid and ask snapshots, available volume and costs. The simulator tests a full-volume limit order at the next quote within the stated wait. A recorded settlement calculates simulated net P&L. |
| Forecasts | Replace the illustrative inputs with seven same-vintage daily projections. Weekly value weights the delivery hours, including both Norwegian daylight-saving transitions. |
| Journal | Track up to 50 simulated positions by forecast ID. Closed cash P&L incorporates the full round-trip cost. A position remains open until it has an exit time and price. |
| Reservoirs | Compare fill, estimated stored energy, capacity, weekly change and seasonal median for Norway and each of its five bidding zones. Historical medians use the current 2006–2025 reference period. |
| Storage history | Inspect 1,665 NVE observations per area from 8 January 1995 through 29 November 2026. Each row shows fill, estimated stored TWh and reference capacity TWh for all six areas. NVE scales each week's fill by current capacity. It estimates the country total independently of the area estimates. |
| Price backtest | Compare LEAR, XGBoost, LightGBM, NBEATSx, an equal-weight ensemble and two benchmarks. The 365 matched NO2 delivery dates cover 1 December 2025 through 5 December 2026. Five dates lacked the required inputs. A separate 7 December forecast and its interval were recorded before the day-ahead auction. |
| Price ledger | Inspect each actual NO2 wholesale daily mean, each matched forecast, its absolute error and its advantage over the same weekday one week earlier, all in EUR/MWh. |

The price experiment chose its settings on the validation period before the test window, when the test period was already public, re-estimated the four models before each delivery day on up to 728 earlier days and used price lags and archived fixed-lead weather forecasts. The reservoir series is displayed independently and was not used to fit these four models. Historical price skill is measured against auction outcomes. The futures and portfolio examples use illustrative quotes and simulate execution.

## Check the simulated fill in Excel

Start with the supplied values in `Futures`. The next executable ask is 48.30 EUR/MWh for a 1 MW order over 168 hours. Entering a settlement of 50 in `C30` gives `(50.00 - 48.30 - 0.40) × 168 = 218.40 EUR` in `F30`. A settlement of zero gives a loss of 8,181.60 EUR. A settlement of negative 5 gives a loss of 9,021.60 EUR. Reducing the next available ask size in `C29` to zero gives an unfilled order and zero volume. In `Forecasts`, changing the delivery Monday in `C6` to 23 March 2026 or 19 October 2026 produces 167 or 169 delivery hours respectively.

## Attribution and reuse

The project licence covers original formulas, workbook design and builder code. Upstream data have their own terms.

- Reservoir observations and seasonal medians come from the Norwegian Water Resources and Energy Directorate (NVE). The data are subject to the Norwegian Licence for Open Government Data. [NVE API and licence](https://api.nve.no/doc/magasinstatistikk) · [Calculation methodology](https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/)
- Day-ahead prices come from Bundesnetzagentur | SMARD.de via Fraunhofer ISE Energy-Charts under CC BY 4.0. Observations were aggregated to delivery-day means and compared with forecasts. [Energy-Charts API](https://api.energy-charts.info/) · [SMARD terms](https://www.smard.de/en/datennutzung)
- Weather covariates come from DWD ICON-EU via Open-Meteo under CC BY 4.0. The price models use 72-hour fixed-lead temperature, wind and precipitation estimates in two locations. [Weather archive](https://open-meteo.com/en/docs/previous-runs-api) · [Open-Meteo terms](https://open-meteo.com/en/terms)
