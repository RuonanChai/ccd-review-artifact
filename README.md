# Code and processed data for "Same Bytes, Different Progress" (review version)

This package contains the sender scheduling code used in the experiments, the frozen statistics and plotting
scripts, and anonymized trajectory-level processed data. It reproduces the paper's tables, figures and statistics
offline from the processed data. Browser runs cannot be replayed from this package; Section 5 explains why.
`POLICIES.md` maps each policy name in the paper to its code name, flags and formula. Version: see `VERSION`.

## 1. Dependencies

* Python 3.12 with the exact versions in `requirements.txt`:
  `numpy==2.4.3`, `pandas==3.0.1`, `scipy==1.18.1`, `matplotlib==3.10.8`, `pillow==12.1.1`.
  ```
  python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
  pip install -r requirements.txt
  ```
* Node.js 20 or newer for the scheduler unit tests (verified with Node.js 24.18). The tests need no npm packages.
  Running the WebTransport server itself also needs `npm install` in `scheduler/`. That installs
  `@fails-components/webtransport` and `@fails-components/webtransport-transport-http3-quiche`, both pinned to 1.5.3,
  the version used in every run. Their licenses (BSD-3-Clause) ship with the npm packages.
* Optional: the Arial font, so that figures match the paper's typography. Set `ARIAL_DIR` to a folder containing
  `arial.ttf`. Without Arial the figures fall back to DejaVu Sans with a warning; the data and layout stay the same.
* The manuscript figures were drawn with Python 3.12.3, matplotlib 3.6.3, numpy 1.26.4, scipy 1.11.4, pandas 3.0.1
  and Pillow 10.2.0 (Ubuntu 24.04 packages). With that toolchain and Arial, the figure PDFs and the Table 3 and
  Table 4 sources that this package regenerates are byte-identical to the manuscript's. With `requirements.txt`
  the table sources are identical up to line endings (Windows writes CRLF), and the figures show the same data
  but differ from the manuscript's PDFs in rendering details.

## 2. One reproduction command

```
python reproduce.py
```

The command runs offline and writes only to `repro_output/` and `paper/` inside this folder.
It runs the scheduler unit tests and recomputes every number listed in Section 3. It then regenerates the paper
figures and Tables 3 and 4, prints PASS or FAIL per check, and exits with 0 only if every check passes.
`--no-figures` skips plotting, and `--no-node` skips the Node.js tests. `REPRO_CHECK.md` records the result of
running this command on a fresh copy of the package.

## 3. Expected values and tolerances

All gains are paired by trajectory: baseline LPIPS minus CCD LPIPS, so a positive value favors CCD. Intervals are
two-sided 95% t intervals over trajectories. A printed paper value must match the recomputed value to within its
rounding half-width (5e-5 for four decimals, 0.05 s for one decimal). Each recomputed table must also equal the
frozen output distributed in `data/` to within 1e-9. `expected_values.json` holds every expected value.

**Table 3, preregistered CCD gains** (`data/figure_inputs/f2_contrasts.csv`, family H1; 12 trajectories per scene)

| Scene | vs. LOD-first | vs. Viewport-layer | vs. Layer cost-density |
|---|---|---|---|
| Outdoor | 0.0299 [0.0221, 0.0377] | 0.0154 [0.0095, 0.0213] | 0.0143 [0.0088, 0.0199] |
| Bonsai | 0.0156 [0.0141, 0.0171] | 0.0266 [0.0238, 0.0294] | 0.0114 [0.0100, 0.0127] |

Holm-adjusted p values are below 3e-4 for all six gains. CCD wins on 12, 11 and 11 of 12 Outdoor trajectories and
on 12 of 12 Bonsai trajectories. Seconds earlier to first reach LPIPS <= 0.05: Outdoor 6.9, 4.4 and 4.1, Bonsai
1.6, 2.9 and 1.1.

**Window figure (Fig. 4)** (`data/m2_derived/mechanism/run_mechanism.csv`; 10 primary trajectories)

* D(K) = Y_D - Y_C - Y_B + Y_A. It measures the extra LPIPS that viewport issuance adds under banded rather than
  equal priorities. D(48) = 0.0057 [0.0037, 0.0077].
* D(48) - D(16) = 0.0067 [0.0036, 0.0099].
* The plotted series (B-A, C-A, D-A, A-FCD and D-FCD for each K) are written to `repro_output/m2_window.csv`.

