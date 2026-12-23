/**
 * v2 continuous admission pump for the bonsai server (SCHED_ADMISSION=pump).
 *
 * Port of outdoor pumpOnPose / pumpFill (the Outdoor server (not included))
 * with the scene-specific parts injected, so the queue logic can be tested offline:
 *   - first pose: the locked set is expanded into all objects, sorted with sortIssuanceOrder,
 *     every file is pre-read (page-cache parity with the legacy initial load), then issued;
 *   - at most windowK objects in flight, no batch barrier;
 *   - a quota failure (push sets item.__fail_reason = 'quota') puts the object back at the head of
 *     the queue; it is re-issued on the next release or after an exponential backoff
 *     (2 ms doubling to 50 ms, reset by the next successful push), never deferred to a later pose;
 *   - rescore = true: every new pose re-scores and re-sorts the pending queue;
 *   - sendOrder is computed by push() at issue time from the object's current score;
 *   - a rejected onPose / push / completion is logged as pump_exception, never thrown.
 * Events: pump_build, pump_rescore, pump_requeue, pump_drop, pump_exception (outdoor names).
 * [V2 P1] (v2_harness/the P1 log schema): pump_rescore carries rank_changes; optional pump_state
 * sampler (stateIntervalMs, from the first pump_build until queue and in-flight are both empty);
 * optional prepareRescore / onRescore hooks (oracle Delta per pose; live sendOrder update after every
 * re-score of a built session, also when the pending queue is already empty).
 * [V2 E1] optional budgetBytes(session) (C1 byte/time-bounded admission): besides windowK, admit while
 * in-flight bytes < budget (one object may overshoot); an empty window always admits one object; with a budget the
 * pump_state sampler also re-fills (the budget can grow without a release) and logs inflight_bytes/budget_bytes.
 */
import { rankChanges } from './p1Mechanisms.js';
export const REQUEUE_BACKOFF_MIN_MS = 2;
export const REQUEUE_BACKOFF_MAX_MS = 50;

/** Backoff before re-filling after the n-th consecutive quota failure (n >= 1). */
export function requeueBackoffMs(streak) {
  const n = Math.max(1, Math.floor(streak));
  return Math.min(REQUEUE_BACKOFF_MAX_MS, REQUEUE_BACKOFF_MIN_MS * 2 ** Math.min(n - 1, 16));
}

const errMsg = (e) => String(e?.message || e).slice(0, 200);

/**
 * @param {object} o
 * @param {number} o.windowK            max in-flight objects
 * @param {boolean} o.rescore           re-score pending objects on every new pose
 * @param {(pose, session) => object[]} o.buildItems  all objects of the locked set, scored for pose
 * @param {(items: object[]) => void} o.sortItems     in-place issuance sort (sortIssuanceOrder)
 * @param {(item: object, pose, ctx) => void} o.rescoreItem  update item score fields for pose
 * @param {(session, pose) => any} [o.prepareRescore] per-pose context passed to rescoreItem
 * @param {(session, pose, ctx) => void} [o.onRescore] called after every re-score pass (rescore = true)
 * @param {number} [o.stateIntervalMs]                 pump_state sampling period (0/absent = off)
 * @param {(session) => number} [o.budgetBytes]       [E1] in-flight byte budget (absent = K window only)
 * @param {(item: object) => number} [o.itemBytes]     object size for pump_state.queue_bytes
 * @param {(items: object[]) => Promise} o.preload    pre-read every object file
 * @param {(session, item) => Promise<boolean>} o.push  issue one object; sets item.__fail_reason='quota' on quota failure
 * @param {(session, item) => void} [o.onDelivered]
 * @param {(session, item, st) => void} [o.onIssue]     [M2 telemetry] after every shift (first attempt and re-issue); read-only
 * @param {(session, item, ok, st) => void} [o.onSettle] [M2 telemetry] after every push settles, before requeue/refill; read-only
 * @param {(ev: string, fields: object) => void} o.log
 * @param {() => number} [o.now]
 * @param {(fn, ms) => any} [o.setTimer]
 */
