#!/usr/bin/env python3
"""Deterministic seeded camera trace generator for scheduler F2 (revision 04).

Generates 24 independent seeded trajectories (12 outdoor + 12 bonsai), one per
paired experimental block, so that every independent repetition uses a distinct
trajectory seed while all arms inside a block share the exact same trajectory.

All generated traces are validated offline against the measured scene tile
point clouds (exact 1.0x camera frustum) to guarantee:
  - outdoor: min in-frustum tiles >= 20 across t=1..20s, turnover >= 0.60
  - bonsai : min in-frustum tiles >=  8 across t=1..20s, turnover >= 0.50

Usage:
  python -I generate_f2_traces.py [--verify-only]
"""
import hashlib
import json
import math
import random
import sys
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
CAM_HEIGHT = 1.7
BASE_SEED = 20261220


def norm(v):
    m = math.sqrt(sum(x * x for x in v))
    return [0.0, 0.0, -1.0] if m < 1e-9 else [x / m for x in v]


def kf_row(t, pos, fwd):
    return {
        "t": round(float(t), 3),
        "position": [round(float(x), 4) for x in pos],
        "forward": [round(float(x), 4) for x in norm(fwd)],
    }


def gen_outdoor_random_walk(rng):
    pos = [5.0, CAM_HEIGHT, 10.0]
    angle = rng.uniform(-0.25, 0.25)
    speed = rng.uniform(1.6, 2.4)
    step_every = rng.randint(12, 18)
    pitch = rng.uniform(-0.14, -0.06)
    n_frames = 100
    dt = 20.0 / (n_frames - 1)
    kfs = []
    for i in range(n_frames):
        t = i * dt
        if i > 0 and i % step_every == 0:
            angle += rng.uniform(-math.pi * 0.42, math.pi * 0.42)
        vx = math.sin(angle) * speed * dt
        vz = -math.cos(angle) * speed * dt
        # keep displacement bounded inside verified outdoor scene envelope
        nx = max(-18.0, min(22.0, pos[0] + vx))
        nz = max(-12.0, min(22.0, pos[2] + vz))
        pos = [nx, CAM_HEIGHT, nz]
        kfs.append(kf_row(t, pos, [math.sin(angle), pitch, -math.cos(angle)]))
    return kfs


def gen_outdoor_fast_turn(rng):
    pos = [5.0, CAM_HEIGHT, 10.0]
    a0 = rng.uniform(-0.20, 0.20)
    t1 = rng.uniform(2.5, 6.5)
    d1 = rng.uniform(0.8, 1.4)
    ang1 = rng.choice([-1.0, 1.0]) * math.radians(rng.uniform(70.0, 115.0))
    t2 = rng.uniform(11.0, 15.0)
    d2 = rng.uniform(0.8, 1.4)
    ang2 = rng.choice([-1.0, 1.0]) * math.radians(rng.uniform(45.0, 95.0))
    pitch = rng.uniform(-0.13, -0.07)
    n_frames = 80
    kfs = []
    for i in range(n_frames):
        t = (i / (n_frames - 1)) * 20.0
        a = a0
        if t >= t1:
            p1 = min(1.0, (t - t1) / d1)
            a += ang1 * p1
        if t >= t2:
            p2 = min(1.0, (t - t2) / d2)
            a += ang2 * p2
        kfs.append(kf_row(t, pos, [math.sin(a), pitch, -math.cos(a)]))
    return kfs


def gen_outdoor_abrupt_jump(rng):
    pos1 = [5.0, CAM_HEIGHT, 10.0]
    a1 = rng.uniform(-0.35, 0.25)
    fwd1 = norm([math.sin(a1), -0.1, -math.cos(a1)])
    t_jump = rng.uniform(4.0, 9.0)
    pos2 = [
        rng.uniform(-16.0, 16.0),
        CAM_HEIGHT,
        rng.uniform(-8.0, 14.0),
    ]
    a2 = a1 + rng.choice([-1.0, 1.0]) * math.radians(rng.uniform(80.0, 150.0))
    fwd2 = norm([math.sin(a2), -0.1, -math.cos(a2)])
    n_frames = 80
    kfs = []
    for i in range(n_frames):
        t = (i / (n_frames - 1)) * 20.0
        if t < t_jump:
            kfs.append(kf_row(t, pos1, fwd1))
        else:
            kfs.append(kf_row(t, pos2, fwd2))
    return kfs


