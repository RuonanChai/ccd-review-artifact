"""Fig. 2: object-size distribution and objects per layer relative to the issuance window.

Denominators: non-empty objects only (Large Scene 1,165 of 1,173 admitted; the
eight zero-byte objects carry only a header; Bonsai 222 present objects, 12
missing layers skipped). Panel (b) uses grouped bars on a linear axis.
revision 24 layout: the scene legend moved from a separate top row into the empty lower-left region of the
CCDF, the figure lost that row (1.65 to 1.45 in), and panel (a) now spans the full data range, so the three
largest outdoor objects (CCDF below 0.003) are no longer clipped. Colors, data and font sizes are unchanged.
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullLocator

from matplotlib.colors import to_rgba
import plot_style as ps
from scene_aliases import scene

obj = pd.read_csv(ps.DATA / "scene_objects.csv")

from matplotlib.patches import Patch

fig = plt.figure(figsize=(ps.COL_W, 1.45), layout="constrained")
fig.get_layout_engine().set(w_pad=0.02, h_pad=0.01, hspace=0.0, wspace=0.06)
gs = fig.add_gridspec(1, 2)
a = fig.add_subplot(gs[0, 0])
b = fig.add_subplot(gs[0, 1])

for sc in ["outdoor", "bonsai"]:
    x = np.sort(obj[obj.scene == sc].bytes.values / 1024.0)
    ccdf = 1.0 - np.arange(len(x)) / len(x)
    a.step(x, ccdf, where="post", color=ps.SCENE_COLOR[sc], lw=1.2,
           ls="-" if sc == "outdoor" else (0, (3, 1.2)), label=scene(sc))
a.set_xscale("log")
a.set_yscale("log")
a.set_xlabel("Object size (KiB)")
a.set_ylabel("CCDF")
a.set_xticks([0.1, 10, 1000])
a.set_xticklabels(["0.1", "10", "1000"])
a.xaxis.set_minor_locator(NullLocator())
a.set_xlim(0.025, 4500)
a.set_ylim(6e-4, 1.25)
a.yaxis.set_major_locator(FixedLocator([0.001, 0.01, 0.1, 1]))
a.set_yticklabels(["0.001", "0.01", "0.1", "1"])
a.yaxis.set_minor_locator(NullLocator())
ps.panel(a, "a", x=-0.03)

w = 0.38
for k, sc in enumerate(["outdoor", "bonsai"]):
    n = obj[obj.scene == sc].groupby("lod").size()
    b.bar(n.index + (k - 0.5) * w, n.values, width=w, color=ps.SCENE_COLOR_V0[sc], lw=0, label=scene(sc))
b.axhline(48, color=ps.TEXT, lw=0.9, ls=(0, (2, 1.5)))
b.text(6.45, 58, "K = 48", ha="right", va="bottom", fontsize=ps.FS, color=ps.TEXT)
b.set_ylim(0, 330)
b.set_yticks([0, 100, 200, 300])
b.set_xticks([1, 2, 3, 4, 5, 6])
b.set_xlim(0.5, 6.5)
b.set_xlabel("LOD layer")
b.set_ylabel("Objects")
from matplotlib.lines import Line2D
hs = [Line2D([], [], color=ps.SCENE_COLOR["outdoor"], lw=1.6, label=scene("outdoor")),
      Line2D([], [], color=ps.SCENE_COLOR["bonsai"], lw=1.6, ls=(0, (3, 1.2)), label=scene("bonsai"))]
a.legend(handles=hs, loc="lower left", ncol=1, handlelength=2.0, borderaxespad=0.2, labelspacing=0.25)
ps.panel(b, "b", x=-0.03)

ps.save(fig, "fig02_workload")

for sc in ["outdoor", "bonsai"]:
    s = obj[obj.scene == sc].sort_values("bytes")
    tot = s.bytes.sum()
    print(sc, "objects", len(s), "MB", round(tot / 1e6, 2), "median KiB", round(s.bytes.median() / 1024, 2),
          "max KiB", round(s.bytes.max() / 1024, 1), "per-layer", s.groupby("lod").size().to_dict(),
          "largest 48 share", round(s.tail(48).bytes.sum() / tot, 3))
