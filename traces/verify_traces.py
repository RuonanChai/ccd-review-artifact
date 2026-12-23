"""Regenerate every distributed camera trajectory from its seed and accepted attempt and compare it byte for byte.

The generators (generate_f2_traces.py, generate_m2_traces.py) draw candidate trajectories from
random.Random(seed * 1000 + attempt) and accept the first candidate that passes a frustum-coverage test against the
measured scene tile geometry. That geometry is not distributed (the Outdoor capture is private), so the acceptance test
cannot be rerun here. The manifests record the accepted attempt index, which is enough to regenerate each accepted
trajectory exactly with the unchanged generator functions.
Usage: python traces/verify_traces.py      (exit 0 = all trajectories match their files and manifest SHA-256)
"""
import hashlib
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate_f2_traces as F2  # noqa: E402

GEN = {("outdoor", "random_walk"): F2.gen_outdoor_random_walk, ("outdoor", "fast_turn"): F2.gen_outdoor_fast_turn,
       ("outdoor", "abrupt_jump"): F2.gen_outdoor_abrupt_jump, ("bonsai", "fast_turn"): F2.gen_bonsai_fast_turn,
       ("bonsai", "orbit_walk"): F2.gen_bonsai_orbit_walk}
ok = bad = 0
for man in ("f2_traces_manifest.json", "m2_traces_manifest.json"):
    for rec in json.loads((HERE / man).read_text(encoding="utf-8")):
        kfs = GEN[(rec["scene"], rec["style"])](random.Random(rec["seed"] * 1000 + rec["attempt"]))
        raw = json.dumps(kfs, indent=2).encode("utf-8")
        f = HERE / f"{rec['trace']}.json"
        good = f.exists() and f.read_bytes() == raw and hashlib.sha256(raw).hexdigest() == rec["sha256"] and len(kfs) == rec["keyframes"]
        ok += good
        bad += not good
        if not good:
            print("MISMATCH", rec["trace"])
print(f"trajectories regenerated: {ok} match, {bad} mismatch")
sys.exit(1 if bad else 0)
