/**
 * scheduler sendOrder + issuance ordering contract (contract v1).
 * Runtime: @fails-components/webtransport 1.4.8 — higher sendOrder = earlier service.
 * Mapping contract version: sendorder-corrected-20260729
 */
import { createHash } from 'crypto'; // [V3 F1] placebo permutation only
export const MAPPING_CONTRACT_VERSION = 'sendorder-corrected-20260729';
export const OMEGA = 10_000;
export const KAPPA = 1_000;

export function clamp01(x) {
  if (!Number.isFinite(x)) throw new Error(`non-finite utility: ${x}`);
  return Math.min(1, Math.max(0, x));
}

/** Default number of LOD tiers (outdoor L1..L4). Bonsai v2 passes Lmax = 6 (base..enh5). */
export const DEFAULT_LMAX = 4;

/**
 * Compute sender-side sendOrder (BigInt-compatible integer).
 * higher sendOrder value = earlier service in the tested runtime
 * Lmax (optional, default 4) is the number of LOD tiers: tier lod maps to OMEGA * (Lmax - lod).
 * Calls without Lmax return exactly the original outdoor values.
 */
export function computeSendOrder(policy, lod, utility = 0, Lmax = DEFAULT_LMAX) {
  if (!Number.isInteger(Lmax) || Lmax < 1) {
    throw new Error(`invalid Lmax: ${Lmax}`);
  }
  if (!Number.isInteger(lod) || lod < 1 || lod > Lmax) {
    throw new Error(`invalid LOD: ${lod}`);
  }

  switch (policy) {
    case 'WTS-N':
    case 'none':
      return 0;

    case 'WTS-L':
    case 'lod':
      return OMEGA * (Lmax - lod);

    case 'WTS-D':
    case 'dist':
    case 'WTS-F':
    case 'frustum':
    case 'WTS-V':
    case 'utility': {
      const p = clamp01(utility);
      return OMEGA * (Lmax - lod) + Math.floor(KAPPA * p);
    }

    default:
      throw new Error(`unknown policy: ${policy}`);
  }
}

function stableHashKey(tile) {
  return String(tile.hash ?? tile.tile_id ?? tile.id ?? '');
}

/**
 * In-place policy sort of issuance-eligible tiles.
 * Mutates `tiles` and returns it. Stable under identical inputs.
 */
export function sortIssuanceOrder(policy, tiles) {
  const indexed = tiles.map((t, input_index) => ({ t, input_index }));

  const byStable = (a, b) => {
    const ha = stableHashKey(a.t);
    const hb = stableHashKey(b.t);
    if (ha < hb) return -1;
    if (ha > hb) return 1;
    if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
    return a.input_index - b.input_index;
  };

  switch (policy) {
    case 'WTS-N':
    case 'none':
      // preserve original deterministic input order
      indexed.sort((a, b) => a.input_index - b.input_index);
      break;

    case 'WTS-L':
    case 'lod':
      indexed.sort((a, b) => {
        if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
        return byStable(a, b);
      });
      break;

    case 'WTS-D':
    case 'dist':
      // ascending LOD, descending distance-only utility (near = higher utility)
      indexed.sort((a, b) => {
        if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
        const da = a.t.distance ?? 9999;
        const db = b.t.distance ?? 9999;
        if (da !== db) return da - db; // nearer first
        return byStable(a, b);
      });
      break;

    case 'WTS-F':
    case 'frustum':
      // ascending LOD, descending fixed-prior utility (in-frustum / uScore>0 first)
      indexed.sort((a, b) => {
        if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
        const aIn = (a.t.uScore != null && a.t.uScore > 0) ? 1 : 0;
        const bIn = (b.t.uScore != null && b.t.uScore > 0) ? 1 : 0;
        if (aIn !== bIn) return bIn - aIn;
        const da = a.t.distance ?? 9999;
        const db = b.t.distance ?? 9999;
        if (da !== db) return da - db;
        return byStable(a, b);
      });
      break;

    case 'WTS-V':
    case 'utility':
    default:
      indexed.sort((a, b) => {
        if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
        const ua = a.t.uScore ?? 0;
        const ub = b.t.uScore ?? 0;
        if (ua !== ub) return ub - ua;
        const da = a.t.distance ?? 9999;
        const db = b.t.distance ?? 9999;
        if (da !== db) return da - db;
        return byStable(a, b);
      });
      break;
  }

  for (let i = 0; i < indexed.length; i++) {
    tiles[i] = indexed[i].t;
    tiles[i].__input_index = indexed[i].input_index;
    tiles[i].__policy_sort_rank = i;
  }
  return tiles;
}