**Ablation (Fig. 5)** (`data/figure_inputs/n27_contrasts.csv`; 12 trajectories per scene; positive = the
ingredient helps). LPIPS gain [95% CI]; seconds earlier to LPIPS <= 0.05 in parentheses.

| Row (contrast) | Outdoor | Bonsai |
|---|---|---|
| View, across layers (Weighted size minus CCD) | 0.0143 [0.0109, 0.0178] (2.25 s) | 0.0008 [0.0002, 0.0014] (0.17 s) |
| View, inside lock (Layer size-only minus Layer cost-density) | 0.0064 [0.0054, 0.0074] (0.83 s) | 0.0001 [-0.0003, 0.0006] (0.00 s) |
| Lock released (Layer size-only minus Weighted size) | 0.0064 [0.0029, 0.0099] (2.67 s) | 0.0107 [0.0090, 0.0124] (0.92 s) |
| Live refresh (Frozen minus CCD) | 0.0027 [0.0010, 0.0043] (-0.08 s) | 0.0002 [-0.0004, 0.0008] (0.00 s) |
| Byte budget (CCD minus Budget) | 0.0017 [0.0007, 0.0028] (0.00 s) | 0.0003 [-0.0013, 0.0018] (0.08 s) |

`reproduce.py` also checks all 70 rows of `n27_contrasts.csv`, including p values, Holm adjustment and decision
labels. It also checks the time-to-quality contrasts and the guarded-versus-timer capture tables of the window study.

## 4. Script map for figures and tables

| Paper item | Plotting or table script | Inputs (`data/`) | Producer of the inputs |
|---|---|---|---|
| Fig. 1, architecture | `plotting/plot_fig01_architecture.py` | none (diagram) | none |
| Fig. 2, workload | `plotting/plot_fig02_workload.py` | `figure_inputs/scene_objects.csv` | object sizes from the scene manifests |
| Fig. 3, reversal and fluid model | `plotting/plot_fig03_reversal.py` | `f2_contrasts.csv`, `f1_contrasts.csv`, `c1_contrasts.csv`, `cmd14_model_sweep.csv` | `analysis/f2_analyze.py` (F2 rows); earlier studies and the fluid model (aggregates only) |
| Fig. 4, window intervention | `plotting/plot_fig04_window.py` | `m2_derived/mechanism/run_mechanism.csv`, `trajectory_contrasts.csv` | `analysis/m2_window_contrasts.py` recomputes every plotted value |
| Fig. 5, ablation | `plotting/plot_fig05_ablation.py` | `figure_inputs/n27_contrasts.csv` | `analysis/n27_stats.py` |
| Table 3 | `plotting/make_tables.py` writes `tab_primary.tex` | `f2_contrasts.csv`, `f2_per_seed_lpips.csv`, `f2_time_to_quality_contrasts.csv` | `analysis/f2_analyze.py`, `analysis/f2_h1_from_trajectories.py`, `analysis/f2_time_to_quality.py` |
| Fig. 6, gain per checkpoint | `plotting/plot_fig06_primary.py` | `figure_inputs/cmd14_checkpoint_gain.csv` | aggregate over the F2 trajectories (producer not included) |
| Fig. 7, matched frames | `plotting/plot_fig07_frames.py` | archived frame captures (not distributed) | none; the script is included for its rules |
| Fig. 8, issued share over time | `plotting/plot_fig08_queue.py` | `n27_mech_timeline.csv`, `n27_checkpoints.csv` | `analysis/n27_mech.py`, `analysis/n27_stats.py` |
| Table 4, Plain WT bridge | `plotting/bridge_table.py` writes `tab_bridge.tex` | `figure_inputs/bridge_per_trial.csv` | per-trial bridge endpoints |
| Artifact-only wire figure | `plotting/plot_extra_wire.py` | `run_mechanism.csv`, `m2_wire_order_runs.csv` | `analysis/m2_wire_order.py` (needs the NetLogs, Section 5) |

`plotting/regenerate_all.py` runs every script above. `make_tables.py` also writes two legacy cross-device tables
from `cmd14_crossdevice_cells.csv`, `cmd14_headed_regime.csv` and `cmd15_ttq.csv`. Figure numbers follow the
current manuscript. Other analysis outputs: `n27_mech.csv` and `n27_mech_extra.csv` hold the queue and commitment
numbers quoted in the text. `n27_order_concordance.csv` holds the Kendall tau values between issue orders, and
`n27_trace_turns.csv` the turn statistics of the trajectories.

## 5. Resource limits and what cannot be replayed

