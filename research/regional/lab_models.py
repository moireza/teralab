"""Three further daily models for the five areas, on the same inputs and calibration window as the regional models.

Version 2 re-estimates the network and the forest at every issue and works on the area hyperbolic sine scale. The
pretrained transformer reads 1 024 days of prices. MODEL-LAB.md lists the source of every setting."""
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from regional_model import SETTLEMENT_LAG, THREADS, ZONES, calendar, design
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
FOREST = dict(n_estimators=300, min_samples_leaf=5, max_features=0.5, random_state=SEED)
NETWORK = dict(hidden_layer_sizes=(64,), alpha=10.0, learning_rate_init=0.001, batch_size=64, max_iter=300,
               early_stopping=True, validation_fraction=0.2, n_iter_no_change=20)
MEMBERS = 4
CALENDAR = calendar(pd.DatetimeIndex(["2026-01-01"])).shape[1]
CONTEXT = 1024  # days: the accuracy of Chronos rises with the context up to this length (Ansari et al. 2024, figure 11)
SENSITIVITY = 56  # days for the area's daily pass-through of a NO2 change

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

def neural(data):
    """One network for all five areas at once: the mean of four fits, each stopped early on a held-out fifth."""
    train = data["train"]
    # The calendar is the same in every area, so it enters once.
    own = data["x"].shape[2] - CALENDAR
    x = np.column_stack([data["x"][:, :, :own].reshape(len(data["x"]), -1), data["x"][:, 0, own:]])
    scaler, spread = StandardScaler().fit(x[train]), data["y"][train].std(axis=0)
    fits = [MLPRegressor(**NETWORK, random_state=SEED + i).fit(scaler.transform(x[train]), data["y"][train] / spread)
            for i in range(MEMBERS)]
    return np.mean([f.predict(scaler.transform(x[-1:]))[0] for f in fits], axis=0) * spread + data["base"][-1]

def forest(data):
    """Conditional quantiles from one forest per area (Meinshausen 2006)."""
    train = data["train"]
    return np.stack([data["base"][-1, z] + RandomForestQuantileRegressor(**FOREST, n_jobs=THREADS).fit(
        data["x"][train, z], data["y"][train, z]).predict(data["x"][-1:, z], quantiles=QUANTILES)[0] for z in range(len(ZONES))])

def pretrained(data):
    """Chronos-Bolt one day ahead, on the area series extended by the two days the NO2 auction has already priced.

    Each extension is the newest area price moved by the cleared NO2 change times the area's daily pass-through over
    56 days, capped at one. Moving the forecast afterwards instead counted the jump twice after a price dip."""
    torch.set_num_threads(THREADS)
    if not hasattr(pretrained, "pipeline"):
        pretrained.pipeline = BaseChronosPipeline.from_pretrained(str(model_folder()), device_map="cpu",
                                                                 torch_dtype=torch.float32, local_files_only=True)
    local = np.arcsinh(data["prices"])
    market = np.arcsinh(data["anchor"]["mean"])
    last = local.index[-1]
    span = pd.date_range(last - pd.Timedelta(days=SENSITIVITY - 1), last)
    series = []
    for zone in ZONES:
        own = local[zone]
        y = (own - own.shift(1)).reindex(span).to_numpy()
        x = (market - market.shift(1)).reindex(span).to_numpy()
        share = np.clip(np.nansum(x * y) / max(np.nansum(x * x), 1e-9), 0, 1)
        known = own.dropna().to_numpy()[-(CONTEXT - SETTLEMENT_LAG + 1):]
        bridge = [known[-1] + share * (market[last + pd.Timedelta(days=k)] - market[last]) for k in range(1, SETTLEMENT_LAG)]
        series.append(torch.tensor(np.r_[known, bridge], dtype=torch.float32))
    with torch.inference_mode():
        q, _ = pretrained.pipeline.predict_quantiles(series, prediction_length=1, quantile_levels=QUANTILES)
    return np.sort(q[:, -1].numpy().astype(float), axis=1)

def predict(prices, anchor, target):
    """{model: prices for each area and quantile} for one delivery day. Nothing after the issue-time cut is read."""
    data = design(prices, anchor, target)
    with threadpool_limits(limits=THREADS):
        result = {"epf_mlp": neural(data)[:, None], "quantile_forest": forest(data)}
    result["chronos_bolt"] = pretrained(data)
    result = {name: np.sinh(value) for name, value in result.items()}
    if not all(np.isfinite(v).all() and np.all(np.diff(v, axis=1) >= 0) for v in result.values()):
        raise ValueError("Non-finite or crossed forecasts")
    return result

def model_values(output, z):
    values = {}
    for name, areas in output.items():
        q = [round(float(v), 4) for v in areas[z]]
        values[name] = {"p50": q[0]} if len(q) == 1 else dict(zip(("p10","p50","p90"), q, strict=True))
    return values

def versions():
    return {name: version(name) for name in ("scikit-learn","torch","numpy","pandas","quantile-forest",
                                             "chronos-forecasting","transformers","accelerate","safetensors")}
