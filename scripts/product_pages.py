# SPDX-License-Identifier: Apache-2.0
"""Render the Norwegian professional product directory and public model review."""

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
    Project("epftoolbox · LEAR og DNN", "jeslago/epftoolbox",
            "47d6e0629f65ebd19d3c12cb5689dbad0c2ea078", "price", "Motstridende merknader", "Metodereferanse",
            "En referanse for døgnmarkedet for kraft. TeraLab tilpasser en uavhengig LASSO per time for NO2. Den nye nordiske MLP-modellen tester en egen daglig nevral tilpasning i alle fem prisområdene.",
            "LICENSE-filen vi gjennomgikk inneholder Apache 2.0. README beskriver AGPL 3.0. TeraLab viser til metoden og implementerer regresjonen med scikit-learn.",
            "Regresjonskoeffisientene estimeres på nytt før hver prognose, med straff valgt etter AIC og priser på asinh-skala.",
            "Eksemplene i det opprinnelige prosjektet gjelder deres egne referansemarkeder. Vår evaluering bruker de norske inputdataene i nedlastingen med prisforskning.",
            (("Referanse og artikkel", "https://doi.org/10.1016/j.apenergy.2021.116983"),
             ("LICENSE-filen", GITHUB + "jeslago/epftoolbox/blob/47d6e0629f65ebd19d3c12cb5689dbad0c2ea078/LICENSE"),
             ("Lisenstekst i README", GITHUB + "jeslago/epftoolbox/blob/47d6e0629f65ebd19d3c12cb5689dbad0c2ea078/README.md"))),
    Project("Chronos-Bolt Tiny", "amazon-science/chronos-forecasting", "fcd09fe8b6bf57643bde7847bf42a6719b7ee205",
            "price", "Apache 2.0", "Live i alle fem prisområder",
            "Den forhåndstrente modellen lager median og intervall per prisområde. Prisserien forlenges med de to dagene NO2-auksjonen allerede har priset.",
            "Amazon Chronos Forecasting 1.5.3.", "Sjekkpunktet med 9 millioner parametere er festet og verifisert med SHA-256.",
            "Hvert lokale prisvindu har opptil 1 024 observasjoner og slutter tre dager før levering.",
            (("Offisielle vekter", "https://huggingface.co/amazon/chronos-bolt-tiny"), ("Live sammenligning",LIVE_RESULTS))),
    Project("Kvantilskog", "zillow/quantile-forest", "f305d8b94e9dcf14498eaf3ccb09500f226c00f0",
            "price", "Apache 2.0", "Live i alle fem prisområder",
            "Fem betingede skoger prognoserer medianpris og et prisintervall på 80 prosent. Resultatkortet måler dekning, bredde og kvantiltap.",
            "Zillow quantile-forest 1.4.1.", "TeraLab tilpasser én skog per prisområde på nytt før hver prognose.",
            "Avregningshistorikk per prisområde, klarerte NO2-priser og kalendervariabler.",
            (("Studie av strømprisprognoser", "https://arxiv.org/abs/2311.07289"), ("Live sammenligning",LIVE_RESULTS))),
    Project("XGBoost", "dmlc/xgboost", "99f7e9c93c56dbb62614912e561afcf8166be489",
            "price", "Apache 2.0", "Live i alle fem prisområder",
            "Egne regresjonsmodeller prognoserer døgnpriser i hvert prisområde. Timesstudien for NO2 samler leveringstimene.",
            "Apache 2.0.", "Prosjektet tilpasser sin egen regresjonsmodell. Reproduksjon krever de arkiverte variablene og treningsoppsettet.",
            "De historiske auksjonskurvene og værvarslene beholder vilkårene fra kildene.",
            (("Dokumentasjon for biblioteket", "https://xgboost.readthedocs.io/"), ("NO2-resultater", "/models/"))),
    Project("LightGBM", "lightgbm-org/LightGBM", "11f15cac26d2a03fe6730626f704bb25309437e0",
            "price", "MIT", "Live i alle fem prisområder",
            "En boostet trebasert modell tilpasses separat i hvert prisområde. Timesstudien for NO2 tester samme bibliotek på egne inputdata.",
            "MIT.", "Tilpasses lokalt på treningsvinduet for NO2.", "Prismodellpakken leverer de samme inputdataene som brukes for XGBoost.",
            (("Prosjektdokumentasjon", "https://lightgbm.readthedocs.io/"), ("Modellresultater", "/data/price.json"))),
    Project("NeuralForecast · NBEATSx", "Nixtla/neuralforecast", "c1deefdeda12b23aafe2b92c47156f75c8278ac5",
            "price", "Apache 2.0", "Live i alle fem prisområder",
            "Ett nettverk lærer av døgnpriser i alle fem prisområder. Timesstudien for NO2 bruker sju dagers prishistorikk og værdata.",
            "Apache 2.0.", "Priskjøringen trener NBEATSx lokalt med pakken fra det opprinnelige prosjektet.",
            "Bare vær som var tilgjengelig ved prognosens avskjæringstidspunkt hører hjemme blant forklaringsvariablene.",
            (("Referanse for NBEATSx", "https://nixtlaverse.nixtla.io/neuralforecast/models.nbeatsx.html"),
             ("Prognoseregister per time", "/data/price-hourly-ledger.csv.gz"))),
    Project("PyPSA", "PyPSA/PyPSA", "7cd33f332d32f19f29c561ca02e8a0797a464602",
            "power", "MIT", "Scenariokandidat",
            "Et eksperiment med produksjonsfordeling per prisområde kan undersøke hvordan antatt overføringskapasitet og alternativkostnader for vann i magasinene påvirker prisforskjellen mellom NO2 og NO1.",
            "MIT for programvaren.", "Optimeringen av produksjonsfordelingen tar kostnader og begrensninger som input.",
            "Velg daterte nettdata, importgrenser og hydrologi, som hver har egne vilkår for gjenbruk. En offentlig tilnærming per prisområde må kalibreres før prisene kan tolkes.",
            (("Dokumentasjon og eksempler", "https://docs.pypsa.org/latest/"), ("Observasjoner fra det norske kraftsystemet", "/market/system/"))),
    Project("entsoe-py", "fboerman/entsoe-py", "2de114ce6dba908dcf7e02179278371514ffcd9b",
            "power", "MIT", "Kandidat for datakobling",
            "Python-klienten kan hente gjennomførte balansevolumer, ubalansepriser og utkoblinger. Hvert felt trenger et publiseringstidspunkt for en norsk test på beslutningstidspunktet.",
            "MIT for klienten.", "Klienten henter data og har ingen prognosevekter.",
            "API-tilgang til Transparency Platform krever et sikkerhetstoken. ENTSO-E lister hvilke data som kan gjenbrukes under CC BY 4.0. Produktet og området avgjør hvilke vilkår som gjelder.",
            (("Liste over data som kan gjenbrukes", ENTSO_TERMS), ("Nordiske avregningsregler", "https://www.esett.com/handbook/"))),
    Project("FlexMeasures", "FlexMeasures/flexmeasures", "ab9b90197517c13496b062af7e6951fa2bc32d28",
            "power", "Apache 2.0", "Kandidat for planlegging",
            "En kjøper kan teste et anlegg eller et batteri med tilgjengelighetsvinduer, effektgrenser og et påkrevd energibalansekrav. Den publiserte studien med fire timers last gir en reproduserbar første sammenligning.",
            "Apache 2.0.", "Planlegging av anlegg trenger begrensninger og prisdata. En egen prognosemodell kan levere priskurven.",
            "En industriell pilot trenger i tillegg reelle driftsgrenser, tariffdetaljer og tillatelse til å bruke målinger fra anlegget.",
            (("Produkt og dokumentasjon", "https://flexmeasures.io/"), ("Publisert studie av planlegging", "/research/flexible-demand/"))),
    Project("ECMWF Anemoi · AIFS Single 2.0", "ecmwf/anemoi-inference", "b79d55aff7c58d5c2e0f4e01e64e470538c2a23a",
            "weather", "Apache 2.0", "Offentlig utfordrer for værvarsel",
            "Bruk et datert globalt værvarsel som utfordrer til de lokale værdataene i Kristiansand og Tonstad. Test faste varslingstider før en kraftprismodell tilpasses på nytt.",
            "Programvaren for inferens i Anemoi og demonstrasjonsnotatboken bruker Apache 2.0.",
            "ECMWF publiserer sjekkpunktet for inferens i AIFS Single 2.0 under CC BY 4.0.",
            "Det åpne sanntidsutvalget fra IFS/AIFS bruker CC BY 4.0 med kildehenvisning og ECMWFs vilkår. Modellkortet for v2 sier at data til finjusteringen av prototypen i IFS ikke er tilgjengelige for brukere. Offentlig inferens og full gjenskaping av treningen har ulike krav.",
            (("Sjekkpunkt og notatbok for inferens", ECMWF_AIFS), ("ECMWFs vilkår for varseldata", ECMWF_OPEN))),
    Project("Google DeepMind WeatherNext 2", "google-deepmind/weathernext", "f2f2c5117d2f864e2d5e7c2f9f220db5e1049dd3",
            "weather", "Apache 2.0", "Offentlig utfordrer for værvarsel",
            "Det globale ensemblet gjør det mulig å teste hvor ofte det blir mye vind eller kaldt. En nyttig lokal test er om sannsynlighetene fra ensemblet er bedre enn klimatologien ved norske målestasjoner ved samme varslingstid.",
            "Google lisensierer koden og notatbøkene for egen drift under Apache 2.0.",
            "Google oppgir at det øvrige publiserte materialet for WeatherNext 2, inkludert de nedlastbare ferdigtrente vektene, ligger under CC BY 4.0.",
            "ERA5 og de operative startbetingelsene har vilkår som er satt av hver kilde. Det kommersielle API-et og de publiserte operative datastrømmene er egne produkter.",
            (("Googles veiledning for modell og vekter", GOOGLE_WEATHER), ("Lisenser og inputdata i repositoriet", GITHUB + "google-deepmind/weathernext#license"))),
)


