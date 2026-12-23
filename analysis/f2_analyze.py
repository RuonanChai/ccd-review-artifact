"""Frozen F2 analysis & terminal decision script (the F2 preregistration, sections 4-6).
Written, tested on synthetic scenarios, and hashed BEFORE any F2 data is collected.

Inputs:
  CAMPAIGN_DIR   path to v3_f2_final runs
  ANALYSIS_DIR   f2_go1_driver.py outputs (end/, mech/, dynamic/)
  BLANK_JSON     blank_frames.py v2 output
  MECH_JSONL     f2_mech.py output (per-checkpoint method-independent coverage, 3 goodputs, overhead)
  OUT_JSON       output path for f2_results.json

Statistical unit: independent paired block (scene, trace_id), where each trace_id is a unique seeded trajectory.
ZERO frame-level or object-level pseudo-replication.
Usage: python -I f2_analyze.py CAMPAIGN_DIR ANALYSIS_DIR BLANK_JSON MECH_JSONL OUT_JSON
"""
import json, math, statistics as stt, sys
from pathlib import Path
import numpy as np
from scipy import stats

# [artifact] disposition_of() comes from the experiment harness (not distributed); it is imported only when raw runs are
# analyzed, so tsumm() and holm_adjust() can be imported offline (analysis/f2_h1_from_trajectories.py).

SEED = 20261220
SESOI = 0.01
TOST_BOUND = 0.005
ALPHA = 0.05
N_BOOT = 10000
C2, BO = "outdoor", "bonsai"
SCENES = (C2, BO)
CORE_ARMS = ("L", "VA", "WSPT", "FRV", "FCDU", "FCD")
ALL_ARMS = CORE_ARMS + ("FCDPL",)


def trace_style(scene, trace):
    try:
        b = int(trace.rsplit("_b", 1)[1])
    except Exception:
        return "other"
    if scene == C2:
        return "random_walk" if b <= 4 else ("fast_turn" if b <= 8 else "abrupt_jump")
    if scene == BO:
        return "fast_turn" if b <= 6 else "orbit_walk"
    return "other"


