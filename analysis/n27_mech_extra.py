"""N27 mechanism numbers quoted in the paper that are not per-run medians of n27_mech.csv (re-audit item 1).
  committed_at_queue_empty_mb   bytes issued but not yet locally written when the last object was first issued
  committed_motion_median_mb    median of pump_state inflight_bytes over samples after motion onset with objects in flight
  preload_s                     first issue to motion onset (effective preload)
  trace total turn and peak turn rate (deg, deg/s) from the trajectory files (sharp-turn classification)
Inputs: out/n1/n27_mech_timeline.csv, the raw campaign (pump_state, clock alignment), the trajectory JSON files.
Usage: python n27_mech_extra.py CAMPAIGN_DIR TRACE_DIR OUT_DIR"""
import json, math, sys
from pathlib import Path
import numpy as np
import pandas as pd

camp, tdir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
tl = pd.read_csv(out / "n27_mech_timeline.csv")
rows = []
for rid, g in tl.groupby("run_id"):
    tq = g.t_issue_s.max()
    committed = g[(g.t_issue_s <= tq) & (g.t_written_s > tq)].bytes.sum() / 1e6
    d = camp / rid
    meta = json.loads((d / "run_meta.json").read_text(encoding="utf-8"))
    m = json.loads((d / "metrics_client.json").read_text(encoding="utf-8"))
    raw = m.get("v2_raw") or {}
    onset = raw["time_origin"] + (raw.get("marks") or {})["motion_start"]
    ca = meta["clock_alignment"]
    off = np.mean([x["offset_ms_wsl_minus_win"] for x in (ca["pre"], ca["post"]) if x.get("ok")])
    ps = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if '"pump_state"' in l]
    mot = [e["inflight_bytes"] for e in ps if e.get("ev") == "pump_state" and e["t_epoch_ms"] - off >= onset and e["inflight"] > 0]
    rows.append({"run_id": rid, "scene": g.scene.iloc[0], "arm": g.arm.iloc[0], "trace": g.trace.iloc[0],
                 "committed_at_queue_empty_mb": round(committed, 3), "committed_motion_median_mb": round(float(np.median(mot)) / 1e6, 3) if mot else None,
                 "preload_s": round(-g.t_issue_s.min(), 3)})
r = pd.DataFrame(rows)
r.to_csv(out / "n27_mech_extra.csv", index=False)
print(r.groupby(["scene", "arm"])[["committed_at_queue_empty_mb", "committed_motion_median_mb", "preload_s"]].median().round(3).to_string())

# trajectory turn statistics (yaw of the forward vector between consecutive keyframes)
tr = []
for f in sorted(tdir.glob("trace_f2_od_b*.json")):
    j = json.loads(f.read_text(encoding="utf-8"))
    kf = j if isinstance(j, list) else (j.get("keyframes") or j.get("poses") or [])
    def fwd(k):
        v = k.get("forward") or k.get("cameraForward") or k.get("look") or k.get("dir")
        return v
    tot = peak = 0.0
    prev = None
    for k in kf:
        v, t = fwd(k), k.get("t") or k.get("time") or k.get("t_s")
        if v is None or t is None:
            continue
        if prev is not None:
            pv, pt = prev
            dot = sum(a * b for a, b in zip(v, pv)) / ((math.hypot(*v) or 1) * (math.hypot(*pv) or 1))
            ang = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
            tot += ang
            if t > pt:
                peak = max(peak, ang / (t - pt))
        prev = (v, t)
    tr.append({"trace": f.stem, "total_turn_deg": round(tot, 1), "peak_turn_rate_deg_s": round(peak, 1), "keyframes": len(kf)})
t = pd.DataFrame(tr)
t.to_csv(out / "n27_trace_turns.csv", index=False)
print(t.to_string(index=False))
