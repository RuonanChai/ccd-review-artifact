/**
 * scheduler utility scoring with explicit fallback provenance (v2, P0-1).
 *
 * Numerical behaviour is identical to the corrected server.js computeUtilityScore and its
 * call sites (`tilePos && cameraForward ? computeUtilityScore(...) : 0.5`):
 *   P = alpha * view + beta * dist,  view = dot < tau ? 0 : dot,  dist = 1 / (1 + d / D0)
 * The only addition is that every result says whether a fallback produced it and why,
 * so a legitimately computed 0.5 is never confused with the 0.5 fallback.
 */
export function utilityParamsFromEnv(env = process.env) {
  return {
    alpha: Number(env.SCHED_ALPHA ?? 0.7),
    beta: Number(env.SCHED_BETA ?? 0.3),
    tau: Number(env.SCHED_TAU ?? 0.5),
    dnorm: Number(env.SCHED_DNORM ?? 2000),
  };
}

const isVec3 = (v) => Array.isArray(v) && v.length >= 3;

export function scoreUtility(cameraPos, cameraForward, tilePos, params) {
  // Same precedence as the original call sites: tilePos and cameraForward are checked
  // first at the call site, cameraPos inside computeUtilityScore.
  if (!tilePos) return { score: 0.5, fallback_used: true, fallback_reason: 'no_tile_pos' };
  if (!cameraForward) return { score: 0.5, fallback_used: true, fallback_reason: 'no_camera_forward' };
  if (!cameraPos) return { score: 0.5, fallback_used: true, fallback_reason: 'no_camera_pos' };
  const cx = cameraPos[0] ?? 0, cy = cameraPos[1] ?? 0, cz = cameraPos[2] ?? 0;
  const fx = cameraForward[0] ?? 0, fy = cameraForward[1] ?? 0, fz = cameraForward[2] ?? 0;
  const dx = tilePos.x - cx, dy = tilePos.y - cy, dz = tilePos.z - cz;
  const dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
  const fnorm = Math.sqrt(fx * fx + fy * fy + fz * fz);
  const diag = {
    forward_shape_ok: isVec3(cameraForward) && isVec3(cameraPos),
    forward_norm: fnorm,
    dist,
  };
  if (dist < 1e-6) return { score: 1, fallback_used: false, fallback_reason: null, coincident: true, ...diag };
  // same operation order as the original (normalize, then dot) for bit-identical floor(kappa*p)
  const vx = dx / dist, vy = dy / dist, vz = dz / dist;
  const dot = fx * vx + fy * vy + fz * vz;
  const view = dot < params.tau ? 0 : dot;
  const distTerm = 1 / (1 + dist / params.dnorm);
  const score = params.alpha * view + params.beta * distTerm;
  return { score, fallback_used: false, fallback_reason: null, dot, view, dist_term: distTerm, ...diag,
           nonfinite: !Number.isFinite(score) };
}
