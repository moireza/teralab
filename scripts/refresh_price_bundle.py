"""Update the standalone price bundle with the production issue-and-score command."""
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "dist/downloads/price-research.zip"
RESEARCH = ROOT / "research/price"
PRIVATE = {"OPERATIONS.md"}  # The operations runbook stays in the private repository.
with NamedTemporaryFile(dir=PATH.parent) as temp:
    with ZipFile(PATH) as src, ZipFile(temp.name,"w",ZIP_DEFLATED) as dst:
        replaced=set()
        for row in src.infolist():
            local = RESEARCH / Path(row.filename).name
            if row.filename.endswith((".py",".md",".txt")) and local.is_file() and local.name not in PRIVATE:
                dst.writestr(row,local.read_bytes())
                replaced.add(local.name)
            else:
                dst.writestr(row,src.read(row))
        for name in ("forward_ledger.py",):
            if name not in replaced:
                dst.write(RESEARCH/name,name)
    payload=Path(temp.name).read_bytes()
PATH.write_bytes(payload)
