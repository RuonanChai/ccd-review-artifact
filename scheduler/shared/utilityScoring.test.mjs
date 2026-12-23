// Conformance test for utilityScoring.scoreUtility (v2 P0-1).
// 1) Bit-identical to the baseline computeUtilityScore + call-site fallback (copied verbatim
//    from tag v2-base-20261209, server.js) on random and edge geometry.
// 2) Explicit fallback provenance; a computed 0.5 is not a fallback.
// 3) Emits cases for the independent Python reference (utility_reference_check.py).
// Run: node utilityScoring.test.mjs [cases_out.json]
import fs from 'fs';
import { scoreUtility } from './utilityScoring.js';
import { computeSendOrder, utilityForSendOrder } from './orderingContract.js';

const P = { alpha: 0.7, beta: 0.3, tau: 0.5, dnorm: 2000 };
// ---- baseline, verbatim logic (SCHED_* constants inlined to the defaults) ----
function computeUtilityScoreBaseline(cameraPos, cameraForward, tilePos) {
  if (!cameraPos || !cameraForward || !tilePos) return 0.5;
  const cx = cameraPos[0] ?? 0, cy = cameraPos[1] ?? 0, cz = cameraPos[2] ?? 0;
  const fx = cameraForward[0] ?? 0, fy = cameraForward[1] ?? 0, fz = cameraForward[2] ?? 0;
  const tx = tilePos.x, ty = tilePos.y, tz = tilePos.z;
  const dx = tx - cx, dy = ty - cy, dz = tz - cz;
  const dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
  if (dist < 1e-6) return 1;
  const vecToTileLen = dist;
  const vx = dx / vecToTileLen, vy = dy / vecToTileLen, vz = dz / vecToTileLen;
  const dot = fx * vx + fy * vy + fz * vz;
  const scoreView = dot < 0.5 ? 0 : dot;
  const scoreDist = 1 / (1 + dist / 2000);
  return 0.7 * scoreView + 0.3 * scoreDist;
}
const baselineCallSite = (cam, fwd, tile) => (tile && fwd ? computeUtilityScoreBaseline(cam, fwd, tile) : 0.5);

let fails = 0;
const check = (cond, msg) => { if (!cond) { fails++; console.log('FAIL', msg); } };
const same = (a, b) => (Number.isNaN(a) && Number.isNaN(b)) || Object.is(a, b);

// deterministic PRNG
let seed = 20261209;
const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
const cases = [];
for (let i = 0; i < 20000; i++) {
  const cam = [rnd() * 60 - 30, rnd() * 4, rnd() * 60 - 30];
  let f = [rnd() * 2 - 1, rnd() * 0.4 - 0.2, rnd() * 2 - 1];
  const n = Math.hypot(...f); f = f.map((x) => x / n);
  const tile = { x: rnd() * 60 - 30, y: 0, z: rnd() * 60 - 30 };
  cases.push({ cam, fwd: f, tile });
}
// edge cases
const cam0 = [0, 0, 0], fx = [1, 0, 0];
const edges = [
  { name: 'tau_boundary_exact', cam: cam0, fwd: [0.5, Math.sqrt(0.75), 0], tile: { x: 10, y: 0, z: 0 } },
  { name: 'behind_camera', cam: cam0, fwd: fx, tile: { x: -10, y: 0, z: 0 } },
  { name: 'coincident', cam: [1, 0, 1], fwd: fx, tile: { x: 1, y: 0, z: 1 } },
  { name: 'computed_half_not_fallback', cam: cam0, fwd: [0.5, Math.sqrt(0.75), 0], tile: { x: 2000, y: 0, z: 0 } },
  { name: 'missing_forward', cam: cam0, fwd: null, tile: { x: 10, y: 0, z: 0 } },
  { name: 'missing_campos', cam: null, fwd: fx, tile: { x: 10, y: 0, z: 0 } },
  { name: 'missing_tilepos', cam: cam0, fwd: fx, tile: null },
  { name: 'nonfinite_forward', cam: cam0, fwd: [NaN, 0, 0], tile: { x: 10, y: 0, z: 0 } },
  { name: 'zero_forward', cam: cam0, fwd: [0, 0, 0], tile: { x: 10, y: 0, z: 0 } },
];
for (const e of edges) cases.push(e);

let nFallback = 0;
for (const c of cases) {
  const r = scoreUtility(c.cam, c.fwd, c.tile, P);
  const b = baselineCallSite(c.cam, c.fwd, c.tile);
  check(same(r.score, b), `score mismatch ${JSON.stringify(c)} new=${r.score} base=${b}`);
  if (Number.isFinite(r.score)) {
    const u = utilityForSendOrder('WTS-V', { uScore: r.score });
    for (const lod of [1, 2, 3, 4]) {
      check(computeSendOrder('WTS-V', lod, u) === computeSendOrder('WTS-V', lod, utilityForSendOrder('WTS-V', { uScore: b })), 'sendOrder mismatch');
    }
  }
  if (r.fallback_used) nFallback++;
  c.expect = { score: r.score, fallback_used: r.fallback_used, fallback_reason: r.fallback_reason,
               sendOrder_L1: Number.isFinite(r.score) ? computeSendOrder('WTS-V', 1, utilityForSendOrder('WTS-V', { uScore: r.score })) : null };
}
const byName = Object.fromEntries(edges.map((e) => [e.name, scoreUtility(e.cam, e.fwd, e.tile, P)]));
check(byName.computed_half_not_fallback.fallback_used === false && Math.abs(byName.computed_half_not_fallback.score - 0.5) < 1e-12,
  `computed 0.5 must not be a fallback: ${JSON.stringify(byName.computed_half_not_fallback)}`);
check(byName.missing_forward.fallback_reason === 'no_camera_forward', 'missing forward reason');
check(byName.missing_campos.fallback_reason === 'no_camera_pos', 'missing campos reason');
check(byName.missing_tilepos.fallback_reason === 'no_tile_pos', 'missing tilepos reason');
check(byName.coincident.fallback_used === false && byName.coincident.score === 1, 'coincident');
check(byName.behind_camera.view === 0, 'behind camera gives view 0');
check(byName.nonfinite_forward.nonfinite === true, 'nonfinite forward flagged');
check(byName.tau_boundary_exact.dot >= 0.5 - 1e-15, 'tau boundary dot');
// WTS-N must not depend on utility; WTS-L constant within LOD (no variance requirement on these)
check(computeSendOrder('WTS-N', 3, 0.9) === 0 && computeSendOrder('WTS-L', 2, 0.9) === computeSendOrder('WTS-L', 2, 0.1), 'N/L independent of utility');

if (process.argv[2]) fs.writeFileSync(process.argv[2], JSON.stringify({ params: P, cases: cases.map((c) => ({ ...c, fwd: c.fwd && c.fwd.map((x) => (Number.isNaN(x) ? 'NaN' : x)) })) }));
console.log(JSON.stringify({ cases: cases.length, fallback_cases: nFallback, fails }));
process.exit(fails ? 1 : 0);
