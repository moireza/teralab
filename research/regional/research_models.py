"""Research-based daily forecasts for the five area prices. Needs numpy and scikit-learn.

Every model is cut off at the delivery days that are public at issue: local eSett prices through three days
before delivery and the cleared NO2 auction, daily and hourly, through the day before delivery. Each follows one
published method, adapted from hourly to daily area prices. The deviations are listed in MODEL-LAB.md.
"""
import csv
from datetime import date, datetime, timedelta
import gzip
from zoneinfo import ZoneInfo

import numpy as np
from scipy.special import ndtr, ndtri
from sklearn.linear_model import Lasso, LassoLarsIC, QuantileRegressor
from sklearn.preprocessing import SplineTransformer

ZONES = ("NO1", "NO2", "NO3", "NO4", "NO5")
VERSION = "research-models-v2"
POINT = ("lear", "scar", "factor", "gam", "vst")
QRA_MEMBERS = ("lear", "scar", "factor")  # fixed, so a model added later leaves the interval history unchanged
DAY = timedelta(days=1)
KNOWN = 3  # days from the newest local outcome known at issue to delivery
OSLO = ZoneInfo("Europe/Oslo")
LEAR_WINDOWS = (56, 84, 1092, 1456)  # Lago et al. (2021): 8 and 12 weeks, 3 and 4 years
LEAR_LAGS = (3, 4, 5, 7)
SCAR_WINDOW = 360
SCAR_LAMBDA = 5e9 / 24 ** 4  # the hourly Hodrick-Prescott penalty 5e9 on a daily series
FACTOR_WINDOW, FACTORS = 1826, 5  # Raviv et al. (2015): five years, five factors
QRA_WINDOW, QRA_MINIMUM = 182, 91  # Nowotarski and Weron (2018): 182-day rolling window
GAM_KNOTS = 8
GAM_PENALTIES = tuple(10.0 ** k for k in range(-2, 5))
VST_WINDOW = 730  # Uniejewski et al. (2018): a 730-day rolling calibration window


def load(daily_path, intervals_path):
    """(prices, anchor, hourly): {day: {zone: price}}, {day: NO2 auction mean}, {day: 24 NO2 clock-hour prices}."""
    with open(daily_path, newline="") as source:
        prices = {date.fromisoformat(r["date"]): {z: float(r[z]) for z in ZONES} for r in csv.DictReader(source)}
    cells = {}
    with gzip.open(intervals_path, "rt", newline="") as source:
        for r in csv.DictReader(source):
            start = datetime.fromisoformat(r["delivery_start_utc"].replace("Z", "+00:00"))
            minutes = (datetime.fromisoformat(r["delivery_end_utc"].replace("Z", "+00:00")) - start).total_seconds() / 60
            local = start.astimezone(OSLO)
            cell = cells.setdefault(local.date(), {}).setdefault(local.hour, [0.0, 0.0])
            cell[0] += float(r["eur_mwh"]) * minutes
            cell[1] += minutes
    anchor, hourly = {}, {}
    for day, hours in cells.items():
        total = sum(m for _, m in hours.values())
        if total not in (1380, 1440, 1500) or any(m % 60 for _, m in hours.values()):
            continue  # an incomplete delivery day
        anchor[day] = sum(v for v, _ in hours.values()) / total
        curve = {h: v / m for h, (v, m) in hours.items()}
        if len(curve) == 23:  # the clock hour that the spring change skips
            gap = next(h for h in range(24) if h not in curve)
            curve[gap] = (curve[gap - 1] + curve[gap + 1]) / 2
        hourly[day] = [curve[h] for h in range(24)]
    return prices, anchor, hourly


def calendar(day):
    """Intercept, Saturday, Sunday and eleven month indicators."""
    return [1.0, float(day.weekday() == 5), float(day.weekday() == 6), *[float(day.month == m) for m in range(2, 13)]]


