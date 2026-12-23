"""revision 1.1 and 1.2 offline recomputation from the N1 per-run table (n27_runs.csv, guarded LPIPS run means).

Outputs (analysis/out/revision/):
  share_of_gain.csv   (L_LOD - L_W) / (L_LOD - L_CCD) per scene from N1 means (same experiment, same trajectories)
  decomposition.csv   per scene: paired means, 95% t CIs, wins, for
                        W - C   (weighted size minus live CCD; V-cross)
                        W - F   (weighted size minus frozen CCD: value of a view snapshot, anchor pose plus one onset re-rank)
                        F - C   (frozen minus live CCD: value of refreshing the view after onset; LIVE)
                      plus the identity check (W - F) + (F - C) == (W - C) per trajectory, and TOST at +-0.005
  decomposition_traj.csv  per trajectory values
Positive values mean the second policy has lower (better) LPIPS. All three arms ran in the same randomized blocks on
the same 12 trajectories per scene (N1), so the decomposition is exact per trajectory.
Status: exploratory (not a preregistered contrast), except W - C (V-cross) and F - C (LIVE), which were preregistered.
Usage: python rev_decomp.py [DATA_DIR] [OUT_DIR]"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats

D = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data" / "figure_inputs"
O = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "out" / "revision"
O.mkdir(parents=True, exist_ok=True)
r = pd.read_csv(D / "n27_runs.csv")
assert r.groupby(["scene", "trace", "arm"]).size().max() == 1, "one run per scene, trace, arm"
p = r.pivot_table(index=["scene", "trace"], columns="arm", values="lpips")


def summ(x, margin=0.005):
    x = np.asarray(x, float)
    n = len(x)
    m = x.mean()
    se = x.std(ddof=1) / np.sqrt(n)
    tq = stats.t.ppf(0.975, n - 1)
    lo, hi = m - tq * se, m + tq * se
    t_stat = m / se if se > 0 else np.nan
    p_two = 2 * stats.t.sf(abs(t_stat), n - 1) if se > 0 else np.nan
    # TOST at +-margin: both one-sided p < 0.05 <=> 90% CI inside (-margin, margin)
    p_tost = max(stats.t.sf((m + margin) / se, n - 1), stats.t.sf((margin - m) / se, n - 1)) if se > 0 else np.nan
    return {"n": n, "mean": m, "lo95": lo, "hi95": hi, "p_two_sided": p_two, "wins": int((x > 0).sum()),
            "p_tost_005": p_tost, "ci95_inside_margin": bool(lo > -margin and hi < margin)}


rows, traj, share = [], [], []
for sc, g in p.groupby(level=0):
    W, F, C, L = g["SIZE"], g["FROZEN"], g["CCD"], g["L"]
    wc, wf, fc = W - C, W - F, F - C
    assert np.allclose(wf + fc, wc), "identity"
    for name, x in (("W-C (view utility, live)", wc), ("W-F (view snapshot: anchor + onset re-rank)", wf),
                    ("F-C (refreshing after onset)", fc), ("L-C (CCD gain over LOD-first, N1)", L - C),
                    ("L-W (weighted size gain over LOD-first, N1)", L - W)):
        rows.append({"scene": sc, "contrast": name, **summ(x)})
    for (s_, t), a, b, c_ in zip(g.index, wc, wf, fc):
        traj.append({"scene": s_, "trace": t, "W_minus_C": a, "W_minus_F": b, "F_minus_C": c_})
    share.append({"scene": sc, "L_LOD": L.mean(), "L_W": W.mean(), "L_F": F.mean(), "L_C": C.mean(),
                  "share_W_of_CCD_gain": (L.mean() - W.mean()) / (L.mean() - C.mean()),
                  "share_F_of_CCD_gain": (L.mean() - F.mean()) / (L.mean() - C.mean()),
                  "share_view_snapshot_of_view_gain": wf.mean() / wc.mean()})
pd.DataFrame(rows).to_csv(O / "decomposition.csv", index=False)
pd.DataFrame(traj).to_csv(O / "decomposition_traj.csv", index=False)
pd.DataFrame(share).to_csv(O / "share_of_gain.csv", index=False)
pd.set_option("display.width", 220)
print(pd.DataFrame(rows).round(5).to_string(index=False))
print(pd.DataFrame(share).round(4).to_string(index=False))


# bootstrap 95% interval (10,000 resamples of trajectories) for the snapshot share (L_W - L_F) / (L_W - L_C), outdoors
rng = np.random.default_rng(20261223)
boot = []
for sc, g in p.groupby(level=0):
    W, F, C = g["SIZE"].values, g["FROZEN"].values, g["CCD"].values
    n = len(W); vals = []
    for _ in range(10000):
        i = rng.integers(0, n, n)
        den = (W[i] - C[i]).mean()
        vals.append((W[i] - F[i]).mean() / den if den != 0 else np.nan)
    vals = np.array(vals); vals = vals[np.isfinite(vals)]
    boot.append({"scene": sc, "share_point": (W - F).mean() / (W - C).mean(), "share_lo95": np.percentile(vals, 2.5), "share_hi95": np.percentile(vals, 97.5)})
pd.DataFrame(boot).to_csv(O / "snapshot_share_bootstrap.csv", index=False)
print(pd.DataFrame(boot).round(3).to_string(index=False))
