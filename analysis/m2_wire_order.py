"""Wire-level (client receive) ordering evidence from the frozen M2 Chrome netlogs (read-only).
For every VALID main M2 run: map server unidirectional WebTransport streams to objects (same rule as the frozen
M2 extractor: stream ids 3 mod 4 on the QUIC session carrying most STREAM frames, aligned by the offset that makes
stream bytes minus object bytes a small positive header), then measure, from QUIC STREAM frames received by Chrome:
  inv_wire   fraction of concurrently received object pairs (overlapping wire intervals) in which the later-issued
             object received its last byte before the earlier-issued one;
  inv_local  the same pair rule on server local write completion (stream_written) for comparison;
  conc       mean number of distinct object streams that received bytes in each 10 ms bin with object bytes;
  serial     byte-weighted fraction of STREAM frames that continue the previous frame's stream.
Outputs per-run CSV and per arm x K summary."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

RAW = Path(sys.argv[1]); DER = Path(sys.argv[2]); OUT = Path(sys.argv[3])


def netlog(p):
    txt = p.read_text(encoding="utf-8", errors="replace")
    try:
        j = json.loads(txt)
    except Exception:
        j = json.loads(txt.rstrip().rstrip(",") + "]}")
    c = j["constants"]
    et = {v: k for k, v in c["logEventTypes"].items()}
    return float(c.get("timeTickOffset", 0)), [(et.get(e["type"], str(e["type"])), e) for e in j.get("events", [])]


def run_metrics(d):
    ev = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    opens = [e for e in ev if e.get("ev") == "stream_open"]
    written = {(e["hash"], e["lod"]): e.get("t_mono_ms") for e in ev if e.get("ev") == "stream_written"}
    off, evs = netlog(d / "chrome_netlog.json")
    fr = [e for n, e in evs if n == "QUIC_SESSION_STREAM_FRAME_RECEIVED"]
    per_src = {}
    for e in fr:
        per_src[e["source"]["id"]] = per_src.get(e["source"]["id"], 0) + 1
    wt = max(per_src, key=per_src.get)
    frames = [(float(e["time"]), e["params"]["stream_id"], e["params"]["offset"], e["params"]["length"]) for e in fr
              if e["source"]["id"] == wt and e["params"]["stream_id"] % 4 == 3]
    tot = {}
    for t, s, o, l in frames:
        tot[s] = max(tot.get(s, 0), o + l)
    sids = sorted(tot)
    best = (-1, 0)
    for k in range(6):
        m = sum(1 for i, o in enumerate(opens) if i + k < len(sids) and 0 < tot[sids[i + k]] - o["bytes"] < 400)
        if m > best[0]:
            best = (m, k)
    if best[0] != len(opens):
        return {"map_ok": False, "matched": best[0], "opens": len(opens)}
    sid2obj = {sids[i + best[1]]: o for i, o in enumerate(opens)}
    first, last = {}, {}
    for t, s, o, l in frames:
        if s in sid2obj and l > 0:
            first[s] = min(first.get(s, t), t); last[s] = max(last.get(s, t), t)
    objs = [(s, sid2obj[s]) for s in sid2obj if s in first and sid2obj[s].get("bytes", 0) > 0]
    objs.sort(key=lambda x: x[1]["issue_seq"])
    n_pair = inv = n_loc = inv_loc = 0
    same_pair = same_inv = 0
    for a in range(len(objs)):
        sa, oa = objs[a]
        for b in range(a + 1, len(objs)):
            sb, ob = objs[b]
            if first[sb] < last[sa] and first[sa] < last[sb]:  # overlapping wire intervals
                n_pair += 1
                if last[sb] < last[sa]:
                    inv += 1
                if oa["lod"] == ob["lod"]:
                    same_pair += 1; same_inv += last[sb] < last[sa]
                wa, wb = written.get((oa["hash"], oa["lod"])), written.get((ob["hash"], ob["lod"]))
                if wa is not None and wb is not None:
                    n_loc += 1; inv_loc += wb < wa
    fr_obj = sorted((t, s, l) for t, s, o, l in frames if s in sid2obj and l > 0)
    bins = {}
    for t, s, l in fr_obj:
        bins.setdefault(int(t // 10), set()).add(s)
    sw = sum(l for (t, s, l), (_, sp, _) in zip(fr_obj[1:], fr_obj[:-1]) if s == sp)
    return {"map_ok": True, "objects": len(objs), "pairs": n_pair, "inv_wire": inv / n_pair if n_pair else np.nan,
            "same_layer_pairs": same_pair, "inv_wire_same_layer": same_inv / same_pair if same_pair else np.nan,
            "inv_local": inv_loc / n_loc if n_loc else np.nan, "conc": np.mean([len(v) for v in bins.values()]),
            "serial": sw / max(1, sum(l for _, _, l in fr_obj[1:]))}


runs = pd.read_csv(DER / "runs.csv")
runs = runs[(runs.family == "main") & (runs.attempt_disposition == "VALID")]
rows = []
for _, r in runs.iterrows():
    d = RAW / r.run_id
    if not (d / "chrome_netlog.json").exists():
        rows.append({"run_id": r.run_id, "arm": r.arm, "K": r.K, "trace": r.trace, "netlog": False}); continue
    try:
        m = run_metrics(d)
    except Exception as e:
        m = {"error": repr(e)[:200]}
    rows.append({"run_id": r.run_id, "arm": r.arm, "K": r.K, "trace": r.trace, "netlog": True, **m})
    print(r.arm, r.K, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items()}, flush=True)
df = pd.DataFrame(rows)
df.to_csv(OUT / "m2_wire_order_runs.csv", index=False)
ok = df[df.get("map_ok", False) == True]
summ = ok.groupby(["arm", "K"]).agg(n=("run_id", "size"), inv_wire=("inv_wire", "median"), inv_wire_same=("inv_wire_same_layer", "median"),
                                    inv_local=("inv_local", "median"), conc=("conc", "median"), serial=("serial", "median")).reset_index()
summ.to_csv(OUT / "m2_wire_order_summary.csv", index=False)
print(summ.round(4).to_string(index=False))
print("netlog runs", int(df.netlog.sum()), "mapped", len(ok), "of", len(df))
