"""Original Kraftobservatoriet NO2 price and weather window functions. Apache 2.0."""

import numpy as np
import pandas as pd

AREA = "Europe/Oslo"


def local_hours(date):
    midnight = pd.Timestamp(date, tz=AREA)
    return pd.date_range(midnight, midnight + pd.DateOffset(days=1), freq="h", inclusive="left")


def interpolate_clock(values, counts):
    """Fill only the nonexistent spring clock slot for fixed-width model inputs."""
    if not np.all(counts > 0):
        clock = np.arange(24)
        for col in range(values.shape[1]):
            seen = (counts > 0) & np.isfinite(values[:, col])
            if seen.any():
                values[counts == 0, col] = np.interp(clock[counts == 0], clock[seen], values[seen, col])
    return values


def market_days(file):
    hourly = (
        file.copy()
        if isinstance(file, pd.DataFrame)
        else pd.read_csv(file, index_col=0, parse_dates=True)
    )
    hourly.index = hourly.index.tz_convert(AREA)
    days = pd.date_range(hourly.index.min().date(), hourly.index.max().date(), freq="D")
    prices = []
    weather = []
    weights = []
    truth = []
    coverage = []
    for day in days:
        ix = local_hours(day)
        rows = hourly.reindex(ix)
        counts = np.bincount(ix.hour, minlength=24).astype(float)
        block = rows.groupby(ix.hour).mean().reindex(range(24)).to_numpy()
        block = interpolate_clock(block, counts)
        prices.append(block[:, 0] if rows.price.notna().all() else np.full(24, np.nan))
        weather.append(block[:, 1:])
        weights.append(counts)
        truth.append(float(rows.price.mean()) if rows.price.notna().all() else np.nan)
        coverage.append(rows.iloc[:, 1:].notna().mean().min())
    return (
        days,
        np.array(prices),
        np.array(weather),
        np.array(weights),
        np.array(truth),
        np.array(coverage),
    )


def calendar(days):
    hour = np.arange(24)[None, :]
    annual = np.array([2 * np.pi * (d.dayofyear - 1) / 365.2425 for d in days])[:, None]
    dow = np.array(days.dayofweek)[:, None]
    ones = np.ones((len(days), 24))
    pieces = [
        ones * np.sin(2 * np.pi * hour / 24),
        ones * np.cos(2 * np.pi * hour / 24),
        ones * np.sin(annual),
        ones * np.cos(annual),
    ]
    pieces.extend([ones * (dow == n) for n in range(7)])
    return np.stack(pieces, axis=-1)


def daily_average(x, weights):
    return (x * weights).sum(axis=1) / weights.sum(axis=1)


def build_windows(dates, rows, prices, weather, weights, truth, train, include_weather):
    cal = calendar(dates)
    exog = cal
    if include_weather:
        train_weather = weather[rows[train]]
        median = np.nanmedian(train_weather, axis=(0, 1))
        wx = np.where(np.isfinite(weather), weather, median)
        exog = np.concatenate([cal, wx], axis=-1)
    # The table models and NBEATSx share lag rights and target-weather vintages.
    xrows = []
    hists = []
    nex = []
    centers = []
    scales = []
    for i in rows:
        yday = truth[i - 1]
        lag = prices[i - np.array([1, 2, 3, 7])]
        centered = (lag - yday).reshape(-1)
        rolling = prices[i - 7 : i].reshape(-1)
        part = np.concatenate(
            [
                centered,
                [yday, rolling.mean() - yday, rolling.std(), lag[0].max() - yday, lag[0].min() - yday],
            ]
        )
        repeat = np.broadcast_to(part, (24, len(part)))
        blocks = [
            repeat,
            exog[i],
            np.arange(24)[:, None],
            (lag[0] - yday)[:, None],
            (lag[-1] - yday)[:, None],
        ]
        if include_weather:
            avg = wx[i].mean(axis=0)
            blocks.append(np.broadcast_to(avg, (24, len(avg))))
        xrows.append(np.column_stack(blocks))
        # Window-specific price normalization uses only the seven known daily curves.
        scale = max(10.0, np.std(rolling))
        hists.append((rolling - yday) / scale)
        nex.append(exog[i - 7 : i + 1].reshape(192, -1))
        centers.append(yday)
        scales.append(scale)
    return tuple(np.array(a, dtype="float32") for a in [xrows, hists, nex, centers, scales])
