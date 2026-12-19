"""Render the News section (/notes/), Norwegian pages around Norwegian posts, from content/notes/<YYYY-MM-DD>-<slug>/note.json and its chart.

The schema is documented in content/notes/README.md. An invalid note stops the build with the folder name in the error.
"""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from email.utils import format_datetime
import json
from pathlib import Path
import re
import shutil
import struct
from xml.etree import ElementTree as ET

from site_host import LINKEDIN_PAGE
from ui import DIST, HOST, ROOT, day, e, layout

CONTENT = ROOT / "content/notes"
FOLDER = re.compile(r"(\d{4}-\d{2}-\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)")
FIELDS = {"date", "slug", "title", "text", "image", "alt", "sources", "linkedin_url", "tags"}
PNG = b"\x89PNG\r\n\x1a\n"
HEART = "M12 20.5s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.6a4.3 4.3 0 0 1 7.5 2.7c0 5.6-7.5 10.2-7.5 10.2Z"



def text_field(note, key, limit):
    value = note[key]
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{key} must be non-empty text of at most {limit} characters")
    return value.strip()


def iso_date(value, key):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a date in YYYY-MM-DD form") from None


def load_note(folder):
    """Return a validated note dictionary with the parsed date and chart bytes."""
    match = FOLDER.fullmatch(folder.name)
    if not match:
        raise ValueError("the folder name must be <YYYY-MM-DD>-<slug> with a lowercase ASCII slug")
    # Notes are published as they are, so only plain files the schema names may sit in the folder.
    entries = list(folder.iterdir())
    if folder.is_symlink() or any(p.is_symlink() or not p.is_file() for p in entries):
        raise ValueError("a note folder may only contain regular files, no links or subfolders")
    note = json.loads((folder / "note.json").read_text(encoding="utf-8"))
    if not isinstance(note, dict) or set(note) != FIELDS:
        raise ValueError(f"note.json must have exactly the fields {sorted(FIELDS)}")
    if note["date"] != match[1] or note["slug"] != match[2]:
        raise ValueError("date and slug must match the folder name")
    clean = {"date": iso_date(note["date"], "date"), "slug": note["slug"],
             "title": text_field(note, "title", 120), "text": text_field(note, "text", 5000),
             "alt": text_field(note, "alt", 400)}
    image = note["image"]
    if not isinstance(image, str) or not re.fullmatch(r"[a-z0-9-]+\.png", image) or not (folder / image).is_file():
        raise ValueError("image must name a lowercase .png file in the note folder")
    if {p.name for p in entries} != {"note.json", image}:
        raise ValueError(f"a note folder may only contain note.json and {image}")
    chart = (folder / image).read_bytes()
    if not chart.startswith(PNG) or len(chart) < 24:
        raise ValueError("image is not a PNG file")
    clean["image"], clean["chart"] = image, chart
    clean["size"] = struct.unpack(">II", chart[16:24])
    sources = note["sources"]
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources must list at least one source")
    clean["sources"] = []
    for source in sources:
        if not isinstance(source, dict) or set(source) != {"name", "url", "retrieved"}:
            raise ValueError("each source needs exactly name, url and retrieved")
        if not isinstance(source["url"], str) or not source["url"].startswith("https://"):
            raise ValueError("source urls must use https")
        clean["sources"].append({"name": text_field(source, "name", 200), "url": source["url"],
                                 "retrieved": iso_date(source["retrieved"], "retrieved")})
    linkedin = note["linkedin_url"]
    if linkedin is not None and not (isinstance(linkedin, str) and linkedin.startswith("https://www.linkedin.com/")):
        raise ValueError("linkedin_url must be null or a https://www.linkedin.com/ address")
    clean["linkedin_url"] = linkedin
    tags = note["tags"]
    if not isinstance(tags, list) or not all(isinstance(t, str) and re.fullmatch(r"[a-z0-9æøå-]+", t) for t in tags):
        raise ValueError("tags must be a list of lowercase words")
    clean["tags"] = tags
    return clean


def load_notes(content=CONTENT):
    notes, slugs, titles = [], set(), set()
    for folder in sorted(p for p in content.glob("*") if p.is_dir()) if content.is_dir() else []:
        try:
            note = load_note(folder)
        except (ValueError, KeyError, json.JSONDecodeError, FileNotFoundError) as error:
            raise ValueError(f"content/notes/{folder.name}: {error}") from None
        if note["slug"] in slugs or note["title"] in titles:
            raise ValueError(f"content/notes/{folder.name}: slug and title must be unique")
        slugs.add(note["slug"]); titles.add(note["title"])
        notes.append(note)
    return sorted(notes, key=lambda n: (n["date"], n["slug"]), reverse=True)


def paragraphs(text):
    return [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]


def summary(text, limit=155):
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit].rsplit(" ", 1)[0] + "…"


