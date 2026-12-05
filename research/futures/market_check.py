"""Compare a frozen EEX NO2 week forecast with a private pre-delivery order book."""
import argparse
import csv
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = timezone.utc
OSLO = ZoneInfo("Europe/Oslo")
CONTRACT = "EEX_NO2_BASE_WEEK"
FIELDS = ("dataset_kind","contract","delivery_monday","forecast_id","forecast_utc",
          "quote_utc","decision_utc","model_eur_mwh","bid_eur_mwh","ask_eur_mwh",
          "cost_eur_mwh","settled_utc","final_eur_mwh")


def utc_stamp(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("Supply UTC with Z or +00:00.")
    return stamp


def number(value):
    try:
        val = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"Invalid number {value!r}.") from exc
    if not val.is_finite():
        raise ValueError(f"Expected a finite number, received {value!r}.")
    return val


def rounded(val):
    return None if val is None else float(round(val, 6))


def score_row(row, as_of, max_quote_age):
    if any(row.get(key) is None for key in FIELDS):
        raise ValueError("Missing named fields or incomplete CSV row.")
    dataset = row["dataset_kind"]
    if dataset not in {"synthetic","user_supplied"} or row["contract"] != CONTRACT:
        raise ValueError("Use a synthetic or user_supplied EEX_NO2_BASE_WEEK row.")
    monday = date.fromisoformat(row["delivery_monday"])
    if monday.weekday() != 0:
        raise ValueError("Delivery must start on a Norwegian Monday.")
    start = datetime.combine(monday, time(), OSLO).astimezone(UTC)
    end = datetime.combine(monday + timedelta(weeks=1), time(), OSLO).astimezone(UTC)
    forecast, quote, decision = (utc_stamp(row[key]) for key in ("forecast_utc","quote_utc","decision_utc"))
    if not row["forecast_id"].strip() or forecast > decision or quote > decision or decision >= start:
        raise ValueError("Require a forecast ID and a decision before delivery with forecast and quote known.")
    if decision > as_of:
        raise ValueError("The decision is after the evaluation cutoff.")
    if decision - quote > max_quote_age:
        raise ValueError("Quote exceeds the selected maximum age.")
    model, bid, ask, cost = (number(row[key]) for key in ("model_eur_mwh","bid_eur_mwh","ask_eur_mwh","cost_eur_mwh"))
    if bid > ask or cost < 0:
        raise ValueError("The order book is crossed or the round-trip cost is negative.")
    mid = (bid + ask) / 2
    side = "buy" if model - ask > cost else "sell" if bid - model > cost else "flat"
    output = {
        "delivery_monday":monday.isoformat(), "forecast_id":row["forecast_id"], "decision_utc":decision.isoformat(),
        "hours":int((end-start).total_seconds()/3600), "signal":side,
        "model_minus_mid_eur_mwh":rounded(model-mid), "model_abs_error_eur_mwh":None,
        "mid_abs_error_eur_mwh":None, "touch_to_final_after_cost_eur_mwh":None, "closer":None
    }
    final_text, settled_text = row["final_eur_mwh"].strip(), row["settled_utc"].strip()
    if bool(final_text) != bool(settled_text):
        raise ValueError("Supply the official final index and its publication time together.")
    if not settled_text:
        return output, None
    settled = utc_stamp(settled_text)
    if settled < end:
        raise ValueError("The official final publication predates the end of this Sunday-ending delivery week.")
    if settled > as_of:
        return output, None
    final = number(final_text)
    model_error, mid_error = abs(model-final), abs(mid-final)
    output["closer"] = "model" if model_error < mid_error else "market" if mid_error < model_error else "tie"
    output["model_abs_error_eur_mwh"] = rounded(model_error)
    output["mid_abs_error_eur_mwh"] = rounded(mid_error)
    if side != "flat":
        difference = final - ask - cost if side == "buy" else bid - final - cost
        output["touch_to_final_after_cost_eur_mwh"] = rounded(difference)
    return output, (model_error, mid_error)


def compare(rows, as_of, max_quote_minutes=5):
    if as_of.utcoffset() is None:
        raise ValueError("Evaluation cutoff must include its UTC offset.")
    max_age = timedelta(minutes=max_quote_minutes)
    if max_age < timedelta():
        raise ValueError("Negative maximum quote age.")
    rows, outputs, errors = list(rows), [], []
    if not rows:
        raise ValueError("No records.")
    if {r.get("dataset_kind") for r in rows} not in ({"synthetic"}, {"user_supplied"}):
        raise ValueError("Keep constructed and user-supplied records in separate files.")
    seen = set()
    for i, row in enumerate(rows, start=2):
        try:
            result, err = score_row(row, as_of, max_age)
        except (TypeError, ValueError, InvalidOperation) as exc:
            raise ValueError(f"CSV row {i}: {exc}") from exc
        monday = result["delivery_monday"]
        if monday in seen:
            raise ValueError(f"More than one decision for {monday}. Apply one fixed sampling rule per week.")
        seen.add(monday)
        outputs.append(result)
        if err is not None:
            errors.append(err)
    n = len(errors)
    model_total = sum((e[0] for e in errors), Decimal(0))
    mid_total = sum((e[1] for e in errors), Decimal(0))
    return {
        "dataset_kind":rows[0]["dataset_kind"], "contract":CONTRACT, "cutoff_utc":as_of.astimezone(UTC).isoformat(),
        "scored_weeks":n, "unscored_weeks":len(rows)-n,
        "model_mae_eur_mwh":rounded(model_total/n) if n else None, "market_mid_mae_eur_mwh":rounded(mid_total/n) if n else None,
        "skill_pct_vs_mid":rounded(100*(1-model_total/mid_total)) if mid_total else None,
        "model_closer":sum(r["closer"]=="model" for r in outputs),
        "market_closer":sum(r["closer"]=="market" for r in outputs),
        "ties":sum(r["closer"]=="tie" for r in outputs),
        "rows":sorted(outputs,key=lambda r:r["delivery_monday"])
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--as-of", type=utc_stamp, default=datetime.now(UTC), help="Explicit UTC scoring cutoff")
    parser.add_argument("--max-quote-minutes", type=float, default=5)
    args = parser.parse_args()
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as src:
            reader = csv.DictReader(src)
            if len(set(reader.fieldnames or [])) != len(reader.fieldnames or []) or set(FIELDS) - set(reader.fieldnames or []):
                raise ValueError("Include every named column in demo-market.csv once.")
            result = compare(reader, args.as_of, args.max_quote_minutes)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, OverflowError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
