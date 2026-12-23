"""Fig. 5 (file fig05_ablation.pdf): N1 factorial, what each ingredient of CCD buys.

Single column, two horizontal grouped-bar panels sharing the component rows; each label names baseline -> change:
  View: W->CCD           weighted size minus CCD (u_h added to a pose-blind cross-layer order; preregistered V-cross)
  Snapshot: W->F         weighted size minus frozen CCD (derived, exploratory; hollow bars)
  Refresh: F->CCD        frozen CCD minus live CCD (preregistered LIVE)
  View in lock: LS->LC   layer size-only minus layer cost-density (preregistered V-lock)
  Lock: LS->W            layer size-only minus weighted size (layer lock released, both pose-blind; X-size)
  Budget: CCD->B         CCD minus CCD with byte budget (secondary)
Per trajectory, View = Snapshot + Refresh exactly.
(a) paired LPIPS gain of the ingredient in 1e-3 LPIPS (positive = lower LPIPS with the ingredient);
(b) paired change in time to first reach LPIPS <= 0.05, seconds earlier with the ingredient.
Bars: paired means over the trajectories of each scene; whiskers: paired 95% t intervals. Every row compares two
arms of the same N1 block on the same trajectory (one reference point per row, both arms named in the row label).
Input: data/figure_inputs/n27_contrasts.csv (analysis/n27_stats.py).
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

import plot_style as ps

COL = {"outdoor": ps.SCENE_COLOR_V0["outdoor"], "bonsai": ps.SCENE_COLOR_V0["bonsai"]}  # scene palette of Figs. 2 and 3
NAME = {"outdoor": "Outdoor", "bonsai": "Bonsai"}
WHISKER, ZERO, GRID = "#3A3A3A", "#9A9A9A", "#E4E4E4"
ROWS = [("View: W→CCD", "V-cross"), ("Snapshot: W→F", "SNAP"), ("Refresh: F→CCD", "LIVE"),
        ("View in lock: LS→LC", "V-lock"), ("Lock: LS→W", "X-size"), ("Budget: CCD→B", "BUDGET")]
DERIVED = {"SNAP"}
c = pd.read_csv(ps.DATA / "n27_contrasts.csv")
runs = pd.read_csv(ps.DATA / "n27_runs.csv")


def snapshot(sc, metric):
    """Derived snapshot term W - F per trajectory (same N1 blocks), paired mean and 95% t interval."""
    from scipy import stats
    pv = runs[runs.scene == sc].pivot_table(index="trace", columns="arm", values=metric)
    d = (pv["SIZE"] - pv["FROZEN"]).dropna().to_numpy(float)
    n = len(d); m = d.mean(); h = stats.t.ppf(0.975, n - 1) * d.std(ddof=1) / np.sqrt(n)
    return dict(n=n, m=m, lo=m - h, hi=m + h)


def get(sc, name, metric):
    if name == "SNAP":
        return snapshot(sc, metric)
    r = c[(c.scene == sc) & (c.contrast == name) & (c.metric == metric)]
    if r.empty:
        return None
    r = r.iloc[0]
    sgn = 1.0  # every row is stored as (without ingredient) minus (with ingredient): positive = the ingredient helps
    lo, hi = sorted((sgn * r["lo"], sgn * r["hi"]))
    return dict(n=int(r["n"]), m=sgn * r["mean"], lo=lo, hi=hi)


fig = plt.figure(figsize=(ps.COL_W, 1.90), layout="constrained")
fig.get_layout_engine().set(w_pad=0.01, h_pad=0.01, hspace=0.0, wspace=0.04)
gs = fig.add_gridspec(1, 2)
a = fig.add_subplot(gs[0, 0]); b = fig.add_subplot(gs[0, 1], sharey=a)
H = 0.36
ys = np.arange(len(ROWS))[::-1]
for ax, metric, scale in ((a, "lpips", 1e3), (b, "R", 1.0)):
    for k, sc in enumerate(["outdoor", "bonsai"]):
        for (lab, name), y0 in zip(ROWS, ys):
            r = get(sc, name, metric)
            if r is None:
                continue
            y = y0 + (0.5 - k) * H
            if name in DERIVED:  # derived row: hollow bar in the scene colour
                ax.barh(y, r["m"] * scale, height=H * 0.9, facecolor="white", edgecolor=COL[sc], lw=0.9, zorder=2)
            else:
                ax.barh(y, r["m"] * scale, height=H * 0.9, color=COL[sc], edgecolor="none", zorder=2)
            ax.plot([r["lo"] * scale, r["hi"] * scale], [y, y], color=WHISKER, lw=0.85, solid_capstyle="butt", zorder=3)
            for xe in (r["lo"] * scale, r["hi"] * scale):
                ax.plot([xe, xe], [y - 0.17 * H, y + 0.17 * H], color=WHISKER, lw=0.85, zorder=3)
            if abs(r["m"] * scale) < (0.6 if metric == "lpips" else 0.12):  # near-zero estimate: short tick so the slot is not read as missing
                ax.plot([r["m"] * scale] * 2, [y - 0.3 * H, y + 0.3 * H], color=COL[sc], lw=1.3, zorder=2.5)
            print(NAME[sc], lab, metric, "n", r["n"], round(r["m"] * scale, 2), [round(r["lo"] * scale, 2), round(r["hi"] * scale, 2)])
    ax.axvline(0, color=ZERO, lw=0.7, zorder=1)
    ax.grid(axis="x", color=GRID, lw=0.5, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
a.set_yticks(ys)
a.set_yticklabels([r[0] for r in ROWS])
b.tick_params(labelleft=False)
a.set_xlabel("Gain (×0.001)", labelpad=1)
b.set_xlabel("Earlier (s)", labelpad=1)
b.set_xlim(-0.6, 3.85)
b.set_xticks([0, 1, 2, 3])
a.set_title("(a) LPIPS", loc="left", fontsize=ps.FS, pad=2)
b.set_title("(b) First reach", loc="left", fontsize=ps.FS, pad=2)
b.legend(handles=[Patch(facecolor=COL[s], edgecolor="none", label=NAME[s]) for s in ["outdoor", "bonsai"]], loc="center right",
         frameon=False, handlelength=0.8, handleheight=0.7,
         handletextpad=0.25, borderaxespad=0.05, labelspacing=0.25)
ps.save(fig, "fig05_ablation")