def note_card(note, heading=None):
    """One note as a feed post: avatar and date, the full text, the chart in full width, then sources and links.

    The whole card is one stretched link to the LinkedIn post, or to the company page until the post exists, so a click
    anywhere sends readers there. The source links sit above it and still work on their own."""
    url = f"/notes/{note['slug']}/"
    width, height = note["size"]
    text = "".join("<p>" + "<br>".join(e(line) for line in part.splitlines()) + "</p>" for part in paragraphs(note["text"]))
    if note["tags"]:
        text += '<p class="note-tags">' + " ".join("#" + e(t) for t in note["tags"]) + "</p>"
    sources = ", ".join(f'<a href="{e(s["url"])}" target="_blank" rel="noreferrer">{e(s["name"])}</a>' for s in note["sources"])
    links = [f"<span>Kilde: {sources}</span>"]
    linkedin = note["linkedin_url"] or LINKEDIN_PAGE
    if linkedin:
        target = "post" if note["linkedin_url"] else "company"
        links.append(f'<a class="note-card-link" href="{e(linkedin)}" target="_blank" rel="noopener" data-linkedin-click '
                     f'data-slug="{note["slug"]}" data-target="{target}">Se på LinkedIn</a>')
    # The like is kept in the reader's own browser (motion.js); the button sits above the stretched card link.
    links.append(f'<button type="button" class="like" data-like="{note["slug"]}" aria-pressed="false" aria-label="Lik innlegget">'
                 f'<svg viewBox="0 0 24 24" aria-hidden="true"><clipPath id="heart-{note["slug"]}"><path d="{HEART}"/></clipPath>'
                 f'<g clip-path="url(#heart-{note["slug"]})"><path class="liquid" d="M-12 13q3-2 6 0t6 0 6 0 6 0 6 0 6 0 6 0 6 0V32H-12Z"/></g>'
                 f'<path d="{HEART}"/></svg><span>Lik</span></button>')
    return (f'<article class="card note-card"><header class="note-head"><img class="note-avatar" src="/assets/teralab-mark.svg" alt="" width="40" height="40">'
            f'<div><strong>TeraLab</strong><span class="note-date"><time datetime="{note["date"].isoformat()}">{day(note["date"])}</time></span></div></header>'
            + (f'<{heading} class="sr-only" lang="nb">{e(note["title"])}</{heading}>' if heading else "")
            + f'<div class="note-text" lang="nb">{text}</div>'
            + f'<img class="note-image" src="{url}{note["image"]}" alt="{e(note["alt"])}" lang="nb" width="{width}" height="{height}">'
            + f'<footer class="note-foot">{"".join(links)}</footer></article>')


def note_body(note):
    sources = "".join(f'<li><a class="textlink" href="{e(s["url"])}" target="_blank" rel="noreferrer">{e(s["name"])}</a>'
                      f' <span class="muted">(hentet {day(s["retrieved"])})</span></li>' for s in note["sources"])
    return (f'<div class="pagehead"><p class="crumb"><a href="/notes/">Nyheter</a></p><h1 class="note-title" lang="nb">{e(note["title"])}</h1></div>'
            f'<div class="note-feed">{note_card(note)}'
            f'<h2 class="note-sources-title">Kilder</h2><ul class="note-sources">{sources}</ul>'
            '<p class="footlinks rule"><a class="textlink" href="/notes/">Alle nyheter</a><a class="textlink" href="/notes/feed.xml">RSS</a></p></div>')


def index_body(notes):
    feed_items = "".join(note_card(n, "h2") for n in notes) if notes else '<p class="hint">Ingen nyheter ennå.</p>'
    return ('<div class="pagehead"><h1>Nyheter.</h1></div>'
            f'<div class="note-feed">{feed_items}<p class="footlinks rule"><a class="textlink" href="/notes/feed.xml">RSS-strøm</a></p></div>')


def article(note):
    """NewsArticle data for search engines and AI answers. The post itself is Norwegian."""
    url = f"{HOST}/notes/{note['slug']}/"
    node = {"@type": "NewsArticle", "@id": url + "#article", "url": url, "mainEntityOfPage": url,
            "headline": note["title"], "articleBody": note["text"], "inLanguage": "nb",
            "datePublished": note["date"].isoformat(), "image": url + note["image"],
            "author": {"@id": HOST + "/#organization"}, "publisher": {"@id": HOST + "/#organization"},
            "citation": [s["url"] for s in note["sources"]], "keywords": note["tags"]}
    if note["linkedin_url"]:
        node["sameAs"] = note["linkedin_url"]
    return node


def feed(notes):
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    for tag, text in (("title", "TeraLab Nyheter"), ("link", HOST + "/notes/"), ("language", "nb"),
                      ("description", "Korte innlegg om det norske kraftmarkedet fra TeraLab, hver med ett diagram og kilden.")):
        ET.SubElement(channel, tag).text = text
    for n in notes:
        item = ET.SubElement(channel, "item")
        link = f"{HOST}/notes/{n['slug']}/"
        published = datetime(n["date"].year, n["date"].month, n["date"].day, tzinfo=timezone.utc)
        for tag, text in (("title", n["title"]), ("link", link), ("guid", link),
                          ("pubDate", format_datetime(published)), ("description", n["text"])):
            ET.SubElement(item, tag).text = text
        ET.SubElement(item, "enclosure", url=link + n["image"], length=str(len(n["chart"])), type="image/png")
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def build_notes(content=CONTENT, out=DIST / "notes", today=None):
    """Rebuild out/ from scratch so a deleted note also leaves the sitemap.

    Every note is validated, but a note is published only from its date (Oslo time), so posts can be planned ahead."""
    today = today or datetime.now(ZoneInfo("Europe/Oslo")).date()
    notes = [n for n in load_notes(content) if n["date"] <= today]
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    write = lambda path, html: (path.parent.mkdir(parents=True, exist_ok=True), path.write_text(html, encoding="utf-8"))
    write(out / "index.html", layout("/notes/", "Nyheter", "Korte innlegg om det norske kraftmarkedet fra TeraLab, hver med ett diagram og kilden.",
                                     '<div class="wrap content">' + index_body(notes) + "</div>"))
    for n in notes:
        folder = out / n["slug"]
        write(folder / "index.html", layout(f"/notes/{n['slug']}/", n["title"], summary(n["text"]), '<div class="wrap content">' + note_body(n) + "</div>",
                                            image=f"{HOST}/notes/{n['slug']}/{n['image']}", article=article(n)))
        (folder / n["image"]).write_bytes(n["chart"])
    (out / "feed.xml").write_bytes(feed(notes))
    return notes
