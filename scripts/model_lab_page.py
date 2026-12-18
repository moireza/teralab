"""Build the model portfolios and their public register from immutable releases."""
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from statistics import fmean
import sys

from ui import DATA, ROOT, ZONES, card, day, disclosure, e, embedded, full, head, href, linkrow, pairs, read, snum, table
from workspace import oslo_time
from individual_forecasts import attach_individuals, live_standing, point_table, single_history, skill_text, times
from procurement_view import procurement_view
from reference_page import interval_table, naive_reference, reference_card, reference_study
from research_page import research_models_page
from research.regional.combination_rules import ARCHITECTURES, CORE, LABELS, MODELS as INDIVIDUALS
sys.path.insert(0,str(ROOT))
from research.regional.lab_metrics import INCUMBENTS, LAB_MODELS, paper_day, summarize
from research.regional.lab_records import OSLO, bounds, counted, read_archive
from research.regional.procurement_figures import expected_shortfall
from nb_text import nb

PATH = "/forecasts/model-portfolios/"
MONTHNAMES = ("januar", "februar", "mars", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "desember")
RESEARCH = ROOT / "research/regional"
MODELS = ("ensemble", *LAB_MODELS)

def num(x, places=2):
    return "Venter" if x is None else snum(x, places)

def rate(v):
    return "Venter" if v is None else snum(100*v,1)+" %"