def rj(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except Exception:
        return {}


def holm_adjust(pvals):
    """Holm-Bonferroni step-down adjusted p-values preserving input order."""
    m = len(pvals)
    idx = sorted(range(m), key=lambda i: (1.0 if pvals[i] is None or math.isnan(pvals[i]) else pvals[i]))
    adj = [None] * m
    prev = 0.0
    for rank, i in enumerate(idx):
        p = pvals[i]
        if p is None or math.isnan(p):
            adj[i] = None
            continue
        val = min(1.0, max(prev, (m - rank) * p))
        adj[i] = val
        prev = val
    return adj


def tsumm(vals, rng, tost_bound=TOST_BOUND):
    x = np.asarray([v for v in vals if v is not None and math.isfinite(v)], float)
    n = len(x)
    if n < 2:
        return {"n": n, "mean": float(x.mean()) if n else None}
    mu = float(x.mean())
    sd = float(x.std(ddof=1))
    se = sd / math.sqrt(n)
    q95 = float(stats.t.ppf(0.975, n - 1))
    q90 = float(stats.t.ppf(0.95, n - 1))
    q80 = float(stats.t.ppf(0.90, n - 1))
    ci95 = [mu - q95 * se, mu + q95 * se]
    ci90 = [mu - q90 * se, mu + q90 * se]
    ci80 = [mu - q80 * se, mu + q80 * se]
    if sd > 0:
        p_t = float(stats.ttest_1samp(x, 0.0).pvalue)
        t_lo = (mu - (-tost_bound)) / se
        t_hi = (tost_bound - mu) / se
        p_tost = float(max(stats.t.sf(t_lo, n - 1), stats.t.sf(t_hi, n - 1)))
    else:
        p_t = 0.0 if mu != 0.0 else 1.0
        p_tost = 0.0 if abs(mu) < tost_bound else 1.0
    bs = rng.choice(x, (N_BOOT, n), replace=True).mean(1)
    return {
        "n": n, "mean": mu, "sd": sd, "se": se,
        "t95": ci95, "t90": ci90, "t80": ci80,
        "p_t": p_t, "p_tost_005": p_tost,
        "tost_005_equiv": bool(-tost_bound < ci90[0] and ci90[1] < tost_bound),
        "boot95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
    }


def _extract_runs(camp: Path, A: Path, blank_p: Path, mech_p: Path):
    import os
    sys.path.insert(0, os.environ.get("HARNESS_ANALYSIS_DIR", ""))
    from common import disposition_of  # noqa: E402
    bad = {}
    if blank_p.exists():
        for r in json.loads(blank_p.read_text(encoding="utf-8")):
            if r.get("blank") or r.get("no_draw") or r.get("draw_guard_timeout") or r.get("splat_not_ready"):
                bad.setdefault(r["run_id"], set()).add(r["label"])
    # Also identify checkpoints with A2 guard wait > 0 for common-checkpoint sensitivity
    waited = {}
    if blank_p.exists():
        for r in json.loads(blank_p.read_text(encoding="utf-8")):
            if (r.get("draw_wait_ms") or 0) > 0:
                waited.setdefault(r["run_id"], set()).add(r["label"])

    mech_map = {}
    if mech_p.exists():
        for line in mech_p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                m = json.loads(line)
                mech_map[m["run_id"]] = m

    runs, excluded, problems = [], [], []
    invalid_by_arm = {}
    for rd in sorted(p for p in camp.iterdir() if p.is_dir() and (p / "run_meta.json").exists()):
        d = disposition_of(str(rd))
        cid = d.get("cell_id") or ""
        if not cid or cid.startswith("reference"):
            continue
        parts = cid.split("|")
        scene, trace, net, arm, rep = parts[1], parts[2], parts[3], parts[6], parts[7]
        if d.get("class") == "INVALID":
            invalid_by_arm[f"{scene}|{arm}"] = invalid_by_arm.get(f"{scene}|{arm}", 0) + 1
            continue
        if d.get("class") != "VALID":
            continue
        e = rj(A / "end" / f"{rd.name}.end.json")
        if not e or e.get("error"):
            problems.append({"run_id": rd.name, "arm": arm, "scene": scene, "problem": (e or {}).get("error") or "no_end_file"})
        cps = {c["label"]: c for c in ((e.get("pixel") or {}).get("checkpoints") or [])
               if str(c.get("label", "")).startswith("p2_") and c.get("lpips") is not None}
        bad_set = bad.get(rd.name, set())
        keep = {k: v for k, v in cps.items() if k not in bad_set}
        dyn = rj(A / "dynamic" / f"{rd.name}.dynamic.json")
        exc = dyn.get("excluding_captures") or {}
        inc = dyn.get("including_captures") or {}
        mm = rj(A / "mech" / f"{rd.name}.mech.json")
        mb = mech_map.get(rd.name) or {}
        cov = mb.get("cov_means") or {}
        qv = e.get("qvis") or {}
        aa = e.get("aat") or {}
        cp_cov = {c["label"]: c for c in (mb.get("checkpoints") or []) if c.get("label")}
        rec = {
            "run_id": rd.name, "family": parts[0], "scene": scene, "trace": trace,
            "style": trace_style(scene, trace), "net": net, "arm": arm, "rep": rep,
            "n_missing": 20 - len(keep),
            "keep_lpips": {k: v["lpips"] for k, v in keep.items()},
            "waited_cps": waited.get(rd.name, set()),
            "cp_cov": cp_cov,
            "lpips": stt.mean(v["lpips"] for v in keep.values()) if keep else None,
            "psnr": stt.mean(v["psnr"] for v in keep.values()) if keep else None,
            "ssim": stt.mean(v["ssim"] for v in keep.values()) if keep else None,
            "qvis_online": qv.get("online_motion"),
            "qvis_uniform": qv.get("uniform_motion"),
            "qvis_frustum": qv.get("frustum_motion"),
            "aat_s": aa.get("aat_s"),
            "aat_first_s": aa.get("aat_from_first_issue_s"),
            "goodput_completed_Bps": mb["goodput_completed_Bps"] if mb.get("goodput_completed_Bps") is not None else (mm.get("other") or {}).get("goodput_client_Bps"),
            "goodput_incl_inflight_Bps": mb.get("goodput_incl_inflight_Bps"),
            "goodput_netem_Bps": mb.get("goodput_netem_Bps"),
            "frame_p50_ms": (exc.get("frame_interval_ms") or {}).get("p50"),
            "frame_p95_ms": (exc.get("frame_interval_ms") or {}).get("p95"),
            "frame_p99_ms": (exc.get("frame_interval_ms") or {}).get("p99"),
            "frame_p95_incl_ms": (inc.get("frame_interval_ms") or {}).get("p95"),
            "skip_rate": exc.get("skip_rate"),
            "stall_method": (exc.get("stall_share") or {}).get("method"),
            "stall_total": (exc.get("stall_share") or {}).get("total"),
            "longtask_share": exc.get("longtask_share"),
            "tracking_ang_deg": (exc.get("tracking_ang_deg") or {}).get("time_mean"),
            "add_lag_p50_s": mb.get("add_lag_p50_s"),
            "sojourn_small_p50_s": mb.get("sojourn_small_p50_s"),
            "n_rescore": mb.get("n_rescore"),
            "server_rescore_p50_ms": mb.get("server_rescore_p50_ms"),
            "server_rescore_p95_ms": mb.get("server_rescore_p95_ms"),
            "server_rescore_max_ms": mb.get("server_rescore_max_ms"),
            "chrome_peak_commit_mb": mb.get("chrome_peak_commit_mb"),
            "chrome_peak_ws_mb": mb.get("chrome_peak_ws_mb"),
            "chrome_cpu_s": mb.get("chrome_cpu_s"),
            "gpu_peak_vram_mb": mb.get("gpu_peak_vram_mb"),
            "gpu_mean_util_pct": mb.get("gpu_mean_util_pct"),
            "js_heap_used_mb": mb.get("js_heap_used_mb"),
            "a_activated": ((mm.get("A") or {}).get("activated")),
            "mech_error": mb.get("error"),
        }
        for k, v in cov.items():
            rec[f"cov_{k}"] = v
        if rec["n_missing"] > 2:
            excluded.append({k: rec[k] for k in ("run_id", "scene", "trace", "arm", "n_missing")})
            continue
        runs.append(rec)
    return runs, excluded, problems, invalid_by_arm


def analyze_records(runs, excluded, problems, invalid_by_arm):
    rng = np.random.default_rng(SEED)

    def by_block(scene, arm, style=None):
        out = {}
        for r in runs:
            if r["scene"] == scene and r["arm"] == arm and (style is None or r["style"] == style):
                k = (r["scene"], r["trace"], r["net"])
                if k in out:
                    raise ValueError(f"Duplicate VALID run for block {k} arm {arm}: {out[k]['run_id']} vs {r['run_id']}")
                out[k] = r
        return out

    def paired_diff(scene, treat, base, field="lpips", sign=1, style=None):
        """sign=1: base - treat (improvement for LPIPS); sign=-1: treat - base (raw difference, e.g. coverage)."""
        T, B = by_block(scene, treat, style), by_block(scene, base, style)
        ks = sorted(set(T) & set(B))
        vals = [(B[k][field] - T[k][field]) * sign if (B[k].get(field) is not None and T[k].get(field) is not None) else None for k in ks]
        s = tsumm(vals, rng)
        s.update({"scene": scene, "contrast": f"{treat} - {base}", "field": field, "style": style or "all"})
        return s

    def common_cp_diff(scene, treat, base):
        T, B = by_block(scene, treat), by_block(scene, base)
        ks = sorted(set(T) & set(B))
        vals = []
        for k in ks:
            tr, br = T[k], B[k]
            common_labels = (set(tr["keep_lpips"]) & set(br["keep_lpips"])) - tr["waited_cps"] - br["waited_cps"]
            if len(common_labels) >= 5:
                vals.append(stt.mean(br["keep_lpips"][c] - tr["keep_lpips"][c] for c in common_labels))
        s = tsumm(vals, rng)
        s.update({"scene": scene, "contrast": f"{treat} - {base}", "field": "lpips_common_cp"})
        return s

    def classify_h1(c, p_holm):
        if c.get("n", 0) < 2 or p_holm is None or "t95" not in c:
            return "INCONCLUSIVE"
        mu = c["mean"]
        if p_holm < ALPHA and c["t95"][0] > 0:
            return "CONFIRMED_SUPERIOR_SESOI" if mu >= SESOI else "SUPERIOR_BELOW_SESOI"
        if p_holm < ALPHA and c["t95"][1] < 0:
            return "CONFIRMED_INFERIOR"
        if c.get("tost_005_equiv"):
            return "EQUIVALENT_005"
        return "INCONCLUSIVE"

    def eval_h1_family(cand):
        specs = [
            ("H1a", C2, cand, "L"), ("H1b", C2, cand, "VA"), ("H1c", C2, cand, "WSPT"),
            ("H1d", BO, cand, "L"), ("H1e", BO, cand, "VA"), ("H1f", BO, cand, "WSPT"),
        ]
        rows = []
        for hid, sc, tr, ba in specs:
            c = paired_diff(sc, tr, ba, "lpips", sign=1)
            c["id"] = hid
            c["common_cp"] = common_cp_diff(sc, tr, ba)
            styles = ("random_walk", "fast_turn", "abrupt_jump") if sc == C2 else ("fast_turn", "orbit_walk")
            c["by_style"] = {st: paired_diff(sc, tr, ba, "lpips", sign=1, style=st) for st in styles}
            rows.append(c)
        p_adj = holm_adjust([r.get("p_t") for r in rows])
        for r, pa in zip(rows, p_adj):
            r["p_holm"] = pa
            r["decision"] = classify_h1(r, pa)
            r["below_sesoi"] = bool(r["decision"] == "SUPERIOR_BELOW_SESOI")
        # Style harm warning: any style mean <= -0.005 vs L or VA
        style_warns = []
        for r in rows:
            if r["contrast"].endswith(" - L") or r["contrast"].endswith(" - VA"):
                for st, sr in r["by_style"].items():
                    if sr.get("mean") is not None and sr["mean"] <= -0.005:
                        style_warns.append({"scene": r["scene"], "contrast": r["contrast"], "style": st, "mean": sr["mean"]})
        by_id = {r["id"]: r for r in rows}
        # Strict H1 pass gate (the F2 preregistration section 6)
        beats_l_va_sesoi = all(by_id[k]["decision"] == "CONFIRMED_SUPERIOR_SESOI" for k in ("H1a", "H1b", "H1d", "H1e"))
        beats_wspt_c2 = by_id["H1c"]["decision"] in ("CONFIRMED_SUPERIOR_SESOI", "SUPERIOR_BELOW_SESOI")
        wspt_bo_ok = bool(by_id["H1f"].get("mean") is not None and by_id["H1f"]["mean"] > 0 and "t95" in by_id["H1f"] and by_id["H1f"]["t95"][0] > -0.005)
        passed = bool(beats_l_va_sesoi and beats_wspt_c2 and wspt_bo_ok and not style_warns)
        return {"candidate": cand, "rows": rows, "style_warnings": style_warns, "beats_l_va_sesoi": beats_l_va_sesoi,
                "beats_wspt_c2": beats_wspt_c2, "wspt_bo_ok": wspt_bo_ok, "pass": passed}

    h1_fcd = eval_h1_family("FCD")
    h1_fcdu = eval_h1_family("FCDU")

    # Single-factor attribution contrasts (secondary)
    attr = {}
    for sc in SCENES:
        attr[f"{sc}|frontier|FCDU-WSPT"] = paired_diff(sc, "FCDU", "WSPT", "lpips", sign=1)
        attr[f"{sc}|bytes|FCD-FRV"] = paired_diff(sc, "FCD", "FRV", "lpips", sign=1)
        attr[f"{sc}|lod_weight|FCD-FCDU"] = paired_diff(sc, "FCD", "FCDU", "lpips", sign=1)
        attr[f"{sc}|spatial|FCD-FCDPL"] = paired_diff(sc, "FCD", "FCDPL", "lpips", sign=1)
        attr[f"{sc}|wspt_repro|WSPT-VA"] = paired_diff(sc, "WSPT", "VA", "lpips", sign=1)
        attr[f"{sc}|wspt_repro|WSPT-L"] = paired_diff(sc, "WSPT", "L", "lpips", sign=1)
        attr[f"{sc}|anchor|VA-L"] = paired_diff(sc, "VA", "L", "lpips", sign=1)
        # Spatial placebo manipulation check (MAJOR-5: strictly paired on FCD & FCDPL block intersection, no falsy-zero)
        fcd_blks, pl_blks = by_block(sc, "FCD"), by_block(sc, "FCDPL")
        ks_pl = sorted(set(fcd_blks) & set(pl_blks))
        fcd_rs = [fcd_blks[k]["n_rescore"] for k in ks_pl if fcd_blks[k].get("n_rescore") is not None and pl_blks[k].get("n_rescore") is not None]
        pl_rs = [pl_blks[k]["n_rescore"] for k in ks_pl if fcd_blks[k].get("n_rescore") is not None and pl_blks[k].get("n_rescore") is not None]
        ratio = (stt.mean(pl_rs) / stt.mean(fcd_rs)) if (fcd_rs and pl_rs and stt.mean(fcd_rs) > 0) else None
        cov_pl = paired_diff(sc, "FCDPL", "FCD", "cov_frus_1.0_unw_dep_ren", sign=-1)
        attr[f"{sc}|spatial_manipulation"] = {
            "n_paired": len(fcd_rs),
            "rescore_ratio": ratio,
            "cov_FCDPL_minus_FCD": cov_pl,
            "pass": bool(ratio is not None and len(fcd_rs) == len(ks_pl) and len(ks_pl) >= 2 and abs(ratio - 1.0) <= 0.10 and (cov_pl.get("mean") is not None and cov_pl["mean"] < 0)),
        }

    # H3: LOD layer weight value (FCD - FCDU)
    h3_c2 = attr[f"{C2}|lod_weight|FCD-FCDU"]
    h3_bo = attr[f"{BO}|lod_weight|FCD-FCDU"]
    def _sig_pos_005(c): return bool(c.get("mean") is not None and "t95" in c and c["mean"] >= 0.005 and c["t95"][0] > 0)
    def _sig_neg_005(c): return bool(c.get("mean") is not None and "t95" in c and c["mean"] <= -0.005 and c["t95"][1] < 0)
    def _no_harm_005(c): return bool("t95" in c and c["t95"][0] > -0.005)
    if _sig_neg_005(h3_c2) or _sig_neg_005(h3_bo):
        h3_verdict = "W_L_HARMFUL"
    elif (_sig_pos_005(h3_c2) and _no_harm_005(h3_bo)) or (_sig_pos_005(h3_bo) and _no_harm_005(h3_c2)):
        h3_verdict = "W_L_VALUABLE"
    else:
        h3_verdict = "W_L_REDUNDANT"
    h3 = {"outdoor": h3_c2, "bonsai": h3_bo, "verdict": h3_verdict,
          "tost_both_equiv": bool(h3_c2.get("tost_005_equiv") and h3_bo.get("tost_005_equiv"))}

    # H2: Method-independent coverage & temporal precedence + multi-intervention concordance
    def eval_h2(cand):
        # H2a: Coverage gain vs VA and FRV in both scenes + consistent across 3 apertures
        h2a_details = {}
        h2a_ok = True
        for sc in SCENES:
            for base in ("VA", "FRV"):
                for ap in ("frus_1.0", "frus_1.2", "cone_0.5"):
                    k = f"{sc}|{cand}-{base}|{ap}"
                    d = paired_diff(sc, cand, base, f"cov_{ap}_unw_dep_ren", sign=-1)
                    h2a_details[k] = d
                    if ap == "frus_1.0":
                        if not (d.get("mean") is not None and "t95" in d and d["mean"] > 0 and d["t95"][0] > 0):
                            h2a_ok = False
                    else:
                        if not (d.get("mean") is not None and d["mean"] > 0):
                            h2a_ok = False

        # H2b: Per-block timestamp-keyed Spearman alignment, right-censored paired onset, and strict lag precedence (MAJOR-3)
        h2b_details = {}
        h2b_ok = True
        for sc in SCENES:
            for base in ("VA", "FRV"):
                T, B = by_block(sc, cand), by_block(sc, base)
                ks = sorted(set(T) & set(B))
                rhos, on_cov, on_lp, on_diff = [], [], [], []
                n_cov_reached = 0
                lag_corrs = {lag: [] for lag in (-2, -1, 0, 1, 2)}
                arr_lag_diff = []
                for k in ks:
                    tr, br = T[k], B[k]
                    dc_by_t, dl_by_t, da_by_t = {}, {}, {}
                    for t_idx in range(1, 21):
                        lab = f"p2_t{t_idx}"
                        if lab in tr["keep_lpips"] and lab in br["keep_lpips"] and lab in tr["cp_cov"] and lab in br["cp_cov"]:
                            ct = tr["cp_cov"][lab].get("frus_1.0_unw_dep_ren")
                            cb = br["cp_cov"][lab].get("frus_1.0_unw_dep_ren")
                            if ct is not None and cb is not None:
                                dc_by_t[t_idx] = ct - cb
                                dl_by_t[t_idx] = br["keep_lpips"][lab] - tr["keep_lpips"][lab]
                            at = tr["cp_cov"][lab].get("frus_1.0_unw_dep_arr")
                            ab = br["cp_cov"][lab].get("frus_1.0_unw_dep_arr")
                            if at is not None and ab is not None:
                                da_by_t[t_idx] = at - ab
                    ts_common = sorted(dc_by_t.keys())
                    dc_seq = [dc_by_t[t] for t in ts_common]
                    dl_seq = [dl_by_t[t] for t in ts_common]
                    if len(dc_seq) >= 6 and np.std(dc_seq) > 1e-12 and np.std(dl_seq) > 1e-12:
                        r_sp = float(stats.spearmanr(dc_seq, dl_seq).statistic)
                        if math.isfinite(r_sp):
                            rhos.append(r_sp)
                    # Right-censored onset checkpoints (21 = never reached in 1..20 s)
                    tc_on = next((t for t in ts_common if dc_by_t[t] > 0.02), 21)
                    tl_on = next((t for t in ts_common if dl_by_t[t] > 0.005), 21)
                    if tc_on <= 20:
                        n_cov_reached += 1
                    on_cov.append(tc_on)
                    on_lp.append(tl_on)
                    on_diff.append(tc_on - tl_on)
                    # Timestamp-keyed lagged Pearson correlations: lag > 0 => dc(t) vs dl(t + lag) (coverage leads LPIPS)
                    for lag in (-2, -1, 0, 1, 2):
                        pairs = [(dc_by_t[t], dl_by_t[t + lag]) for t in ts_common if (t + lag) in dl_by_t]
                        if len(pairs) >= 5:
                            a = [p[0] for p in pairs]; b_arr = [p[1] for p in pairs]
                            if np.std(a) > 1e-12 and np.std(b_arr) > 1e-12:
                                cc_val = float(np.corrcoef(a, b_arr)[0, 1])
                                if math.isfinite(cc_val):
                                    lag_corrs[lag].append(cc_val)
                    # Diagnostic arrival-stage lead vs reverse lag: r_arr(+1) - r_arr(-1)
                    p_pos = [(da_by_t[t], dl_by_t[t + 1]) for t in da_by_t if (t + 1) in dl_by_t]
                    p_neg = [(da_by_t[t], dl_by_t[t - 1]) for t in da_by_t if (t - 1) in dl_by_t]
                    if len(p_pos) >= 5 and len(p_neg) >= 5:
                        ap1, bp1 = [p[0] for p in p_pos], [p[1] for p in p_pos]
                        an1, bn1 = [p[0] for p in p_neg], [p[1] for p in p_neg]
                        if np.std(ap1) > 1e-12 and np.std(bp1) > 1e-12 and np.std(an1) > 1e-12 and np.std(bn1) > 1e-12:
                            rp = float(np.corrcoef(ap1, bp1)[0, 1]); rn = float(np.corrcoef(an1, bn1)[0, 1])
                            if math.isfinite(rp) and math.isfinite(rn):
                                arr_lag_diff.append(rp - rn)
                rho_s = tsumm(rhos, rng)
                n_blk = len(ks)
                med_on_c = float(stt.median(on_cov)) if on_cov else None
                med_on_l = float(stt.median(on_lp)) if on_lp else None
                med_on_d = float(stt.median(on_diff)) if on_diff else None
                onset_ok = bool(n_blk >= 2 and n_cov_reached >= math.ceil(n_blk / 2)
                                and med_on_c is not None and med_on_l is not None and med_on_c <= med_on_l
                                and med_on_d is not None and med_on_d <= 0.0)
                lag_means = {str(l): (float(np.mean(v)) if v else None) for l, v in lag_corrs.items()}
                lead_vals = [lag_means[str(l)] for l in (0, 1) if lag_means[str(l)] is not None]
                rev_vals = [lag_means[str(l)] for l in (-1, -2) if lag_means[str(l)] is not None]
                r_p1, r_m1 = lag_means.get("1"), lag_means.get("-1")
                lag_ok = bool(lead_vals and rev_vals and r_p1 is not None and r_m1 is not None
                              and max(lead_vals) >= max(rev_vals) - 1e-9 and r_p1 >= r_m1 - 1e-9)
                rho_ok = bool(rho_s.get("mean") is not None and "t95" in rho_s and rho_s["mean"] > 0 and rho_s["t95"][0] > 0)
                pair_ok = bool(rho_ok and onset_ok and lag_ok)
                if not pair_ok:
                    h2b_ok = False
                h2b_details[f"{sc}|{cand}-{base}"] = {
                    "spearman_rho_blocks": rho_s, "n_blocks": n_blk, "n_cov_reached": n_cov_reached,
                    "median_onset_cov_s": med_on_c, "median_onset_lpips_s": med_on_l, "median_onset_diff_s": med_on_d,
                    "onset_precedence_ok": onset_ok, "lag_corr_means": lag_means, "lag_precedence_ok": lag_ok,
                    "arr_lead_minus_rev_lag": tsumm(arr_lag_diff, rng), "rho_ok": rho_ok, "pass": pair_ok,
                }

        # H2c: Multi-intervention directional concordance across all 4 single-factor interventions x 2 scenes
        interventions = [("FCD", "FRV"), ("FCDU", "WSPT"), ("FCD", "FCDU"), ("FCD", "FCDPL")]
        h2c_rows = []
        contradictions = 0
        tested_sig = 0
        for sc in SCENES:
            for tr, ba in interventions:
                dl = paired_diff(sc, tr, ba, "lpips", sign=1)
                dc = paired_diff(sc, tr, ba, "cov_frus_1.0_unw_dep_ren", sign=-1)
                sig_lp = bool(dl.get("mean") is not None and "t95" in dl and abs(dl["mean"]) >= 0.005 and (dl["t95"][0] > 0 or dl["t95"][1] < 0))
                concordant = None
                if sig_lp:
                    tested_sig += 1
                    concordant = bool(dc.get("mean") is not None and (dl["mean"] * dc["mean"] > 0))
                    if not concordant:
                        contradictions += 1
                h2c_rows.append({"scene": sc, "contrast": f"{tr} - {ba}", "lpips_mean": dl.get("mean"), "lpips_t95": dl.get("t95"),
                                 "cov_mean": dc.get("mean"), "cov_t95": dc.get("t95"), "sig_lpips_005": sig_lp, "concordant": concordant})
        h2c_ok = bool(tested_sig >= 2 and contradictions == 0)
        return {"candidate": cand, "H2a_pass": h2a_ok, "H2b_pass": h2b_ok, "H2c_pass": h2c_ok,
                "pass": bool(h2a_ok and h2b_ok and h2c_ok),
                "H2a": h2a_details, "H2b": h2b_details, "H2c": {"tested_sig": tested_sig, "contradictions": contradictions, "rows": h2c_rows}}

    h2_fcd = eval_h2("FCD")
    h2_fcdu = eval_h2("FCDU")

    # H4: System cost, throughput, rendering, CPU/GPU/memory, reliability gates
    def arm_med(scene, arm, field):
        v = [r[field] for r in runs if r["scene"] == scene and r["arm"] == arm and r.get(field) is not None]
        return float(stt.median(v)) if v else None

    def eval_h4(cand):
        checks = {}
        warnings = []
        all_ok = True
        for sc in SCENES:
            sc_chk = {}
            # Throughput (primary: goodput_netem_Bps, fail-closed, no dead-code redundancy — MAJOR-1)
            gp_c = arm_med(sc, cand, "goodput_netem_Bps")
            gp_l = arm_med(sc, "L", "goodput_netem_Bps")
            gp_va = arm_med(sc, "VA", "goodput_netem_Bps")
            gp_ok = bool(gp_c is not None and gp_l is not None and gp_va is not None and gp_c >= 0.95 * gp_l and gp_c >= 0.95 * gp_va)
            gpi_c, gpi_va = arm_med(sc, cand, "goodput_incl_inflight_Bps"), arm_med(sc, "VA", "goodput_incl_inflight_Bps")
            if gpi_c is not None and gpi_va is not None and gpi_c < 0.90 * gpi_va:
                warnings.append({"scene": sc, "metric": "goodput_incl_inflight_Bps", "cand": gpi_c, "VA": gpi_va})
            sc_chk["throughput_netem"] = {"cand": gp_c, "L": gp_l, "VA": gp_va, "pass": gp_ok}

            # Render P95
            p95_c, p95_l, p95_va = arm_med(sc, cand, "frame_p95_ms"), arm_med(sc, "L", "frame_p95_ms"), arm_med(sc, "VA", "frame_p95_ms")
            ref_p95 = max(x for x in (p95_l, p95_va) if x is not None) if any(x is not None for x in (p95_l, p95_va)) else None
            p95_ok = bool(p95_c is not None and ref_p95 is not None and p95_c <= max(1.15 * ref_p95, ref_p95 + 10.0))
            sc_chk["frame_p95_ms"] = {"cand": p95_c, "ref": ref_p95, "pass": p95_ok}

            # Render P99
            p99_c, p99_l, p99_va = arm_med(sc, cand, "frame_p99_ms"), arm_med(sc, "L", "frame_p99_ms"), arm_med(sc, "VA", "frame_p99_ms")
            ref_p99 = max(x for x in (p99_l, p99_va) if x is not None) if any(x is not None for x in (p99_l, p99_va)) else None
            p99_ok = bool(p99_c is not None and ref_p99 is not None and p99_c <= max(1.25 * ref_p99, ref_p99 + 25.0))
            sc_chk["frame_p99_ms"] = {"cand": p99_c, "ref": ref_p99, "pass": p99_ok}

            # Method stalls (MAJOR-4: fail-closed when baselines missing)
            st_c, st_l, st_va = arm_med(sc, cand, "stall_method"), arm_med(sc, "L", "stall_method"), arm_med(sc, "VA", "stall_method")
            ref_st = max(x for x in (st_l, st_va) if x is not None) if any(x is not None for x in (st_l, st_va)) else None
            st_ok = bool(st_c is not None and ref_st is not None and st_c <= 0.05 and st_c <= ref_st + 0.02)
            sc_chk["stall_method"] = {"cand": st_c, "ref": ref_st, "pass": st_ok}

            # Longtask share
            lt_c, lt_l, lt_va = arm_med(sc, cand, "longtask_share"), arm_med(sc, "L", "longtask_share"), arm_med(sc, "VA", "longtask_share")
            ref_lt = max(x for x in (lt_l, lt_va) if x is not None) if any(x is not None for x in (lt_l, lt_va)) else None
            lt_ok = bool(lt_c is not None and ref_lt is not None and lt_c <= ref_lt + 0.05)
            sc_chk["longtask_share"] = {"cand": lt_c, "ref": ref_lt, "pass": lt_ok}

            # Add lag (MAJOR-4: fail-closed when baselines missing)
            al_c, al_l, al_va = arm_med(sc, cand, "add_lag_p50_s"), arm_med(sc, "L", "add_lag_p50_s"), arm_med(sc, "VA", "add_lag_p50_s")
            ref_al = max(x for x in (al_l, al_va) if x is not None) if any(x is not None for x in (al_l, al_va)) else None
            al_ok = bool(al_c is not None and ref_al is not None and al_c <= 1.0)
            if al_c is not None and ref_al is not None and al_c > ref_al + 0.25:
                warnings.append({"scene": sc, "metric": "add_lag_p50_s", "cand": al_c, "ref": ref_al})
            sc_chk["add_lag_p50_s"] = {"cand": al_c, "ref": ref_al, "pass": al_ok}

            # Scheduler CPU rescore P95
            rs_c = arm_med(sc, cand, "server_rescore_p95_ms")
            rs_ok = bool(rs_c is not None and rs_c <= 5.0)
            sc_chk["server_rescore_p95_ms"] = {"cand": rs_c, "limit": 5.0, "pass": rs_ok}

            # Chrome peak commit MB (MAJOR-4: strict fail-closed; must have valid n_chrome > 0 samples)
            cm_c, cm_l, cm_va = arm_med(sc, cand, "chrome_peak_commit_mb"), arm_med(sc, "L", "chrome_peak_commit_mb"), arm_med(sc, "VA", "chrome_peak_commit_mb")
            ref_cm = max(x for x in (cm_l, cm_va) if x is not None) if any(x is not None for x in (cm_l, cm_va)) else None
            cm_ok = bool(cm_c is not None and ref_cm is not None and cm_c > 0 and cm_c <= max(1.15 * ref_cm, ref_cm + 512.0))
            sc_chk["chrome_peak_commit_mb"] = {"cand": cm_c, "ref": ref_cm, "pass": cm_ok}

            # GPU peak VRAM MB
            gv_c, gv_l, gv_va = arm_med(sc, cand, "gpu_peak_vram_mb"), arm_med(sc, "L", "gpu_peak_vram_mb"), arm_med(sc, "VA", "gpu_peak_vram_mb")
            ref_gv = max(x for x in (gv_l, gv_va) if x is not None) if any(x is not None for x in (gv_l, gv_va)) else None
            gv_ok = True if (gv_c is None and ref_gv is None) else bool(gv_c is not None and ref_gv is not None and gv_c <= max(1.15 * ref_gv, ref_gv + 256.0))
            sc_chk["gpu_peak_vram_mb"] = {"cand": gv_c, "ref": ref_gv, "pass": gv_ok}

            # Reliability: 0 INVALID and unavailable <= max(L, VA) + 1
            n_inv = invalid_by_arm.get(f"{sc}|{cand}", 0)
            ex_c = sum(1 for x in excluded if x["scene"] == sc and x["arm"] == cand)
            ex_l = sum(1 for x in excluded if x["scene"] == sc and x["arm"] == "L")
            ex_va = sum(1 for x in excluded if x["scene"] == sc and x["arm"] == "VA")
            rel_ok = bool(n_inv == 0 and ex_c <= max(ex_l, ex_va) + 1)
            sc_chk["reliability"] = {"invalid": n_inv, "excluded_cand": ex_c, "excluded_ref_max": max(ex_l, ex_va), "pass": rel_ok}

            if not all(v["pass"] for v in sc_chk.values()):
                all_ok = False
            checks[sc] = sc_chk
        return {"candidate": cand, "pass": all_ok, "checks": checks, "warnings": warnings}

    h4_fcd = eval_h4("FCD")
    h4_fcdu = eval_h4("FCDU")

    # Terminal decision (the F2 preregistration section 6; MAJOR-2: strict H3-gated single primary candidate, zero cross-family fallback)
    fcd_all = bool(h1_fcd["pass"] and h2_fcd["pass"] and h4_fcd["pass"])
    fcdu_all = bool(h1_fcdu["pass"] and h2_fcdu["pass"] and h4_fcdu["pass"])
    if h3_verdict == "W_L_VALUABLE":
        primary_candidate = "FCD"
        terminal_status, selected = ("CONFIRMED_FINAL_MECHANISM", "FCD") if fcd_all else ("EMPIRICAL_PAPER_READY", None)
    else:  # W_L_REDUNDANT or W_L_HARMFUL -> parsimonious FCD-u/b is sole gated candidate
        primary_candidate = "FCD-u/b"
        terminal_status, selected = ("CONFIRMED_FINAL_MECHANISM", "FCD-u/b") if fcdu_all else ("EMPIRICAL_PAPER_READY", None)

    # Full per-arm summary table (median & IQR)
    summary_fields = (
        "lpips", "psnr", "ssim", "qvis_online", "qvis_uniform", "qvis_frustum", "aat_s", "aat_first_s",
        "cov_frus_1.0_unw_dep_ren", "cov_frus_1.0_unw_dep_arr", "cov_frus_1.0_unw_raw_ren", "cov_frus_1.0_w_dep_ren",
        "cov_frus_1.2_unw_dep_ren", "cov_cone_0.5_unw_dep_ren",
        "goodput_netem_Bps", "goodput_incl_inflight_Bps", "goodput_completed_Bps",
        "frame_p50_ms", "frame_p95_ms", "frame_p99_ms", "frame_p95_incl_ms", "skip_rate",
        "stall_method", "stall_total", "longtask_share", "tracking_ang_deg", "add_lag_p50_s",
        "sojourn_small_p50_s", "server_rescore_p50_ms", "server_rescore_p95_ms", "server_rescore_max_ms",
        "chrome_peak_commit_mb", "chrome_peak_ws_mb", "chrome_cpu_s", "gpu_peak_vram_mb", "gpu_mean_util_pct", "js_heap_used_mb",
    )
    arm_summary = {}
    for sc in SCENES:
        for arm in ALL_ARMS:
            sub = [r for r in runs if r["scene"] == sc and r["arm"] == arm]
            if not sub:
                continue
            row = {"n": len(sub)}
            for f in summary_fields:
                vs = [r[f] for r in sub if r.get(f) is not None]
                if vs:
                    arr = np.asarray(vs, float)
                    row[f] = {"median": float(np.median(arr)), "iqr": float(np.percentile(arr, 75) - np.percentile(arr, 25))}
                else:
                    row[f] = None
            arm_summary[f"{sc}|{arm}"] = row

    return {
        "terminal_status": terminal_status,
        "primary_candidate": primary_candidate,
        "selected_mechanism": selected,
        "H1_FCD": h1_fcd, "H1_FCDU": h1_fcdu,
        "H2_FCD": h2_fcd, "H2_FCDU": h2_fcdu,
        "H3_LOD_WEIGHT": h3,
        "H4_FCD": h4_fcd, "H4_FCDU": h4_fcdu,
        "attribution_contrasts": attr,
        "arm_summary": arm_summary,
        "n_runs_analyzed": len(runs),
        "excluded": excluded,
        "invalid_by_arm": invalid_by_arm,
        "analysis_problems": problems,
    }


def main():
    camp, A, blank_p, mech_p, out_p = map(Path, sys.argv[1:6])
    runs, excluded, problems, inv = _extract_runs(camp, A, blank_p, mech_p)
    res = analyze_records(runs, excluded, problems, inv)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
    print(json.dumps({
        "terminal_status": res["terminal_status"],
        "selected_mechanism": res["selected_mechanism"],
        "H1_FCD": res["H1_FCD"]["pass"], "H1_FCDU": res["H1_FCDU"]["pass"],
        "H2_FCD": res["H2_FCD"]["pass"], "H2_FCDU": res["H2_FCDU"]["pass"],
        "H3": res["H3_LOD_WEIGHT"]["verdict"],
        "H4_FCD": res["H4_FCD"]["pass"], "H4_FCDU": res["H4_FCDU"]["pass"],
        "n_runs": res["n_runs_analyzed"],
    }, default=float))


if __name__ == "__main__":
    main()
