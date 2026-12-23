#!/usr/bin/env python3
"""Generate the data tables of the manuscript from data/figure_inputs.

generated/tab_primary.tex      Table: preregistered confirmatory endpoint (six contrasts).
generated/tab_crossdevice.tex  Table: twelve preregistered primary cross-device cells.
Gains are mean paired LPIPS differences (baseline minus FCD); the cross-device
table reports them in units of 10^-3 LPIPS to keep the columns narrow.
"""
from pathlib import Path

import pandas as pd

import plot_style as ps
from scene_aliases import scene, device, SCENE_SHORT

OUT = ps.ROOT / "paper" / "generated"
OUT.mkdir(exist_ok=True)
MINUS = "$-$"


def wrap(spec, header, body):
    """Complete tabular, so the manuscript can \\input it outside an alignment."""
    return ("\\begin{tabular}{" + spec + "}\n\\toprule\n" + header + " \\\\\n\\midrule\n"
            + "\n".join(body) + "\n\\bottomrule\n\\end{tabular}\n")


def num(x, d=1):
    if round(x, d) == 0:
        x = 0.0
    s = f"{x:.{d}f}"
    return s.replace("-", MINUS) if x < 0 else s


# ---------------------------------------------------------------- primary endpoint
f2 = pd.read_csv(ps.DATA / "f2_contrasts.csv")
ps_ = pd.read_csv(ps.DATA / "f2_per_seed_lpips.csv")
ttq = pd.read_csv(ps.DATA / "f2_time_to_quality_contrasts.csv")  # paired seconds earlier to LPIPS <= 0.05
piv = ps_.pivot_table(index=["scene", "block"], columns="arm", values="lpips_mean")
lines = []
for sc in ["outdoor", "bonsai"]:
    for b in ["L", "VA", "WSPT"]:
        r = f2[(f2.family == "H1") & (f2.scene == sc) & (f2.contrast == f"FCD - {b}")].iloc[0]
        t = ttq[(ttq.scene == sc) & (ttq.base == b) & (ttq.metric == "R")].iloc[0]
        p = piv.loc[sc]
        wins = int((p[b] > p["FCD"]).sum())
        e = f"{r['p_holm']:.1e}".replace("e-0", "e-").split("e")
        pstr = f"${e[0]}\\times10^{{{int(e[1])}}}$"
        # revision 25: the Gain column is shaded (identifies the compared quantity, not significance)
        lines.append(f"{SCENE_SHORT[sc] if b == 'L' else ''} & {ps.LABEL[b]} & \\cellcolor{{gainblue}}{r['mean']:.4f} & "
                     f"{r['lo95']:.4f} to {r['hi95']:.4f} & {pstr} & {wins} & {t['mean']:.1f} \\\\")
    if sc == "outdoor":
        lines.append("\\addlinespace[2pt]")
(OUT / "tab_primary.tex").write_text(wrap("@{}l l r r r r r@{}", "Scene & Baseline & Gain & 95\\% CI & Holm $p$ & Wins & Earlier, s", lines))

# ---------------------------------------------------------------- cross-device cells
c = pd.read_csv(ps.DATA / "cmd14_crossdevice_cells.csv")
VERD = {"HVB_ROBUSTNESS_SUPPORTED": "robust", "HVB_INCONCLUSIVE": "inconclusive",
        "HVB_MODE_SENSITIVE": "mode-sensitive"}
NET = {"N2": "50", "N3": "+40"}
rows = []
prev = None
for _, r in c.iterrows():
    key = (r.scene, r.net)
    lab = f"{SCENE_SHORT[r.scene]}, {NET[r.net]}" if key != prev else ""
    if prev is not None and key != prev:
        rows.append("\\addlinespace[2pt]")
    prev = key
    rows.append(f"{lab} & {device(r.device)} & {num(1e3 * r.g_headed)} & {num(1e3 * r.g_headless)} & "
                f"{num(1e3 * r.mode_lo90)} to {num(1e3 * r.mode_hi90)} & {VERD[r.verdict]} & "
                f"{'yes' if r.drop_equiv else 'no'} \\\\")
