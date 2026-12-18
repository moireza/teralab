# Does delayed NO2 reservoir information improve the day-ahead price forecast?

Research and implementation by Mohammad Allahdadi’s Kraftobservatoriet project. Updated 18 December 2026.

Adding NO2 reservoir fill and its one-week and four-week changes moved mean absolute error from 11.491 to 11.532 EUR/MWh across 365 delivery days. That is an increase of 0.040 EUR/MWh, or 0.35%. The reservoir model had lower absolute error on 181 days and higher error on 184. The 95% interval for the average reduction ranged from −0.158 to +0.040 EUR/MWh, so the results are consistent with a small gain or a small loss.

| Matched test measure | Price, calendar and weather | Same LEAR plus reservoir data |
| --- | ---: | ---: |
| Mean absolute error in EUR/MWh | 11.491 | 11.532 |
| Root mean squared error in EUR/MWh | 16.770 | 16.770 |
| Median absolute error in EUR/MWh | 8.144 | 8.338 |
| Mean forecast minus observed price in EUR/MWh | −3.338 | −3.237 |

## The information available each morning

The target is the duration-weighted mean of cleared NO2 day-ahead prices for one delivery day in Europe/Oslo, before VAT. Each simulated forecast origin is 10.00 in Oslo on the previous day. The previous day's own auction curve was already cleared. Target-day weather consists of 72-hour fixed-lead ICON-EU forecasts for temperature, wind speed and precipitation at Kristiansand and Tonstad. Both models use identical price curves, calendars and weather inputs. The hourly dataset and the feature code are included. [Nord Pool day-ahead timetable](https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/) · [Open-Meteo archive](https://open-meteo.com/en/docs/previous-runs-api)

NVE measures storage at the end of Sunday or at a recent valid reading. The normal publication time is Wednesday at 13.00 Oslo time, with exceptions for holidays and technical delays. For each Sunday, the code reads the release planned in the *preceding* weekly report's next-publication field. It permits an observation only after both that scheduled release and the end of two full calendar weeks following the Sunday close. In the holdout, observations were between 15 and 21 calendar dates old at the forecast origin. For example, the reading for Sunday 14 June 2026 first qualified on Monday 29 June at midnight and could be used at 10.00 that day for delivery on 30 June. The schedule documents anticipated release. The source archive can contain later corrections, and exact first-publication snapshots of every observation were unavailable. [NVE publication handbook, section 3.1](https://webfileservice.nve.no/API/PublishedFiles/Download/64edbe40-b965-4c90-a114-88162ffff454/201903383/3435075) · [NVE reservoir documentation](https://api.nve.no/doc/magasinstatistikk)

The three additional variables are the latest eligible level as a percentage of capacity, that level minus the level seven calendar days earlier and that level minus the level 28 calendar days earlier. The two differences are in percentage points. All three are constant through the target delivery day. The procedure excludes NVE's retrospective seasonal reference medians and derives each change directly from past eligible reservoir levels.

## Estimation and evaluation

Both specifications are the LEAR of the NO2 price models: 24 separate hourly LASSO regressions on the area hyperbolic sine of prices scaled by the median and the median absolute deviation of the calibration window, with the penalty chosen by AIC at every fit, training-only standardization and identical weighting for daylight-saving changes. Before each delivery day from 1 December 2025 to 5 December 2026 both are re-estimated on up to 728 earlier days, starting with the 669 complete delivery days from 1 February 2024 through 30 November 2025. The observed prior daily curve rolls forward. The five delivery dates from 7 to 11 April 2026 had insufficient archived weather coverage and were excluded for both models. The 365 forecasts cover 8,760 delivered hours. The with-storage comparison lost zero additional dates.

For each delivery day, the paired improvement equals the absolute error from the baseline minus the absolute error from the reservoir forecast. The percentage improvement is the mean paired improvement divided by the baseline mean absolute error. To account for serial dependence, 4,000 bootstrap resamples use contiguous blocks of seven observed dates, a fixed seed of 171 and the 2.5th and 97.5th percentiles. Blocks never cross the April weather gap. Model selection for this follow-up used the earlier four-model scorecard to choose LEAR. The held-out dates were excluded from fitting, but they have already informed that choice. This is exploratory evidence. Transfer to a new period, another bidding area, or traded returns requires a separate test.

The largest daily error reduction came on 1 June 2026. Against an observed 121.563 EUR/MWh, adding storage raised the forecast from 111.121 to 115.623 and reduced absolute error by 4.502 EUR/MWh. On 28 October, the largest loss, storage lowered the forecast from 153.679 to 148.159 against an observed 165.339 and increased absolute error by 5.520 EUR/MWh. The daily CSV includes the same inputs and both forecasts for every scored date.

## Reproduce the comparison

Use Python 3.12 on an x86-64 CPU. The training code uses a two-thread limit. The archive contains the exact hourly price and weather input, the NO2 reservoir input, the code shared with the original model experiment, the paired daily results and the machine-readable summary. Computation from those snapshots works offline once the dependencies are installed.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-price.txt
python run_reservoir_ablation.py --output replay --jobs 4
```

To regenerate the compact reservoir input from NVE, run the following command. The program can also read an official frozen JSON download with `--source-json` or check the levels against the site's full multi-area CSV with `--reservoir-csv`. An upstream revision may change the result of a later fetch.

```sh
python prepare_reservoir_input.py --out refreshed-reservoir.csv
```

The delivery input can be refreshed with `python prepare_price_data.py --cache cache --out refreshed-delivery.csv.gz`. The documented SHA-256 digests in the JSON identify the exact two input files used in the archived experiment. The public Open-Meteo service has non-commercial access terms. Its commercial service and a self-hosted API are alternatives for commercial automation. An authorized alternative URL can be passed with `--weather-base`.

## Attribution and reuse

The implementation uses the Apache 2.0 licence in `LICENSE`. Reservoir data are supplied by the Norwegian Water Resources and Energy Directorate, NVE, under the Norwegian Licence for Open Government Data. The compact input filters its NO2 records, converts the levels to percentages and pairs each record with the schedule from the preceding report. [NVE data and licensing](https://api.nve.no/doc/magasinstatistikk) · [Norwegian Licence for Open Government Data](https://data.norge.no/nlod/)

NO2 day-ahead prices are credited to Bundesnetzagentur and SMARD.de via the Fraunhofer ISE Energy-Charts API under CC BY 4.0 as declared by the downloaded responses. Hourly entries include duration-weighted aggregates of quarter-hourly prices. Weather forecasts are credited to Deutscher Wetterdienst and Open-Meteo under CC BY 4.0. The data were aggregated to the local delivery clock for modelling. [SMARD reuse](https://www.smard.de/en/datennutzung) · [Energy-Charts API](https://api.energy-charts.info/) · [Open-Meteo terms](https://open-meteo.com/en/terms) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
