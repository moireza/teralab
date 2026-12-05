"""Issue the next eligible NO2 forecast and score older releases without overwriting them."""
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT/'dist/data/forward'
CLI=ROOT/'research/price/forward_ledger.py'


def update():
    now=datetime.now(ZoneInfo('Europe/Oslo'))
    if now.hour<14:raise SystemExit('Run after 14.00 Europe/Oslo, after the latest auction.')
    next_day=now.date()+timedelta(days=1)
    errors=[]
    jobs=[('issue',(next_day+timedelta(days=1)).isoformat())]
    for f in sorted(ARCHIVE.glob('*.forecast.json')):
        target=f.name.split('.')[0]
        if target<=next_day.isoformat() and not (ARCHIVE/(target+'.score.json')).exists():jobs.append(('score',target))
    for action,date in jobs:
        result=subprocess.run([sys.executable,str(CLI),action,date,'--archive',str(ARCHIVE),'--cache',str(ROOT/'.forecast-cache'/date)])
        if result.returncode:errors.append(action+' '+date)
    subprocess.run([sys.executable,str(ROOT/'scripts/build_site.py')],check=True)
    if errors:raise SystemExit('Re-run to retry incomplete records: '+', '.join(errors))

if __name__=='__main__':update()
