/**
 * Bonsai WebTransport tile server — v2 (P0-8).
 *
 * Ported from the legacy gs_baseline4 garden/bonsai/bicycle server and aligned with the outdoor
 * v2 server (the Outdoor server (not included)) so that the
 * WTS-N / WTS-L / WTS-V arms of the two scenes are comparable:
 *   - objects are the incremental layers of splat_data/bonsai/manifest.json:
 *       base = LOD 1, enh1 = LOD 2, ..., enh5 = LOD 6 (Lmax = 6); LOD l needs layers 1..l.
 *     The nested L1..L6 directories (L1 = full resolution, L6 = base) are NOT used.
 *     Absent layers (12 of 234 for bonsai) are skipped, never replaced by another layer.
 *   - the admitted set is locked by SCHED_REFERENCE_MANIFEST (default ../../reference_manifest_bonsai.json,
 *     all 39 tiles at target_lod 6); the server refuses to start without a valid one.
 *   - utility = scoreUtility (outdoor utilityScoring.js) with tilePos = bonsai grid centre and
 *     dnorm = SCHED_DNORM (bonsai default 80, about the scene diagonal).
 *   - issuance as outdoor legacy: poses processed serially per session; the first pose emits the
 *     whole locked set; sortIssuanceOrder; batches of 120 (initial) / 100 with an allSettled barrier
 *     and 2 / 10 ms delay; sendOrder = computeSendOrder(policy, lod, utility, 6) converted to the
 *     runtime type (BigInt on @fails-components 1.4.x, Number on 1.5.x).
 *   - per-run JSONL log (SCHED_RUN_LOG, outdoor runLog.js): server_start, pose, stream_open with the
 *     outdoor field names plus scene:'bonsai'.
 * Policies: WTS-N, WTS-L, WTS-V only (WTS-D / WTS-F use outdoor-scaled distances and are refused).
 * Admission (outdoor env names): SCHED_ADMISSION=legacy (default, the batched path above) or pump
 *   (continuous admission pump, admissionPump.js: window SCHED_WINDOW_K in-flight objects, no batch
 *   barrier, quota failures requeued at the head with 2..50 ms exponential backoff; SCHED_RESCORE=1
 *   re-scores and re-sorts the pending queue on every new pose). Every push failure is logged as
 *   stream_error in both modes. SCHED_BATCH_CAP is not implemented for bonsai: a non-zero value is refused.
 * [V2 P1] (v2_harness/the P1 log schema; all off by default, pure logic in p1Mechanisms.js):
 *   SCHED_ISSUE_POLICY  issuance order (sortIssuanceOrder) decoupled from the sendOrder source
 *                      (SCHED_SCHEDULE_POLICY); unset = SCHED_SCHEDULE_POLICY.
 *   SCHED_LIVE_SO=1     (pump + SCHED_RESCORE=1) after every re-score, recompute the sendOrder of every
 *                      opened stream that has not reached stream_written; call the setter only when it
 *                      changes; so_update with the readback.
 *   SCHED_ORACLE=1      (pump) score = max utility over the current pose and the pose message's future
 *                      poses with dt <= Delta (Delta rule in p1Mechanisms.oracleDeltaS).
 *   stream_written after writer.close(); pump_state every 100 ms (pump); pump_rescore.rank_changes.
 * [N27 garden] SCHED_SCENE=bonsai (default, everything above unchanged) | garden: splat_data/garden, default
 *   reference manifest ../../reference_manifest_garden.json (all 49 tiles at target_lod 6: 279 objects, 15 absent
 *   layers), Lmax 6, grid centres by the same rule (axis convention measured, gardenV2.test.mjs GA3), default D0
 *   125 (bbox diagonal 125.05 rounded, the bonsai rule), the bonsai 6-layer LOD weights. Every log line and
 *   event carries the selected scene (server_start.scene, tile_geometry '<scene>_grid', dnorm_source '<scene>_default').
 *   [N27 garden, coordinator decision] garden SCORES with MEASURED tile positions: the bbox centre of each tile's valid
 *   splat positions over all layers, from ../../tile_geometry_garden.json (make_tile_geometry.mjs; its source_sha256 must
 *   equal the scene manifest's): tile_geometry 'garden_measured', server_start adds tile_geometry_file / _sha256 /
 *   _version. SCHED_TILE_GEOMETRY other than unset or 'measured' is refused for garden. bonsai keeps the grid rule exactly.
 *   SCHED_VALIDATE_ONLY=1 loads and validates the scene and reference manifests (server_start is logged), then exits 0
 *   before any port is bound (offline smoke test).
 */
import { Http3Server } from '@fails-components/webtransport';
import fs from 'fs';
import crypto from 'crypto';
import path from 'path';
import { performance } from 'perf_hooks';
import { fileURLToPath } from 'url';
import { createAdmissionPump } from './admissionPump.js';
import { ORACLE_DT_SET, normalizePolicy, oracleDeltaS, scoreWithMode, createLiveSoRegistry, liveSoUpdate, byteBudget } from './p1Mechanisms.js';
import {
  MAPPING_CONTRACT_VERSION,
  OMEGA,
  computeSendOrder,
  sortIssuanceOrder,
  utilityForSendOrder,
  LOD_WEIGHTS_BONSAI,
  normalizeIssueMode,
  normalizeSoMode,
  normalizePlacebo,
  serialSendOrder,
  sortIssueMode,
  buildPlaceboPermutation,
  placeboPermDigest,
  poseDiffersFromAnchor, // [N27 B1]
} from './orderingContract.js';
import { scoreUtility, utilityParamsFromEnv } from '../shared/utilityScoring.js';
import { runLog, runLogEnabled, closeRunLog } from '../shared/runLog.js';
import {
  LOD_TO_LAYER,
  buildObjectIndex,
  expandAdmitted,
  gridTileCenter,
  sceneDiagonal,
  gsSceneProfile,
  measuredTileCenterFn,
  GS_DEFAULT_SCENE,
} from '../js/sceneGeometry.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
// [N27 garden] scene selected by SCHED_SCENE (bonsai | garden); unset = bonsai, the pre-N27 behaviour.
// Scene directory, scene manifest, default reference manifest, Lmax and default D0 all follow the scene.
const SCENE_PROFILE = gsSceneProfile((process.env.SCHED_SCENE ?? GS_DEFAULT_SCENE).trim());
if (!SCENE_PROFILE) {
  console.error(`❌ [${process.env.SCHED_SCENE}] unsupported SCHED_SCENE=${process.env.SCHED_SCENE} (bonsai, garden, train)`);
  process.exit(2);
}
const SCENE = SCENE_PROFILE.scene;
const LMAX = SCENE_PROFILE.lmax;

