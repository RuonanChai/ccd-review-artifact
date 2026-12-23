"""Time-to-quality and capped PSNR detail for the frozen F2 confirmatory campaign (read-only).
Per run: T = first checkpoint second with LPIPS <= 0.05 (R = min(T, 20 s), 20 s when never reached), mean LPIPS,
mean PSNR (60 dB cap), PSNR over checkpoints below the cap, the number of capped checkpoints.
Paired per trajectory against FCD; per scene mean, 95% t interval, reach counts.
Input: f2_analysis/end/*.end.json and the arm labels of f2_per_seed_lpips.csv (figure input).
Usage: python f2_time_to_quality.py END_DIR SEED_CSV OUT_DIR
       python f2_time_to_quality.py --runs-csv f2_time_to_quality_runs.csv OUT_DIR   ([artifact] offline: recompute the
       paired contrasts from the distributed per-run table; the per-run extraction needs the per-run endpoint files)"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

if sys.argv[1] == "--runs-csv":  # [artifact] offline path
    END = SEED = None; RUNS = Path(sys.argv[2]); OUT = Path(sys.argv[3])
else:
    END = Path(sys.argv[1]); SEED = Path(sys.argv[2]); OUT = Path(sys.argv[3]); RUNS = None
OUT.mkdir(parents=True, exist_ok=True)
seed = pd.read_csv(SEED) if SEED else pd.DataFrame(columns=["run_id"])
rows = []
for _, r in seed.iterrows():
    f = END / f"{r.run_id}.end.json"
    e = json.loads(f.read_text(encoding="utf-8"))
    cps = sorted(e["pixel"]["checkpoints"], key=lambda c: int(c["label"].split("_t")[1]))
    lp = np.array([c["lpips"] for c in cps]); ps = np.array([c["psnr"] for c in cps]); t = np.array([int(c["label"].split("_t")[1]) for c in cps])
    hit = t[lp <= 0.05]
    T = float(hit[0]) if len(hit) else np.nan
    rows.append(dict(scene=r.scene, block=r.block, arm=r.arm, run_id=r.run_id, lpips=lp.mean(), reach=len(hit) > 0, R=min(T, 20.0) if len(hit) else 20.0,
                     psnr=ps.mean(), n_capped=int((ps >= 60.0).sum()), psnr_uncapped=ps[ps < 60.0].mean() if (ps < 60).any() else np.nan,
                     lpips_first5=lp[t <= 5].mean(), current_ok_end=bool(lp[-1] <= 0.05)))
if RUNS is not None:
    d = pd.read_csv(RUNS)
else:
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "f2_time_to_quality_runs.csv", index=False)
res = []
for sc, g in d.groupby("scene"):
    f = g[g.arm == "FCD"].set_index("block")
    for b in ["L", "VA", "WSPT"]:
        x = g[g.arm == b].set_index("block")
        k = x.index.intersection(f.index)
        for m in ["R", "lpips", "psnr", "lpips_first5"]:
            diff = (x.loc[k, m] - f.loc[k, m]).values  # baseline minus FCD
            if m == "psnr":
                diff = -diff  # FCD minus baseline for PSNR
            n = len(diff); mu = diff.mean(); h = stats.t.ppf(0.975, n - 1) * diff.std(ddof=1) / np.sqrt(n)
            res.append(dict(scene=sc, base=b, metric=m, n=n, mean=mu, lo=mu - h, hi=mu + h))
        res.append(dict(scene=sc, base=b, metric="reach_base_fcd", n=len(k), mean=int(x.loc[k, "reach"].sum()), lo=int(f.loc[k, "reach"].sum()), hi=np.nan))
        res.append(dict(scene=sc, base=b, metric="capped_cps_base_fcd", n=len(k), mean=int(x.loc[k, "n_capped"].sum()), lo=int(f.loc[k, "n_capped"].sum()), hi=np.nan))
r = pd.DataFrame(res)
r.to_csv(OUT / "f2_time_to_quality_contrasts.csv", index=False)
print(r.round(3).to_string(index=False))
print(d.groupby(["scene", "arm"]).agg(R=("R", "median"), reach=("reach", "sum"), psnr=("psnr", "mean"), psnr_uncapped=("psnr_uncapped", "mean"), capped=("n_capped", "sum")).round(2))
