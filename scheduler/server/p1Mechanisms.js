/**
 * v2 P1 mechanisms for the bonsai server (v2_harness/the P1 log schema is the authority).
 * Pure functions, no I/O, so they are unit-tested offline (bonsaiV2.test.mjs, section G):
 *   - normalizePolicy        WTS-N / WTS-L / WTS-V (+ legacy aliases), null for anything else
 *   - oracleDeltaS           Delta = clamp(K x mean object bytes / goodput_est, 0.25, 3) s;
 *                            goodput_est = bytes of stream_written in the last 1 s; 0 -> Delta = 1.0
 *   - scoreWithMode          'first' | 'latest' | 'oracle'; oracle = max utility over the current pose
 *                            and every future pose with dt <= Delta (fallback scores never win)
 *   - rankChanges            pending objects whose queue position changed in a re-sort
 *   - createLiveSoRegistry   per-session handles of opened streams that have not reached stream_written
 *   - liveSoUpdate           B: new sendOrder per registered stream; the setter is called only when
 *                            the value changes; readback logged as so_update
 */
export const ORACLE_DT_SET = Object.freeze([0.25, 0.5, 1.0, 2.0, 3.0]);
export const ORACLE_DELTA_MIN_S = 0.25;
export const ORACLE_DELTA_MAX_S = 3.0;
export const ORACLE_DELTA_NO_GOODPUT_S = 1.0;
export const GOODPUT_WINDOW_MS = 1000;

const POLICY_ALIASES = { none: 'WTS-N', 'WTS-N': 'WTS-N', lod: 'WTS-L', 'WTS-L': 'WTS-L', utility: 'WTS-V', 'WTS-V': 'WTS-V' };
export function normalizePolicy(raw) {
  return POLICY_ALIASES[String(raw ?? '').trim()] || null;
}

/** Bytes of stream_written events in (now - 1 s, now]; writtenLog = [[t_ms, bytes], ...]. */
export function goodputBytesLastSecond(writtenLog, now) {
  let g = 0;
  for (const [t, b] of writtenLog || []) if (now - t <= GOODPUT_WINDOW_MS && t <= now) g += b;
  return g;
}

/**
 * [V2 E1] C1 in-flight byte budget (v2): max(BUDGET_MIN_BYTES, g x hS); g = max over the last three 1 s
 * windows of stream_written bytes; Infinity (K window only) when hS <= 0 or during the cold start (fewer than
 * 8 stream_written events or less than 1 s since the first). The pump admits while in-flight bytes < budget.
 */
export const BUDGET_MIN_BYTES = 262144;
export function byteBudget({ hS, writtenLog, now }) {
  const wl = writtenLog || [];
  if (!(hS > 0) || wl.length < 8 || now - wl[0][0] < 1000) return Infinity;
  let g = 0;
  for (let k = 0; k < 3; k++) {
    let s = 0;
    for (const [t, b] of wl) if (t > now - 1000 * (k + 1) && t <= now - 1000 * k) s += b;
    g = Math.max(g, s);
  }
  return Math.max(BUDGET_MIN_BYTES, g * hS);
}

/** Oracle horizon Delta in seconds (the P1 log schema, "oracle Delta rule"). */
export function oracleDeltaS({ windowK, meanBytes, writtenLog, now }) {
  const g = goodputBytesLastSecond(writtenLog, now); // bytes per second (1 s window)
  // [P1 M4] sensitivity: SCHED_ORACLE_DELTA_SCALE multiplies Delta (pre-registered 0.5 and 2; default 1)
  const scale = Number(process.env.SCHED_ORACLE_DELTA_SCALE || '1') || 1;
  if (!(g > 0) || !(meanBytes > 0)) return Math.min(ORACLE_DELTA_MAX_S, ORACLE_DELTA_NO_GOODPUT_S * scale);
  return Math.min(ORACLE_DELTA_MAX_S, Math.max(ORACLE_DELTA_MIN_S, scale * (windowK * meanBytes) / g));
}