// ---- policy (refuse anything this port does not implement for the gs_baseline4 scenes) ----
const RAW_POLICY = (process.env.SCHED_SCHEDULE_POLICY || 'WTS-V').trim();
const SCHEDULE_POLICY = normalizePolicy(RAW_POLICY); // sendOrder source (transport layer)
if (!SCHEDULE_POLICY) {
  console.error(`❌ [${SCENE}] unsupported SCHED_SCHEDULE_POLICY=${RAW_POLICY} (WTS-N, WTS-L, WTS-V only)`);
  process.exit(2);
}
// [V2 P1] issuance order (application layer); unset = the schedule policy (pre-P1 behaviour)
const RAW_ISSUE_POLICY = (process.env.SCHED_ISSUE_POLICY || '').trim();
const ISSUE_POLICY = RAW_ISSUE_POLICY ? normalizePolicy(RAW_ISSUE_POLICY) : SCHEDULE_POLICY;
if (!ISSUE_POLICY) {
  console.error(`❌ [${SCENE}] unsupported SCHED_ISSUE_POLICY=${RAW_ISSUE_POLICY} (WTS-N, WTS-L, WTS-V only)`);
  process.exit(2);
}
const LIVE_SO = process.env.SCHED_LIVE_SO === '1'; // B: live sendOrder update of opened, not-yet-written streams
const ORACLE = process.env.SCHED_ORACLE === '1';   // oracle: score with the pose message's future poses
// bonsai: grid centres (axis convention measured from the splats, test A3); garden: measured bbox centres (gardenV2 GM*)
const MEASURED_GEOMETRY = SCENE_PROFILE.geometry === 'measured';
const TILE_GEOMETRY = MEASURED_GEOMETRY ? `${SCENE}_measured` : `${SCENE}_grid`;
if (MEASURED_GEOMETRY && process.env.SCHED_TILE_GEOMETRY != null && process.env.SCHED_TILE_GEOMETRY.trim().toLowerCase() !== 'measured') {
  console.error(`❌ [${SCENE}] SCHED_TILE_GEOMETRY=${process.env.SCHED_TILE_GEOMETRY} is not available for ${SCENE} (measured geometry only)`);
  process.exit(2);
}

// ---- scoring parameters: outdoor utilityParamsFromEnv with the scene D0 default (bonsai 80, garden 125) ----
const DNORM_SOURCE = process.env.SCHED_DNORM != null ? 'env' : `${SCENE}_default`;
const U_PARAMS = utilityParamsFromEnv({ ...process.env, SCHED_DNORM: process.env.SCHED_DNORM ?? String(SCENE_PROFILE.dnorm) });

// ---- runtime-aware sendOrder type (same rule as outdoor) ----
const WT_PKG_VERSION = (() => {
  try {
    return JSON.parse(fs.readFileSync(path.join(__dirname, 'node_modules/@fails-components/webtransport/package.json'), 'utf8')).version;
  } catch (_) { return 'unknown'; }
})();
const WT_SENDORDER_IS_NUMBER = /^1\.(5|[6-9])\./.test(WT_PKG_VERSION) || /^[2-9]\./.test(WT_PKG_VERSION);
const toRuntimeSendOrder = (v) => (WT_SENDORDER_IS_NUMBER ? Number(v) : BigInt(v));

const slog = (ev, fields = {}) => runLog(ev, { scene: SCENE, ...fields });

