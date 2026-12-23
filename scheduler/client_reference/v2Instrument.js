/**
 * v2 (P0-8) client instrumentation for the bonsai viewer (GaussianSplats3D).
 *
 * Mirrors experiment_integration.js:
 *   [P0-3] __V2_RAW__ append-only recorder (performance.now clock): frames (rAF timestamps from
 *          page start), poses (as sent), adds (render-queue timing per object), marks.
 *   [P0-4] v2Capture: forced render, 640x360 PNG of the viewer canvas into __V2_FRAMES__.
 *   [P1]   visibility[] and longtasks[] (outdoor field names), installed with the recorder.
 * The camera is the bonsai viewer camera (THREE.PerspectiveCamera of GaussianSplats3D.Viewer).
 */
export const V2_CONTRACT = 'v2-metric-contract-1';
export const V2_CAP_W = 640;
export const V2_CAP_H = 360;

/** Install (once) the raw recorder with the outdoor layout; returns window.__V2_RAW__. */
export function installV2Raw() {
  if (window.__V2_RAW__) return window.__V2_RAW__;
  const R = (window.__V2_RAW__ = {
    contract: V2_CONTRACT,
    time_origin: performance.timeOrigin,
    frames: [],
    poses: [],
    adds: [],
    marks: { created: performance.now() },
    rejected: [], // bonsai addition: objects received but not added (size/header mismatch, add failure)
    // [V2 P1 D16-1] timelines (same layout as outdoor): rendered pose per frame (world, camera
    // matrixWorld at the rAF callback), commanded trace pose per playback step, capture windows
    render_poses: [],
    cmd_poses: [],
    capture_windows: [],
  });
  let on = false;
  const r3 = (x) => Math.round(x * 1000) / 1000;
  function camPoseWorld() {
    try {
      const c = window.__MS_VIEWER__?.camera;
      if (!c?.matrixWorld) return null;
      const m = c.matrixWorld.elements;
      const fl = Math.hypot(m[8], m[9], m[10]) || 1;
      return [r3(m[12]), r3(m[13]), r3(m[14]), -m[8] / fl, -m[9] / fl, -m[10] / fl];
    } catch (e) { return null; }
  }
  window.__V2_CAM_POSE_WORLD__ = camPoseWorld;
  // [M2 m2] frame ledger: one row per rAF callback [t_raf_ms, frame_idx, adds_so_far, splat_count]
  // (renderer-side frame identity and scene content at that frame), and WebGL context loss/restore events.
  R.frame_ledger = [];
  R.webgl_events = [];
  R.sort_done = []; // [M2 F14] page times of sort-worker 'sortDone' messages (additive listener; onmessage untouched)
  let glHooked = false, sortHooked = null; // [R1-1] the viewer re-creates its sort worker when the splat capacity grows: re-attach to every new worker
  function hookSort() {
    const w = window.__MS_VIEWER__?.sortWorker;
    if (!w || w === sortHooked || typeof w.addEventListener !== 'function') return;
    sortHooked = w;
    R.sort_worker_attach = (R.sort_worker_attach || 0) + 1;
    w.addEventListener('message', (e) => { if (e?.data?.sortDone) R.sort_done.push(Math.round(performance.now() * 1000) / 1000); });
  }
  function hookGl() {
    if (glHooked) return;
    const cv = window.__MS_VIEWER__?.renderer?.domElement;
    if (!cv) return;
    glHooked = true;
    R.webgl_events.push({ t: performance.now(), ev: 'hooked' });
    cv.addEventListener('webglcontextlost', () => R.webgl_events.push({ t: performance.now(), ev: 'webglcontextlost' }));
    cv.addEventListener('webglcontextrestored', () => R.webgl_events.push({ t: performance.now(), ev: 'webglcontextrestored' }));
  }
  function loop(t) {
    if (!on) return;
    const tr = Math.round(t * 1000) / 1000;
    R.frames.push(tr);
    const cp = camPoseWorld();
    if (cp) R.render_poses.push([tr, ...cp]);
    let sc = null;
    try { sc = window.__MS_VIEWER__?.splatMesh?.getSplatCount?.() ?? null; } catch (_) { sc = null; }
    R.frame_ledger.push([tr, R.frames.length - 1, R.adds.length, sc]);
    hookGl();
    hookSort();
    requestAnimationFrame(loop);
  }
  window.__V2_RAW_START__ = function () {
    if (on) return;
    on = true;
    R.marks.raw_start = performance.now();
    requestAnimationFrame(loop);
  };
  window.__V2_RAW_STOP__ = function () {
    on = false;
    R.marks.raw_stop = performance.now();
  };
  window.__V2_RAW_PUSH__ = function (kind, rec) {
    const a = R[kind];
    if (a) a.push(rec);
  };
  window.__V2_RAW_START__();
  installVisibilityAndLongTasks(R);
  return R;
}

