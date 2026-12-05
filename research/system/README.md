# Norwegian power system observations

The national statistical series covers October 2025 through October 2026. The dated operating sample covers 4 December 2026. All times in the observations are measurement times. Statistical release times are stored separately.

| File | Data and unit |
|---|---|
| `system.json` | National balance, generation mix, selected annual international links, household and business retail prices, bilateral Swedish flows and source notices |
| `system.csv` | Thirteen calendar-month energy balances in MWh, including generation, imports, exports, pumping, losses, net end use and use in households |
| `system-sweden.csv` | Nine preliminary monthly observations of trade with Sweden in GWh, January through September 2026 |
| `system-corridors.csv` | Three selected gross country-level exports reported by Statnett for 2025, in TWh |
| `system-retail.csv` | Norwegian household bill components and business electricity prices for Q3 2026 in øre/kWh |
| `system-skagerrak.csv` | 2,016 five-minute operational readings of physical exchange from NO2 to DK1 in MW, 28 November through 4 December 2026 |
| `system-skagerrak.json` | Coverage, sign, source query and derived weekly summary for the five-minute records |
| `system-statnett-day.json` and `system-statnett-day.csv` | Three cited facts from the direct Statnett daily data on 4 December 2026, in MWh |

## Reproduce

The scripts require Python 3.9 or newer with the IANA time-zone database. They use the Python standard library.

```sh
python build_system.py
python build_system.py --verify-ssb
python fetch_interconnector.py
python fetch_statnett_day.py
```

The first command reconstructs the pinned statistical releases offline. The second fetches Statistics Norway's JSON-stat2 dataset and compares every monthly input to the original release. The comparison flags subsequent revisions without replacing the historical snapshot. The last two commands download the same historical intervals from the system operators. The exchange script also accepts an inclusive `--start` and exclusive `--end` in Danish local dates.

## Measurement and attribution

* Statistics Norway publishes table 14091 under [CC BY 4.0](https://www.ssb.no/en/api). International trade comes from Statnett's monthly reporting. Production and end use are based on Elhub metering information and SSB's Svalbard survey. Monthly production plus imports less exports gives gross domestic consumption. Subtracting pumping, grid losses and statistical difference gives net end use. See [Electricity and methods](https://www.ssb.no/en/energi-og-industri/energi/statistikk/elektrisitet/) and [table 14091](https://www.ssb.no/en/statbank/table/14091/).
* Statistics Norway's [electricity prices](https://www.ssb.no/en/energi-og-industri/energi/statistikk/elektrisitetspriser) cover national quarterly averages. The household support field combines the ordinary support scheme and Norway Price. The three business energy series exclude grid rent and taxes. For the domestic bill, 117.0 energy plus 40.3 grid plus 44.3 tax less 78.2 support equals 123.4 øre/kWh.
* Source: Statistics Sweden. The [monthly bilateral table](https://www.scb.se/en/finding-statistics/statistics-by-subject-area/energy/energy-supply-and-use/monthly-electricity-statistics-including-switches-of-electricity-supplier/pong/tables-and-graphs/import-and-export-of-electricity-2026/) uses Sweden as the reporting country. The values are the original published figures. Direction labels here use Norway's perspective. Sweden's imports from Norway are exports from Norway. Separate rounding makes January's published net transfer 233 GWh while the displayed gross figures differ by 234 GWh. [Statistics Sweden's terms](https://www.scb.se/about-website?menu=open) specify CC BY 4.0 for its statistics.
* Source: Energinet (www.energidataservice.dk). The [five-minute exchange series](https://www.energidataservice.dk/tso-electricity/ElectricityProdex5MinRealtime) is based on upscaled operational power readings. The [column definition](https://api.energidataservice.dk/meta/Dataset/ElectricityProdex5MinRealtime) specifies positive exchange as imports to Denmark. Dividing the sum of five-minute MW readings by 12 estimates energy in MWh. [Energinet's CC BY 4.0 terms](https://www.energidataservice.dk/terms-and-conditions) allow commercial copying and adaptation with attribution and a description of changes.
* Statnett's [operating data](https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/) can include metering and estimation errors. For 4 December, its direct API reported 571,077 MWh generation, 441,729 MWh consumption and 24,916.97 MWh net exports to Denmark. The 288 corresponding Energinet readings integrate to 24,919.375 MWh. Their 2.405 MWh difference is 0.00965% of the Statnett figure. The sources measure the same direction and full local calendar day using different aggregation.
* The [Statnett annual report, page 11](https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/planer-og-analyser/kraftmarkedsaret/kraftsmarkedsaret-2025_rev.pdf#page=11) reports transmission-grid interchanges for 2025. Regional network interchanges lie outside its coverage. Its [API index](https://driftsdata.statnett.no/restapi/) and source pages do not state a blanket redistribution license for the raw feed and report. The files cite a handful of operating and annual facts. They reproduce no images, report pages or bulk Statnett feed.
