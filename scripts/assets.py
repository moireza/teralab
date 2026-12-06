"""Rebuild the geographic figure, photograph and local font assets."""
from pathlib import Path
import hashlib
import json
import urllib.parse
import urllib.request
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "dist" / "assets"
NVE = "https://gis3.nve.no/map/rest/services/Mapservices/Omradekonsesjoner/MapServer/0"
FONTS = "https://raw.githubusercontent.com/google/fonts/main/ofl/"

def read(url):
    req = urllib.request.Request(url, headers={"User-Agent":"NorwayPowerObservatory/1.0 research"})
    with urllib.request.urlopen(req, timeout=45) as response:
        return response.read()

def map_paths():
    params = dict(where="1=1", outFields="ElSpotOmr", returnGeometry="true",
                  outSR="25833", maxAllowableOffset="1900", f="json")
    series = json.loads(read(NVE + "/query?" + urllib.parse.urlencode(params)))["features"]
    grouped = {f["attributes"]["ElSpotOmr"]:f["geometry"]["rings"] for f in series}
    assert set(grouped) == {"NO1","NO2","NO3","NO4","NO5"}
    points = [p for rings in grouped.values() for ring in rings for p in ring]
    lo = min(p[0] for p in points); hi = max(p[1] for p in points)
    width = max(p[0] for p in points)-lo; height = hi-min(p[1] for p in points)
    scale = min(315/width,365/height)
    def path(ring):
        return 'M'+'L'.join(f'{(x-lo)*scale+8:.1f},{(hi-y)*scale+8:.1f}' for x,y,*_ in ring)+'Z'
    result = {"source":NVE,"license":"NLOD","crs":"EPSG:25833","viewBox":f"0 0 {width*scale+16:.1f} {height*scale+16:.1f}",
              "paths":{k:''.join(path(r) for r in rs) for k,rs in sorted(grouped.items())}}
    (ASSETS / "bidding-zones.json").write_text(json.dumps(result,separators=(',',':')))

def fonts():
    from fontTools.ttLib import TTFont
    for family, filename, base in [
        ("barlow","Barlow-Regular.ttf","barlow-regular"),("barlow","Barlow-SemiBold.ttf","barlow-semibold"),
        ("barlowcondensed","BarlowCondensed-SemiBold.ttf","barlow-condensed"),
        ("geist","Geist%5Bwght%5D.ttf","geist"), ("ibmplexmono","IBMPlexMono-Regular.ttf","plex-mono")]:
        # Retain all glyphs, names, font credits and original license.
        font = TTFont(BytesIO(read(FONTS+family+'/'+filename)))
        font.flavor='woff'
        font.save(ASSETS/(base+'.woff'))
        dest = ASSETS / (family+'-OFL.txt')
        if not dest.exists(): dest.write_bytes(read(FONTS+family+'/OFL.txt'))

def photograph(name="Blåsjø.JPG", output="blasjon.webp", size=(1500,1100)):
    from PIL import Image
    h=hashlib.md5(name.encode()).hexdigest()
    url=f"https://upload.wikimedia.org/wikipedia/commons/{h[0]}/{h[:2]}/"+urllib.parse.quote(name)
    with Image.open(BytesIO(read(url))) as source:
        source.thumbnail(size)
        source.save(ASSETS/output,quality=84,method=6)

if __name__=="__main__":
    ASSETS.mkdir(parents=True,exist_ok=True)
    map_paths()
    fonts()
    if not (ASSETS/"blasjon.webp").exists(): photograph()
    if not (ASSETS/"ringedalsvatnet.webp").exists():
        photograph("Ringedalsvatnet_(165533481).jpeg", "ringedalsvatnet.webp", (1760,1084))
