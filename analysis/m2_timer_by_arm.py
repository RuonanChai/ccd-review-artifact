"""Per-arm wall-clock (timer) capture analysis of the frozen M2 window intervention (read-only).
Rule A (archived): a wall_r1 retry replaces the first wall capture and carries its own during-wait flag.
Outputs: per arm x K, fraction of timer captures that fell in a readiness wait, mean timer and guarded LPIPS,
and paired-by-trajectory FCD minus arm contrasts under both capture paths (95% t intervals)."""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

der = Path(sys.argv[1]); out = Path(sys.argv[2])
runs = pd.read_csv(der / "runs.csv")
mech = pd.read_csv(der / "mechanism" / "run_mechanism.csv")
main_ids = set(mech.loc[mech.family == "main", "run_id"])
runs = runs[runs.run_id.isin(main_ids) & (runs.attempt_disposition == "VALID")]
c = pd.read_csv(der / "checkpoints.csv")
c = c[c.run_id.isin(runs.run_id)]
c["flag"] = c.during_original_checkpoint.notna()
o = c[c.path == "original"].set_index(["run_id", "k"]).lpips
w = c[c.path == "wall"].set_index(["run_id", "k"])
r1 = c[c.path == "wall_r1"].set_index(["run_id", "k"])
wl = w.lpips.copy(); wf = w.flag.copy()
wl.update(r1.lpips); wf.update(r1.flag)
d = pd.DataFrame({"wall": wl, "flag": wf.astype(bool), "guard": o}).dropna(subset=["wall", "guard"]).reset_index()
d = d.merge(runs[["run_id", "arm", "K", "trace"]], on="run_id")
rows = []
for (a, K), g in d.groupby(["arm", "K"]):
    rows.append(dict(arm=a, K=K, n_runs=g.run_id.nunique(), n_caps=len(g), frac_wait=g.flag.mean(),
                     wall_lpips=g.wall.mean(), guard_lpips=g.guard.mean(),
                     diff_wait=(g.wall - g.guard)[g.flag].mean(), diff_rest=(g.wall - g.guard)[~g.flag].mean()))
tab = pd.DataFrame(rows)
tab.to_csv(out / "m2_timer_by_arm.csv", index=False)
print(tab.round(4).to_string(index=False))
# paired contrasts per K on trajectories with both arms
per = d.groupby(["arm", "K", "trace"]).agg(wall=("wall", "mean"), guard=("guard", "mean"), frac=("flag", "mean")).reset_index()
res = []
for K in sorted(per.K.unique()):
    for b in ["A", "B", "C", "D"]:
        x = per[(per.K == K) & (per.arm == b)].set_index("trace")
        y = per[(per.K == K) & (per.arm == "FCD")].set_index("trace")
        t = x.index.intersection(y.index)
        for col in ["wall", "guard", "frac"]:
            diff = (x.loc[t, col] - y.loc[t, col]).values  # baseline minus FCD; positive favors FCD for LPIPS
            n = len(diff); m = diff.mean(); se = diff.std(ddof=1) / np.sqrt(n)
            h = stats.t.ppf(0.975, n - 1) * se
            p = stats.ttest_1samp(diff, 0).pvalue
            res.append(dict(K=K, base=b, metric=col, n=n, mean=m, lo=m - h, hi=m + h, p=p, pos=int((diff > 0).sum())))
rt = pd.DataFrame(res)
rt.to_csv(out / "m2_timer_fcd_contrasts.csv", index=False)
print(rt.round(4).to_string(index=False))
