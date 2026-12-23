"""Window-intervention (M2) contrasts behind the window figure (plotting/plot_fig12_m2_window.py), from the run table.

Input: data/m2_derived/mechanism/run_mechanism.csv (one row per valid run; Y_original = mean LPIPS over the 20 guarded
checkpoints of motion) and data/m2_derived/mechanism/trajectory_contrasts.csv (flags the primary trajectories).
Arms, all with re-scoring and K in {16, 32, 48} (see POLICIES.md):
  A  sendOrder WTS-L (layer bands, equal inside a layer), issuance WTS-L (tile order)      = LOD-first order, re-scored
  B  sendOrder WTS-V (layer bands, banded by utility),     issuance WTS-L                  = priority only
  C  sendOrder WTS-L,                                      issuance WTS-V (viewport order) = issuance only
  D  sendOrder WTS-V,                                      issuance WTS-V                  = viewport-layer
  FCD  CCD issue order with issue-ranked sendOrder
Primary trajectories: the trajectories with all eight cells A-D at K = 16 and K = 48 valid (complete_8_K16_K48).
Per K, paired over the primary trajectories in which all cells a contrast needs are valid:
  B-A, C-A, D-A                    panel (a) of the window figure (LPIPS increase over arm A)
  A-FCD, D-FCD                     panel (b) (LPIPS reduction of CCD)
  D(K) = Y_D - Y_C - Y_B + Y_A     extra LPIPS from viewport issuance under banded rather than equal priorities
                                   (equivalently (D-B) - (C-A))
  D(48) - D(16)                    growth of that interaction with the window
  P(K) = mean(A-B, C-D), I(K) = mean(A-C, B-D)   protocol signs (reduction), checked against trajectory_contrasts.csv
Mean and two-sided 95% t interval over trajectories; values in LPIPS units.
Usage: python analysis/m2_window_contrasts.py [--der DIR] [--out CSV]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--der", default=str(HERE.parent / "data" / "m2_derived"))
ap.add_argument("--out", default=None)
a = ap.parse_args()
der = Path(a.der)
rm = pd.read_csv(der / "mechanism" / "run_mechanism.csv")
tc = pd.read_csv(der / "mechanism" / "trajectory_contrasts.csv")
main = rm[rm.family == "main"]
Y = {(r.trace, int(r.K), r.arm): r.Y_original for r in main.itertuples() if pd.notna(r.Y_original)}
prim = sorted(tc.loc[tc.complete_8_K16_K48 == True, "trace"].unique())  # noqa: E712


def summ(vals):
    x = np.asarray(vals, float)
    n = len(x)
    m = x.mean()
    h = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
    p = stats.ttest_1samp(x, 0.0).pvalue
    return dict(n=n, mean=m, lo95=m - h, hi95=m + h, p_t=p)


def per_traj(f):
    out = []
    for t in prim:
        try:
            out.append(f(t))
        except KeyError:
            pass
    return out


rows = []
CON = {"B-A": lambda t, K: Y[(t, K, "B")] - Y[(t, K, "A")], "C-A": lambda t, K: Y[(t, K, "C")] - Y[(t, K, "A")],
       "D-A": lambda t, K: Y[(t, K, "D")] - Y[(t, K, "A")], "A-FCD": lambda t, K: Y[(t, K, "A")] - Y[(t, K, "FCD")],
       "D-FCD": lambda t, K: Y[(t, K, "D")] - Y[(t, K, "FCD")],
       "D(K)": lambda t, K: Y[(t, K, "D")] - Y[(t, K, "C")] - Y[(t, K, "B")] + Y[(t, K, "A")],
       "P(K)": lambda t, K: 0.5 * ((Y[(t, K, "A")] - Y[(t, K, "B")]) + (Y[(t, K, "C")] - Y[(t, K, "D")])),
       "I(K)": lambda t, K: 0.5 * ((Y[(t, K, "A")] - Y[(t, K, "C")]) + (Y[(t, K, "B")] - Y[(t, K, "D")]))}
for name, f in CON.items():
    for K in (16, 32, 48):
        rows.append(dict(contrast=name, K=K, **summ(per_traj(lambda t: f(t, K)))))
for name in ("D(K)", "P(K)", "I(K)"):
    f = CON[name]
    rows.append(dict(contrast=name.replace("(K)", "(48)-") + name.replace("(K)", "(16)"), K="48-16",
                     **summ(per_traj(lambda t: f(t, 48) - f(t, 16)))))
out = pd.DataFrame(rows)

# consistency with the frozen per-trajectory table (original capture path)
o = tc[tc.path == "original"].set_index(["trace", "K"])
mx = 0.0
for t in prim:
    for K in (16, 32, 48):
        if (t, K) in o.index and all((t, K, x) in Y for x in "ABCD"):
            mx = max(mx, abs(o.loc[(t, K), "P"] - CON["P(K)"](t, K)), abs(o.loc[(t, K), "I"] - CON["I(K)"](t, K)))
print(f"primary trajectories: {len(prim)}; max |P,I - trajectory_contrasts.csv| = {mx:.2e}")
if a.out:
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(a.out, index=False)
with pd.option_context("display.width", 200):
    print(out.to_string(index=False, float_format=lambda v: f"{v:.5f}"))
sys.exit(1 if mx > 1e-9 else 0)
