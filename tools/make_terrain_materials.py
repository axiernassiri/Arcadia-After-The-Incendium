"""Paints the map's tiling terrain materials: assets/terrain/<name>.png, 512 x 512, seamless.

grass, forest (tree canopy), rock, snow, sand and fields (a patchwork of farmland), plus water
(wave heights the sea shader scrolls and lights). The map shader
blends them by the masks tools/make_map_fx.py bakes from each province's terrain, under the
political colours. Everything is generated on a torus (noise blurred with wrap-around, trees and
dunes that repeat exactly), so the tiles join without seams. The palette is muted to sit with the
parchment-and-ink look of the rest of the game. Needs numpy, scipy and Pillow.

Usage: python tools/make_terrain_materials.py
"""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "terrain"
N = 512
rng = np.random.default_rng(4289)


def fbm(octaves=5, base=64.0, gain=0.5) -> np.ndarray:
    """Seamless fractal noise in 0..1."""
    out = np.zeros((N, N), np.float32)
    amp, total, scale = 1.0, 0.0, base
    for _ in range(octaves):
        n = ndimage.gaussian_filter(rng.random((N, N)).astype(np.float32), scale / 3.0, mode="wrap")
        n = (n - n.min()) / max(1e-6, n.max() - n.min())
        out += n * amp
        total += amp
        amp *= gain
        scale /= 2.0
    return out / total


def shade(height: np.ndarray, strength: float) -> np.ndarray:
    """Light from the north-west on a seamless height field: ~1.0 flat, brighter facing the light."""
    hy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 0.5
    hx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 0.5
    nx, ny, nz = -hx * strength, -hy * strength, np.ones_like(hx)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    lit = (nx * -0.5 + ny * -0.5 + nz * 0.7071) / norm
    return lit / 0.7071


def ramp(t: np.ndarray, *stops) -> np.ndarray:
    """Colour ramp: stops are (position, (r, g, b))."""
    t = np.clip(t, 0.0, 1.0)
    out = np.zeros(t.shape + (3,), np.float32)
    pos = [s[0] for s in stops]
    for c in range(3):
        out[..., c] = np.interp(t, pos, [s[1][c] for s in stops])
    return out


