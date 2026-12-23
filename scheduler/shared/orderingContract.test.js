/**
 * Ordering contract unit/property tests (contract v1).
 * Run: node orderingContract.test.js [summary_out.json]   (writes nothing unless an output path is given)
 */
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import {
  MAPPING_CONTRACT_VERSION,
  OMEGA,
  KAPPA,
  clamp01,
  computeSendOrder,
  sortIssuanceOrder,
  utilityForSendOrder,
} from './orderingContract.js';


const results = [];
function check(name, ok, detail = '') {
  results.push({ name, pass: !!ok, detail });
  const mark = ok ? 'PASS' : 'FAIL';
  console.log(`[${mark}] ${name}${detail ? ' — ' + detail : ''}`);
}

// 1. WTS-N always 0
check('WTS-N always 0', [1, 2, 3, 4].every((l) => computeSendOrder('WTS-N', l, 0.9) === 0));

// 2. WTS-L LOD values
check('WTS-L LOD1=30000', computeSendOrder('WTS-L', 1) === 30000);
check('WTS-L LOD2=20000', computeSendOrder('WTS-L', 2) === 20000);
check('WTS-L LOD3=10000', computeSendOrder('WTS-L', 3) === 10000);
check('WTS-L LOD4=0', computeSendOrder('WTS-L', 4) === 0);

// 3. higher utility -> non-decreasing sendOrder within LOD for D/F/V
for (const pol of ['WTS-D', 'WTS-F', 'WTS-V']) {
  for (const lod of [1, 2, 3, 4]) {
    const a = computeSendOrder(pol, lod, 0.1);
    const b = computeSendOrder(pol, lod, 0.9);
    check(`${pol} L${lod} util mono`, b >= a, `${a} -> ${b}`);
  }
}

// 4. coarse tier lowest > fine tier highest
for (const pol of ['WTS-L', 'WTS-D', 'WTS-F', 'WTS-V']) {
  for (let coarse = 1; coarse <= 3; coarse++) {
    const fine = coarse + 1;
    const lowCoarse =
      pol === 'WTS-L'
        ? computeSendOrder(pol, coarse)
        : computeSendOrder(pol, coarse, 0);
    const highFine =
      pol === 'WTS-L'
        ? computeSendOrder(pol, fine)
        : computeSendOrder(pol, fine, 1);
    check(
      `${pol} L${coarse} min > L${fine} max`,
      lowCoarse > highFine,
      `${lowCoarse} > ${highFine}`
    );
  }
}

// 5. integer
check(
  'sendOrder integer',
  Number.isInteger(computeSendOrder('WTS-V', 2, 0.333))
);

// 6. clamp
check('clamp01 1.5->1', clamp01(1.5) === 1);
check('clamp01 -0.2->0', clamp01(-0.2) === 0);
let threw = false;
try {
  clamp01(NaN);
} catch {
  threw = true;
}
check('clamp01 NaN throws', threw);

// 7-10 issuance: no dup, stable, deterministic
const base = [
  { hash: 'b', lod: 2, distance: 50, uScore: 0.2 },
  { hash: 'a', lod: 1, distance: 10, uScore: 0.9 },
  { hash: 'c', lod: 1, distance: 20, uScore: 0.5 },
  { hash: 'a', lod: 2, distance: 10, uScore: 0.9 },
];
for (const pol of ['WTS-N', 'WTS-L', 'WTS-D', 'WTS-F', 'WTS-V']) {
  const t1 = structuredClone(base);
  const t2 = structuredClone(base);
  sortIssuanceOrder(pol, t1);
  sortIssuanceOrder(pol, t2);
  const k1 = t1.map((t) => `${t.hash}:L${t.lod}`).join('|');
  const k2 = t2.map((t) => `${t.hash}:L${t.lod}`).join('|');
  check(`${pol} issuance deterministic`, k1 === k2, k1);
  const keys = t1.map((t) => `${t.hash}:L${t.lod}`);
  check(`${pol} no duplicate issuance keys`, new Set(keys).size === keys.length);
  // ranks assigned
  check(
    `${pol} ranks assigned`,
    t1.every((t, i) => t.__policy_sort_rank === i)
  );
}

// WTS-V: L1 before L2; within L1 higher util first
{
  const t = structuredClone(base);
  sortIssuanceOrder('WTS-V', t);
  const firstL2 = t.findIndex((x) => x.lod === 2);
  const lastL1 = [...t].map((x, i) => (x.lod === 1 ? i : -1)).filter((i) => i >= 0).pop();
  check('WTS-V coarse before fine', lastL1 < firstL2, `lastL1=${lastL1} firstL2=${firstL2}`);
  const l1 = t.filter((x) => x.lod === 1);
  check(
    'WTS-V within-tier util desc',
    l1[0].uScore >= l1[1].uScore,
    `${l1.map((x) => x.uScore)}`
  );
}

// constants
check('OMEGA=10000', OMEGA === 10000);
check('KAPPA=1000', KAPPA === 1000);
check('contract version set', !!MAPPING_CONTRACT_VERSION);

const passed = results.filter((r) => r.pass).length;
const failed = results.filter((r) => !r.pass).length;
const summary = {
  mapping_contract_version: MAPPING_CONTRACT_VERSION,
  passed,
  failed,
  total: results.length,
  gate: failed === 0 ? 'PASS' : 'FAIL',
  results,
  generated_utc: new Date().toISOString(),
};

if (process.argv[2]) fs.writeFileSync(process.argv[2], JSON.stringify(summary, null, 2));
console.log(`\nGATE=${summary.gate} ${passed}/${results.length}`);
process.exit(failed === 0 ? 0 : 1);