// ---- admission (outdoor env names and defaults) ----
const ADMISSION = (process.env.SCHED_ADMISSION || 'legacy').trim().toLowerCase(); // 'legacy' | 'pump'
const WINDOW_K = Number(process.env.SCHED_WINDOW_K || 64);                       // in-flight objects (pump)
const RESCORE = process.env.SCHED_RESCORE === '1';                               // re-score pending on new poses (pump)
const BATCH_CAP = Number(process.env.SCHED_BATCH_CAP || 0);                      // outdoor deviation; not implemented here
if (ADMISSION !== 'legacy' && ADMISSION !== 'pump') {
  console.error(`❌ [${SCENE}] unsupported SCHED_ADMISSION=${ADMISSION} (legacy, pump)`);
  process.exit(2);
}
if (ADMISSION === 'pump' && !(Number.isInteger(WINDOW_K) && WINDOW_K >= 1)) {
  console.error(`❌ [${SCENE}] invalid SCHED_WINDOW_K=${process.env.SCHED_WINDOW_K}`);
  process.exit(2);
}
if (BATCH_CAP !== 0) {
  console.error(`❌ [${SCENE}] SCHED_BATCH_CAP=${process.env.SCHED_BATCH_CAP} is not implemented for ${SCENE} (use 0 / unset)`);
  process.exit(2);
}
// [V2 P1] refuse arms that would silently be no-ops (mislabelled runs)
if ((LIVE_SO || ORACLE) && ADMISSION !== 'pump') {
  console.error(`❌ [${SCENE}] SCHED_LIVE_SO / SCHED_ORACLE require SCHED_ADMISSION=pump`);
  process.exit(2);
}
if (LIVE_SO && !RESCORE) {
  console.error(`❌ [${SCENE}] SCHED_LIVE_SO=1 requires SCHED_RESCORE=1 (updates run after every re-score)`);
  process.exit(2);
}
const PUMP_STATE_MS = 100; // pump_state sampling period (the P1 log schema)
const WINDOW_H_S = Number(process.env.SCHED_WINDOW_H_S || '0') || 0; // [V2 E1] C1 byte budget horizon (0 = off)
const FREEZE_AT_ONSET = process.env.SCHED_FREEZE_AT_ONSET === '1'; // [N27 B1] one re-score at motion onset, then frozen
if (FREEZE_AT_ONSET && !(ADMISSION === 'pump' && RESCORE && !LIVE_SO && !ORACLE)) {
  console.error(`❌ [${SCENE}] SCHED_FREEZE_AT_ONSET requires pump + SCHED_RESCORE=1 without LIVE_SO/ORACLE`);
  process.exit(2);
}
const SO_TIEBREAK = (process.env.SCHED_SO_TIEBREAK || 'none').toLowerCase(); // [V2 E1] 'issue' = L-fifo (outdoor rule)
const MAX_RETRIES = 2; // legacy quota retries inside pushSingleTile; the pump passes MAX_RETRIES to disable them
// [V3 F1] falsification arms (outdoor env names and rules; all off by default):
//   SCHED_ISSUE_MODE WSPT | FRV | FCD, SCHED_SO_MODE issue (sendOrder = OMEGA * (Lmax + 1) - issue_seq, Lmax = 6),
//   SCHED_PLACEBO perm (score tile h with the grid centre of pi(h)). Pump only; not combinable with live SO / oracle.
const ISSUE_MODE = normalizeIssueMode(process.env.SCHED_ISSUE_MODE);
const SO_MODE = normalizeSoMode(process.env.SCHED_SO_MODE);
const PLACEBO = normalizePlacebo(process.env.SCHED_PLACEBO);
const F1_ACTIVE = !!(ISSUE_MODE || SO_MODE || PLACEBO);
{
  let bad = null;
  if (ISSUE_MODE === null) bad = `unsupported SCHED_ISSUE_MODE=${process.env.SCHED_ISSUE_MODE} (WSPT, FRV, FCD, FCDU, SIZE, SIZEL)`;
  else if (SO_MODE === null) bad = `unsupported SCHED_SO_MODE=${process.env.SCHED_SO_MODE} (issue)`;
  else if (PLACEBO === null) bad = `unsupported SCHED_PLACEBO=${process.env.SCHED_PLACEBO} (perm)`;
  else if (F1_ACTIVE && ADMISSION !== 'pump') bad = 'SCHED_ISSUE_MODE / SCHED_SO_MODE / SCHED_PLACEBO require SCHED_ADMISSION=pump';
  else if (F1_ACTIVE && (LIVE_SO || ORACLE)) bad = 'SCHED_ISSUE_MODE / SCHED_SO_MODE / SCHED_PLACEBO cannot be combined with SCHED_LIVE_SO or SCHED_ORACLE';
  else if (SO_MODE && SO_TIEBREAK === 'issue') bad = 'SCHED_SO_MODE=issue and SCHED_SO_TIEBREAK=issue are exclusive';
  if (bad) { console.error(`❌ [${SCENE}] ${bad}`); process.exit(2); }
}
let PLACEBO_PERM = null; // Map tile_id -> pi(tile_id) over the locked admitted set (built in loadManifests)

// ---- optional E5 overhead log (only when SCHED_OVERHEAD_LOG is set; outdoor field names) ----
const OVERHEAD_LOG = process.env.SCHED_OVERHEAD_LOG || '';
function recordOverhead(event) {
  if (!OVERHEAD_LOG) return;
  try {
    fs.mkdirSync(path.dirname(OVERHEAD_LOG), { recursive: true });
    fs.appendFileSync(OVERHEAD_LOG, JSON.stringify({ t: Date.now(), policy: SCHEDULE_POLICY, scene: SCENE, ...event }) + '\n');
  } catch (e) {
    console.warn('⚠️ [E5] overhead log write failed:', e?.message || e);
  }
}

// ---- configuration ----
const PORT = parseInt(process.env.SCHED_WT_PORT || '8444', 10);
const CERTS = path.resolve(process.env.SCHED_CERT_DIR || path.join(__dirname, '../certs')); // TLS certificate directory (not distributed)
const CERT_PATH = path.join(CERTS, 'server.pem');
const KEY_PATH = path.join(CERTS, 'server-key.pem');
const FULLCHAIN = path.join(CERTS, 'fullchain.pem');
const SPLAT_ROOT = path.resolve(process.env.SCHED_SPLAT_ROOT || path.join(__dirname, '../splat_data'));
const SCENE_DIR = path.join(SPLAT_ROOT, SCENE);
const SCENE_MANIFEST_PATH = path.join(SCENE_DIR, 'manifest.json');
const REFERENCE_MANIFEST_PATH = path.resolve(process.env.SCHED_REFERENCE_MANIFEST || path.join(__dirname, `../reference_manifest_${SCENE}.json`));
const TILE_GEOMETRY_PATH = MEASURED_GEOMETRY ? path.join(__dirname, '..', SCENE_PROFILE.tileGeometryFile) : null; // [N27 garden]

const sha256 = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
function fatal(msg) {
  console.error(`❌ [${SCENE}] ${msg}`);
  process.exit(1);
}

// ---- load and validate scene + locked admitted set ----
let sceneManifest = null;
let objectIndex = null;
let fixedSelectionTiles = [];
const fixedTileTargetLodMap = new Map();
const tilePosCache = new Map();
let admittedMeanBytes = 0; // [V2 P1] oracle Delta: mean object bytes of the admitted set

