"""revision item 2: receiver-side completion-order inversion in the M2 window study (Bonsai, 10 Mb/s), read-only on
the frozen raw runs. Stream-to-object mapping is the frozen M2 rule used by m2_wire_order.py (server unidirectional
streams, id % 4 == 3, on the QUIC session with the most STREAM frames; stream ids in creation order aligned to the
server's stream_open log by the offset that makes stream bytes minus object bytes a small positive header).

Per object s (from Chrome's QUIC_SESSION_STREAM_FRAME_RECEIVED events):
  f(s)  first-byte time   = time of the first frame with length > 0
  c(s)  completion time   = earliest frame time at which the received byte ranges cover [0, end) of the stream,
                            end = max(offset + length); duplicate (retransmitted) and out-of-order frames are merged
                            as intervals, so a late duplicate never moves c(s)
  issue rank              = issue_seq of the first issue (server pump), from stream_open
  priority                = sendOrder_computed from stream_open (higher is served first)
Pairs: all unordered pairs of mapped objects with payload. A pair overlaps when f(a) < c(b) and f(b) < c(a).
Ties: c(a) == c(b) (same frame timestamp) are counted separately and excluded from the inversion denominators.
  inv_issue     share of overlapping, non-tied pairs in which the later-issued object completed first
  inv_priority  share of overlapping, non-tied pairs with different sendOrder in which the lower-priority object
                completed first (undefined for equal-priority runs)
Per run: also n_objects, n_pairs_overlap, overlap share of all pairs, ties, mapped share of opened streams.
Statistics: per-run values; paired differences between arms on the same trajectory and K (trajectory = unit), mean and
95% t interval; pairs are never treated as independent samples.
Sensitivity (fixed comparison set): for two runs on the same trajectory and K, the object pairs that overlap in BOTH
runs and are issued in the same relative order in both runs; inv_issue on that common set, paired over trajectories.
A vs B (tile issuance, equal vs banded) and C vs D (viewport issuance, equal vs banded) isolate priority with the same
issuance rule; A vs CCD and D vs CCD are reported for completeness.
Exploratory. Usage: python rev_wire_inversion.py M2_RAW_CAMPAIGN_DIR|wire_objects.csv M2_DERIVED_MAIN_DIR OUT_DIR
(the raw mode also writes wire_objects.csv: per object first-byte and completion times, issue_seq, sendOrder)"""
import json, sys, itertools
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats

RAW, DER, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)


def netlog_frames(p):
    txt = p.read_text(encoding="utf-8", errors="replace")
    try:
        j = json.loads(txt)
    except Exception:
        j = json.loads(txt.rstrip().rstrip(",") + "]}")
    et = {v: k for k, v in j["constants"]["logEventTypes"].items()}
    return [e for e in j.get("events", []) if et.get(e["type"]) == "QUIC_SESSION_STREAM_FRAME_RECEIVED"]


def completion(frames):
    """frames: list of (t, offset, length) sorted by t; returns (first_byte_t, completion_t, end)."""
    end = max(o + l for _, o, l in frames)
    ivs = []  # merged covered intervals
    first = None
    for t, o, l in frames:
        if l <= 0:
            continue
        if first is None:
            first = t
        ivs.append((o, o + l)); ivs.sort()
        merged = [list(ivs[0])]
        for a, b in ivs[1:]:
            if a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        ivs = [tuple(x) for x in merged]
        if len(ivs) == 1 and ivs[0][0] <= 0 and ivs[0][1] >= end:
            return first, t, end
    return first, None, end


