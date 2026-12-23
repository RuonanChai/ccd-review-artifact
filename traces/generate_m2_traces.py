#!/usr/bin/env python3
"""M2 (campaign m2) Bonsai trajectory set: 12 NEW seeded trajectories, one per paired block.

Generators, scene geometry, frustum test and acceptance thresholds are imported unchanged from the F2 generator
(generate_f2_traces.py: gen_bonsai_fast_turn / gen_bonsai_orbit_walk, min in-frustum tiles >= 8 for t = 1..20 s,
turnover >= 0.50). Only the seeds are new: 20266601..20266612, disjoint from every seed used before
(F2 2026132x/2026142x, HVB/ext 2026230x-2026340x, bridge 2026530x/2026540x). 6 fast_turn + 6 orbit_walk as in F2.
Trajectories are frozen before any M2 unit runs; none of them was seen by an earlier experiment.

Usage: python -I generate_m2_traces.py
"""
import hashlib, json, random, sys
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))
import generate_f2_traces as F2  # noqa: E402

BASE_SEED = 20266600
USED_BEFORE = set(range(20261321, 20261333)) | set(range(20261421, 20261433)) | set(range(20265301, 20265307)) | set(range(20265401, 20265407))


def main():
    geom = F2.load_scene_geometry()
    manifest = []
    # b = 1..12 main blocks; b = 0 -> canary trajectory trace_m2_bo_c01 (fast_turn, seed 20266690), used only by canary units
    for b in [0] + list(range(1, 13)):
        style = "fast_turn" if b <= 6 else "orbit_walk"
        fn = F2.gen_bonsai_fast_turn if style == "fast_turn" else F2.gen_bonsai_orbit_walk
        seed = BASE_SEED + b if b else 20266690
        assert seed not in USED_BEFORE
        name = f"trace_m2_bo_b{b:02d}" if b else "trace_m2_bo_c01"
        kfs = ginfo = None
        used = None
        for att in range(200):
            cand = fn(random.Random(seed * 1000 + att))
            gi = F2.eval_trace_geometry("bonsai", cand, geom)
            if gi["min_frus10"] >= 8 and gi["turnover"] >= 0.50:
                kfs, ginfo, used = cand, gi, att
                break
        if kfs is None:
            raise RuntimeError(f"no valid trajectory for {name}")
        raw = json.dumps(kfs, indent=2).encode("utf-8")
        p = OUT_DIR / f"{name}.json"
        if p.exists() and p.read_bytes() != raw:
            raise SystemExit(f"{p} exists with different content; refusing to overwrite a frozen trajectory")
        p.write_bytes(raw)
        rec = {"scene": "bonsai", "trace": name, "style": style, "seed": seed, "attempt": used, "keyframes": len(kfs),
               "sha256": hashlib.sha256(raw).hexdigest(), **ginfo}
        manifest.append(rec)
        print(f"{name} {style:10s} seed={seed} att={used} min={ginfo['min_frus10']} med={ginfo['med_frus10']} turn={ginfo['turnover']}")
    (OUT_DIR / "m2_traces_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
