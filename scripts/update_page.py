"""Daily checks, independent provider dates, and original public receipts."""
from datetime import datetime
import json
from ui import DATA, card, day, disclosure, e, full, head, href, linkrow, major, read, table
from workspace import oslo_time


STATUS = {"updated":"New snapshot", "unchanged":"Checked", "awaiting-release":"Awaiting release",
          "retained":"Last good snapshot", "partial":"Partial", "unavailable":"Unavailable",
          "complete":"Complete", "failed":"Failed", "ok":"Checked", "already-issued":"Already issued", "issued":"Issued",
          "timeout":"Timed out", "cutoff-passed":"Issue window missed"}


def chip(status):
    label = STATUS.get(status,status.capitalize())
    warn = ' partial' if status in ("awaiting-release","retained","partial","unavailable","failed","timeout","cutoff-passed") else ''
    return f'<span class="status-chip{warn}">{e(label)}</span>'


def source_dates():
    path = DATA / 'fundamentals-status.json'
    if not path.exists():
        return card("Market source dates", "<p>Awaiting the first fundamentals check.</p>")
    docs = read(path.name)
    rows = []
    sources = list(docs["sources"])
    statistics = DATA / 'official-statistics-status.json'
    if statistics.exists():
        sources.extend(read(statistics.name)["sources"])
    for r in sources:
        period = r.get("period") or "Unavailable"
        rows.append([href(r["name"],r["source"],"textlink",True), e(r["cadence"]),e(period),
                     e(oslo_time(r.get("lastSuccessfulCheck"))),chip(r["status"])])
    regional_path = DATA / "regional-daily-status.json"
    if regional_path.exists():
        hist = read(regional_path.name)
        rows.append([href("eSett · five-area price history", "/data/regional-daily-status.json"), "Daily",
                     e(day(hist["lastCompleteDay"])), e(oslo_time(hist.get("lastSuccessfulSourceCheckAt"))),
                     chip({"current":"ok","source_unavailable":"retained"}.get(hist["status"],hist["status"]))])
    note = ('<p class="hint rule">The source period is the period represented by the figures. A check can succeed while a provider is still preparing its next release.</p>'
            + linkrow([('Source receipts and provider details','/data/fundamentals-status.json'),('Official statistical releases','/data/official-statistics-status.json'),('Available series','/data/')]))
    return table(['Source','Publication cycle','Source period','Last successful check','State'],rows,'update-dates',True)+note


def update_page(live, regional):
    paths = sorted((DATA/'runs').glob('*.json'),reverse=True)
    history = [(p.name, json.loads(p.read_bytes())) for p in paths]
    latest = history[0][1] if history else {}
    scheduled = next((r for _,r in history if r["operator"]=="scheduled"),None)
    intro = head("Daily updates.", "See when the models ran and how recent each data source is.")
    timing = ("Last automatic run · " + oslo_time(scheduled["finishedAt"]) if scheduled else
              "First automatic run pending")
    badge = chip(scheduled["status"]) if scheduled else ""
    status = ('<div class="card ops-banner"><div><h2>Automatic update</h2>'
              '<p class="ops-time">Daily at 19.15 <small>Oslo time</small></p></div>'
              '<div>' + badge + '<p class="hint">' + e(timing) + '</p></div></div>')
    schedule = ""
    if latest:
        schedule = '<p class="hint space" data-desk-checked="' + e(latest["finishedAt"]) + '">Latest published check · ' + e(oslo_time(latest["finishedAt"])) + '</p>'
    forecast = live["latest"]
    weather = read("weather-forward.json")
    balance = read("balancing.json")
    weather_time = max((f["target_at"] for zone in weather["latest"].values() for f in zone.values()),default=None)
    regional_issue = regional["records"][-1]
    model_rows = [
        [href("LASSO, XGBoost, LightGBM and NBEATSx","/forecasts/"), e(day(regional_issue["target"])+" delivery"), e(oslo_time(regional_issue["issuedAt"]))],
        [href("Hourly NO2 study","/forecasts/no2/"),e(day(forecast["date"])+" delivery") if forecast else "Awaiting issue",e(oslo_time(forecast["issuedAt"])) if forecast else "Pending"],
        [href("Weather verification","/weather/forward/"),e(day(weather_time)+" station target"),e(oslo_time(weather["updated_at"]))],
        [href("Imbalance settlement","/market/balancing/"),e(day(balance["latest_complete_date"])+" complete price day"),e(oslo_time(balance["as_of_utc"]))]]
    if regional_issue["additional"]:
        extra=regional_issue["additional"]
        model_rows.insert(1,[href("Quantile forest, Chronos-Bolt and Nordic MLP","/forecasts/model-portfolios/"),
                             e(day(extra["target"])+" delivery"),e(oslo_time(extra["origin"]))])
    combination=read("combination-scorecard.json")["records"]
    if combination:
        trial=combination[-1]
        model_rows.insert(2,[href("Model combinations","/forecasts/model-portfolios/#combinations"),
                             e(day(trial["target"])+" delivery"),e(oslo_time(trial["issuedAt"]))])
    runs=[]
    for name,r in history[:30]:
        steps = ''.join('<li>'+e(step["step"])+' · '+e(STATUS.get(step["status"],step["status"]))+'</li>' for step in r["steps"])
        detail = ('<details class="inline-note"><summary>View checks</summary><ul>'+steps+'</ul>'+href('Original run receipt','/data/runs/'+name)+'</details>')
        runs.append([e(oslo_time(r["finishedAt"])),e(r["operator"].title()),chip(r["status"]),detail])
    body = (intro+status+schedule
            +'<div class="space">'+card("Model and settlement dates",table(["Desk","Latest delivery or target","Issue or check"],model_rows,'update-dates',True)+
                        (disclosure("Weather input availability",'<ul>'+''.join('<li>'+e(note)+'</li>' for note in weather["notices"])+'</ul>') if weather["notices"] else ""))+'</div>'
            +disclosure("Market source dates",source_dates())
            +disclosure("Run receipts · last 30 checks",table(["Finished in Oslo","Trigger","Result","Evidence"],runs,"update-dates",True))
            +disclosure("Read more about timing and historical research",
                '<p>Provider dates can differ by hours, days or months. Failed inputs retain their last usable snapshot. Weekly reservoirs, monthly statistics and the dated Excel research workbook keep their reference periods.</p>'
                '<p>The training samples and backtests are fixed for reproduction. New forecasts and their verified outcomes accumulate in separate records.</p>'
                +linkrow([("Source catalogue","/data/"),("Forecast register","/forecasts/")])))
    full('/updates/','Daily updates and source freshness','Daily Norwegian power model updates, data release dates, source checks and archived run receipts.','<div class="wrap content">'+body+'</div>')


