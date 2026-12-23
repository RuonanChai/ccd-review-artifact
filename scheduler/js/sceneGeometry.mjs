/**
 * Grid-scene geometry shared by the bonsai v2 server (Node) and viewer (browser).
 * v2 P0-8. Pure functions, no imports.
 *
 * Tile ids are tile_<zoom>_<row>_<col> on manifest.grid = [gridX, gridZ] (8 x 8 for bonsai).
 * The tile centre is derived from manifest.bounds exactly as tileSelection.getTileCenterFromId:
 *   x = min.x + (col + 0.5) / gridX * (max.x - min.x)
 *   y = (min.y + max.y) / 2
 *   z = min.z + (row + 0.5) / gridZ * (max.z - min.z)
 * Unlike that helper (and unlike outdoor getTilePosFromHash, which also matches these ids and
 * silently returns coordinates around -4e5), parsing is strict: the zoom must equal
 * manifest.tile_zoom and row/col must lie inside the grid, otherwise null is returned so the
 * caller reports a no_tile_pos fallback instead of scoring against a wrong position.
 */

export const LAYERS = ['base', 'enh1', 'enh2', 'enh3', 'enh4', 'enh5'];
/** Incremental layers: base = LOD 1 (coarsest) ... enh5 = LOD 6. LOD l needs layers 1..l. */
export const LAYER_TO_LOD = Object.freeze(Object.fromEntries(LAYERS.map((l, i) => [l, i + 1])));
export const LOD_TO_LAYER = Object.freeze(Object.fromEntries(LAYERS.map((l, i) => [i + 1, l])));
export const BONSAI_LMAX = 6;
/** Distance normalisation D0 for bonsai: about the scene bounding-box diagonal (79.9). */
export const BONSAI_DEFAULT_DNORM = 80;
/** [N27 garden] garden has the same six incremental layers (base..enh5). */
export const GARDEN_LMAX = 6;
/** [N27 garden] D0 for garden by the bonsai rule (bbox diagonal rounded to an integer): diagonal 125.054 -> 125. */
export const GARDEN_DEFAULT_DNORM = 125;
/** [N27 train] Tanks and Temples train: six layers; D0 by the bonsai rule (bbox diagonal 203.47 -> 203). */
export const TRAIN_LMAX = 6;
export const TRAIN_DEFAULT_DNORM = 203;
/**
 * [N27 garden] gs_baseline4 scenes served by the v2 server (SCHED_SCENE): Lmax, default D0, the viewer anchor
 * (js/sceneLoader.js SCENE_OPTS[scene].cameraPosition, the static distance key of the reference manifest) and the
 * scoring tile geometry. bonsai is the default scene; its values are the pre-N27 constants (grid centres).
 * garden scores with MEASURED geometry (coordinator decision, N27): tile position = centre of the axis-aligned bbox
 * of the tile's valid splat positions over all layers, from tile_geometry_garden.json (make_tile_geometry.mjs).
 * Every garden tile spans the full z range of the 360-degree scene, so its grid centre (z = mid range) lies behind
 * the anchor camera; the reference manifest keeps the grid-centre distance key (rule shared with bonsai).
 */
export const GS_SCENE_PROFILES = Object.freeze({
  bonsai: Object.freeze({ scene: 'bonsai', lmax: BONSAI_LMAX, dnorm: BONSAI_DEFAULT_DNORM, anchor: Object.freeze([0, -8, 10]),
    geometry: 'grid', tileGeometryFile: null }),
  garden: Object.freeze({ scene: 'garden', lmax: GARDEN_LMAX, dnorm: GARDEN_DEFAULT_DNORM, anchor: Object.freeze([-1, -4, 6]),
    geometry: 'measured', tileGeometryFile: 'tile_geometry_garden.json' }),
  train: Object.freeze({ scene: 'train', lmax: TRAIN_LMAX, dnorm: TRAIN_DEFAULT_DNORM, anchor: Object.freeze([-3.009, -0.111, -3.753]),
    geometry: 'measured', tileGeometryFile: 'tile_geometry_train.json' }),
});
/** Splat position validity (selenium/generate_splat_20lod.py _is_valid_position): finite and |coordinate| <= 200. */
export const SPLAT_POSITION_MAX_EXTENT = 200;
export function isValidSplatPosition(x, y, z) {
  return Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z) && Math.abs(x) <= SPLAT_POSITION_MAX_EXTENT
    && Math.abs(y) <= SPLAT_POSITION_MAX_EXTENT && Math.abs(z) <= SPLAT_POSITION_MAX_EXTENT;
}
/**
 * Tile position function of a measured tile-geometry document (tile_geometry_<scene>.json): tile id -> {x, y, z}
 * (the recorded bbox centre) or null for an unknown id / non-finite centre (never a guess).
 */
