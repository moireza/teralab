# SPDX-License-Identifier: Apache-2.0
"""Render the English professional product directory and public model review."""

from dataclasses import dataclass
from individual_forecasts import LIVE_RESULTS

from ui import button, card, day, disclosure, e, full, head, href, linkrow, major, pairs, read, snum, table


GITHUB = "https://github.com/"
ECMWF_OPEN = "https://www.ecmwf.int/en/forecasts/datasets/open-data"
ECMWF_AIFS = "https://huggingface.co/ecmwf/aifs-single-2.0"
GOOGLE_WEATHER = "https://developers.google.com/weathernext/guides/osmodel"
ENTSO_TERMS = "https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions"
ESETT = "https://opendata.esett.com/terms"
SMHI = "https://www.smhi.se/en/services/energy/smhi-hydro-gwh-provides-inflow-forecasts-for-europe"


@dataclass(frozen=True)
class Project:
    name: str
    repo: str
    revision: str
    group: str
    license_name: str
    status: str
    role: str
    code: str
    weights: str
    inputs: str
    links: tuple

    @property
    def tree(self):
        return GITHUB + self.repo + "/tree/" + self.revision


PROJECTS = (
    Project("epftoolbox · LEAR and DNN", "jeslago/epftoolbox",
            "47d6e0629f65ebd19d3c12cb5689dbad0c2ea078", "price", "Conflicting notices", "Method reference",
            "A day-ahead power benchmark. TeraLab fits an independent hourly NO2 LASSO. The new Nordic MLP tests a separate daily neural adaptation across all five areas.",
            "The reviewed LICENSE file contains Apache 2.0. The README describes AGPL 3.0. TeraLab cites the method and implements the regression with scikit-learn.",
            "The NO2 regression coefficients are fitted from the published training period.",
            "The upstream examples relate to their own benchmark markets. Our evaluation uses the Norwegian inputs in the price research download.",
            (("Benchmark and paper", "https://doi.org/10.1016/j.apenergy.2021.116983"),
             ("LICENSE file", GITHUB + "jeslago/epftoolbox/blob/47d6e0629f65ebd19d3c12cb5689dbad0c2ea078/LICENSE"),
             ("README licensing text", GITHUB + "jeslago/epftoolbox/blob/47d6e0629f65ebd19d3c12cb5689dbad0c2ea078/README.md"))),
    Project("Chronos-Bolt Tiny", "amazon-science/chronos-forecasting", "fcd09fe8b6bf57643bde7847bf42a6719b7ee205",
            "price", "Apache 2.0", "Live in all five areas",
            "The frozen model issues regional median and interval forecasts. Both bounds receive the public NO2 anchor adjustment.",
            "Amazon Chronos Forecasting 1.5.3.", "The 9M checkpoint is pinned and verified by SHA-256.",
            "Each local price window contains 28 observations ending 21 days before delivery.",
            (("Official weights", "https://huggingface.co/amazon/chronos-bolt-tiny"), ("Live comparison",LIVE_RESULTS))),
    Project("Quantile forest", "zillow/quantile-forest", "f305d8b94e9dcf14498eaf3ccb09500f226c00f0",
            "price", "Apache 2.0", "Live in all five areas",
            "Five conditional forests forecast median prices and an 80% price interval. The scorecard measures coverage, width and quantile loss.",
            "Zillow quantile-forest 1.4.1.", "TeraLab fits one forest per price area using the frozen training set.",
            "Regional settlement history, cleared NO2 prices and calendar features.",
            (("Electricity forecasting study", "https://arxiv.org/abs/2311.07289"), ("Live comparison",LIVE_RESULTS))),
    Project("XGBoost", "dmlc/xgboost", "99f7e9c93c56dbb62614912e561afcf8166be489",
            "price", "Apache 2.0", "Live in all five areas",
            "Separate regressors forecast daily prices in each area. The hourly NO2 study pools delivery hours.",
            "Apache 2.0.", "The project fits its own regressor. Reproduction needs the archived features and training configuration.",
            "The historical auction curves and weather forecasts retain their source terms.",
            (("Library documentation", "https://xgboost.readthedocs.io/"), ("NO2 scores", "/models/"))),
    Project("LightGBM", "lightgbm-org/LightGBM", "11f15cac26d2a03fe6730626f704bb25309437e0",
            "price", "MIT", "Live in all five areas",
            "A boosted-tree model is fitted separately in each area. The hourly NO2 study tests the same library on its own inputs.",
            "MIT.", "Fitted locally on the NO2 training window.", "The price-model package supplies the same inputs used for XGBoost.",
            (("Project documentation", "https://lightgbm.readthedocs.io/"), ("Model output", "/data/price.json"))),
    Project("NeuralForecast · NBEATSx", "Nixtla/neuralforecast", "c1deefdeda12b23aafe2b92c47156f75c8278ac5",
            "price", "Apache 2.0", "Live in all five areas",
            "One network learns from daily prices across all five areas. The hourly NO2 study uses seven days of price history and weather inputs.",
            "Apache 2.0.", "The price runner trains NBEATSx locally using the upstream package.",
            "Only weather available at the forecast cutoff belongs in the explanatory inputs.",
            (("NBEATSx reference", "https://nixtlaverse.nixtla.io/neuralforecast/models.nbeatsx.html"),
             ("Hourly forecast ledger", "/data/price-hourly-ledger.csv.gz"))),
    Project("PyPSA", "PyPSA/PyPSA", "7cd33f332d32f19f29c561ca02e8a0797a464602",
            "power", "MIT", "Scenario candidate",
            "A zonal dispatch experiment could ask how assumed transfer capacity and reservoir opportunity costs affect the NO2–NO1 price spread.",
            "MIT for the software.", "The dispatch optimisation takes costs and constraints as inputs.",
            "Choose dated network inputs, import limits and hydrology with their own reuse terms. A public zonal approximation needs calibration before its prices can be interpreted.",
            (("Documentation and examples", "https://docs.pypsa.org/latest/"), ("Norwegian system observations", "/market/system/"))),
    Project("entsoe-py", "fboerman/entsoe-py", "2de114ce6dba908dcf7e02179278371514ffcd9b",
            "power", "MIT", "Data connector candidate",
            "The Python client can request executed balancing volumes, imbalance prices and outages. Each field needs a release timestamp for a decision-time Norwegian test.",
            "MIT for the client.", "The client retrieves data and has no forecasting weights.",
            "Transparency Platform API access needs a security token. ENTSO-E lists the data eligible for CC BY 4.0 reuse. The product and territory determine the applicable terms.",
            (("Platform reuse list", ENTSO_TERMS), ("Nordic settlement rules", "https://www.esett.com/handbook/"))),
    Project("FlexMeasures", "FlexMeasures/flexmeasures", "ab9b90197517c13496b062af7e6951fa2bc32d28",
            "power", "Apache 2.0", "Scheduling candidate",
            "A buyer could test a plant or battery with availability windows, power limits and a required energy balance. The published four-hour load study provides a reproducible starting comparison.",
            "Apache 2.0.", "Asset scheduling needs constraints and price inputs. A separate prediction model can supply the price curve.",
            "An industrial trial would also need real operating limits, tariff details and permission to use site measurements.",
            (("Product and documentation", "https://flexmeasures.io/"), ("Published scheduling study", "/research/flexible-demand/"))),
    Project("ECMWF Anemoi · AIFS Single 2.0", "ecmwf/anemoi-inference", "b79d55aff7c58d5c2e0f4e01e64e470538c2a23a",
            "weather", "Apache 2.0", "Public weather challenger",
            "Use a dated global forecast as a challenger to the local weather inputs at Kristiansand and Tonstad. Test fixed lead times before refitting a power-price model.",
            "Anemoi inference software and the demonstration notebook use Apache 2.0.",
            "ECMWF publishes the AIFS Single 2.0 inference checkpoint under CC BY 4.0.",
            "The open IFS/AIFS real-time subset uses CC BY 4.0 with attribution and ECMWF terms. The v2 model card says prototype IFS fine-tuning data are unavailable to users. Public inference and a full training replication have different requirements.",
            (("Checkpoint and inference notebook", ECMWF_AIFS), ("ECMWF forecast data terms", ECMWF_OPEN))),
    Project("Google DeepMind WeatherNext 2", "google-deepmind/weathernext", "f2f2c5117d2f864e2d5e7c2f9f220db5e1049dd3",
            "weather", "Apache 2.0", "Public weather challenger",
            "The global ensemble makes it possible to test the frequency of high-wind or cold outcomes. A useful local challenge is whether its ensemble probabilities improve on Norwegian station climatology at identical leads.",
            "Google licenses the self-hosted code and notebooks under Apache 2.0.",
            "Google lists the other released WeatherNext 2 materials, including the downloadable pretrained weights, under CC BY 4.0.",
            "ERA5 and operational initial conditions have source-specific terms. The commercial API and published operational feeds are separate products.",
            (("Google model and weight guide", GOOGLE_WEATHER), ("Repository licensing and inputs", GITHUB + "google-deepmind/weathernext#license"))),
)


