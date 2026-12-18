"""Daily re-estimated OLS reference for the five area prices. Standard library only.

Issue-time model: the local eSett price three, four and seven days before delivery, the cleared NO2
auction price one and two days before delivery and weekday effects, fitted on the last 365 targets whose
outcome was known at issue. The freshest area price a participant with same-day auction data would have
(lags one, two and seven) is kept as a separate retrospective reference.
"""
from datetime import date, timedelta
from math import ceil, isfinite

ZONES = ("NO1", "NO2", "NO3", "NO4", "NO5")
VERSION = "ols-reference-v1"
WINDOW = 365
# name: (local lags, NO2 anchor lags, days from the newest known outcome to delivery)
SPECS = {"ols": ((3, 4, 7), (1, 2), 3), "olsFresh": ((1, 2, 7), (), 1)}
DAY = timedelta(days=1)


def solve(a, b):
    """Gaussian elimination with partial pivoting for the small normal equations."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-9:
            raise ValueError("Collinear reference regressors")
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            if f:
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][n] - sum(m[i][c] * x[c] for c in range(i + 1, n))) / m[i][i]
    return x


def features(prices, anchor, zone, day, spec):
    """Regressor row for one delivery day, or None when an input is missing."""
    local, cleared, _ = SPECS[spec]
    try:
        row = [1.0, *[prices[day - lag * DAY][zone] for lag in local], *[anchor[day - lag * DAY] for lag in cleared]]
    except KeyError:
        return None
    return row + [1.0 if day.weekday() == k else 0.0 for k in range(1, 7)]


def fit(prices, anchor, zone, target, spec):
    """Coefficients from the last WINDOW delivery days whose price was known at issue."""
    last = target - SPECS[spec][2] * DAY
    xs, ys = [], []
    for i in range(WINDOW):
        day = last - i * DAY
        x = features(prices, anchor, zone, day, spec)
        if x is None or day not in prices:
            raise ValueError(f"Reference training window is incomplete at {day}")
        xs.append(x)
        ys.append(prices[day][zone])
    k = len(xs[0])
    gram = [[sum(x[i] * x[j] for x in xs) for j in range(k)] for i in range(k)]
    return solve(gram, [sum(x[i] * y for x, y in zip(xs, ys)) for i in range(k)])


def predict(prices, anchor, zone, target, spec="ols"):
    x = features(prices, anchor, zone, target, spec)
    if x is None:
        raise ValueError(f"Reference inputs are missing for {target}")
    value = sum(c * v for c, v in zip(fit(prices, anchor, zone, target, spec), x))
    if not isfinite(value):
        raise ValueError("Non-finite reference forecast")
    return value


def stand_in(prices, through, limit=4):
    """Repeat the newest area price for missing days through `through`, at most `limit` days. Returns the count."""
    newest = max(d for d in prices if d <= through)  # the newest price on or before the day that is needed
    missing = (through - newest).days
    if missing > limit:
        raise ValueError(f"The area price archive ends {newest}, more than {limit} days before {through}")
    for k in range(1, missing + 1):
        prices.setdefault(newest + k * DAY, dict(prices[newest]))
    return missing


def read_daily(rows):
    """{date: {zone: price}} from the five-area daily CSV rows."""
    return {date.fromisoformat(r["date"]): {z: float(r[z]) for z in ZONES} for r in rows}


def conformal_margin(scores, coverage=0.8):
    """Split-conformal widening from earlier interval misses. scores: max(lower - y, y - upper)."""
    ordered = sorted(scores)
    return ordered[min(len(ordered), ceil((len(ordered) + 1) * coverage)) - 1]


def demo():
    assert all(abs(v - w) < 1e-9 for v, w in zip(solve([[2, 1], [1, 3]], [5, 10]), [1, 3]))
    start = date(2024, 1, 1)
    # Exact linear rule: the forecast must recover it.
    prices, level = {}, [50.0, 52.0, 47.0, 55.0, 51.0, 49.0, 58.0]
    for i in range(420):
        day = start + i * DAY
        if i >= 7:
            level.append(5 + 0.5 * level[i - 3] + 0.3 * level[i - 7] + 0.1 * level[i - 1] + (2 if day.weekday() == 0 else 0))
        prices[day] = {z: level[i] + n for n, z in enumerate(ZONES)}
    anchor = {d: p["NO2"] for d, p in prices.items()}
    target = start + 419 * DAY
    truth = prices.pop(target)
    assert abs(predict(prices, anchor, "NO2", target) - truth["NO2"]) < 1e-5
    assert abs(predict(prices, anchor, "NO2", target, "olsFresh") - truth["NO2"]) < 1.0
    try:
        predict(prices, {}, "NO1", target)
    except ValueError:
        pass
    else:
        raise AssertionError("A missing anchor must stop the forecast")
    assert conformal_margin([1, 2, 3, 4, 5, 6, 7, 8, 9], 0.8) == 8
    print("ok")


if __name__ == "__main__":
    demo()
