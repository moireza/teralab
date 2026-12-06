"""Promote the public origin only after the custom HTTPS host serves this release."""
import os
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "scripts/site-origin.txt"
CUSTOM = "https://teralab.no"
MARKER = "/assets/teralab-site.txt"


def public_origin():
    return os.environ.get("OBSERVATORY_URL", STATE.read_text().strip()).rstrip("/")


def promote():
    if STATE.read_text().strip() == CUSTOM:
        return
    try:
        with urlopen(CUSTOM + MARKER, timeout=8) as response:
            peer = urlsplit(response.geturl())
            matches = (response.status == 200 and peer.scheme == "https" and peer.hostname == "teralab.no"
                       and response.read(256) == (ROOT / "dist" / MARKER.lstrip("/")).read_bytes())
    except (URLError, OSError):
        matches = False
    if matches:
        STATE.write_text(CUSTOM + "\n")
        print("Verified the custom HTTPS origin for publication.")


if __name__ == "__main__":
    promote()