def _project_detail(project):
    specs = pairs([("Code", project.code), ("Weights or parameters", project.weights),
                   ("Data and access", project.inputs)])
    return ('<article class="card"><h3>' + e(project.name) + '</h3><p class="hint">' + e(project.status) +
            '</p><p>' + e(project.role) + '</p>' + disclosure("Source and implementation",
                specs + linkrow([("Source revision " + project.revision[:8], project.tree), *project.links])) + '</article>')


def open_models_page():
    groups = (("price", "Price forecasting"), ("power", "Grids, balancing and flexible demand"),
              ("weather", "Global weather models"))
    body = [head("The open model stack.",
                 "See which price and weather models run here, which have been tested and which are still being considered."),
            '<nav class="toolnav" aria-label="Technology groups">' +
            ''.join(href(title, "#" + key, "pill") for key, title in groups) + '</nav>',
            table(["Project", "Status in TeraLab", "Software terms"],
                  [[href(p.name, p.tree, "textlink", True), e(p.status), e(p.license_name)] for p in PROJECTS], safe=True)]
    for key, title in groups:
        body.append(f'<section id="{key}">' + major(title) +
                    '<div class="resource-grid">' + ''.join(_project_detail(p) for p in PROJECTS if p.group == key) + '</div></section>')
    body += [major("Reproduce the Norwegian price test",
                   "The source package records the models, feature preparation, verification periods and benchmarks. The revision links above document the repository review. The training configuration belongs to the price release."),
             '<div class="actions">' + button("Download price research", "/downloads/price-research.zip", "solid") +
             button("Download challenger research", "/downloads/challenger-research.zip", "outline") +
             button("Hourly NO2 backtest", "/models/", "outline") + button("Compare live models", LIVE_RESULTS, "outline") + '</div>']
    full("/research/open-models/", "Open-source models for Norwegian power research",
         "Compare open projects for power prices, balancing, grid optimisation and weather with their code, weights and data terms.",
         '<div class="wrap content">' + ''.join(body) + '</div>', "Models")


