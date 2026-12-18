"""Run the daily archive jobs, write a public run receipt and rebuild the static site."""
import argparse
import fcntl
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dist/data"
ARCHIVE = DATA / "forward"
RUNS = DATA / "runs"
RESEARCH = ROOT / "research"
OSLO = ZoneInfo("Europe/Oslo")


def clock():
    return datetime.now(timezone.utc).replace(microsecond=0)


def run_task(name, cmd):
    try:
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=540)
        print(f"{name}: {'OK' if result.returncode == 0 else 'failed'}", flush=True)
        if result.stdout:
            print(result.stdout.strip(), flush=True)
        if result.returncode and result.stderr:
            print(result.stderr.splitlines()[-1], file=sys.stderr)
        return {"step": name, "status": "ok" if result.returncode == 0 else "failed"}
    except subprocess.TimeoutExpired:
        return {"step": name, "status": "timeout"}
    except OSError as exc:
        print(f"{name} could not start ({type(exc).__name__})", file=sys.stderr)
        return {"step": name, "status": "failed"}


def write_receipt(record):
    RUNS.mkdir(parents=True, exist_ok=True)
    filename = re.sub(r"[^0-9TZ]", "", record["finishedAt"].replace("+00:00", "Z")) + ".json"
    path = RUNS / filename
    data = json.dumps(record, indent=2, sort_keys=True) + "\n"
    with NamedTemporaryFile(dir=RUNS, mode="w", delete=False) as temp:
        temp.write(data)
    try:
        os.chmod(temp.name, 0o644)
        os.link(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def regional_jobs(python, local):
    folder = DATA / "regional"
    cli = RESEARCH / "regional/regional_ledger.py"
    target = local.date() + timedelta(days=2 if local.hour >= 13 else 1)
    results = []
    for path in sorted(folder.glob("????-??-??.regional.forecast.json")):
        day = path.name.split(".")[0]
        if day < local.date().isoformat() and not (folder / (day + ".regional.score.json")).exists():
            results.append(run_task("Score five areas " + day, [python, str(cli), "score", day, "--archive", str(folder)]))
    label = "Issue five areas " + target.isoformat()
    if (folder / (target.isoformat() + ".regional.forecast.json")).exists():
        results.append({"step": label, "status": "already-issued"})
    elif local.hour == 12:
        results.append({"step": label, "status": "cutoff-passed"})
    else:
        results.append(run_task(label, [python, str(cli), "issue", target.isoformat(), "--archive", str(folder)]))
    lab = RESEARCH / "regional/lab_ledger.py"
    lab_folder = DATA / "model-lab"
    delivery = target.isoformat()
    shadow = lab_folder / (delivery + ".lab.forecast.json")
    if shadow.exists():
        results.append({"step": "Issue model portfolios " + delivery, "status": "already-issued"})
    elif local.hour != 12 and (folder / (delivery + ".regional.forecast.json")).exists():
        results.append(run_task("Issue model portfolios " + delivery, [python, str(lab), "issue", delivery]))
    elif local.hour != 12:
        results.append({"step": "Issue model portfolios " + delivery, "status": "failed"})
    blends = RESEARCH / "regional/combination_ledger.py"
    blend_folder = DATA / "combinations"
    if shadow.is_file() and local.hour != 12:
        results.append(run_task("Check dated model combinations " + delivery, [python,str(blends),"issue",delivery]))
    for path in sorted(lab_folder.glob("????-??-??.lab.forecast.json")):
        day = path.name[:10]
        if (folder / (day + ".regional.score.json")).is_file() and not (lab_folder / (day + ".lab.score.json")).exists():
            results.append(run_task("Score model portfolios " + day, [python, str(lab), "score", day]))
        if (lab_folder / (day + ".lab.score.json")).is_file() and not (lab_folder / (day + ".lab.reference.json")).exists():
            results.append(run_task("Match previous-day area prices " + day, [python, str(lab), "reference", day]))
    for path in sorted(blend_folder.glob("????-??-??.blend.forecast.json")):
        day = path.name[:10]
        if (folder/(day+".regional.score.json")).exists() and not (blend_folder/(day+".blend.score.json")).exists():
            results.append(run_task("Score model combinations " + day,[python,str(blends),"score",day]))
    return results


def reference_jobs(python, local):
    """The OLS reference re-estimates on the eSett archive, so it runs after the archive check."""
    cli = RESEARCH / "regional/reference_ledger.py"
    target = (local.date() + timedelta(days=2 if local.hour >= 13 else 1)).isoformat()
    label = "Issue OLS reference " + target
    if (DATA / "reference" / (target + ".reference.forecast.json")).exists():
        results = [{"step": label, "status": "already-issued"}]
    elif local.hour == 12:
        results = [{"step": label, "status": "cutoff-passed"}]
    else:
        results = [run_task(label, [python, str(cli), "issue", target])]
    return results + [run_task("Extend OLS reference replay", [sys.executable, str(cli), "backfill"])]


def research_jobs(python, local):
    """The research models read the eSett archive and the NO2 auction archive, so they run after both are refreshed."""
    cli = RESEARCH / "regional/research_ledger.py"
    target = (local.date() + timedelta(days=2 if local.hour >= 13 else 1)).isoformat()
    label = "Issue research models " + target
    results = [run_task("Extend research model replay", [python, str(cli), "backfill"])]
    if (DATA / "research" / (target + ".research.forecast.json")).exists():
        results.append({"step": label, "status": "already-issued"})
    elif local.hour == 12:
        results.append({"step": label, "status": "cutoff-passed"})
    else:
        results.append(run_task(label, [python, str(cli), "issue", target]))
    return results


def issue_and_score(python, options):
    now = clock()
    local = now.astimezone(OSLO)
    # Between the noon deadline and the next issue window, report the call already due.
    between_windows = 12 <= local.hour < 14
    delivery = local.date() + timedelta(days=1 if local.hour < 14 else 2)
    # The regional models read the published archives, so the area prices and the NO2 auction are refreshed first.
    results = [run_task("Check five-area price history", [sys.executable, str(ROOT / "scripts/refresh_regional_daily.py"), "--out", str(DATA)]),
               run_task("Refresh NO2 auction archive", [sys.executable, str(ROOT / "scripts/daily_fundamentals.py"), "--only", "spot"])]
    results += regional_jobs(python, local)
    cli = RESEARCH / "price/forward_ledger.py"
    settled_through = local.date() + timedelta(days=1 if local.hour >= 14 else 0)
    for path in sorted(ARCHIVE.glob("????-??-??.forecast.json")):
        target = path.name.split(".")[0]
        if target <= settled_through.isoformat() and not (ARCHIVE / (target + ".score.json")).exists():
            results.append(run_task("Score NO2 " + target, [python, str(cli), "score", target, "--archive", str(ARCHIVE)]))
    target = delivery.isoformat()
    forecast = ARCHIVE / (target + ".forecast.json")
    if forecast.exists():
        results.append({"step": "Issue NO2 " + target, "status": "already-issued"})
    elif between_windows:
        results.append({"step": "Issue NO2 " + target, "status": "cutoff-passed"})
    else:
        attempt = run_task("Issue NO2 " + target, [python, str(cli), "issue", target, "--archive", str(ARCHIVE),
                                                 "--cache", str(ROOT / ".forecast-cache" / target)])
        if attempt["status"] == "ok":
            attempt["status"] = "issued" if forecast.exists() else "failed"
        results.append(attempt)
    challenger = RESEARCH / "challenger/issue_challenger.py"
    if challenger.is_file():
        shadow = ARCHIVE / (target + ".challenger.forecast.json")
        if shadow.exists():
            results.append({"step": "Shadow CatBoost " + target, "status": "already-issued"})
        elif between_windows:
            results.append({"step": "Shadow CatBoost " + target, "status": "cutoff-passed"})
        else:
            results.append(run_task("Issue shadow CatBoost " + target,
                                    [python,str(challenger),"issue",target,"--archive",str(ARCHIVE)]))
        for path in sorted(ARCHIVE.glob("????-??-??.challenger.forecast.json")):
            day = path.name.split(".")[0]
            outcome = ARCHIVE / (day + ".score.json")
            if outcome.exists() and not (ARCHIVE / (day + ".challenger.score.json")).exists():
                results.append(run_task("Score shadow CatBoost " + day,
                                        [python,str(challenger),"score",day,"--archive",str(ARCHIVE),"--outcome",str(outcome)]))
    results.extend(reference_jobs(python, local))
    weather = RESEARCH / "weather-live/live_weather.py"
    if weather.is_file():
        results.append(run_task("Update five weather stations", [sys.executable, str(weather), "run",
                         "--state-dir", str(DATA / "weather-forward"), "--parameters", str(DATA / "weather-parameters.json"),
                         "--output", str(DATA / "weather-forward.json")]))
    balance = RESEARCH / "balancing/refresh_balancing.py"
    if balance.is_file():
        results.append(run_task("Update five balancing areas", [sys.executable, str(balance), "--nightly", "--out", str(DATA), "--cache", str(ROOT / ".forecast-cache" / "balancing")]))
    for name, script, status_file in [
        ("Refresh market fundamentals", "daily_fundamentals.py", "fundamentals-status.json"),
        ("Check official statistics", "official_statistics.py", "official-statistics-status.json"),
    ]:
        started = clock()
        step = run_task(name, [sys.executable, str(ROOT / "scripts" / script)])
        status_path = DATA / status_file
        report = json.loads(status_path.read_text()) if status_path.exists() else {}
        if report.get("startedAt") and datetime.fromisoformat(report["startedAt"]) >= started:
            step["sources"] = [{k: row.get(k) for k in ("id","name","period","status","lastSuccessfulCheck","reason")}
                               for row in report["sources"]]
        else:
            step["status"] = "failed"
        results.append(step)
    results.extend(research_jobs(python, local))
    if options.audit_origin == "scheduled":
        assert options.skip_receipt is False
    if not options.skip_receipt:
        write_receipt({"startedAt": now.isoformat(), "finishedAt": clock().isoformat(), "target": target, "operator": options.audit_origin,
                       "steps": results, "status": "complete" if all(r["status"] not in ("failed","timeout","cutoff-passed") for r in results) else "partial"})
    subprocess.run([sys.executable, str(ROOT / "scripts/build_site.py")], check=True)
    return any(r["status"] in ("failed","timeout","cutoff-passed") for r in results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-python", default=sys.executable)
    parser.add_argument("--audit-origin", choices=["manual", "scheduled"], default="manual")
    parser.add_argument("--skip-receipt", action="store_true")
    args = parser.parse_args()
    cache = ROOT / ".forecast-cache"
    cache.mkdir(exist_ok=True)
    with (cache / "publisher.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sys.exit(int(issue_and_score(args.model_python, args)))
