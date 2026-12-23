"""revision 1.2: per-run scheduling timeline of the N1 campaign (read-only on raw runs), all times in seconds relative to
client motion onset, server events mapped to the client clock with the logged WSL-Windows offset (as in n27_mech.py).

  t_first_pose_build   pump_build: first pose received, queue built and ranked at that (static) pose
  t_first_issue        first object issued (pump issue time)
  t_onset              0 by construction
  t_freeze             pump_freeze (frozen arm only): the single re-rank at the first pose differing from the anchor
  freeze_at            'onset' or 'post_build'
  pending_at_freeze    objects still in the pending queue when the frozen arm re-ranked
  t_first_rescore_motion          first pump_rescore after onset (live arms)
  pending_at_first_rescore_motion pending objects at the first pump_rescore after onset (live arms; frozen: its freeze)
  t_first_rank_change_motion      first pump_rescore after onset that changed at least one rank (live arms)
  pending_at_first_rank_change    pending objects at that moment
  issued_before_onset_frac        share of payload bytes first issued before onset
  t_queue_empty                   last first-issue (pending queue ran dry)
  n_slots_at_queue_empty          objects issued but not yet locally written (stream_written) at queue-empty,
                                  both on the server monotonic clock
  slots_bytes_at_queue_empty_mb   their total size (full object size, not remaining bytes)
  slots_bytes_after_onset_med_mb  median pump_state inflight_bytes (issued, push not yet settled = slot occupied) after onset
                                  while objects were in flight (n27_mech_extra definition; window ends at the last settle)
  slots_bytes_motion_med_mb       same, restricted to 0 <= t < 20 s (the motion interval)
  t_last_settle                   last pump_state sample with objects in flight (slot release of the last object)
Usage: python rev_timeline.py CAMPAIGN_DIR OUT_DIR"""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd

camp, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
disp = {}
for line in (camp / "pilot_attempts.jsonl").read_text(encoding="utf-8").splitlines():
    if line.strip():
        x = json.loads(line)
        if x.get("run_id"):
            disp[x["run_id"]] = x["disposition"]
rows = []
for d in sorted(p for p in camp.iterdir() if p.is_dir()):
    if disp.get(d.name) != "VALID" or "_REF_" in d.name:
        continue
    meta = json.loads((d / "run_meta.json").read_text(encoding="utf-8"))
    ev = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    raw = json.loads((d / "metrics_client.json").read_text(encoding="utf-8")).get("v2_raw") or {}
    mk = raw.get("marks") or {}
    onset = raw["time_origin"] + mk.get("motion_start", mk.get("phase2_start"))
    ca = meta["clock_alignment"]
    offs = [x["offset_ms_wsl_minus_win"] for x in (ca.get("pre") or {}, ca.get("post") or {}) if x.get("ok")]
    assert offs, d.name
    off = sum(offs) / len(offs)
    rel = lambda e: (e["t_epoch_ms"] - off - onset) / 1000.0
    a = meta["args"]
    r = {"run_id": d.name, "scene": a["scene"], "arm": a.get("arm"), "trace": a.get("trace")}
    b = [e for e in ev if e["ev"] == "pump_build"]
    r["t_first_pose_build"] = rel(b[0]) if b else None
    opens = [e for e in ev if e["ev"] == "stream_open" and e.get("t_issue_ms") is not None]
    t_iss = [((o["t_epoch_ms"] - (o["t_mono_ms"] - o["t_issue_ms"]) - off - onset) / 1000.0, o["bytes"]) for o in opens]
    tot = sum(bb for _, bb in t_iss) or 1
    r["t_first_issue"] = min(t for t, _ in t_iss)
    r["t_queue_empty"] = max(t for t, _ in t_iss)
    r["issued_before_onset_frac"] = sum(bb for t, bb in t_iss if t < 0) / tot
    fz = [e for e in ev if e["ev"] == "pump_freeze"]
    if fz:
        r["t_freeze"] = rel(fz[0]); r["freeze_at"] = fz[0].get("at"); r["pending_at_freeze"] = fz[0].get("pending")
        r["n_freeze_events"] = len(fz)
    rs = [e for e in ev if e["ev"] == "pump_rescore"]
    mot = [e for e in rs if rel(e) >= 0]
    if mot:
        r["t_first_rescore_motion"] = rel(mot[0])
        r["pending_at_first_rescore_motion"] = mot[0].get("pending")
        ch = [e for e in mot if (e.get("rank_changes") or 0) > 0]
        if ch:
            r["t_first_rank_change_motion"] = rel(ch[0]); r["pending_at_first_rank_change"] = ch[0].get("pending")
    r["n_rescore_before_onset"] = sum(1 for e in rs if rel(e) < 0)
    r["n_rank_change_before_onset"] = sum(1 for e in rs if rel(e) < 0 and (e.get("rank_changes") or 0) > 0)
    # objects in occupied slots when the queue ran dry, on the server monotonic clock only (issue: t_issue_ms;
    # local write completion: stream_written.t_mono_ms)
    wt = {(e["hash"], e["lod"]): e["t_mono_ms"] for e in ev if e["ev"] == "stream_written"}
    tq_m = max(o["t_issue_ms"] for o in opens)
    busy = [o for o in opens if o["t_issue_ms"] <= tq_m and wt.get((o["hash"], o["lod"]), float("inf")) > tq_m]
    r["n_slots_at_queue_empty"] = len(busy)
    r["slots_bytes_at_queue_empty_mb"] = sum(o["bytes"] for o in busy) / 1e6
    ps = [e for e in ev if e["ev"] == "pump_state"]
    after = [e["inflight_bytes"] for e in ps if rel(e) >= 0 and e["inflight"] > 0]
    motion = [e["inflight_bytes"] for e in ps if 0 <= rel(e) < 20 and e["inflight"] > 0]
    r["slots_bytes_after_onset_med_mb"] = float(np.median(after)) / 1e6 if after else None
    r["slots_bytes_motion_med_mb"] = float(np.median(motion)) / 1e6 if motion else None
    busy = [rel(e) for e in ps if e["inflight"] > 0]
    r["t_last_settle"] = max(busy) if busy else None
    rows.append(r)
df = pd.DataFrame(rows)
df.to_csv(out / "timeline_runs.csv", index=False)
cols = ["t_first_pose_build", "t_first_issue", "issued_before_onset_frac", "t_freeze", "pending_at_freeze",
        "t_first_rescore_motion", "pending_at_first_rescore_motion", "t_first_rank_change_motion", "pending_at_first_rank_change", "n_rank_change_before_onset",
        "t_queue_empty", "n_slots_at_queue_empty", "slots_bytes_at_queue_empty_mb", "slots_bytes_after_onset_med_mb", "slots_bytes_motion_med_mb", "t_last_settle"]
agg = df.groupby(["scene", "arm"])[[c for c in cols if c in df]].agg(["median", "min", "max"])
agg.to_csv(out / "timeline_summary.csv")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 60)
for c in [c for c in cols if c in df]:
    print(c); print(df.groupby(["scene", "arm"])[c].agg(["median", "min", "max"]).round(3).to_string()); print()
