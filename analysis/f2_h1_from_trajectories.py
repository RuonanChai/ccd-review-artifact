"""Table 3 (preregistered H1 family of the confirmatory F2 study) recomputed from the trajectory-level table.

Input: data/figure_inputs/f2_per_seed_lpips.csv, one row per valid run: scene, block (= trajectory), arm, run_id, n_cp
(checkpoints with an LPIPS value), lpips_mean (mean LPIPS over the 20 one-second checkpoints of motion).

For each scene and baseline b in (L, VA, WSPT), paired by trajectory: d = LPIPS(b) - LPIPS(FCD), so a positive value
means CCD (code name FCD) is closer to the reference. Mean, 95% t interval, one-sample t-test p, and Holm adjustment
over the six H1 p-values, with the decision rule of the frozen script. tsumm() and holm_adjust() are imported unchanged
from the frozen analysis script analysis/f2_analyze.py; classify() below repeats its classify_h1().

The frozen script averages LPIPS over the checkpoints that survive blank-frame screening (a run with more than two
missing checkpoints is excluded). In this study every valid run kept all 20 checkpoints (n_cp = 20, asserted below), so
the per-run means of this table are the same quantities.

Usage: python analysis/f2_h1_from_trajectories.py [--per-seed CSV] [--out CSV]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import f2_analyze as F  # noqa: E402  frozen definitions (SESOI, ALPHA, SEED, tsumm, holm_adjust)

ap = argparse.ArgumentParser()
ap.add_argument("--per-seed", default=str(HERE.parent / "data" / "figure_inputs" / "f2_per_seed_lpips.csv"))
ap.add_argument("--out", default=None)
a = ap.parse_args()

d = pd.read_csv(a.per_seed)
assert (d.n_cp == 20).all(), "a run with missing checkpoints needs the frozen per-checkpoint screening"
assert not d.duplicated(["scene", "block", "arm"]).any()
piv = d.pivot_table(index=["scene", "block"], columns="arm", values="lpips_mean")
SPECS = [("H1a", "outdoor", "L"), ("H1b", "outdoor", "VA"), ("H1c", "outdoor", "WSPT"),
         ("H1d", "bonsai", "L"), ("H1e", "bonsai", "VA"), ("H1f", "bonsai", "WSPT")]
rng = np.random.default_rng(F.SEED)


def classify(c, p_holm):
    """Same rule as classify_h1() in the frozen script."""
    if c["n"] < 2 or p_holm is None:
        return "INCONCLUSIVE"
    if p_holm < F.ALPHA and c["lo95"] > 0:
        return "CONFIRMED_SUPERIOR_SESOI" if c["mean"] >= F.SESOI else "SUPERIOR_BELOW_SESOI"
    if p_holm < F.ALPHA and c["hi95"] < 0:
        return "CONFIRMED_INFERIOR"
    if c["tost_005_equiv"]:
        return "EQUIVALENT_005"
    return "INCONCLUSIVE"


rows = []
for hid, sc, base in SPECS:
    p = piv.loc[sc][[base, "FCD"]].dropna()
    s = F.tsumm(list(p[base] - p["FCD"]), rng)
    rows.append(dict(id=hid, scene=sc, contrast=f"FCD - {base}", n=s["n"], mean=s["mean"], lo95=s["t95"][0], hi95=s["t95"][1],
                     lo90=s["t90"][0], hi90=s["t90"][1], p_t=s["p_t"], tost_005_equiv=s["tost_005_equiv"],
                     wins=int((p[base] > p["FCD"]).sum())))
for r, pa in zip(rows, F.holm_adjust([r["p_t"] for r in rows])):
    r["p_holm"] = pa
    r["decision"] = classify(r, pa)
out = pd.DataFrame(rows)
if a.out:
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(a.out, index=False)
with pd.option_context("display.width", 200):
    print(out[["id", "scene", "contrast", "n", "mean", "lo95", "hi95", "p_holm", "wins", "decision"]].to_string(index=False))