def run_objects(d):
    ev = [json.loads(l) for l in (d / "server_run_log.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    opens = [e for e in ev if e.get("ev") == "stream_open"]
    fr = netlog_frames(d / "chrome_netlog.json")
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
        return None, {"map_ok": False, "matched": best[0], "opens": len(opens)}
    sid2obj = {sids[i + best[1]]: o for i, o in enumerate(opens)}
    byst = {}
    for t, s, o, l in frames:
        if s in sid2obj:
            byst.setdefault(s, []).append((t, o, l))
    objs = []
    for s, o in sid2obj.items():
        if s not in byst or o.get("bytes", 0) <= 0:
            continue
        fb, ct, end = completion(sorted(byst[s]))
        if fb is None or ct is None:
            continue
        objs.append(dict(key=(o["hash"], o["lod"]), issue=o["issue_seq"], so=float(o.get("sendOrder_computed") or 0), f=fb, c=ct))
    return objs, {"map_ok": True, "opens": len(opens), "mapped": len(objs)}


def pair_stats(objs, keep=None):
    n_all = n_ov = ties = inv_i = n_i = inv_p = n_p = 0
    for a, b in itertools.combinations(objs, 2):
        if keep is not None and frozenset((a["key"], b["key"])) not in keep:
            continue
        n_all += 1
        if not (a["f"] < b["c"] and b["f"] < a["c"]):
            continue
        n_ov += 1
        if a["c"] == b["c"]:
            ties += 1; continue
        early, late = (a, b) if a["issue"] < b["issue"] else (b, a)
        n_i += 1; inv_i += late["c"] < early["c"]
        if a["so"] != b["so"]:
            hi, lo = (a, b) if a["so"] > b["so"] else (b, a)
            n_p += 1; inv_p += lo["c"] < hi["c"]
    return dict(pairs_all=n_all, pairs_overlap=n_ov, overlap_share=n_ov / n_all if n_all else np.nan, ties=ties,
                pairs_issue=n_i, inv_issue=inv_i / n_i if n_i else np.nan,
                pairs_priority=n_p, inv_priority=inv_p / n_p if n_p else np.nan)


def overlap_pairs(objs):
    out = {}
    for a, b in itertools.combinations(objs, 2):
        if a["f"] < b["c"] and b["f"] < a["c"] and a["c"] != b["c"]:
            first = a["key"] if a["issue"] < b["issue"] else b["key"]
            out[frozenset((a["key"], b["key"]))] = first
    return out


runs = pd.read_csv(DER / "runs.csv")
runs = runs[(runs.family == "main") & (runs.attempt_disposition == "VALID")]
OBJ_CSV = str(RAW).endswith(".csv")  # distributed per-object table instead of raw netlogs
if OBJ_CSV:
    _ot = pd.read_csv(RAW)
    _by = {rid: g for rid, g in _ot.groupby("run_id")}
rows, cache, objrows = [], {}, []
for _, r in runs.iterrows():
    if OBJ_CSV:
        g = _by.get(r.run_id)
        if g is None:
            rows.append(dict(run_id=r.run_id, arm=r.arm, K=r.K, trace=r.trace, netlog=False)); continue
        objs = [dict(key=k, issue=int(i), so=float(s_), f=float(f_), c=float(c_)) for k, i, s_, f_, c_ in zip(g.key, g.issue_seq, g.send_order, g.first_byte_ms, g.complete_ms)]
        info = {"map_ok": True, "opens": int(g.opens.iloc[0]), "mapped": len(objs)}
    else:
        d = RAW / r.run_id
        if not (d / "chrome_netlog.json").exists():
            rows.append(dict(run_id=r.run_id, arm=r.arm, K=r.K, trace=r.trace, netlog=False)); continue
        objs, info = run_objects(d)
        if objs is not None:
            objrows += [dict(run_id=r.run_id, key=o["key"] if isinstance(o["key"], str) else f"{o['key'][0]}|L{o['key'][1]}", issue_seq=o["issue"], send_order=o["so"], first_byte_ms=o["f"], complete_ms=o["c"], opens=info["opens"]) for o in objs]
    row = dict(run_id=r.run_id, arm=r.arm, K=int(r.K), trace=r.trace, netlog=True, **info)
    if objs is not None:
        row.update(pair_stats(objs))
        cache[(r.trace, int(r.K), r.arm)] = objs
    rows.append(row)
    print(r.arm, r.K, r.trace, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items() if k in ("mapped", "pairs_overlap", "inv_issue", "inv_priority", "ties")}, flush=True)
df = pd.DataFrame(rows)
df.to_csv(OUT / "wire_inversion_runs.csv", index=False)
if objrows:
    pd.DataFrame(objrows).to_csv(OUT / "wire_objects.csv", index=False)
ok = df[df.get("map_ok", False) == True]
summ = ok.groupby(["arm", "K"]).agg(n_runs=("run_id", "size"), mapped_median=("mapped", "median"), opens_median=("opens", "median"),
                                     pairs_overlap_median=("pairs_overlap", "median"), overlap_share_median=("overlap_share", "median"),
                                     ties_median=("ties", "median"), inv_issue_mean=("inv_issue", "mean"), inv_issue_median=("inv_issue", "median"),
                                     inv_priority_mean=("inv_priority", "mean")).reset_index()
summ.to_csv(OUT / "wire_inversion_summary.csv", index=False)


def ci(x):
    x = np.asarray(x, float); n = len(x)
    if n < 2:
        return n, np.nan, np.nan, np.nan
    m = x.mean(); h = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
    return n, m, m - h, m + h


res = []
for K in (16, 32, 48):
    for x, y in (("A", "FCD"), ("D", "FCD"), ("A", "B"), ("C", "D"), ("A", "C")):
        a = ok[(ok.K == K) & (ok.arm == x)].set_index("trace"); b = ok[(ok.K == K) & (ok.arm == y)].set_index("trace")
        k = a.index.intersection(b.index)
        n, m, lo, hi = ci((a.loc[k, "inv_issue"] - b.loc[k, "inv_issue"]).values)
        res.append(dict(K=K, contrast=f"{x}-{y}", metric="inv_issue (all overlapping pairs)", n=n, mean=m, lo95=lo, hi95=hi))
        # common-pair sensitivity
        diffs, cover = [], []
        for t in k:
            oa, ob = cache.get((t, K, x)), cache.get((t, K, y))
            if oa is None or ob is None:
                continue
            pa, pb = overlap_pairs(oa), overlap_pairs(ob)
            common = {p for p in pa.keys() & pb.keys() if pa[p] == pb[p]}
            cover.append(len(common) / max(1, min(len(pa), len(pb))))
            if common:
                diffs.append(pair_stats(oa, common)["inv_issue"] - pair_stats(ob, common)["inv_issue"])
        n, m, lo, hi = ci(diffs)
        res.append(dict(K=K, contrast=f"{x}-{y}", metric="inv_issue (common pairs, same issue order)", n=n, mean=m, lo95=lo, hi95=hi,
                        common_share_median=float(np.median(cover)) if cover else np.nan))
out = pd.DataFrame(res)
out.to_csv(OUT / "wire_inversion_contrasts.csv", index=False)
pd.set_option("display.width", 220)
print(summ.round(3).to_string(index=False))
print(out.round(4).to_string(index=False))
