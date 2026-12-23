"""revision item 1: the eight preregistered N1 contrasts (4 per scene), recomputed from the per-run table
(n27_runs.csv, guarded LPIPS run means), with raw two-sided paired-t p, Holm-adjusted p within each scene family of 4,
TOST at +-0.005 (alpha 0.05, equivalently 90% CI inside the margin), the 95% CI, and the frozen the N1 preregistration decision rule:
  EFFECT      Holm p < 0.05 and |mean| >= 0.005
  NEGLIGIBLE  95% CI inside (-0.005, 0.005)
  UNRESOLVED  otherwise
Cross-checked against the frozen analysis output n27_contrasts.csv (column decision).
Contrast direction: positive = the second-named policy has lower (better) LPIPS.
  V-cross  SIZE  - CCD    view utility added across layers (weighted size -> CCD)
  V-lock   SIZEL - LCD    view utility added inside the lock (layer size-only -> layer cost-density)
  X-size   SIZEL - SIZE   lock released under the weighted size score
  LIVE     FROZEN - CCD   refreshing the view during motion (frozen CCD -> live CCD)
Usage: python rev_n1_contrasts_table.py [DATA_DIR] [OUT_DIR]"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

D = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data" / "figure_inputs"
O = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "out" / "revision"
O.mkdir(parents=True, exist_ok=True)
r = pd.read_csv(D / "n27_runs.csv")
p = r.pivot_table(index=["scene", "trace"], columns="arm", values="lpips")
frozen = pd.read_csv(D / "n27_contrasts.csv")
frozen = frozen[(frozen.metric == "lpips") & (frozen.family == "pre")]
CON = [("V-cross", "SIZE", "CCD"), ("V-lock", "SIZEL", "LCD"), ("X-size", "SIZEL", "SIZE"), ("LIVE", "FROZEN", "CCD")]
M = 0.005
rows = []
for sc, g in p.groupby(level=0):
    block = []
    for name, a, b in CON:
        x = (g[a] - g[b]).values
        n = len(x); m = x.mean(); se = x.std(ddof=1) / np.sqrt(n)
        t95 = stats.t.ppf(0.975, n - 1); t90 = stats.t.ppf(0.95, n - 1)
        p_raw = 2 * stats.t.sf(abs(m / se), n - 1)
        p_tost = max(stats.t.sf((m + M) / se, n - 1), stats.t.sf((M - m) / se, n - 1))
        block.append(dict(scene=sc, contrast=name, a=a, b=b, n=n, mean=m, lo95=m - t95 * se, hi95=m + t95 * se,
                          lo90=m - t90 * se, hi90=m + t90 * se, p_raw=p_raw, p_tost=p_tost, wins=int((x > 0).sum())))
    # Holm within the scene family of 4
    order = np.argsort([b_["p_raw"] for b_ in block])
    k = len(block); running = 0.0
    for rank, idx in enumerate(order):
        adj = min(1.0, (k - rank) * block[idx]["p_raw"])
        running = max(running, adj)
        block[idx]["p_holm"] = running
    for b_ in block:
        eff = b_["p_holm"] < 0.05 and abs(b_["mean"]) >= M
        neg = b_["lo95"] > -M and b_["hi95"] < M
        b_["significant_holm"] = b_["p_holm"] < 0.05
        b_["tost_equivalent_alpha05"] = b_["p_tost"] < 0.05
        b_["decision_frozen_rule"] = "EFFECT" if eff else ("NEGLIGIBLE" if neg else "UNRESOLVED")
        f = frozen[(frozen.scene == sc) & (frozen.contrast == b_["contrast"])]
        b_["decision_in_frozen_output"] = f.decision.iloc[0] if len(f) else None
        b_["p_holm_frozen_output"] = float(f.p_holm.iloc[0]) if len(f) else None
        b_["source"] = "data/figure_inputs/n27_runs.csv (N1 run means; raw N1 runs)"
        rows.append(b_)
t = pd.DataFrame(rows)
t.to_csv(O / "n1_eight_contrasts.csv", index=False)
pd.set_option("display.width", 260)
print(t[["scene", "contrast", "a", "b", "n", "mean", "lo95", "hi95", "p_raw", "p_holm", "p_holm_frozen_output", "p_tost",
         "wins", "significant_holm", "tost_equivalent_alpha05", "decision_frozen_rule", "decision_in_frozen_output"]].round(5).to_string(index=False))
assert (t.decision_frozen_rule == t.decision_in_frozen_output).all(), "decision mismatch"