* Physical runs need Chrome (version 159 in the experiments) with WebGL and a GPU. They also need the WebTransport
  server of `scheduler/` with a TLS certificate, network shaping (10 Mb/s for Bonsai, 100 Mb/s for Outdoor), the
  3D Gaussian splatting viewer, and the experiment harness. The viewer and the harness are not included.
  `scheduler/client_reference/v2Instrument.js` is the viewer's capture instrumentation, included for reference only.
* The Outdoor scene is a private capture. No splats, tiles, images, tile coordinates or other geolocatable material
  are included, and its tile identifiers are replaced by neutral ones. The Outdoor runs used a sibling server that
  imports the same `shared/orderingContract.js` and `shared/utilityScoring.js`. That server is not included
  because it carries the private scene's tile addressing.
* Bonsai is public. Download the bonsai capture of the Mip-NeRF 360 dataset from its public release and train
  3D Gaussian splatting on it, or use a published pretrained bonsai model. Convert the result to the 32-byte
  `.splat` layout: position 3 x float32, scale 3 x float32, RGBA 4 x uint8, rotation 4 x uint8. Then tile it with
  `python tiling/generate_splat_20lod.py <path>/bonsai/bonsai.splat -o <out>` and serve `<out>/bonsai_20lod` as
  `splat_data/bonsai`. The experiments used an input of 37,028,512 bytes (1,157,141 splats) with SHA-256
  `42b687ad9d4ab9f7332cb0df84b1b4552a64cb0619c2b8e19817fdb3acd5fbfc`. From that input the tiling script reproduces
  the served scene exactly: `python tiling/check_tiling.py <out>/bonsai_20lod` compares the manifest with
  `scheduler/expected/bonsai_scene_manifest.json` and all 222 tile files with `tiling/bonsai_tile_sha256.csv`.
  The manifest bytes also match when the script runs on Windows, which writes CRLF line endings. A different
  conversion gives different tiles, so absolute numbers will differ.
* Raw Chrome NetLogs, raw run directories, server logs and screenshots are not distributed. The extractors
  `analysis/n27_mech.py`, `n27_mech_extra.py`, `n27_order_concordance.py`, `m2_wire_order.py` and
  `f2_analyze.py` are included to document the definitions. They need those raw files. Their outputs ship in
  `data/`.
* `traces/generate_*_traces.py` accept each candidate trajectory with a frustum test against measured scene geometry.
  That geometry is not distributed. `traces/verify_traces.py` regenerates every trajectory from its seed and its
  recorded accepted attempt and checks the bytes against the manifest SHA-256.
* `scheduler/server/server.js` reads its configuration from environment variables with the prefix `SCHED_`
  (see `POLICIES.md`). It needs the tiled Bonsai scene in `scheduler/splat_data/bonsai/`,
  `scheduler/reference_manifest_bonsai.json`, and a TLS certificate in `scheduler/certs/` (`server.pem` and
  `server-key.pem`, or a folder named by `SCHED_CERT_DIR`).
* The offline path needs no GPU, no network and no raw data; it reads 9 MB of processed data.

## 6. Timing and guard definitions

* Run timeline. Each run starts with a static phase of 3 s (phase-1 duration 3000 ms) before the camera follows the
  20 s trajectory. The server builds the full admitted object set when the first pose arrives, scores it with that
  pose and starts issuing. In N1 the first issue preceded motion onset by a median of 2.47 s on Bonsai and 1.86 s
  outdoors (`preload_s` in `n27_mech_extra.csv`). Checkpoint k (k = 1..20) is k seconds after motion onset.
* Endpoint. LPIPS (and PSNR, capped at 60 dB) of the 640x360 frame at each checkpoint is computed against a
  reference run of the same trajectory that rendered the complete scene at the same pose. The per-run value Y is the
  mean over the 20 checkpoints. R is the first checkpoint second with LPIPS <= 0.05, or 20 if never reached.
* Guarded capture (Bonsai; capture path `original` in `data/m2_derived/checkpoints.csv`). After the checkpoint
  pose is set, the viewer waits up to 500 ms until it can draw the pending splat updates. The wait polls every
  16 ms and forces renders until the renderer is ready, has a non-zero instance count and has finished its fade-in.
  A capture that times out counts as a missing checkpoint (`waitDrawable()` in the client reference). The Bonsai
  endpoints of the paper use this path.
* Timer capture (Bonsai, M2 and N1; path `wall` in the M2 tables, `lpips_wall` in `n27_runs.csv`). The viewer
  forces one render at the scheduled instant and copies the drawing buffer without waiting
  (`takeV2WallSnapshot()`). A recorded retry (`wall_r1`) replaces the first
  timer capture. `during_original_checkpoint` marks timer captures that fell inside a guarded wait.
  `analysis/m2_timer_by_arm.py` compares the two paths.
