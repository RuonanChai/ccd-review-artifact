"""Fig. 6 (revision 16 section 2): matched real frames and an error-reduction map, Bonsai.

Source frames: archived 640x360 captures from the confirmatory study (headed,
single host, 10 Mb/s), trajectory with the lower-median run-level gain of FCD
over LOD-first among the 12 trajectories (rule written after the study,
analysis/joint_sources.py), checkpoint 5 s into motion.
LPIPS values quoted in the caption are those of the full 640x360 frames used
by the endpoint (selection.csv, lpips_p2_t5), not of the crops shown.

Display crop: rows 0 to 359 of every 640x360 frame (the rows in which the
reference has any non-black pixel), i.e. 640x360, identical for all panels.
Pixel error E(x, y) = mean over RGB of |I(x, y) - I_ref(x, y)|, intensities in [0, 1].
Error reduction D = E_LOD - E_FCD: positive where FCD is closer to the
reference, negative where it is farther; zero-centered diverging map clipped at
+/-VMAX, values beyond drawn at the end colors.
ROI (e, f): one fixed region of the cropped frame, the rug and table,
identical in both panels, shown at the same column width without resampling
other than the PDF viewer's display scaling; no enhancement or inpainting.

Layout (revision 16): every axes is placed at an exact position computed in
points, so the left and right image columns share their left edges, widths,
and gap in all three rows; each row's two titles share one baseline; the
colorbar sits in its own strip to the right of the right column and does not
change any image position. Run with "check" to print the axes rectangles.
"""
import sys

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from PIL import Image

import plot_style as ps

Q = ps.ROOT / "data" / "qualitative_lod"
sel = pd.read_csv(Q / "selection.csv")
s = sel[sel.scene == "bonsai"].set_index("arm")
img = {a: np.asarray(Image.open(Q / s.loc[a, "file"]).convert("RGB"), dtype=float) / 255.0 for a in ["L", "FCD", "REF"]}
H0, W0 = img["REF"].shape[:2]
rows = np.where(img["REF"].max(axis=(1, 2)) > 0.02)[0]
r0, r1 = int(rows.min()), int(rows.max()) + 1
img = {a: v[r0:r1] for a, v in img.items()}
E = {a: np.abs(img[a] - img["REF"]).mean(axis=2) for a in ["L", "FCD"]}
Dmap = E["L"] - E["FCD"]
VMAX = 0.1

# Fixed semantic region (rows, cols of the cropped frame): rug and table.
ROI = (202, 322, 340, 580)
y0, y1, x0, x1 = ROI

# ---- geometry in points
PT = 72.0
FW = ps.COL_W * PT                    # 250.56 pt
GAP = 4.0                             # gap between the two image columns
CB_GAP, CB_W, CB_LAB = 3.0, 5.0, 22.0  # colorbar strip: gap, bar, tick labels
CW = (FW - GAP - CB_GAP - CB_W - CB_LAB) / 2.0
HC = r1 - r0
H_TOP = CW * HC / W0                  # rows 1 and 2: full-width crop
H_ROI = CW * (y1 - y0) / (x1 - x0)    # row 3: ROI at the same column width
TITLE = ps.FS + 2.0                   # title band above each image row
ROWGAP = 2.0
heights = [H_TOP, H_TOP, H_ROI]
FH = sum(heights) + 3 * TITLE + 2 * ROWGAP + 1.0
XL = [0.0, CW + GAP]

fig = plt.figure(figsize=(FW / PT, FH / PT))


def rect(x, ytop, w, h):
    """Axes rectangle from a top-left corner in points."""
    return [x / FW, (FH - ytop - h) / FH, w / FW, h / FH]


axes, title_y = [], []
yt = 0.0
for h in heights:
    yt += TITLE
    title_y.append(yt - 2.5)          # baseline 2.5 pt above the image top
    axes.append([fig.add_axes(rect(XL[0], yt, CW, h)), fig.add_axes(rect(XL[1], yt, CW, h))])
    yt += h + ROWGAP

panels = [[(img["L"], "(a) LOD-first"), (img["FCD"], "(b) CCD")],
          [(img["REF"], "(c) Reference"), (None, "(d) Error reduction")],
          [(img["L"][y0:y1, x0:x1], "(e) LOD-first, box"), (img["FCD"][y0:y1, x0:x1], "(f) CCD, box")]]
for ri, (row, ty) in enumerate(zip(panels, title_y)):
    for ci, (im, t) in enumerate(row):
        ax = axes[ri][ci]
        if im is None:
            mappable = ax.imshow(Dmap, cmap="PuOr", vmin=-VMAX, vmax=VMAX, interpolation="none", aspect="auto")
        else:
            ax.imshow(im, interpolation="none", aspect="auto")
        if ri < 2 and not (ri == 1 and ci == 1):
            ax.add_patch(plt.Rectangle((x0 - 0.5, y0 - 0.5), x1 - x0, y1 - y0, fill=False, ec="#FFD400", lw=0.8))
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)
        fig.text(XL[ci] / FW, 1 - ty / FH, t, ha="left", va="baseline", fontsize=ps.FS, color=ps.TEXT)

# colorbar strip beside row 2 only, outside both columns
yt2 = TITLE * 2 + H_TOP + ROWGAP
cax = fig.add_axes(rect(2 * CW + GAP + CB_GAP, yt2, CB_W, H_TOP))
cb = fig.colorbar(mappable, cax=cax, ticks=[-0.1, 0, 0.1])
cb.ax.set_yticklabels(["−0.1", "0", "0.1"])
cb.ax.tick_params(length=2, pad=1.5)
cb.outline.set_linewidth(0.5)
ps.save(fig, "fig07_frames")

print(f"frame {W0}x{H0}, crop rows {r0}-{r1 - 1} ({W0}x{HC}), ROI rows {y0}-{y1} cols {x0}-{x1}")
print(f"column width {CW:.2f} pt, gap {GAP} pt, figure {FW:.2f} x {FH:.2f} pt")
print("D mean", round(float(Dmap.mean()), 4), "share D>0.05", round(float((Dmap > 0.05).mean()), 3),
      "share D<-0.05", round(float((Dmap < -0.05).mean()), 3), "clipped share", round(float((np.abs(Dmap) > VMAX).mean()), 4))
if len(sys.argv) > 1 and sys.argv[1] == "check":
    for ri, row in enumerate(axes):
        for ci, ax in enumerate(row):
            x, y, w, h = ax.get_position().bounds
            print(ri, ci, "left %.3f width %.3f bottom %.3f height %.3f (pt)" % (x * FW, w * FW, y * FH, h * FH))