export function measuredTileCenterFn(doc) {
  const tiles = doc && doc.tiles && typeof doc.tiles === 'object' ? doc.tiles : {};
  return (tileId) => {
    const t = Object.prototype.hasOwnProperty.call(tiles, tileId) ? tiles[tileId] : null;
    const c = t && Array.isArray(t.center) ? t.center : null;
    return c && c.length >= 3 && c.slice(0, 3).every(Number.isFinite) ? { x: c[0], y: c[1], z: c[2] } : null;
  };
}
export const GS_DEFAULT_SCENE = 'bonsai';
/** Profile of a gs_baseline4 v2 scene, or null for any other name (never a guess). */
export function gsSceneProfile(scene) {
  return Object.prototype.hasOwnProperty.call(GS_SCENE_PROFILES, scene) ? GS_SCENE_PROFILES[scene] : null;
}
/** One .splat record is 32 bytes (pos 12 + scale 12 + rgba 4 + rot 4). */
export const SPLAT_RECORD_BYTES = 32;

const TILE_RE = /^tile_(\d+)_(\d+)_(\d+)$/;

export function parseGridTileId(tileId, manifest) {
  const m = TILE_RE.exec(String(tileId ?? ''));
  if (!m || !manifest) return null;
  const zoom = parseInt(m[1], 10);
  const row = parseInt(m[2], 10);
  const col = parseInt(m[3], 10);
  const grid = Array.isArray(manifest.grid) ? manifest.grid : null;
  if (!grid || grid.length < 2) return null;
  const gridX = Number(grid[0]);
  const gridZ = Number(grid[1]);
  if (!(gridX > 0) || !(gridZ > 0)) return null;
  if (manifest.tile_zoom != null && zoom !== Number(manifest.tile_zoom)) return null;
  if (row < 0 || row >= gridZ || col < 0 || col >= gridX) return null;
  return { zoom, row, col, gridX, gridZ };
}

function boundsOk(b) {
  return b && Array.isArray(b.min) && Array.isArray(b.max) && b.min.length >= 3 && b.max.length >= 3 &&
    [...b.min.slice(0, 3), ...b.max.slice(0, 3)].every(Number.isFinite);
}

/** Tile centre {x, y, z} in splat world coordinates, or null (never a guess). */
export function gridTileCenter(tileId, manifest) {
  const p = parseGridTileId(tileId, manifest);
  if (!p || !boundsOk(manifest.bounds)) return null;
  const { min, max } = manifest.bounds;
  // [V2 P0] axis convention measured from the splat data (39 tiles, all layers):
  // row -> x, col -> y, each tile spans the full z range (bbox-centre error median 0.07,
  // max 2.44 units). The inherited col->x / row->z convention was off by a median 11 units.
  return {
    x: min[0] + ((p.row + 0.5) / p.gridZ) * (max[0] - min[0]),
    y: min[1] + ((p.col + 0.5) / p.gridX) * (max[1] - min[1]),
    z: (min[2] + max[2]) / 2,
  };
}

export function sceneDiagonal(bounds) {
  if (!boundsOk(bounds)) return null;
  const d = [0, 1, 2].map((i) => bounds.max[i] - bounds.min[i]);
  return Math.hypot(d[0], d[1], d[2]);
}

/**
 * Objects present in a progressive scene manifest: key "tile_id:lod" -> descriptor.
 * Some tiles lack some enhancement layers (bonsai: 222 of 39 x 6 = 234); absent layers are
 * simply not in the index, they are never substituted by another layer.
 */
export function buildObjectIndex(manifest) {
  const idx = new Map();
  for (const t of manifest?.tiles || []) {
    const lod = LAYER_TO_LOD[t.layer];
    if (!lod || !t.tile_id || !t.url_suffix) continue;
    const key = `${t.tile_id}:${lod}`;
    if (idx.has(key)) throw new Error(`duplicate manifest object ${key}`);
    idx.set(key, { tile_id: t.tile_id, lod, layer: t.layer, url_suffix: t.url_suffix,
      splat_count: Number(t.splat_count), expected_bytes: Number(t.splat_count) * SPLAT_RECORD_BYTES });
  }
  return idx;
}

/** Expand admitted items [{tile_id, target_lod}] into present objects (lod 1..target_lod). */
export function expandAdmitted(items, objectIndex) {
  const present = [];
  const absent = [];
  for (const it of items) {
    for (let lod = 1; lod <= it.target_lod; lod++) {
      const key = `${it.tile_id}:${lod}`;
      (objectIndex.has(key) ? present : absent).push(key);
    }
  }
  return { present, absent };
}
