"""Fig. 3 (revision 14 redesign): the viewport-priority reversal, the sharing
manipulations, and an idealized fluid model, as grouped bars.

(a) Mean paired LPIPS gain of the first policy over the second, with 95% t
    intervals. Solid bars: 12 independent confirmatory trajectories per scene.
    Hatched bars: repeated runs of fixed trajectories (diagnostic family: one
    fast-turn trajectory, 3 Large Scene and 5 Bonsai runs per policy; initial
    confirmation: 2 Large Scene trajectories, 30 runs, and 1 Bonsai trajectory,
    10 runs), whose intervals reflect run-to-run noise only.
(b) Idealized fluid model (analysis/cmd14_analyses.py, K = 48): mean object
    completion time as a fraction of the scene's transfer time, for
    size-blind strict order, sharing within a layer, and smallest-first, with
    real sizes and with sizes made uniform inside each layer (hatched,
    in-model counterfactual). Model output, not measured data.
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

from matplotlib.colors import to_rgba
import plot_style as ps
from scene_aliases import scene

f2 = pd.read_csv(ps.DATA / "f2_contrasts.csv")
f1 = pd.read_csv(ps.DATA / "f1_contrasts.csv")
c1 = pd.read_csv(ps.DATA / "c1_contrasts.csv")
sw = pd.read_csv(ps.DATA / "cmd14_model_sweep.csv")
sw = sw[sw.K == 48].set_index("scene")


def f2row(sc, contrast):
    r = f2[(f2.scene == sc) & (f2.contrast == contrast) & (f2.family.str.startswith("attr"))].iloc[0]
    return r["mean"], r["lo95"], r["hi95"], True


def f1row(sc, contrast):
    r = f1[(f1.scene == sc) & (f1.contrast == contrast)].iloc[0]
    return r["mean"], r["lo95"], r["hi95"], False


def c1row(sc, contrast, sign=1.0):
    r = c1[(c1.scene == sc) & (c1.contrast == contrast)].iloc[0]
    lo, hi = sorted([sign * r["lo95"], sign * r["hi95"]])
    return sign * r["mean"], lo, hi, False


rows = [  # revision: labels name both policies of each paired comparison (review 10-D), Table 1 names
    ("Viewport-layer\nvs. LOD-first", lambda sc: f2row(sc, "VA - L")),
    ("Layer cost-density\nvs. viewport-layer", lambda sc: f2row(sc, "WSPT - VA")),
]

fig = plt.figure(figsize=(ps.COL_W, 2.25), layout="constrained")  # two confirmatory rows with full policy names  # revision 22: panel (a) plot area 0.475 -> 0.693 in, +46%
fig.get_layout_engine().set(w_pad=0.035, h_pad=0.02, hspace=0.04)
top, bot = fig.subfigures(2, 1, height_ratios=[1.3, 1.0])
for _sf in (top, bot):  # unpainted subfigure frames could print a zero coordinate as "-0" from run to run
    _sf.patch.set_visible(False)
gs = top.add_gridspec(2, 1, height_ratios=[0.2, 1.0])
lax = top.add_subplot(gs[0])
lax.axis("off")
a = top.add_subplot(gs[1])
b = bot.add_subplot(1, 1, 1)

h = 0.36
for i, (lab, fn) in enumerate(rows):
    for k, sc in enumerate(["outdoor", "bonsai"]):
        m, lo, hi, indep = fn(sc)
        y = i + (k - 0.5) * h
        col = ps.SCENE_COLOR_V0[sc]
        fill = col if indep else "white"
        a.barh(y, m, height=h * 0.92, color=fill, edgecolor=col, lw=0.8,
               hatch=None if indep else "////")
        a.plot([lo, hi], [y, y], color=ps.TEXT, lw=0.9, solid_capstyle="butt")
a.axvline(0, color=ps.TEXT, lw=0.7)
a.set_yticks(range(len(rows)))
a.set_yticklabels([r[0] for r in rows], linespacing=0.95)
a.invert_yaxis()
a.set_ylim(len(rows) - 0.5, -0.55)
a.set_xlim(-0.016, 0.021)
a.set_xticks([-0.01, 0, 0.01, 0.02])
a.set_xticklabels(["−0.01", "0", "0.01", "0.02"])
a.set_xlabel("LPIPS gain of first policy")
a.tick_params(axis="y", length=0)
a.annotate("(a)", xy=(0.005, 1.0), xycoords=("figure fraction", "axes fraction"), ha="left", va="bottom", fontsize=ps.FS_PANEL, color=ps.TEXT)

handles = [Patch(fc=ps.SCENE_COLOR_V0["outdoor"], ec=ps.SCENE_COLOR_V0["outdoor"], label=scene("outdoor")),
           Patch(fc=ps.SCENE_COLOR_V0["bonsai"], ec=ps.SCENE_COLOR_V0["bonsai"], label=scene("bonsai")),
           ]
lax.legend(handles=handles, loc="center", ncol=2, handlelength=1.0, columnspacing=0.6, handletextpad=0.3, borderaxespad=0.0, bbox_to_anchor=(0.47, 0.5))

# (b) model
groups = [("outdoor", "real", 0.0), ("outdoor", "uniform", 1.0), ("bonsai", "real", 2.4), ("bonsai", "uniform", 3.4)]
disc = [("strict", "Serial", "#3A3A3A"), ("shared_layer", "Equal", "#A8A8A8"),
        ("smallest_first", "Smallest first", "#E4E4E4")]
bw = 0.27
for gi, (sc, sizes, gx) in enumerate(groups):
    for di, (key, lab, col) in enumerate(disc):
        if sizes == "uniform" and key == "smallest_first":
            continue
        k = key if sizes == "real" else "uniform_" + key
        x = gx + (di - 1) * bw
        b.bar(x, sw.loc[sc, k], width=bw * 0.92, color=col, edgecolor=ps.TEXT, lw=0.7,
              hatch=None, label=lab if gi == 0 else None)
b.set_xticks([g[2] for g in groups])
b.set_xticklabels(["Measured", "Layer-mean", "Measured", "Layer-mean"])
b.tick_params(axis="x", length=0, pad=1)
for x, sc in [(0.5, "outdoor"), (2.9, "bonsai")]:
    b.text(x, -0.27, scene(sc), transform=b.get_xaxis_transform(), ha="center", va="top", fontsize=ps.FS)
b.set_ylabel("Mean completion /\ntransfer time")
b.set_xlim(-0.5, 3.85)
b.set_ylim(0, 0.55)
b.set_yticks([0, 0.2, 0.4])
b.legend(loc="upper center", ncol=3, handlelength=1.0, borderaxespad=0.0, bbox_to_anchor=(0.5, 1.04), columnspacing=0.8)
b.set_title("(b) Model output, lower is better", loc="left", fontsize=ps.FS, pad=2)

ps.save(fig, "fig03_reversal")
print(sw[["strict", "shared_layer", "smallest_first", "uniform_strict", "uniform_shared_layer"]].round(3))