export function createAdmissionPump(o) {
  const { windowK, rescore, buildItems, sortItems, rescoreItem, preload, push, log } = o;
  const freezeAtOnset = o.freezeAtOnset || null; // [N27 B1] (pose, anchor) => boolean; one re-score at onset, then frozen
  const onDelivered = o.onDelivered || (() => {});
  const onIssue = o.onIssue || null;   // [M2] telemetry only: never changes the queue, the window or any item field used by sort/push
  const onSettle = o.onSettle || null; // [M2] telemetry only
  const now = o.now || (() => Date.now());
  const setTimer = o.setTimer || ((fn, ms) => setTimeout(fn, ms));
  const prepareRescore = o.prepareRescore || (() => null);
  const onRescore = o.onRescore || null;
  const stateIntervalMs = Number(o.stateIntervalMs) || 0;
  const itemBytes = o.itemBytes || ((it) => Number(it.bytes) || 0);
  const budgetBytes = o.budgetBytes || null;
  if (!Number.isInteger(windowK) || windowK < 1) throw new Error(`invalid window K: ${windowK}`);
  const sessions = new WeakMap();

  function scheduleRetry(session, st, ms) {
    if (st.retryTimer) return; // one pending refill per session; a release refills earlier anyway
    st.retryTimer = setTimer(() => { st.retryTimer = null; fill(session, st); }, ms);
  }

  function sampleState(session, st) {
    let qb = 0;
    for (const it of st.queue) qb += itemBytes(it);
    const f = { inflight: st.inflight, queue: st.queue.length, queue_bytes: qb };
    f.inflight_bytes = st.inflightBytes; // [E1] committed bytes (all arms)
    if (budgetBytes) { const b = budgetBytes(session); f.budget_bytes = Number.isFinite(b) ? Math.round(b) : null; }
    log('pump_state', f);
    if (st.queue.length === 0 && st.inflight === 0) return; // drained: stop sampling
    if (budgetBytes) fill(session, st); // [E1] the budget can grow without a release
    setTimer(() => sampleState(session, st), stateIntervalMs);
  }

  function freezeNow(session, st, pose, at) { // [N27 B1] the single re-score of the frozen arm
    rescorePass(session, st, pose, at + '_freeze');
    st.frozen = true;
    log('pump_freeze', { pose_id: pose.id, anchor_pose_id: st.anchorPose?.id ?? null, pending: st.queue.length, inflight: st.inflight, at });
  }

  function rescorePass(session, st, pose, at) {
    const ctx = prepareRescore(session, pose);
    if (st.queue.length > 0) {
      const t0 = now();
      const before = st.queue.slice();
      for (const it of st.queue) rescoreItem(it, pose, ctx);
      sortItems(st.queue);
      const f = { pose_id: pose.id, pending: st.queue.length, inflight: st.inflight, rank_changes: rankChanges(before, st.queue) };
      if (at) f.at = at;
      f.ms = +(now() - t0).toFixed(3);
      log('pump_rescore', f);
    }
    if (onRescore) onRescore(session, pose, ctx);
  }

  function fill(session, st) {
    while (st.inflight < windowK && st.queue.length > 0) {
      // [E1] C1 byte budget; an empty window always admits one object, so the pump cannot stall
      if (budgetBytes && st.inflight > 0 && st.inflightBytes >= budgetBytes(session)) break; // [E1] v2: admit while below budget
      const it = st.queue.shift();
      st.inflight++;
      st.inflightBytes += itemBytes(it);
      st.issued++;
      // [P1] issue order as decided by the pump (stream_open log order can differ: pushes are async)
      if (it.issue_seq == null) { it.issue_seq = st.issued; it.t_issue_ms = +performance.now().toFixed(3); } else { it.reissue_seq = st.issued; }
      if (onIssue) { try { onIssue(session, it, st); } catch (e) { log('pump_exception', { hash: it.hash, lod: it.lod, stage: 'on_issue', msg: errMsg(e) }); } }
      Promise.resolve()
        .then(() => push(session, it))
        .catch((err) => {
          log('pump_exception', { hash: it.hash, lod: it.lod, stage: 'push', msg: errMsg(err) });
          return false;
        })
        .then((ok) => {
          st.inflight--;
          st.inflightBytes -= itemBytes(it);
          if (onSettle) { try { onSettle(session, it, !!ok, st); } catch (e) { log('pump_exception', { hash: it.hash, lod: it.lod, stage: 'on_settle', msg: errMsg(e) }); } }
          if (ok) {
            st.quotaStreak = 0;
            st.delivered++;
            onDelivered(session, it);
          } else if (it.__fail_reason === 'quota') {
            delete it.__fail_reason;
            st.requeues++;
            st.quotaStreak++;
            st.queue.unshift(it);
            const backoff = requeueBackoffMs(st.quotaStreak);
            log('pump_requeue', { hash: it.hash, lod: it.lod, inflight: st.inflight, requeues: st.requeues, backoff_ms: backoff });
            scheduleRetry(session, st, backoff);
            return;
          } else {
            st.drops++;
            log('pump_drop', { hash: it.hash, lod: it.lod });
          }
          fill(session, st);
        })
        .catch((err) => log('pump_exception', { hash: it.hash, lod: it.lod, stage: 'completion', msg: errMsg(err) }));
    }
  }

  async function onPoseUnsafe(pose, session) {
    let st = sessions.get(session);
    if (!st) {
      st = { queue: [], inflight: 0, inflightBytes: 0, built: false, issued: 0, delivered: 0, requeues: 0, drops: 0, quotaStreak: 0,
        retryTimer: null, latestPose: pose };
      sessions.set(session, st);
      const items = buildItems(pose, session);
      sortItems(items);
      await preload(items);
      st.queue = items;
      st.built = true;
      log('pump_build', { pose_id: pose.id, items: items.length, window_k: windowK, rescore, budget: !!budgetBytes });
      if (stateIntervalMs > 0) setTimer(() => sampleState(session, st), stateIntervalMs);
      st.anchorPose = pose; // [N27 B1] the build pose (preload anchor)
      if (rescore && st.latestPose && st.latestPose.id !== pose.id) {
        // poses that arrived during the preload: score with the newest before the first issue
        if (!freezeAtOnset) rescorePass(session, st, st.latestPose, 'post_build');
        else if (freezeAtOnset(st.latestPose, st.anchorPose)) freezeNow(session, st, st.latestPose, 'post_build');
      }
      fill(session, st);
      return;
    }
    st.latestPose = pose;
    if (!st.built || !rescore) return;
    if (freezeAtOnset) { // [N27 B1]
      if (!st.frozen && freezeAtOnset(pose, st.anchorPose)) freezeNow(session, st, pose, 'onset');
      return;
    }
    rescorePass(session, st, pose, null);
  }

  /** Never rejects: failures are logged as pump_exception. */
  function onPose(pose, session) {
    return onPoseUnsafe(pose, session).catch((err) => {
      log('pump_exception', { pose_id: pose?.id ?? null, stage: 'on_pose', msg: errMsg(err) });
    });
  }

  return { onPose, state: (session) => sessions.get(session) };
}
