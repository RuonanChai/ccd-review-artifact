# Scheduling policies: paper names, code names, flags and formulas

File references are relative to `scheduler/`. Every policy runs on the same sender. The policies differ only in the
order in which pending objects are issued, in the `sendOrder` each new stream carries, and in whether the pending
queue is re-scored when a new pose arrives.

## Common machinery

**Objects and admitted set.** An object is one incremental LOD layer l of one tile h. Layer l of a tile requires
layers 1..l-1 of the same tile, so every tile forms a chain of layers. The admitted set is locked by a reference
manifest: `reference_manifest_bonsai.json` lists all 39 Bonsai tiles at target LOD 6, which gives 222 present
objects and 37,028,512 bytes. `loadManifests()` in `server/server.js`, together with `buildObjectIndex()` and
`expandAdmitted()` in `js/sceneGeometry.mjs`, enforce this set. An absent layer is skipped and never replaced by
another layer. Every policy admits the full set and never cancels a stream, so all policies deliver the same bytes.
b_i is the object size in bytes; the size-aware orders use max(b_i, 1).

**Utility u_h** (`scoreUtility()` in `shared/utilityScoring.js`, called by `scoreForPose()` in `server/server.js`).
For camera position c, unit forward vector f and tile centre p_h, let d = |p_h - c| and dot = f . (p_h - c) / d.

    u_h = alpha * view + beta * 1 / (1 + d / D0),   view = dot if dot >= tau, else 0

The parameters are alpha = 0.7, beta = 0.3 and tau = 0.5 (`utilityParamsFromEnv()`). D0 is 80 for Bonsai
(`BONSAI_DEFAULT_DNORM` in `js/sceneGeometry.mjs`) and 273 for Outdoor. Bonsai tile centres come from
`gridTileCenter()`; Outdoor used measured tile centres. A missing pose or tile position yields u = 0.5, and the
fallback is logged.

**Layer weights w_l** (`LOD_WEIGHTS_BONSAI` in `shared/orderingContract.js`) are 0.5, 0.2, 0.15, 0.15, 0.06 and
0.04 for l = 1..6. The four-layer Outdoor scene uses the first four (`LOD_WEIGHTS_OUTDOOR`).

**Admission window K** (`createAdmissionPump()` in `server/admissionPump.js`, enabled by `SCHED_ADMISSION=pump`).
At most K objects are in flight: `fill()` shifts the head of the pending queue while fewer than K objects are in
flight. A slot is held from issue until the local `writer.close()` of the object's stream resolves
(`pushSingleTile()` in `server/server.js`). There is no batch barrier. A stream-quota failure puts the object back
at the head of the queue, with a backoff that starts at 2 ms and doubles up to 50 ms (`requeueBackoffMs()`).
K = 48 in the F2 and N1 studies and K in {16, 32, 48} in the M2 study (`SCHED_WINDOW_K`).

**First pose.** `pumpBuildItems()` builds every admitted object. The input order lists tiles by descending target
LOD and then ascending manifest distance, with each tile expanded to its layers 1..target. All objects are scored
with the first pose and sorted by the policy, the files are pre-read, and issuing starts.

**Re-scoring** (`--rescore`, `SCHED_RESCORE=1`; `rescorePass()` in `server/admissionPump.js`). On every new pose,
every pending object, meaning every object not yet issued, is re-scored with the latest pose, and the queue is
re-sorted with the policy's order. Streams that are already open keep their `sendOrder`, because live `sendOrder`
updates are off in all reported arms.

**sendOrder** is computed when an object is issued (`pushSingleTile()`), with Omega = 10,000, kappa = 1,000, and
Lmax = 6 for Bonsai or 4 for Outdoor (`computeSendOrder()` and `serialSendOrder()` in `shared/orderingContract.js`).

| Mapping | Flag or environment | sendOrder of object (h, l) |
|---|---|---|
| WTS-N | `SCHED_SCHEDULE_POLICY=WTS-N` | 0 |
| WTS-L | `SCHED_SCHEDULE_POLICY=WTS-L` | Omega * (Lmax - l) |
| WTS-V | `SCHED_SCHEDULE_POLICY=WTS-V` | Omega * (Lmax - l) + floor(kappa * clamp(u_h, 0, 1)) |
| issue-ranked | `--so-mode issue`, `SCHED_SO_MODE=issue` | Omega * (Lmax + 1) - issue_seq |