def _project_detail(project):
    specs = pairs([("Kode", project.code), ("Vekter eller parametere", project.weights),
                   ("Data og tilgang", project.inputs)])
    return ('<article class="card"><h3>' + e(project.name) + '</h3><p class="hint">' + e(project.status) +
            '</p><p>' + e(project.role) + '</p>' + disclosure("Kilde og implementasjon",
                specs + linkrow([("Kilderevisjon " + project.revision[:8], project.tree), *project.links])) + '</article>')


def open_models_page():
    groups = (("price", "Prisprognoser"), ("power", "Nett, balansering og fleksibelt forbruk"),
              ("weather", "Globale værmodeller"))
    body = [head("De åpne modellene.",
                 "Se hvilke pris- og værmodeller som kjører her, hvilke som er testet og hvilke som fortsatt vurderes."),
            '<nav class="toolnav" aria-label="Teknologigrupper">' +
            ''.join(href(title, "#" + key, "pill") for key, title in groups) + '</nav>',
            table(["Prosjekt", "Status i TeraLab", "Programvarevilkår"],
                  [[href(p.name, p.tree, "textlink", True), e(p.status), e(p.license_name)] for p in PROJECTS], safe=True)]
    for key, title in groups:
        body.append(f'<section id="{key}">' + major(title) +
                    '<div class="resource-grid">' + ''.join(_project_detail(p) for p in PROJECTS if p.group == key) + '</div></section>')
    body += [major("Gjenskap den norske pristesten",
                   "Kildepakken beskriver modellene, klargjøringen av variabler, kontrollperiodene og referansene. Revisjonslenkene over dokumenterer gjennomgangen av repositoriene. Treningsoppsettet hører til prisutgivelsen."),
             '<div class="actions">' + button("Last ned prisforskning", "/downloads/price-research.zip", "solid") +
             button("Last ned forskning på utfordrere", "/downloads/challenger-research.zip", "outline") +
             button("Backtest per time for NO2", "/models/", "outline") + button("Sammenlign live modeller", LIVE_RESULTS, "outline") + '</div>']
    full("/research/open-models/", "Åpne modeller for norsk kraftforskning",
         "Sammenlign åpne prosjekter for kraftpriser, balansering, nettoptimering og vær, med kode, vekter og datavilkår.",
         '<div class="wrap content">' + ''.join(body) + '</div>', "Modeller")


