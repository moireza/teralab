"""Promote the public origin only after the custom HTTPS host serves this release."""
import os
import json
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "scripts/site-origin.txt"
CUSTOM = "https://teralab.no"
MARKER = "/assets/teralab-site.txt"
LINKEDIN = "https://www.linkedin.com/in/moireza/"
LINKEDIN_PAGE = ""  # TeraLab company page, e.g. https://www.linkedin.com/company/teralab/
GITHUB = "https://github.com/moireza/teralab"
GITHUB_STATE = ROOT / "scripts/github-origin.txt"


def repository_url():
    if GITHUB_STATE.is_file() and GITHUB_STATE.read_text().strip() == GITHUB:
        return GITHUB
    return "/open-source/"


def verify_github():
    if repository_url() == GITHUB:
        return
    endpoint = "https://api.github.com/repos/moireza/teralab"
    try:
        with urlopen(Request(endpoint, headers={"User-Agent": "TeraLab-publication"}), timeout=8) as response:
            repo = json.load(response)
        if repo.get("private") is not False or repo.get("owner", {}).get("id") != 119359347 or repo.get("full_name", "").lower() != "moireza/teralab":
            return
        request = Request(endpoint + "/contents/dist" + MARKER, headers={
            "Accept": "application/vnd.github.raw+json", "User-Agent": "TeraLab-publication"})
        with urlopen(request, timeout=8) as response:
            marker = response.read(256)
    except (OSError, ValueError):
        return
    if marker == (ROOT / "dist" / MARKER.lstrip("/")).read_bytes():
        GITHUB_STATE.write_text(GITHUB + "\n")


def public_origin():
    return os.environ.get("OBSERVATORY_URL", STATE.read_text().strip()).rstrip("/")


def promote():
    verify_github()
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
