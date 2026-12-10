# News (`/notes/`)

The section is called News. Its pages are in English, while each post's own title, text and chart description stay Norwegian and are marked `lang="nb"`. Its address stays `/notes/`, and the content folder stays `content/notes/`.

Short Norwegian posts, each with one chart and its sources. `scripts/notes.py` renders them during `python3 scripts/build_site.py`:

- `/notes/`: a feed of posts in a narrow column, newest first, each with the TeraLab avatar, the date, the full text, the chart in full width and a footer with the sources. The title is not shown in the post; it is the page title and the RSS title.
- `/notes/<slug>/`: one page per note, with the chart as `og:image` for link previews and `NewsArticle` structured data for search engines and AI answers
- `/notes/feed.xml`: RSS 2.0

The pages appear in the sitemap and the search manifest automatically, so the next IndexNow run picks them up. A note is published from its `date` (Oslo time). The owner decided that a note goes live the evening before its LinkedIn post, so give it the date it is committed, normally the day before the post. It is then live a few minutes after the push. A note with a later date waits for a build on that date: the daily 06.05 build, or the 19.15 run. GitHub can delay or skip the 06.05 run, so do not rely on a future date when a LinkedIn post links to the page. The chart links to `linkedin_url`, or to the TeraLab company page until the post exists, so readers who click the chart land on LinkedIn.

## One folder per note

```
content/notes/2026-12-09-strompris-no2/
  note.json
  chart.png
```

The folder holds exactly these two files. Drafts, links and subfolders stop the build, because everything under `content/notes/` is published. The folder name is `<YYYY-MM-DD>-<slug>`. The slug uses lowercase ASCII letters, digits and single hyphens, and it becomes the URL: `https://teralab.no/notes/<slug>/`. Slugs and titles must be unique across all notes.

## `note.json`

Every field is required, and no other fields are allowed.

```json
{
  "date": "2026-12-09",
  "slug": "strompris-no2",
  "title": "Strømprisen i NO2 tok en pustepause",
  "text": "Første avsnitt.\nLinjeskift beholdes.\n\nBlank linje starter et nytt avsnitt.",
  "image": "chart.png",
  "alt": "Linjegraf over døgnpris i NO2 de siste åtte dagene, i EUR/MWh",
  "sources": [
    {"name": "Energy-Charts (Fraunhofer ISE)", "url": "https://www.energy-charts.info/", "retrieved": "2026-12-08"}
  ],
  "linkedin_url": null,
  "tags": ["no2", "spotpris"]
}
```

| Field | Rule |
| --- | --- |
| `date` | `YYYY-MM-DD`, the same as the folder name. Use the day the note is committed, normally the day before the LinkedIn post. |
| `slug` | The same as the folder name. |
| `title` | Plain text, at most 120 characters. |
| `text` | Plain text, at most 5,000 characters. A blank line starts a new paragraph. HTML is shown as text, never rendered. |
| `image` | A lowercase `.png` file name in the same folder, normally `chart.png`. |
| `alt` | A description of the chart for screen readers, at most 400 characters. |
| `sources` | At least one `{name, url, retrieved}`. `url` must use `https://` and `retrieved` is `YYYY-MM-DD`. Check the licence in `NOTICE.md` before you use a new source. |
| `linkedin_url` | `null`, or the `https://www.linkedin.com/...` address of the post once it is published. Fill it in as soon as the post is live, so the chart and «See on LinkedIn» send traffic to the post. |
| `tags` | A list of lowercase words, which can be empty. |

An invalid note stops the build, and the error names its folder. Check a note locally before you commit it:

```sh
python3 scripts/build_site.py
python3 scripts/verify_site.py
```

## Publishing

Commit the folder straight to `main` of `moireza/teralab-ops`. The owner has approved this as the one exception to the pull-request rule, for note content only. Code and schema changes go through a pull request. A push made with the `GITHUB_TOKEN` of another workflow in this repository does not start the build, so push with a GitHub App or personal access token, or run the `site.yml` workflow afterwards with `workflow_dispatch`. To correct a note, edit its files. To withdraw it, delete the folder, and its page disappears on the next build.