def _product(status, title, purpose, evidence, links):
    primary, *other = links
    return ('<article class="card product-card"><h2 class="cardbody">' +
            e(title) + '</h2><p>' + e(purpose) + '</p><p class="primary-product">' + href(*primary) + '</p>'
            + '<details class="inline-note"><summary>Read more about the evidence</summary><div><p class="reading-meta">' + e(status) + '</p><p>' + e(evidence)
            + '</p>' + linkrow(other) + '</div></details></article>')


def _hypothesis(title, question, design, score, links):
    return ('<details class="details"><summary>' + e(title) + '</summary><p>' + e(question) + '</p>' +
            pairs([("Decision and comparison", design), ("Scoring rule", score)]) + linkrow(links) + '</details>')


def products_page():
    price = read("price.json")
    flex = read("flex.json")
    hydrology = read("inflow-nowcasts.json")
    reservoir = read("reservoir-ablation.json")
    models = {m["id"]: m for m in price["models"]}
    tested = price["period"]
    hydro = hydrology["summary"]["NO"]
    savings = flex["comparisons"]["previousDay"]["grossSavingsEur"]
    estimate = reservoir["deltaMae"]
    ci = reservoir["meanGainCI95"]
    offerings = [
        _product("Five-area forecast and forward register", "Norwegian power prices",
                 "Compare the latest electricity price forecast for NO1, NO2, NO3, NO4 and NO5.",
                 "Our models use regional prices, the cleared NO2 auction and the calendar. Each estimate is archived before the target auction.",
                 [("See the five price areas", "/forecasts/"), ("Download forecasts", "/data/individual-price-forecasts.csv"),
                  ("Live model accuracy", LIVE_RESULTS), ("Historical model comparison", "/data/model-combinations.json")]),
        _product("Historical test and forward register", "NO2 hourly price study",
                 "Open the latest dated NO2 forecast, compare the four fitted models and follow each original forecast through verification.",
                 f"Across {tested['days']} eligible delivery days, the ensemble’s mean absolute error was {snum(models['ensemble']['mae'],2)} EUR/MWh. Carrying forward the previous day gave {snum(models['persistence']['mae'],2)} EUR/MWh. The forward register shows which later outcomes have been scored.",
                 [("NO2 hourly register", "/forecasts/no2/#hourly-study"), ("Hourly backtest", "/models/"), ("Daily observations", "/data/price-ledger.csv")]),
        _product("Weekly public estimates and paired test", "Hydrology and reservoir risk",
                 "Track reservoir levels in the five bidding zones, then inspect how NVE’s within-week inflow estimates compared with its following bulletin.",
                 f"On {hydro['n']} Norwegian weeks the national inflow nowcast had {snum(hydro['mae'],2)} TWh mean absolute error versus {snum(hydro['baselineMae'],2)} TWh for the previous week. In the separate NO2 price test, adding delayed reservoir figures reduced MAE by {snum(estimate,3)} EUR/MWh. Its paired 95% interval ran from {snum(ci[0],3)} to {snum(ci[1],3)} and includes zero.",
                 [("National and zonal reservoirs", "/market/system/"), ("Inflow verification", "/data/inflow-nowcasts.csv"),
                  ("Paired price study", "/data/reservoir-ablation.json")]),
        _product("Simulated physical procurement", "Flexible demand cost study",
                 "A flexible buyer schedules 1 MWh each day across the four hours chosen by the forecast. Compare the procurement cost with the hours implied by yesterday’s curve.",
                 f"The historical model schedule saved {snum(savings,2)} EUR across {snum(flex['period']['energyMwh'],0)} MWh against that benchmark. The simulation excludes network tariffs, imbalance charges and the cost of changing plant operations.",
                 [("Cost curve and assumptions", "/research/flexible-demand/"), ("Daily cash ledger", "/data/flex-daily.csv")]),
        _product("Physical observations and provider releases", "Norwegian fundamentals",
                 "Check Norwegian generation, consumption, cross-border exchange and reservoir levels alongside the weather outlook for each zone.",
                 "The catalogue records the provider, coverage and unit of each series. Five-minute Skagerrak power readings in MW and monthly national energy totals in MWh describe different time scales.",
                 [("System monitor", "/market/system/"), ("Weather desks", "/weather/"), ("Source catalogue", "/data/")]),
        _product("Private-input scenario", "Weekly futures and area hedges",
                 "Size a hypothetical NO2 baseload position at a bid or ask. A buyer can also compare an area-price hedge with a Nordic system-price hedge.",
                 "The desk accounts for displayed depth, contract hours and costs. The accompanying audit takes private dated quotes and official final settlements. Its results describe a scenario at the prices supplied by the user.",
                 [("Paper futures desk", "/tools/#trader"), ("Business hedge", "/tools/#company"), ("Source and audit", "https://github.com/moireza/teralab/archive/refs/heads/main.zip")]),
        _product("Observed prices and editable tariffs", "Charging and retail costs",
                 "Find the cheapest continuous charging session for a household or fleet.",
                 "The tool identifies the price source, bidding zone and local delivery day. Energy, charging power, exchange rate, tariff and available hours are editable.",
                 [("Find a charging window", "/tools/#household"), ("Prices by area", "/market/prices/"),
                  ("English workbook", "/downloads/TeraLab.xlsx")]),
    ]
    hypotheses = [
        _hypothesis("Can a public spread alert identify tight transmission days?",
                    "Predict whether the duration-weighted mean NO2 price exceeds NO1 by more than 10 EUR/MWh on the next local delivery day.",
                    "Freeze wind forecasts, published transmission limits and the latest available reservoir report at 10.00 Oslo time on the previous day. Compare with a calendar-only model and the same weekday a week earlier. Future realised flow is reserved for verification.",
                    "Report Brier score for the threshold event and absolute error in EUR/MWh for the spread. Keep missing days and 23-hour or 25-hour delivery days in the coverage ledger.",
                    [("Area price observations", "/market/prices/"), ("PyPSA and public inputs", "/research/open-models/#power")]),
        _hypothesis("Can public inputs identify expensive imbalance quarters?",
                    "For each NO2 quarter-hour, predict whether its final imbalance price exceeds its spot reference by more than 20 EUR/MWh.",
                    "At one hour before delivery, retain the last forecasts and system observations with recorded receipt times. Compare with the historical event frequency for the same local hour and day type. Fit and freeze all parameters before testing.",
                    "Compare probabilities using Brier score, report reliability by probability band and give the number of eligible and missing quarters. Use published settlement only as the outcome.",
                    [("Nordic Imbalance Settlement Handbook", "https://www.esett.com/handbook/"), ("eSett public data terms", ESETT)]),
        _hypothesis("Does weather-model choice improve an energy decision?",
                    "Compare AIFS or WeatherNext with the existing station weather input, then measure whether the winning weather variant improves the NO2 price or buyer-cost result.",
                    "At matched issue times, compare the same sites and forecast leads. Lock the selection before an untouched chronological price holdout. Keep the spot model, price lags and scheduling rule fixed.",
                    "First score temperature and wind at their stations. Next report paired price error and procurement cost per MWh, with a seven-day block interval. A weather gain and a financial gain are separate observations.",
                    [("Existing weather evidence", "/weather/"), ("Public weather challengers", "/research/open-models/#weather")]),
    ]
    offerings.append(_product("Observed values and dated risk calls", "Balancing market intelligence",
        "Compare imbalance prices, directions and physical exposure across all five Norwegian areas.",
        "The eSett archive publishes price and volume with different lags. The daily probability model estimates the chance of an absolute spread of at least 50 EUR/MWh.",
        [("Compare five areas", "/market/balancing/"), ("Open published data", "/data/balancing.json")]))
    offerings.append(_product("Forward register", "Independent weather comparison",
        "Benchmark station weather and near-term wind and load inputs at five locations.",
        "Original weather forecasts are timestamped. Airport observations verify temperature and wind as they become available.",
        [("Live station verification", "/weather/forward/"), ("Weather methods", "/weather/")]))
    body = [head("Power market tools.",
                 "Find price forecasts, market data and calculators for Norwegian electricity."),
            '<nav class="toolnav" aria-label="Product navigation">' +
            href("Available products", "#available", "pill") + href("Research questions", "#designs", "pill") +
            href("Open model catalogue", "/research/open-models/", "pill") + '</nav>',
            '<section id="available">' + major("Available products",
                f"NO2 price tests cover {day(tested['testStart'])} to {day(tested['testEnd'])}.") +
            '<div class="resource-grid">' + ''.join(offerings) + '</div></section>',
            '<section id="designs">' + major("Research questions awaiting a scored trial",
                "These designs address questions that professionals also ask of commercial analytics. The public tests specify a decision, a benchmark and an outcome in advance.") +
            ''.join(hypotheses) + '</section>',
            disclosure("Read more about commercial hydrology comparisons", '<p>SMHI’s Hydro GWh service describes daily 15-day and eight-month inflow forecasts from its E-HYPE model. Our public inflow study evaluates a within-week NVE estimate against the next bulletin. Matching horizon, issue time and target would be necessary to compare either service on forecast accuracy.</p>' +
                 linkrow([("SMHI Hydro GWh", SMHI), ("Public evaluation records", "/data/inflow-nowcasts.json")])),
            '<div class="actions">' + button("Compare open-source projects", "/research/open-models/", "solid") +
            button("Forecast results", "/research/", "outline") + '</div>']
    full("/products/", "Power market research products for analysts and energy buyers",
         "Explore published Norwegian price forecasts, hydro risk, flexible procurement, editable hedge scenarios and testable professional research designs.",
         '<div class="wrap content">' + ''.join(body) + '</div>', "Products")


def product_pages():
    products_page()
    open_models_page()
