# Norwegian and Nordic public electricity data

This release contains observations for all five Norwegian bidding zones and a separate national series. The snapshot date is 5 December 2026. It combines data with different reporting periods. Dates and units travel with each download.

## Rebuild

Place `build_market.py` and `nve_reports.py` in the same directory. Install Python 3.10 or later with time-zone data and Poppler's `pdftotext`. Run

```sh
python3 build_market.py --as-of 2026-12-05 --out release --cache market-cache-2026-12-05
```

The script reads the official APIs, public files and dated weekly reports. The cache preserves the fetched bytes. Each snapshot date needs a separate cache directory. A later download can include a provider's subsequent revisions. The SHA-256 digests in `market-provenance.json` identify the original API responses and exported files. Every scored NVE forecast row links both the issue report and its verification report.

## Coverage and units

| File | Coverage | Content |
| --- | --- | --- |
| `market.json` | Six Norwegian area records and four countries | Browser data, units in field names, source terms and download catalogue |
| `reservoirs.csv` | 8 Jan 1995 to 29 Nov 2026, 1,665 weeks per area, 9,990 records | NVE fill percentage, change in percentage points, energy estimate in TWh, capacity and seasonal envelope |
| `hydrology-reports.csv` | 2026 weeks 35 to 48, six areas, 84 rows | Water balance, snow, soil and groundwater deviation, precipitation energy, inflow and NVE’s in-week outlook |
| `hydrology-evaluation.csv` | 13 report-to-report comparisons per area, 78 rows | Published inflow outlook, next report’s first estimate, persistence, absolute errors and outcome |
| `energy-daily.csv` and `energy-by-sector.csv` | 7 Nov to 4 Dec 2026, all five zones and national totals | Metered generation by source and demand by customer group, with grid losses and data centres where available, in GWh |
| `metered-exchange.csv` | 23 to 29 Nov 2026, 23 area and national rows | Incoming and outgoing Elhub metered settlement flows with counterparties recorded by Elhub |
| `physical-exchange.csv` | 23 to 29 Nov 2026, six foreign borders | Imports, exports and net exports in GWh, from 672 quarter-hour power measurements per border |
| `norgespris.csv` | 4,280 source records up to 2 Dec 2026 | Registered household and cabin meters and each group's total meter count, by bidding zone |
| `nordic-generation.csv` | Jan 2025 onward, 86 country-months | Eurostat net electricity generation by fuel in GWh for Denmark, Finland, Norway and Sweden. September 2026 is the latest common month |
| `market-provenance.json` | Snapshot run | Public source URLs, dated NVE reports and SHA-256 file digests |

The national report week is 23 to 29 November. NVE published it on 2 December. The most recent metering data, participation data and Nordic data have separate cutoffs.

## Reservoir inventory

NVE calculates filling percentages from the energy content of the reservoirs it measures. Its displayed energy estimate scales the area's percentage to current capacity across all reservoirs in that area. At the end of week 48 the national series showed 62.7828% filled and 87.4376 TWh capacity. Their product is approximately 54.8957 TWh. The separately calculated zone estimates total 55.0983 TWh. Use the published Norway record when describing national supply. Three early NO1 observations exceed 100% on the reference-capacity basis supplied by the API.

The reference envelope compares an ISO week with the corresponding week in 2006–2025. When a year has no week 53, NVE interpolates between week 52 and week 1. The script checks current published medians against the reconstructed reference period before using the published statistics. Historic chart envelopes apply the 2006–2025 reference throughout and are unsuitable for use as historical model inputs before 2026. [NVE API and licensing](https://api.nve.no/doc/magasinstatistikk) · [NVE methods](https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/)

## Hydrology and forecast evaluation

NVE expresses precipitation and usable inflow as potential electrical energy in TWh. A hydrological balance is a deviation from a normal level. A negative value describes an energy shortfall relative to that reference. Each recorded outlook appeared during the week for which NVE was forecasting. The verification compares it with the following report’s initial estimate. Persistence uses the issuing report’s latest observed week. The national mean absolute error was 0.3231 TWh for the outlook and 0.9000 TWh for persistence across 13 comparisons. NVE's outlook produced the smaller error in 12. Each decision date and loss is included. These scores describe agency in-week inflow outlooks. [NVE hydrological data and terms](https://www.nve.no/energi/analyser-og-statistikk/hydrologiske-data-til-kraftsituasjonsrapporten/)

## Generation, demand and exchange

Elhub reports metered kWh. Each area's local day is grouped in Europe/Oslo, with 23 or 25 hourly intervals on clock-change days. One GWh equals 1,000,000 kWh. Demand includes data centres. Elhub publishes grid losses separately. Generation minus end-use demand therefore includes more than net foreign trade. The report-week national totals were 3,506.93 GWh generated, 3,281.75 GWh end-use demand, 200.44 GWh grid losses and 65.17 GWh consumed by data centres. Shares derived from distinct datasets can reflect different coverage or revisions. [Elhub data and terms](https://elhub.no/data-og-innsikt/datakatalog)

Elhub settlement flows cover the counterparties it records. The separate national flow series uses quarter-hour average physical power from Energy-Charts. Positive source values denote imports. For a quarter hour, a source observation of 1 GW contributes 0.25 GWh. Import and export columns sum the positive and negative intervals on each national border and net exports equal exports minus imports. National net exports for the report week were approximately 20.52 GWh. The provider's separately rounded net series gives 20.51875 GWh. [Energy-Charts API and terms](https://api.energy-charts.info/)

Elhub Norgespris uptake counts meters. A count below 100 can appear as zero for confidentiality. When an area count may be suppressed, the aggregate registered count and percentage are blank. The visible subtotal is separately available as a lower bound. [Elhub Norgespris dataset](https://elhub.no/data-og-innsikt/datakatalog)

Eurostat reports net electricity generation in GWh. Renewables include hydro, wind and solar, so these fields overlap. The group named “nuclear and other” follows Eurostat category N9000. Iceland supplied no values for this monthly extract. Statnett's national 2025 summary reports 161.9 TWh generated, 139.2 TWh consumed, a 22.7 TWh production surplus and 22.9 TWh net exports measured at the borders. [Eurostat generation](https://ec.europa.eu/eurostat/databrowser/view/nrg_cb_pem/default/table?lang=en) · [Statnett annual review, page 7](https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/planer-og-analyser/kraftmarkedsaret/kraftsmarkedsaret-2025_rev.pdf#page=7)

## Attribution and reuse

NVE reservoir and hydrological indicators carry the [Norwegian Licence for Open Government Data](https://data.norge.no/nlod/). Attribute NVE. Elhub metering and public data use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribute Elhub AS. Physical flows use the CC BY 4.0 terms returned by Energy-Charts. Attribute energy-charts.info, Fraunhofer ISE. Attribute Eurostat when using its [table nrg_cb_pem and reuse terms](https://ec.europa.eu/eurostat/help/copyright-notice). Statnett annual figures are attributed individually. Links to transmission capacity, outages and settlement services identify their own providers and terms.
