"""N27 descriptive mechanism endpoints per valid run (read-only on raw runs; logic follows the canary review scripts).
  queue_empty_s       last first-issue time relative to client motion onset (s): when the pending queue ran dry
  issued_after_frac   share of payload bytes whose first issue happened after motion onset
  rescore_motion      pump_rescore passes during motion, and those that changed at least one rank
  inflight_mb_med     median bytes awaiting local close() while objects were pending
  budget_bind_frac    byte-budget arm: share of pump_state samples with pending objects where the budget, not K, bound
  rx_span_s           first client byte to last client completion (from server/client logs via the stream timeline)
Usage: python n27_mech.py CAMPAIGN_DIR OUT_CSV
"""
import json, statistics as stt, sys
from pathlib import Path

camp, out = Path(sys.argv[1]), Path(sys.argv[2])
disp = {}
for line in (camp / "pilot_attempts.jsonl").read_text(encoding="utf-8").splitlines():
    if line.strip():
        x = json.loads(line)
        if x.get("run_id"):
            disp[x["run_id"]] = (x["disposition"], x["cell_id"])
rows = []
tl = []
for d in sorted(p for p in camp.iterdir() if p.is_dir()):
    if disp.get(d.name, ("",))[0] != "VALID" or "_REF_" in d.name:
        continue
    meta = json.loads((d / "run_meta.json").read_text(encoding="utf-8"))
    ev = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    ss = next(e for e in ev if e["ev"] == "server_start")
    m = json.loads((d / "metrics_client.json").read_text(encoding="utf-8"))
    raw = m.get("v2_raw") or {}
    t_o = raw.get("time_origin"); mk = raw.get("marks") or {}
    ms = mk.get("motion_start", mk.get("phase2_start"))
    onset = (t_o + ms) if (t_o is not None and ms is not None) else None
    ca = meta.get("clock_alignment") or {}
    offs = [x.get("offset_ms_wsl_minus_win") for x in (ca.get("pre") or {}, ca.get("post") or {}) if x.get("ok")]
    if not offs:  # [audit F11] never assume a zero clock offset
        raise SystemExit(f"{d.name}: no WSL-Windows clock alignment")
    off = sum(offs) / len(offs)  # server epoch minus client epoch
    opens = [e for e in ev if e["ev"] == "stream_open"]
    tot = sum(o["bytes"] for o in opens) or 1
    t_iss = [(o["t_epoch_ms"] - (o["t_mono_ms"] - o["t_issue_ms"]) - off, o["bytes"]) for o in opens if o.get("t_issue_ms") is not None]
    r = {"run_id": d.name, "cell": disp[d.name][1], "scene": meta["args"]["scene"], "arm": meta["args"].get("arm")}
    if onset is not None and t_iss:
        r["queue_empty_s"] = round((max(t for t, _ in t_iss) - onset) / 1000, 3)
        r["issued_after_frac"] = round(sum(b for t, b in t_iss if t >= onset) / tot, 4)
    rs = [e for e in ev if e["ev"] == "pump_rescore"]
    if onset is not None:
        mot = [e for e in rs if e["t_epoch_ms"] - off >= onset]
        r["rescore_motion"] = len(mot)
        r["rescore_motion_changed"] = sum(1 for e in mot if (e.get("rank_changes") or 0) > 0)
    ps = [e for e in ev if e["ev"] == "pump_state"]
    act = [e for e in ps if e["queue"] > 0]
    if act:
        r["inflight_mb_med"] = round(stt.median(e["inflight_bytes"] for e in act) / 1e6, 3)
        if ss.get("window_h_s"):
            bnum = [e for e in act if e.get("budget_bytes") is not None]
            r["budget_bind_frac"] = round(sum(1 for e in bnum if e["inflight"] < ss["window_k"] and e["inflight_bytes"] >= e["budget_bytes"]) / max(1, len(act)), 3)
    wr = [e for e in ev if e["ev"] == "stream_written"]
    if onset is not None:  # per-object timeline relative to motion onset (s): first issue and local write completion
        wt = {(e["hash"], e["lod"]): e["t_epoch_ms"] - off for e in wr}
        for o in opens:
            if o.get("t_issue_ms") is None:
                continue
            ti = o["t_epoch_ms"] - (o["t_mono_ms"] - o["t_issue_ms"]) - off
            tl.append({"run_id": d.name, "scene": meta["args"]["scene"], "arm": meta["args"].get("arm"), "trace": meta["args"].get("trace"),
                       "lod": o["lod"], "bytes": o["bytes"], "t_issue_s": round((ti - onset) / 1000, 4),
                       "t_written_s": round((wt[(o["hash"], o["lod"])] - onset) / 1000, 4) if (o["hash"], o["lod"]) in wt else None})
    if wr and opens:
        r["write_span_s"] = round((max(e["t_mono_ms"] for e in wr) - min(e["t_mono_ms"] for e in opens)) / 1000, 3)
    rows.append(r)
import csv
keys = sorted({k for r in rows for k in r})
with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
print("rows", len(rows))
with open(str(out).replace(".csv", "_timeline.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["run_id", "scene", "arm", "trace", "lod", "bytes", "t_issue_s", "t_written_s"]); w.writeheader(); w.writerows(tl)
print("timeline rows", len(tl))
