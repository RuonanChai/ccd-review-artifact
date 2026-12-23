"""Check a re-tiled Bonsai scene against the tiling used in the experiments.

Usage: python tiling/check_tiling.py <out>/bonsai_20lod
Compares the manifest with scheduler/expected/bonsai_scene_manifest.json (parsed JSON; the raw SHA-256 also matches
when the script ran on Windows, which writes CRLF line endings) and every tile file with tiling/bonsai_tile_sha256.csv.
Exit code 0 means the tiles are byte-identical to the ones served in the runs.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
out = Path(sys.argv[1])
exp = HERE.parent / "scheduler" / "expected" / "bonsai_scene_manifest.json"
mine = (out / "manifest.json").read_bytes()
ok_json = json.loads(mine) == json.loads(exp.read_bytes())
ok_raw = hashlib.sha256(mine).hexdigest() == hashlib.sha256(exp.read_bytes()).hexdigest()
good = bad = 0
for row in csv.DictReader(open(HERE / "bonsai_tile_sha256.csv", encoding="utf-8")):
    f = out / row["url_suffix"]
    if f.exists() and f.stat().st_size == int(row["bytes"]) and hashlib.sha256(f.read_bytes()).hexdigest() == row["sha256"]:
        good += 1
    else:
        bad += 1
print(f"manifest JSON equal: {ok_json}; manifest bytes equal: {ok_raw}; tile files identical: {good}, different or missing: {bad}")
sys.exit(0 if ok_json and bad == 0 else 1)
