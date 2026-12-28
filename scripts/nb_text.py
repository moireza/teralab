"""Norwegian wording for English prose that pages read from data files.

The data files and the research code stay as they are. Pages pass the English text through nb(), and any text
not listed here is shown unchanged, so a new or edited sentence in the data falls back to English until it is added.
"""

NB = {
    # dist/data/price.json: protocol
    "Historical decision cutoff is 10:00 Europe/Oslo on the day before delivery. Lagged prices are day-ahead auction results for yesterday or older delivery dates, cleared before this cutoff. The archived publisher does not provide original receipt timestamps or every revision.":
        "Fristen for beslutningen i den historiske testen er kl. 10.00 norsk tid dagen før levering. Laggede priser er resultater fra auksjonen i døgnmarkedet for gårsdagen eller tidligere leveringsdøgn, klarert før denne fristen. Arkivet vi henter fra oppgir ikke opprinnelige mottakstidspunkter eller alle revisjoner.",
    "The predicted quantity is the mean day-ahead wholesale price for the full NO2 delivery day, excluding VAT. Every complete hour has equal duration. After 1 October 2025 each hour requires all four auction intervals. Missing price days are excluded.":
        "Det som prognostiseres, er gjennomsnittlig engrospris i døgnmarkedet for hele leveringsdøgnet i NO2, uten merverdiavgift. Hver hele time har lik varighet. Etter 1. oktober 2025 krever hver time alle fire kvarterene fra auksjonen. Døgn som mangler priser, er utelatt.",
    "All four models produce 24 local-clock estimates and score against the true duration-weighted day. Spring days exclude the nonexistent hour. In autumn, the two repeated observations are averaged for that clock slot and receive weight two.":
        "Alle de fire modellene gir 24 anslag etter norsk klokketid og måles mot det faktiske, varighetsvektede døgnet. Om våren utelates timen som ikke finnes. Om høsten tas gjennomsnittet av de to observasjonene for timen som gjentas, og den får vekt to.",
    "Every model is re-estimated before each test day on up to 728 preceding delivery days (Marcjasz, Serafin and Weron 2018), as the live issuer does. All eligible test days from 1 December 2025 to 5 December 2026 are scored, and each forecast only uses auction curves cleared before its cutoff.":
        "Hver modell estimeres på nytt før hvert testdøgn på opptil 728 foregående leveringsdøgn (Marcjasz, Serafin og Weron 2018), slik som i den daglige driften. Alle gyldige testdøgn fra 1. desember 2025 til 5. desember 2026 måles, og hver prognose bruker bare auksjonskurver som var klarert før fristen.",
    "The LEAR adaptation uses one LASSO per delivery hour on the area hyperbolic sine of prices scaled by the median and median absolute deviation of the calibration window, with the penalty chosen by AIC at each re-estimation (Uniejewski, Weron and Ziel 2018; Lago et al. 2021). Inputs are daily curve lags of 1, 2, 3 and 7 days, calendar terms and archived weather. XGBoost and LightGBM are pooled hourly gradient-boosted tree regressors, LightGBM on the same transformed scale. NBEATSx directly uses the upstream Nixtla residual network with an exogenous basis and a seven-day lookback.":
        "LEAR-varianten bruker én LASSO per leveringstime på invers hyperbolsk sinus av prisene, skalert med medianen og median absoluttavvik i treningsvinduet. Straffen velges med AIC hver gang modellen estimeres (Uniejewski, Weron og Ziel 2018; Lago m.fl. 2021). Inndata er døgnkurver med etterslep på 1, 2, 3 og 7 dager, kalenderledd og arkiverte værdata. XGBoost og LightGBM er felles timemodeller med gradientforsterkede beslutningstrær, LightGBM på den samme transformerte skalaen. NBEATSx bruker residualnettverket fra Nixtla direkte, med eksogen basis og sju dagers historikk.",
    "The ensemble is a pre-specified arithmetic mean of the four models. MAE measures absolute error in daily mean price. A win means lower daily absolute error than the named baseline. Direction compares the change from the prior delivery day. Ties are reported separately.":
        "Modellensemblet er et forhåndsbestemt aritmetisk snitt av de fire modellene. MAE måler absoluttfeilen i døgnets gjennomsnittspris. En seier betyr lavere absoluttfeil for døgnet enn den navngitte referansen. Retning sammenligner endringen fra forrige leveringsdøgn. Uavgjorte døgn vises for seg.",
    "Weather ablation separately refits each model without the six station weather variables, preserving calendar, price-lag features, dates, random seed and model settings. Missing weather cells use training-period medians. At least 90% hourly coverage per station variable is required for target weather.":
        "I testen uten vær estimeres hver modell på nytt uten de seks værvariablene fra stasjonene. Kalender, prisetterslep, datoer, tilfeldig frø og modellinnstillinger er de samme. Manglende værdata erstattes med medianen fra treningsperioden. Værdata for måldøgnet krever minst 90 prosent timedekning per variabel og stasjon.",
    "The 95% interval for the mean absolute-error advantage resamples 1,500 sets of contiguous seven-day blocks, conditional on the available test history.":
        "95 prosent-intervallet for fordelen i gjennomsnittlig absoluttfeil trekker 1 500 sett med sammenhengende sjudagersblokker, betinget på den tilgjengelige testhistorikken.",
    # dist/data/price.json: models
    "Equal-weight ensemble": "Modellensemble med lik vekt",
    "Previous delivery day": "Forrige leveringsdøgn",
    "Same weekday last week": "Samme ukedag forrige uke",
    # dist/data/price.json: limitations
    "Historical results are a chronological simulation using the archive available at retrieval. They are not an original, contemporaneously published forecast ledger.":
        "De historiske resultatene er en kronologisk simulering med arkivet slik det var da det ble hentet. De er ikke en logg over prognoser som ble publisert fortløpende.",
    "A score against cleared NO2 spot prices does not establish executable futures profits, mispricing, or performance in other bidding zones.":
        "Et resultat mot klarerte spotpriser i NO2 viser ikke gevinst på omsettelige terminkontrakter, feilprising eller treffsikkerhet i andre prisområder.",
    "Two forecast grid points proxy local weather. Reservoirs, congestion and generation are displayed elsewhere and do not enter this first price model.":
        "To punkter i værmodellen representerer lokalt vær. Magasinfylling, flaskehalser og produksjon vises andre steder og inngår ikke i denne første prismodellen.",
    "Fixed-lead weather is an archive reconstructed by the provider. Training-day receipt times and possible upstream revisions were not logged independently.":
        "Værdata med faste varslingstider er et arkiv som leverandøren har rekonstruert. Mottakstidspunkter for treningsdøgnene og mulige revisjoner hos kilden ble ikke logget separat.",
    "The settings were chosen on the validation period from March to November 2025, but the test period was public when they were chosen. The forecasts issued with these settings, from delivery on 19 December 2026, are the independent test.":
        "Innstillingene ble valgt på valideringsperioden fra mars til november 2025, men testperioden var offentlig da de ble valgt. Prognosene som er utstedt med disse innstillingene fra levering 19. desember 2026, er den uavhengige testen.",
    # dist/data/market.json: downloads
    "Weekly reservoir archive": "Ukentlig arkiv over magasinfylling",
    "Dated hydrology reports": "Daterte hydrologirapporter",
    "Official inflow outlook evaluation": "Etterkontroll av offisielle tilsigsprognoser",
    "Daily generation, load, losses and data centres": "Daglig produksjon, forbruk, nettap og datasentre",
    "Generation and demand by sector": "Produksjon og forbruk per sektor",
    "Weekly metered exchange by recorded counterparty": "Ukentlig målt kraftutveksling per motpart",
    "Norgespris participation by region and household group": "Deltakelse i Norgespris per region og husholdningsgruppe",
    "National physical flows by international border": "Fysisk kraftflyt per utenlandsforbindelse",
    "Nordic monthly net generation by fuel": "Nordisk månedlig nettoproduksjon per energikilde",
    # dist/data/market.json: sources
    "NVE reservoir statistics": "Magasinstatistikk fra NVE",
    "Weekly reservoir fill, estimated stored energy and current capacity for Norway and five bidding zones":
        "Ukentlig fyllingsgrad, anslått lagret energi og gjeldende magasinkapasitet for Norge og de fem prisområdene",
    "NVE hydroclimate and water balance": "Hydrologi og vannbalanse fra NVE",
    "Weekly hydrological balance, precipitation energy and usable inflow in six regions. Fourteen dated reports include forecasts for the following numbered week.":
        "Ukentlig hydrologisk balanse, nedbørenergi og nyttbart tilsig i seks regioner. Fjorten daterte rapporter har prognoser for uken etter.",
    "Elhub metered electricity": "Målt strøm fra Elhub",
    "Hourly area load and generation by sector plus metered exchanges to the counterparties in Elhub’s dataset":
        "Forbruk og produksjon per time, område og sektor, og målt utveksling med motpartene i datasettet til Elhub",
    "Elhub public data catalogue": "Den åpne datakatalogen til Elhub",
    "Grid losses, data-centre consumption and household and cabin participation in the Norgespris scheme":
        "Nettap, forbruk i datasentre og deltakelse i Norgespris for husholdninger og hytter",
    "Eurostat net electricity generation": "Nettoproduksjon av strøm fra Eurostat",
    "Monthly net generation by fuel for Denmark, Finland, Norway and Sweden. Last common month is selected. Country totals exclude station own use.":
        "Månedlig nettoproduksjon per energikilde for Danmark, Finland, Norge og Sverige. Siste felles måned er valgt. Landtallene er uten kraftverkenes eget forbruk.",
    "Eurostat reuse with source acknowledgement": "Gjenbruk etter Eurostats vilkår med kildehenvisning",
    "Norwegian cross-border physical flows": "Fysisk kraftflyt over norske grenser",
    "Norwegian physical exchange with Denmark, Finland, Germany, the Netherlands, Sweden and the UK. Positive source power denotes imports.":
        "Fysisk kraftutveksling mellom Norge og Danmark, Finland, Tyskland, Nederland, Sverige og Storbritannia. Positiv flyt betyr import.",
    "Statnett system operation": "Systemdrift hos Statnett",
    "ENTSO-E Transparency Platform": "ENTSO-E Transparency Platform",
    "Nordic RCC, JAO and NUCS": "Nordic RCC, JAO og NUCS",
    "Swedish system operations": "Systemdrift i Sverige",
    "Finnish wind forecasts": "Finske vindprognoser",
    "Danish energy data": "Danske energidata",
    "Nordic imbalance settlement": "Nordisk balanseavregning",
    # dist/data/weather.json: provenance
    "MET Norway via Open-Meteo": "Meteorologisk institutt via Open-Meteo",
    "Archived MET Nordic fixed 24-hour model forecasts": "Arkiverte MET Nordic-varsler med fast varslingstid på 24 timer",
    "Meteostat, national observing services, NOAA and DWD": "Meteostat, nasjonale værtjenester, NOAA og DWD",
    "Hourly airport observations with source filtering": "Timesobservasjoner fra flyplasser, filtrert etter kilde",
    "Copernicus Climate Change Service / ECMWF via Open-Meteo": "Copernicus Climate Change Service / ECMWF via Open-Meteo",
    "ERA5 gridded hourly precipitation reference": "ERA5-reanalyse som referanse for nedbør per time",
    "MET Norway": "Meteorologisk institutt",
    "Issued seven-day Locationforecast point outlook": "Utstedt punktvarsel for sju dager fra Locationforecast",
    # dist/data/combination-policy-v1.json
    "Minimum pooled MAE over five equally weighted areas": "Lavest samlet MAE over fem likt vektede prisområder",
    "Equal within each selected subset": "Lik vekt innenfor hver valgt gruppe",
    "The range of eight daily NO2 auction prices from D-9 through D-2. High is strictly above the selection-period median.":
        "Spennet i åtte daglige auksjonspriser for NO2 fra D-9 til D-2. Høyt betyr over medianen i utvalgsperioden.",
    "The range of eight daily NO2 auction prices from D-8 through D-1. High is strictly above the selection-period median.":
        "Spennet i åtte daglige auksjonspriser for NO2 fra D-8 til D-1. Høyt betyr over medianen i utvalgsperioden.",
    # dist/data/spot.json: source
    "Bundesnetzagentur | SMARD.de, accessed through Fraunhofer ISE Energy-Charts, or directly when it is unavailable":
        "Bundesnetzagentur | SMARD.de, hentet via Energy-Charts fra Fraunhofer ISE, eller direkte når tjenesten er utilgjengelig",
    # research/regional/combination_rules.py: ARCHITECTURES
    "Sparse regression": "Regresjon med variabelutvalg",
    "Penalty by AIC · 1 456 days": "Straff valgt med AIC · 1 456 døgn",
    "Boosted trees": "Gradientforsterkede trær",
    "300 trees · depth 5": "300 trær · dybde 5",
    "Leaf-wise boosting": "Gradientforsterkede trær, bladvis vekst",
    "150 trees · 15 leaves": "150 trær · 15 blader",
    "Bagged trees": "Tilfeldig skog",
    "300 trees · P10/P50/P90": "300 trær · P10/P50/P90",
    "Residual network": "Residualnettverk",
    "4 members · early stopping": "4 nettverk · tidlig stopp",
    "Dense network": "Tett nevralt nettverk",
    "64 units · 4 members": "64 noder · 4 nettverk",
    "Pretrained transformer": "Forhåndstrent transformer",
    "Tiny · 1 024 days · NO2 adjustment": "Tiny · 1 024 døgn · justert mot NO2",
    # research/regional/procurement_figures.py: PANELS
    "Net procurement savings": "Netto innkjøpsbesparelse",
    "Net saving": "Netto besparelse",
    "% of even-split bill": "% av regningen ved jevnt forbruk",
    "Downside risk": "Nedsiderisiko",
    "95% expected shortfall": "95 % expected shortfall",
}


def nb(text):
    """Return the Norwegian wording for a known English data string, else the text unchanged."""
    return NB.get(text, text)
