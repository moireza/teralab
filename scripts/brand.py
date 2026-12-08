"""The TeraLab logo. One geometry feeds the site mark, favicons, social cards and README figures.

The site build imports this module with the standard library only. Run `python scripts/brand.py`
after changing the mark to rewrite the static image files (needs Pillow and fontTools).
"""
from io import BytesIO
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
ASSETS = DIST / "assets"
NAME = "TeraLab"
TAGLINE = "Open forecasts for Norwegian power prices"
# The site's dark workspace palette (workspace.css).
SALMON, NIGHT, PANEL, LINE, INK, DIM = "#f65c4f", "#1c1c1c", "#242424", "#3b3b3b", "#ffffff", "#b3b3b3"

# Stroke centrelines of the monoline mark, in a 42.85 x 39.07 box.
WIDTH, HEIGHT = 42.85, 39.07
PATHS = (
    "M1.96 7.75Q2.33 6.61 3.51 6.39L37.17 0.07Q39.13 -0.3 40.32 1.31L42.38 4.08Q42.85 4.73 42.6 5.49"
    "L41.07 10.16Q40.64 11.49 39.26 11.75L35.64 12.43Q33.09 12.91 32.28 15.38L25.39 36.39Q24.89 37.91 23.32 38.21"
    "L18.86 39.05Q18.17 39.18 17.75 38.61L0.39 15.15Q-0.2 14.34 0.11 13.39Z",
    "M2.2 7.02L16.05 25.74Q16.59 26.47 16.87 25.61L20.25 15.29",
    "M42.67 4.76L13.25 10.6Q12.17 10.81 12.82 11.7L18.79 19.76",
    "M16.06 16.07L25.12 14.37Q26.1 14.19 25.79 15.14L17.99 38.93",
)
STROKE = 1.8  # site header and large use
BOLD = 2.6    # favicons, where the mark is drawn at 16 to 48 pixels


def mark_svg(stroke=STROKE, color="currentColor", attrs=""):
    p = stroke / 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-p:g} {-p:g} {WIDTH + stroke:g} {HEIGHT + stroke:g}"'
            f' fill="none" stroke="{color}" stroke-width="{stroke:g}" stroke-linecap="round" stroke-linejoin="round"{attrs}>'
            + "".join(f'<path d="{d}"/>' for d in PATHS) + "</svg>")


def icon_svg():
    """Favicon: the bold mark on the site background, as the previous icon."""
    h = round(38 * (HEIGHT + BOLD) / (WIDTH + BOLD), 2)
    inner = mark_svg(BOLD, SALMON, f' x="5" y="{(48 - h) / 2:g}" width="38" height="{h:g}"').replace(' xmlns="http://www.w3.org/2000/svg"', "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">'
            f'<rect width="48" height="48" rx="9" fill="{NIGHT}"/>{inner}</svg>\n')


def polylines():
    """The centrelines as point lists, with each quadratic corner flattened."""
    lines = []
    for d in PATHS:
        tokens = re.findall(r"[MLQZ]|-?\d*\.?\d+", d)
        points, i = [], 0
        while i < len(tokens):
            op = tokens[i]
            if op in "ML":
                points.append((float(tokens[i + 1]), float(tokens[i + 2]))); i += 3
            elif op == "Q":
                (x0, y0), cx, cy, x1, y1 = points[-1], *map(float, tokens[i + 1:i + 5])
                points += [((1-t)**2*x0 + 2*(1-t)*t*cx + t*t*x1, (1-t)**2*y0 + 2*(1-t)*t*cy + t*t*y1)
                           for t in (k / 12 for k in range(1, 13))]
                i += 5
            else:
                points.append(points[0]); i += 1
        lines.append(points)
    return lines


def draw_mark(image, box, stroke, color):
    """Draw the mark into box = (left, top, width) on a Pillow image."""
    from PIL import ImageDraw
    left, top, size = box
    scale = size / (WIDTH + stroke)
    width = max(1, round(stroke * scale))
    draw = ImageDraw.Draw(image)
    for line in polylines():
        xy = [(left + (x + stroke / 2) * scale, top + (y + stroke / 2) * scale) for x, y in line]
        draw.line(xy, fill=color, width=width, joint="curve")
        for x, y in (xy[0], xy[-1]):
            draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=color)


