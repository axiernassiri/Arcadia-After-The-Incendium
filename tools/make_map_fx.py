"""Bakes map/<layer>_fx.png: the extra data the map shader needs to look finished.

  R = distance to the nearest province edge, in texels / MAX_DIST, lightly blurred. The shader draws
      borders as iso-lines of this field, so they come out smooth and anti-aliased at every zoom
      instead of following the pixel staircase of the province index (the technique Paradox games
      and most EU4-style renderers use).
  B = the same distance measured from the true edge between pixels and blurred much more, so its
      iso-lines are smooth curves even a few texels out: the shader uses it when zoomed in, where a
      line has to cover the whole pixel staircase between two province colours.
  A = how far out to sea: sqrt(distance from the nearest land / SEA_RANGE), 0 on land and at the
      shore, 1 in the open ocean. The shader colours the water by it (shallow to deep) and puts
      foam on the shore.
  G = relief shading, 0.5 = flat: a height field made from each province's terrain (mountains high
      and rugged, hills rolling, plains flat), blended across province edges and lit from the
      north-west like a hand-drawn map's hill shading.

Also bakes map/<layer>_mat.png (RGBA: grass, forest, rock, snow) and map/<layer>_mat2.png (R: sand,
G: fields): how much of each tiling material (assets/terrain, tools/make_terrain_materials.py) covers
each pixel. They follow each province's terrain, blend across province lines with a noisy edge, put
snow on the high peaks and bare rock on steep slopes. Where all are 0 (the sea, the abyss) the
shader keeps the painted terrain colour.

Run after the map changes (tools/build_world.py calls it):  python tools/make_map_fx.py
Needs numpy, scipy and Pillow.
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
MAX_DIST = 8.0          # texels covered by the distance channel
SEA_RANGE = 110.0       # texels from the shore to the deep ocean
WRAP_LAYERS = {"ground"}  # the world loops east-west: edges must match across the seam

MATERIALS = ["grass", "forest", "rock", "snow", "sand", "fields"]
# terrain -> share of each material (missing = 0). Terrain not listed is grass.
MIX = {
    "grassland": {"grass": 1.0}, "coast": {"grass": 0.75, "sand": 0.25}, "farmland": {"fields": 0.85, "grass": 0.15},
    "forest": {"forest": 1.0}, "jungle": {"forest": 1.0}, "hills": {"grass": 0.6, "rock": 0.25, "forest": 0.15},
    "mountains": {"rock": 0.85, "snow": 0.15}, "volcanic": {"rock": 1.0}, "fortress": {"rock": 0.55, "grass": 0.45},
    "tundra": {"grass": 0.45, "snow": 0.55}, "glacier": {"snow": 1.0}, "drylands": {"sand": 0.8, "grass": 0.2},
    "wasteland": {"sand": 0.55, "rock": 0.45}, "anomalous": {"rock": 0.6, "grass": 0.4}, "skyland": {"grass": 0.85, "forest": 0.15},
    "abyss": {},
}

# terrain -> (height 0..1, roughness 0..1)
RELIEF = {
    "mountains": (1.00, 1.00), "volcanic": (0.85, 0.90), "fortress": (0.40, 0.45),
    "hills": (0.45, 0.55), "glacier": (0.30, 0.35), "anomalous": (0.30, 0.50),
    "tundra": (0.14, 0.20), "forest": (0.12, 0.25), "jungle": (0.10, 0.25),
    "drylands": (0.08, 0.20), "wasteland": (0.10, 0.30), "skyland": (0.12, 0.30),
    "grassland": (0.04, 0.10), "farmland": (0.03, 0.06), "coast": (0.02, 0.08),
    "abyss": (0.00, 0.00),
}


def load_ids(layer: str) -> np.ndarray:
    img = np.asarray(Image.open(ROOT / "map" / f"{layer}_index.png").convert("RGB")).astype(np.int32)
    return img[:, :, 0] + img[:, :, 1] * 256


def edges(ids: np.ndarray, wrap: bool) -> np.ndarray:
    """Pixels that touch a different province (4-neighbourhood)."""
    e = np.zeros(ids.shape, bool)
    e[:, :-1] |= ids[:, :-1] != ids[:, 1:]
    e[:, 1:] |= ids[:, 1:] != ids[:, :-1]
    e[:-1, :] |= ids[:-1, :] != ids[1:, :]
    e[1:, :] |= ids[1:, :] != ids[:-1, :]
    if wrap:
        seam = ids[:, 0] != ids[:, -1]
        e[:, 0] |= seam
        e[:, -1] |= seam
    return e


def with_wrap(a: np.ndarray, pad: int, wrap: bool) -> np.ndarray:
    return np.pad(a, ((0, 0), (pad, pad)), mode="wrap" if wrap else "edge")


def fractal_noise(shape, rng, octaves=5, base=48.0, wrap=False) -> np.ndarray:
    """Smooth value noise in 0..1 (sum of blurred random fields)."""
    out = np.zeros(shape, np.float32)
    amp, total, scale = 1.0, 0.0, base
    for _ in range(octaves):
        n = rng.random(shape).astype(np.float32)
        n = ndimage.gaussian_filter(n, scale / 3.0, mode="wrap" if wrap else "reflect")
        n = (n - n.min()) / max(1e-6, n.max() - n.min())
        out += n * amp
        total += amp
        amp *= 0.5
        scale /= 2.0
    return out / total


def bake(layer: str, terrain_of: dict) -> None:
    ids = load_ids(layer)
    h, w = ids.shape
    wrap = layer in WRAP_LAYERS
    pad = 24

    # --- border distance -----------------------------------------------------------------
    e = with_wrap(edges(ids, wrap), pad, wrap)
    dist = ndimage.distance_transform_edt(~e).astype(np.float32)
    fine = ndimage.gaussian_filter(dist, 0.9)[:, pad:pad + w]   # rounds off the staircase
    r = np.clip(fine / MAX_DIST, 0.0, 1.0)
    smooth = ndimage.gaussian_filter(dist + 0.5, 1.7)[:, pad:pad + w]   # edge pixels sit half a texel from the edge
    b = np.clip((smooth - 1.0) / MAX_DIST, 0.0, 1.0)   # the blur lifts the edge by ~1 texel: put it back near 0.5

    # --- relief ----------------------------------------------------------------------------
    height_of = np.zeros(int(ids.max()) + 1, np.float32)
    rough_of = np.zeros(int(ids.max()) + 1, np.float32)
    for pid, terr in terrain_of.items():
        if pid < len(height_of):
            height_of[pid], rough_of[pid] = RELIEF.get(terr, (0.05, 0.1))
    land = ids > 0
    base = with_wrap(height_of[ids], pad, wrap)
    rough = with_wrap(rough_of[ids], pad, wrap)
    base = ndimage.gaussian_filter(base, 16.0)      # ranges rise and fall across province lines, not along them
    rough = ndimage.gaussian_filter(rough, 12.0)
    rng = np.random.default_rng(4289)
    shape = base.shape
    ridged = 1.0 - np.abs(fractal_noise(shape, rng, 5, 40.0) * 2.0 - 1.0)   # sharp crests for mountains
    soft = fractal_noise(shape, rng, 4, 70.0)
    height = base * (0.25 + 0.75 * ridged * rough) + soft * 0.08 * (0.3 + rough)
    height = height[:, pad:pad + w]
    # hill shading: light from the north-west, 45 degrees up
    gy, gx = np.gradient(ndimage.gaussian_filter(height, 1.2) * 22.0)
    nx, ny, nz = -gx, -gy, np.ones_like(gx)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    lx, ly, lz = -0.5, -0.5, 0.7071
    shade = (nx * lx + ny * ly + nz * lz) / norm
    flat = lz
    g = np.clip(0.5 + (shade - flat) * 1.6, 0.0, 1.0)
    g = np.where(land, g, 0.5)

    # --- materials ---------------------------------------------------------------------------
    share = {m: np.zeros(int(ids.max()) + 1, np.float32) for m in MATERIALS}
    for pid, terr in terrain_of.items():
        if pid < len(height_of):
            for m, v in MIX.get(terr, {"grass": 1.0}).items():
                share[m][pid] = v
    slope = np.sqrt(gx * gx + gy * gy)
    weights = {}
    for i, m in enumerate(MATERIALS):
        wm = ndimage.gaussian_filter(with_wrap(share[m][ids], pad, wrap), 8.0)[:, pad:pad + w]
        # break the blend line up so materials meet in ragged, natural edges
        n = fractal_noise((h, w + 2 * pad), rng, 4, 36.0)[:, pad:pad + w]
        wm = np.clip(wm * (0.3 + 1.4 * n), 0.0, None)
        weights[m] = wm
    peaks = np.clip((height - 0.55) / 0.25, 0.0, 1.0) * np.clip(weights["rock"] * 2.0, 0.0, 1.0)
    weights["snow"] += peaks * 1.5                                         # snow caps the high peaks
    weights["rock"] += np.clip((slope - 0.35) * 1.5, 0.0, 1.0) * 0.6      # bare rock on steep slopes
    covered = np.clip(sum(ndimage.gaussian_filter(with_wrap(share[m][ids], pad, wrap), 2.0)[:, pad:pad + w] for m in MATERIALS), 0.0, 1.0)
    total = sum(weights.values()) + 1e-6
    for m in MATERIALS:
        weights[m] = np.where(land, weights[m] / total * covered, 0.0)
    mat = np.zeros((h, w, 4), np.uint8)
    for i, m in enumerate(["grass", "forest", "rock", "snow"]):
        mat[:, :, i] = np.round(np.clip(weights[m], 0, 1) * 255.0)
    mat2 = np.zeros((h, w, 3), np.uint8)
    mat2[:, :, 0] = np.round(np.clip(weights["sand"], 0, 1) * 255.0)
    mat2[:, :, 1] = np.round(np.clip(weights["fields"], 0, 1) * 255.0)
    Image.fromarray(mat, "RGBA").save(ROOT / "map" / f"{layer}_mat.png", optimize=True)
    Image.fromarray(mat2, "RGB").save(ROOT / "map" / f"{layer}_mat2.png", optimize=True)

    # --- sea depth: distance from the nearest land, smoothed so the shelf curves gently ---------
    wpad = 128
    sea = np.pad(ids == 0, ((0, 0), (wpad, wpad)), mode="wrap" if wrap else "edge")
    shore = ndimage.distance_transform_edt(sea).astype(np.float32)
    shore = ndimage.gaussian_filter(shore, 2.0)[:, wpad:wpad + w]
    a = np.where(ids == 0, np.sqrt(np.clip(shore / SEA_RANGE, 0.0, 1.0)), 0.0)

    out = np.zeros((h, w, 4), np.uint8)
    out[:, :, 0] = np.round(r * 255.0)
    out[:, :, 1] = np.round(g * 255.0)
    out[:, :, 2] = np.round(b * 255.0)
    out[:, :, 3] = np.round(a * 255.0)
    Image.fromarray(out, "RGBA").save(ROOT / "map" / f"{layer}_fx.png", optimize=True)
    print(f"{layer}: {w}x{h} -> map/{layer}_fx.png")


def main() -> None:
    provinces = json.loads((ROOT / "data" / "provinces.json").read_text(encoding="utf-8"))["provinces"]
    for layer in ("ground", "sky"):
        bake(layer, {int(p["id"]): p["terrain"] for p in provinces if p.get("layer") == layer})


if __name__ == "__main__":
    main()