function loadManifests() {
  if (!fs.existsSync(SCENE_MANIFEST_PATH)) fatal(`scene manifest not found: ${SCENE_MANIFEST_PATH}`);
  const sceneBytes = fs.readFileSync(SCENE_MANIFEST_PATH);
  sceneManifest = JSON.parse(sceneBytes.toString('utf8'));
  if (sceneManifest.scene !== SCENE) fatal(`scene manifest is not ${SCENE} (scene=${sceneManifest.scene})`);
  objectIndex = buildObjectIndex(sceneManifest);

  // every object must exist with size = splat_count * 32 (identity of the bytes we will send)
  let sceneBytesTotal = 0;
  const objLines = [];
  for (const [key, o] of [...objectIndex.entries()].sort()) {
    const fp = path.join(SCENE_DIR, o.url_suffix);
    let size;
    try { size = fs.statSync(fp).size; } catch (_) { fatal(`object file missing: ${fp}`); }
    if (size !== o.expected_bytes) fatal(`${key}: ${size} B on disk != splat_count*32 = ${o.expected_bytes} B`);
    o.bytes = size;
    sceneBytesTotal += size;
    objLines.push(`${key}:${size}`);
  }

  if (!fs.existsSync(REFERENCE_MANIFEST_PATH)) fatal(`reference manifest not found: ${REFERENCE_MANIFEST_PATH}`);
  const refBytes = fs.readFileSync(REFERENCE_MANIFEST_PATH);
  const ref = JSON.parse(refBytes.toString('utf8'));
  const items = Array.isArray(ref?.items) ? ref.items : [];
  if (!items.length) fatal('reference manifest has no items');
  if (ref.scene != null && ref.scene !== SCENE) fatal(`reference manifest scene=${ref.scene}, expected ${SCENE}`);
  // [N27 garden] measured tile positions: the committed geometry of exactly this scene manifest
  let measuredPos = null, tileGeomBytes = null, tileGeom = null;
  if (MEASURED_GEOMETRY) {
    if (!fs.existsSync(TILE_GEOMETRY_PATH)) fatal(`tile geometry not found: ${TILE_GEOMETRY_PATH}`);
    tileGeomBytes = fs.readFileSync(TILE_GEOMETRY_PATH);
    tileGeom = JSON.parse(tileGeomBytes.toString('utf8'));
    if (tileGeom.scene !== SCENE) fatal(`tile geometry scene=${tileGeom.scene}, expected ${SCENE}`);
    if (tileGeom.source_sha256 !== sha256(sceneBytes)) fatal(`tile geometry built from another scene manifest (source_sha256=${tileGeom.source_sha256})`);
    measuredPos = measuredTileCenterFn(tileGeom);
  }
  const seen = new Set();
  fixedSelectionTiles = items.map((x) => {
    const tl = Number(x.target_lod ?? x.lod);
    if (!Number.isInteger(tl) || tl < 1 || tl > LMAX) fatal(`${x.tile_id}: target_lod ${x.target_lod} outside 1..${LMAX}`);
    if (seen.has(x.tile_id)) fatal(`duplicate admitted tile ${x.tile_id}`);
    seen.add(x.tile_id);
    const pos = gridTileCenter(x.tile_id, sceneManifest);
    if (!pos) fatal(`${x.tile_id}: not a ${SCENE} grid tile`);
    if (!objectIndex.has(`${x.tile_id}:1`)) fatal(`${x.tile_id}: no base layer in scene manifest`);
    const mpos = measuredPos ? measuredPos(x.tile_id) : null; // [N27 garden] measured bbox centre replaces the grid centre
    if (measuredPos && !mpos) fatal(`${x.tile_id}: no measured position in ${TILE_GEOMETRY_PATH}`);
    tilePosCache.set(x.tile_id, mpos || pos);
    return { hash: x.tile_id, lod: tl, weight: Number(x.weight || 500), distance: Number(x.distance || 0) };
  });
  fixedTileTargetLodMap.clear();
  for (const t of fixedSelectionTiles) fixedTileTargetLodMap.set(t.hash, t.lod);
  const { present, absent } = expandAdmitted(fixedSelectionTiles.map((t) => ({ tile_id: t.hash, target_lod: t.lod })), objectIndex);
  const admittedBytes = present.reduce((a, k) => a + objectIndex.get(k).bytes, 0);
  console.log(`✅ [${SCENE}] locked reference manifest: ${fixedSelectionTiles.length} tiles, ${present.length} objects (${absent.length} absent layers), ${admittedBytes} B`);
  admittedMeanBytes = present.length ? admittedBytes / present.length : 0;
  if (PLACEBO) PLACEBO_PERM = buildPlaceboPermutation(fixedSelectionTiles.map((t) => t.hash)); // [V3 F1]
  slog('server_start', {
    issue_mode: ISSUE_MODE, so_mode: SO_MODE, placebo: PLACEBO, // [V3 F1]
    ...(PLACEBO_PERM ? { placebo_perm_n: PLACEBO_PERM.size, placebo_perm_sha256: placeboPermDigest(PLACEBO_PERM) } : {}),
    policy: SCHEDULE_POLICY, wt_version: WT_PKG_VERSION, sendorder_type: WT_SENDORDER_IS_NUMBER ? 'number' : 'bigint',
    admission: ADMISSION, window_k: WINDOW_K, rescore: RESCORE, batch_cap: BATCH_CAP,
    issue_policy: ISSUE_POLICY, live_so: LIVE_SO, oracle: ORACLE, oracle_dt_set: ORACLE_DT_SET,
    oracle_delta_scale: Number(process.env.SCHED_ORACLE_DELTA_SCALE || '1') || 1,
    window_h_s: WINDOW_H_S, freeze_at_onset: FREEZE_AT_ONSET, // [N27 B1]
    so_tiebreak: SO_TIEBREAK, m2_telemetry: M2_TELEMETRY_VERSION,
    tile_geometry: TILE_GEOMETRY, tile_geometry_env: process.env.SCHED_TILE_GEOMETRY ?? null,
    ...(MEASURED_GEOMETRY ? { tile_geometry_file: TILE_GEOMETRY_PATH, tile_geometry_sha256: sha256(tileGeomBytes), // [N27 garden]
      tile_geometry_version: tileGeom.version, tile_geometry_source_sha256: tileGeom.source_sha256 } : {}),
    pump_state_ms: ADMISSION === 'pump' ? PUMP_STATE_MS : null, oracle_mean_bytes: admittedMeanBytes,
    p1_module_sha256: sha256(fs.readFileSync(path.join(__dirname, 'p1Mechanisms.js'))),
    pump_module_sha256: sha256(fs.readFileSync(path.join(__dirname, 'admissionPump.js'))),
    u_params: U_PARAMS, dnorm_source: DNORM_SOURCE, mapping_contract: MAPPING_CONTRACT_VERSION, lmax: LMAX,
    lod_mapping: LOD_TO_LAYER, manifest_path: REFERENCE_MANIFEST_PATH, manifest_sha256: sha256(refBytes),
    manifest_items: fixedSelectionTiles.length, manifest_objects: present.length,
    manifest_objects_nominal: fixedSelectionTiles.reduce((a, t) => a + t.lod, 0), manifest_absent_objects: absent,
    manifest_bytes: admittedBytes, scene_manifest_path: SCENE_MANIFEST_PATH, scene_manifest_sha256: sha256(sceneBytes),
    scene_objects: objectIndex.size, scene_bytes: sceneBytesTotal,
    scene_objects_sha256: sha256(objLines.join('\n')), scene_diagonal: sceneDiagonal(sceneManifest.bounds),
    scene_bounds: sceneManifest.bounds, scene_grid: sceneManifest.grid, wt_port: PORT, splat_root: SPLAT_ROOT,
  });
}