def lear(prices, anchor, zone, target):
    """LASSO-estimated autoregression, averaged over four calibration windows (Lago et al. 2021)."""
    order = (zone, *[z for z in ZONES if z != zone])

    def row(day):
        return ([prices[day - lag * DAY][z] for lag in LEAR_LAGS for z in order]
                + [anchor[day - lag * DAY] for lag in (1, 2)], [float(day.weekday() == k) for k in range(7)])

    last, (now, weekday) = target - KNOWN * DAY, row(target)
    forecasts = []
    for window in LEAR_WINDOWS:
        days = [last - i * DAY for i in range(window)]
        x = np.array([row(d)[0] for d in days])
        dummies = np.array([row(d)[1] for d in days])
        y = np.array([prices[d][zone] for d in days])
        # The paper's scaling: median and scaled median absolute deviation, then the area hyperbolic sine.
        centre = np.median(x, axis=0)
        spread = 1.4826 * np.median(np.abs(x - centre), axis=0)
        spread[spread == 0] = 1.0
        mid = np.median(y)
        scale = 1.4826 * np.median(np.abs(y - mid)) or 1.0
        design = np.hstack([np.arcsinh((x - centre) / spread), dummies])
        response = np.arcsinh((y - mid) / scale)
        penalty = LassoLarsIC(criterion="aic", max_iter=2500).fit(design, response).alpha_
        model = Lasso(alpha=penalty, max_iter=2500).fit(design, response)
        point_now = np.hstack([np.arcsinh((np.array(now) - centre) / spread), weekday])
        forecasts.append(np.sinh(model.predict(point_now[None])[0]) * scale + mid)
    return float(np.mean(forecasts))


def hp_trend(series, penalty):
    """Hodrick-Prescott trend of a one-dimensional series."""
    n = len(series)
    second = np.zeros((n - 2, n))
    for i in range(n - 2):
        second[i, i:i + 3] = (1.0, -2.0, 1.0)
    return np.linalg.solve(np.eye(n) + penalty * second.T @ second, np.asarray(series, dtype=float))


def scar(prices, anchor, zone, target):
    """Long-term seasonal component held at its last value, plus an autoregression on the remainder
    (Nowotarski and Weron 2016). The area hyperbolic sine replaces the logarithm, since area prices can be negative."""
    last = target - KNOWN * DAY
    days = [last - i * DAY for i in reversed(range(SCAR_WINDOW))]
    level = np.arcsinh([prices[d][zone] for d in days])
    trend = hp_trend(level, SCAR_LAMBDA)
    rest = dict(zip(days, level - trend))
    market_days = [target - i * DAY for i in reversed(range(1, SCAR_WINDOW + 1))]
    market = np.arcsinh([anchor[d] for d in market_days])
    market_rest = dict(zip(market_days, market - hp_trend(market, SCAR_LAMBDA)))

    def row(day):
        return [rest[day - 3 * DAY], rest[day - 4 * DAY], rest[day - 7 * DAY], market_rest[day - DAY], market_rest[day - 2 * DAY],
                float(day.weekday() == 0), float(day.weekday() == 5), float(day.weekday() == 6)]

    train = days[7:]
    weights = np.linalg.lstsq(np.array([row(d) for d in train]), np.array([rest[d] for d in train]), rcond=None)[0]
    return float(np.sinh(trend[-1] + np.array(row(target)) @ weights))


def factor_no2(hourly, target):
    """Daily NO2 mean from a factor model of the 24 hourly prices with lags 1, 2 and 7 (Raviv et al. 2015)."""
    days = [d for d in (target - i * DAY for i in reversed(range(1, FACTOR_WINDOW + 1))) if d in hourly]
    if len(days) < 0.95 * FACTOR_WINDOW:
        raise ValueError(f"The hourly NO2 archive is incomplete before {target}")
    curves = np.array([hourly[d] for d in days])
    season = np.array([calendar(d) for d in days])
    rest = curves - season @ np.linalg.lstsq(season, curves, rcond=None)[0]
    scaled = rest / rest.std(axis=0)
    factors = scaled @ np.linalg.svd(scaled, full_matrices=False)[2][:FACTORS].T
    at = {d: f for d, f in zip(days, factors)}

    def lags(day):
        return np.concatenate([at[day - DAY], at[day - 2 * DAY], at[day - 7 * DAY]])  # KeyError: an input day is missing

    rows = [d for d in days if all(d - k * DAY in at for k in (1, 2, 7))]
    dynamics = np.linalg.lstsq(np.array([lags(d) for d in rows]), np.array([at[d] for d in rows]), rcond=None)[0]
    loadings = np.linalg.lstsq(np.hstack([season, factors]), curves, rcond=None)[0]
    return float((np.concatenate([calendar(target), lags(target) @ dynamics]) @ loadings).mean())


def area_gap(prices, zone, target):
    """Local price less the NO2 price, regressed on its own lags 3, 4 and 7 and the calendar. Our addition:
    the hourly auction curve is open for NO2 only, so the other areas add this gap to the NO2 forecast."""
    last = target - KNOWN * DAY
    gap = {d: p[zone] - p["NO2"] for d, p in prices.items()}
    days = [d for d in (last - i * DAY for i in range(FACTOR_WINDOW)) if all(d - k * DAY in gap for k in (0, 3, 4, 7))]
    if len(days) < 365:
        raise ValueError(f"The area price archive is too short before {target}")

    def row(day):
        return [*calendar(day), gap[day - 3 * DAY], gap[day - 4 * DAY], gap[day - 7 * DAY]]

    weights = np.linalg.lstsq(np.array([row(d) for d in days]), np.array([gap[d] for d in days]), rcond=None)[0]
    return float(np.array(row(target)) @ weights)


