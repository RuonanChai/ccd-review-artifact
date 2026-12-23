// [V3 F1] unit tests for the falsification-arm ordering (orderingContract.js, F1 section).
// Offline: no server, no network. Reads reference_manifest.json files read-only.
// Run: node f1Ordering.test.mjs        (exit 0 = all pass)
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import {
  OMEGA, DEFAULT_LMAX, sortIssuanceOrder,
  ISSUE_MODES, LOD_WEIGHTS_OUTDOOR, LOD_WEIGHTS_BONSAI, PLACEBO_PERM_SALT,
  normalizeIssueMode, normalizeSoMode, normalizePlacebo, serialSendOrder,
  sortIssueMode, frontierValue, buildPlaceboPermutation, placeboPermDigest,
} from './orderingContract.js';

// placebo fixtures, computed independently by the Python definition (check_canary.placebo_perm) - same literals there
const here = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(here, '..'); // [artifact] scheduler/ root
let pass = 0, fail = 0;
function check(name, ok, detail = '') {
  if (ok) pass++; else fail++;
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ' — ' + detail : ''}`);
}
const keys = (items) => items.map((t) => `${t.hash}${t.lod}`).join(',');
// deterministic PRNG (mulberry32)
function rng(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function randomItems(r, nTiles, lmax, { gaps = false } = {}) {
  const items = [];
  for (let k = 0; k < nTiles; k++) {
    const h = `tile_${String(Math.floor(r() * 1e6)).padStart(6, '0')}_${k}`;
    const u = r();
    const tl = 1 + Math.floor(r() * lmax);
    for (let lod = 1; lod <= tl; lod++) {
      if (gaps && lod > 1 && r() < 0.15) continue; // absent layer (bonsai)
      items.push({ hash: h, lod, uScore: u, bytes: 1 + Math.floor(r() * 200000) });
    }
  }
  // shuffle the input order
  for (let i = items.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [items[i], items[j]] = [items[j], items[i]]; }
  return items;
}
// Transliteration of b_replay.py pick_frontier()/fill() for FR-V / FCD: tiles in sorted hash order, chain per tile in
// ascending LOD, repeatedly take the first tile (in sorted order) whose chain head has the strictly largest value.
function referenceFrontier(mode, items, w) {
  const tiles = [...new Set(items.map((t) => t.hash))].sort();
  const chain = new Map(tiles.map((h) => [h, items.filter((t) => t.hash === h).sort((a, b) => a.lod - b.lod)]));
  const nxt = new Map(tiles.map((h) => [h, 0]));
  const W = (l) => (l - 1 < w.length ? w[l - 1] : 0);
  const val = (t) => { const b = Math.max(1, t.bytes | 0); return mode === 'FCD' ? W(t.lod) * t.uScore / b : W(t.lod) * t.uScore; };
  const out = [];
  for (;;) {
    let best = null, bv = -1.0;
    for (const h of tiles) {
      const p = nxt.get(h);
      if (p < chain.get(h).length) { const t = chain.get(h)[p]; const v = val(t); if (v > bv) { best = t; bv = v; } }
    }
    if (!best) break;
    nxt.set(best.hash, nxt.get(best.hash) + 1);
    out.push(best);
  }
  return out;
}
function dependencySafe(order) {
  const last = new Map();
  for (const t of order) { if ((last.get(t.hash) ?? 0) >= t.lod) return false; last.set(t.hash, t.lod); }
  return true;
}
const isPermutationOf = (a, b) => a.length === b.length && new Set(a).size === a.length && a.every((x) => b.includes(x));

// ---------- 1. mode parsing and serial sendOrder ----------
check('F1-1 unset env -> modes off', normalizeIssueMode(undefined) === '' && normalizeSoMode(undefined) === '' && normalizePlacebo(undefined) === ''
  && normalizeIssueMode('') === '' && normalizeSoMode(' ') === '' && normalizePlacebo('') === '');
check('F1-2 valid values', ['WSPT', 'FRV', 'FCD', 'FCDU'].every((m) => normalizeIssueMode(m.toLowerCase()) === m) && normalizeSoMode('issue') === 'issue'
  && normalizePlacebo('perm') === 'perm' && ISSUE_MODES.length === 6);
check('F1-3 invalid values -> null (server refuses to start)', normalizeIssueMode('FCDX') === null && normalizeSoMode('lod') === null
  && normalizePlacebo('mirror') === null);
check('F1-4 serial sendOrder outdoor = 50000 - seq, bonsai (Lmax 6) = 70000 - seq',
  serialSendOrder(1) === 49999 && serialSendOrder(1, DEFAULT_LMAX) === OMEGA * 5 - 1 && serialSendOrder(1173, 4) === 50000 - 1173
  && serialSendOrder(1, 6) === 69999 && serialSendOrder(222, 6) === 70000 - 222);
check('F1-5 serial sendOrder is a safe-integer Number, strictly decreasing in issue_seq',
  [1, 2, 500, 5000].every((s) => typeof serialSendOrder(s, 6) === 'number' && Number.isSafeInteger(serialSendOrder(s, 6)))
  && serialSendOrder(10, 4) > serialSendOrder(11, 4));
{
  let thrown = 0;
  for (const bad of [null, undefined, -1, 1.5, '3']) { try { serialSendOrder(bad, 4); } catch (_) { thrown++; } }
  check('F1-6 serial sendOrder refuses a missing / non-integer issue_seq', thrown === 5);
}
check('F1-7 serial sendOrder exceeds every policy band (WTS-V max = OMEGA*(Lmax-1) + 1000) for issue_seq < OMEGA',
  serialSendOrder(OMEGA - 1, 4) > OMEGA * 3 + 1000 && serialSendOrder(OMEGA - 1, 6) > OMEGA * 5 + 1000);
check('F1-8 LOD weights = analysis/common.py LOD_W_*',
  JSON.stringify(LOD_WEIGHTS_OUTDOOR) === '[0.5,0.2,0.15,0.15]' && JSON.stringify(LOD_WEIGHTS_BONSAI) === '[0.5,0.2,0.15,0.15,0.06,0.04]');

// ---------- 2. hand example (same example and expected orders in analysis/test_analysis.py) ----------
const hand = () => [
  { hash: 'A', lod: 3, uScore: 0.9, bytes: 16000 }, { hash: 'B', lod: 2, uScore: 0.5, bytes: 400 },
  { hash: 'C', lod: 1, uScore: 0.2, bytes: 50 }, { hash: 'A', lod: 1, uScore: 0.9, bytes: 1000 },
  { hash: 'B', lod: 1, uScore: 0.5, bytes: 200 }, { hash: 'A', lod: 2, uScore: 0.9, bytes: 4000 },
];
check('F1-9 hand example FCD = C1,B1,A1,B2,A2,A3', keys(sortIssueMode('FCD', hand(), LOD_WEIGHTS_OUTDOOR)) === 'C1,B1,A1,B2,A2,A3');
check('F1-10 hand example FCD equals the b_replay reference loop', keys(referenceFrontier('FCD', hand(), LOD_WEIGHTS_OUTDOOR)) === 'C1,B1,A1,B2,A2,A3');
check('F1-11 hand example FRV = A1,B1,A2,A3,C1,B2 (tie 0.1 = 0.1: lower LOD first)',
  keys(sortIssueMode('FRV', hand(), LOD_WEIGHTS_OUTDOOR)) === 'A1,B1,A2,A3,C1,B2');
check('F1-12 hand example WSPT = layer-first, u/b desc: C1,B1,A1,B2,A2,A3', keys(sortIssueMode('WSPT', hand(), LOD_WEIGHTS_OUTDOOR)) === 'C1,B1,A1,B2,A2,A3');
check('F1-13 hand example WTS-V (V*-A, unchanged) = A1,B1,C1,A2,B2,A3', keys(sortIssuanceOrder('WTS-V', hand())) === 'A1,B1,C1,A2,B2,A3');
{
  // WSPT differs from V*-A inside a tier: a small low-utility object beats a large high-utility one
  const it = [{ hash: 'X', lod: 1, uScore: 0.9, bytes: 100000 }, { hash: 'Y', lod: 1, uScore: 0.3, bytes: 1000 },
    { hash: 'X', lod: 2, uScore: 0.9, bytes: 10 }];
  check('F1-14 WSPT keeps the tier first (X2 after Y1 although u/b of X2 is largest), u/b inside the tier',
    keys(sortIssueMode('WSPT', it, LOD_WEIGHTS_OUTDOOR)) === 'Y1,X1,X2');
}

// ---------- 3. frontier dependency safety and agreement with the reference loop ----------
{
  let safe = 0, agree = 0, perm = 0, wsptTier = 0, n = 0;
  for (let s = 1; s <= 200; s++) {
    const r = rng(s);
    const bonsai = s % 2 === 0;
    const items = randomItems(r, 5 + Math.floor(r() * 60), bonsai ? 6 : 4, { gaps: bonsai });
    const w = bonsai ? LOD_WEIGHTS_BONSAI : LOD_WEIGHTS_OUTDOOR;
    for (const mode of ['FRV', 'FCD']) {
      n++;
      const ref = referenceFrontier(mode, items.slice(), w);
      const got = sortIssueMode(mode, items.slice(), w);
      safe += dependencySafe(got);
      perm += isPermutationOf(got, items);
      agree += keys(got) === keys(ref); // continuous random values: no exact ties, so the tie rule never applies
    }
    const ws = sortIssueMode('WSPT', items.slice(), w);
    wsptTier += ws.every((t, i) => i === 0 || ws[i - 1].lod < t.lod
      || (ws[i - 1].lod === t.lod && ws[i - 1].uScore / ws[i - 1].bytes >= t.uScore / t.bytes));
  }
  check('F1-15 FRV/FCD: every tile issues its layers in ascending order (400 random cases incl. absent layers)', safe === n, `${safe}/${n}`);
  check('F1-16 FRV/FCD output is a permutation of the pending objects', perm === n, `${perm}/${n}`);
  check('F1-17 FRV/FCD order equals the b_replay pick_frontier loop (400 random cases)', agree === n, `${agree}/${n}`);
  check('F1-18 WSPT: tier ascending, u/b non-increasing inside a tier (200 random cases)', wsptTier === 200, `${wsptTier}/200`);
}
{
  // greedy property: the queue head is always argmax over the current frontier, also after removing the head
  // (the pump issues from the head; requeue puts the head back) - check by re-sorting the remaining list
  const r = rng(77);
  const items = randomItems(r, 30, 4);
  const full = sortIssueMode('FCD', items.slice(), LOD_WEIGHTS_OUTDOOR);
  let ok = true;
  let rest = full.slice();
  while (rest.length > 1) {
    const again = sortIssueMode('FCD', rest.slice(), LOD_WEIGHTS_OUTDOOR);
    if (keys(again) !== keys(rest)) { ok = false; break; }
    rest = rest.slice(1);
  }
  check('F1-19 FCD order is stable under issuing from the head (suffix re-sort is identical)', ok);
}

// ---------- 4. tie rules and degenerate inputs ----------
{
  const it = [{ hash: 'b', lod: 1, uScore: 0.5, bytes: 10 }, { hash: 'a', lod: 1, uScore: 0.5, bytes: 10 },
    { hash: 'c', lod: 2, uScore: 1.25, bytes: 10 }];
  // FRV: a1 = b1 = 0.25, c2 = 0.2*1.25 = 0.25 -> lower LOD first (a1, b1 by hash), c1 is not pending so c2 is c's frontier
  check('F1-20 frontier tie: equal w*u -> lower LOD first, then tile hash', keys(sortIssueMode('FRV', it, LOD_WEIGHTS_OUTDOOR)) === 'a1,b1,c2');
  const w2 = [{ hash: 'z', lod: 1, uScore: 0.4, bytes: 100 }, { hash: 'y', lod: 1, uScore: 0.4, bytes: 100 }];
  check('F1-21 WSPT tie: equal u/b -> tile hash', keys(sortIssueMode('WSPT', w2, LOD_WEIGHTS_OUTDOOR)) === 'y1,z1');
}
{
  const it = [{ hash: 'p', lod: 1, uScore: 0.3, bytes: 0 }, { hash: 'q', lod: 1, uScore: 0.6 },
    { hash: 'r', lod: 1, uScore: 0.5, bytes: 1 }, { hash: 'q', lod: 2, uScore: 0.6, bytes: -5 }];
  let ok = true, out = {};
  try { for (const m of ['WSPT', 'FRV', 'FCD']) out[m] = keys(sortIssueMode(m, it.slice(), LOD_WEIGHTS_OUTDOOR)); } catch (e) { ok = false; out.err = String(e); }
  // b = max(b, 1): 0, missing and negative bytes all count as 1, so FCD = FRV here and WSPT = layer-first by u
  check('F1-22 b = 0 / missing / negative bytes count as 1 byte (no division by zero, no NaN)',
    ok && out.WSPT === 'q1,r1,p1,q2' && out.FCD === out.FRV && Number.isFinite(frontierValue('FCD', it[0], LOD_WEIGHTS_OUTDOOR)), JSON.stringify(out));
  const nan = [{ hash: 'n', lod: 1, uScore: NaN, bytes: 5 }, { hash: 'm', lod: 1, uScore: 0.1, bytes: 5 }];
  check('F1-23 non-finite utility counts as 0', keys(sortIssueMode('FCD', nan, LOD_WEIGHTS_OUTDOOR)) === 'm1,n1');
  check('F1-24 LOD beyond the weight list has weight 0 (still issued, last)',
    keys(sortIssueMode('FRV', [{ hash: 'k', lod: 5, uScore: 1, bytes: 1 }, { hash: 'j', lod: 1, uScore: 0.01, bytes: 1 }], LOD_WEIGHTS_OUTDOOR)) === 'j1,k5');
  const empty = [];
  check('F1-25 empty queue', sortIssueMode('FCD', empty, LOD_WEIGHTS_OUTDOOR) === empty && empty.length === 0);
  let threw = false;
  try { sortIssueMode('WTS-V', hand(), LOD_WEIGHTS_OUTDOOR); } catch (_) { threw = true; }
  check('F1-26 unknown issue mode throws', threw);
  const inPlace = hand();
  const ret = sortIssueMode('FCD', inPlace, LOD_WEIGHTS_OUTDOOR);
  check('F1-27 sorts in place, returns the same array, records __policy_sort_rank', ret === inPlace && inPlace.every((t, i) => t.__policy_sort_rank === i));
}

// ---------- 5. placebo permutation (same definition and digests in analysis/test_analysis.py) ----------
{
  const small = ['tile_c', 'tile_a', 'tile_b', 'tile_d', 'tile_a'];
  const p = buildPlaceboPermutation(small);
  const S = [...p.keys()];
  const img = [...p.values()];
  check('F1-28 permutation over the distinct hashes, keys ascending, bijective', S.join() === 'tile_a,tile_b,tile_c,tile_d'
    && [...img].sort().join() === S.join());
  check('F1-29 deterministic and independent of the input order', placeboPermDigest(p) === placeboPermDigest(buildPlaceboPermutation([...small].reverse())));
  check('F1-30 salt is fixed', PLACEBO_PERM_SALT === 'placebo-20261213|');
  check('F1-31 small example mapping is a bijection that differs from the identity', new Set(p.values()).size === 4 && [...p.entries()].some(([a, b]) => a !== b),
    JSON.stringify([...p.entries()]));
  // [artifact] F1-32 (Outdoor manifest digest) is omitted: the Outdoor manifest is not distributed. The digest fixtures of
  // F1-31 and F1-33 were computed with the experiment's salt string, which the artifact renames; F1-33 therefore checks
  // only that the Bonsai permutation is a bijection over its 39 tiles.
  const bp = path.join(REPO, 'reference_manifest_bonsai.json');
  const b = JSON.parse(fs.readFileSync(bp, 'utf8')).items.map((x) => x.tile_id);
  const pb = buildPlaceboPermutation(b);
  check('F1-33 bonsai manifest permutation: 39 tiles, bijective', pb.size === 39 && [...new Set(pb.values())].length === 39,
    `${pb.size} ${placeboPermDigest(pb)}`);
}

// ---------- 6. default path unchanged (servers dispatch to the v2 code when the F1 variables are unset) ----------
{
  // [artifact] F1-34 and F1-35 inspect the Outdoor server source, which is not distributed.
  const bs = fs.readFileSync(path.join(REPO, 'server/server.js'), 'utf8');
  check('F1-36 bonsai: sortItems / serial sendOrder / placebo only under their variables',
    bs.includes('  sortItems: (items) => sortIssuanceOrder(ISSUE_POLICY, items),')
    && bs.includes('...(ISSUE_MODE ? { sortItems: (items) => sortIssueMode(ISSUE_MODE, items, LOD_WEIGHTS_BONSAI) } : {}),')
    && bs.includes("if (SO_MODE === 'issue') soVal = serialSendOrder(tile.issue_seq, LMAX);") && bs.includes('if (PLACEBO) { // [V3 F1]'));
  check('F1-37 the server logs issue_mode / so_mode / placebo in server_start and refuse invalid values',
    [bs].every((s) => s.includes('issue_mode: ISSUE_MODE, so_mode: SO_MODE, placebo: PLACEBO, // [V3 F1]') && s.includes('process.exit(2); }')));
}

// ---------- 7. composition with the real admission pump (bonsai admissionPump.js): issue from the head, re-sort every
// pose, a quota failure goes back to the head; FCD issue order stays dependency-safe, sendOrder is serial ----------
{
  const { createAdmissionPump } = await import('../server/admissionPump.js');
  const r = rng(4242);
  const base = randomItems(r, 25, 6, { gaps: true });
  const u0 = new Map(base.map((t) => [t.hash, t.uScore]));
  const issued = [];
  let quotaOnce = 3;
  const logs = [];
  const pump = createAdmissionPump({
    windowK: 4, rescore: true,
    buildItems: () => base.map((t) => ({ ...t })),
    sortItems: (items) => sortIssueMode('FCD', items, LOD_WEIGHTS_BONSAI),
    rescoreItem: (it, pose) => { it.uScore = (u0.get(it.hash) * 7 + pose.id * 0.37) % 1; },
    preload: async () => {},
    push: async (_s, it) => {
      await new Promise((res) => setTimeout(res, 1));
      if (quotaOnce > 0 && it.issue_seq % 5 === 0 && !it.__requeued) { quotaOnce--; it.__requeued = true; it.__fail_reason = 'quota'; return false; }
      issued.push({ hash: it.hash, lod: it.lod, seq: it.issue_seq, so: serialSendOrder(it.issue_seq, 6) });
      return true;
    },
    log: (ev, f) => logs.push([ev, f]),
    setTimer: (fn, ms) => setTimeout(fn, ms),
  });
  const session = {};
  await pump.onPose({ id: 1 }, session);
  for (let p = 2; p <= 40 && issued.length < base.length; p++) { await new Promise((res) => setTimeout(res, 3)); await pump.onPose({ id: p }, session); }
  for (let k = 0; k < 200 && issued.length < base.length; k++) await new Promise((res) => setTimeout(res, 2));
  const bySeq = [...issued].sort((a, b) => a.seq - b.seq);
  const last = new Map(); let depOk = true;
  for (const x of bySeq) { if ((last.get(x.hash) ?? 0) >= x.lod) depOk = false; last.set(x.hash, x.lod); }
  const requeues = logs.filter(([ev]) => ev === 'pump_requeue').length;
  check('F1-38 pump + FCD: every object delivered once, layers in ascending order per tile by issue_seq, quota requeues kept',
    issued.length === base.length && new Set(issued.map((x) => x.hash + ':' + x.lod)).size === base.length && depOk && requeues === 3,
    `issued=${issued.length}/${base.length} requeues=${requeues} rescores=${logs.filter(([ev]) => ev === 'pump_rescore').length}`);
  check('F1-39 serial sendOrder strictly decreasing in issue_seq (Lmax 6)', bySeq.every((x, i) => i === 0 || x.so < bySeq[i - 1].so));
}

// ---------- 8. [F2] FCDU (w_l === 1, frontier u/b) ----------
{
  check('F2-1 normalizeIssueMode accepts FCDU', normalizeIssueMode('FCDU') === 'FCDU' && normalizeIssueMode('fcdu') === 'FCDU');
  // Item B2 has higher unweighted u/b than A1 (0.5/100=0.005 > 0.9/1000=0.0009), whereas FCD weights L1=0.5 vs L2=0.2
  const items = [
    { hash: 'A', lod: 1, uScore: 0.9, bytes: 1000 }, // FCD: 0.45/1000=4.5e-4; FCDU: 9e-4
    { hash: 'B', lod: 1, uScore: 0.5, bytes: 100 },  // FCD: 0.25/100=2.5e-3;  FCDU: 5e-3
    { hash: 'B', lod: 2, uScore: 0.5, bytes: 300 },  // FCD: 0.10/300=3.33e-4; FCDU: 1.667e-3 (> A1!)
  ];
  const fcdOrder = sortIssueMode('FCD', items.map((x) => ({ ...x })), LOD_WEIGHTS_OUTDOOR).map((x) => `${x.hash}${x.lod}`).join(',');
  const fcduOrder = sortIssueMode('FCDU', items.map((x) => ({ ...x })), LOD_WEIGHTS_OUTDOOR).map((x) => `${x.hash}${x.lod}`).join(',');
  check('F2-2 FCDU ignores LOD weights while preserving frontier dependency', fcdOrder === 'B1,A1,B2' && fcduOrder === 'B1,B2,A1',
    `FCD=${fcdOrder} FCDU=${fcduOrder}`);
  // Random equality with FCD when lodWeights = [1,1,1,1,1,1]
  const r = rng(20261220);
  let eqAll = true;
  for (let c = 0; c < 100; c++) {
    const arr = randomItems(r, 15, 6, { gaps: true });
    const o1 = sortIssueMode('FCDU', arr.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI).map((x) => `${x.hash}:${x.lod}`).join(',');
    const o2 = sortIssueMode('FCD', arr.map((x) => ({ ...x })), [1, 1, 1, 1, 1, 1]).map((x) => `${x.hash}:${x.lod}`).join(',');
    if (o1 !== o2) { eqAll = false; break; }
  }
  check('F2-3 FCDU === FCD with unit weights w_l=1 across 100 random instances', eqAll);
}

// ---------- 9. [N27] pose-blind size-only arms ----------
{
  check('N27-1 normalizeIssueMode accepts SIZE and SIZEL', normalizeIssueMode('size') === 'SIZE' && normalizeIssueMode('SizeL') === 'SIZEL');
  const r = rng(20261223);
  let sizeEq = true, sizelEq = true, poseBlind = true, chainOk = true;
  for (let c = 0; c < 200; c++) {
    const arr = randomItems(r, 18, 6, { gaps: true });
    const unit = arr.map((x) => ({ ...x, uScore: 1 }));
    const s1 = keys(sortIssueMode('SIZE', arr.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI));
    const s2 = keys(sortIssueMode('FCD', unit.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI));
    if (s1 !== s2) sizeEq = false;
    const l1 = keys(sortIssueMode('SIZEL', arr.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI));
    const l2 = keys(sortIssueMode('WSPT', unit.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI));
    if (l1 !== l2) sizelEq = false;
    // a different pose (utilities) must not change either order
    const other = arr.map((x) => ({ ...x, uScore: r() }));
    if (keys(sortIssueMode('SIZE', other.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI)) !== s1) poseBlind = false;
    if (keys(sortIssueMode('SIZEL', other.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI)) !== l1) poseBlind = false;
    // SIZE keeps every tile chain in ascending LOD
    const last = new Map();
    for (const t of sortIssueMode('SIZE', arr.map((x) => ({ ...x })), LOD_WEIGHTS_BONSAI)) {
      if ((last.get(t.hash) ?? 0) >= t.lod) chainOk = false;
      last.set(t.hash, t.lod);
    }
  }
  check('N27-2 SIZE === FCD with u = 1 for every object (200 random instances)', sizeEq);
  check('N27-3 SIZEL === WSPT with u = 1 for every object (200 random instances)', sizelEq);
  check('N27-4 SIZE and SIZEL orders are invariant to the utilities (pose-blind)', poseBlind);
  check('N27-5 SIZE preserves per-tile LOD chains', chainOk);
  const hand = [
    { hash: 'A', lod: 1, uScore: 0.9, bytes: 1000 },
    { hash: 'B', lod: 1, uScore: 0.1, bytes: 100 },
    { hash: 'B', lod: 2, uScore: 0.1, bytes: 300 },
    { hash: 'C', lod: 1, uScore: 0.5, bytes: 5000 },
  ];
  // SIZE: B1 0.5/100, A1 0.5/1000, B2 0.2/300=6.7e-4 (> A1 5e-4), C1 1e-4  -> B1,B2,A1,C1
  check('N27-6 hand example SIZE = B1,B2,A1,C1', keys(sortIssueMode('SIZE', hand.map((x) => ({ ...x })), LOD_WEIGHTS_OUTDOOR)) === 'B1,B2,A1,C1');
  // SIZEL: layer 1 by 1/b: B1, A1, C1, then B2
  check('N27-7 hand example SIZEL = B1,A1,C1,B2', keys(sortIssueMode('SIZEL', hand.map((x) => ({ ...x })), LOD_WEIGHTS_OUTDOOR)) === 'B1,A1,C1,B2');
}

console.log(`\nf1Ordering: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