function scoreForPose(cameraData, tilePos) {
  const r = scoreUtility(cameraData.cameraPos, cameraData.cameraForward, tilePos, U_PARAMS);
  r.pose_id = cameraData.id;
  return r;
}

// ---- [V2 P1] score modes, oracle Delta, live sendOrder registry ----
const BUILD_SCORE_MODE = ORACLE ? 'oracle' : 'first';                          // pump_build
const RESCORE_SCORE_MODE = ORACLE ? 'oracle' : (RESCORE ? 'latest' : 'first'); // pump_rescore
const sessionWrittenLog = new WeakMap(); // oracle goodput estimate: [[t_ms, bytes], ...] at stream_written
const sessionLiveSo = new WeakMap();     // B: createLiveSoRegistry() per session
function scoreTile(pose, hash, mode, deltaS) {
  if (PLACEBO) { // [V3 F1] u(pose, pi(h)): grid centre of the permuted tile
    const src = PLACEBO_PERM ? PLACEBO_PERM.get(hash) : null;
    if (src == null) throw new Error(`placebo: tile ${hash} not in the permutation`);
    const r = scoreWithMode((p) => scoreForPose(p, tilePosCache.get(src) || null), pose, mode, deltaS);
    r.placebo_src = src;
    return r;
  }
  const tilePos = tilePosCache.get(hash) || null;
  return scoreWithMode((p) => scoreForPose(p, tilePos), pose, mode, deltaS);
}
function sessionOracleDelta(session) {
  if (!ORACLE) return null;
  return oracleDeltaS({ windowK: WINDOW_K, meanBytes: admittedMeanBytes, writtenLog: sessionWrittenLog.get(session), now: performance.now() });
}
function noteStreamWritten(session, tile, bytes) {
  slog('stream_written', { hash: tile.hash, lod: tile.lod, bytes }); // FIN accepted (outdoor event)
  if (LIVE_SO) sessionLiveSo.get(session)?.written(`${tile.hash}:${tile.lod}`);
  if (ORACLE || WINDOW_H_S) { // goodput estimate for the oracle Delta and the [E1] byte budget
    const wl = sessionWrittenLog.get(session) || [];
    wl.push([performance.now(), bytes]);
    if (wl.length > 4000) wl.splice(0, wl.length - 4000);
    sessionWrittenLog.set(session, wl);
  }
}
function liveSendOrderUpdate(session, pose, deltaS) {
  const reg = sessionLiveSo.get(session);
  if (!reg || reg.size === 0) return;
  liveSoUpdate(reg, {
    nextSendOrder: (e) => {
      const sc = scoreTile(pose, e.hash, RESCORE_SCORE_MODE, deltaS);
      return computeSendOrder(SCHEDULE_POLICY, e.lod, utilityForSendOrder(SCHEDULE_POLICY, { uScore: sc.score, distance: e.distance }), LMAX);
    },
    apply: (e, v) => { e.stream.sendOrder = toRuntimeSendOrder(v); return String(e.stream.sendOrder); },
    poseId: pose.id,
    log: slog,
  });
}

async function readObject(tileId, lod) {
  const o = objectIndex.get(`${tileId}:${lod}`);
  if (!o) return null;
  try {
    return await fs.promises.readFile(path.join(SCENE_DIR, o.url_suffix));
  } catch (_) {
    return null;
  }
}

// ---- per-session state (outdoor names) ----
const sessionProcessCameraPromise = new WeakMap();
const sessionTileLodSetMap = new WeakMap();

function markDelivered(session, tile) {
  const tileLodSetMap = sessionTileLodSetMap.get(session) || new Map();
  sessionTileLodSetMap.set(session, tileLodSetMap);
  const s = tileLodSetMap.get(tile.hash) || new Set();
  s.add(tile.lod);
  tileLodSetMap.set(tile.hash, s);
}

