"""revision 2: window study (M2, Bonsai, 10 Mb/s, guarded capture), recomputed from unrounded per-trajectory run means.
Y_ip: first index issuance (0 tile, 1 viewport), second priority (0 equal, 1 banded):
  Y00 = A (tile/equal = LOD-first order), Y01 = B (tile/banded), Y10 = C (viewport/equal), Y11 = D (viewport/banded =
  viewport-layer). CCD = FCD.
Per K on the primary trajectories (complete 8-cell set at K = 16 and 48), paired over trajectories with all four arms:
  D(K) = (Y11 - Y01) - (Y10 - Y00)               issuance x priority interaction contrast (exploratory)
  P(K) = ((Y01 - Y00) + (Y11 - Y10)) / 2         priority marginal (preregistered growth P(48) - P(16))
  I(K) = ((Y10 - Y00) + (Y11 - Y01)) / 2         issuance marginal (preregistered growth I(48) - I(16))
  shifts B-A, C-A, D-A (Fig. 4a) and CCD gains A-CCD, D-CCD (Fig. 4b), with n per cell
Also the same quantities on Y_wall (timer capture) for the record. Unadjusted 95% t intervals.
Usage: python rev_window_interaction.py [M2_DERIVED_DIR] [OUT_DIR]"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

DER = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data" / "m2_derived"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "out" / "revision"
OUT.mkdir(parents=True, exist_ok=True)
rm = pd.read_csv(DER / "mechanism" / "run_mechanism.csv")
rm = rm[rm.family == "main"]
tc = pd.read_csv(DER / "mechanism" / "trajectory_contrasts.csv")
prim = sorted(set(tc[tc.complete_8_K16_K48.astype(str) == "True"].trace))


def ci(x):
    x = np.asarray(x, float); n = len(x)
    if n < 2:
        return n, np.nan, np.nan, np.nan, np.nan
    m = x.mean(); se = x.std(ddof=1) / np.sqrt(n); h = stats.t.ppf(0.975, n - 1) * se
    p = 2 * stats.t.sf(abs(m / se), n - 1) if se > 0 else np.nan
    return n, m, m - h, m + h, p


rows = []
for metric in ["Y_original", "Y_wall"]:
    Y = {(r.trace, int(r.K), r.arm): r[metric] for _, r in rm.iterrows() if pd.notna(r[metric])}
    g = lambda t, K, a: Y.get((t, K, a))
    per = {}
    for K in (16, 32, 48):
        vals = {k: [] for k in ("B-A", "C-A", "D-A", "A-CCD", "D-CCD", "D(K)", "P(K)", "I(K)")}
        for t in prim:
            A, B, C, D, F = (g(t, K, a) for a in ("A", "B", "C", "D", "FCD"))
            for name, x, y in (("B-A", A, B), ("C-A", A, C), ("D-A", A, D), ("A-CCD", F, A), ("D-CCD", F, D)):
                if x is not None and y is not None:
                    vals[name].append(y - x)
            if None not in (A, B, C, D):
                vals["D(K)"].append((D - B) - (C - A)); vals["P(K)"].append(((B - A) + (D - C)) / 2); vals["I(K)"].append(((C - A) + (D - B)) / 2)
                per[(t, K)] = ((D - B) - (C - A), ((B - A) + (D - C)) / 2, ((C - A) + (D - B)) / 2)
        for name, x in vals.items():
            n, m, lo, hi, p = ci(x)
            rows.append(dict(metric=metric, K=K, contrast=name, n=n, mean=m, lo95=lo, hi95=hi, p_unadj=p, wins_pos=int((np.asarray(x) > 0).sum())))
    for i, name in enumerate(("D(48)-D(16)", "P(48)-P(16)", "I(48)-I(16)")):
        x = [per[(t, 48)][i] - per[(t, 16)][i] for t in prim if (t, 48) in per and (t, 16) in per]
        n, m, lo, hi, p = ci(x)
        rows.append(dict(metric=metric, K="48-16", contrast=name, n=n, mean=m, lo95=lo, hi95=hi, p_unadj=p, wins_pos=int((np.asarray(x) > 0).sum())))
r = pd.DataFrame(rows)
r.to_csv(OUT / "window_interaction.csv", index=False)
pd.set_option("display.width", 200)
print("primary trajectories:", len(prim))
print(r.round(5).to_string(index=False))
