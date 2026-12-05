# Settlement-implied day-ahead references

For each of Norway’s five bidding zones, subtract eSett’s published imbalance-to-day-ahead price difference from its imbalance sales price. Both fields use EUR/MWh and come from the same quarter-hour settlement record. The source columns and result are included in the CSV. This historical calculation can be revised with the settlement data. It has no auction publication timestamp and represents no execution.

## Sources and units

eSett Oy operates Nordic imbalance settlement on behalf of Energinet, Fingrid, Statnett and Svenska kraftnät. Its Open Data home page identifies CC Zero as the licence for all portal data and its terms cover the public API. The Imbalance Prices view labels the second input “Imbalance and Day-ahead Price Difference”. The [public API specification](https://api.opendata.esett.com/openapi?format=json) identifies the EXP14 price fields and the UTC timestamp. [eSett Open Data](https://opendata.esett.com/) · [Public API terms](https://opendata.esett.com/terms) · [Imbalance Prices](https://opendata.esett.com/prices_single)

The observation time is the start of delivery in UTC. Daily averages weight every elapsed quarter equally and use Europe/Oslo civil dates, including changes in daylight-saving time. Wholesale prices exclude VAT, retail charges, grid tariffs, support and currency conversion.

## Checks

The 27 November to 4 December 2026 snapshot has eight complete local delivery dates, 768 quarters and 3,840 area observations. Every NO2 quarter was independently checked against Energinet’s directly published day-ahead series. The maximum absolute difference was 0.000029 EUR/MWh. On 4 December all 120 hourly means in the five zones also matched the separately published hourly series from Hva koster strømmen within 0.005 EUR/MWh. Its prices are used for the independent audit only. [Energinet Day-Ahead Prices](https://www.energidataservice.dk/tso-electricity/DayAheadPrices) · [Energinet CC BY 4.0](https://energidataservice.dk/terms-and-conditions) · [Hva koster strømmen](https://www.hvakosterstrommen.no/strompris-api)

## Reproduce the snapshot

```sh
python3 esett_reference.py --start 2026-11-27 --stop 2026-12-05 --out .
```

The end date is exclusive. The script validates full quarter-hour coverage and rejects a missing settlement field. The JSON contains an array of UTC timestamps, matching arrays under the five area names, and daily means. Energinet’s quarter-hour series used for verification starts with deliveries on 1 October 2025.