def gen_bonsai_fast_turn(rng):
    pos = [5.0, CAM_HEIGHT, 10.0]
    t1 = rng.uniform(2.5, 6.5)
    d1 = rng.uniform(0.8, 1.4)
    sign = rng.choice([-1.0, 1.0])
    ang1 = sign * math.radians(rng.uniform(65.0, 105.0))
    has_second = rng.random() < 0.7
    t2 = rng.uniform(11.0, 15.0)
    d2 = rng.uniform(0.9, 1.5)
    ang2 = -sign * math.radians(rng.uniform(45.0, 85.0)) if has_second else 0.0
    sway_x = rng.uniform(-1.5, 1.5)
    sway_z = rng.uniform(-1.5, 1.5)
    n_frames = 80
    kfs = []
    for i in range(n_frames):
        t = (i / (n_frames - 1)) * 20.0
        a = 0.0
        if t >= t1:
            a += ang1 * min(1.0, (t - t1) / d1)
        if t >= t2:
            a += ang2 * min(1.0, (t - t2) / d2)
        px = pos[0] + sway_x * math.sin(math.pi * t / 20.0)
        pz = pos[2] + sway_z * math.sin(math.pi * t / 20.0)
        kfs.append(kf_row(t, [px, CAM_HEIGHT, pz], [math.sin(a), -0.1, -math.cos(a)]))
    return kfs


def gen_bonsai_orbit_walk(rng):
    pos0 = [5.0, CAM_HEIGHT, 10.0]
    t1 = rng.uniform(2.0, 5.0)
    t2 = rng.uniform(8.0, 11.5)
    t3 = rng.uniform(14.0, 17.0)
    sign = rng.choice([-1.0, 1.0])
    a1 = sign * math.radians(rng.uniform(55.0, 95.0))
    a2 = -sign * math.radians(rng.uniform(35.0, 85.0))
    a3 = sign * math.radians(rng.uniform(45.0, 90.0))
    rx = rng.uniform(1.0, 2.4) * rng.choice([-1.0, 1.0])
    rz = rng.uniform(0.8, 2.2) * rng.choice([-1.0, 1.0])
    n_frames = 100
    kfs = []
    for i in range(n_frames):
        t = (i / (n_frames - 1)) * 20.0
        a = 0.0
        if t >= t1:
            a += a1 * min(1.0, (t - t1) / 1.5)
        if t >= t2:
            a += (a2 - a1) * min(1.0, (t - t2) / 1.8)
        if t >= t3:
            a += (a3 - a2) * min(1.0, (t - t3) / 1.5)
        px = pos0[0] + rx * math.sin(2.0 * math.pi * t / 20.0)
        pz = pos0[2] + rz * (1.0 - math.cos(2.0 * math.pi * t / 20.0)) * 0.5
        kfs.append(kf_row(t, [px, CAM_HEIGHT, pz], [math.sin(a), -0.1, -math.cos(a)]))
    return kfs


def load_scene_geometry():
    """Measured tile centres, camera parameters, motion anchor and root matrix of each scene, read from archived runs
    of the experiment harness. [artifact] Not distributed: the Outdoor tile geometry belongs to the private capture.
    The acceptance test below therefore cannot be rerun offline; traces/verify_traces.py instead regenerates every
    trajectory from its recorded seed and accepted attempt index and checks it byte for byte."""
    raise NotImplementedError("scene geometry for the acceptance test is not distributed; see traces/verify_traces.py")


