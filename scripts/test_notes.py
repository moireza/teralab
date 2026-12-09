from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from notes import build_notes

LATER = date(2026, 12, 31)  # Fixed "today" so the tests do not depend on when they run.

# Signature and IHDR header are all the build reads: 800 x 450 pixels.
CHART = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (800).to_bytes(4, "big") + (450).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"


def note(**changes):
    fields = {"date": "2026-12-09", "slug": "strompris-no2", "title": "Strømprisen i NO2 tok fri",
              "text": "Første avsnitt.\nMed linjeskift.\n\nAndre avsnitt <b>uten</b> HTML.", "image": "chart.png",
              "alt": "Linjegraf over døgnpris i NO2", "linkedin_url": None, "tags": ["no2", "spotpris"],
              "sources": [{"name": "Energy-Charts", "url": "https://www.energy-charts.info/", "retrieved": "2026-12-08"}]}
    return {**fields, **changes}


def write(content, folder, fields):
    path = content / folder
    path.mkdir(parents=True)
    (path / "note.json").write_text(json.dumps(fields, ensure_ascii=False), encoding="utf-8")
    (path / "chart.png").write_bytes(CHART)


class NotesTest(unittest.TestCase):
    def test_renders_norwegian_pages_feed_and_chart(self):
        with TemporaryDirectory() as directory:
            content, out = Path(directory, "content"), Path(directory, "notes")
            write(content, "2026-12-09-strompris-no2", note())
            build_notes(content, out, today=LATER)
            page = (out / "strompris-no2/index.html").read_text(encoding="utf-8")
            self.assertIn('<html lang="en">', page)
            self.assertIn('<div class="note-text" lang="nb">', page)
            self.assertIn('<meta property="og:type" content="article">', page)
            self.assertIn('"@type":"NewsArticle"', page)
            self.assertIn('content="https://teralab.no/notes/strompris-no2/chart.png"', page)
            self.assertIn('width="800" height="450"', page)
            self.assertIn("Med linjeskift", page)
            self.assertIn("&lt;b&gt;uten&lt;/b&gt;", page)
            self.assertIn("retrieved 8 Dec 2026", page)
            self.assertEqual((out / "strompris-no2/chart.png").read_bytes(), CHART)
            index = (out / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('href="/notes/strompris-no2/"', index)
            self.assertIn('data-slug="strompris-no2" data-target="company">See on LinkedIn</a>', index)
            self.assertIn("Andre avsnitt", index)
            item = ET.parse(out / "feed.xml").find("channel/item")
            self.assertEqual(item.findtext("link"), "https://teralab.no/notes/strompris-no2/")
            self.assertEqual(item.find("enclosure").get("url"), "https://teralab.no/notes/strompris-no2/chart.png")

    def test_future_notes_wait_and_the_chart_links_to_linkedin(self):
        with TemporaryDirectory() as directory:
            content, out = Path(directory, "content"), Path(directory, "notes")
            write(content, "2026-12-09-strompris-no2", note(linkedin_url="https://www.linkedin.com/feed/update/urn:li:activity:1/"))
            write(content, "2026-12-10-neste-sak", note(date="2026-12-10", slug="neste-sak", title="Neste sak"))
            build_notes(content, out, today=date(2026, 12, 9))
            self.assertFalse((out / "neste-sak").exists())
            self.assertNotIn("neste-sak", (out / "feed.xml").read_text(encoding="utf-8"))
            page = (out / "strompris-no2/index.html").read_text(encoding="utf-8")
            self.assertIn('<a class="note-card-link" href="https://www.linkedin.com/feed/update/urn:li:activity:1/" target="_blank" rel="noopener" data-linkedin-click data-slug="strompris-no2" data-target="post">', page)
            self.assertIn('<h1 class="note-title" lang="nb">Strømprisen i NO2 tok fri</h1>', page)
            build_notes(content, out, today=date(2026, 12, 10))
            self.assertTrue((out / "neste-sak/index.html").is_file())

    def test_deleted_note_leaves_the_site(self):
        with TemporaryDirectory() as directory:
            content, out = Path(directory, "content"), Path(directory, "notes")
            write(content, "2026-12-09-strompris-no2", note())
            build_notes(content, out, today=LATER)
            (content / "2026-12-09-strompris-no2/note.json").unlink()
            (content / "2026-12-09-strompris-no2/chart.png").unlink()
            (content / "2026-12-09-strompris-no2").rmdir()
            build_notes(content, out, today=LATER)
            self.assertFalse((out / "strompris-no2").exists())

    def test_rejects_invalid_notes(self):
        bad = {"2026-12-09-annen-slug": note(),
               "2026-12-09-strompris-no2": note(sources=[{"name": "X", "url": "http://x.no", "retrieved": "2026-12-08"}]),
               "2026-12-10-strompris-no2": note(date="2026-12-10", linkedin_url="https://example.com/post"),
               "9.12.2026-strompris": note()}
        extra = "2026-12-11-utkast-med-notater"
        for folder, fields in bad.items():
            with self.subTest(folder=folder), TemporaryDirectory() as directory:
                content = Path(directory, "content")
                write(content, folder, fields)
                with self.assertRaisesRegex(ValueError, "content/notes/" + folder):
                    build_notes(content, Path(directory, "notes"))
        with TemporaryDirectory() as directory:
            content = Path(directory, "content")
            write(content, extra, note(date="2026-12-11", slug="utkast-med-notater"))
            (content / extra / "utkast.md").write_text("intern tekst", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "only contain note.json"):
                build_notes(content, Path(directory, "notes"))


if __name__ == "__main__":
    unittest.main()
