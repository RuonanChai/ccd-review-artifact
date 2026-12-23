"""Kendall tau between the issue orders of two N1 policies on the same trajectory (read-only on raw runs).
Pairs: Outdoor CCD vs SIZE (how much the view term reorders the size order), Outdoor CCD vs FROZEN, Bonsai BUDGET vs CCD
and Bonsai FROZEN vs CCD (how far a live or budgeted order departs from the order fixed at onset).
Usage: python n27_order_concordance.py CAMPAIGN_DIR OUT_CSV"""
import csv, json, sys
from pathlib import Path
from scipy.stats import kendalltau

camp, out = Path(sys.argv[1]), Path(sys.argv[2])
disp = {}
for line in (camp / "pilot_attempts.jsonl").read_text(encoding="utf-8").splitlines():
    if line.strip():
        x = json.loads(line)
        if x.get("run_id"):
            disp[x["run_id"]] = (x["disposition"], x["cell_id"])
orders = {}
for d in camp.iterdir():
    if not d.is_dir() or disp.get(d.name, ("",))[0] != "VALID" or "_REF_" in d.name:
        continue
    cell = disp[d.name][1].split("|")
    scene, trace, arm = cell[1], cell[2], cell[6]
    opens = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if '"stream_open"' in l]
    opens = [o for o in opens if o.get("ev") == "stream_open"]
    orders[(scene, trace, arm)] = {(o["hash"], o["lod"]): o["issue_seq"] for o in opens}
PAIRS = [("outdoor", "FCD", "SIZE"), ("outdoor", "FCD", "FCDF"), ("bonsai", "FCDB", "FCD"), ("bonsai", "FCDF", "FCD")]
rows = []
for sc, a, b in PAIRS:
    for (s2, tr, arm), oa in sorted(orders.items()):
        if s2 != sc or arm != a or (sc, tr, b) not in orders:
            continue
        ob = orders[(sc, tr, b)]
        keys = sorted(set(oa) & set(ob))
        tau = kendalltau([oa[k] for k in keys], [ob[k] for k in keys]).statistic
        rows.append({"scene": sc, "trace": tr, "a": a, "b": b, "n": len(keys), "tau": round(float(tau), 4)})
with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["scene", "trace", "a", "b", "n", "tau"]); w.writeheader(); w.writerows(rows)
import statistics as st
for sc, a, b in PAIRS:
    t = [r["tau"] for r in rows if r["scene"] == sc and r["a"] == a and r["b"] == b]
    print(sc, a, "vs", b, "n", len(t), "min", min(t), "median", st.median(t), "max", max(t))
