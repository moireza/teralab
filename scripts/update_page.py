"""Daglige kontroller, uavhengige leverandørdatoer og opprinnelige offentlige kvitteringer."""
from datetime import datetime
import json
from individual_forecasts import LIVE_RESULTS
from ui import DATA, card, day, disclosure, e, full, head, href, linkrow, major, read, table
from workspace import oslo_time


STATUS = {"updated":"Ny versjon", "unchanged":"Kontrollert", "awaiting-release":"Venter på utgivelse",
          "retained":"Siste gode versjon", "partial":"Delvis", "unavailable":"Ikke tilgjengelig",
          "complete":"Fullført", "failed":"Feilet", "ok":"Kontrollert", "already-issued":"Allerede utstedt", "issued":"Utstedt",
          "timeout":"Tidsavbrudd", "cutoff-passed":"Fristen for utstedelse er passert"}
OPERATORS = {"scheduled": "Planlagt", "manual": "Manuell"}
# Step, source and cadence names come from the run receipts and status files (English). They are mapped here for display only.
STEPS = [("Check dated model combinations", "Kontroller daterte modellkombinasjoner"), ("Check five-area price history", "Kontroller prishistorikk for fem prisområder"),
         ("Check official statistics", "Kontroller offisiell statistikk"), ("Issue NO2", "Utstedelse NO2"), ("Issue five areas", "Utstedelse fem prisområder"),
         ("Issue model portfolios", "Utstedelse modellporteføljer"), ("Issue shadow CatBoost", "Utstedelse skygge-CatBoost"),
         ("Match previous-day area prices", "Koble til områdepriser for forrige døgn"), ("Refresh market fundamentals", "Oppdater markedsdata"),
         ("Score NO2", "Beregn resultat NO2"), ("Score five areas", "Beregn resultat fem prisområder"), ("Score model combinations", "Beregn resultat modellkombinasjoner"),
         ("Score model portfolios", "Beregn resultat modellporteføljer"), ("Score shadow CatBoost", "Beregn resultat skygge-CatBoost"),
         ("Shadow CatBoost", "Skygge-CatBoost"), ("Update five balancing areas", "Oppdater balansemarkedet for fem prisområder"),
         ("Update five weather stations", "Oppdater fem værstasjoner"), ("Refresh NO2 auction archive", "Oppdater auksjonsarkivet for NO2"),
         ("Issue OLS reference", "Utstedelse OLS-referanse"), ("Extend OLS reference replay", "Utvid tilbakeregningen av OLS-referansen"),
         ("Issue research models", "Utstedelse forskningsmodeller"), ("Extend research model replay", "Utvid tilbakeregningen av forskningsmodellene")]
NOTICES = [("Provider unavailable", "Leverandør utilgjengelig"), ("Provider HTTP", "Leverandør HTTP"), (" calibrated: ", " kalibrert: "),
           (" official: ", " offisiell: "), (" aifs: ", " ECMWF AIFS: "), ("24-hour inputs due after noon UTC", "24-timersvarselet kommer etter kl. 12 UTC"),
           ("D+1 recording window expired", "fristen for morgendagens varsel er passert")]
SOURCES = {"NVE reservoir inventory": "NVE magasinstatistikk", "Elhub generation and end-use demand": "Elhub produksjon og sluttforbruk",
           "MET Norway point forecasts": "Meteorologisk institutt punktvarsler", "NO2 day-ahead auction archive": "Auksjonsarkiv for døgnmarkedet i NO2",
           "eSett settlement-implied area references": "eSett områdereferanser utledet av avregningen",
           "Energinet physical Skagerrak flow": "Energinet fysisk flyt i Skagerrak", "Statnett national operating figures": "Statnett nasjonale driftstall",
           "Norwegian and Nordic market release": "Norsk og nordisk markedsrapport", "Statistics Norway electricity balance": "SSB kraftbalanse",
           "Statistics Norway household and business prices": "SSB priser for husholdninger og bedrifter",
           "Swedish-Norwegian bilateral electricity flow": "Kraftflyt mellom Sverige og Norge"}
