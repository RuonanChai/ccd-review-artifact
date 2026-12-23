#!/usr/bin/env python3
"""One-command offline reproduction of the paper's numbers from the distributed processed data.

Usage:  python reproduce.py [--no-figures] [--no-node]

Steps (all offline; nothing outside this directory is read or written; outputs go to repro_output/ and paper/):
  1. scheduler unit tests with Node.js (ordering contract, utility scoring, CCD/size orders, frozen-at-onset pump)
  2. Table 3: the six preregistered CCD gains, recomputed per trajectory with the frozen F2 definitions
  3. Table 3 "Earlier, s" column: paired time-to-quality contrasts recomputed from the per-run table
  4. N1 ablation: every paired contrast of n27_contrasts.csv recomputed from the per-run table
  5. window figure: D(K) and D(48) - D(16) from the M2 run table
  6. M2 capture paths: guarded versus timer captures per arm and K
  7. trajectories: every synthetic camera trace regenerated from its seed and compared byte for byte
  8. figures and tables regenerated with the plotting scripts (skipped with --no-figures)
  9. sample splits and effective n
Each check compares against expected_values.json (paper values, rounded, with tolerances) and against the distributed
frozen outputs in data/ (tolerance 1e-9). Exit code 0 means every check passed.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "repro_output"
LOGS = OUT / "logs"
FI = ROOT / "data" / "figure_inputs"
PY = sys.executable
EXP = json.loads((ROOT / "expected_values.json").read_text(encoding="utf-8"))
RESULTS = []


def check(section, item, ok, detail=""):
    RESULTS.append({"section": section, "item": item, "status": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {section}: {item}" + (f"  ({detail})" if detail else ""))
    return ok


def run(name, cmd):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", MPLBACKEND="Agg", PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    p.stdout, p.stderr = p.stdout or "", p.stderr or ""
    (LOGS / f"{name}.txt").write_text(p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else ""), encoding="utf-8")
    return p


def same(a, b, tol=1e-9):
    if (a is None or (isinstance(a, float) and math.isnan(a))) and (b is None or (isinstance(b, float) and math.isnan(b))):
        return True
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return str(a) == str(b)


def frames_equal(new, old, keys, cols, tol=1e-9):
    """Row-by-row comparison of two tables on the given key and value columns."""
    n = new.set_index(keys).sort_index()
    o = old.set_index(keys).sort_index()
    if list(n.index) != list(o.index):
        return False, f"row keys differ ({len(n)} vs {len(o)})"
    worst = 0.0
    for c in cols:
        for x, y in zip(n[c], o[c]):
            if not same(x, y, tol):
                return False, f"column {c}: {x} vs {y}"
            if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not (math.isnan(x) or math.isnan(y)):
                worst = max(worst, abs(x - y))
    return True, f"{len(n)} rows, max abs diff {worst:.1e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--no-node", action="store_true")
    a = ap.parse_args()
    LOGS.mkdir(parents=True, exist_ok=True)

    # 1. scheduler unit tests -------------------------------------------------------------------------------------
    node = None if a.no_node else shutil.which("node")
    if node is None:
        print("[SKIP] node not found or --no-node: scheduler unit tests not run")
    for t in ["scheduler/shared/orderingContract.test.js", "scheduler/shared/utilityScoring.test.mjs",
              "scheduler/shared/f1Ordering.test.mjs", "scheduler/server/freezeOnset.test.mjs"]:
        if node:
            p = run(Path(t).stem, [node, t])
            last = (p.stdout.strip().splitlines() or [""])[-1]
            check("1 scheduler tests", t, p.returncode == 0, last)

    # 2. Table 3 ---------------------------------------------------------------------------------------------------
    p = run("table3", [PY, "analysis/f2_h1_from_trajectories.py", "--out", str(OUT / "table3_h1.csv")])
    check("2 Table 3", "script ran", p.returncode == 0, p.stderr.strip()[-200:])
    t3 = pd.read_csv(OUT / "table3_h1.csv")
    for e in EXP["table3"]:
        r = t3[(t3.scene == e["scene"]) & (t3.contrast == f"FCD - {e['base']}")].iloc[0]
        ok = all(abs(r[k] - e[k]) <= e["tol"] for k in ("mean", "lo95", "hi95")) and r["n"] == e["n"] and r["wins"] == e["wins"]
        check("2 Table 3", f"{e['scene']} CCD vs {e['label']}", ok,
              f"gain {r['mean']:.4f} [{r['lo95']:.4f}, {r['hi95']:.4f}], Holm p {r['p_holm']:.1e}, wins {r['wins']}/{r['n']}; "
              f"expected {e['mean']:.4f} [{e['lo95']:.4f}, {e['hi95']:.4f}]")
    f2 = pd.read_csv(FI / "f2_contrasts.csv")
    f2 = f2[f2.family == "H1"]
    ok, det = frames_equal(t3, f2, ["scene", "contrast"], ["n", "mean", "lo95", "hi95", "lo90", "hi90", "p_t", "p_holm", "decision"])
    check("2 Table 3", "all columns equal the frozen f2_contrasts.csv H1 rows", ok, det)

    # 3. time to quality -------------------------------------------------------------------------------------------
    p = run("ttq", [PY, "analysis/f2_time_to_quality.py", "--runs-csv", str(FI / "f2_time_to_quality_runs.csv"), str(OUT / "ttq")])
    check("3 time to quality", "script ran", p.returncode == 0, p.stderr.strip()[-200:])
    new = pd.read_csv(OUT / "ttq" / "f2_time_to_quality_contrasts.csv")
    old = pd.read_csv(FI / "f2_time_to_quality_contrasts.csv")
    ok, det = frames_equal(new, old, ["scene", "base", "metric"], ["n", "mean", "lo", "hi"])
    check("3 time to quality", "all paired contrasts equal the frozen f2_time_to_quality_contrasts.csv", ok, det)
    for e in EXP["table3_earlier_s"]:
        r = new[(new.scene == e["scene"]) & (new.base == e["base"]) & (new.metric == "R")].iloc[0]
        check("3 time to quality", f"{e['scene']} {e['base']} seconds earlier", abs(r["mean"] - e["mean"]) <= e["tol"],
              f"{r['mean']:.2f} s, expected {e['mean']:.1f}")

    # 4. N1 ablation -----------------------------------------------------------------------------------------------
    p = run("n1_stats", [PY, "analysis/n27_stats.py", "--runs-csv", str(FI / "n27_runs.csv"), "--out", str(OUT / "n1")])
    check("4 N1 ablation", "script ran", p.returncode == 0, p.stderr.strip()[-200:])
    new = pd.read_csv(OUT / "n1" / "n27_contrasts.csv")
    old = pd.read_csv(FI / "n27_contrasts.csv")
    ok, det = frames_equal(new, old, ["scene", "family", "contrast", "metric"],
                           ["a", "b", "n", "mean", "lo", "hi", "p", "ci_outside_margin", "pos", "p_holm", "decision"])
    check("4 N1 ablation", "all contrasts equal the frozen n27_contrasts.csv", ok, det)
    for e in EXP["ablation"]:
        r = new[(new.scene == e["scene"]) & (new.contrast == e["contrast"]) & (new.metric == e["metric"])].iloc[0]
        ok = all(abs(r[k] - e[k]) <= e["tol"] for k in ("mean", "lo", "hi")) and r["n"] == e["n"]
        check("4 N1 ablation", f"{e['scene']} {e['contrast']} {e['metric']}", ok,
              f"{r['mean']:.4f} [{r['lo']:.4f}, {r['hi']:.4f}] n={r['n']}")

    # 5. window figure ---------------------------------------------------------------------------------------------
    p = run("m2_window", [PY, "analysis/m2_window_contrasts.py", "--out", str(OUT / "m2_window.csv")])
    check("5 window figure", "script ran and P/I match trajectory_contrasts.csv", p.returncode == 0, (p.stdout.splitlines() or [""])[0])
    w = pd.read_csv(OUT / "m2_window.csv")
    for e in EXP["window"]:
        r = w[(w.contrast == e["contrast"]) & (w.K.astype(str) == str(e["K"]))].iloc[0]
        ok = all(abs(r[k] - e[k]) <= e["tol"] for k in ("mean", "lo95", "hi95")) and r["n"] == e["n"]
        check("5 window figure", f"{e['contrast']} K={e['K']}", ok,
              f"{r['mean']:.4f} [{r['lo95']:.4f}, {r['hi95']:.4f}] n={r['n']}")

    # 6. M2 capture paths ------------------------------------------------------------------------------------------
    (OUT / "m2_timer").mkdir(exist_ok=True)
    p = run("m2_timer", [PY, "analysis/m2_timer_by_arm.py", str(ROOT / "data" / "m2_derived"), str(OUT / "m2_timer")])
    check("6 M2 capture paths", "script ran", p.returncode == 0, p.stderr.strip()[-200:])
    for name, keys in (("m2_timer_by_arm.csv", ["arm", "K"]), ("m2_timer_fcd_contrasts.csv", ["K", "base", "metric"])):
        new = pd.read_csv(OUT / "m2_timer" / name)
        old = pd.read_csv(FI / name)
        ok, det = frames_equal(new, old, keys, [c for c in old.columns if c not in keys])
        check("6 M2 capture paths", f"{name} equals the frozen output", ok, det)

    # 7. trajectories ----------------------------------------------------------------------------------------------
    p = run("traces", [PY, "traces/verify_traces.py"])
    check("7 trajectories", "all 37 traces regenerate byte for byte", p.returncode == 0, p.stdout.strip().splitlines()[-1])

    # 8. figures and tables ----------------------------------------------------------------------------------------
    if not a.no_figures:
        p = run("figures", [PY, "plotting/regenerate_all.py"])
        figs = sorted(x.name for x in (ROOT / "paper" / "figures").glob("*.pdf")) if (ROOT / "paper" / "figures").exists() else []
        tabs = sorted(x.name for x in (ROOT / "paper" / "generated").glob("*.tex")) if (ROOT / "paper" / "generated").exists() else []
        check("8 figures/tables", "plotting scripts ran", p.returncode == 0, p.stderr.strip()[-300:])
        want = set(EXP["figures"]) | set(EXP["tables"])
        check("8 figures/tables", "expected outputs present", want <= set(figs) | set(tabs), f"{len(figs)} figures, {len(tabs)} tables")

    # 9. sample splits and effective n -------------------------------------------------------------------------------
    rows = []
    s = pd.read_csv(FI / "f2_per_seed_lpips.csv")
    for (sc, arm), g in s.groupby(["scene", "arm"]):
        rows.append(dict(study="F2 (Table 3)", scene=sc, cell=arm, runs=len(g), trajectories=g.block.nunique()))
    n = pd.read_csv(FI / "n27_runs.csv")
    for (sc, arm), g in n.groupby(["scene", "arm"]):
        rows.append(dict(study="N1 (ablation)", scene=sc, cell=arm, runs=len(g), trajectories=g.trace.nunique()))
    rm = pd.read_csv(ROOT / "data" / "m2_derived" / "mechanism" / "run_mechanism.csv")
    for (fam, K, arm), g in rm.groupby(["family", "K", "arm"]):
        rows.append(dict(study=f"M2 ({fam})", scene="bonsai", cell=f"K{K}-{arm}", runs=len(g), trajectories=g.trace.nunique()))
    sp = pd.DataFrame(rows)
    sp.to_csv(OUT / "sample_splits.csv", index=False)
    tc = pd.read_csv(ROOT / "data" / "m2_derived" / "mechanism" / "trajectory_contrasts.csv")
    eff = EXP["splits"]
    check("9 sample splits", "F2 runs and trajectories", len(s) == eff["f2_runs"] and s.groupby("scene").block.nunique().min() == 12,
          f"{len(s)} valid runs, 12 trajectories per scene")
    check("9 sample splits", "N1 runs", len(n) == eff["n1_runs"] and (n.groupby(["scene", "arm"]).size() == 12).all(),
          f"{len(n)} valid runs = 2 scenes x 7 arms x 12 trajectories")
    prim = tc.loc[tc.complete_8_K16_K48 == True, "trace"].nunique()  # noqa: E712
    check("9 sample splits", "M2 runs and primary trajectories",
          (rm.family == "main").sum() == eff["m2_main_runs"] and (rm.family == "canary").sum() == eff["m2_canary_runs"] and prim == eff["m2_primary"],
          f"{(rm.family == 'main').sum()} main + {(rm.family == 'canary').sum()} canary runs, {prim} primary trajectories")

    # 10. revision analyses ----------------------------------------------------------------------------------------
    R = OUT / "revision"
    R.mkdir(exist_ok=True)
    RD = ROOT / "data" / "revision"
    steps = [
        ("rev_decomp", [PY, "analysis/rev_decomp.py", str(FI), str(R)], ["decomposition.csv", "share_of_gain.csv", "snapshot_share_bootstrap.csv"]),
        ("rev_n1_contrasts", [PY, "analysis/rev_n1_contrasts_table.py", str(FI), str(R)], ["n1_eight_contrasts.csv"]),
        ("rev_window", [PY, "analysis/rev_window_interaction.py", str(ROOT / "data" / "m2_derived"), str(R)], ["window_interaction.csv"]),
        ("rev_psnr_reach", [PY, "analysis/rev_psnr_reach.py", str(RD / "f2_checkpoints.csv"), str(FI / "f2_per_seed_lpips.csv"), str(R)],
         ["f2_psnr_common_and_reach.csv"]),
        ("rev_attainment", [PY, "analysis/rev_attainment.py", str(RD / "f2_checkpoints.csv"), str(FI / "f2_per_seed_lpips.csv"), str(R)],
         ["attainment_summary.csv", "attainment_contrasts.csv"]),
        ("rev_wire", [PY, "analysis/rev_wire_inversion.py", str(RD / "wire_objects.csv"), str(ROOT / "data" / "m2_derived"), str(R)],
         ["wire_inversion_summary.csv", "wire_inversion_contrasts.csv"]),
    ]
    for name, cmd, files in steps:
        p = run(name, cmd)
        check("10 revision analyses", f"{name} ran", p.returncode == 0, p.stderr.strip()[-200:])
        for f in files:
            new = pd.read_csv(R / f)
            old = pd.read_csv(RD / "outputs" / f)
            ok = list(new.columns) == list(old.columns) and len(new) == len(old)
            if ok:
                for c in old.columns:
                    if pd.api.types.is_numeric_dtype(old[c]) and pd.api.types.is_numeric_dtype(new[c]):
                        a, b = new[c].to_numpy(float), old[c].to_numpy(float)
                        ok &= bool(np.all((np.isnan(a) & np.isnan(b)) | (np.abs(a - b) <= 1e-9 + 1e-9 * np.abs(b))))
                    else:
                        ok &= bool((new[c].astype(str) == old[c].astype(str)).all())
            check("10 revision analyses", f"{f} equals the frozen output", ok, f"{len(new)} rows")
    d = pd.read_csv(R / "decomposition.csv")
    r = d[(d.scene == "outdoor") & (d.contrast.str.startswith("W-F"))].iloc[0]
    check("10 revision analyses", "outdoor snapshot term 0.0117 [0.0088, 0.0145], 12/12",
          abs(r["mean"] - 0.0117) <= 5e-5 and abs(r["lo95"] - 0.0088) <= 5e-5 and abs(r["hi95"] - 0.0145) <= 5e-5 and r["wins"] == 12,
          f"{r['mean']:.4f} [{r['lo95']:.4f}, {r['hi95']:.4f}] wins {r['wins']}")

    n_fail = sum(r["status"] == "FAIL" for r in RESULTS)
    (OUT / "summary.json").write_text(json.dumps({"checks": RESULTS, "failed": n_fail}, indent=1), encoding="utf-8")
    print(f"\n{len(RESULTS) - n_fail} passed, {n_fail} failed; details in {OUT.name}/")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
