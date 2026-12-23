"""revision evidence-audit item m7: Kendall tau between the issue orders of live CCD and weighted size (pose-blind) on
Bonsai, per N1 trajectory, read-only on the raw runs. Same rule as n27_order_concordance.py (issue_seq of every
stream_open, objects common to both runs), which covers the Outdoor pair; this adds the Bonsai pair and, for
completeness, repeats the Outdoor pair so that both scenes come from one script.
Also counts the objects still in occupied slots when the pending queue ran dry (revision red-team item E): objects
whose first issue precedes the last first issue and whose stream_written event (local close completed) is later.
Usage: python rev_concordance_extra.py CAMPAIGN_DIR OUT_DIR"""
import csv, json, sys, statistics as st
from pathlib import Path
from scipy.stats import kendalltau

camp, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
disp = {}
for line in (camp / "pilot_attempts.jsonl").read_text(encoding="utf-8").splitlines():
    if line.strip():
        x = json.loads(line)
        if x.get("run_id"):
            disp[x["run_id"]] = (x["disposition"], x["cell_id"])
orders, slots = {}, []
for d in sorted(camp.iterdir()):
    if not d.is_dir() or disp.get(d.name, ("",))[0] != "VALID" or "_REF_" in d.name:
        continue
    cell = disp[d.name][1].split("|")
    scene, trace, arm = cell[1], cell[2], cell[6]
    ev = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    opens = [e for e in ev if e.get("ev") == "stream_open"]
    orders[(scene, trace, arm)] = {(o["hash"], o["lod"]): o["issue_seq"] for o in opens}
    if arm == "FCD" and scene == "bonsai":
        # one clock only: server monotonic ms (issue: t_issue_ms; local write completion: stream_written.t_mono_ms)
        t_iss = {(o["hash"], o["lod"]): o["t_issue_ms"] for o in opens if o.get("t_issue_ms") is not None}
        tq = max(t_iss.values())
        wt = {(e["hash"], e["lod"]): e["t_mono_ms"] for e in ev if e.get("ev") == "stream_written"}
        busy = [k for k, t in t_iss.items() if t <= tq and wt.get(k, float("inf")) > tq]
        size = {(o["hash"], o["lod"]): o["bytes"] for o in opens}
        slots.append({"scene": scene, "trace": trace, "arm": arm, "objects_in_slots_at_queue_empty": len(busy),
                      "bytes_in_slots_at_queue_empty_mb": round(sum(size[k] for k in busy) / 1e6, 3)})
PAIRS = [("bonsai", "FCD", "SIZE"), ("outdoor", "FCD", "SIZE")]
rows = []
for sc, a, b in PAIRS:
    for (s2, tr, arm), oa in sorted(orders.items()):
        if s2 != sc or arm != a or (sc, tr, b) not in orders:
            continue
        ob = orders[(sc, tr, b)]
        keys = sorted(set(oa) & set(ob))
        tau = kendalltau([oa[k] for k in keys], [ob[k] for k in keys]).statistic
        rows.append({"scene": sc, "trace": tr, "a": a, "b": b, "n": len(keys), "tau": round(float(tau), 4)})
with open(out / "order_concordance_extra.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["scene", "trace", "a", "b", "n", "tau"]); w.writeheader(); w.writerows(rows)
with open(out / "slots_at_queue_empty.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(slots[0])); w.writeheader(); w.writerows(slots)
for sc, a, b in PAIRS:
    t = [r["tau"] for r in rows if r["scene"] == sc and r["a"] == a and r["b"] == b]
    print(sc, a, "vs", b, "n", len(t), "min", min(t), "median", st.median(t), "max", max(t))
# frozen vs live CCD on Bonsai: issue positions (1-based) at which the two issue sequences differ
diff_rows = []
for (s2, tr, arm), oa in sorted(orders.items()):
    if s2 != "bonsai" or arm != "FCD" or (s2, tr, "FCDF") not in orders:
        continue
    seq_live = [k for k, _ in sorted(oa.items(), key=lambda kv: kv[1])]
    seq_frz = [k for k, _ in sorted(orders[(s2, tr, "FCDF")].items(), key=lambda kv: kv[1])]
    pos = [i + 1 for i, (x, y) in enumerate(zip(seq_live, seq_frz)) if x != y]
    diff_rows.append({"scene": s2, "trace": tr, "n_objects": len(seq_live), "n_positions_differ": len(pos),
                      "positions": " ".join(map(str, pos))})
with open(out / "frozen_live_sequence_diff.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(diff_rows[0])); w.writeheader(); w.writerows(diff_rows)
print("frozen vs live (Bonsai):", [(r["trace"], r["n_positions_differ"], r["positions"]) for r in diff_rows if r["n_positions_differ"]],
      "identical on", sum(1 for r in diff_rows if not r["n_positions_differ"]), "of", len(diff_rows))
print("objects in slots at queue-empty (Bonsai CCD):", sorted(r["objects_in_slots_at_queue_empty"] for r in slots),
      "MB:", min(r["bytes_in_slots_at_queue_empty_mb"] for r in slots), "-", max(r["bytes_in_slots_at_queue_empty_mb"] for r in slots))
