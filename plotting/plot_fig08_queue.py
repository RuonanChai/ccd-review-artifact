"""Fig. 8 (file fig08_live.pdf): an object-count window freezes the order early; a byte budget keeps it live .

Share of payload bytes first issued by time t after motion onset, median over the N1 trajectories (bands:
interquartile range), for LOD-first, CCD, CCD frozen at onset, and CCD with the byte budget.
(a, b) The same for Outdoor at 100 Mb/s and Bonsai at 10 Mb/s: outdoors every policy keeps issuing during most of the
    motion; on Bonsai CCD and its frozen twin have issued 90% of the bytes 1.3 s after onset and all of them by about 1.5 s.
Inputs: data/figure_inputs/n27_mech_timeline.csv (analysis/n27_mech.py), data/figure_inputs/n27_checkpoints.csv
(analysis/n27_stats.py).
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats

import plot_style as ps

tl = pd.read_csv(ps.DATA / "n27_mech_timeline.csv")
cp = pd.read_csv(ps.DATA / "n27_checkpoints.csv")
ARMS = [("L", "LOD-first", ps.COLOR["L"], ps.LINESTYLE["L"]),  # same dash as Fig. 6
        ("FCD", "CCD", ps.COLOR["FCD"], "-"),
        ("FCDF", "Frozen", "#AA3377", (0, (3, 1.2))),
        ("FCDB", "Budget", "#117733", (0, (1, 1)))]
T = np.linspace(-3.0, 30.0, 331)

fig = plt.figure(figsize=(ps.COL_W, 1.36), layout="constrained")
fig.get_layout_engine().set(w_pad=0.01, h_pad=0.01, wspace=0.05)
axes = fig.subplots(1, 2, sharey=True)
for ax, (sc, title) in zip(axes, [("outdoor", "(a) Outdoor, 100 Mb/s"), ("bonsai", "(b) Bonsai, 10 Mb/s")]):
    sub = tl[tl.scene == sc]
    for code, lab, col, ls in ARMS:
        curves = []
        for rid, g in sub[sub.arm == code].groupby("run_id"):
            g = g.sort_values("t_issue_s")
            curves.append(np.interp(T, g.t_issue_s.to_numpy(), np.cumsum(g.bytes.to_numpy()) / g.bytes.sum(), left=0.0, right=1.0))
        if not curves:
            continue
        C = np.vstack(curves)
        med, q1, q3 = np.median(C, 0), np.percentile(C, 25, 0), np.percentile(C, 75, 0)
        ax.fill_between(T, q1, q3, color=col, alpha=0.15, lw=0)
        ax.plot(T, med, color=col, ls=ls, lw=1.2, label=lab)
        print(sc, lab, "n", len(curves), "issued by onset", round(float(np.interp(0, T, med)), 3), "t90", round(float(T[np.argmax(med >= 0.9)]), 2))
    ax.axvline(0, color=ps.REF, lw=0.6)
    ax.set_xlim(-3, 30); ax.set_xticks([0, 10, 20, 30])
    ax.set_xlabel("Time from onset (s)", labelpad=1)
    ax.set_title(title, loc="left", fontsize=ps.FS, pad=2)
axes[0].set_ylim(0, 1.02); axes[0].set_yticks([0, 0.5, 1])
axes[0].set_ylabel("Share of bytes issued", labelpad=1)
# legend in the empty lower right of panel (a): every Outdoor curve has reached 1 by about 22 s, so no data is covered
axes[0].legend(loc="lower right", handlelength=1.5, labelspacing=0.12, borderaxespad=0.05, handletextpad=0.3, fontsize=ps.FS, frameon=False)
ps.save(fig, "fig08_queue")