def tile(size, radius=0, stroke=BOLD, fill=0.76):
    """Square icon: the mark centred on the site background, drawn at 4x and reduced."""
    from PIL import Image, ImageDraw
    big = size * 4
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, big - 1, big - 1), radius * 4, fill=NIGHT)
    mark = big * fill
    height = mark * (HEIGHT + stroke) / (WIDTH + stroke)
    draw_mark(image, ((big - mark) / 2, (big - height) / 2, mark), stroke, SALMON)
    return image.resize((size, size), Image.LANCZOS)


def geist(weight):
    """The site's Geist variable font at one weight, for Pillow and Matplotlib."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    font = instantiateVariableFont(TTFont(ASSETS / "geist.woff"), {"wght": weight})
    font.flavor = None
    font["OS/2"].usWeightClass = weight
    # Each weight needs its own names, or SVG writers reuse one weight's glyphs for the other.
    style = {400: "Regular", 600: "SemiBold"}.get(weight, f"W{weight}")
    for name_id, value in ((2, style), (4, f"Geist {style}"), (6, f"Geist-{style}"), (17, style)):
        font["name"].removeNames(nameID=name_id)
        font["name"].setName(value, name_id, 3, 1, 0x409)
    out = BytesIO(); font.save(out)
    return out.getvalue()


def card(size, mark_height, lines, align="left"):
    """A wide banner: mark, wordmark and supporting lines on the site background."""
    from PIL import Image, ImageDraw, ImageFont
    k = 2
    w, h = size[0] * k, size[1] * k
    image = Image.new("RGB", (w, h), NIGHT)
    draw = ImageDraw.Draw(image)
    mh = mark_height * k
    mw = mh * (WIDTH + STROKE) / (HEIGHT + STROKE)
    words = ImageFont.truetype(BytesIO(geist(600)), round(mh * .62))
    small = [ImageFont.truetype(BytesIO(geist(400)), round(s * k)) for _, s, _ in lines]
    gap = mh * .3
    word_w = draw.textlength(NAME, font=words)
    block_w = max(mw + gap + word_w, *(draw.textlength(t, font=f) for (t, _, _), f in zip(lines, small)))
    block_h = mh + sum(s * k * 1.55 for _, s, _ in lines)
    x = w * .08 if align == "left" else w - w * .05 - block_w
    y = (h - block_h) / 2
    draw_mark(image, (x, y, mw), STROKE, SALMON)
    draw.text((x + mw + gap, y + mh / 2), NAME, font=words, fill=INK, anchor="lm")
    y += mh + gap * .6
    for (text, s, color), f in zip(lines, small):
        draw.text((x, y), text, font=f, fill=color, anchor="la")
        y += s * k * 1.55
    return image.resize(size, Image.LANCZOS)


def write_assets():
    (ASSETS / "icon.svg").write_text(icon_svg())
    (ASSETS / "teralab-mark.svg").write_text(mark_svg(STROKE, SALMON) + "\n")
    tile(256, radius=48).save(DIST / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    tile(180).save(ASSETS / "apple-touch-icon.png", optimize=True)
    tile(192, radius=36).save(ASSETS / "icon-192.png", optimize=True)
    tile(512, stroke=STROKE, fill=.7).save(ASSETS / "teralab-logo-512.png", optimize=True)
    card((1200, 630), 132, [(TAGLINE, 34, DIM), ("teralab.no", 30, SALMON)]).save(ASSETS / "og-card.png", optimize=True)
    banner = ROOT / "docs/brand"; banner.mkdir(parents=True, exist_ok=True)
    card((1128, 191), 58, [(TAGLINE + " · teralab.no", 17, DIM)], align="right").save(banner / "linkedin-banner.png", optimize=True)
    manifest = {"name": NAME, "short_name": NAME, "start_url": "/", "display": "browser",
                "background_color": NIGHT, "theme_color": NIGHT,
                "icons": [{"src": "/assets/icon.svg", "sizes": "any", "type": "image/svg+xml"},
                          {"src": "/assets/icon-192.png", "sizes": "192x192", "type": "image/png"},
                          {"src": "/assets/teralab-logo-512.png", "sizes": "512x512", "type": "image/png"}]}
    (DIST / "site.webmanifest").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    write_assets()