// ---- [M2 m2] per-attempt pump telemetry (read-only; never alters queue order, window or sendOrder) ----
// pump_issue  : every shift of the pump (first attempt AND every re-issue) with its own pump sequence number and time,
//               the layer histogram of objects in flight after the shift and of the pending queue, and the score
//               snapshot (pose id) the object carries. Fixes the M1 finding that re-issue times were not logged.
// pump_settle : every settled push (slot release) with outcome and the in-flight layer histogram after release.
// m2_build_items: the full enqueued object list (key, bytes) once per session, so pending sets are reconstructable.
const M2_TELEMETRY_VERSION = 'm2-pump-telemetry-1';
const m2Inflight = new WeakMap(); // session -> Map(key -> lod)
const m2Hist = (lods) => { const h = new Array(LMAX).fill(0); for (const l of lods) if (l >= 1 && l <= LMAX) h[l - 1]++; return h; };
function m2OnIssue(session, it, st) {
  if (!runLogEnabled()) return;
  const m = m2Inflight.get(session) || new Map(); m2Inflight.set(session, m);
  m.set(`${it.hash}:${it.lod}`, it.lod);
  it.__m2_attempts = (it.__m2_attempts || 0) + 1;
  slog('pump_issue', { hash: it.hash, lod: it.lod, pump_seq: st.issued, attempt_n: it.__m2_attempts, first_attempt: it.__m2_attempts === 1,
    issue_seq: it.issue_seq ?? null, score_pose_id: it.__score?.pose_id ?? null, u_score: it.uScore ?? null,
    latest_pose_id: st.latestPose?.id ?? null, inflight_after: st.inflight, inflight_by_lod: m2Hist(m.values()),
    queue_len: st.queue.length, queue_by_lod: m2Hist(st.queue.map((q) => q.lod)) });
}
function m2OnSettle(session, it, ok, st) {
  if (!runLogEnabled()) return;
  const m = m2Inflight.get(session) || new Map(); m2Inflight.set(session, m);
  m.delete(`${it.hash}:${it.lod}`);
  slog('pump_settle', { hash: it.hash, lod: it.lod, ok, fail_reason: ok ? null : (it.__fail_reason ?? 'other'), attempt_n: it.__m2_attempts ?? null,
    inflight_after: st.inflight, inflight_by_lod: m2Hist(m.values()), queue_len: st.queue.length });
}

// ---- continuous admission pump (SCHED_ADMISSION=pump) ----
// Object set and initial order equal the legacy initial load (high target LOD, then manifest
// distance; each tile expands to its present layers 1..target; sortIssuanceOrder).
function pumpBuildItems(cameraData, session) {
  const sortedTiles = [...fixedSelectionTiles].sort((a, b) => (a.lod !== b.lod ? b.lod - a.lod : a.distance - b.distance));
  const deltaS = sessionOracleDelta(session);
  const items = [];
  for (const t of sortedTiles) {
    const __score = scoreTile(cameraData, t.hash, BUILD_SCORE_MODE, deltaS);
    for (let lod = 1; lod <= t.lod; lod++) {
      const o = objectIndex.get(`${t.hash}:${lod}`);
      if (!o) continue; // absent layer: skipped, as in the legacy path
      items.push({ hash: t.hash, lod, weight: t.weight, distance: t.distance, targetLod: t.lod, uScore: __score.score, __score,
        bytes: o.bytes });
    }
  }
  if (runLogEnabled()) slog('m2_build_items', { pose_id: cameraData.id, n: items.length, items: items.map((it) => [it.hash, it.lod, it.bytes]) }); // [M2]
  return items;
}
const pump = ADMISSION === 'pump' ? createAdmissionPump({
  windowK: WINDOW_K,
  rescore: RESCORE,
  ...(FREEZE_AT_ONSET ? { freezeAtOnset: poseDiffersFromAnchor } : {}), // [N27 B1]
  buildItems: pumpBuildItems,
  sortItems: (items) => sortIssuanceOrder(ISSUE_POLICY, items), // [V2 P1] issuance order = ISSUE_POLICY
  // [V3 F1] SCHED_ISSUE_MODE replaces the issuance sort (item.bytes is set at build, before the first sort)
  ...(ISSUE_MODE ? { sortItems: (items) => sortIssueMode(ISSUE_MODE, items, LOD_WEIGHTS_BONSAI) } : {}), // 6-layer weights, garden = bonsai
  prepareRescore: (session) => sessionOracleDelta(session),
  rescoreItem: (it, pose, deltaS) => { it.__score = scoreTile(pose, it.hash, RESCORE_SCORE_MODE, deltaS); it.uScore = it.__score.score; },
  onRescore: LIVE_SO ? (session, pose, deltaS) => liveSendOrderUpdate(session, pose, deltaS) : null,
  stateIntervalMs: PUMP_STATE_MS,
  budgetBytes: WINDOW_H_S ? (session) => byteBudget({ hS: WINDOW_H_S, writtenLog: sessionWrittenLog.get(session), now: performance.now() }) : null,
  preload: (items) => Promise.allSettled(items.map((it) => readObject(it.hash, it.lod))),
  push: (session, it) => pushSingleTile(session, it, MAX_RETRIES), // retries disabled: the pump requeues instead
  onDelivered: markDelivered,
  onIssue: m2OnIssue,   // [M2 m2] telemetry only
  onSettle: m2OnSettle, // [M2 m2] telemetry only
  log: slog,
  now: () => performance.now(),
}) : null;

function scheduleProcessCameraData(cameraData, session) {
  if (runLogEnabled()) {
    const f = cameraData.cameraForward, cp = cameraData.cameraPos;
    slog('pose', { pose_id: cameraData.id, cameraPos: cp ?? null, cameraForward: f ?? null,
      forward_present: Array.isArray(f), forward_norm: Array.isArray(f) ? Math.hypot(f[0] ?? 0, f[1] ?? 0, f[2] ?? 0) : null,
      forward_finite: Array.isArray(f) && f.slice(0, 3).every(Number.isFinite), resource: cameraData.resource ?? null,
      future_n: Array.isArray(cameraData.future) ? cameraData.future.length : 0, future_t0: cameraData.future_t0 ?? null,
      ...(ORACLE ? { future: cameraData.future ?? null } : {}) }); // oracle arm: future poses kept for score recomputation
  }
  if (cameraData.resource != null && cameraData.resource !== SCENE) {
    console.warn(`⚠️ [${SCENE}] pose ${cameraData.id} for resource=${cameraData.resource} ignored`);
    return Promise.resolve();
  }
  if (pump) { pump.onPose(cameraData, session); return Promise.resolve(); } // never rejects (pump_exception)
  const prev = sessionProcessCameraPromise.get(session) || Promise.resolve();
  const next = prev.then(() => processCameraData(cameraData, session)).catch((e) => console.error('❌ processCameraData error:', e));
  sessionProcessCameraPromise.set(session, next);
  return next;
}

