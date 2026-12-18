"""Cleared NO2 day-ahead prices: Energy-Charts first, SMARD directly when Energy-Charts fails.

Energy-Charts republishes the SMARD series from Bundesnetzagentur, so both give the same auction prices under
CC BY 4.0. Every job that needs the NO2 price calls report(), so one provider outage cannot stop a forecast.
Standard library only, because the archive job runs outside the model environment.
"""
from datetime import UTC, date, datetime, time, timedelta
from http.client import HTTPException
import json
import math
from time import sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
DAY = timedelta(days=1)
CREDIT = "Bundesnetzagentur | SMARD.de"
QUARTERS_FROM = date(2025, 10, 1)  # the auction cleared whole hours before this delivery day
ENERGY_CHARTS = "https://api.energy-charts.info/v2/price"
SMARD = "https://www.smard.de/app/chart_data/4997/DE/"  # series 4997 is the NO2 day-ahead price


def download(url, attempts=3):
    for attempt in range(attempts):
        try:
            with urlopen(Request(url, headers={"User-Agent": "TeraLab-OpenResearch/1.0"}), timeout=60) as reply:
                return reply.read()
        except (OSError, HTTPException) as error:  # HTTPError, URLError, timeouts and a cut-off answer
            final = isinstance(error, HTTPError) and error.code not in (408, 429, 500, 502, 503, 504)
            if final or attempt == attempts - 1:
                raise
            wait = error.headers.get("Retry-After", "") if isinstance(error, HTTPError) else ""
            sleep(min(60, int(wait)) if wait.isdecimal() else 3 * (attempt + 1))


def instants(first, last):
    """Every auction interval start, in UTC, of the local delivery days first through last."""
    moment = datetime.combine(first, time(), OSLO).astimezone(UTC)
    stop = datetime.combine(last + DAY, time(), OSLO).astimezone(UTC)
    while moment < stop:
        yield moment
        moment += timedelta(minutes=15 if moment.astimezone(OSLO).date() >= QUARTERS_FROM else 60)


def energy_charts(first, last):
    url = ENERGY_CHARTS + "?" + urlencode({"bzn": "NO2", "start": first.isoformat(), "end": last.isoformat()})
    raw = download(url)
    found = json.loads(raw)
    found["provider"] = "Energy-Charts"
    return found, url, raw


def smard(first, last):
    if first < QUARTERS_FROM:
        raise ValueError("The SMARD fallback covers delivery days from 1 October 2025")
    index = json.loads(download(SMARD + "index_quarterhour.json"))["timestamps"]
    begin, end = (datetime.combine(d, time(), OSLO).timestamp() * 1000 for d in (first, last + DAY))
    # Each file holds one week, so the last file that starts before the first day is needed too.
    weeks = [t for t, following in zip(index, [*index[1:], math.inf]) if t < end and following > begin]
    parts = [json.loads(download(f"{SMARD}4997_DE_quarterhour_{week}.json")) for week in weeks]
    cells = [(t, v) for part in parts for t, v in part["series"] if begin <= t < end and v is not None]
    found = {"schema_version": "2.0", "provider": "SMARD", "bidding_zone": "NO2", "unit": "EUR/MWh",
             "license": "CC BY 4.0 from " + CREDIT,
             "generated_at": datetime.fromtimestamp(max((p["meta_data"]["created"] for p in parts), default=0) / 1000, UTC).isoformat(),
             "data": [{"timestamp": datetime.fromtimestamp(t / 1000, UTC).isoformat(), "values": {"day_ahead_price": v}} for t, v in cells]}
    return found, SMARD + "index_quarterhour.json", (json.dumps(found, sort_keys=True) + "\n").encode()


def check(found, first, last):
    """The number of intervals without a price. Raises when the market, unit or licence is not what we publish."""
    if found.get("bidding_zone") != "NO2" or found.get("unit", "").replace(" ", "") != "EUR/MWh":
        raise ValueError("Unexpected market or unit in the NO2 source")
    if "CC BY 4.0" not in found.get("license", "") or CREDIT not in found["license"]:
        raise ValueError("The NO2 source changed its licence or attribution")
    prices = {}
    for row in found["data"]:
        moment, value = datetime.fromisoformat(row["timestamp"]), row["values"].get("day_ahead_price")
        if moment in prices:
            raise ValueError("Duplicate auction interval in the NO2 source")
        prices[moment] = value
    return sum(prices.get(t) is None or not math.isfinite(prices[t]) for t in instants(first, last))


def report(first, last, partial=False):
    """(prices in the Energy-Charts v2 layout, source URL, raw bytes) for the delivery days first through last.

    The first provider with a price for every interval wins. With partial, the answer with the fewest gaps is returned
    when neither has them all, for the archive job that waits for a later auction.
    """
    incomplete, problems = [], []
    for provider in (energy_charts, smard):
        try:
            answer = provider(first, last)
            missing = check(answer[0], first, last)
            if not missing:
                return answer
            incomplete.append((missing, len(incomplete), answer))
            problems.append(f"{provider.__name__}: {missing} auction intervals are missing")
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
            problems.append(f"{provider.__name__}: {type(error).__name__} {error}")
    if partial and incomplete:
        return min(incomplete)[2]
    raise ValueError("No NO2 price source answered in full. " + ". ".join(problems))