CADENCES = {"Weekly": "Ukentlig", "Daily": "Daglig", "Several issues per day": "Flere utgaver per døgn", "Day-ahead auction": "Døgnmarkedsauksjon",
            "Daily, subject to settlement revisions": "Daglig, med forbehold om revisjoner i avregningen",
            "Five-minute samples through the last complete day": "Målinger hvert femte minutt til og med siste hele døgn",
            "Daily metering, weekly NVE and monthly Eurostat": "Daglig måling, ukentlig NVE og månedlig Eurostat",
            "Monthly": "Månedlig", "Quarterly": "Kvartalsvis"}


def step_label(name):
    for en, nb in STEPS:
        if name.startswith(en):
            rest = name[len(en):].strip()
            return nb + (" " + day(rest) if rest else "")
    return name


def notice_label(text):
    for en, nb in NOTICES:
        text = text.replace(en, nb)
    return text


def chip(status):
    label = STATUS.get(status,status.capitalize())
    warn = ' partial' if status in ("awaiting-release","retained","partial","unavailable","failed","timeout","cutoff-passed") else ''
    return f'<span class="status-chip{warn}">{e(label)}</span>'


def source_dates():
    path = DATA / 'fundamentals-status.json'
    if not path.exists():
        return card("Datoer for markedskilder", "<p>Venter på første kontroll av markedsdata.</p>")
    docs = read(path.name)
    rows = []
    sources = list(docs["sources"])
    statistics = DATA / 'official-statistics-status.json'
    if statistics.exists():
        sources.extend(read(statistics.name)["sources"])
    for r in sources:
        period = r.get("period") or "Ikke tilgjengelig"
        rows.append([href(SOURCES.get(r["name"],r["name"]),r["source"],"textlink",True), e(CADENCES.get(r["cadence"],r["cadence"])),e(period),
                     e(oslo_time(r.get("lastSuccessfulCheck"))),chip(r["status"])])
    regional_path = DATA / "regional-daily-status.json"
    if regional_path.exists():
        hist = read(regional_path.name)
        rows.append([href("eSett · prishistorikk for fem prisområder", "/data/regional-daily-status.json"), "Daglig",
                     e(day(hist["lastCompleteDay"])), e(oslo_time(hist.get("lastSuccessfulSourceCheckAt"))),
                     chip({"current":"ok","source_unavailable":"retained"}.get(hist["status"],hist["status"]))])
    note = ('<p class="hint rule">Kildeperioden er perioden tallene gjelder for. En kontroll kan lykkes selv om leverandøren fortsatt forbereder neste utgivelse.</p>'
            + linkrow([('Kildekvitteringer og leverandørdetaljer','/data/fundamentals-status.json'),('Offisielle statistikkutgivelser','/data/official-statistics-status.json'),('Tilgjengelige dataserier','/data/')]))
    return table(['Kilde','Publiseringsfrekvens','Kildeperiode','Siste vellykkede kontroll','Status'],rows,'update-dates',True)+note


