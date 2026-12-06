"""Opt-in refresh for published public data, independent of dated research."""
from ui import DATA, day, e, href, read


def current_panel(kind,zone,source,label,lat=None,lon=None):
    coords='' if lat is None else f' data-lat="{float(lat):.4f}" data-lon="{float(lon):.4f}"'
    return f'<section class="card live-card space" data-feed="{e(kind)}" data-zone="{e(zone)}"{coords}><div class="plot-head"><div><p class="tag">Current provider data</p><h2>{e(label)}</h2></div><button class="minor-btn" type="button">Load latest release</button></div><div aria-live="polite" class="live-result"><p class="hint">Fetch the latest public figures directly from the provider. The dated research snapshots below keep their original values.</p></div>{href("Open original provider",source,"textlink",True)}</section>'


def reservoir_now(market, zone):
    history = market["areas"][zone]["reservoir"]
    if not (DATA / "nve-current.json").exists():
        return history
    fresh = read("nve-current.json")["areas"][zone]
    if fresh["date"] < history["date"]:
        return history
    series = list(history["history"])
    if series and series[-1]["date"] == fresh["date"]:
        series.pop()
    series.append({"date": fresh["date"], "fillPct": fresh["fillPct"]})
    return {**history, **fresh, "storedTwh":fresh["estimatedStoredTwh"], "history":series}


def metered_now(market, zone):
    record = market["areas"][zone]["energy"]["latest"]
    if (DATA / "elhub-current.json").exists():
        fresh = read("elhub-current.json")
        if fresh["period"] >= record["date"]:
            return {**fresh["areas"][zone], "date":fresh["period"]}
    return record