def gam(prices, anchor, hourly, zone, target):
    """quantGAM (Gaillard et al. 2016): penalised cubic splines for the time of year, the latest local price and the
    mean and maximum of the latest NO2 auction, plus a day-type effect, with the smoothing chosen by generalised
    cross-validation. The forecast is the median from a quantile regression on the fitted effects."""
    last = target - KNOWN * DAY

    def row(day):
        return [(day.timetuple().tm_yday - 1) / 366, *np.arcsinh([prices[day - KNOWN * DAY][zone], anchor[day - DAY], max(hourly[day - DAY])])]

    def day_type(day):  # Monday, Tuesday to Thursday, Friday, Saturday, Sunday
        return np.eye(5)[(0, 1, 1, 1, 2, 3, 4)[day.weekday()]]

    days = [d for d in sorted(prices) if d <= last and d - KNOWN * DAY in prices and d - DAY in anchor and d - DAY in hourly]
    if len(days) < 365:
        raise ValueError(f"The price archives are too short before {target}")
    x, y = np.array([row(d) for d in days]), np.arcsinh([prices[d][zone] for d in days])
    now = np.array([row(target)])  # KeyError: an input day is missing
    bases = [SplineTransformer(n_knots=GAM_KNOTS, knots=np.linspace(0, 1, GAM_KNOTS)[:, None], extrapolation="periodic"),
             *[SplineTransformer(n_knots=GAM_KNOTS, extrapolation="linear") for _ in range(3)]]
    blocks = [b.fit_transform(x[:, [i]]) for i, b in enumerate(bases)]
    design = np.hstack([*blocks, np.array([day_type(d) for d in days])])
    # The penalty is the squared second difference of each smooth effect's coefficients. The day type is not penalised.
    rough, start = [], 0
    for block in blocks:
        width = block.shape[1]
        part = np.zeros((width - 2, design.shape[1]))
        part[:, start:start + width] = np.diff(np.eye(width), 2, axis=0)
        rough.append(part)
        start += width
    rough = np.vstack(rough)
    gram, best = design.T @ design, None
    for penalty in GAM_PENALTIES:
        weights = np.linalg.lstsq(np.vstack([design, np.sqrt(penalty) * rough]), np.concatenate([y, np.zeros(len(rough))]), rcond=None)[0]
        freedom = np.trace(np.linalg.pinv(gram + penalty * rough.T @ rough) @ gram)
        score = len(y) * np.sum((y - design @ weights) ** 2) / (len(y) - freedom) ** 2
        if best is None or score < best[0]:
            best = (score, weights)
    weights, edges = best[1], np.cumsum([0, *[b.shape[1] for b in blocks], 5])
    effects = np.column_stack([design[:, a:b] @ weights[a:b] for a, b in zip(edges, edges[1:])])
    current = [b.transform(now[:, [i]])[0] @ weights[edges[i]:edges[i + 1]] for i, b in enumerate(bases)] + [day_type(target) @ weights[edges[4]:]]
    return float(np.sinh(QuantileRegressor(quantile=0.5, alpha=0, solver="highs").fit(effects, y).predict(np.array([current]))[0]))


def n_pit(sample):
    """The N-PIT of Uniejewski et al. (2018): the inverse standard normal cdf of the empirical cdf of the sample,
    and its inverse, an empirical quantile. The plotting position k/(n+1) keeps both finite and mutually inverse."""
    ordered = np.sort(sample)
    n = len(ordered)

    def forward(x):
        return ndtri(np.clip(np.searchsorted(ordered, x, side="right"), 1, n) / (n + 1))

    return forward, lambda y: np.quantile(ordered, ndtr(y), method="weibull")


