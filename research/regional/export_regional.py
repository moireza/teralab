"""Export the five forecasts in a published receipt to a flat reproducible CSV."""

import argparse
import csv
import hashlib
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("receipt", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    raw = args.receipt.read_bytes()
    r = json.loads(raw)
    if r["type"] != "regional_forecast" or r["retrospective"] is not False:
        raise ValueError("A prospective regional receipt is required")
    sha = hashlib.sha256(raw).hexdigest()
    with args.out.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "target",
                "zone",
                "issued_utc",
                "auction_cutoff_oslo",
                "unit",
                "forecast",
                "available_baseline",
                "lasso",
                "xgboost",
                "lightgbm",
                "nbeatsx",
                "latest_esett_delivery",
                "latest_no2_anchor_delivery",
                "receipt_sha256",
                "inputs_sha256",
            ]
        )
        for area in r["zoneOrder"]:
            row = r["zones"][area]
            vals = [
                row["forecast"],
                row["availableBaseline"],
                *[
                    row["models"][k]
                    for k in ["lasso", "xgboost", "lightgbm", "nbeatsx"]
                ],
            ]
            w.writerow(
                [
                    r["target"],
                    area,
                    r["origin"],
                    r["auctionCutoff"],
                    r["unit"],
                    *[f"{v:.4f}" for v in vals],
                    r["latestEligibleSettlement"],
                    r["latestEligibleNo2Anchor"],
                    sha,
                    r["inputSha256"],
                ]
            )


if __name__ == "__main__":
    main()
