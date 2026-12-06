# Contributing to TeraLab

For a data correction, include the bidding zone, delivery date, unit and source. For a forecast discrepancy, include the original issue URL and the value you expected. Use a public example that another contributor can reproduce.

## Build and check a change

Use Python 3.12 and Git. These commands run against the bundled data without a network connection.

```sh
python3 scripts/build_site.py
python3 scripts/package_release.py
python3 scripts/verify_site.py
python3 -m unittest discover -s scripts -p 'test_*.py'
```

Open the site locally with `python3 -m http.server 8000 --directory dist`. Page templates live in `scripts/`, model code and methods in `research/`, and public forecast receipts in `dist/data/`. Submit edits to the source templates or model code. The publisher builds the release archives.

## Propose a model

Specify the target, horizon, units and information available at decision time. Compare with the previous-day price on identical delivery days. Document the training and holdout windows, missing inputs and runtime. Add a new model version or a dated correction when specifications change. Preserve issued values and their recorded timestamps. [Price methods](research/regional/README.md) · [Operating instructions](research/price/OPERATIONS.md)

## Published data

The scheduled TeraLab publisher issues the official forecasts at [teralab.no](https://teralab.no/updates/). The GitHub mirror workflow tracks releases on the `published` branch. It also advances `main` when that preserves every existing commit. Community work can continue on `main` if the branches diverge. Independent installations can opt into their own scheduled publisher by setting the repository variable `ENABLE_FORECAST_PUBLISHER` to `true`.

Use the [source and data notices](NOTICE.md) when adding or redistributing inputs. Keep API credentials and personal contact information out of issues, fixtures and patches.