async function processCameraData(cameraData, session) {
  const myId = cameraData.id;
  const tSched0 = performance.now();
  // outdoor legacy: high target LOD first, then static manifest distance; each tile expands 1..target
  const sortedTiles = [...fixedSelectionTiles].sort((a, b) => (a.lod !== b.lod ? b.lod - a.lod : a.distance - b.distance));
  const tileLodSetMap = sessionTileLodSetMap.get(session) || new Map();
  sessionTileLodSetMap.set(session, tileLodSetMap);
  const totalPushedTiles = Array.from(tileLodSetMap.values()).reduce((sum, s) => sum + s.size, 0);
  const isInitialLoad = totalPushedTiles < 100;

  const requiredTiles = [];
  for (const t of sortedTiles) {
    const prevLodSet = tileLodSetMap.get(t.hash) || new Set();
    const missing = [];
    for (let lod = 1; lod <= t.lod; lod++) {
      if (!prevLodSet.has(lod) && objectIndex.has(`${t.hash}:${lod}`)) missing.push(lod);
    }
    if (!missing.length) continue;
    const __score = scoreForPose(cameraData, tilePosCache.get(t.hash) || null);
    __score.score_mode = isInitialLoad ? 'first' : 'latest';
    for (const lod of missing) {
      requiredTiles.push({ hash: t.hash, lod, weight: t.weight, distance: t.distance, targetLod: t.lod,
        uScore: __score.score, __score });
    }
  }

  sortIssuanceOrder(ISSUE_POLICY, requiredTiles); // [V2 P1] issuance order = ISSUE_POLICY (default: SCHEDULE_POLICY)
  recordOverhead({ kind: 'schedule', schedule_ms: performance.now() - tSched0, candidates: requiredTiles.length, request_id: myId });
  if (!requiredTiles.length) return;

  const CONCURRENT_BATCH_SIZE = isInitialLoad ? 120 : 100;
  const BATCH_DELAY_MS = isInitialLoad ? 2 : 10;
  console.log(`📋 [${SCENE}] pose ${myId}: ${requiredTiles.length} objects, initial=${isInitialLoad}, batch=${CONCURRENT_BATCH_SIZE}`);

  if (isInitialLoad) {
    await Promise.allSettled(requiredTiles.map((t) => readObject(t.hash, t.lod)));
  }
  let totalPushed = 0;
  const totalBatches = Math.ceil(requiredTiles.length / CONCURRENT_BATCH_SIZE);
  for (let start = 0; start < requiredTiles.length; start += CONCURRENT_BATCH_SIZE) {
    const batch = requiredTiles.slice(start, start + CONCURRENT_BATCH_SIZE);
    const batchNum = Math.floor(start / CONCURRENT_BATCH_SIZE) + 1;
    const results = await Promise.allSettled(batch.map(async (tile) => {
      try {
        const ok = await pushSingleTile(session, { ...tile });
        if (ok) {
          const s = tileLodSetMap.get(tile.hash) || new Set();
          s.add(tile.lod);
          tileLodSetMap.set(tile.hash, s);
        }
        return ok;
      } catch (_) {
        return false;
      }
    }));
    const ok = results.filter((r) => r.status === 'fulfilled' && r.value).length;
    totalPushed += ok;
    console.log(`📤 [${SCENE}] batch ${batchNum}/${totalBatches}: ${ok}/${batch.length} (${totalPushed}/${requiredTiles.length})`);
    if (batchNum < totalBatches) await new Promise((r) => setTimeout(r, BATCH_DELAY_MS));
  }
}

async function pushSingleTile(session, tile, retryCount = 0) {
  let streamOpened = false;
  const maxAllowedLod = fixedTileTargetLodMap.get(tile.hash);
  if (maxAllowedLod == null || tile.lod < 1 || tile.lod > maxAllowedLod) return false;
  const data = await readObject(tile.hash, tile.lod);
  if (!data) {
    console.error(`❌ [${SCENE}] failed to read ${tile.hash} L${tile.lod}`);
    return false;
  }
  try {
    const isClosed = await Promise.race([Promise.resolve(session.closed), new Promise((r) => setTimeout(() => r(false), 1))]);
    if (isClosed) return false;
  } catch (_) { /* continue */ }
  try {
    const util = utilityForSendOrder(SCHEDULE_POLICY, tile);
    let soVal = computeSendOrder(SCHEDULE_POLICY, tile.lod, util, LMAX);
    if (SO_TIEBREAK === 'issue' && tile.issue_seq != null) soVal += Math.max(0, OMEGA - 1 - tile.issue_seq); // [E1] L-fifo
    if (SO_MODE === 'issue') soVal = serialSendOrder(tile.issue_seq, LMAX); // [V3 F1] serial in issue order
    const sendOrder = toRuntimeSendOrder(soVal);
    const stream = await session.createUnidirectionalStream({ sendOrder, sendGroup: null });
    if (!stream) {
      slog('stream_error', { hash: tile.hash, lod: tile.lod, retry: retryCount, stream_opened: false, msg: 'createUnidirectionalStream returned no stream' });
      return false;
    }
    streamOpened = true;
    if (LIVE_SO) { // [V2 P1] B registry: opened, not yet stream_written
      const reg = sessionLiveSo.get(session) || createLiveSoRegistry();
      sessionLiveSo.set(session, reg);
      reg.open(`${tile.hash}:${tile.lod}`, { stream, so: Number(sendOrder), hash: tile.hash, lod: tile.lod, distance: tile.distance });
    }
    if (runLogEnabled()) {
      const sc = tile.__score || {};
      slog('stream_open', {
        hash: tile.hash, lod: tile.lod, layer: LOD_TO_LAYER[tile.lod], policy: SCHEDULE_POLICY,
        u_score: tile.uScore ?? 0.5, fallback_used: sc.fallback_used ?? null, fallback_reason: sc.fallback_reason ?? null,
        score_pose_id: sc.pose_id ?? null, dot: sc.dot ?? null, dist_world: sc.dist ?? null,
        issue_seq: tile.issue_seq ?? null, reissue_seq: tile.reissue_seq ?? null, t_issue_ms: tile.t_issue_ms ?? null,
        issue_policy: ISSUE_POLICY, score_mode: sc.score_mode ?? null,
        oracle_delta_s: sc.oracle_delta_s ?? null, oracle_used_dt: sc.oracle_used_dt ?? null,
        utility: util, sendOrder_computed: Number(sendOrder), sendOrder_readback: String(stream.sendOrder),
        bytes: data.length,
        ...(F1_ACTIVE ? { issue_mode: ISSUE_MODE, so_mode: SO_MODE, placebo: PLACEBO, placebo_src: sc.placebo_src ?? null } : {}), // [V3 F1]
      });
    }
    const writer = stream.getWriter();
    const header = JSON.stringify({ hash: tile.hash, lod: tile.lod, layer: LOD_TO_LAYER[tile.lod], weight: tile.weight,
      size: data.length, resource: SCENE }) + '\n';
    await writer.write(new TextEncoder().encode(header));
    await writer.write(data);
    await writer.close();
    noteStreamWritten(session, tile, data.length); // [V2 P1] stream_written (outdoor event) after close
    return true;
  } catch (e) {
    const msg = e?.message || String(e);
    if (LIVE_SO) sessionLiveSo.get(session)?.drop(`${tile.hash}:${tile.lod}`);
    // every failure is logged, in legacy and pump mode (outdoor field names)
    slog('stream_error', { hash: tile.hash, lod: tile.lod, retry: retryCount, stream_opened: streamOpened, msg: msg.slice(0, 200) });
    if (msg.includes('Session') || msg.includes('closed') || msg.includes('Connection lost')) return false;
    if (msg.includes('No streams available')) tile.__fail_reason = 'quota'; // the pump requeues instead of dropping
    if (msg.includes('No streams available') && retryCount < MAX_RETRIES) {
      await new Promise((r) => setTimeout(r, 50 * (retryCount + 1)));
      return pushSingleTile(session, tile, retryCount + 1);
    }
    if (retryCount === 0) console.error(`❌ [${SCENE}] push ${tile.hash} L${tile.lod}: ${msg}`);
    return false;
  }
}