def save(name: str, rgb: np.ndarray) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    img = np.clip(rgb * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(img, "RGB").save(OUT / f"{name}.png", optimize=True)
    print(f"assets/terrain/{name}.png")


def grass() -> np.ndarray:
    patches = fbm(5, 96.0)
    fine = fbm(3, 6.0)
    tufts = (fbm(2, 3.0) > 0.62).astype(np.float32) * 0.5
    t = patches * 0.85 + fine * 0.15
    col = ramp(t, (0.0, (0.38, 0.46, 0.24)), (0.5, (0.47, 0.54, 0.29)), (1.0, (0.58, 0.61, 0.35)))
    col *= (1.0 - tufts * 0.08)[..., None]
    return col * shade(patches * 4.0 + fine * 0.4, 6.0)[..., None] ** 0.45


def forest() -> np.ndarray:
    """Tree crowns seen from above: domes, lit from the north-west, darker in the gaps."""
    height = np.zeros((N, N), np.float32)
    tint = np.zeros((N, N), np.float32)
    for _ in range(760):
        cx, cy = rng.random(2) * N
        r = rng.uniform(9.0, 17.0)
        k = int(r) + 1
        xs = (np.arange(int(cx) - k, int(cx) + k + 1)) % N
        ys = (np.arange(int(cy) - k, int(cy) + k + 1)) % N
        gx, gy = np.meshgrid(np.arange(int(cx) - k, int(cx) + k + 1) - cx, np.arange(int(cy) - k, int(cy) + k + 1) - cy)
        d = np.sqrt(gx * gx + gy * gy) / r
        dome = np.where(d < 1.0, np.sqrt(np.clip(1.0 - d * d, 0.0, 1.0)) * r * 0.6, 0.0).astype(np.float32)
        block = height[np.ix_(ys, xs)]
        take = dome > block
        block[take] = dome[take]
        height[np.ix_(ys, xs)] = block
        tb = tint[np.ix_(ys, xs)]
        tb[take] = rng.random()
        tint[np.ix_(ys, xs)] = tb
    height += fbm(3, 4.0) * 1.5
    gaps = np.clip(height / 4.0, 0.0, 1.0)
    col = ramp(tint * 0.6 + fbm(4, 80.0) * 0.4,
               (0.0, (0.17, 0.27, 0.15)), (0.5, (0.23, 0.35, 0.18)), (1.0, (0.33, 0.42, 0.21)))
    col *= (0.45 + 0.55 * gaps)[..., None]
    return col * np.clip(shade(height, 0.9), 0.55, 1.35)[..., None]


def rock() -> np.ndarray:
    ridged = 1.0 - np.abs(fbm(6, 120.0) * 2.0 - 1.0)
    detail = fbm(4, 10.0)
    yy = np.arange(N)[:, None] * np.ones((1, N))
    warp = fbm(4, 90.0) * 40.0
    strata = 0.5 + 0.5 * np.sin((yy + warp) * 2.0 * np.pi * 9.0 / N)   # 9 bands: repeats exactly
    height = ridged * 6.0 + detail * 1.5 + strata * 0.6
    t = ridged * 0.55 + detail * 0.25 + strata * 0.2
    col = ramp(t, (0.0, (0.36, 0.33, 0.30)), (0.5, (0.50, 0.47, 0.42)), (1.0, (0.66, 0.63, 0.57)))
    cracks = np.clip((fbm(3, 5.0) - 0.68) * 6.0, 0.0, 1.0)
    col *= (1.0 - cracks * 0.35)[..., None]
    return col * np.clip(shade(height, 1.6), 0.5, 1.4)[..., None]


def snow() -> np.ndarray:
    drifts = fbm(5, 110.0)
    xx = np.arange(N)[None, :] * np.ones((N, 1))
    yy = np.arange(N)[:, None] * np.ones((1, N))
    streaks = 0.5 + 0.5 * np.sin((xx * 3.0 + yy) * 2.0 * np.pi * 4.0 / N + fbm(3, 60.0) * 6.0)
    height = drifts * 5.0 + streaks * 0.5
    lit = np.clip(shade(height, 2.0), 0.7, 1.15)
    base = ramp(drifts, (0.0, (0.80, 0.84, 0.90)), (1.0, (0.93, 0.94, 0.96)))
    blue_shadow = np.array([0.80, 0.86, 1.0], np.float32)
    col = base * lit[..., None]
    col = np.where((lit < 1.0)[..., None], col * (blue_shadow + (1.0 - blue_shadow) * lit[..., None]), col)
    return col


def sand() -> np.ndarray:
    xx = np.arange(N)[None, :] * np.ones((N, 1))
    yy = np.arange(N)[:, None] * np.ones((1, N))
    warp = fbm(4, 100.0) * 9.0
    ripples = 0.5 + 0.5 * np.sin((xx + yy * 2.0) * 2.0 * np.pi * 7.0 / N + warp)   # periods divide the tile
    dunes = fbm(5, 140.0)
    height = dunes * 6.0 + ripples * 0.8
    col = ramp(dunes * 0.7 + ripples * 0.3, (0.0, (0.66, 0.55, 0.36)), (0.5, (0.75, 0.65, 0.45)), (1.0, (0.84, 0.75, 0.55)))
    col *= (0.94 + fbm(2, 2.0) * 0.1)[..., None]
    return col * np.clip(shade(height, 1.4), 0.6, 1.3)[..., None]


def _cuts(total: int, parts: int, least: int) -> list:
    """Split `total` into `parts` random lengths of at least `least` (boundaries 0 and total)."""
    w = rng.random(parts) + 0.35
    w = (w / w.sum() * (total - least * parts)).astype(int) + least
    w[-1] += total - w.sum()
    return [0] + list(np.cumsum(w))


def fields() -> np.ndarray:
    """A patchwork of fields of different sizes, row by row like bricks, each with its own crop
    colour and furrow direction, separated by wobbly hedges."""
    crops = [(0.52, 0.56, 0.30), (0.62, 0.60, 0.33), (0.71, 0.63, 0.38), (0.45, 0.50, 0.27),
             (0.56, 0.47, 0.32), (0.66, 0.66, 0.42), (0.40, 0.47, 0.26)]
    col = np.zeros((N, N, 3), np.float32)
    hedge = np.zeros((N, N), np.float32)
    rows = _cuts(N, 5, 60)
    for r in range(len(rows) - 1):
        y0, y1 = rows[r], rows[r + 1]
        cols = _cuts(N, int(rng.integers(3, 6)), 60)
        for c in range(len(cols) - 1):
            x0, x1 = cols[c], cols[c + 1]
            yy, xx = np.mgrid[y0:y1, x0:x1]
            colour = np.array(crops[rng.integers(len(crops))], np.float32)
            period = float(rng.integers(5, 9))
            kind = rng.integers(3)
            along = yy if kind == 0 else (xx if kind == 1 else (xx + yy) * 0.7071)
            stripes = 0.5 + 0.5 * np.sin(along * 2.0 * np.pi / period)
            col[y0:y1, x0:x1] = colour[None, None, :] * (0.90 + 0.12 * stripes[..., None])
            hedge[y0:min(y0 + 3, N), x0:x1] = 1.0
            hedge[y0:y1, x0:min(x0 + 3, N)] = 1.0
    hedge = np.clip(ndimage.gaussian_filter(hedge, 0.8, mode="wrap") * 1.6, 0.0, 1.0)
    col = col * (1.0 - hedge[..., None] * 0.5) + np.array([0.20, 0.27, 0.15]) * hedge[..., None] * 0.5
    return col * (0.92 + fbm(3, 20.0) * 0.16)[..., None]


def water() -> np.ndarray:
    """Wave heights for the sea (all three channels the same): long swells plus finer chop. The
    shader scrolls two copies against each other and lights the slopes."""
    xx = np.arange(N)[None, :] * np.ones((N, 1))
    yy = np.arange(N)[:, None] * np.ones((1, N))
    warp = fbm(4, 120.0) * 10.0
    swell = 0.5 + 0.5 * np.sin((xx * 2.0 + yy) * 2.0 * np.pi * 5.0 / N + warp)   # periods divide the tile
    chop = fbm(5, 40.0)
    h = swell * 0.22 + chop * 0.78
    h = (h - h.min()) / (h.max() - h.min())
    return np.repeat(h[..., None], 3, axis=2)


def main() -> None:
    for name, fn in [("grass", grass), ("forest", forest), ("rock", rock), ("snow", snow), ("sand", sand), ("fields", fields), ("water", water)]:
        save(name, fn())


if __name__ == "__main__":
    main()
