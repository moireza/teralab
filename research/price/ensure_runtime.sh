#!/bin/sh
# Prepare the pinned CPU environment for the daily publisher.
set -eu
project=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
runtime="$project/.forecast-cache/models"
mkdir -p "$project/.forecast-cache"
exec 9>"$project/.forecast-cache/runtime.lock"
flock 9
if [ ! -x "$runtime/bin/python" ]; then
    python3.12 -m venv "$runtime"
fi
if "$runtime/bin/python" - "$project" <<'PY'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys

root = Path(sys.argv[1]) / "research"
requirements = ["torch==2.6.0+cpu"]
for path in (root / "price/requirements-price.txt", root / "challenger/requirements.txt", root / "regional/requirements-lab.txt"):
    requirements.extend(path.read_text().splitlines())
try:
    for entry in requirements:
        if entry and not entry.startswith("#"):
            package, expected = entry.split("==")
            if version(package) != expected:
                sys.exit(1)
except PackageNotFoundError:
    sys.exit(1)
PY
then
    exit 0
fi
"$runtime/bin/python" -m pip install --disable-pip-version-check 'torch==2.6.0' --index-url https://download.pytorch.org/whl/cpu
"$runtime/bin/python" -m pip install --disable-pip-version-check -r "$project/research/price/requirements-price.txt" -r "$project/research/challenger/requirements.txt"
"$runtime/bin/python" -m pip install --disable-pip-version-check -r "$project/research/regional/requirements-lab.txt"
