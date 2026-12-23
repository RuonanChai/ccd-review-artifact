"""Fig. 5 (revision 14 redesign): when during motion FCD's gain arises.

For each of the 20 one-second checkpoints of motion, the paired LPIPS gain of
FCD over each baseline (baseline minus FCD, same trajectory), averaged over the
12 confirmatory trajectories per scene, with 95% t bands across trajectories.
Checkpoint-level curves complement, and do not replace, the preregistered
run-level endpoint (mean over the 20 checkpoints), reported in Table III.
Input: data/figure_inputs/cmd14_checkpoint_gain.csv (analysis/cmd14_analyses.py).
revision 24 layout: the baseline legend moved from a separate top row into the empty upper-right region of
panel (b), where every band stays below 0.05 after 5 s; the shared x label is drawn once; the y range is
fitted to the bands (-0.020 to 0.111) plus headroom for the in-panel legend; the figure lost the legend row (1.60 to 1.42 in).
Colors, line styles, bands, data and font sizes are unchanged.
"""
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import plot_style as ps
from scene_aliases import scene

g = pd.read_csv(ps.DATA / "cmd14_checkpoint_gain.csv")
bases = ["L", "VA", "WSPT"]

fig = plt.figure(figsize=(ps.COL_W, 1.42), layout="constrained")
fig.get_layout_engine().set(w_pad=0.01, h_pad=0.01, hspace=0.0, wspace=0.04)
gs = fig.add_gridspec(1, 2)
axes = [fig.add_subplot(gs[0, 0])]
axes.append(fig.add_subplot(gs[0, 1], sharey=axes[0]))
for ax, sc, letter in zip(axes, ["outdoor", "bonsai"], "ab"):
    for b in bases:
        d = g[(g.scene == sc) & (g.base == b)].sort_values("t")
        ax.fill_between(d.t, d.lo, d.hi, color=ps.COLOR[b], alpha=0.14, lw=0)
        ax.plot(d.t, d["mean"], color=ps.COLOR[b], ls=ps.LINESTYLE[b], lw=1.2)
    ax.axhline(0, color=ps.TEXT, lw=0.7)
    ax.set_xlim(1, 20)
    ax.set_xticks([1, 5, 10, 15, 20])
    ax.set_title(f"({letter}) {scene(sc)}", fontsize=ps.FS, pad=2, loc="left")
    ax.grid(axis="y")
axes[0].set_ylim(-0.024, 0.128)
axes[0].set_yticks([0, 0.05, 0.1])
axes[0].set_ylabel("LPIPS gain of CCD")
axes[1].tick_params(labelleft=False)
hs = [Line2D([], [], color=ps.COLOR[b], ls=ps.LINESTYLE[b], lw=1.2, label=ps.LABEL[b]) for b in bases]
axes[1].legend(handles=hs, loc="upper right", ncol=1, frameon=True, facecolor="white", edgecolor="none", framealpha=1, borderpad=0.25, handlelength=1.4, handletextpad=0.3,
               borderaxespad=0.15, labelspacing=0.2)
fig.supxlabel("Checkpoint (s)", fontsize=ps.FS)
ps.save(fig, "fig06_primary")
for sc in ["outdoor", "bonsai"]:
    for b in bases:
        d = g[(g.scene == sc) & (g.base == b)].sort_values("t")
        print(sc, b, "max", round(d["mean"].max(), 4), "at", int(d.t[d["mean"].idxmax()]),
              "first-5s mean", round(d[d.t <= 5]["mean"].mean(), 4), "last-10s mean", round(d[d.t > 10]["mean"].mean(), 4))
