"""Five-area balancing dashboard and forward weather records."""
from ui import *


def short_utc(stamp):
    return str(stamp)[:16].replace("T", " ")


def balance_pages():
    data = read("balancing.json")
    latest = data["latest_day"]
    window = data["window"]
    source = data["source"]
    risk = data["risk"]
    historical = risk["historical"]
    prospective = risk.get("previously_issued",[])
    forecast = risk["future"]
    for zone, area in ZONES.items():
        item = latest["zones"][zone]
        values = item["metrics"]
        zone_compare = table(["Prisområde","Gjennomsnittlig differanse EUR/MWh","Gjennomsnittlig absolutt differanse","Kvarter ≥ 50 EUR/MWh","Opp","Ned"],
            [[name,snum(row["metrics"]["mean_spread_eur_mwh"],2),snum(row["metrics"]["mean_abs_spread_eur_mwh"],2),
              row["metrics"]["large_spread_quarters"],
              row["metrics"]["direction_quarters"].get("up",0),row["metrics"]["direction_quarters"].get("down",0)] for name,row in latest["zones"].items()])
        dst = latest["utc"]
        rows = [[short_utc(t),a,b] for t,a,b in zip(dst,item["imbalance_eur_mwh"],item["day_ahead_reference_eur_mwh"],strict=True)]
        flow = chart("imbalance-day","Avregning mot døgnmarkedsreferansen","Kvartersvise eSett-resultater for siste komplette lokale driftsdøgn. Tidspunktene i figuren er i UTC.",rows,
                     [("Ubalanseavregning",CORAL),("Døgnmarkedsreferanse",GREEN)],"EUR/MWh",downloads="/data/balancing.csv")
        history_rows = [[d["date"],d["zones"][zone]["mean_abs_spread_eur_mwh"],d["zones"][zone]["volume_weighted_mean_abs_spread_eur_mwh"]] for d in data["daily"]]
        history_plot = chart("imbalance-history","Ubalanseeksponering over tid","Gjennomsnittlig absolutt differanse per kvarter og gjennomsnittet vektet etter rapportert avregnet MWh.",history_rows,
                             [("Tidsvektet",DARKBLUE),("MWh-vektet",CORAL)],"EUR/MWh",[("30 d",30),("Hele perioden",len(history_rows))],30,"/data/balancing.csv")
        proj = forecast["zones"].get(zone)
        if proj:
            probabilities = [[short_utc(t),p*100,proj["baseline_probability"]*100] for t,p in zip(forecast["utc"],proj["probability"],strict=True)]
            forecast_plot = chart("imbalance-risk","Sannsynlighet for en differanse på 50 EUR/MWh eller mer","Neste 24 timer fra "+short_utc(forecast["issued_utc"])+" UTC. Sannsynligheten gjelder begge retninger.",probabilities,
                                  [("Prisområde og klokketime",CORAL),("Referanse kun for prisområde",GREEN)],"% sannsynlighet",downloads="/data/balancing.json")
        else:
            forecast_plot = card("Sannsynlighetsprognose","<p>Modellen venter på nok fullførte treningsdøgn for dette prisområdet.</p>")
        s = historical["zones"][zone]
        replay = card("Historisk kontroll av sannsynlighetene",pairs([("Kvarter vurdert",snum(s["n"],0)),
             ("Hendelser",snum(s["events"],0)),("Brier-skår",snum(s["brier"],4)),("Referanse kun for prisområde",snum(s["baseline_brier"],4)),
             ("Relativ Brier-forbedring",snum(s["brier_skill"]*100,2)+"%" if s["brier_skill"] is not None else "Venter")])
             +linkrow([("Alle sannsynligheter og utfall","/data/balancing-risk.csv")]),"Tidligere data trener hvert estimat. Den tilbakeskuende vurderingen sammenligner begge metodene på de samme intervallene.")
        n = stats([("Gjennomsnittlig ubalansepris",snum(values["mean_imbalance_eur_mwh"],2),"EUR/MWh",day(latest["date"])),
                   ("Absolutt differanse",snum(values["mean_abs_spread_eur_mwh"],2),"EUR/MWh","Gjennomsnittlig avvik fra døgnmarkedsreferansen"),
                   ("Kvarter med stor differanse",str(values["large_spread_quarters"]),"av "+str(values["expected_quarters"]),"Absolutt differanse på minst 50 EUR/MWh"),
                   ("Siste komplette volum",day(data["latest_complete_volume_date"]),"","Alle fem prisområder")])
        nav = '<div class="zones" aria-label="Velg prisområde for balansemarkedet">'+''.join(
            f'<a href="/market/balancing/{z.lower()}/"'+(' aria-current="page"' if z==zone else '')+f'>{z}</a>' for z in ZONES)+'</div>'
        body=head(zone+" ubalansepriser.","Følg hva de balanseansvarlige ble avregnet for etter levering, målt mot døgnmarkedsreferansen i hvert prisområde.")
        body+='<div class="subbar">'+nav+'<p class="hint">Hentet '+short_utc(data["as_of_utc"])+' UTC · eSett</p></div>'+n+flow
        body+=major("Eksponering per prisområde","Alle tall gjelder det samme fullførte lokale driftsdøgnet.")+card("Sammenligning av prisområdene samme døgn",zone_compare+linkrow([("eSetts prisportal",source["price_table"]),("Kildevilkår (CC0)",source["terms"])]))
        body+='<div class="space">'+history_plot+'</div>'+major("Risikomodell for balansemarkedet","En enkel døgnlig referanse anslår hvor ofte ubalansedifferansen overstiger terskelen, per prisområde og klokketime i Oslo.")
        body+='<div class="start-grid">'+forecast_plot+replay+'</div>'
        if not prospective:
            body+='<p class="hint space">Den første løpende risikoprognosen venter på avregning. Den vurderes separat når de nødvendige kvarterene er tilgjengelige.</p>'
        else:
            body+=linkrow([('Tidligere risikoprognoser og utfall','/data/balancing.json')])
        body+=major("Omfang av avregningsdata")+card("Publiserte pris- og volumversjoner",'<p>eSett rapporterer avregningspriser, retning og målt ubalanse. Volumet kommer etter prisene. Manglende volum vises som ikke tilgjengelig. Brutto avregnet MWh kan inneholde motstridende eksponeringer og avviker fra aktivert mFRR-energi.</p>'
            +pairs([("Prisdekning",snum(window["price_area_quarters"],0)+" prisområdekvarter"),("Samsvarende volum",snum(window["volume_area_quarters"],0)+" prisområdekvarter"),("Arkivperiode",day(window["from"])+" til "+day(window["through"]))])
            +linkrow([("Last ned alle avregningsdata","/data/balancing.csv"),("Maskinlesbart utdrag","/data/balancing.json"),("Statnetts beskrivelse av mFRR-markedet","https://www.statnett.no/en/for-stakeholders-in-the-power-industry/news-for-the-power-industry/confirmation-of-mfrr-eam-go-live-march-4th-2025/")]))
        full(f"/market/balancing/{zone.lower()}/", area + ": ubalanseavregning og risiko i balansemarkedet",
             "Ubalansepriser per kvarter, avregningsdifferanser og risikoanslag for " + zone + ".",
             '<div class="wrap content">' + body + '</div>', "Market")
    description = "Sammenlign ubalansepriser med døgnmarkedsreferansen i alle fem norske prisområder."
    regions = []
    for zone, area in ZONES.items():
        m = latest["zones"][zone]["metrics"]
        regions.append([href(zone + " · " + area, f"/market/balancing/{zone.lower()}/"),
                        snum(m["mean_imbalance_eur_mwh"], 2), snum(m["mean_day_ahead_reference_eur_mwh"], 2),
                        snum(m["mean_abs_spread_eur_mwh"], 2)])
    summary = (head("Norske priser i balansemarkedet.", description) +
               card("Avregning per prisområde", table(["Prisområde", "Ubalanse", "Døgnmarked", "Gjennomsnittlig absolutt differanse"], regions, safe=True),
                    day(data["latest_complete_date"]) + " · EUR/MWh · eSett") +
               disclosure("Avregningsdata og metode", "<p>Alle prisområder bruker samme lokale driftsdøgn. Differansen er forskjellen mellom ubalanseavregningen og døgnmarkedsreferansen.</p>" +
                          linkrow([("Last ned dataene", "/data/balancing.csv"), ("Utgivelsesdatoer", "/updates/")])))
    full("/market/balancing/", "Priser og avregning i det norske balansemarkedet", description,
         '<div class="wrap content">' + summary + '</div>', "Market")