(OUT / "tab_crossdevice.tex").write_text(wrap("@{}l l r r l l l@{}",
                                              "Scene, Mb/s & Client & Headed & Headless & Mode diff. & Verdict & Guard", rows))
# ---------------------------------------------------------------- headed-only cross-device (exploratory)
import json

hr = pd.read_csv(ps.DATA / "cmd14_headed_regime.csv").set_index(["regime", "base"])
tq = pd.read_csv(ps.DATA / "cmd15_ttq.csv").set_index(["regime", "tau", "base"])
REG = [("large_long", "Outdoor, all shaped settings"), ("bonsai_long", "Bonsai, 10\\,Mb/s"),
       ("bonsai_short", "Bonsai, 50\\,Mb/s")]
SHORTB = {"L": "LOD-first", "VA": "Viewport-layer", "WSPT": "Cost-density"}


def pm(m, lo, hi, d):
    """mean with symmetric 95% half-width, e.g. 0.041$\\pm$0.013"""
    return f"{num(m, d)}$\\pm${(hi - lo) / 2:.{d}f}"


hrows, full = [], []
for rg, lab in REG:
    hrows.append(("\\addlinespace[2pt]\n" if hrows else "") + f"\\rowcolor{{groupgray}}[0pt][0pt]\\multicolumn{{6}}{{@{{}}l}}{{\\emph{{{lab}}}}} \\\\")
    for b in ["L", "VA", "WSPT"]:
        r = hr.loc[(rg, b)]
        t = tq.loc[(rg, 0.05, b)]
        hrows.append(f"{SHORTB[b]} & \\cellcolor{{gainblue}}{pm(r.lpips_mean, r.lpips_mean_lo, r.lpips_mean_hi, 3)} & "
                     f"{int(t.n_reach_fcd)},{int(t.n_reach_base)} & {pm(t.rtime_diff, t.rtime_lo, t.rtime_hi, 1)} & "
                     f"{pm(r.raf_p95_ms, r.raf_p95_ms_lo, r.raf_p95_ms_hi, 0)} & "
                     f"{pm(r.chrome_mem_peak_mb, r.chrome_mem_peak_mb_lo, r.chrome_mem_peak_mb_hi, 0)} \\\\")
        full.append(dict(regime=rg, base=b, lpips=r.lpips_mean, lo=r.lpips_mean_lo, hi=r.lpips_mean_hi, psnr=r.psnr_mean,
                         ssim=r.ssim_mean, reach005_fcd=t.n_reach_fcd, reach005_base=t.n_reach_base, runs=t.runs,
                         rtime005_diff_s=t.rtime_diff, rtime005_lo=t.rtime_lo, rtime005_hi=t.rtime_hi,
                         sustained005_fcd=t.sustained_fcd, sustained005_base=t.sustained_base,
                         d_raf_p95_ms=r.raf_p95_ms, d_raf_p95_lo=r.raf_p95_ms_lo, d_raf_p95_hi=r.raf_p95_ms_hi,
                         d_raf_p99_ms=r.raf_p99_ms, d_longtask_pts=100 * r.longtask_share, d_cpu_s=r.chrome_cpu_s,
                         d_mem_mb=r.chrome_mem_peak_mb, d_mem_lo=r.chrome_mem_peak_mb_lo, d_mem_hi=r.chrome_mem_peak_mb_hi,
                         d_gpu_util=r.gpu_util_p50))
(OUT / "tab_headed.tex").write_text(wrap(
    "@{}l r r r r r@{}",
    "Baseline & LPIPS gain & Reach F,B & Earlier, s & rAF95, ms & Mem., MB",
    hrows))
pd.DataFrame(full).round(4).to_csv(OUT / "tab_headed_full.csv", index=False)  # all columns, for the artifact
print((OUT / "tab_headed.tex").read_text())
print((OUT / "tab_primary.tex").read_text())
print((OUT / "tab_crossdevice.tex").read_text())
print(c.verdict.value_counts().to_dict(), "guard-drop equivalent:", int(c.drop_equiv.sum()))