def update_page(live, regional):
    paths = sorted((DATA/'runs').glob('*.json'),reverse=True)
    history = [(p.name, json.loads(p.read_bytes())) for p in paths]
    latest = history[0][1] if history else {}
    scheduled = next((r for _,r in history if r["operator"]=="scheduled"),None)
    intro = head("Daglige oppdateringer.", "Se når modellene ble kjørt og hvor ferske datakildene er.")
    timing = ("Siste automatiske kjøring · " + oslo_time(scheduled["finishedAt"]) if scheduled else
              "Første automatiske kjøring venter")
    badge = chip(scheduled["status"]) if scheduled else ""
    status = ('<div class="card ops-banner"><div><h2>Automatisk oppdatering</h2>'
              '<p class="ops-time">Daglig kl. 19.15 <small>norsk tid</small></p></div>'
              '<div>' + badge + '<p class="hint">' + e(timing) + '</p></div></div>')
    schedule = ""
    if latest:
        schedule = '<p class="hint space" data-desk-checked="' + e(latest["finishedAt"]) + '">Siste publiserte kontroll · ' + e(oslo_time(latest["finishedAt"])) + '</p>'
    forecast = live["latest"]
    weather = read("weather-forward.json")
    balance = read("balancing.json")
    weather_time = max((f["target_at"] for zone in weather["latest"].values() for f in zone.values()),default=None)
    regional_issue = regional["records"][-1]
    extra = regional_issue["additional"]
    model_rows = [
        [href("LASSO, XGBoost, LightGBM og NBEATSx","/forecasts/"), e(day(regional_issue["target"])+" levering"), e(oslo_time(regional_issue["issuedAt"]))],
        [href("Quantile forest, Chronos-Bolt og Nordic MLP",LIVE_RESULTS), e(day(regional_issue["target"])+" levering"), e(oslo_time(extra["origin"])) if extra else "Venter på utstedelse"],
        [href("Timesstudie for NO2","/forecasts/no2/#hourly-study"),e(day(forecast["date"])+" levering") if forecast else "Venter på utstedelse",e(oslo_time(forecast["issuedAt"])) if forecast else "Venter"],
        [href("Værverifisering","/weather/forward/"),e(day(weather_time)+" målepunkt"),e(oslo_time(weather["updated_at"]))],
        [href("Avregning av ubalanse","/market/balancing/"),e(day(balance["latest_complete_date"])+" komplett prisdøgn"),e(oslo_time(balance["as_of_utc"]))]]
    combination=read("combination-scorecard.json")["records"]
    if combination:
        trial=combination[-1]
        model_rows.insert(2,[href("Modellkombinasjoner","/forecasts/model-portfolios/#combinations"),
                             e(day(trial["target"])+" levering"),e(oslo_time(trial["issuedAt"]))])
    runs=[]
    for name,r in history[:30]:
        steps = ''.join('<li>'+e(step_label(step["step"]))+' · '+e(STATUS.get(step["status"],step["status"]))+'</li>' for step in r["steps"])
        detail = ('<details class="inline-note"><summary>Se kontroller</summary><ul>'+steps+'</ul>'+href('Opprinnelig kvittering for kjøringen','/data/runs/'+name)+'</details>')
        runs.append([e(oslo_time(r["finishedAt"])),e(OPERATORS.get(r["operator"],r["operator"].title())),chip(r["status"]),detail])
    body = (intro+status+schedule
            +'<div class="space">'+card("Datoer for modeller og avregning",table(["Prognose","Siste levering eller mål","Utstedelse eller kontroll"],model_rows,'update-dates',True)+
                        (disclosure("Tilgjengelighet for værdata",'<ul>'+''.join('<li>'+e(notice_label(note))+'</li>' for note in weather["notices"])+'</ul>') if weather["notices"] else ""))+'</div>'
            +disclosure("Datoer for markedskilder",source_dates())
            +disclosure("Kvitteringer for kjøringer · siste 30 kontroller",table(["Ferdig, norsk tid","Utløst av","Resultat","Dokumentasjon"],runs,"update-dates",True))
            +disclosure("Les mer om tidspunkter og historisk forskning",
                '<p>Leverandørenes datoer kan avvike med timer, dager eller måneder. Inndata som feiler beholder siste brukbare versjon. Ukentlige magasintall, månedlig statistikk og den daterte Excel-arbeidsboken beholder sine referanseperioder.</p>'
                '<p>Treningsutvalgene og backtestene er låst slik at de kan gjentas. Nye prognoser og de kontrollerte utfallene deres samles i egne registre.</p>'
                +linkrow([("Kildekatalog","/data/"),("Prognoseregister","/forecasts/")])))
    full('/updates/','Daglige oppdateringer og ferske datakilder','Daglige oppdateringer av modeller for det norske kraftmarkedet, utgivelsesdatoer for data, kildekontroller og arkiverte kvitteringer for kjøringer.','<div class="wrap content">'+body+'</div>')