* Outdoor viewer. The frame is read at the checkpoint with no readiness guard.

## 7. Sample splits and effective n

* **F2 confirmatory study (Table 3, Figs. 3 and 6).** There are 12 seeded trajectories per scene. Outdoor has
  4 random walks, 4 fast turns and 4 abrupt jumps; Bonsai has 6 fast turns and 6 orbit walks. Every trajectory
  ran once with each of L, VA, WSPT, FRV, FCDU and FCD, plus the placebo arm FCDPL on 6 trajectories per scene.
  That gives 156 valid runs. Every contrast pairs runs on the same trajectory, so the effective n is 12 per scene
  for each Table 3 gain. Checkpoints are repeated measures inside a run and never enter n.
* **N1 factorial (Fig. 5, Fig. 8).** The same 12 trajectories per scene were run with seven arms: L, WSPT, FCD,
  SIZE, SIZEL, FCDF and FCDB. Each scene has 84 valid runs (168 total) and every cell has one run. Effective n is
  12 per scene for every contrast in `n27_contrasts.csv`. Timer captures (`lpips_wall`) exist only for Bonsai.
  Holm correction is applied within each scene over the four preregistered contrasts V-cross, V-lock, X-size and
  LIVE. BUDGET and the CCD-versus-baseline rows are secondary.
* **M2 window study (Fig. 4, Bonsai, 10 Mb/s).** There are 12 main trajectories (`trace_m2_bo_b01..b12`) with
  arms A, B, C, D and FCD at K = 16, 32 and 48. That is 180 planned main runs, of which 172 are valid. Valid main
  runs per arm (A/B/C/D/FCD): 12/12/12/12/11 at K = 16, 12/9/12/12/11 at K = 32, and 11/11/12/11/12 at K = 48.
  Another 15 canary runs on `trace_m2_bo_c01` are excluded from all statistics. The 10 primary trajectories have
  all eight cells A to D at K = 16 and K = 48. Effective n per paired contrast is 10 at K = 16 and K = 48 and
  9 or 10 at K = 32, as printed in `repro_output/m2_window.csv`. Guarded and timer paths hold 3,740 checkpoints
  each (187 runs x 20), plus 23 retries.
* `repro_output/sample_splits.csv` lists the run counts per study, scene and arm.

## 8. Revision analyses (`analysis/rev_*.py`, `data/revision/`)

All are exploratory analyses of the preregistered runs, except where a row reproduces a preregistered contrast. The
reproduction command runs every step below from the distributed tables and compares against `data/revision/outputs/`.

| Script | Input | Output | Question |
|---|---|---|---|
| `rev_decomp.py` | `figure_inputs/n27_runs.csv` | `decomposition.csv`, `share_of_gain.csv`, `snapshot_share_bootstrap.csv` | Per trajectory, L_W - L_C = (L_W - L_F) + (L_F - L_C): weighted size (W), frozen CCD (F), live CCD (C). Snapshot share with a 10,000-resample bootstrap over trajectories |
| `rev_n1_contrasts_table.py` | `n27_runs.csv`, `n27_contrasts.csv` | `n1_eight_contrasts.csv` | The eight preregistered N1 contrasts with mean, 95% CI, raw p, Holm p (per scene, 4 tests), TOST at +-0.005, and the frozen decision rule (EFFECT: Holm p < 0.05 and abs(mean) >= 0.005; NEGLIGIBLE: 95% CI inside +-0.005) |
| `rev_window_interaction.py` | `m2_derived/mechanism/*.csv` | `window_interaction.csv` | D(K) = (Y11 - Y01) - (Y10 - Y00), the priority and issuance marginals, their growth from K = 16 to 48, guarded and timer captures |
| `rev_psnr_reach.py` | `revision/f2_checkpoints.csv` | `f2_psnr_common_and_reach.csv` | PSNR difference on checkpoints where both paired runs are below the 60 dB cap |
| `rev_attainment.py` | `revision/f2_checkpoints.csv` | `attainment_*.csv` | First attainment (first checkpoint with LPIPS <= 0.05) and sustained attainment (from then on through 20 s); runs that never attain are censored, not set to 20 s; paired differences over pairs where both attain |
| `rev_wire_inversion.py` | `revision/wire_objects.csv`, `m2_derived/runs.csv` | `wire_inversion_*.csv` | Receiver-side completion order in the window study (definitions below) |
| `rev_timeline.py` | raw server and client logs (not distributed) | `revision/timeline_runs.csv` (distributed) | Scheduling timeline of each N1 run relative to motion onset: first pose and ranking, first issue, frozen re-rank, first rank change, queue empty, bytes in occupied slots |
| `rev_concordance_extra.py` | raw server logs (not distributed) | `revision/outputs/order_concordance_extra.csv`, `slots_at_queue_empty.csv`, `frozen_live_sequence_diff.csv` (distributed) | Kendall tau between the CCD and weighted-size issue orders in both scenes; objects and bytes in occupied slots when CCD's queue ran dry on Bonsai; issue positions at which frozen and live CCD differ |