def register(regional, protocol):
    records, rows = read_archive(DATA/"model-lab", DATA/"regional")
    live_days = {r["target"] for r in records if counted(r)}
    summary = summarize([r for r in rows if r["date"] in live_days], (*LAB_MODELS, *INCUMBENTS), (*MODELS, *CORE))
    projected = {r["target"] for r in records}
    known = {r["target"] for r in regional["records"]}
    now = datetime.now(OSLO)
    start = date.fromisoformat(protocol["firstForwardTarget"])
    latest_closed = now.date() + timedelta(days=1 if now.hour >= 12 else 0)
    stop = max([latest_closed, start, *[date.fromisoformat(s) for s in known|projected]])
    missing = []
    for i in range((stop-start).days+1):
        target = start+timedelta(days=i)
        if target.isoformat() not in projected and bounds(target)[1] <= now:
            missing.append(target.isoformat())
    leader = []
    if summary["days"] >= protocol["score"]["liveMinimumDays"]:
        best = min(summary["overall"][m]["mae"] for m in MODELS)
        leader = [m for m in MODELS if summary["overall"][m]["mae"]==best]
    live = {"type":"prospective_model_comparison","unit":"EUR/MWh","records":records,
            "issuedDays":len(records),"settledDays":summary["days"],"missingAfterCutoff":missing,
            "leaderMinimumDays":protocol["score"]["liveMinimumDays"],"leaders":leader, **summary}
    (DATA/"model-lab-scorecard.json").write_text(json.dumps(live,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
    with (DATA/"model-lab-forward.csv").open("w", newline="") as dest:
        writer=csv.writer(dest)
        writer.writerow(["delivery","zone","model","issued_at","auction_cutoff","p10","point","p90","incumbent","observed",
                         "absolute_error","share_of_1MWh_job_in_NO1","issue_sha256","parent_sha256"])
        for rec in records:
            for zone in ZONES:
                actual=rec["actuals"].get(zone)
                for m, q in rec["zones"][zone].items():
                    writer.writerow([rec["target"],zone,m,rec["origin"],rec["cutoff"],q.get("p10"),q["p50"],q.get("p90"),
                                     rec["incumbent"][zone],actual,round(abs(q["p50"]-actual),5) if actual is not None else None,
                                     rec["paperShareNO1"][m],rec["sha256"],rec["parentSha256"]])
    return live

def bands(report, labels):
    scores=report["overall"]
    if not report["days"]:
        return "<p>Dekningen venter på første samsvarende avregning.</p>"
    return table(["Modell","Innenfor P10–P90","Gjennomsnittlig bredde · EUR/MWh","Pinball-tap"],
                 [[labels[m],rate(scores[m]["interval"]["coverage80"]),num(scores[m]["interval"]["meanWidth"]),
                   num(scores[m]["interval"]["meanPinball"])] for m in ("quantile_forest","chronos_bolt")])

def paper(report, labels, live_records=None):
    titles={**labels,"fixedNO1":"Alltid NO1","fixedNO2":"Alltid NO2","flat":"Jevn fordeling"}
    if not report["days"]: return "<p>Besparelsene fremover starter med første avregnede levering.</p>"
    headers = ["Disponeringsregel","Brutto besparelse · EUR","Netto besparelse · EUR","Besparelse på regningen","Netto · EUR/MWh","Dager med besparelse"]
    if live_records is not None:
        matched = [{z: {"actual": r["actuals"][z], "points": r["zones"][z]} for z in ("NO1","NO2")}
                   for r in live_records if counted(r)]
        if len(matched) != report["days"]:
            raise ValueError("Innkjøp fremover trenger de samme samsvarende leveringene som det løpende resultatkortet")
        headers.append("95 % ES · EUR/MWh")
    rows = []
    for m in (*INDIVIDUALS,"fixedNO1","fixedNO2","flat"):
        s = report["paper"][m]
        bill = s["flatBillEUR"]
        row = [titles[m],num(s["grossEUR"]),num(s["netEUR"]),num(100*s["netEUR"]/bill)+" %" if bill>0 else "Udefinert",
               num(s["netPerMWh"]),rate(s["winRate"]) if m!="flat" else "Referanse"]
        if live_records is not None:
            row.append(num(expected_shortfall([paper_day(d, m)["net"] for d in matched])))
        rows.append(row)
    note = (f'<p class="hint">{len(matched)} avregnede dager · De 5 prosent verste dagene tilsvarer {num(len(matched)*0.05)} dager.</p>'
            if live_records is not None else "")
    return table(headers, rows) + note

def error_figure(labels):
    grid=read("individual-months.json")
    first="lasso"
    alt="Gjennomsnittlig absoluttfeil per leveringsmåned og norsk prisområde for "
    options=''.join(f'<option value="{m}">{e(labels[m])}</option>' for m in INDIVIDUALS)
    vals=grid["models"][first]["mae"]
    rows=[[month, str(days), *[num(value) for value in vals[i]]]
          for i,(month,days) in enumerate(zip(grid["months"],grid["daysPerMonth"],strict=True))]
    table_html=table(["Måned","Dager",*ZONES],rows)
    figures = []
    for model in INDIVIDUALS:
        image = f'/assets/model-error-{model}.png'
        figures.append(f'<figure class="lab-figure lab-chart" data-model="{model}"><noscript><img src="{image}" width="1250" height="700" '
                      f'loading="lazy" decoding="async" alt="{e(alt+labels[model])}."></noscript>'
                      f'<figcaption>{e(labels[model])}</figcaption></figure>')
    control = ('<label class="select-label lab-picker" id="lab-figure-control" hidden>Modell '
               '<select id="lab-figure-select">'+options+'</select></label>')
    return ('<p class="hint lab-hint" hidden>Dra i et panel for å vri alle sju. Pek på en søyle for å se verdien, eller velg et panel for å liste månedene.</p>'
            '<div class="model-atlas">'+''.join(figures)+'</div>'
            +disclosure("Månedsverdier",control+'<div id="lab-month-table">'+table_html+'</div>'
                        +href("Alle modeller og måneder","/data/individual-months.json"))
            +'<script type="application/json" id="lab-figure-data">'+embedded(grid)+'</script>'
            +'<script defer src="/assets/model-lab.js"></script>')


def model_profiles(protocol):
    window, minimum = protocol["window"], protocol["score"]["liveMinimumDays"]
    stages = pairs([
        ("Frister for inndata", f'eSett {window["regionalContextDays"]} d til D−{window["settlementLagDays"]} · '
                          f'NO2-anker {window["anchorContextDays"]} d til D−{window["anchorLagDays"]} · Leveringskalender'),
        ("Prognose låst", "Før kl. 12.00 på D−1 · Tidsstempel og hasher av inndata"),
        ("Avregning", "Første komplette eSett-priser · Lik vekt for alle prisområder"),
        ("Løpende leder", f"Lavest MAE over minst {minimum} samsvarende dager")])
    return ('<p class="hint">NO1–NO5 · Døgnmiddel for kraftpris · D er leveringsdøgnet i norsk tid</p>'
            + table(["Modell", "Arkitektur", "Spesifikasjon"],
                    [[LABELS[m], architecture, spec] for m, (_, architecture, spec) in ARCHITECTURES.items()])
            + stages)


def skill_figure(test):
    """Pooled and local skill with paired bootstrap intervals, drawn in the page."""
    data = json.loads((RESEARCH/"historical-skill.json").read_text(encoding="utf-8"))
    if (data["from"], data["through"], data["days"]) != (test["from"], test["through"], test["days"]):
        raise ValueError("Tabellen med historisk treffsikkerhet må samsvare med den senere testperioden")
    image = "/assets/regional-historical-accuracy"
    return ('<figure class="lab-figure lab-chart" id="skill-chart"><noscript><picture>'
            f'<source media="(max-width: 600px)" srcset="{image}-narrow.svg" width="390" height="616">'
            f'<img src="{image}.svg" width="860" height="566" loading="lazy" decoding="async" '
            'alt="Prosentvis reduksjon i gjennomsnittlig absoluttfeil mot referansen på utstedelsestidspunktet, med parvise 95 %-intervaller og resultater for NO1 til NO5.">'
            '</picture></noscript><script type="application/json" class="lab-data">' + embedded(data) + '</script>'
            '<figcaption>Positiv forbedring betyr lavere feil enn referansen på utstedelsestidspunktet. Strekene er parvise 95 %-intervaller '
            f'fra {snum(data["draws"],0)} trekninger av blokker på {data["blockDays"]} dager. Prisene for forrige dag hentes inn etter leveringen.</figcaption></figure>')


def signed(value):
    return ("+" if value > 0 else "") + num(value)


def combinations_panel(study, forward):
    scores=study["test"]["models"]
    policy=study["policy"]
    overall, selection, later = study["all"], study["selection"], study["test"]
    if date.fromisoformat(later["from"]) - date.fromisoformat(selection["through"]) != timedelta(days=policy["embargoDays"]+1):
        raise ValueError("Sperrefristen må skille utvalgsperioden fra den senere perioden")
    def names(members):
        return ", ".join(LABELS[m] for m in members)
    def span(period):
        return f'{day(period["from"])} til {day(period["through"])} · {period["days"]} dager'
    titles={**LABELS,"ensemble":"Opprinnelig gjennomsnitt av fire modeller","fixed":"Valgt fast gjennomsnitt","byRange":"Regel etter prisspenn"}
    rows=[[titles["ensemble"],names(CORE),num(scores["ensemble"]["mae"])],
          [titles["fixed"],names(policy["fixed"]),num(scores["fixed"]["mae"])],
          [titles["byRange"],"Velger en gruppe ut fra siste prisspenn i NO2",num(scores["byRange"]["mae"])]]
    paired=[]
    for key,c in study["comparisons"].items():
        period,label=(overall,"Hele perioden") if key.endswith("Full") else (later,"Senere test")
        model,reference=period["models"][c["model"]]["mae"],period["models"][c["reference"]]["mae"]
        if abs(reference-model-c["gain"])>0.0001:
            raise ValueError(f"Sammenligningen {key} samsvarer ikke med feilene for {label.lower()}")
        against=titles[c["reference"]]+(" (beste enkeltmodell i utvalget)" if c["reference"]==study["bySize"][0]["members"][0] else "")
        paired.append([titles[c["model"]],against,label,num(model),num(reference),signed(c["gain"]),
                       num(c["interval95"][0])+" to "+num(c["interval95"][1])])
    straddle=study["whyAverage"]
    body=(f'<p>Et gjennomsnitt gir hver prognose som er med, samme vekt, så for høye og for lave bom kan oppveie hverandre. De fire opprinnelige estimatene '
          f'lå på hver sin side av utfallet i {snum(straddle["straddledAreaDays"],0)} av {snum(straddle["areaDays"],0)} områdedøgn.</p>'
          +f'<h3>Senere test · {e(span(later))}</h3>'
          +table(["Kombinasjon","Medlemmer eller regel","MAE · EUR/MWh"],rows)
          +"<h3>Parvise sammenligninger</h3>"
          +table(["Prognose","Referanse","Periode","MAE","MAE for referansen","Gevinst","95 %-intervall"],paired)
          +f'<p class="hint">Verdiene er i EUR/MWh. Hele perioden: {e(span(overall))}. '
           'Gevinst er feilen til referansen minus feilen til den navngitte prognosen, så en positiv verdi favoriserer den navngitte prognosen. '
           "Intervallene trekker på nytt sju sammenhengende dager med de fem prisområdene samlet, og gjelder bare for den navngitte sammenligningen.</p>")
    threshold=num(policy["thresholdEURMWh"])+" EUR/MWh"
    selection=(pairs([("Kandidater",f'{policy["candidates"]} ikke-tomme grupper av de {len(INDIVIDUALS)} modellene'),
                      ("Utvalg",span(selection)),
                      ("Sperrefrist",f'{policy["embargoDays"]} dager, slik at alle utfall i utvalget var kjent'),
                      ("Senere test",span(later)+" · regler låst"),
                      ("Regel",nb(policy["selection"])),
                      ("Vekter",nb(policy["weights"])),
                      (f"Spenn på eller under {threshold}",names(policy["low"])),
                      (f"Spenn over {threshold}",names(policy["high"])),
                      ("Dager med stort spenn",f'{selection["highDays"]} av {selection["days"]} i utvalget · {later["highDays"]} av {later["days"]} senere')])
               +'<p class="hint">Signal for spenn: '+e(nb(policy["signal"]))+"</p>"
               +table(["Antall modeller","Beste gruppe i utvalget","MAE senere · EUR/MWh"],
                      [[g["size"],names(g["members"]),num(g["testMAE"])] for g in study["bySize"]])
               +'<p class="hint">Den senere perioden var allerede offentlig og dekker deler av en sesongsyklus.</p>'
               +linkrow([(f'Alle {policy["candidates"]} gruppene',"/data/combination-subsets.csv"),("Alle senere prediksjoner","/data/combination-test-decisions.csv"),
                         ("Utvalgsregler","/data/combination-policy-v2.json")]))
    body+=disclosure("Utvalgsdatoer, gruppestørrelser og regimer",selection)
    if forward["records"]:
        r=forward["records"][-1]
        body+='<h3>Test fremover</h3><p class="hint">Utstedt '+e(oslo_time(r["issuedAt"]))+" for levering "+e(day(r["target"]))+".</p>"
        body+=table(["Kombinasjon · EUR/MWh",*ZONES],[[t,*[num(r["zones"][z][m]) for z in ZONES]]
                  for m,t in ((k,titles[k]) for k in ("fixed","byRange"))])
        if forward["settledDays"]:
            body+=table(["Regel fremover","Områdedøgn","MAE · EUR/MWh","Seire mot opprinnelig gjennomsnitt"],
                        [[t,forward["models"][m]["areaDays"],num(forward["models"][m]["mae"]),forward["models"][m]["winsVsOriginal"]]
                         for m,t in ((k,titles[k]) for k in ("fixed","byRange"))])
        else:
            body+='<p class="hint">Venter på det første verifiserte utfallet for kombinasjonene.</p>'
        body+=linkrow([("Datert kombinasjonsprognose",r["forecastPath"]),("Alle resultater fremover","/data/combination-scorecard.json")])
    if forward["missedAfterCutoff"]:
        body+='<p class="hint">Manglende utgaver · '+e(", ".join(forward["missedAfterCutoff"]))+"</p>"
    return disclosure("Hjelper kombinasjoner av modeller?",body,anchor="combinations")

def live_results(individual, lab):
    records = lab["records"]
    title, detail = live_standing(individual)
    body = f"<p><strong>{e(title)}</strong> · {e(detail)}</p>" if individual["leaders"] else f"<p>{e(detail)}</p>"
    if individual["settledDays"]:
        scores = individual["accuracy"]
        order = sorted(INDIVIDUALS, key=lambda m: scores[m]["mae"]) if individual["leaders"] else INDIVIDUALS
        # The standard naive forecast on the settled area-days where its input price exists, recovered after delivery.
        naive = naive_reference()
        shared = [(r, z, naive[r["target"], z]) for r in individual["records"] if counted(r) for z in ZONES if (r["target"], z) in naive]
        naive_mae = fmean(abs(v - r["actuals"][z]) for r, z, v in shared) if shared else None
        rows = []
        for model in order:
            reference = individual["againstPreviousDay"][model]
            wins = f'{rate(reference["winRate"])} ({reference["wins"]}/{reference["areaDays"]})' if reference["areaDays"] else "Venter"
            rows.append([LABELS[model], skill_text(scores[model]["mae"], lab["overall"]["availableBaseline"]["mae"]),
                         skill_text(reference["mae"], lab["againstPreviousDay"]["previousDayMarket"]["mae"]),
                         skill_text(fmean(abs(r["zones"][z][model] - r["actuals"][z]) for r, z, _ in shared), naive_mae) if naive_mae else "Venter",
                         num(scores[model]["mae"]), wins])
        body += table(["Enkeltmodell", "Forbedring mot utstedelsestidspunkt", "Forbedring mot forrige dag", "Forbedring mot naiv referanse",
                       "MAE · EUR/MWh", "Nærmere enn forrige dag"], rows)
        body += (f'<p class="hint">Lik vekt over {individual["areaDays"]} områdedøgn. '
                 f'Referansen for forrige dag dekker {lab["againstPreviousDay"]["previousDayMarket"]["areaDays"]} av dem, og naiv referanse {len(shared)}. '
                 'Naiv referanse er lokal pris i går for tirsdag til fredag og samme dag uken før ellers, hentet fra eSett i ettertid.</p>')
        body += disclosure("Feil per prisområde", table(["MAE · EUR/MWh", *ZONES],
            [[LABELS[m], *[num(individual["byArea"][z][m]) for z in ZONES]] for m in order]))
        settled = [r for r in individual["records"] if counted(r)]
        daily = [[day(r["target"]), *[num(fmean(abs(r["zones"][z][m] - r["actuals"][z]) for z in ZONES))
                                      for m in INDIVIDUALS]] for r in reversed(settled[-14:])]
        body += disclosure("Feil per leveringsdøgn", "<p>Gjennomsnittlig absoluttfeil over de fem prisområdene, i EUR/MWh. Siste 14 avregnede dager.</p>"
            + table(["Levering", *[LABELS[m] for m in INDIVIDUALS]], daily)
            + href("Last ned hele dagsloggen", "/data/individual-price-forecasts.csv"))
    elif records:
        body += "<p>Første avregningskontroll fra " + day(date.fromisoformat(records[0]["target"]) + timedelta(days=1)) + ", når alle fem utfallene er tilgjengelige.</p>"
    else:
        body += "<p>Venter på den første komplette modellutgivelsen.</p>"
    links = [("Resultatkort for enkeltmodeller", "/data/individual-price-scorecard.json"), ("Åpne regnearket", "/downloads/TeraLab.xlsx")]
    body += disclosure("Daterte bevis", table(["Levering", "Delutgivelser", "Utfall"], [
        [day(r["target"]), href("De fire opprinnelige", "/data/regional/"+r["target"]+".regional.forecast.json") + " · " + href("De tre tilleggsmodellene", r["forecastPath"]),
         href("Avregning", r["scorePath"]) if r["scorePath"] else "Venter"] for r in reversed(records[-12:])], safe=True) + linkrow(links))
    if individual["missedAfterCutoff"]:
        body += "<p>Mistet etter fristen · " + e(", ".join(individual["missedAfterCutoff"])) + "</p>"
    body += ('<p class="hint">Modellene fikk nye innstillinger fra versjon 2: ny trening hver dag, ferskere priser og asinh-skala. '
             'Tellingen over starter derfor med de første prognosene fra versjon 2. Eldre prognoser står i dagsloggen.</p>')
    count = individual["completeDays"]
    caption = f'{count} {"komplett utgivelse" if count == 1 else "komplette utgivelser"} · {individual["settledDays"]} avregnet'
    return card("Løpende resultater", body, caption, anchor="live-results")


def model_lab_page(regional):
    protocol=json.loads((RESEARCH/"lab_protocol.json").read_text())
    for source,dest in (("lab_protocol.json","model-lab-protocol.json"),("MODEL-LAB.md","model-lab-method.md"),
                        ("COMBINATIONS.md","model-comparison-method.md")):
        (DATA/dest).write_bytes((RESEARCH/source).read_bytes())
    legacy=read("model-lab-study.json")
    study=read("model-combinations.json")
    lab=register(regional,protocol)
    individual, forward=attach_individuals(regional,lab)
    current=regional["records"][-1]
    records=lab["records"]
    menu = '<nav class="toolnav" aria-label="Deler av modellporteføljen">' + ''.join(
        href(label, "#" + anchor, "pill") for label, anchor in (
            ("Modellprofiler","forecast-method"), ("Løpende resultater","live-results"),
            ("Historisk nøyaktighet","historical-accuracy"), ("Innkjøpsrisiko","procurement-risk"))) + '</nav>'
    method = model_profiles(protocol)
    parts=[head("Modellporteføljer.","Modellene våre anslår døgnprisen i engrosmarkedet i hvert norske prisområde."), menu,
           card("Levering "+day(current["target"]),point_table(current)
                +disclosure("Utstedelsestider og kildefiler",times(current)+linkrow([("Modell-CSV","/data/individual-price-forecasts.csv"),
                          ("Opprinnelig modellutgivelse",current["forecastPath"])]+([("Tilleggsmodeller",current["additional"]["forecastPath"])] if current["additional"] else []))),
                "Døgnmiddel · EUR/MWh"),
           card("Modellprofiler",method+linkrow([("Modellspesifikasjoner","/data/model-lab-method.md"),
                ("Åpen modellkatalog","/research/open-models/#price")]),anchor="forecast-method")]
    parts.append(live_results(individual, lab))
    later = study["test"]
    accuracy = skill_figure(later)
    parts.append(card("Historisk nøyaktighet",accuracy+single_history(study)
        +"<p class='hint'>Forbedring er den prosentvise reduksjonen i gjennomsnittlig absoluttfeil mot den navngitte referansen. "
         "Positive verdier betyr mindre feil. Lokal pris for forrige dag hentes inn etter leveringen. MAE er i EUR/MWh.</p>"
        +linkrow([("Samsvarende prognoser og utfall","/data/combination-test-decisions.csv"),
                  ("Metode for relativ MAE","https://doi.org/10.1016/j.apenergy.2021.116983")]),
        f'{day(later["from"])} to {day(later["through"])} · {later["days"]} samsvarende dager · Fem prisområder',
        anchor="historical-accuracy"))
    reference = reference_study(individual, later)
    parts.append(reference_card(reference))
    research_models_page(individual)
    details=table(["Enkeltmodell",*ZONES],[[LABELS[m],*[num(study["test"]["models"][m]["zones"][z]) for z in ZONES]]
                                               for m in INDIVIDUALS])
    wins=study["test"]["models"]
    details+=table(["Senere test","Seire mot forrige dag","Uavgjort","Områdedøgn"],[[LABELS[m],wins[m]["wins"],wins[m]["ties"],wins[m]["areaDays"]] for m in INDIVIDUALS])
    details+="<p>En seier betyr strengt mindre absoluttfeil enn forrige lokale pris. Alle samsvarende områdedøgn teller, også uavgjort.</p>"
    parts.append(disclosure("Senere resultater per modell og prisområde",details+linkrow([
        ("Alle historiske prognoser","/data/model-lab-backtest.csv.gz")]),anchor="area-errors"))
    parts.append(combinations_panel(study, forward))
    risk="<p>P10 til P90 er et nominelt 80 %-intervall. Dekning teller hvor ofte prisene havner innenfor.</p>"
    if current["additional"]:
        risk+="<h3>Siste intervaller · EUR/MWh</h3>"+table(["Prisområde","Kvantilskog","Forankret Chronos-Bolt"],
              [[z,*[num(q["p10"])+" til "+num(q["p90"]) for m in ("quantile_forest","chronos_bolt")
                      for q in [current["additional"]["zones"][z][m]]]] for z in ZONES])
    parts.append(disclosure("Hvor pålitelige er prisintervallene?",risk+"<h3>Historisk</h3>"+bands(legacy,LABELS)+interval_table(reference)+"<h3>Løpende</h3>"+bands(lab,LABELS)))
    money=("<p>Hver modell sender et døgnforbruk på 1 MWh til det prisområdet med lavest prognose, NO1 eller NO2. "
           "Besparelsen måles mot en 50/50-fordeling, etter EUR 1 per flyttet MWh. "
           "Beregningen dekker energi i engrosmarkedet og kostnaden ved å flytte forbruket.</p>")
    fixed = study["paper"]["fixedNO1"]["netEUR"]
    ahead = [LABELS[m] for m in INDIVIDUALS if study["paper"][m]["netEUR"] > fixed]
    money += ("<p>" + (", ".join(ahead) + " ga høyere netto besparelse enn" if ahead else "Ingen av modellene ga høyere netto besparelse enn")
              + f' å alltid velge NO1 i den historiske testen over {study["all"]["days"]} dager. Besparelsen kommer derfor mest av at NO1 var billigst.</p>')
    shares=individual["records"][-1]["paperShareNO1"]
    allocations = disclosure("Siste fordeling av forbruket på 1 MWh",table(["Enkeltmodell","Andel NO1","Andel NO2"],
                             [[LABELS[m],rate(v),rate(1-v)] for m,v in shares.items()]))
    parts.append(card("Innkjøpsresultat og risiko",money+procurement_view()
                 +"<h3>Kostnadsbesparelser fremover</h3>"+paper(lab,LABELS,individual["records"])+allocations
                 +disclosure("Full historisk innkjøpstest",paper({"days":study["all"]["days"],"paper":study["paper"]},LABELS))
                 +linkrow([("Avkastningsscenarioer for terminer","/tools/#futures-return")]),anchor="paper-portfolio"))
    months=read("individual-months.json")
    last=date.fromisoformat(months["months"][-1]+"-01")
    length=((last.replace(day=28)+timedelta(days=4)).replace(day=1)-last).days
    partial=f' {MONTHNAMES[last.month-1]} {last.year} dekker {months["daysPerMonth"][-1]} dager.' if months["daysPerMonth"][-1]<length else ""
    parts.append(card("Månedlig feil per modell",error_figure(LABELS),
        "Gjennomsnittlig absoluttfeil i EUR/MWh per måned og prisområde. Alle paneler bruker samme skala."+partial,anchor="error-chart"))
    parts.append(disclosure("Metoder, data og kildekode",
        "<p>Modellene bruker den samme regionale prishistorikken, klarerte NO2-priser og kalenderinformasjon. "
        "Historiske inndata kan ha blitt revidert. Hver prognose fremover bevarer inndataene og tidspunktet den ble utstedt.</p>"
        +linkrow([("Protokoll for skåring","/data/model-lab-protocol.json"),("Modellsammenligning","/data/model-comparison-method.md"),
                  ("Modellimplementeringer","/data/model-lab-method.md"),("Hele studien","/data/model-combinations.json"),
                  ("Åpen kildekode","https://github.com/moireza/teralab/archive/refs/heads/main.zip")])))
    stamps=[r["scoredAt"] or r["issuedAt"] for r in forward["records"]]+[r["scoredAt"] or r["origin"] for r in records]+[current["issuedAt"]]
    full(PATH,"Modellporteføljer for det norske kraftmarkedet","Sammenlign prisprognoser fra enkeltmodeller, løpende daglige resultater og daterte tester av modellkombinasjoner.",
         '<div class="wrap content">'+''.join(parts)+'</div><script defer src="/assets/lab-charts.js"></script>',modified=max(stamps))
    return lab
