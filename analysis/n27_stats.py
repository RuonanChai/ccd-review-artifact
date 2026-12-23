"""N1 / Garden preregistered statistics from the per-run analysis outputs (read-only on raw data).
Inputs: --analysis DIR (n27_driver output: end/, wall/, timelines/, mech/), --campaign DIR (raw runs, for
dispositions in pilot_attempts.jsonl). Only runs whose latest attempt disposition is VALID enter.
[artifact] Offline entry point: --runs-csv FILE (the distributed per-run table n27_runs.csv) skips the per-run extraction
from raw outputs and recomputes n27_contrasts.csv from that table with the unchanged contrast code below.
Outputs (CSV in --out):
  n27_runs.csv        one row per valid main run: scene, trace, arm, lpips (guarded or outdoor capture), lpips_wall
                      (bonsai/garden), R (first second with LPIPS <= 0.05, 20 if never), lpips_first5, psnr, n_capped
  n27_contrasts.csv   paired-by-trajectory contrasts (a minus b; positive = b better for LPIPS), mean, 95% t CI,
                      t-test p, Holm within (scene, family) for the preregistered family, TOST +/-0.005 class
"""
import argparse, json
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

ap = argparse.ArgumentParser()
ap.add_argument("--analysis")
ap.add_argument("--campaign")
ap.add_argument("--runs-csv", help="[artifact] start from an existing n27_runs.csv (no raw data needed)")
ap.add_argument("--out", required=True)
ap.add_argument("--family", default="n1", choices=["n1", "garden"])
a = ap.parse_args()
OUT = Path(a.out)
OUT.mkdir(parents=True, exist_ok=True)
if a.runs_csv is None and (a.analysis is None or a.campaign is None):
    ap.error("either --runs-csv or both --analysis and --campaign are required")

if a.runs_csv is not None:  # [artifact] offline path
    d = pd.read_csv(a.runs_csv)
    assert not d.duplicated(["scene", "arm", "trace"]).any(), "duplicate (scene, arm, trace) rows"
    print("runs per scene and arm:", d.groupby(["scene", "arm"]).size().to_dict())
