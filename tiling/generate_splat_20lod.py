#!/usr/bin/env python3
"""
Tile a .splat scene and split every tile into six progressive (incremental) LOD layers.

References:
- splat-3dtiles: splats are assigned to an even grid of tiles in the x, y plane.
- Octree-GS: splats are ranked by importance to form the LOD layers.

Progressive: the client loads base (fewest splats) first and then adds enh1, enh2, ... on top of it; every layer is an
increment, never a replacement.

Output layout:
  <scene>_20lod/
    base/   tile_20_ix_iy_base.splat   # first 3.125% of the tile's splats by importance
    enh1/   tile_20_ix_iy_enh1.splat   # increment up to 6.25%
    enh2/   tile_20_ix_iy_enh2.splat   # increment up to 12.5%
    enh3/   tile_20_ix_iy_enh3.splat   # increment up to 25%
    enh4/   tile_20_ix_iy_enh4.splat   # increment up to 50%
    enh5/   tile_20_ix_iy_enh5.splat   # increment up to 100%
    manifest.json
A layer whose increment would be empty is not written and is absent from the manifest (for Bonsai, 12 of 39 x 6 layers).
The experiments served this output from splat_data/bonsai/ (rename bonsai_20lod to bonsai).

[artifact] English translation of the original script; the code path is unchanged. The `tile_20_` prefix is a fixed
naming convention (TILE_ZOOM below), not a geographic tile address.
"""

import argparse
import json
import math
import struct
from pathlib import Path
from collections import defaultdict

SPLAT_SIZE = 32  # pos(12) + scale(12) + color(4) + rotation(4)
TILE_ZOOM = 20
# Cumulative ratios: base=3.125%, +enh1 -> 6.25%, +enh2 -> 12.5%, +enh3 -> 25%, +enh4 -> 50%, +enh5 -> 100%
LAYER_RATIOS = [0.03125, 0.0625, 0.125, 0.25, 0.5, 1.0]
LAYER_NAMES = ["base", "enh1", "enh2", "enh3", "enh4", "enh5"]


def _is_valid_position(x: float, y: float, z: float, max_extent: float = 200.0) -> bool:
    if math.isnan(x) or math.isnan(y) or math.isnan(z):
        return False
    if math.isinf(x) or math.isinf(y) or math.isinf(z):
        return False
    if abs(x) > max_extent or abs(y) > max_extent or abs(z) > max_extent:
        return False
    return True


def parse_splat(path: Path) -> tuple[list[bytes], tuple[float, float, float], tuple[float, float, float]]:
    """Parse a .splat file (no header, 32 bytes per splat)."""
    data = path.read_bytes()
    n = len(data) // SPLAT_SIZE
    splats = [data[i * SPLAT_SIZE : (i + 1) * SPLAT_SIZE] for i in range(n)]

    bmin = [1e30, 1e30, 1e30]
    bmax = [-1e30, -1e30, -1e30]
    for s in splats:
        x, y, z = struct.unpack_from("<fff", s, 0)
        if not _is_valid_position(x, y, z):
            continue
        for i, v in enumerate([x, y, z]):
            bmin[i] = min(bmin[i], v)
            bmax[i] = max(bmax[i], v)

    for i in range(3):
        if bmax[i] - bmin[i] < 1e-6:
            bmax[i] = bmin[i] + 1.0
    return splats, tuple(bmin), tuple(bmax)


def get_tile_index_xy(
    px: float, py: float,
    bmin: tuple[float, float, float],
    bmax: tuple[float, float, float],
    grid_nx: int, grid_ny: int,
) -> tuple[int, int]:
    """Even grid over the x, y plane (splat-3dtiles)."""
    sx = (px - bmin[0]) / (bmax[0] - bmin[0] + 1e-8)
    sy = (py - bmin[1]) / (bmax[1] - bmin[1] + 1e-8)
    sx = max(0, min(0.9999, sx))
    sy = max(0, min(0.9999, sy))
    ix = int(sx * grid_nx)
    iy = int(sy * grid_ny)
    return (ix, iy)


def compute_importance(splat: bytes) -> float:
    """
    Octree-GS style importance = opacity * geometric mean of the scale,
    used to choose the LOD layer (more important splats are kept in coarser layers).
    """
    scale = struct.unpack_from("<3f", splat, 12)
    color = struct.unpack_from("<4B", splat, 24)
    opacity = color[3] / 255.0
    scale_geom = (scale[0] * scale[1] * scale[2]) ** (1 / 3)
    if scale_geom <= 0:
        scale_geom = 1e-10
    return opacity * scale_geom


