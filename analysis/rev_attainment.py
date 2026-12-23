"""revision item 4: first and sustained attainment of LPIPS <= 0.05 in the confirmatory F2 study, with censoring.
Per run (20 checkpoints at 1..20 s after motion onset):
  first      first checkpoint with LPIPS <= 0.05; censored (not attained) if none
  sustained  first checkpoint t such that LPIPS <= 0.05 at t and at every later checkpoint through 20 s;
             censored if the 20 s checkpoint is above 0.05 (the run was not at the level at the end)
Censored runs are never assigned 20 s as an attainment time. Reported per scene x arm: attainment rate, median and
mean of attained times. Paired per trajectory (block) against CCD (code FCD): baseline minus CCD in seconds over pairs
where both runs attained, with n, mean, 95% t interval and wins; plus counts of pairs in which only one run attained.
Exploratory. END_DIR may also be the distributed table f2_checkpoints.csv.
Usage: python rev_attainment.py END_DIR SEED_CSV OUT_DIR"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats


def load_checkpoints(src, seed):
    """Per run: (t, lpips, psnr) arrays. src is either the raw END directory of per-run *.end.json files or the
    distributed checkpoint table f2_checkpoints.csv (columns run_id, t, lpips, psnr)."""
    out = {}
    if str(src).endswith(".csv"):
        cpt = pd.read_csv(src)
        for rid, g in cpt.groupby("run_id"):
            g = g.sort_values("t")
            out[rid] = (g.t.to_numpy(int), g.lpips.to_numpy(float), g.psnr.to_numpy(float))
    else:
        for rid in seed.run_id:
            e = json.loads((Path(src) / f"{rid}.end.json").read_text(encoding="utf-8"))
            cps = sorted(e["pixel"]["checkpoints"], key=lambda c: int(c["label"].split("_t")[1]))
            out[rid] = (np.array([int(c["label"].split("_t")[1]) for c in cps]), np.array([c["lpips"] for c in cps]),
                        np.array([c["psnr"] for c in cps]))
    return out

END, SEED, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
seed = pd.read_csv(SEED)
seed = seed[seed.arm.isin(["FCD", "L", "VA", "WSPT"])]
rows = []
CP = load_checkpoints(END, seed)
for _, r in seed.iterrows():
    t, lp, _ = CP[r.run_id]
    assert len(t) == 20 and t[0] == 1 and t[-1] == 20, r.run_id
    ok = lp <= 0.05
    first = float(t[ok][0]) if ok.any() else np.nan
    sus = np.nan
    if ok[-1]:
        i = len(ok) - 1
        while i > 0 and ok[i - 1]:
            i -= 1
        sus = float(t[i])
    rows.append(dict(scene=r.scene, block=r.block, arm=r.arm, first=first, sustained=sus,
                     first_attained=not np.isnan(first), sustained_attained=not np.isnan(sus)))
d = pd.DataFrame(rows)
d.to_csv(OUT / "attainment_runs.csv", index=False)
summ = d.groupby(["scene", "arm"]).agg(n=("block", "size"), first_rate=("first_attained", "mean"), first_median=("first", "median"),
                                       first_mean=("first", "mean"), sust_rate=("sustained_attained", "mean"),
                                       sust_median=("sustained", "median"), sust_mean=("sustained", "mean")).reset_index()
summ.to_csv(OUT / "attainment_summary.csv", index=False)
res = []
for sc, g in d.groupby("scene"):
    f = g[g.arm == "FCD"].set_index("block")
    for b in ["L", "VA", "WSPT"]:
        x = g[g.arm == b].set_index("block"); k = x.index.intersection(f.index)
        for m in ("first", "sustained"):
            both = [i for i in k if not np.isnan(x.loc[i, m]) and not np.isnan(f.loc[i, m])]
            only_ccd = sum(1 for i in k if np.isnan(x.loc[i, m]) and not np.isnan(f.loc[i, m]))
            only_base = sum(1 for i in k if not np.isnan(x.loc[i, m]) and np.isnan(f.loc[i, m]))
            diff = np.array([x.loc[i, m] - f.loc[i, m] for i in both])
            n = len(diff)
            if n >= 2:
                mu = diff.mean(); h = stats.t.ppf(0.975, n - 1) * diff.std(ddof=1) / np.sqrt(n)
            else:
                mu, h = (diff.mean() if n else np.nan), np.nan
            res.append(dict(scene=sc, base=b, metric=m, n_both=n, mean_earlier_s=mu, lo95=mu - h, hi95=mu + h,
                            wins=int((diff > 0).sum()), ties=int((diff == 0).sum()), only_ccd_attained=only_ccd, only_base_attained=only_base))
r = pd.DataFrame(res)
r.to_csv(OUT / "attainment_contrasts.csv", index=False)
pd.set_option("display.width", 220)
print(summ.round(2).to_string(index=False)); print(r.round(3).to_string(index=False))