/**
 * [V2 P1] page/window state transitions and main-thread long tasks for the whole run, with the
 * outdoor field names (experiment_integration.js): visibility[] = {t, ev, state, focus} for init,
 * visibilitychange, blur, focus, pagehide; longtasks[] = [startTime, duration] (ms, rounded);
 * longtasks_error when the observer is unavailable. Gate-i stall attribution on both scenes.
 */
export function installVisibilityAndLongTasks(R) {
  if (R.visibility) return;
  R.visibility = [{ t: performance.now(), ev: 'init', state: document.visibilityState, focus: document.hasFocus() }];
  const vis = (ev) => R.visibility.push({ t: performance.now(), ev, state: document.visibilityState, focus: document.hasFocus() });
  document.addEventListener('visibilitychange', () => vis('visibilitychange'));
  window.addEventListener('blur', () => vis('blur'));
  window.addEventListener('focus', () => vis('focus'));
  window.addEventListener('pagehide', () => vis('pagehide'));
  R.longtasks = [];
  try {
    new PerformanceObserver((list) => {
      list.getEntries().forEach((e) => R.longtasks.push([Math.round(e.startTime), Math.round(e.duration)]));
    }).observe({ type: 'longtask', buffered: true });
  } catch (e) {
    R.longtasks_error = String(e);
  }
}

export function nextFrames(n) {
  return new Promise((resolve) => {
    let i = 0;
    const step = () => (++i >= n ? resolve() : requestAnimationFrame(step));
    requestAnimationFrame(step);
  });
}

export async function sha256Hex(buf) {
  try {
    const d = await crypto.subtle.digest('SHA-256', buf);
    return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
  } catch (_) {
    return null;
  }
}

/** Pose of a THREE camera: position, unit forward, and target at lookDist along forward. */
export function cameraPose(camera, lookDist = 15) {
  if (!camera) return { cameraPos: null, cameraForward: null, cameraTarget: null };
  camera.updateMatrixWorld?.(true);
  const p = camera.position;
  const e = camera.matrixWorld?.elements;
  let f = e ? [-e[8], -e[9], -e[10]] : [0, 0, -1];
  const n = Math.hypot(f[0], f[1], f[2]) || 1;
  f = f.map((x) => x / n);
  const pos = [p.x, p.y, p.z];
  return { cameraPos: pos, cameraForward: f, cameraTarget: pos.map((v, i) => v + f[i] * lookDist) };
}

/**
 * Read-only render-state snapshot of a GaussianSplats3D viewer (P0-8 blank-frame diagnosis).
 * Reads fields only; never calls sort/update/render or mutates viewer state.
 */
export function viewerRenderDiag(v) {
  const d = {};
  try {
    const sm = v?.splatMesh;
    const g = sm?.geometry;
    const tree = sm?.splatTree || null;
    let treeIdx = 0;
    let treeNodes = 0;
    if (tree?.subTrees) {
      for (const st of tree.subTrees) {
        for (const n of st.nodesWithIndexes || []) {
          treeNodes++;
          treeIdx += n?.data?.indexes?.length || 0;
        }
      }
    }
    const gl = v?.renderer?.getContext?.();
    Object.assign(d, {
      initialized: !!v?.initialized,
      ready: !!v?.splatRenderReady,
      sort_running: !!v?.sortRunning,
      gather_render_count: v?.splatRenderCount ?? null,
      sort_count: v?.splatSortCount ?? null,
      mesh_splats: sm?.getSplatCount?.() ?? null,
      mesh_max_splats: sm?.getMaxSplatCount?.() ?? null,
      mesh_scenes: sm?.scenes?.length ?? null,
      mesh_visible: sm ? !!sm.visible : null,
      instance_count: g ? g.instanceCount : null,
      draw_count: g?.drawRange ? g.drawRange.count : null,
      tree: tree ? { subtrees: tree.subTrees?.length ?? 0, nodes: treeNodes, indexes: treeIdx,
        disposed: !!tree.disposed } : null,
      tree_pending: !!sm?.baseSplatTree,
      worker: v?.sortWorker ? { max: v.sortWorker.maxSplatCount ?? null } : null,
      pre_sort_msgs: v?.preSortMessages?.length ?? null,
      run_after_sort: v?.runAfterNextSort?.length ?? null,
      fade: sm ? { start: sm.visibleRegionFadeStartRadius, radius: sm.visibleRegionRadius,
        complete: sm.material?.uniforms?.fadeInComplete?.value ?? null } : null,
      ctx_lost: gl ? gl.isContextLost() : null,
      dbuf: gl ? [gl.drawingBufferWidth, gl.drawingBufferHeight] : null,
      pixel_ratio: v?.renderer?.getPixelRatio?.() ?? null,
      viewer_dpr: v?.devicePixelRatio ?? null,
    });
    // ms since the last animation frame seen by the raw recorder; large values = rAF stall, during
    // which the viewer's update/sort loop does not run (only the capture's own render does)
    const fr = window.__V2_RAW__?.frames;
    d.raf_age_ms = fr?.length ? Math.round(performance.now() - fr[fr.length - 1]) : null;
  } catch (e) {
    d.error = String(e?.message || e);
  }
  return d;
}

