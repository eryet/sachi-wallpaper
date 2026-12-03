"""Shared helpers for the Sachi "live" layer pipeline.

Everything works in ART coordinates: the 708 x 970 crop of the source PNG
that starts at (130, 81) on the 1920 x 1080 wallpaper canvas. "Left" and
"right" always mean SCREEN left/right.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from scipy import sparse
from scipy.sparse.linalg import splu

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "images/sachi_ai_scale.png"
OLD_LAYERS = ROOT / "images/sachi-rig"
OUT = ROOT / "images/sachi-live"
BUILD = ROOT / ".live-build"
BOX = (130, 81, 838, 1051)
W, H = 708, 970

# Bottom-to-top paint order. The hood stands between the camera and the
# neck, chin and hair ends, so the clothing is the front-most layer.
STACK = ["back", "lockL", "neck", "face", "wisp", "lockR", "top", "body"]
INDEX = {name: i + 1 for i, name in enumerate(STACK)}  # 0 = transparent


def load_source() -> np.ndarray:
    """Source crop as float RGBA in 0..1 (straight alpha)."""
    image = Image.open(SOURCE).convert("RGBA").crop(BOX)
    data = np.asarray(image).astype(np.float64) / 255.0
    # The upscaler left alpha 250..254 inside the figure; treat it as opaque.
    alpha = data[:, :, 3]
    alpha[alpha >= 250 / 255] = 1.0
    # The cutout was matted against white: its soft edge pixels carry a pale
    # tint that shows as a hairline around the figure on a dark wallpaper.
    # Every silhouette edge is inked, so an edge pixel may only be as light
    # as the nearest solid pixel (darken only; alpha is untouched).
    solid = alpha >= 0.98
    _, (iy, ix) = ndi.distance_transform_edt(~solid, return_indices=True)
    edge = (alpha > 0) & ~solid
    data[edge, :3] = np.minimum(data[edge, :3], data[iy[edge], ix[edge], :3])
    return data


def luminance(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def disk(radius: float) -> np.ndarray:
    r = int(np.ceil(radius))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return (xx * xx + yy * yy) <= radius * radius + 1e-6


def dilate(mask: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0:
        return mask.copy()
    return ndi.distance_transform_edt(~mask) <= radius


def erode(mask: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0:
        return mask.copy()
    return ndi.distance_transform_edt(mask) > radius


def polygon_mask(points, supersample: int = 1) -> np.ndarray:
    """Boolean (or coverage, when supersampled) mask of a polygon in art space."""
    s = supersample
    image = Image.new("L", (W * s, H * s), 0)
    ImageDraw.Draw(image).polygon([(x * s, y * s) for x, y in points], fill=255)
    if s > 1:
        image = image.resize((W, H), Image.BOX)
        return np.asarray(image).astype(np.float64) / 255.0
    return np.asarray(image) > 127


def stroke_mask(points, width: float, supersample: int = 4, taper=None) -> np.ndarray:
    """Antialiased coverage of a round-capped polyline.

    taper: optional list of per-point width multipliers (interpolated)."""
    s = supersample
    image = Image.new("L", (W * s, H * s), 0)
    draw = ImageDraw.Draw(image)
    pts = [(float(x), float(y)) for x, y in points]
    widths = [width * (taper[i] if taper else 1.0) for i in range(len(pts))]
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        steps = max(2, int(np.hypot(x1 - x0, y1 - y0) * 2))
        for k in range(steps + 1):
            u = k / steps
            x, y = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
            r = (widths[i] + (widths[i + 1] - widths[i]) * u) * 0.5
            if r <= 0.02:
                continue
            draw.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=255)
    return np.asarray(image.resize((W, H), Image.BOX)).astype(np.float64) / 255.0


def smooth_path(points, samples_per_segment: int = 12):
    """Catmull-Rom interpolation through control points."""
    p = np.asarray(points, dtype=np.float64)
    if len(p) < 3:
        return [tuple(v) for v in p]
    ext = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(samples_per_segment):
            t = k / samples_per_segment
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                                    + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)))
    out.append(tuple(p[-1]))
    return out


def harmonic_fill(values: np.ndarray, known: np.ndarray, unknown: np.ndarray,
                  guide_weight: np.ndarray | None = None) -> np.ndarray:
    """Fill `unknown` pixels by solving Laplace's equation.

    `known` pixels act as Dirichlet boundary values; pixels in neither mask
    are ignored (natural boundary), so an open region extends its nearest
    colours outward smoothly. `values` is HxWxC. Optional `guide_weight`
    (HxW, >0) lowers the conductance across pixels, which keeps a colour
    edge from bleeding through a barrier."""
    result = values.copy()
    unknown = unknown & ~known
    count = int(unknown.sum())
    if not count:
        return result
    index = -np.ones(unknown.shape, dtype=np.int64)
    index[unknown] = np.arange(count)
    ys, xs = np.nonzero(unknown)
    rows, cols, data = [], [], []
    diagonal = np.zeros(count)
    rhs = np.zeros((count, values.shape[2]))
    weight = guide_weight if guide_weight is not None else np.ones(unknown.shape)
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        ny, nx = ys + dy, xs + dx
        inside = (ny >= 0) & (ny < unknown.shape[0]) & (nx >= 0) & (nx < unknown.shape[1])
        i = np.nonzero(inside)[0]
        ny, nx = ny[i], nx[i]
        w = 2.0 / (1.0 / weight[ys[i], xs[i]] + 1.0 / weight[ny, nx])
        is_unknown = unknown[ny, nx]
        is_known = known[ny, nx]
        j = i[is_unknown]
        rows.append(j)
        cols.append(index[ny[is_unknown], nx[is_unknown]])
        data.append(-w[is_unknown])
        np.add.at(diagonal, j, w[is_unknown])
        k = i[is_known]
        np.add.at(diagonal, k, w[is_known])
        np.add.at(rhs, k, values[ny[is_known], nx[is_known]] * w[is_known][:, None])
    # A faint pull toward the existing value keeps the system non-singular for
    # unknown islands that touch no known pixel; elsewhere it is negligible.
    epsilon = 1e-7
    diagonal += epsilon
    rhs += epsilon * values[ys, xs]
    matrix = sparse.csc_matrix(
        (np.concatenate(data + [diagonal]),
         (np.concatenate(rows + [np.arange(count)]), np.concatenate(cols + [np.arange(count)]))),
        shape=(count, count))
    solver = splu(matrix)
    solution = np.column_stack([solver.solve(rhs[:, c]) for c in range(values.shape[2])])
    # Components that touch no known pixel are singular in theory; guard them.
    solution = np.where(np.isfinite(solution), solution, 0.0)
    result[ys, xs] = solution
    return result


def over(top: np.ndarray, bottom: np.ndarray) -> np.ndarray:
    """Straight-alpha `top` over straight-alpha `bottom` (both HxWx4, 0..1)."""
    at, ab = top[..., 3:4], bottom[..., 3:4]
    alpha = at + ab * (1 - at)
    rgb = np.where(alpha > 1e-6, (top[..., :3] * at + bottom[..., :3] * ab * (1 - at)) / np.maximum(alpha, 1e-6), 0.0)
    return np.concatenate([rgb, alpha], axis=2)


def save_rgba(path: Path, data: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = np.clip(np.rint(data * 255.0), 0, 255).astype(np.uint8)
    # Fully transparent texels keep no colour (smaller files, no stray fringes).
    out[out[..., 3] == 0] = 0
    Image.fromarray(out, "RGBA").save(path, optimize=True)


def load_rgba(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA")).astype(np.float64) / 255.0


def preview(data: np.ndarray, background=(200, 90, 160)) -> Image.Image:
    """Flatten an RGBA float image onto a flat colour for inspection."""
    bg = np.array(background, dtype=np.float64) / 255.0
    a = data[..., 3:4]
    return Image.fromarray(np.clip(np.rint((data[..., :3] * a + bg * (1 - a)) * 255), 0, 255).astype(np.uint8), "RGB")
