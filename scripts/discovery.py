"""Publish canonical pages with the date their searchable content last changed."""
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "assets/search-pages.json"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def signature(html):
    # The layout, consent controls and navigation can change independently of a result.
    body = re.search(r"<main\b[^>]*>(.*?)</main>", html, re.S)
    head = re.findall(r'<title>[^<]+</title>|<meta name="description"[^>]+>|<script type="application/ld\+json">.*?</script>', html, re.S)
    content = "\n".join([*head, body[1] if body else html])
    return sha256(content.encode()).hexdigest()


def write_discovery(dist, origin):
    manifest = dist / MANIFEST
    previous = json.loads(manifest.read_text()) if manifest.exists() else {}
    old = previous.get("pages", {}) if previous.get("origin") == origin else {}
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pages = {}
    ET.register_namespace("", SITEMAP_NS)
    root = ET.Element(f"{{{SITEMAP_NS}}}urlset")
    for path in sorted(dist.rglob("index.html")):
        folder = path.parent.relative_to(dist).as_posix()
        route = "/" if folder == "." else f"/{folder}/"
        digest = signature(path.read_text())
        prior = old.get(route, {})
        changed = prior["modified"] if prior.get("sha256") == digest else stamp
        pages[route] = {"sha256": digest, "modified": changed}
        url = ET.SubElement(root, f"{{{SITEMAP_NS}}}url")
        ET.SubElement(url, f"{{{SITEMAP_NS}}}loc").text = origin + route
        ET.SubElement(url, f"{{{SITEMAP_NS}}}lastmod").text = changed
    ET.ElementTree(root).write(dist / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    manifest.write_text(json.dumps({"origin": origin, "pages": pages}, indent=2) + "\n")
    # Chart archives are content-hashed and replaced on every build. A crawler that keeps an old address
    # reports it as "Not found (404)", so no crawler is sent there. Pages load them only when a reader asks.
    # The folders under data/ hold one raw file per day, area or run. Search Console listed them as "Crawled -
    # currently not indexed", and JSON took a third of Google's crawl. The files directly in data/ stay open.
    archives = sorted(path.name for path in (dist / "data").glob("*/"))
    blocked = "".join(f"Disallow: {path}\n" for path in ("/assets/chart-data/", *(f"/data/{name}/" for name in archives)))
    (dist / "robots.txt").write_text(f"User-agent: *\n{blocked}Sitemap: {origin}/sitemap.xml\n")
    key = (ROOT / "scripts/indexnow-key.txt").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{32}", key):
        raise ValueError("Invalid public IndexNow key")
    (dist / (key + ".txt")).write_text(key + "\n")


def search_settings():
    path = ROOT / "scripts/search-settings.json"
    values = json.loads(path.read_text())
    patterns = {"google": r"[A-Za-z0-9_-]+", "bing": r"[A-Fa-f0-9]+", "posthog": r"phc_[A-Za-z0-9]+"}
    for key, pattern in patterns.items():
        if key in values and not re.fullmatch(pattern, values[key]):
            raise ValueError("Invalid public verification or project value for " + key)
    if values.get("region", "eu") not in ("eu", "us") or set(values) - {*patterns, "region"}:
        raise ValueError("Unexpected search or analytics setting")
    return values


def integration_tags(settings, home):
    tags = []
    if home:
        for key, name in (("google", "google-site-verification"), ("bing", "msvalidate.01")):
            if key in settings:
                tags.append(f'<meta name="{name}" content="{escape(settings[key], quote=True)}">')
    if "posthog" in settings:
        tags.append('<link rel="stylesheet" href="/assets/analytics.css">')
        tags.append(f'<script defer src="/assets/analytics.js" data-region="{settings.get("region", "eu")}" data-project="{escape(settings["posthog"], quote=True)}"></script>')
    return "".join(tags)
