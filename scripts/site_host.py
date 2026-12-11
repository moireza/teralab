"""Public addresses of the site and its open-source repository."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "scripts/site-origin.txt"
LINKEDIN = "https://www.linkedin.com/in/moireza/"
CONTACT_EMAIL = "kontakt@teralab.no"
LINKEDIN_PAGE = "https://www.linkedin.com/company/teralab-no/"  # TeraLab company page
GITHUB = "https://github.com/moireza/teralab"
SOURCE_ZIP = GITHUB + "/archive/refs/heads/main.zip"


def repository_url():
    return GITHUB


def public_origin():
    return os.environ.get("OBSERVATORY_URL", STATE.read_text().strip()).rstrip("/")
