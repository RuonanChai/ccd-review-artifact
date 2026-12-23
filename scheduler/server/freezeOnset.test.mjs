// [N27 B1] offline tests for SCHED_FREEZE_AT_ONSET: the admission pump re-scores exactly once, at the first pose that
// differs from the build pose, and never afterwards; poses equal to the anchor trigger nothing.
// Run: node freezeOnset.test.mjs   (exit 0 = all pass)
import { createAdmissionPump } from './admissionPump.js';
import { poseDiffersFromAnchor } from './orderingContract.js';

let pass = 0, fail = 0;
function check(name, ok, detail = '') {
  if (ok) pass++; else fail++;
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ' - ' + detail : ''}`);
}

const A = { id: 0, cameraPos: [0, 0, 0], cameraForward: [0, 0, 1] };
check('B1-1 identical pose is not onset', !poseDiffersFromAnchor({ ...A, id: 5 }, A));
check('B1-2 small jitter (1e-5) is not onset', !poseDiffersFromAnchor({ id: 1, cameraPos: [1e-5, 0, 0], cameraForward: [1e-5, 0, 1] }, A));
check('B1-3 position move 0.01 is onset', poseDiffersFromAnchor({ id: 1, cameraPos: [0.01, 0, 0], cameraForward: [0, 0, 1] }, A));
const rot = (deg) => [Math.sin((deg * Math.PI) / 180), 0, Math.cos((deg * Math.PI) / 180)];
check('B1-4 rotation 0.1 deg is not onset', !poseDiffersFromAnchor({ id: 1, cameraPos: [0, 0, 0], cameraForward: rot(0.1) }, A));
check('B1-5 rotation 0.5 deg is onset', poseDiffersFromAnchor({ id: 1, cameraPos: [0, 0, 0], cameraForward: rot(0.5) }, A));
check('B1-6 missing fields are not onset', !poseDiffersFromAnchor({ id: 1 }, A));

async function runPump(freeze, poses) {
  const logs = [];
  const timers = [];
  const pump = createAdmissionPump({
    windowK: 2, rescore: true,
    ...(freeze ? { freezeAtOnset: poseDiffersFromAnchor } : {}),
    buildItems: (pose) => [1, 2, 3, 4, 5, 6].map((i) => ({ hash: `t${i}`, lod: 1, uScore: 0, bytes: 100 * i })),
    sortItems: (items) => items.sort((x, y) => y.uScore - x.uScore || x.hash.localeCompare(y.hash)),
    rescoreItem: (it, pose) => { it.uScore = (pose.cameraForward[0] || 0) * Number(it.hash.slice(1)); },
    preload: async () => {},
    push: () => new Promise(() => {}), // never settles: the queue stays pending, so every re-score is observable
    log: (ev, f) => logs.push({ ev, ...f }),
    setTimer: (fn, ms) => timers.push([fn, ms]),
  });
  const session = {}; // sessions are WeakMap keys
  for (const p of poses) await pump.onPose(p, session);
  return logs;
}

const poses = [A, { ...A, id: 1 }, { ...A, id: 2 }, { id: 3, cameraPos: [0, 0, 0], cameraForward: rot(30) }, { id: 4, cameraPos: [0, 0, 0], cameraForward: rot(60) },
  { id: 5, cameraPos: [0.5, 0, 0], cameraForward: rot(90) }];
const frozen = await runPump(true, poses);
const rs = frozen.filter((e) => e.ev === 'pump_rescore');
const fz = frozen.filter((e) => e.ev === 'pump_freeze');
check('B1-7 frozen arm: exactly one re-score', rs.length === 1, `rescores=${rs.length}`);
check('B1-8 the re-score is at the first differing pose (id 3)', rs.length === 1 && rs[0].pose_id === 3 && rs[0].at === 'onset_freeze', JSON.stringify(rs[0]));
check('B1-9 exactly one pump_freeze event with anchor id 0', fz.length === 1 && fz[0].pose_id === 3 && fz[0].anchor_pose_id === 0);
const live = await runPump(false, poses);
check('B1-10 live arm re-scores on every pose after the build', live.filter((e) => e.ev === 'pump_rescore').length === poses.length - 1);
check('B1-11 live arm logs no pump_freeze', live.every((e) => e.ev !== 'pump_freeze'));

console.log(`\nfreezeOnset: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