def vst(prices, anchor, hourly, zone, target):
    """The expert_DoW,nl autoregression estimated by OLS on N-PIT-transformed prices, on a 730-day rolling window
    (Uniejewski, Weron and Ziel 2018). Each price series is transformed with its own empirical cdf over the window."""
    last = target - KNOWN * DAY
    days = [d for d in (last - i * DAY for i in reversed(range(VST_WINDOW)))
            if all(d - k * DAY in prices for k in (0, 3, 4, 7)) and d - DAY in hourly]
    if len(days) < 0.95 * VST_WINDOW:
        raise ValueError(f"The price archives are incomplete before {target}")

    def raw(day):  # KeyError: an input day is missing
        curve = hourly[day - DAY]
        return [prices[day - 3 * DAY][zone], prices[day - 4 * DAY][zone], prices[day - 7 * DAY][zone], min(curve), max(curve), curve[-1]]

    def weekday(day):
        return np.eye(7)[day.weekday()]

    y_raw, x_raw = np.array([prices[d][zone] for d in days]), np.array([raw(d) for d in days])
    forward, inverse = n_pit(y_raw)
    inputs = [n_pit(x_raw[:, j])[0] for j in range(x_raw.shape[1])]

    def row(values, day):
        return np.concatenate([[f(v) for f, v in zip(inputs, values)], weekday(day)])

    # The seven weekday indicators span the intercept, so it is left out.
    weights = np.linalg.lstsq(np.array([row(x, d) for x, d in zip(x_raw, days)]), forward(y_raw), rcond=None)[0]
    return float(inverse(row(raw(target), target) @ weights))


def point(prices, anchor, hourly, target):
    """{zone: {model: forecast}} from inputs cut off at what was public at issue."""
    prices = {d: p for d, p in prices.items() if d <= target - KNOWN * DAY}
    anchor = {d: p for d, p in anchor.items() if d < target}
    hourly = {d: c for d, c in hourly.items() if d < target}
    no2 = factor_no2(hourly, target)
    out = {}
    for zone in ZONES:
        out[zone] = {"lear": lear(prices, anchor, zone, target), "scar": scar(prices, anchor, zone, target),
                     "factor": no2 if zone == "NO2" else no2 + area_gap(prices, zone, target),
                     "gam": gam(prices, anchor, hourly, zone, target), "vst": vst(prices, anchor, hourly, zone, target)}
        if not all(np.isfinite(v) for v in out[zone].values()):
            raise ValueError(f"Non-finite research forecast for {zone} {target}")
    return out


def qra(history, current, quantiles=(0.1, 0.5, 0.9)):
    """Quantile regression averaging (Nowotarski and Weron 2015): the outcome regressed on the point forecasts.
    history: [(point forecasts, outcome)] known at issue. Crossed quantiles are put in increasing order."""
    x, y = np.array([f for f, _ in history]), np.array([actual for _, actual in history])
    return tuple(sorted(float(QuantileRegressor(quantile=q, alpha=0, solver="highs").fit(x, y).predict(np.array([current]))[0])
                        for q in quantiles))


def demo():
    line = np.arange(40.0)
    assert np.allclose(hp_trend(line, 1000.0), line)
    forward, inverse = n_pit(np.array([3.0, -1.0, 7.0, 5.0]))
    assert np.allclose(inverse(forward(np.array([-1.0, 3.0, 5.0, 7.0]))), [-1.0, 3.0, 5.0, 7.0])
    assert np.isfinite(forward(np.array([-50.0, 50.0]))).all() and forward(np.array([5.0])) > 0 > forward(np.array([3.0]))
    rng = np.random.default_rng(171)
    start = date(2020, 1, 1)
    days = [start + i * DAY for i in range(2200)]
    base = 60 + 20 * np.sin(np.arange(2200) / 58) + np.cumsum(rng.normal(0, 1.5, 2200))
    shape = 1 + 0.3 * np.sin(np.arange(24) / 24 * 2 * np.pi)
    hourly = {d: list(base[i] * shape + rng.normal(0, 1, 24)) for i, d in enumerate(days)}
    anchor = {d: float(np.mean(c)) for d, c in hourly.items()}
    prices = {d: {z: anchor[d] - 4 * n + rng.normal(0, 1) for n, z in enumerate(ZONES)} for d in days}
    target = days[-1]
    truth = prices[target]
    first = point(prices, anchor, hourly, target)
    for zone in ZONES:
        assert all(abs(first[zone][m] - truth[zone]) < 15 for m in POINT), (zone, first[zone], truth[zone])
    # Nothing published after the issue may move a forecast.
    for lag in range(KNOWN):
        prices[target - lag * DAY] = {z: 9999.0 for z in ZONES}
    anchor[target], hourly[target] = 9999.0, [9999.0] * 24
    assert point(prices, anchor, hourly, target) == first
    del hourly[target - DAY]
    try:
        point(prices, anchor, hourly, target)
    except KeyError:
        pass
    else:
        raise AssertionError("A missing auction day must stop the forecast")
    past = [([v, v + 1, v - 1], v + e) for v, e in zip(rng.normal(50, 10, 180), rng.normal(0, 5, 180))]
    low, mid, high = qra(past, [50.0, 51.0, 49.0])
    assert low < mid < high and 3 < 50 - low < 10 and 3 < high - 50 < 10, (low, mid, high)
    print("ok")


if __name__ == "__main__":
    demo()
