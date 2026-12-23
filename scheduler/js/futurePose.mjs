/**
 * v2 P1 (v2_harness/the P1 log schema): deterministic trace mapping for the bonsai viewer.
 * Single implementation used by BOTH the Phase-2 playback (sceneLoader v2ApplyTracePose) and the
 * future poses attached to every pose message, so the two cannot drift apart.
 *   - interpolateTraceKeyframe: outdoor experiment_integration.js (verbatim semantics)
 *   - mapTracePose: anchor + trace position delta (scale 1); view direction = anchor view rotated by
 *     the trace yaw delta about world y (motion_map relative_yaw, default) or the trace forward (absolute)
 *   - futurePoses: pose at t_send + dt for dt in FUTURE_DT_SET; before the motion onset the static
 *     (current) pose, after it the mapped trace pose, beyond the trace end the last keyframe.
 * Pure functions (no DOM), unit-tested in tools/webtransportServer/bonsaiV2.test.mjs (section H).
 */
export const FUTURE_DT_SET = Object.freeze([0.25, 0.5, 1.0, 2.0, 3.0]);

export function interpolateTraceKeyframe(keyframes, tSec) {
  if (!keyframes?.length) return null;
  if (tSec <= keyframes[0].t) return keyframes[0];
  const last = keyframes[keyframes.length - 1];
  if (tSec >= last.t) return last;
  for (let i = 0; i < keyframes.length - 1; i++) {
    const a = keyframes[i];
    const b = keyframes[i + 1];
    if (tSec >= a.t && tSec <= b.t) {
      const u = (tSec - a.t) / Math.max(b.t - a.t, 1e-6);
      return {
        t: tSec,
        position: a.position.map((v, idx) => v + (b.position[idx] - v) * u),
        forward: a.forward.map((v, idx) => v + (b.forward[idx] - v) * u),
      };
    }
  }
  return last;
}

export const traceYaw = (f) => Math.atan2(Number(f?.[0]) || 0, -(Number(f?.[2]) || 0));

const unit = (v) => {
  const n = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / n, v[1] / n, v[2] / n];
};

/**
 * Camera pose for keyframe kf. anchor = { pos, look } (look = target - pos at Phase-2 start),
 * kf0 = first keyframe. Returns { pos, look } (look not normalised; the camera looks at pos + look).
 */
export function mapTracePose(kf, anchor, kf0, motionMap = 'relative_yaw', lookDist0 = 15) {
  const pos = [0, 1, 2].map((i) => anchor.pos[i] + (kf.position[i] - kf0.position[i]));
  let look;
  if (motionMap === 'absolute') {
    const n = Math.hypot(...kf.forward) || 1;
    const d = Math.hypot(...anchor.look) || lookDist0;
    look = kf.forward.map((v) => (v / n) * d);
  } else {
    const dyaw = traceYaw(kf.forward) - traceYaw(kf0.forward);
    const c = Math.cos(dyaw);
    const s = Math.sin(dyaw);
    const [dx, dy, dz] = anchor.look;
    look = [dx * c - dz * s, dy, dx * s + dz * c];
  }
  return { pos, look };
}

/**
 * Future poses for one pose message.
 * @param {object} o
 * @param {number} o.tSendMs        performance.now() of the send
 * @param {number|null} o.motionT0Ms actual motion start if it has happened, else the expected one; null = no motion
 * @param {object[]|null} o.keyframes trace keyframes (null = static trace)
 * @param {number} o.traceEndS      last trace time actually played (min(last keyframe t, playback duration))
 * @param {{pos:number[], fwd:number[]}} o.current  pose being sent (the static pose before the motion)
 * @param {{pos:number[], look:number[]}} o.anchor  motion anchor (current camera pose while static)
 * @returns {{future_t0: number|null, future: {dt:number, pos:number[], fwd:number[]}[]}}
 */
export function futurePoses({ tSendMs, motionT0Ms, keyframes, traceEndS, current, anchor, motionMap = 'relative_yaw',
  lookDist0 = 15, dts = FUTURE_DT_SET }) {
  const future_t0 = motionT0Ms == null ? null : (tSendMs - motionT0Ms) / 1000;
  const moving = motionT0Ms != null && Array.isArray(keyframes) && keyframes.length > 0;
  const future = dts.map((dt) => {
    const tau = future_t0 == null ? null : future_t0 + dt; // trace time at t_send + dt
    if (!moving || tau < 0) return { dt, pos: current.pos.slice(), fwd: unit(current.fwd) };
    const kf = interpolateTraceKeyframe(keyframes, Math.min(tau, traceEndS));
    const m = mapTracePose(kf, anchor, keyframes[0], motionMap, lookDist0);
    return { dt, pos: m.pos, fwd: unit(m.look) };
  });
  return { future_t0, future };
}
