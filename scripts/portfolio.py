"""Publish a physical-demand simulation and the dated forward ledger."""
from ui import *
from reference_page import flex_rule


def flexible():
    x=read('flex.json');comp=x['comparisons']; books=x['books']; period=x['period']; days=x['daily']
    c=comp['previousDay']; fl=comp['flat']
    curve=chart('flex-curve','Akkumulert kostnadsbesparelse','Referansekostnad minus modellkostnad, løpende sum.',[[r['date'],r['cumSavingVsFlatEur'],r['cumSavingVsPreviousDayEur']] for r in days],[('Mot flatt forbruk',GREEN),('Mot timing fra forrige dag',CORAL)],'EUR',[('90 d',90),('Hele testen',len(days))],len(days),'/data/flex-daily.csv')
    key=card('Hovedtall',pairs([('Levert energi',snum(period['energyMwh'],0)+'\u00a0MWh'),('Modellens kostnad',snum(books['ensemble']['totalCostEur'],0)+'\u00a0EUR'),
                                ('Spart mot flatt forbruk',snum(fl['grossSavingsEur'],0)+'\u00a0EUR'),('Spart mot forrige dag',snum(c['grossSavingsEur'],0)+'\u00a0EUR'),
                                ('Break-even mot forrige dag',snum(c['breakEvenPerDeliveredMwhEur'],2)+'\u00a0EUR/MWh')])
             +'<p class="hint">Én MWh per døgn i NO2. En driftskostnad over break-even tar hele fordelen mot planen fra forrige dag.</p>')
    labels={'ensemble':'Prognosebasert plan','flat':'Jevnt fordelt','previousDay':'Plan fra forrige dag','oracle':'Minimum i etterpåklokskap'}
    short={'ensemble':'Prognose','flat':'Jevnt','previousDay':'Forrige dag','oracle':'Fasit','profile':'28-dagers profil'}
    colours={'ensemble':CORAL,'flat':GREY,'previousDay':GREY,'oracle':GREEN,'profile':GREY}
    ranked=sorted(books.items(),key=lambda kv:kv[1]['meanCostEurPerMwh'])
    rule28=flex_rule()
    drawn=sorted([(k,v['meanCostEurPerMwh']) for k,v in books.items()]+[('profile',rule28['meanCostEurPerMwh'])],key=lambda kv:kv[1])
    low,high=rule28['ci95EurPerMwh']
    cost=figure('Kostnad per strategi',bars([(short[k],[(v,colours[k])]) for k,v in drawn],'EUR/MWh',decimals=2)
                +table(['Strategi','Totalt EUR','Døgn med negativ kostnad'],[[labels[k],snum(v['totalCostEur'],0),v['negativeCostDays']] for k,v in ranked]),
                'Gjennomsnittlig kostnad i EUR/MWh. Fasit er minimum i etterpåklokskap med de faktiske prisene. '
                f'28-dagers profil velger de fire timene som var billigst i snitt de siste {rule28["lookbackDays"]} døgnene. '
                f'Mot den sparer modellen {snum(rule28["modelSavingEurPerMwh"],2)} EUR/MWh (95 % {snum(low,2)} til {snum(high,2)}), '
                +('som ikke er statistisk sikkert.' if low<=0<=high else 'som er statistisk sikkert.'))
    scores=card('Seire og tap per døgn',table(['Mot','Billigere','Dyrere','Likt','EUR/MWh','95 %-intervall'],[[t,q['cheaperDays'],q['costlierDays'],q['tieDays'],snum(q['meanSavingsEurPerMwh'],2),snum(q['ci95EurPerMwh'][0],2)+'–'+snum(q['ci95EurPerMwh'][1],2)] for t,q in [('Flatt forbruk',fl),('Forrige dag',c)]])
                +'<p class="hint">Besparelse per levert MWh. Intervallene trekker blokker på sju sammenhengende dager.</p>')
    rule=card('Slik planlegges forbruket',pairs([('Signal','Kl. 10.00 dagen før levering'),('Timer','De fire billigste ifølge ensemblet'),('Forbruk','4 × 250 kW = 1 MWh per døgn'),('Kostnad','MWh × faktisk EUR/MWh'),('Begrensning','Ingen markedspåvirkning')]))
    examples=x['examples']
    extremes=card('Beste og verste døgn',table(['','Døgn','Modell','Forrige dag','Spart'],[[label,day(r['date']),snum(r['ensembleCostEur'],2),snum(r['comparisonCostEur'],2),snum(r['savingEur'],2)] for k,label in [('bestVsPreviousDay','Beste'),('worstVsPreviousDay','Verste')] for r in [examples[k]]])
                  +'<p class="hint">Kostnad i EUR mot planen fra forrige dag.</p>')
    about=disclosure('Om testen','<p>Bare energi i engrosmarkedet, uten mva., nettleie, ubalansekostnader og handelsgebyrer. 365 av 370 kalenderdatoer er med. Ved omstilling til og fra sommertid følges hver fysiske time, og den flate planen fordeler én MWh over 23, 24 eller 25 timer. Testen måler en kjøpers strømregning, ikke terminposisjoner eller avkastning.</p>'
                     +linkrow([('Daglig kontantlogg','/data/flex-daily.csv'),('Hver timesplan','/data/flex-schedules.csv.gz'),('Månedlige summer','/data/flex-monthly.csv'),('Full test og metode','/data/flex.json'),('Kjør eksperimentet','/downloads/flex-research.zip'),('Utforsk de fire prognosene','/models/')]))
    body=(head('En fleksibel strømkjøper.','En kjøper flytter én MWh hvert døgn til timene modellen tror blir billigst. Faktiske auksjonspriser i NO2 avgjør kostnaden.')
          +'<div class="start-grid">'+curve+key+'</div>'+major('Strategiene')+'<div class="start-grid">'+cost+rule+'</div>'
          +'<div class="cols space">'+scores+extremes+'</div>'+about)
    full('/research/flexible-demand/','Papirportefølje for fleksibelt forbruk','Målt innkjøpskostnad i engrosmarkedet for en prognosestyrt fleksibel forbruker på 1 MWh per døgn i NO2.','<div class="wrap content">'+body+'</div>','Models')