/** Utility used for sendOrder under each policy. */
export function utilityForSendOrder(policy, tile) {
  switch (policy) {
    case 'WTS-N':
    case 'none':
      return 0;
    case 'WTS-L':
    case 'lod':
      return 0;
    case 'WTS-D':
    case 'dist': {
      // nearer → higher utility in [0,1] via soft inverse distance
      const d = Math.max(0, Number(tile.distance ?? 9999));
      return clamp01(1 / (1 + d / 1000));
    }
    case 'WTS-F':
    case 'frustum': {
      const inView = tile.uScore != null && tile.uScore > 0;
      const d = Math.max(0, Number(tile.distance ?? 9999));
      const base = inView ? 0.5 : 0;
      return clamp01(base + 0.5 * (1 / (1 + d / 1000)));
    }
    case 'WTS-V':
    case 'utility':
    default:
      return clamp01(tile.uScore ?? 0);
  }
}

// ===== [V3 F1] falsification arms (the falsification plan section 2) =====
// Everything below is enabled only by SCHED_ISSUE_MODE / SCHED_SO_MODE / SCHED_PLACEBO; with those unset the servers
// call none of it. Reference definitions: agentB_mechanisms/b_replay.py key(), fcd_val(), so_of(), pick_frontier().
export const ISSUE_MODES = Object.freeze(['WSPT', 'FRV', 'FCD', 'FCDU', 'SIZE', 'SIZEL']);
// [N27] pose-blind size-only arms: SIZE = dependency frontier on w_l / b (u ignored), SIZEL = layer lock
// (LOD ascending) then 1 / b descending (u ignored). Both orders depend only on layer and bytes, never on the pose.
/** Qvis LOD weights (v2_harness/analysis/common.py LOD_W_*); index lod - 1, 0 beyond the list. */
export const LOD_WEIGHTS_OUTDOOR = Object.freeze([0.5, 0.2, 0.15, 0.15]);
export const LOD_WEIGHTS_BONSAI = Object.freeze([0.5, 0.2, 0.15, 0.15, 0.06, 0.04]);
export const PLACEBO_PERM_SALT = 'placebo-20261213|';

/** '' (off) | 'WSPT' | 'FRV' | 'FCD'; null = invalid value (the server refuses to start). */
export function normalizeIssueMode(raw) {
  const v = String(raw ?? '').trim().toUpperCase();
  if (v === '') return '';
  return ISSUE_MODES.includes(v) ? v : null;
}
/** '' (policy contract) | 'issue' (serial: OMEGA*(Lmax+1) - issue_seq); null = invalid. */
export function normalizeSoMode(raw) {
  const v = String(raw ?? '').trim().toLowerCase();
  return v === '' ? '' : (v === 'issue' ? 'issue' : null);
}
/** '' (off) | 'perm' (utility of a fixed pseudo-random other tile); null = invalid. */
export function normalizePlacebo(raw) {
  const v = String(raw ?? '').trim().toLowerCase();
  return v === '' ? '' : (v === 'perm' ? 'perm' : null);
}

