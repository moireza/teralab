"""Three fixed point-in-time challengers for five Norwegian bidding areas."""
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from regional_model import (LOOKBACK, SETTLEMENT_LAG, TRAIN_START, TRAIN_END,
                            ZONES, calendar, read_data, windows)
from regional_ledger import FROZEN
from chronos import BaseChronosPipeline
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
import torch

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "lab_protocol.json").read_text())
IDS = PROTOCOL["models"]
QUANTILES = PROTOCOL["score"]["quantiles"]
SEED = 171

def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()

def model_folder():
    spec = PROTOCOL["modelHub"]
    folder = HERE.parents[1] / ".forecast-cache/chronos-bolt-tiny" / spec["revision"]
    folder.mkdir(parents=True, exist_ok=True)
    for name, expected in spec["files"].items():
        dest = folder / name
        if dest.is_file() and file_hash(dest) == expected:
            continue
        uri = "https://huggingface.co/" + spec["repo"] + "/resolve/" + spec["revision"] + "/" + name
        with NamedTemporaryFile(dir=folder, delete=False) as handle:
            tmp = Path(handle.name)
            try:
                with urlopen(Request(uri, headers={"User-Agent": "TeraLab power research"}), timeout=60) as response:
                    shutil.copyfileobj(response, handle)
                handle.flush()
                if file_hash(tmp) != expected:
                    raise ValueError("Chronos model file differs from its pinned digest: " + name)
                os.replace(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
    return folder

def frozen_data():
    regional, anchor = HERE / "regional-daily.csv", HERE / "no2-anchor.csv"
    if file_hash(regional) != FROZEN["regional"] or file_hash(anchor) != FROZEN["anchor"]:
        raise ValueError("Frozen research data changed")
    return read_data(regional, anchor)

def design(regional, anchor, dates):
    mat = windows(regional, anchor, dates)
    if not mat["dates"].equals(pd.DatetimeIndex(dates)):
        raise ValueError("Incomplete model-lab feature calendar")
    # Get the exact prices rather than inverting standardized float32 inputs.
    regional_dates = np.asarray(dates)[:, None] - np.arange(SETTLEMENT_LAG + LOOKBACK - 1,
                                                           SETTLEMENT_LAG - 1, -1) * np.timedelta64(1, "D")
    anchor_dates = np.asarray(dates)[:, None] - np.arange(9, 1, -1) * np.timedelta64(1, "D")
    history = regional.reindex(regional_dates.ravel()).to_numpy().reshape(-1, LOOKBACK, len(ZONES)).transpose(0, 2, 1)
    anchor_history = anchor.reindex(anchor_dates.ravel()).to_numpy().reshape(-1, 8)
    center = mat["center"].astype(float)
    scale = mat["scale"].astype(float)
    feature = np.column_stack([
        center, anchor_history, scale, history[:, :, [-1, -2, -7, -14, -28]].reshape(len(dates), -1),
        history[:, :, -7:].mean(axis=2), history[:, :, -14:].mean(axis=2), history.mean(axis=2),
        calendar(dates), np.eye(7)[dates.dayofweek],
    ])
    if not np.isfinite(feature).all() or not np.isfinite(history).all():
        raise ValueError("Missing price or calendar input")
    return {"x": feature, "history": history, "center": center, "scale": scale}

def frozen_training(regional, anchor):
    dates = pd.date_range(TRAIN_START, TRAIN_END)
    # Even the source frame passed into supervised fitting ends at the training boundary.
    train_regional = regional.loc[:TRAIN_END]
    data = design(train_regional, anchor.loc[:TRAIN_END], dates)
    y = train_regional.reindex(dates)[ZONES].to_numpy()
    if not np.isfinite(y).all():
        raise ValueError("Incomplete training labels")
    residual = (y - data["center"]) / data["scale"]
    return data["x"], residual

def predict(regional, anchor, features):
    """features contains no target or intervening settlement prices."""
    train, residual = frozen_training(regional, anchor)
    scaler = StandardScaler().fit(train)
    x = scaler.transform(train)
    with threadpool_limits(limits=2):
        net = MLPRegressor(hidden_layer_sizes=(48, 24), alpha=0.1, batch_size=64,
                           learning_rate_init=0.001, random_state=SEED, shuffle=True)
        for _ in range(64):
            net.partial_fit(x, residual)
        point = features["center"] + features["scale"] * net.predict(scaler.transform(features["x"]))
        forest = []
        for z in range(len(ZONES)):
            model = RandomForestQuantileRegressor(n_estimators=128, min_samples_leaf=8, max_depth=12,
                                                   max_features=0.65, max_samples_leaf=None, random_state=SEED,
                                                   n_jobs=2)
            model.fit(train, residual[:, z])
            q = model.predict(features["x"], quantiles=QUANTILES)
            forest.append(features["center"][:, z, None] + features["scale"][:, z, None] * q)
    # Forecast the regional level at horizon 21, then apply the same observed
    # NO2-anchor adjustment as the incumbent's input-matched benchmark.
    torch.set_num_threads(2)
    pipeline = BaseChronosPipeline.from_pretrained(str(model_folder()), device_map="cpu",
                                                torch_dtype=torch.float32, local_files_only=True)
    history = features["history"]
    sequences = torch.tensor(history.reshape(-1, LOOKBACK), dtype=torch.float32)
    parts = []
    with torch.inference_mode():
        for batch in sequences.split(96):
            q, _ = pipeline.predict_quantiles(batch, prediction_length=SETTLEMENT_LAG, quantile_levels=QUANTILES)
            parts.append(q[:, -1, :].numpy())
    bolt = np.concatenate(parts).reshape(len(history), len(ZONES), len(QUANTILES))
    shift = features["center"] - history[:, :, -7:].mean(axis=2)
    bolt = np.sort(bolt + shift[:, :, None], axis=2)
    result = {"epf_mlp": point[:, :, None], "quantile_forest": np.stack(forest, axis=1), "chronos_bolt": bolt}
    if not all(np.isfinite(v).all() and np.all(np.diff(v, axis=2) >= 0) for v in result.values()):
        raise ValueError("Non-finite or crossed forecasts")
    return result

def model_values(output, i, z):
    values = {}
    for name, cubes in output.items():
        q = cubes[i, z].round(4).tolist()
        values[name] = {"p50": q[0]} if len(q) == 1 else dict(zip(("p10","p50","p90"), q, strict=True))
    return values

def versions():
    return {name: version(name) for name in ("scikit-learn","torch","numpy","pandas","quantile-forest",
                                             "chronos-forecasting","transformers","accelerate","safetensors")}
