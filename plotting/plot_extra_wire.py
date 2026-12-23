"""Fig. 7 (file fig07_wire.pdf): Bonsai window intervention and wire-level delivery order (revision).

(a) Unchanged panel (a) of the earlier window figure: LPIPS increase of the layer-locked arms over arm A (tile issuance,
    equal priority), paired 95% t intervals over the primary trajectories, readiness-guarded capture, 1e-3 LPIPS.
(b) New: mean number of object streams that received STREAM frames in each 10 ms bin at the client (Chrome netlog,
    QUIC_SESSION_STREAM_FRAME_RECEIVED on the WebTransport session), K = 48, one dot per valid run, bar = median.
    Arms: A tile/equal (LOD-first order), B tile/banded, C viewport/equal, D viewport/banded (viewport-layer), FCD.
Inputs: data/m2_derived/mechanism/*.csv (panel a), data/figure_inputs/m2_wire_order_runs.csv (panel b, produced by
analysis/m2_wire_order.py from the frozen M2 raw netlogs).
"""
import csv
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd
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


fig = plt.figure(figsize=(ps.COL_W, 1.42), layout="constrained")
fig.get_layout_engine().set(w_pad=0.01, h_pad=0.01, wspace=0.06)
a, b = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1.0, 1.0]})


def series(ax, x, y, off, color, marker, ls="-"):
    ms, hs = [], []
    for K in KS:
        m, h, n = paired(x, y, K)
        ms.append(m); hs.append(h)
        print(f"{y}-{x} K{K} n={n} mean={m:.2f} half={h:.2f} (1e-3)")
    ax.errorbar([i + off for i in range(3)], ms, yerr=hs, color=color, marker=marker, ms=3.4, lw=1.0, ls=ls, elinewidth=1.0)


a.axhline(0, color=ps.REF, lw=0.6, zorder=0)
a.set_xticks(range(3), [f"{k}" for k in KS])
a.set_xlim(-0.45, 2.45)
a.set_xlabel("Window $K$")
series(a, "A", "B", -0.09, "#222222", "P")
series(a, "A", "C", 0.0, "#999933", "h", ls=(0, (2, 1.2)))
series(a, "A", "D", 0.09, ps.COLOR["VA"], ps.MARKER_V0["VA"], ls=ps.LINESTYLE_V0["VA"])
a.set_ylim(-4.5, 16.5)
a.set_yticks([0, 5, 10, 15])
a.set_ylabel("LPIPS (×0.001)", labelpad=1)
a.text(1.75, 15.8, "Both", color=ps.COLOR["VA"], fontsize=ps.FS, ha="center", va="top")
a.text(1.0, 4.1, "Priority", color="#222222", fontsize=ps.FS, ha="center", va="top")
a.text(1.25, -4.2, "Issuance", color="#999933", fontsize=ps.FS, ha="center", va="bottom")
a.set_title("(a) LPIPS increase", loc="left", fontsize=ps.FS, pad=2)

w = pd.read_csv(ps.DATA / "m2_wire_order_runs.csv")
w = w[(w.K == 48) & (w.map_ok == True)]  # noqa: E712
ARMS = [("A", "Tile, equal", ps.COLOR["L"]), ("C", "View, equal", "#999933"), ("B", "Tile, banded", "#222222"),
        ("D", "View, banded", ps.COLOR["VA"]), ("FCD", "CCD", ps.COLOR["FCD"])]
rng = np.random.default_rng(1)
for i, (arm, lab, col) in enumerate(ARMS):
    y = len(ARMS) - 1 - i
    v = w.loc[w.arm == arm, "conc"].to_numpy()
    med = float(np.median(v))
    b.barh(y, med, height=0.62, color=col, alpha=0.30, edgecolor=col, lw=0.8, zorder=1)
    b.scatter(v, y + rng.uniform(-0.17, 0.17, len(v)), s=6, color=col, zorder=2, lw=0)
    print(f"{arm} K48 n={len(v)} conc median={med:.2f} serial median={w.loc[w.arm == arm, 'serial'].median():.3f}")
b.set_yticks(range(len(ARMS)), [x[1] for x in ARMS][::-1], fontsize=ps.FS)
b.tick_params(axis="y", length=0, pad=1)
b.set_xlim(0, 6)
b.set_xticks([0, 2, 4, 6])
b.set_xlabel("Streams per 10 ms", labelpad=1)
b.set_title("(b) Wire order", loc="left", fontsize=ps.FS, pad=2)
ps.save(fig, "extra_wire")
