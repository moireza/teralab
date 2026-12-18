# Attribution

TeraLab, originally Norway Power Observatory, was created by Mohammad Allahdadi. The project code and original modelling and website implementation are distributed under Apache 2.0. Other rights are listed below.

| Material | Provider | Terms or primary reference |
| --- | --- | --- |
| TeraLab price forecasts, model scores and procurement results | TeraLab | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Norwegian reservoir statistics, shapes and hydrological data | NVE | [Reservoir API and NLOD](https://api.nve.no/doc/magasinstatistikk) and [hydrology](https://www.nve.no/energi/analyser-og-statistikk/hydrologiske-data-til-kraftsituasjonsrapporten/) |
| Regional metering, grid losses and Norgespris | Elhub | [Data catalogue, CC BY 4.0](https://elhub.no/data-og-innsikt/datakatalog) |
| Native NO2 spot prices | Bundesnetzagentur / SMARD.de via Fraunhofer ISE Energy-Charts, or directly from SMARD.de when it is unavailable | [CC BY 4.0](https://www.smard.de/en/datennutzung) |
| Cross-border physical flows | The sources listed by Fraunhofer ISE Energy-Charts | Dataset attribution in `dist/data/market.json` and `dist/data/market-provenance.json` |
| Norwegian imbalance settlement prices, volumes, and historical area-price references | eSett | [CC0](https://opendata.esett.com/terms) |
| Regional model portfolios and probability bounds | TeraLab, using scikit-learn, Zillow quantile-forest and Amazon Chronos-Bolt Tiny | TeraLab's MLP is an independent adaptation of the published Nordic benchmark. scikit-learn is BSD-3-Clause. Zillow's implementation and Amazon's pinned checkpoint are Apache 2.0. The model cache is downloaded separately. [Evidence, code and weights](research/regional/MODEL-LAB.md) |
| ECMWF AIFS Single point predictions | ECMWF, via Open-Meteo | [ECMWF open data](https://www.ecmwf.int/en/forecasts/datasets/open-data) and [ECMWF forecast API](https://open-meteo.com/en/docs/ecmwf-api) |
| Dated MET Norway official weather outlook | Norwegian Meteorological Institute | [MET Norway data licensing](https://api.met.no/doc/License) |
| MET Nordic and DWD ICON-EU fixed-lead archives | MET Norway, DWD, Open-Meteo | [Historical runs](https://open-meteo.com/en/docs/previous-runs-api), [CC BY 4.0 data and API access conditions](https://open-meteo.com/en/terms) |
| Airport observations | Meteostat, national observing services, NOAA and DWD | [Meteostat attribution](https://meteostat.net/docs/license) |
| Copernicus ERA5 hourly precipitation reference | Copernicus Climate Change Service, ECMWF, via Open-Meteo | [Copernicus dataset](https://doi.org/10.24381/cds.adbb2d47). Some values derive from processing by the project. Neither the European Commission nor ECMWF is responsible for any use made of the data. |
| Monthly power and retail statistics | Statistics Norway, Statistics Sweden, Eurostat | Source-specific links and CC BY or EU reuse conditions appear in `dist/data/system.json` and `dist/data/market.json` |
| Selected published operational and annual figures | Statnett | [Operating data and official downloads](https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/). Individual facts are cited. No blanket licence is asserted for its raw feeds or artwork. |
| Five-minute Norway to Denmark observations | Energinet | [CC BY 4.0](https://www.energidataservice.dk/terms-and-conditions) |
| Homepage photograph of Ringedalsvatnet | Robin Stumm | [Original photograph](https://commons.wikimedia.org/wiki/File:Ringedalsvatnet_(165533481).jpeg), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Resized and encoded as WebP, cropped for display. |
| Photograph of Blåsjø, Rogaland | Reinhardheydt | [Original photograph and public-domain release](https://commons.wikimedia.org/wiki/File:Bl%C3%A5sj%C3%B8.JPG) |
| Geist, Barlow, Barlow Condensed, IBM Plex Mono | Their respective authors | SIL Open Font License. Texts are included in `dist/assets` |

The arithmetic and forecasts are the project's own derivatives. The data providers have not endorsed the models. The visual layout draws on [Inngest’s public website reference](https://github.com/inngest/website). Its source code, text, proprietary typefaces and brand assets were not copied into this project.