Under the issue-ranked mapping each issued object gets a `sendOrder` one below its predecessor's. The mappings
assume the WebTransport semantics in which a higher `sendOrder` is served earlier, so earlier selections are served
first. Every run used `@fails-components/webtransport` 1.5.3, which takes Number `sendOrder` values.

**Tie-breaks**

* Frontier orders (FCD, SIZE), `frontierBefore()`: higher value first, then lower LOD, then tile id in string
  order, then input order.
* Layer-locked size orders (WSPT, SIZEL), `sortIssueMode()`: LOD ascending, then value descending, then tile id,
  then input order.
* WTS-V issuance, `sortIssuanceOrder()`: LOD ascending, then u_h descending, then manifest distance ascending,
  then tile id, then input order.
* WTS-L issuance: LOD ascending, then tile id, then input order.
* WTS-N issuance: input order.

## Policy table

The harness flags translate one to one into server environment variables: `--policy` sets `SCHED_SCHEDULE_POLICY`,
`--issue-policy` sets `SCHED_ISSUE_POLICY`, `--rescore` sets `SCHED_RESCORE=1`, `--issue-mode` sets
`SCHED_ISSUE_MODE`, `--so-mode` sets `SCHED_SO_MODE`, `--window-h-s` sets `SCHED_WINDOW_H_S`,
`--freeze-at-onset` sets `SCHED_FREEZE_AT_ONSET=1`, and `--dnorm` sets `SCHED_DNORM`. Every arm below also runs
with `SCHED_ADMISSION=pump` and `SCHED_WINDOW_K=48` unless stated otherwise.

| Paper name | Code name | Flags | Issuance order of the pending queue | sendOrder | Re-score |
|---|---|---|---|---|---|
| CCD (cross-layer cost-density) | FCD | `--policy WTS-V --issue-policy WTS-V --rescore --issue-mode FCD --so-mode issue` | frontier greedy on w_l * u_h / max(b_i, 1) | issue-ranked | yes |
| Weighted size | SIZE | `--policy WTS-V --issue-policy WTS-V --issue-mode SIZE --so-mode issue` | frontier greedy on w_l / max(b_i, 1), u_h ignored | issue-ranked | no (pose-blind) |
| Layer size-only | SIZEL | `--policy WTS-V --issue-policy WTS-V --issue-mode SIZEL --so-mode issue` | layer lock, then 1 / max(b_i, 1) descending, u_h ignored | issue-ranked | no (pose-blind) |
| Layer cost-density | WSPT | `--policy WTS-V --issue-policy WTS-V --rescore --issue-mode WSPT --so-mode issue` | layer lock, then u_h / max(b_i, 1) descending | issue-ranked | yes |
| Viewport-layer | VA (WTS-V, no issue mode) | `--policy WTS-V --issue-policy WTS-V --rescore` | layer lock, then u_h descending | WTS-V | yes |
| LOD-first | L (WTS-L) | `--policy WTS-L --issue-policy WTS-L` | layer lock, then tile id | WTS-L | no |
| Plain WT | WTS-N | `--policy WTS-N --issue-policy WTS-N` | input order: tile by tile, layers 1..6 | 0 | no |
| Frozen | FCDF | FCD flags plus `--freeze-at-onset` | as CCD, re-scored once at motion onset and then frozen | issue-ranked | once |
| Budget | FCDB | FCD flags plus `--window-h-s 0.5` | as CCD, with the K window and a byte budget | issue-ranked | yes |

Scene flags: Bonsai uses `--dnorm 80`, the default of this server. Outdoor uses `--dnorm 273 --tile-geometry
measured` on the Outdoor server, which is not included. The Outdoor server imports the same
`shared/orderingContract.js` and `shared/utilityScoring.js`.

### Formulas and code locations