WEATHER = {"aifs": "ECMWF AIFS", "calibrated": "Kalibrert", "official": "Offisiell", "temperature": "Temperatur", "wind": "Vind"}


def weather_forward_page():
    w = read("weather-forward.json")
    rows = []
    for zone, models in w["latest"].items():
        for name, f in models.items():
            rows.append([zone,e(f["location"]),e(WEATHER.get(name,name)),e(short_utc(f["target_at"])),snum(f["temperature_c"],2),
                        snum(f["wind_ms"],2),href("Original","/data/weather-forward/"+f["record_path"])])
    metrics = table(["Produkt","Variabel","Verifiserte tidspunkt","MAE","Par med vedvarende prognose","MAE for vedvarende prognose, samme par"],[
        [WEATHER.get(name,name),WEATHER.get(k,k),m["n"],snum(m["mae"],2),m["baseline_pairs"],snum(m["baseline_mae_paired"],2)]
        for name, fields in w["verification"].items() for k,m in fields.items()])
    records = table(["Prisområde","Stasjon","Prognose","Måltidspunkt i UTC","Temperatur °C","Vind m/s","Rådata"],rows,safe=True)
    recent = []
    for score in w["recent_scores"]:
        path=score.get("record_path")
        if path:
            recent.append([e(str(score.get("id",path))),href("Resultatfil (JSON)","/data/weather-forward/"+path)])
    proof=card("Siste verifiseringsfiler",table(["Prognoseobservasjon","Fil"],recent,safe=True) if recent else "<p>Venter på de første uavhengige stasjonsobservasjonene.</p>")
    totals=w["totals"]
    body=head("Prognoser for fem stasjoner.","Følg Meteorologisk institutts offisielle punktprognose, den fastlåste lokale korreksjonen og ECMWF AIFS Single. Hver utgivelse sammenlignes med uavhengige stasjonsobservasjoner etter hvert som de kommer.")
    body+=stats([("Arkiverte produkter",str(totals["issued_products"]),"poster","MET, kalibrert og AIFS"),("Temperatur verifisert",str(totals["scored_temperature"]),"tidspunkt","Samsvart med observasjon"),("Vind verifisert",str(totals["scored_wind"]),"tidspunkt","Samsvart med observasjon"),("Siste kjøring",short_utc(w["updated_at"])[-5:],"UTC",day(w["updated_at"]))])
    body+=card("Siste publiserte prognoser",records,"Stasjonsprognosene gjelder kl. 12.00 UTC. Hver originalpost viser dataversjon, utgivelsestidspunkt og kilde.").strip()
    body+=major("Prognosefeil","Temperatur og vind vurderes etter hvert som arkivet fra flyplassstasjonene blir tilgjengelig. Den historiske værstudien er separat.")
    body+='<div class="cols">'+card("Resultatkort for løpende prognoser",metrics)+proof+'</div>'+linkrow([("Last ned løpende værprognoser (JSON)","/data/weather-forward.json"),("Metoder for historisk vær","/weather/")])
    full("/weather/forward/","Verifiserte løpende værvarsler for Norge","Daterte utgivelser av prognoser fra Meteorologisk institutt og kalibrerte prognoser, flyplassobservasjoner og resultatkort for fem norske prisområder.",'<div class="wrap content">'+body+'</div>',"Weather")