// [N27 B1] onset detection for SCHED_FREEZE_AT_ONSET: a pose differs from the anchor when the camera moved by more than
// 1e-3 world units or its forward vector rotated by more than 0.25 degrees (the static preload repeats the anchor exactly).
export function poseDiffersFromAnchor(pose, anchor) {
  const p = pose?.cameraPos, a = anchor?.cameraPos, f = pose?.cameraForward, g = anchor?.cameraForward;
  if (!Array.isArray(p) || !Array.isArray(a) || !Array.isArray(f) || !Array.isArray(g)) return false;
  const dp = Math.hypot(p[0] - a[0], p[1] - a[1], p[2] - a[2]);
  const nf = Math.hypot(f[0], f[1], f[2]) || 1, ng = Math.hypot(g[0], g[1], g[2]) || 1;
  const dot = (f[0] * g[0] + f[1] * g[1] + f[2] * g[2]) / (nf * ng);
  return dp > 1e-3 || dot < Math.cos((0.25 * Math.PI) / 180);
}

/** Serial sendOrder: earlier issue = higher sendOrder, above every LOD band of the policy contract. */
export function serialSendOrder(issueSeq, Lmax = DEFAULT_LMAX) {
  if (!Number.isInteger(Lmax) || Lmax < 1) throw new Error(`invalid Lmax: ${Lmax}`);
  if (!Number.isInteger(issueSeq) || issueSeq < 0) throw new Error(`invalid issue_seq: ${issueSeq}`);
  const v = OMEGA * (Lmax + 1) - issueSeq;
  if (!Number.isSafeInteger(v)) throw new Error(`unsafe serial sendOrder: ${v}`);
  return v;
}

/**
 * Placebo permutation over the admitted tile hashes: S = hashes in ascending string order, P = the same hashes in
 * ascending order of hex sha256(PLACEBO_PERM_SALT + hash); pi(S[i]) = P[i]. Returns a Map hash -> pi(hash).
 * The Python side (check_canary.placebo_perm) implements the same definition.
 */
export function buildPlaceboPermutation(hashes) {
  const S = [...new Set([...hashes].map(String))].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  const hx = new Map(S.map((h) => [h, createHash('sha256').update(PLACEBO_PERM_SALT + h, 'utf8').digest('hex')]));
  const P = [...S].sort((a, b) => {
    const x = hx.get(a), y = hx.get(b);
    if (x !== y) return x < y ? -1 : 1;
    return a < b ? -1 : a > b ? 1 : 0;
  });
  return new Map(S.map((h, i) => [h, P[i]]));
}
/** Digest of a permutation map (logged in server_start, recomputed by check_canary). */
export function placeboPermDigest(perm) {
  const lines = [...perm.keys()].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0)).map((h) => `${h}>${perm.get(h)}`);
  return createHash('sha256').update(lines.join('\n'), 'utf8').digest('hex');
}

const f1Utility = (t) => { const u = Number(t.uScore ?? 0); return Number.isFinite(u) ? u : 0; };
const f1Bytes = (t) => { const b = Number(t.bytes); return Number.isFinite(b) && b > 1 ? b : 1; }; // b = max(b, 1)
const f1Weight = (w, lod) => (Number.isInteger(lod) && lod >= 1 && lod - 1 < w.length ? w[lod - 1] : 0);
const f1Hash = (t) => String(t.hash ?? t.tile_id ?? t.id ?? '');
const strCmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/** Frontier priority of an item: FRV w_l * u, FCD w_l * u / b, FCDU u / b (w_l === 1), SIZE w_l / b (u ignored). */
export function frontierValue(mode, t, lodWeights) {
  if (mode === 'FCDU') return f1Utility(t) / f1Bytes(t);
  if (mode === 'SIZE') return f1Weight(lodWeights, t.lod) / f1Bytes(t); // [N27]
  const v = f1Weight(lodWeights, t.lod) * f1Utility(t);
  return mode === 'FCD' ? v / f1Bytes(t) : v;
}

/** Strict "a is issued before b" among frontier candidates: higher value, then lower LOD, then tile hash, then input. */
function frontierBefore(a, b) {
  if (a.v !== b.v) return a.v > b.v;
  if (a.lod !== b.lod) return a.lod < b.lod;
  if (a.h !== b.h) return a.h < b.h;
  return a.i < b.i;
}