**Receiver-side completion order** (`rev_wire_inversion.py`). Per object, from the client's QUIC frame log:

- First byte is the first STREAM frame with payload.
- Completion is the earliest frame time at which the received byte ranges cover the whole stream. Retransmitted and reordered frames are merged as intervals, so a late duplicate never moves completion.
- The issue rank and the sendOrder come from the server log.

Pair rules:

- A pair of objects overlaps when each object's first byte precedes the other's completion.
- Pairs that complete in the same frame instant are ties. They are counted separately and excluded from the shares.
- Shares are computed per run: the share of overlapping pairs in which the later-issued object completed first, and, among pairs with different sendOrder, the share in which the lower-priority object completed first.

Statistics:

- The unit of analysis is the trajectory. Arms are compared by paired differences on the same trajectory and window.
- A sensitivity analysis restricts both runs of a comparison to the object pairs that overlapped in both, issued in the same relative order. The median share of such common pairs is reported.

These are receiver observations. They do not reveal the service order inside the sender.

`data/revision/wire_objects.csv` lists, per run and object: neutral run id, tile and layer key, issue_seq, sendOrder, first-byte and completion times in ms on the client log clock, and the number of opened streams. `data/revision/f2_checkpoints.csv` lists the 20 checkpoint LPIPS and PSNR values of every confirmatory run.

## Contents

| Folder | Content |
|---|---|
| `scheduler/` | Sender code: `server/server.js` (WebTransport server, admission, sendOrder assignment), `server/admissionPump.js` (K window, re-score, freeze, byte budget), `server/p1Mechanisms.js` (budget and oracle helpers), `shared/orderingContract.js` (all orders and sendOrder mappings), `shared/utilityScoring.js` (utility u_h), `js/sceneGeometry.mjs`, `js/futurePose.mjs`, unit tests, the Bonsai admitted-set manifest and the expected Bonsai scene manifest |
| `analysis/` | Frozen statistics scripts and two offline helpers (`f2_h1_from_trajectories.py`, `m2_window_contrasts.py`) |
| `plotting/` | Figure and table scripts of the current manuscript |
| `data/` | Processed, trajectory-level data with neutral run IDs |
| `traces/` | The 37 synthetic camera trajectories, their manifests, generators and `verify_traces.py` |
| `tiling/` | Bonsai tiling script, the SHA-256 of every served Bonsai tile file, and a checker |

## Provenance and anonymization

The code is the code used in the runs, with these changes. Paths were made relative, and all environment variables
and internal identifiers were given neutral names; for example, the internal scene key of the private scene is now
`outdoor` and the environment prefix is `SCHED_`. Comments that named internal documents were reworded. Tests that
inspect files not included here were removed or narrowed, as noted in each test file. One test no longer writes a
report file. Two analysis scripts gained an offline entry point (`--runs-csv`) that starts from the distributed
per-run table, and the font lookup of `plotting/plot_style.py` gained a fallback. The salt string of the unused
placebo arm was renamed, so that arm's tile permutation differs from the one used in the runs; no reported number
uses it. Run IDs that embedded dates, times or host names were replaced by IDs of the form `F2-bo-b01-FCD`
(study, scene, trajectory, arm, and K for M2). Device keys of the legacy cross-device tables are neutral.
Two free-text notes in `scheduler/reference_manifest_bonsai.json` were reworded, so its SHA-256 differs from the
one logged in the runs; its items are unchanged. The trajectory files are the generator's LF bytes and match the
SHA-256 in the trajectory manifests.
`n27_mech_timeline.csv` omits its trajectory column, which is recoverable from `run_id`, to stay below 8 MB per file.

## License

All rights reserved. This package is provided only for the review of the submission. Third-party packages are not
included and keep their own licenses.