else:
    AN, CA = Path(a.analysis), Path(a.campaign)
    # latest disposition per run id
    disp = {}
    for line in (CA / "pilot_attempts.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            x = json.loads(line)
            if x.get("run_id"):
                disp[x["run_id"]] = (x["disposition"], x["cell_id"])

    ARM = {"L": "L", "WSPT-tier": "LCD", "FCD": "CCD", "SIZE": "SIZE", "SIZE-L": "SIZEL", "FCD-frozen": "FROZEN",
           "FCD+H0.5": "BUDGET", "FCD+frozen": "FROZEN", "V*-A": "VA"}
    rows = []
    for f in sorted((AN / "end").glob("*.end.json")):
        e = json.loads(f.read_text(encoding="utf-8"))
        rid = e["run_id"]
        if "_REF_" in rid:
            continue
        if disp.get(rid, ("", ""))[0] != "VALID":
            print("SKIP not VALID:", rid, disp.get(rid)); continue  # [audit F11] every skipped run is logged
        cell = disp[rid][1].split("|")
        p = e.get("pixel") or {}
        if not p.get("primary_available"):
            print("SKIP primary endpoint unavailable:", rid); continue
        cps = sorted(p["checkpoints"], key=lambda c: int(c["label"].split("_t")[1]))
        lp = np.array([c["lpips"] for c in cps]); t = np.array([int(c["label"].split("_t")[1]) for c in cps])
        ps = np.array([c["psnr"] for c in cps])
        hit = t[lp <= 0.05]
        w = json.loads((AN / "wall" / f"{rid}.wall.json").read_text(encoding="utf-8")) if (AN / "wall" / f"{rid}.wall.json").exists() else {}
        rows.append(dict(scene=e["scene"], trace=cell[2], arm=ARM.get(e["arm"], e["arm"]), run_id=rid, lpips=float(lp.mean()),
                         lpips_first5=float(lp[t <= 5].mean()), R=float(hit[0]) if len(hit) else 20.0, reach=bool(len(hit)),
                         psnr=float(ps.mean()), n_capped=int((ps >= 60).sum()),
                         lpips_wall=w.get("lpips_wall_mean") if w.get("wall_available") else np.nan,
                         frac_wait=w.get("frac_during_wait") if w.get("wall_available") else np.nan,
                         n_not_drawable=w.get("n_not_drawable", np.nan) if w.get("wall_available") else np.nan))
    d = pd.DataFrame(rows)
    assert not d.duplicated(["scene", "arm", "trace"]).any(), "duplicate (scene, arm, trace) rows"  # [audit F11]
    cnt = d.groupby(["scene", "arm"]).size()
    print("runs per scene and arm:", cnt.to_dict())
    d.to_csv(OUT / "n27_runs.csv", index=False)
    # per-checkpoint LPIPS (long format) for the over-time figures
    cp_rows = []
    for f in sorted((AN / "end").glob("*.end.json")):
        e = json.loads(f.read_text(encoding="utf-8"))
        rid = e["run_id"]
        if "_REF_" in rid or disp.get(rid, ("", ""))[0] != "VALID" or not (e.get("pixel") or {}).get("primary_available"):
            continue
        for c in e["pixel"]["checkpoints"]:
            cp_rows.append(dict(scene=e["scene"], trace=disp[rid][1].split("|")[2], arm=ARM.get(e["arm"], e["arm"]), run_id=rid,
                                t=int(c["label"].split("_t")[1]), lpips=c["lpips"]))
    pd.DataFrame(cp_rows).to_csv(OUT / "n27_checkpoints.csv", index=False)
print(d.groupby(["scene", "arm"]).agg(n=("lpips", "size"), lpips=("lpips", "mean"), wall=("lpips_wall", "mean"), R=("R", "median"),
                                      first5=("lpips_first5", "mean"), frac_wait=("frac_wait", "mean")).round(4))

if a.family == "n1":
    PRE = [("V-cross", "SIZE", "CCD"), ("V-lock", "SIZEL", "LCD"), ("X-size", "SIZEL", "SIZE"), ("LIVE", "FROZEN", "CCD")]
    SEC = [("BUDGET", "CCD", "BUDGET"), ("CCD-vs-L", "L", "CCD"), ("CCD-vs-LCD", "LCD", "CCD"), ("SIZE-vs-L", "L", "SIZE"),
           ("SIZE-vs-LCD", "LCD", "SIZE"), ("X-view", "LCD", "CCD")]
else:
    PRE = [("CCD-vs-L", "L", "CCD"), ("CCD-vs-VA", "VA", "CCD"), ("CCD-vs-LCD", "LCD", "CCD"), ("V-cross", "SIZE", "CCD")]
    SEC = [("VA-vs-L", "L", "VA"), ("SIZE-vs-L", "L", "SIZE")]
res = []
for sc, g in d.groupby("scene"):
    for fam, items in (("pre", PRE), ("sec", SEC)):
        for name, x, y in items:
            for m in ("lpips", "lpips_wall", "R", "lpips_first5"):
                A = g[g.arm == x].set_index("trace")[m]; B = g[g.arm == y].set_index("trace")[m]
                k = A.dropna().index.intersection(B.dropna().index)
                if len(k) < 3:
                    continue
                diff = (A.loc[k] - B.loc[k]).values
                n = len(diff); mu = diff.mean(); se = diff.std(ddof=1) / np.sqrt(n); h = stats.t.ppf(0.975, n - 1) * se
                p = stats.ttest_1samp(diff, 0).pvalue if se > 0 else float("nan")  # [audit F11] no test without variance
                # TOST +/- 0.005 (LPIPS metrics only)
                # PREREG: "negligible" when the 95% CI lies inside +/-0.005 (equivalent to TOST at alpha = 0.025 per side)
                tost = np.nan
                if m.startswith("lpips") and se > 0:
                    tost = 1.0 if (mu - h <= -0.005 or mu + h >= 0.005) else 0.0  # 0 = negligible by the 95% CI rule
                res.append(dict(scene=sc, family=fam, contrast=name, a=x, b=y, metric=m, n=n, mean=mu, lo=mu - h, hi=mu + h, p=p,
                                ci_outside_margin=tost, pos=int((diff > 0).sum())))
r = pd.DataFrame(res)
# Holm within (scene, preregistered family) on the primary metric only
r["p_holm"] = np.nan
for (sc, fam), g in r[(r.family == "pre") & (r.metric == "lpips")].groupby(["scene", "family"]):
    order = g.sort_values("p").index.tolist(); m_ = len(order); run = 0.0
    for i, idx in enumerate(order):
        run = max(run, min(1.0, (m_ - i) * r.loc[idx, "p"]))
        r.loc[idx, "p_holm"] = run


def cls(row):
    if row.metric != "lpips" or row.family != "pre":
        return ""
    if row.p_holm < 0.05 and abs(row["mean"]) >= 0.005:
        return "EFFECT"
    if row.ci_outside_margin == 0.0:
        return "NEGLIGIBLE"
    return "UNRESOLVED"


r["decision"] = r.apply(cls, axis=1)
r.to_csv(OUT / "n27_contrasts.csv", index=False)
print(r[r.metric.isin(["lpips", "lpips_wall", "R"])].round(4).to_string(index=False))
