"""Shared figure style for the manuscript.

Figures are drawn at their final printed size (ACM sigconf column width 3.34 in,
text width 7.0 in) and included without scaling, so the font sizes set
here are the font sizes in the compiled PDF.
"""
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = Path(os.environ["FIG_OUT_DIR"]).resolve() if os.environ.get("FIG_OUT_DIR") else ROOT / "paper" / "figures"
DATA = ROOT / "data" / "figure_inputs"

# Physical widths in inches (ACM acmart sigconf, US letter).
COL_W = 3.32  # ACM sigconf column 241 pt = 3.34 in
TEXT_W = 6.98  # ACM sigconf text width 506 pt = 7.0 in

# The paper figures use Arial. Set ARIAL_DIR to a folder containing arial.ttf, or install Arial system-wide.
# [artifact] Without Arial the figures fall back to DejaVu Sans with a warning (same data, different typography).
_FONT = "Arial"
_d = os.environ.get("ARIAL_DIR", "")
if _d and Path(_d, "arial.ttf").is_file():
    for f in ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"):
        if Path(_d, f).is_file():
            font_manager.fontManager.addfont(str(Path(_d, f)))
else:
    try:
        font_manager.findfont("Arial", fallback_to_default=False)
    except ValueError:
        import warnings
        warnings.warn("Arial not found (set ARIAL_DIR); falling back to DejaVu Sans")
        _FONT = "DejaVu Sans"

# Joint review draft. All labels at printed size.
FS = float(os.environ.get("FIG_FONT_PT", "8.5"))  # tick labels, legends, annotations
FS_LABEL = FS    # axis labels
FS_PANEL = FS    # panel letters

plt.rcParams.update({
    "font.family": _FONT,
    "mathtext.fontset": "custom",
    "mathtext.rm": _FONT,
    "mathtext.it": _FONT + ":italic",
    "mathtext.bf": _FONT + ":bold",
    "axes.unicode_minus": True,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.size": FS,
    "axes.labelsize": FS_LABEL,
    "axes.titlesize": FS_PANEL,
    "xtick.labelsize": FS,
    "ytick.labelsize": FS,
    "legend.fontsize": FS,
    "legend.frameon": False,
    "legend.handlelength": 1.4,
    "legend.handletextpad": 0.4,
    "legend.borderaxespad": 0.2,
    "legend.columnspacing": 0.9,
    "axes.linewidth": 0.6,
    "axes.edgecolor": "#222222",
    "axes.labelcolor": "#222222",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.labelpad": 2.0,
    "xtick.color": "#222222",
    "ytick.color": "#222222",
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.major.size": 2.5,
    "ytick.major.size": 2.5,
    "xtick.major.pad": 1.5,
    "ytick.major.pad": 1.5,
    "lines.linewidth": 1.2,
    "lines.markersize": 4.0,
    "errorbar.capsize": 0,
    "grid.color": "#E3E3E3",
    "grid.linewidth": 0.5,
    "savefig.dpi": 600,
    "figure.dpi": 150,
})

# Method colors are fixed across all figures (revision 20 v1.1, author-selected JAMA-style palette).
# Layer cost-density uses the documented darker ochre #B77939 instead of #DF8F44: the lighter tone has a
# 2.6:1 contrast against white, below the 3:1 graphics threshold for thin dotted lines at 8-9 pt
# (see the palette QA note). Line style and marker separate FCD and viewport-layer, whose gray levels are close.
COLOR = {
    "FCD": "#B24745",
    "L": "#374E55",
    "VA": "#6A6599",
    "WSPT": "#B77939",
    "Lfifo": "#929292",
    "FRV": "#B24745",
    "FCDU": "#B24745",
    "VAPS": "#6A6599",
}
MARKER = {"FCD": "o", "L": "s", "VA": "^", "WSPT": "D", "Lfifo": "x", "FRV": "o", "FCDU": "o", "VAPS": "^"}
LINESTYLE = {"FCD": "-", "L": (0, (4, 1.5)), "VA": (0, (4, 1.2, 1, 1.2)), "WSPT": (0, (1.2, 1.2)),
             "Lfifo": (0, (7, 2)), "FRV": "-", "FCDU": "-", "VAPS": (0, (4, 1.2, 1, 1.2))}
HATCH = {"FCD": "", "L": "//", "VA": "\\\\", "WSPT": "....", "Lfifo": "xx"}
LABEL = {"FCD": "CCD", "L": "LOD-first", "VA": "Viewport-layer", "WSPT": "Layer cost-density", "Lfifo": "LOD-first, serial",
         "FRV": "Frontier, no size", "FCDU": "CCD, equal weights", "VAPS": "Viewport-layer, shared"}

# Scene semantics use colors that never denote a policy, so one hue has one meaning per paper.
SCENE_COLOR = {"outdoor": "#487E6D", "bonsai": "#8F7C60"}
# revision 21: Figs. 1-4 keep their pre-revision 20 colors, frozen. Scene colors follow Figs. 2-3 everywhere,
# so one hue keeps one meaning; policy colors in Figs. 5-10 keep the revision 20 palette.
COLOR_V0 = {"FCD": "#0072B2", "L": "#666666", "VA": "#D55E00", "WSPT": "#009E73"}
MARKER_V0 = {"FCD": "o", "L": "s", "VA": "^", "WSPT": "D"}
LINESTYLE_V0 = {"FCD": "-", "L": (0, (1.2, 1.2)), "VA": (0, (4, 1.5)), "WSPT": (0, (4, 1.2, 1, 1.2))}
SCENE_COLOR_V0 = {"outdoor": "#332288", "bonsai": "#CC6677", "garden": "#117733", "train": "#117733"}  # garden added for the revision
SCENE_COLOR = SCENE_COLOR_V0
SCENE_MARKER = {"outdoor": "o", "bonsai": "s"}
MODE_COLOR = {"headed": "#222222", "headless": "#9A9A9A"}
MODE_MARKER = {"headed": "o", "headless": "D"}
TEXT = "#222222"
REF = "#9A9A9A"


def panel(ax, letter, x=-0.02, y=1.0):
    ax.text(x, y, f"({letter})", transform=ax.transAxes, ha="right", va="bottom",
            fontsize=FS_PANEL, fontweight="normal", color=TEXT)


def save(fig, name):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = FIG_DIR / f"{name}.pdf"
    # No creator, producer, or timestamps: embedded figures must not leak time zone or tooling.
    fig.savefig(out, bbox_inches=None, pad_inches=0.0,
                metadata={"Creator": None, "Producer": None, "CreationDate": None, "ModDate": None})
    plt.close(fig)
    print("wrote", out.name)
    return out