def in_frustum_scale(centres, pos, fwd, cam, upscale=1.0):
    import numpy as np
    f = np.asarray(fwd, float)
    f /= np.linalg.norm(f)
    up = np.asarray(cam["up"], float)
    right = np.cross(f, up)
    if np.linalg.norm(right) < 1e-9:
        right = np.cross(f, [1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    upp = np.cross(right, f)
    d = centres - np.asarray(pos, float)
    z = d @ f
    tv = math.tan(math.radians(cam["fov"]) / 2.0) * upscale
    th = math.tan(math.radians(cam["fov"]) / 2.0) * cam["aspect"] * upscale
    return (z > cam["near"]) & (z < cam["far"]) & (np.abs(d @ right) <= z * th) & (np.abs(d @ upp) <= z * tv)


def eval_trace_geometry(sc, kfs, geom):
    import numpy as np
    import timelines  # experiment harness module (not distributed)
    pts, cam, anc, rmw = geom[sc]
    kf0 = kfs[0]
    cnts, masks = [], []
    for t in range(1, 21):
        kf = timelines.interp_kf(kfs, float(t))
        if sc == "outdoor":
            sc_pos = anc.get("trace_pos_scale", 200)
            pos_w = [anc["cameraPos"][i] + (kf["position"][i] - kf0["position"][i]) * sc_pos for i in range(3)]
            fwd_w = timelines.unit(kf["forward"])
            pos = [pos_w[0] / rmw[0], pos_w[1] / rmw[5], pos_w[2] / rmw[10]]
            fwd = timelines.unit([fwd_w[0] / rmw[0], fwd_w[1] / rmw[5], fwd_w[2] / rmw[10]])
        else:
            pos = [anc["pos"][i] + (kf["position"][i] - kf0["position"][i]) for i in range(3)]
            dyaw = math.atan2(kf["forward"][0], -kf["forward"][2]) - math.atan2(kf0["forward"][0], -kf0["forward"][2])
            c, s = math.cos(dyaw), math.sin(dyaw)
            dx, dy, dz = anc["look"]
            fwd = timelines.unit([dx * c - dz * s, dy, dx * s + dz * c])
        m = in_frustum_scale(pts, pos, fwd, cam, upscale=1.0)
        cnts.append(int(m.sum()))
        masks.append(m)
    union_n = int(np.any(masks, axis=0).sum())
    inter_n = int(np.all(masks, axis=0).sum())
    turnover = 1.0 - (inter_n / max(union_n, 1))
    return {"min_frus10": min(cnts), "med_frus10": int(np.median(cnts)), "max_frus10": max(cnts),
            "union_frus10": union_n, "inter_frus10": inter_n, "turnover": round(turnover, 3)}


def main():
    geom = load_scene_geometry()
    specs = []
    # outdoor: 12 seeded blocks (4 random_walk + 4 fast_turn + 4 abrupt_jump)
    for b in range(1, 13):
        style = "random_walk" if b <= 4 else ("fast_turn" if b <= 8 else "abrupt_jump")
        fn = {"random_walk": gen_outdoor_random_walk, "fast_turn": gen_outdoor_fast_turn, "abrupt_jump": gen_outdoor_abrupt_jump}[style]
        specs.append(("outdoor", f"trace_f2_od_b{b:02d}", style, BASE_SEED + 100 + b, fn, 20, 0.60))
    # bonsai: 12 seeded blocks (6 fast_turn + 6 orbit_walk)
    for b in range(1, 13):
        style = "fast_turn" if b <= 6 else "orbit_walk"
        fn = {"fast_turn": gen_bonsai_fast_turn, "orbit_walk": gen_bonsai_orbit_walk}[style]
        specs.append(("bonsai", f"trace_f2_bo_b{b:02d}", style, BASE_SEED + 200 + b, fn, 8, 0.50))

    manifest = []
    for sc, name, style, seed, fn, min_req, turn_req in specs:
        kfs = None
        ginfo = None
        used_attempt = 0
        for att in range(200):
            rng = random.Random(seed * 1000 + att)
            cand = fn(rng)
            gi = eval_trace_geometry(sc, cand, geom)
            if gi["min_frus10"] >= min_req and gi["turnover"] >= turn_req:
                kfs, ginfo, used_attempt = cand, gi, att
                break
        if kfs is None:
            raise RuntimeError(f"Failed to generate valid trace for {name}")
        p = OUT_DIR / f"{name}.json"
        raw = json.dumps(kfs, indent=2).encode("utf-8")
        p.write_bytes(raw)
        sha = hashlib.sha256(raw).hexdigest()
        rec = {"scene": sc, "trace": name, "style": style, "seed": seed, "attempt": used_attempt,
               "keyframes": len(kfs), "sha256": sha, **ginfo}
        manifest.append(rec)
        print(f"{sc:8s} {name:16s} {style:11s} seed={seed} att={used_attempt:2d} min={ginfo['min_frus10']:3d} med={ginfo['med_frus10']:3d} turn={ginfo['turnover']:.3f} sha={sha[:10]}")

    mp = OUT_DIR / "f2_traces_manifest.json"
    mp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {len(manifest)} traces and manifest {mp}")


if __name__ == "__main__":
    main()