/**
 * Dependency-frontier greedy order (FRV / FCD) of the whole pending list for the current scores: every tile's
 * pending objects form a chain in ascending LOD; repeatedly emit the best chain head (frontierBefore). With fixed
 * scores this equals issuing argmax over F(t) one object at a time (b_replay.pick_frontier), so the pump can keep
 * issuing from the head of the queue.
 */
function frontierOrder(mode, indexed, lodWeights) {
  const chains = new Map();
  for (const e of indexed) {
    e.h = f1Hash(e.t); e.lod = e.t.lod; e.i = e.input_index; e.v = frontierValue(mode, e.t, lodWeights);
    if (!chains.has(e.h)) chains.set(e.h, []);
    chains.get(e.h).push(e);
  }
  const heap = [];
  const up = (k) => {
    while (k > 0) { const p = (k - 1) >> 1; if (!frontierBefore(heap[k], heap[p])) break; [heap[k], heap[p]] = [heap[p], heap[k]]; k = p; }
  };
  const down = (k) => {
    for (;;) {
      const l = 2 * k + 1, r = l + 1; let m = k;
      if (l < heap.length && frontierBefore(heap[l], heap[m])) m = l;
      if (r < heap.length && frontierBefore(heap[r], heap[m])) m = r;
      if (m === k) return;
      [heap[k], heap[m]] = [heap[m], heap[k]]; k = m;
    }
  };
  for (const c of chains.values()) {
    c.sort((a, b) => (a.lod !== b.lod ? a.lod - b.lod : a.i - b.i));
    c.pos = 0;
    heap.push(c[0]); up(heap.length - 1);
  }
  const out = [];
  while (heap.length) {
    const top = heap[0];
    out.push(top);
    const c = chains.get(top.h);
    c.pos++;
    if (c.pos < c.length) { heap[0] = c[c.pos]; down(0); } else { const last = heap.pop(); if (heap.length) { heap[0] = last; down(0); } }
  }
  return out;
}

/**
 * In-place issuance sort for an F1 issue mode (mutates and returns `items`, like sortIssuanceOrder):
 *   WSPT  LOD ascending, then u / max(b, 1) descending, then tile hash, then input order;
 *   FRV   dependency-frontier greedy on w_l * u;
 *   FCD   dependency-frontier greedy on w_l * u / max(b, 1).
 * u = item.uScore (current V* score), b = item.bytes.
 */
export function sortIssueMode(mode, items, lodWeights) {
  if (!Array.isArray(lodWeights)) throw new Error('lodWeights required');
  const indexed = items.map((t, input_index) => ({ t, input_index }));
  let out;
  switch (mode) {
    case 'WSPT':
      out = indexed.map((e) => { e.d = f1Utility(e.t) / f1Bytes(e.t); e.h = f1Hash(e.t); return e; });
      out.sort((a, b) => {
        if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
        if (a.d !== b.d) return b.d - a.d;
        const c = strCmp(a.h, b.h);
        if (c) return c;
        return a.input_index - b.input_index;
      });
      break;
    case 'SIZEL': // [N27] layer lock, then 1 / max(b, 1) descending, then tile hash, then input order (u ignored)
      out = indexed.map((e) => { e.d = 1 / f1Bytes(e.t); e.h = f1Hash(e.t); return e; });
      out.sort((a, b) => {
        if (a.t.lod !== b.t.lod) return a.t.lod - b.t.lod;
        if (a.d !== b.d) return b.d - a.d;
        const c = strCmp(a.h, b.h);
        if (c) return c;
        return a.input_index - b.input_index;
      });
      break;
    case 'FRV':
    case 'FCD':
    case 'FCDU':
    case 'SIZE': // [N27]
      out = frontierOrder(mode, indexed, lodWeights);
      break;
    default:
      throw new Error(`unknown issue mode: ${mode}`);
  }
  for (let i = 0; i < out.length; i++) {
    items[i] = out[i].t;
    items[i].__input_index = out[i].input_index;
    items[i].__policy_sort_rank = i;
  }
  return items;
}