/**
 * Score one tile for a pose. scoreFn(pose) -> { score, fallback_used, ... } scores the tile for a
 * { id, cameraPos, cameraForward } pose. Returns the result with score_mode, and for 'oracle'
 * oracle_delta_s and oracle_used_dt (0 = the current pose itself had the maximum).
 */
export function scoreWithMode(scoreFn, pose, mode, deltaS = null) {
  let best = { ...scoreFn(pose), score_mode: mode };
  if (mode !== 'oracle') return best;
  const d = +Number(deltaS).toFixed(3);
  best.oracle_delta_s = d;
  best.oracle_used_dt = 0;
  for (const f of Array.isArray(pose?.future) ? pose.future : []) {
    if (!(f && Number.isFinite(f.dt) && f.dt <= deltaS && Array.isArray(f.pos) && Array.isArray(f.fwd))) continue;
    const r = scoreFn({ id: pose.id, cameraPos: f.pos, cameraForward: f.fwd });
    if (!r.fallback_used && r.score > best.score) best = { ...r, score_mode: 'oracle', oracle_delta_s: d, oracle_used_dt: f.dt };
  }
  return best;
}

/** Number of items whose position differs between two orderings of the same objects. */
export function rankChanges(before, after) {
  const pos = new Map(before.map((it, i) => [it, i]));
  let n = 0;
  after.forEach((it, i) => { if (pos.get(it) !== i) n++; });
  return n;
}

/** Pairs (i, j) of entries whose sendOrder comparison sign changed. */
export function pairOrderChanges(oldSo, newSo) {
  let inv = 0;
  for (let i = 0; i < oldSo.length; i++) for (let j = i + 1; j < oldSo.length; j++) {
    if (Math.sign(oldSo[i] - oldSo[j]) !== Math.sign(newSo[i] - newSo[j])) inv++;
  }
  return inv;
}

/** Opened streams, keyed "hash:lod"; an entry leaves at stream_written (or on a stream error). */
export function createLiveSoRegistry() {
  const m = new Map();
  return {
    open(key, entry) { m.set(key, { ...entry, written: false }); },
    written(key) { const e = m.get(key); if (e) { e.written = true; m.delete(key); } },
    drop(key) { m.delete(key); },
    entries() { return [...m.values()]; },
    get size() { return m.size; },
  };
}

/**
 * B: for every registered, not-yet-written stream compute the sendOrder for the new scores
 * (nextSendOrder(entry) -> number); only when it differs from the current value call
 * apply(entry, value) -> readback string (the runtime setter + getter). Logs so_update per changed
 * stream and so_update_batch (pairwise order changes among the registered set) when n > 0.
 */
export function liveSoUpdate(registry, { nextSendOrder, apply, poseId, log }) {
  const entries = registry.entries().filter((e) => !e.written);
  if (!entries.length) return { updated: 0, registered: 0, pair_order_changes: 0 };
  const oldSo = entries.map((e) => e.so);
  let n = 0;
  for (const e of entries) {
    const next = nextSendOrder(e);
    if (next === e.so) continue;
    const before = e.so;
    let readback = null, error = null;
    try { readback = apply(e, next); e.so = next; } catch (x) { error = String(x?.message || x).slice(0, 120); }
    n++;
    // true = the update was applied while the stream had not reached stream_written
    log('so_update', { hash: e.hash, lod: e.lod, before, after: next, readback, error, pose_id: poseId,
      written_before_update: e.written === false });
  }
  const inv = n > 0 ? pairOrderChanges(oldSo, entries.map((e) => e.so)) : 0;
  if (n > 0) log('so_update_batch', { pose_id: poseId, updated: n, inflight_registered: entries.length, pair_order_changes: inv });
  return { updated: n, registered: entries.length, pair_order_changes: inv };
}
