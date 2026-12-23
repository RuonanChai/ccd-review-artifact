"""Fig. 4 (file fig12_m2_window.pdf): M2 window intervention on Bonsai at 10 Mb/s (single host, headed).

(a) LPIPS increase of each layer-locked arm over arm A (tile-order issuance, equal priorities, i.e. LOD-first order
    with rescoring): B = banded priorities only, C = viewport-ordered issuance only, D = both (viewport-layer),
    Y_arm - Y_A, mean and paired 95% t interval over the primary trajectories (complete 8-cell set at K 16 and 48)
    in which both cells are valid at that K. Panel (a) shows B-A, C-A and D-A. In the manuscript, P(K) averages B-A
    and D-C, while I(K) averages C-A and D-B within each complete trajectory at that window; the protocol reports the
    opposite signs. The largest mean increase from K=16 to K=48 occurred under D.
(b) LPIPS reduction of FCD relative to arm A and arm D, Y_arm - Y_FCD, same trajectories.
Units 1e-3 LPIPS, original capture path. Effects of B and C use colors and markers that never denote a policy in this
paper; D and the panel (b) series use the policy colors, markers and line styles of viewport-layer and LOD-first.
Rendered at the figure font size of the other figures (FIG_FONT_PT, 9 pt in the review draft).
Inputs: M2_derived/main/mechanism/run_mechanism.csv and trajectory_contrasts.csv (set FIG_M2_DIR).
"""
import csv
import math
import os
from pathlib import Path

import matplotlib.pyplot as plt
from scipy import stats

import plot_style as ps

DER = Path(os.environ.get("FIG_M2_DIR", str(Path(__file__).resolve().parent.parent / "data" / "m2_derived")))
rm = [r for r in csv.DictReader(open(DER / "mechanism" / "run_mechanism.csv", encoding="utf-8")) if r["family"] == "main"]
prim = sorted({r["trace"] for r in csv.DictReader(open(DER / "mechanism" / "trajectory_contrasts.csv", encoding="utf-8"))
               if r.get("complete_8_K16_K48") == "True"})
Y = {(r["trace"], int(r["K"]), r["arm"]): float(r["Y_original"]) for r in rm if r["Y_original"] not in ("", None)}
KS = [16, 32, 48]


def paired(x, y, K):
    d = [Y[(t, K, y)] - Y[(t, K, x)] for t in prim if (t, K, x) in Y and (t, K, y) in Y]
    n = len(d); m = sum(d) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in d) / (n - 1)); h = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
    return m * 1e3, h * 1e3, n


fig = plt.figure(figsize=(ps.COL_W, 1.36), layout="constrained")
fig.get_layout_engine().set(w_pad=0.01, h_pad=0.01, wspace=0.06)
a, b = fig.subplots(1, 2)


def series(ax, x, y, off, color, marker, ls="-"):
    ms, hs = [], []
    for K in KS:
        m, h, n = paired(x, y, K)
        ms.append(m); hs.append(h)
        print(f"{y}-{x} K{K} n={n} mean={m:.2f} half={h:.2f} (1e-3)")
    ax.errorbar([i + off for i in range(3)], ms, yerr=hs, color=color, marker=marker, ms=3.4, lw=1.0, ls=ls, elinewidth=1.0)


for ax in (a, b):
    ax.axhline(0, color=ps.REF, lw=0.6, zorder=0)
    ax.set_xticks(range(3), [f"{k}" for k in KS])
    ax.set_xlim(-0.45, 2.45)
    ax.set_xlabel("Window $K$")
series(a, "A", "B", -0.09, "#222222", "P")
series(a, "A", "C", 0.0, "#882255", "h", ls=(0, (2, 1.2)))
series(a, "A", "D", 0.09, ps.COLOR_V0["VA"], ps.MARKER_V0["VA"], ls=ps.LINESTYLE_V0["VA"])
series(b, "FCD", "A", -0.07, ps.COLOR_V0["L"], ps.MARKER_V0["L"], ls=ps.LINESTYLE_V0["L"])
series(b, "FCD", "D", 0.07, ps.COLOR_V0["VA"], ps.MARKER_V0["VA"], ls=ps.LINESTYLE_V0["VA"])
a.set_ylim(-4.5, 16.5)
a.set_yticks([0, 5, 10, 15])
b.set_ylim(0, 36)
b.set_yticks([0, 10, 20, 30])
a.set_ylabel("LPIPS ($10^{-3}$)", labelpad=1)
a.text(1.75, 15.8, "Both", color=ps.COLOR_V0["VA"], fontsize=ps.FS, ha="center", va="top")
a.text(1.0, 4.1, "Priority", color="#222222", fontsize=ps.FS, ha="center", va="top")
a.text(1.25, -4.2, "Issuance", color="#882255", fontsize=ps.FS, ha="center", va="bottom")
b.text(2.40, 9.2, "vs. tile/equal", color=ps.COLOR_V0["L"], fontsize=ps.FS, ha="right", va="top")
b.text(0.02, 35.2, "vs. Viewport-layer", color=ps.COLOR_V0["VA"], fontsize=ps.FS, ha="left", va="top")
a.set_title("(a) LPIPS increase", loc="left", fontsize=ps.FS, pad=2)
b.set_title("(b) CCD gain ($10^{-3}$)", loc="left", fontsize=ps.FS, pad=2)
ps.save(fig, "fig04_window")