* **CCD / FCD.** `sortIssueMode('FCD', items, LOD_WEIGHTS_BONSAI)`, `frontierOrder()` and
  `frontierValue('FCD', ...)` in `shared/orderingContract.js`. Each tile's pending objects form a chain in
  ascending LOD, and only chain heads (the tile frontier) are eligible. The order repeatedly emits the chain head
  with the largest F_i = w_l * u_h / max(b_i, 1). With fixed scores this equals issuing argmax F over the frontier
  one object at a time, so the pump can always issue from the head of the queue. `f1Ordering.test.mjs` checks this
  equivalence (F1-17, F1-19). The `sendOrder` is issue-ranked (`serialSendOrder()`).
* **Weighted size / SIZE.** The same frontier order with F_i = w_l / max(b_i, 1) (`frontierValue('SIZE', ...)`).
  This equals FCD with u_h = 1 for every object (test N27-2).
* **Layer size-only / SIZEL.** `sortIssueMode('SIZEL', ...)`: LOD ascending, then 1 / max(b_i, 1) descending.
  This equals WSPT with u_h = 1 (test N27-3).
* **Layer cost-density / WSPT.** `sortIssueMode('WSPT', ...)`: LOD ascending, then u_h / max(b_i, 1) descending.
* **Viewport-layer / VA.** `sortIssuanceOrder('WTS-V', ...)` for issuance, and `computeSendOrder('WTS-V', l, u_h, Lmax)`
  with `utilityForSendOrder('WTS-V', tile)` for the `sendOrder`.
* **LOD-first / L.** `sortIssuanceOrder('WTS-L', ...)` and `computeSendOrder('WTS-L', l, 0, Lmax)`.
* **Plain WT / WTS-N.** `sortIssuanceOrder('WTS-N', ...)` keeps the input order, and `computeSendOrder('WTS-N', ...)`
  returns 0.
* **Frozen / FCDF** (`SCHED_FREEZE_AT_ONSET=1`, which requires the pump with re-scoring). The build pose is the
  anchor. The first later pose that differs from the anchor triggers exactly one `rescorePass()`
  (`freezeNow()` in `server/admissionPump.js`); after that the queue is never re-scored. A pose differs when the
  camera moved by more than 1e-3 world units or its forward vector turned by more than 0.25 degrees
  (`poseDiffersFromAnchor()` in `shared/orderingContract.js`). `server/freezeOnset.test.mjs` tests this rule.
* **Budget / FCDB** (`SCHED_WINDOW_H_S=0.5`). Besides the K window, `fill()` admits an object only while the
  in-flight bytes, meaning bytes issued but not yet locally closed, stay below
  B = max(262144, g * H) with H = 0.5 s (`byteBudget()` and `BUDGET_MIN_BYTES` in `server/p1Mechanisms.js`).
  Here g is the largest number of bytes whose local `close()` completed in any of the last three one-second
  windows. During the cold start (fewer than 8 completed objects, or less than 1 s since the first) B is infinite.
  An empty window always admits one object, and the 100 ms `pump_state` sampler re-fills because B can grow
  without a slot release.

## Window study (M2) arms

All five arms re-score (`--rescore`) and run at K in {16, 32, 48}.

| Arm | Flags | Meaning |
|---|---|---|
| A | `--policy WTS-L --issue-policy WTS-L` | tile issuance, equal priority inside a layer (LOD-first order) |
| B | `--policy WTS-V --issue-policy WTS-L` | banded priority only |
| C | `--policy WTS-L --issue-policy WTS-V` | viewport issuance only |
| D | `--policy WTS-V --issue-policy WTS-V` | both (viewport-layer) |
| FCD | `--policy WTS-V --issue-policy WTS-V --issue-mode FCD --so-mode issue` | CCD |

## Arms in the processed data that the paper does not use

FRV is frontier greedy on w_l * u_h without size, and FCDU is frontier greedy on u_h / b_i with equal weights.
Both appear in `f2_contrasts.csv` as attribution rows. FCDPL, the placebo, scores tile h with the utility of tile pi(h)
under a fixed pseudo-random permutation pi (`buildPlaceboPermutation()`). Live `sendOrder` updates (`SCHED_LIVE_SO`) and the oracle
(`SCHED_ORACLE`) belong to earlier studies.
