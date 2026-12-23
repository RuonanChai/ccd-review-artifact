"""revision 1.4: confirmatory (F2) PSNR with a common paired mask at the 60 dB cap, and time-to-fidelity definitions.
Per run (from f2_analysis/end/*.end.json, 20 checkpoints p2_t1..p2_t20, guarded capture on Bonsai, checkpoint-instant
capture on Outdoor):
  T_first      first checkpoint second with LPIPS <= 0.05; R = min(T_first, 20) and 20 when never reached
  T_sustained  first checkpoint second from which LPIPS stays <= 0.05 through t = 20 (20 when never)
Paired per trajectory (block) against CCD (code name FCD):
  psnr_common  mean over checkpoints where BOTH runs are below the 60 dB cap of (PSNR_CCD - PSNR_base)
  n_common     number of such checkpoints per pair (reported), and pairs with none are dropped
  earlier_first / earlier_sustained   base minus CCD (s)
Exploratory. END_DIR may also be the distributed table f2_checkpoints.csv.
Usage: python rev_psnr_reach.py END_DIR SEED_CSV OUT_DIR"""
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
cp = {}
rows = []
CP = load_checkpoints(END, seed)
if not str(END).endswith('.csv'):
    pd.DataFrame([dict(run_id=k, t=int(tt), lpips=l, psnr=q) for k, (T, L_, P_) in CP.items() for tt, l, q in zip(T, L_, P_)]).to_csv(OUT / 'f2_checkpoints.csv', index=False)
for _, r in seed.iterrows():
    t, lp, ps = CP[r.run_id]
    ok = lp <= 0.05
    tf = float(t[ok][0]) if ok.any() else 20.0
    ts = 20.0
    for i in range(len(t)):
        if ok[i:].all():
            ts = float(t[i]); break
    cp[(r.scene, r.block, r.arm)] = (t, lp, ps)
    rows.append(dict(scene=r.scene, block=r.block, arm=r.arm, n_cp=len(t), reached=bool(ok.any()), T_first=tf, T_sustained=ts,
                     n_capped=int((ps >= 60).sum())))
d = pd.DataFrame(rows)
d.to_csv(OUT / "f2_reach_runs.csv", index=False)


def ci(x):
    x = np.asarray(x, float); n = len(x); m = x.mean(); h = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
    return n, m, m - h, m + h


res = []
for sc, g in d.groupby("scene"):
    for b in ["L", "VA", "WSPT"]:
        pc, nc, ef, es = [], [], [], []
        for blk in sorted(set(g.block)):
            if (sc, blk, "FCD") not in cp or (sc, blk, b) not in cp:
                continue
            tf_, lf, pf = cp[(sc, blk, "FCD")]; tb, lb, pb = cp[(sc, blk, b)]
            assert (tf_ == tb).all()
            m = (pf < 60) & (pb < 60)
            nc.append(int(m.sum()))
            if m.any():
                pc.append(float((pf[m] - pb[m]).mean()))
            rf = d[(d.scene == sc) & (d.block == blk) & (d.arm == "FCD")].iloc[0]; rb = d[(d.scene == sc) & (d.block == blk) & (d.arm == b)].iloc[0]
            ef.append(rb.T_first - rf.T_first); es.append(rb.T_sustained - rf.T_sustained)
        for name, x in (("psnr_common_ccd_minus_base_db", pc), ("earlier_first_s", ef), ("earlier_sustained_s", es)):
            n, m, lo, hi = ci(x)
            res.append(dict(scene=sc, base=b, metric=name, n=n, mean=m, lo95=lo, hi95=hi, wins=int((np.asarray(x) > 0).sum())))
        res.append(dict(scene=sc, base=b, metric="common_uncapped_checkpoints_per_pair_median", n=len(nc), mean=float(np.median(nc)),
                        lo95=float(min(nc)), hi95=float(max(nc)), wins=np.nan))
r = pd.DataFrame(res)
r.to_csv(OUT / "f2_psnr_common_and_reach.csv", index=False)
pd.set_option("display.width", 200)
print(r.round(3).to_string(index=False))
print(d.groupby(["scene", "arm"]).agg(reached=("reached", "sum"), T_first_median=("T_first", "median"), T_first_mean=("T_first", "mean"),
                                       T_sust_median=("T_sustained", "median"), capped=("n_capped", "sum")).round(2).to_string())