/**
 * Read-only transition log: every animation frame compares a cheap render-state signature and
 * appends to __V2_RAW__.render_diag when it changes (capped). Never mutates the viewer.
 */
export function installRenderDiagSampler(getViewer, cap = 3000) {
  const R = window.__V2_RAW__;
  if (!R || R.render_diag) return;
  R.render_diag = [];
  let last = '';
  const step = () => {
    if (R.marks.raw_stop) return;
    try {
      const v = getViewer();
      const sm = v?.splatMesh;
      const s = {
        ready: !!v?.splatRenderReady,
        sort_running: !!v?.sortRunning,
        gather: v?.splatRenderCount ?? null,
        inst: sm?.geometry ? sm.geometry.instanceCount : null,
        splats: sm?.getSplatCount?.() ?? null,
        tree: sm?.splatTree ? (sm.splatTree.subTrees?.length ?? 0) : null,
        tree_pending: !!sm?.baseSplatTree,
        worker_max: v?.sortWorker ? (v.sortWorker.maxSplatCount ?? 'init') : null,
      };
      const sig = JSON.stringify(s);
      if (sig !== last && R.render_diag.length < cap) {
        last = sig;
        R.render_diag.push({ t: Math.round(performance.now() * 1000) / 1000, adds: R.adds.length, ...s });
      }
    } catch (_) {}
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/**
 * Capture function bound to a viewer. Records a frame entry even on failure (error field,
 * no dataUrl) so checkpoint indices never silently disappear.
 */
/** [M2 canary review] outcome-blind pixel uniformity of a captured frame: luminance std on a 64x36 downscale. */
export function frameUniformity(off) {
  try {
    const sm = document.createElement('canvas'); sm.width = 64; sm.height = 36;
    const cx = sm.getContext('2d', { willReadFrequently: true });
    cx.drawImage(off, 0, 0, 64, 36);
    const d = cx.getImageData(0, 0, 64, 36).data;
    let n = 0, s1 = 0, s2 = 0;
    for (let i = 0; i < d.length; i += 4) { const y = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]; s1 += y; s2 += y * y; n++; }
    const m = s1 / n, sd = Math.sqrt(Math.max(0, s2 / n - m * m));
    return { px_std: Math.round(sd * 1000) / 1000, px_mean: Math.round(m * 1000) / 1000, px_uniform: sd < 1.5 };
  } catch (e) { return { px_error: String(e?.message || e) }; }
}

export function makeV2Capture(getViewer, getLookDist) {
  window.__V2_FRAMES__ = window.__V2_FRAMES__ || [];
  // opts.noPush: return the record instead of appending it (the guarded playback capture decides what to keep)
  return function v2Capture(label, extra = {}, opts = {}) {
    const v = getViewer();
    const tCapStart = performance.now();
    const base = { label, t: tCapStart, ...extra };
    try {
      base.drawable_before_render = drawableState(v); // [M2 canary review] drawability re-checked right before the readback
      const canvas = v?.renderer?.domElement || document.querySelector('#viewer-container canvas, canvas');
      if (!canvas) throw new Error('no canvas');
      v?.camera?.updateMatrixWorld?.(true);
      const diag = viewerRenderDiag(v);
      if (typeof v?.render === 'function') v.render();
      const ri = v?.renderer?.info?.render;
      if (ri) diag.render_info = { calls: ri.calls, triangles: ri.triangles, frame: ri.frame };
      const off = document.createElement('canvas');
      off.width = V2_CAP_W;
      off.height = V2_CAP_H;
      off.getContext('2d').drawImage(canvas, 0, 0, V2_CAP_W, V2_CAP_H);
      const pose = cameraPose(v?.camera, getLookDist());
      const rec = { ...base, ...frameUniformity(off), splat_count: v?.splatMesh?.getSplatCount?.() ?? null, dataUrl: off.toDataURL('image/png'), ...pose,
        canvas_w: canvas.width, canvas_h: canvas.height,
        sort_running: !!v?.sortRunning, splat_render_ready: !!v?.splatRenderReady,
        adds_so_far: window.__V2_RAW__ ? window.__V2_RAW__.adds.length : null, diag };
      rec.t_cap_start = tCapStart;
      rec.t_cap_end = performance.now();
      rec.cam_world = window.__V2_CAM_POSE_WORLD__ ? window.__V2_CAM_POSE_WORLD__() : null;
      window.__V2_RAW__?.capture_windows?.push([label, tCapStart, rec.t_cap_end]);
      if (opts.noPush) return rec;
      window.__V2_FRAMES__.push(rec);
      return true;
    } catch (e) {
      if (opts.noPush) return { ...base, error: String(e?.message || e) };
      window.__V2_FRAMES__.push({ ...base, error: String(e?.message || e) });
      console.warn('[V2 capture] failed', label, e);
      return false;
    }
  };
}

/**
 * [M2 m2] common wall-clock checkpoint path. Called at the checkpoint instant, after the pose is set
 * to the checkpoint pose and BEFORE the <= 500 ms drawable wait of the original endpoint. It forces one render of the
 * current scene state and copies the WebGL drawing buffer into an offscreen 640x360 canvas (no PNG encoding here, so
 * the original capture is delayed only by the render and the copy). Sampling level: renderer drawing buffer after a
 * forced render, not the composited screen. The record also names the last rAF frame whose callback started at or
 * before the scheduled checkpoint time (frame ledger), i.e. the most recent frame the page itself presented before
 * the target time (identity and scene content only; its pixels are not available). No later frame is substituted.
 * Returns { rec, canvas } for finishV2WallSnapshot.
 */
export function takeV2WallSnapshot(getViewer, getLookDist, label, schedT, extra = {}) {
  const v = getViewer();
  const tCapStart = performance.now();
  const R = window.__V2_RAW__;
  const ds = drawableState(v);
  const rec = { label, t: tCapStart, wall_path: true, sched_t: schedT, t_cap_start: tCapStart, drawable_at_capture: ds, ...extra };
  try {
    const canvas = v?.renderer?.domElement || document.querySelector('#viewer-container canvas, canvas');
    if (!canvas) throw new Error('no canvas');
    v?.camera?.updateMatrixWorld?.(true);
    if (typeof v?.render === 'function') v.render();
    const off = document.createElement('canvas');
    off.width = V2_CAP_W;
    off.height = V2_CAP_H;
    off.getContext('2d').drawImage(canvas, 0, 0, V2_CAP_W, V2_CAP_H);
    rec.t_cap_end = performance.now();
    Object.assign(rec, frameUniformity(off));
    rec.splat_count = v?.splatMesh?.getSplatCount?.() ?? null;
    Object.assign(rec, cameraPose(v?.camera, getLookDist()));
    rec.cam_world = window.__V2_CAM_POSE_WORLD__ ? window.__V2_CAM_POSE_WORLD__() : null;
    rec.adds_so_far = R ? R.adds.length : null;
    rec.sort_running = !!v?.sortRunning; // [M2 F14] sort state at the wall snapshot
    rec.last_sort_done_t = R && R.sort_done && R.sort_done.length ? R.sort_done[R.sort_done.length - 1] : null;
    rec.adds_by_sched_t = R ? R.adds.filter((a) => a.t_added <= schedT).length : null;
    rec.last_sent_pose_id = R && R.poses.length ? R.poses[R.poses.length - 1].id ?? null : null;
    const fl = R?.frame_ledger || [];
    let j = fl.length - 1;
    while (j >= 0 && fl[j][0] > schedT) j--;
    rec.last_frame_before_sched = j >= 0 ? { t_raf: fl[j][0], frame_idx: fl[j][1], adds_so_far: fl[j][2], splat_count: fl[j][3],
      render_pose: (R.render_poses || []).find((p) => p[0] === fl[j][0]) || null } : null;
    return { rec, canvas: off };
  } catch (e) {
    rec.error = String(e?.message || e);
    rec.t_cap_end = performance.now();
    return { rec, canvas: null };
  }
}
/** Queue a wall snapshot; PNG encoding is deferred to flushV2WallSnapshots after the playback (no encode stall
 * inside the trace loop). Every snapshot is kept, failed ones with an error field. */
const _wallQueue = [];
export function finishV2WallSnapshot(snap) {
  _wallQueue.push(snap);
  window.__V2_RAW__?.capture_windows?.push([snap.rec.label, snap.rec.t_cap_start, snap.rec.t_cap_end]);
}
export function flushV2WallSnapshots() {
  window.__V2_FRAMES__ = window.__V2_FRAMES__ || [];
  while (_wallQueue.length) {
    const { rec, canvas } = _wallQueue.shift();
    try {
      if (canvas) { rec.t_encode_start = performance.now(); rec.dataUrl = canvas.toDataURL('image/png'); rec.t_encode_end = performance.now(); }
    } catch (e) { rec.error = String(e?.message || e); }
    window.__V2_FRAMES__.push(rec);
  }
}

/**
 * [V2 E2 capture guard, deviation A2] Before a playback checkpoint capture, wait (bounded, timer based)
 * until the viewer can draw the current splat set: splatRenderReady, a non-zero instance count and a
 * completed reveal (fadeInComplete = 1). Without it ~10 % of bonsai 10 Mbit captures (P1, E1) caught the
 * viewer mid splat-tree swap: render() skipped (stale canvas from an older pose) or drew a transparent frame.
 * Returns { ms, timeout, state }; a timed-out capture is a capture failure (missing checkpoint).
 */
export function drawableState(v) {
  const sm = v?.splatMesh;
  const n = sm?.getSplatCount?.() ?? 0;
  const inst = sm?.geometry ? sm.geometry.instanceCount : 0;
  const fade = sm?.material?.uniforms?.fadeInComplete?.value ?? 1;
  return { ready: !!v?.splatRenderReady, splats: n, inst, fade, ok: !!v?.splatRenderReady && (n === 0 || (inst > 0 && fade === 1)) };
}
export async function waitDrawable(v, maxMs = 500) {
  const t0 = performance.now();
  let s = drawableState(v);
  while (!s.ok && performance.now() - t0 < maxMs) {
    v?.forceRenderNextFrame?.();
    await new Promise((r) => setTimeout(r, 16));
    s = drawableState(v);
  }
  return { ms: Math.round((performance.now() - t0) * 1000) / 1000, timeout: !s.ok, state: s };
}

/** n animation frames, or give up after maxMs (Chrome can stop issuing rAF while timers still run). */
export function nextFramesBounded(n, maxMs) {
  return new Promise((resolve) => {
    let i = 0;
    let done = false;
    const finish = (timedOut) => { if (!done) { done = true; resolve({ frames: i, timed_out: timedOut }); } };
    const step = () => { if (++i >= n) finish(false); else requestAnimationFrame(step); };
    requestAnimationFrame(step);
    setTimeout(() => finish(true), maxMs);
  });
}

/**
 * Reference-pose settle (used only by the v2 reference driver). Posts a full sort for the current
 * pose and waits (bounded, timer based) for the sort worker's reply, then up to n frames. Does not
 * depend on rAF: during an rAF stall the viewer's own update loop (and its sort) does not run, and
 * the former unbounded rAF wait hung the reference run. raf_stalled records such a stall.
 */
export async function settleRender(viewer, n = 3, maxMs = 1000) {
  const t0 = performance.now();
  viewer?.forceRenderNextFrame?.();
  const f0 = await nextFramesBounded(2, 250);
  while (viewer?.sortRunning && performance.now() - t0 < maxMs) await new Promise((r) => setTimeout(r, 16));
  let sortPosted = false;
  try { sortPosted = !!(await viewer?.runSplatSort?.(true, true)) && !!viewer?.sortRunning; } catch (_) {}
  while (viewer?.sortRunning && performance.now() - t0 < 2 * maxMs) await new Promise((r) => setTimeout(r, 16));
  const f1 = await nextFramesBounded(n, 250);
  return { waited_ms: performance.now() - t0, sort_running: !!viewer?.sortRunning, sort_posted: sortPosted,
    raf_stalled: f0.timed_out || f1.timed_out };
}
