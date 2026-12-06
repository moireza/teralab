"""Notify participating search engines after a release is publicly readable."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from discovery import MANIFEST, ROOT

ORIGIN = "https://teralab.no"
ENDPOINT = "https://api.indexnow.org/indexnow"
AGENT = "TeraLab-publication/1.0"


def read_live(path):
    url = ORIGIN + "/" + path
    with urlopen(Request(url, headers={"User-Agent": AGENT, "Cache-Control": "no-cache"}), timeout=30) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("Unexpected production response for " + path)
        return response.read()


def changed_routes(previous, current):
    return sorted(route for route in previous.keys() | current.keys() if previous.get(route) != current.get(route))


def notify(state_path):
    key = (ROOT / "scripts/indexnow-key.txt").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{32}", key) or read_live(key+".txt").decode().strip() != key:
        raise ValueError("The production IndexNow key could not be verified")
    manifest = json.loads(read_live(MANIFEST))
    if manifest["origin"] != ORIGIN:
        raise ValueError("Search manifest has the wrong origin")
    current = {route: row["sha256"] for route, row in manifest["pages"].items()}
    canonical = {node.text for node in ET.fromstring(read_live("sitemap.xml")).findall("{*}url/{*}loc")}
    if not current or canonical != {ORIGIN + route for route in current}:
        raise ValueError("The live sitemap and search manifest disagree")
    previous = json.loads(state_path.read_text())["pages"] if state_path.exists() else {}
    changed = changed_routes(previous, current)
    if not changed:
        print("No changed pages since the last accepted submission.")
        return
    if any(not re.fullmatch(r"/(?:[a-z0-9-]+/)*", route) for route in changed):
        raise ValueError("A route is outside the canonical site")
    status = 200
    for first in range(0, len(changed), 10000):
        urls = [ORIGIN + route for route in changed[first:first+10000]]
        payload = {"host":"teralab.no", "key":key, "keyLocation":ORIGIN+"/"+key+".txt", "urlList":urls}
        request = Request(ENDPOINT, data=json.dumps(payload).encode(), headers={
            "User-Agent":AGENT, "Content-Type":"application/json; charset=utf-8"})
        with urlopen(request, timeout=30) as response:
            if response.status not in (200,202):
                raise ValueError(f"Unexpected IndexNow response {response.status}")
            status = max(status, response.status)
            print(f"IndexNow HTTP {response.status} for {len(urls)} URLs.")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(".tmp")
    ack = {"pages":current, "httpStatus":status, "receivedAt":datetime.now(timezone.utc).isoformat(timespec="seconds")}
    tmp.write_text(json.dumps(ack, sort_keys=True, indent=2) + "\n")
    os.replace(tmp, state_path)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--state", type=Path, default=ROOT / ".forecast-cache/indexnow.json")
    notify(args.parse_args().state)