function handleBidirectionalStream(session, stream) {
  (async () => {
    const reader = stream.readable.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    const onLine = (line) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      let cameraData;
      try {
        cameraData = JSON.parse(trimmed);
      } catch (e) {
        console.error(`❌ [${SCENE}] pose JSON parse error:`, trimmed.slice(0, 100));
        return;
      }
      recordOverhead({ kind: 'pose', pose_bytes: Buffer.byteLength(trimmed, 'utf8'), request_id: cameraData.id });
      scheduleProcessCameraData(cameraData, session);
    };
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          if (buffer.trim()) onLine(buffer);
          break;
        }
        if (!value) continue;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) onLine(line);
      }
    } catch (e) {
      console.error(`❌ [${SCENE}] bidi read:`, e?.message || e);
    }
  })();
}

if (!fs.existsSync(KEY_PATH) || !(fs.existsSync(FULLCHAIN) || fs.existsSync(CERT_PATH))) fatal(`certificate not found under ${CERTS}`);
loadManifests();
if (process.env.SCHED_VALIDATE_ONLY === '1') { // [N27 garden] offline smoke test: manifests validated, no port bound
  console.log(`✅ [${SCENE}] SCHED_VALIDATE_ONLY=1: scene and reference manifests valid (dnorm=${U_PARAMS.dnorm}, lmax=${LMAX}); exiting before bind`);
  await closeRunLog();
  process.exit(0);
}

const wt = new Http3Server({
  port: PORT,
  host: '0.0.0.0',
  cert: fs.readFileSync(fs.existsSync(FULLCHAIN) ? FULLCHAIN : CERT_PATH, 'utf8'),
  privKey: fs.readFileSync(KEY_PATH, 'utf8'),
  secret: `gs-baseline4-${SCENE}-v2`,
  path: '/wt',
});
try {
  wt.startServer();
} catch (e) {
  fatal(`failed to start: ${e?.message || e}`);
}
// "WebTransport Tile Server running" is the readiness marker the v2 harness waits for.
console.log(`🚀 WebTransport Tile Server running on port ${PORT} (scene=${SCENE}, policy=${SCHEDULE_POLICY}, issue=${ISSUE_POLICY}, admission=${ADMISSION}${pump ? ` K=${WINDOW_K} rescore=${RESCORE} live_so=${LIVE_SO} oracle=${ORACLE}` : ''}, wt=${WT_PKG_VERSION}, sendOrder=${WT_SENDORDER_IS_NUMBER ? 'number' : 'bigint'}, dnorm=${U_PARAMS.dnorm})`);
console.log(`📁 Assets: ${SCENE_DIR}`);

(async () => {
  try {
    const sessionStream = await wt.sessionStream('/wt');
    const reader = sessionStream.getReader();
    while (true) {
      const { done, value: session } = await reader.read();
      if (done) break;
      sessionTileLodSetMap.set(session, new Map());
      await session.ready;
      console.log(`✅ [${SCENE}] session ready`);
      session.closed.then(() => console.log(`🔴 [${SCENE}] session closed`)).catch(() => {});
      // Push only after the first pose (client arms its accept loop before the camera sender).
      if (!session.incomingBidirectionalStreams) {
        console.error(`❌ [${SCENE}] session without incomingBidirectionalStreams`);
        continue;
      }
      (async () => {
        const bidi = session.incomingBidirectionalStreams.getReader();
        try {
          while (true) {
            const { value: stream, done } = await bidi.read();
            if (done) break;
            if (stream) handleBidirectionalStream(session, stream);
          }
        } catch (e) {
          console.error(`❌ [${SCENE}] bidi reader:`, e?.message || e);
        }
      })();
    }
  } catch (e) {
    console.error(`❌ [${SCENE}] session stream error:`, e);
  }
})();
