import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from discovery import MANIFEST, ROOT, integration_tags, write_discovery
from notify_indexnow import ORIGIN, changed_routes, notify


class SearchPublicationTests(TestCase):
    def test_lastmod_only_changes_with_significant_content(self):
        with TemporaryDirectory() as directory:
            dist = Path(directory)
            (dist / "assets").mkdir()
            page = dist / "index.html"
            page.write_text("<title>Norway</title><nav>Menu</nav><main>10 EUR/MWh</main>")
            write_discovery(dist, ORIGIN)
            path = dist / MANIFEST
            initial = json.loads(path.read_text())
            initial["pages"]["/"]["modified"] = "2026-01-01T10:00:00+00:00"
            path.write_text(json.dumps(initial))
            page.write_text(page.read_text().replace("Menu","Navigation"))
            write_discovery(dist, ORIGIN)
            self.assertEqual(json.loads(path.read_text()), initial)
            page.write_text(page.read_text().replace("10 EUR","20 EUR"))
            write_discovery(dist, ORIGIN)
            self.assertNotEqual(json.loads(path.read_text())["pages"]["/"], initial["pages"]["/"])
            self.assertNotIn("2026-01-01", (dist / "sitemap.xml").read_text())

    def test_verification_tags_are_conditional(self):
        self.assertEqual(integration_tags({},True), "")
        self.assertIn("google-site-verification", integration_tags({"google":"x"}, True))
        self.assertNotIn("msvalidate", integration_tags({"bing":"ab"}, False))
        self.assertIn("analytics.js", integration_tags({"posthog":"phc_unused"}, False))

    def test_submission_diffs_and_retains_failed_checkpoint(self):
        self.assertEqual(changed_routes({"/":"a","/old/":"b"},{"/":"a","/new/":"c"}), ["/new/","/old/"])
        key = (ROOT / "scripts/indexnow-key.txt").read_bytes().strip()
        live = {key.decode()+".txt":key, MANIFEST:json.dumps({"origin":ORIGIN,
                "pages":{"/":{"sha256":"new"}}}).encode(),
                "sitemap.xml":f"<urlset><url><loc>{ORIGIN}/</loc></url></urlset>".encode()}
        with TemporaryDirectory() as directory, patch("notify_indexnow.read_live",side_effect=live.__getitem__):
            state = Path(directory)/"checkpoint.json"
            state.write_text('{"pages":{"/":"old"}}')
            with patch("notify_indexnow.urlopen",side_effect=OSError("offline")):
                with self.assertRaises(OSError):
                    notify(state)
            self.assertEqual(json.loads(state.read_text())["pages"]["/"],"old")
            with patch("notify_indexnow.urlopen") as send:
                send.return_value.__enter__.return_value = Mock(status=202)
                notify(state)
                self.assertEqual(json.loads(send.call_args.args[0].data)["urlList"],[ORIGIN+"/"])
                notify(state)
                send.assert_called_once()