def _product(status, title, purpose, evidence, links):
    primary, *other = links
    return ('<article class="card product-card"><h2 class="cardbody">' +
            e(title) + '</h2><p>' + e(purpose) + '</p><p class="primary-product">' + href(*primary) + '</p>'
            + '<details class="inline-note"><summary>Les mer om dokumentasjonen</summary><div><p class="reading-meta">' + e(status) + '</p><p>' + e(evidence)
            + '</p>' + linkrow(other) + '</div></details></article>')


def _hypothesis(title, question, design, score, links):
    return ('<details class="details"><summary>' + e(title) + '</summary><p>' + e(question) + '</p>' +
            pairs([("Beslutning og sammenligning", design), ("Regel for måling", score)]) + linkrow(links) + '</details>')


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
        _product("Prognose og fremoverregister for fem prisområder", "Norske kraftpriser",
                 "Sammenlign den nyeste strømprisprognosen for NO1, NO2, NO3, NO4 og NO5.",
                 "Modellene våre bruker priser per prisområde, den klarerte NO2-auksjonen og kalenderen. Hvert anslag arkiveres før auksjonen det gjelder.",
                 [("Se de fem prisområdene", "/forecasts/"), ("Last ned prognoser", "/data/individual-price-forecasts.csv"),
                  ("Live treffsikkerhet for modellene", LIVE_RESULTS), ("Historisk modellsammenligning", "/data/model-combinations.json")]),
        _product("Historisk test og fremoverregister", "Timesstudie av NO2-prisen",
                 "Åpne den nyeste daterte NO2-prognosen, sammenlign de fire tilpassede modellene og følg hver opprinnelige prognose gjennom kontrollen.",
                 f"Over {tested['days']} aktuelle leveringsdøgn var ensemblets gjennomsnittlige absoluttfeil (MAE) {snum(models['ensemble']['mae'],2)} EUR/MWh. Å bruke gårsdagens pris ga {snum(models['persistence']['mae'],2)} EUR/MWh. Fremoverregisteret viser hvilke senere utfall som er målt mot prognosen.",
                 [("Timesregister for NO2", "/forecasts/no2/#hourly-study"), ("Backtest per time", "/models/"), ("Daglige observasjoner", "/data/price-ledger.csv")]),
        _product("Ukentlige offentlige anslag og paret test", "Hydrologi og magasinrisiko",
                 "Følg magasinfyllingen i de fem prisområdene, og se hvordan NVEs anslag på tilsig innenfor uken stemte med neste ukerapport.",
                 f"Over {hydro['n']} norske uker hadde det nasjonale tilsigsanslaget en gjennomsnittlig absoluttfeil på {snum(hydro['mae'],2)} TWh, mot {snum(hydro['baselineMae'],2)} TWh for forrige uke. I den separate prisprøven for NO2 reduserte forsinkede magasintall MAE med {snum(estimate,3)} EUR/MWh. Det parede konfidensintervallet på 95 prosent gikk fra {snum(ci[0],3)} til {snum(ci[1],3)} og inneholder null.",
                 [("Magasiner nasjonalt og per prisområde", "/market/system/"), ("Kontroll av tilsigsanslag", "/data/inflow-nowcasts.csv"),
                  ("Paret prisstudie", "/data/reservoir-ablation.json")]),
        _product("Simulert fysisk innkjøp", "Kostnadsstudie av fleksibelt forbruk",
                 "En fleksibel kjøper legger 1 MWh hvert døgn til de fire timene prognosen velger. Sammenlign innkjøpskostnaden med timene som gårsdagens kurve ville gitt.",
                 f"Den historiske modellplanen sparte {snum(savings,2)} EUR på {snum(flex['period']['energyMwh'],0)} MWh sammenlignet med denne referansen. Simuleringen tar ikke med nettleie, ubalansekostnader eller kostnaden ved å endre driften av anlegget.",
                 [("Kostnadskurve og forutsetninger", "/research/flexible-demand/"), ("Daglig kostnadsregister", "/data/flex-daily.csv")]),
        _product("Fysiske observasjoner og data fra leverandørene", "Norske fundamentaldata",
                 "Sjekk norsk produksjon, forbruk, kraftutveksling med utlandet og magasinfylling sammen med værutsiktene for hvert prisområde.",
                 "Katalogen viser leverandør, dekning og enhet for hver serie. Femminuttersmålinger av kraft på Skagerrak i MW og månedlige nasjonale energisummer i MWh beskriver ulike tidsskalaer.",
                 [("Kraftsystemet", "/market/system/"), ("Værsider", "/weather/"), ("Kildekatalog", "/data/")]),
        _product("Scenario med egne data", "Ukeskontrakter og prissikring per prisområde",
                 "Beregn størrelsen på en hypotetisk grunnlastposisjon i NO2 til kjøps- eller salgskurs. En kjøper kan også sammenligne prissikring mot områdepris med prissikring mot nordisk systempris.",
                 "Handelsbordet tar hensyn til viste volumer i ordreboken, kontraktstimer og kostnader. Den tilhørende revisjonen bruker daterte kurser fra brukeren og offisielle endelige oppgjør. Resultatene beskriver et scenario til prisene brukeren har oppgitt.",
                 [("Papirhandel med terminer", "/tools/#trader"), ("Prissikring for bedrifter", "/tools/#company"), ("Kilde og revisjon", "https://github.com/moireza/teralab/archive/refs/heads/main.zip")]),
        _product("Observerte priser og tariffer du kan endre", "Lade- og strømkostnader",
                 "Finn den billigste sammenhengende ladeøkten for en husholdning eller en bilpark.",
                 "Verktøyet viser priskilde, prisområde og lokalt leveringsdøgn. Energimengde, ladeeffekt, valutakurs, tariff og tilgjengelige timer kan endres.",
                 [("Finn et ladevindu", "/tools/#household"), ("Priser per prisområde", "/market/prices/"),
                  ("Excel-arbeidsbok", "/downloads/TeraLab.xlsx")]),
    ]
    hypotheses = [
        _hypothesis("Kan et offentlig varsel om prisforskjell peke ut dager med trang overføringskapasitet?",
                    "Forutsi om den tidsvektede gjennomsnittsprisen i NO2 er mer enn 10 EUR/MWh høyere enn i NO1 neste lokale leveringsdøgn.",
                    "Frys vindvarsler, publiserte grenser for overføring og siste tilgjengelige magasinrapport kl. 10.00 norsk tid dagen før. Sammenlign med en modell som bare bruker kalenderen, og med samme ukedag uken før. Faktisk kraftflyt i etterkant brukes bare til kontroll.",
                    "Oppgi Brier-skår for terskelhendelsen og absoluttfeil i EUR/MWh for prisforskjellen. Før manglende døgn og leveringsdøgn på 23 eller 25 timer i dekningsregisteret.",
                    [("Observerte områdepriser", "/market/prices/"), ("PyPSA og offentlige inputdata", "/research/open-models/#power")]),
        _hypothesis("Kan offentlige inputdata peke ut kvarter med dyr ubalanse?",
                    "Forutsi for hvert kvarter i NO2 om den endelige ubalanseprisen er mer enn 20 EUR/MWh over spotprisen.",
                    "Én time før levering beholdes de siste prognosene og systemobservasjonene med registrerte mottakstidspunkt. Sammenlign med den historiske hyppigheten av hendelsen for samme lokale time og dagtype. Tilpass og frys alle parametere før testen.",
                    "Sammenlign sannsynlighetene med Brier-skår, vis kalibreringen per sannsynlighetsintervall og oppgi antall aktuelle og manglende kvarter. Bruk bare publisert avregning som utfall.",
                    [("Håndbok for nordisk balanseavregning", "https://www.esett.com/handbook/"), ("eSetts vilkår for offentlige data", ESETT)]),
        _hypothesis("Gir valget av værmodell en bedre energibeslutning?",
                    "Sammenlign AIFS eller WeatherNext med dagens værdata fra målestasjonene, og mål så om den beste værvarianten gir et bedre resultat for NO2-prisen eller kjøperens kostnad.",
                    "Sammenlign de samme stedene og varslingstidene ved samsvarende utgivelsestidspunkt. Lås valget før en urørt kronologisk holdout-periode for prisene. Hold spotmodellen, prisforsinkelsene og planleggingsregelen fast.",
                    "Mål først temperatur og vind ved stasjonene. Oppgi deretter paret prisfeil og innkjøpskostnad per MWh, med et blokkintervall på sju dager. En gevinst i værvarselet og en økonomisk gevinst er to separate funn.",
                    [("Eksisterende værdokumentasjon", "/weather/"), ("Offentlige utfordrere for værvarsel", "/research/open-models/#weather")]),
    ]
    offerings.append(_product("Observerte verdier og daterte risikovurderinger", "Innsikt i balansemarkedet",
        "Sammenlign ubalansepriser, retninger og fysisk eksponering i alle fem norske prisområder.",
        "eSett-arkivet publiserer pris og volum med ulik forsinkelse. Den daglige sannsynlighetsmodellen anslår sjansen for en absolutt prisforskjell på minst 50 EUR/MWh.",
        [("Sammenlign fem prisområder", "/market/balancing/"), ("Åpne publiserte data", "/data/balancing.json")]))
    offerings.append(_product("Fremoverregister", "Uavhengig sammenligning av værvarsler",
        "Mål værvarsler for stasjoner og nær fremtidig vind og forbruk på fem steder mot hverandre.",
        "De opprinnelige værvarslene er tidsstemplet. Observasjoner fra flyplasser brukes til å kontrollere temperatur og vind etter hvert som de blir tilgjengelige.",
        [("Live kontroll av stasjonene", "/weather/forward/"), ("Metoder for vær", "/weather/")]))
    body = [head("Verktøy for kraftmarkedet.",
                 "Finn prisprognoser, markedsdata og kalkulatorer for norsk strøm."),
            '<nav class="toolnav" aria-label="Produktnavigasjon">' +
            href("Tilgjengelige produkter", "#available", "pill") + href("Forskningsspørsmål", "#designs", "pill") +
            href("Katalog over åpne modeller", "/research/open-models/", "pill") + '</nav>',
            '<section id="available">' + major("Tilgjengelige produkter",
                f"Pristestene for NO2 dekker {day(tested['testStart'])} til {day(tested['testEnd'])}.") +
            '<div class="resource-grid">' + ''.join(offerings) + '</div></section>',
            '<section id="designs">' + major("Forskningsspørsmål som venter på en poengsatt prøve",
                "Disse oppleggene tar for seg spørsmål som fagfolk også stiller til kommersielle analyser. De offentlige testene fastsetter på forhånd en beslutning, en referanse og et utfall.") +
            ''.join(hypotheses) + '</section>',
            disclosure("Les mer om kommersielle hydrologisammenligninger", '<p>SMHIs tjeneste Hydro GWh beskriver daglige tilsigsprognoser for 15 dager og åtte måneder fra E-HYPE-modellen. Vår offentlige tilsigsstudie evaluerer et anslag fra NVE innenfor uken mot neste ukerapport. For å sammenligne treffsikkerheten til de to tjenestene må horisont, utgivelsestidspunkt og mål være like.</p>' +
                 linkrow([("SMHI Hydro GWh", SMHI), ("Offentlige evalueringsdata", "/data/inflow-nowcasts.json")])),
            '<div class="actions">' + button("Sammenlign åpne prosjekter", "/research/open-models/", "solid") +
            button("Prognoseresultater", "/research/", "outline") + '</div>']
    full("/products/", "Forskningsprodukter for kraftmarkedet, for analytikere og energikjøpere",
         "Utforsk publiserte norske prisprognoser, hydrologisk risiko, fleksibelt innkjøp, prissikringsscenarioer du kan endre og profesjonelle forskningsopplegg som kan testes.",
         '<div class="wrap content">' + ''.join(body) + '</div>', "Produkter")


def product_pages():
    products_page()
    open_models_page()