def generate_20lod(
    input_path: Path,
    output_dir: Path,
    scene_name: str,
    grid_nx: int = 8,
    grid_ny: int = 8,
) -> dict:
    """Main flow: tiling + six LOD layers."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    splats, bmin, bmax = parse_splat(input_path)
    n_total = len(splats)
    print(f"input: {input_path}, {n_total} splats")
    print(f"  bounds: {bmin} ~ {bmax}")
    print(f"  grid: {grid_nx}x{grid_ny}")

    # 1. assign splats to tiles in the x, y plane (splat-3dtiles)
    tiles: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, s in enumerate(splats):
        x, y, z = struct.unpack_from("<fff", s, 0)
        if not _is_valid_position(x, y, z):
            continue
        ix, iy = get_tile_index_xy(x, y, bmin, bmax, grid_nx, grid_ny)
        tiles[(ix, iy)].append(i)

    print(f"  tiles: {len(tiles)}")

    # 2. inside every tile, sort by importance (Octree-GS) and cut six incremental layers
    manifest_tiles = []
    for (ix, iy), indices in sorted(tiles.items()):
        tile_id = f"tile_{TILE_ZOOM}_{ix}_{iy}"
        tile_splats = [splats[i] for i in indices]

        # descending importance
        imp_list = [(compute_importance(s), i) for i, s in enumerate(tile_splats)]
        imp_list.sort(key=lambda x: x[0], reverse=True)
        order = [i for _, i in imp_list]

        # incremental layers: base holds the fewest splats, enh1..enh5 add on top of it
        prev_count = 0
        for layer_idx, (layer_name, ratio) in enumerate(zip(LAYER_NAMES, LAYER_RATIOS)):
            target_count = max(1, int(len(tile_splats) * ratio))
            add_count = target_count - prev_count
            # splats added by this layer (increment)
            layer_indices = order[prev_count : prev_count + add_count]
            prev_count = target_count

            if not layer_indices:
                continue

            layer_splats = [tile_splats[i] for i in layer_indices]
            layer_dir = output_dir / layer_name
            layer_dir.mkdir(parents=True, exist_ok=True)
            out_path = layer_dir / f"{tile_id}_{layer_name}.splat"
            with open(out_path, "wb") as f:
                for s in layer_splats:
                    f.write(s)

            manifest_tiles.append({
                "tile_id": tile_id,
                "layer": layer_name,
                "load_order": layer_idx,
                "filename": f"{tile_id}_{layer_name}.splat",
                "url_suffix": f"{layer_name}/{tile_id}_{layer_name}.splat",
                "splat_count": len(layer_splats),
                "cumulative_ratio": ratio,
            })

    manifest = {
        "scene": scene_name,
        "progressive": True,
        "load_order": LAYER_NAMES,
        "bounds": {"min": list(bmin), "max": list(bmax)},
        "grid": [grid_nx, grid_ny],
        "tile_zoom": TILE_ZOOM,
        "tiles": manifest_tiles,
    }

    manifest_path = output_dir / "manifest.json"
    # text mode: the platform line ending is used. The manifest used in the experiments was written on Windows (CRLF);
    # on other systems compare the parsed JSON (tiling/check_tiling.py does both).
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f"output: {output_dir}")
    print(f"  manifest: {manifest_path}")
    print(f"  progressive: base -> enh1 -> enh2 -> enh3 -> enh4 -> enh5 ({len(tiles)} tiles)")
    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="Tile a .splat scene (x, y grid) and cut six progressive LOD layers by importance"
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        default=[
            "splat_data/splat_streaming/bicycle/bicycle.splat",
            "splat_data/splat_streaming/bonsai/bonsai.splat",
            "splat_data/splat_streaming/garden/garden.splat",
        ],
        help="input .splat files; the scene name is the parent directory name (default: bicycle, bonsai, garden)",
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="output root (default: splat_data next to this script's parent directory)",
    )
    parser.add_argument(
        "--grid",
        nargs=2,
        type=int,
        default=[8, 8],
        metavar=("NX", "NY"),
        help="number of tiles along x and y (default 8 8)",
    )
    args = parser.parse_args()

    out_root = Path(args.output) if args.output else Path(__file__).parent.parent / "splat_data"
    grid_nx, grid_ny = args.grid

    for inp in args.inputs:
        input_path = Path(inp)
        if not input_path.exists():
            print(f"skipped (not found): {input_path}")
            continue
        scene_name = input_path.parent.name
        out_dir = out_root / f"{scene_name}_20lod"
        generate_20lod(input_path, out_dir, scene_name, grid_nx, grid_ny)
        print()


if __name__ == "__main__":
    main()
