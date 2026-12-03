"""Paint the blink frames for both eyes.

Nothing is redrawn by hand. Each eye gets two guide curves:

    lash   - runs along the underside of the upper lash band (eye open)
    closed - the line the lid comes to rest on (a shallow arc on the lower lid)

Everything the artist drew above `lash` (the lash band with its tips) is
carried from one curve to the other, bent to follow it and thinned on the
way; painted eyelid skin appears above it and the open eye stays where it
is until the lid covers it. At closure 0 the result is the untouched
artwork, so the first blink frame follows the open eye without a switch.

Outputs images/sachi-live/eyes/<side>-<n>.png (transparent outside the area
a blink can change, aligned to the 708 x 970 art) and returns their
metadata for the atlas packer.
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree

from common import BUILD, H, OUT, W, dilate, harmonic_fill, load_rgba, luminance, polygon_mask, save_rgba

FRAMES = 8           # closure levels 1/8 .. 8/8 (0 is the face layer itself)
SUPERSAMPLE = 4      # sub-samples per pixel edge
STEP = 0.25          # px between curve samples

# Art coordinates. `outline` loosely surrounds everything that belongs to the
# eye (and must stay on skin); `extend` is how far the lash band continues
# beyond the two ends of the guide curves (its outer tips).
EYES = {
    "left": {
        "outline": [(94, 331), (98, 321), (112, 313), (126, 305), (140, 299), (153, 298), (166, 303), (178, 314),
                    (189, 329), (194, 348), (191, 366), (184, 385), (176, 396), (160, 400), (140, 400), (126, 397),
                    (112, 388), (102, 375), (96, 357), (92, 343)],
        "lash": [(101, 346), (106, 340.5), (113, 335.5), (121, 331), (129, 326.5), (137, 324.5), (145, 326.5),
                 (152, 332), (160, 335.5), (168, 337), (176, 340), (182, 345), (187, 352)],
        "closed": [(102, 365), (107, 373), (115, 380), (126, 385), (139, 388), (152, 388.5), (164, 386.5),
                   (174, 382), (181, 375.5), (186, 367)],
        "extend": (11, 5),
        "thickness": 6.0,
    },
    "right": {
        "outline": [(308, 338), (315, 327), (332, 321), (350, 318), (368, 319), (386, 324), (402, 334), (417, 347),
                    (431, 359), (441, 368), (441, 386), (433, 395), (424, 400), (414, 406), (405, 416), (403, 424),
                    (392, 429), (372, 425), (352, 417), (338, 407), (326, 394), (319, 376), (314, 361), (304, 355)],
        "lash": [(321, 349), (328, 345.5), (336, 342.5), (345, 340), (354, 338), (363, 338), (372, 342), (381, 348),
                 (390, 352), (399, 355), (408, 360), (416, 367), (423, 375), (429, 384)],
        "closed": [(323, 368), (328, 380), (336, 392), (347, 401), (360, 408), (374, 412.5), (388, 414),
                   (401, 411), (412, 404), (421, 396), (429, 386)],
        "extend": (15, 9),
        "thickness": 6.6,
    },
}


def resample(points):
    """Dense samples of a guide curve with their running arc length."""
    pts = np.asarray(points, dtype=np.float64)
    chord = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    fx, fy = PchipInterpolator(chord, pts[:, 0]), PchipInterpolator(chord, pts[:, 1])
    s = np.linspace(0, chord[-1], 4000)
    dense = np.column_stack([fx(s), fy(s)])
    length = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(dense, axis=0).T))])
    return dense, length


def paired_curves(eye):
    """Lash and closed curves sampled at matching fractions of their length."""
    lash, lash_len = resample(eye["lash"])
    closed, closed_len = resample(eye["closed"])
    count = int(round(max(lash_len[-1], closed_len[-1]) / STEP)) + 1
    u = np.linspace(0, 1, count)
    pick = lambda dense, length: np.column_stack(
        [np.interp(u * length[-1], length, dense[:, 0]), np.interp(u * length[-1], length, dense[:, 1])])
    return pick(lash, lash_len), pick(closed, closed_len)


def with_frame(core, extend):
    """Append straight continuations and return points, tangents, normals."""
    before, after = (int(round(e / STEP)) for e in extend)
    t0 = core[0] - core[4]
    t0 /= np.hypot(*t0)
    t1 = core[-1] - core[-5]
    t1 /= np.hypot(*t1)
    head = core[0] + t0 * (np.arange(before, 0, -1)[:, None] * STEP)
    tail = core[-1] + t1 * (np.arange(1, after + 1)[:, None] * STEP)
    points = np.vstack([head, core, tail])
    tangent = np.gradient(points, axis=0)
    tangent /= np.maximum(np.hypot(tangent[:, 0], tangent[:, 1]), 1e-9)[:, None]
    normal = np.column_stack([tangent[:, 1], -tangent[:, 0]])    # points "up", into the lash band
    return points, tangent, normal


def project(points, tangent, normal, q):
    """Nearest curve sample for each query point and its local coordinates."""
    _, index = cKDTree(points).query(q)
    r = q - points[index]
    return index, (r * tangent[index]).sum(axis=1), (r * normal[index]).sum(axis=1)


def analyse(face, eye):
    colour = face[:, :, :3]
    lum = luminance(colour)
    region = polygon_mask(eye["outline"])
    # Skin as it would be without the eye: continued inward from clean skin
    # around it (never from hair, ink or the fill hidden under the strand).
    ring = dilate(region, 7.0) & ~region
    ring &= (lum > 0.3) & ~dilate(lum < 0.25, 2.5) & (face[:, :, 3] > 0.999)
    skin = harmonic_fill(colour.copy(), ring, region)
    stuff = dilate(region & (np.abs(colour - skin).max(axis=2) > 0.03), 1.4) & region
    lid = harmonic_fill(colour.copy(), ring | (region & ~stuff), stuff)

    lash_core, closed_core = paired_curves(eye)
    lash = with_frame(lash_core, eye["extend"])
    closed = with_frame(closed_core, eye["extend"])
    # Thickness of the lash band above each curve sample.
    ys, xs = np.nonzero(stuff)
    q = np.column_stack([xs + 0.5, ys + 0.5])
    index, along, across = project(*lash, q)
    band = np.zeros((H, W), bool)
    above = across >= 0
    band[ys[above], xs[above]] = True
    thick = np.zeros(len(lash[0]))
    np.maximum.at(thick, index[above], across[above] + 0.5)
    thick = ndi.gaussian_filter1d(ndi.maximum_filter1d(thick, 25), 8)
    return {"lash": lash, "closed": closed, "thick": thick, "lid": lid, "stuff": stuff, "band": band,
            "region": region, "difference": colour - lid}


def render(face, eye, geometry, closure):
    """The face with this eye closed by `closure` (0..1); returns RGB."""
    colour = face[:, :, :3]
    lid, difference = geometry["lid"], geometry["difference"]
    (a_points, a_tangent, a_normal), (b_points, _, _) = geometry["lash"], geometry["closed"]
    before = int(round(eye["extend"][0] / STEP))
    after = int(round(eye["extend"][1] / STEP))
    core = a_points[before:len(a_points) - after] * (1 - closure) + b_points[before:len(b_points) - after] * closure
    points, tangent, normal = with_frame(core, eye["extend"])
    squash = 1 - closure * (1 - np.minimum(1.0, eye["thickness"] / np.maximum(geometry["thick"], 1e-6)))

    ys, xs = np.nonzero(dilate(geometry["region"], 2.0))
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    s = SUPERSAMPLE
    gy, gx = np.mgrid[y0 * s:y1 * s, x0 * s:x1 * s]
    q = np.column_stack([(gx.ravel() + 0.5) / s, (gy.ravel() + 0.5) / s])
    index, along, across = project(points, tangent, normal, q)
    qx = np.clip(np.floor(q[:, 0]).astype(int), 0, W - 1)
    qy = np.clip(np.floor(q[:, 1]).astype(int), 0, H - 1)

    # Below the lid line: the open eye, fading into skin as the lid lands.
    fade = np.clip((closure - 0.55) / 0.35, 0, 1)
    fade = fade * fade * (3 - 2 * fade)
    values = colour[qy, qx] + (lid[qy, qx] - colour[qy, qx]) * fade
    # Above it: eyelid skin plus whatever the artist drew above the lash
    # curve, read from where it was.
    up = across >= 0
    source = (a_points[index[up]] + a_tangent[index[up]] * along[up, None]
              + a_normal[index[up]] * (across[up] / squash[index[up]])[:, None])
    sx = np.clip(np.floor(source[:, 0]).astype(int), 0, W - 1)
    sy = np.clip(np.floor(source[:, 1]).astype(int), 0, H - 1)
    # (`difference` is zero outside the eye, so plain skin carries nothing.)
    carried = difference[sy, sx]
    values[up] = lid[qy[up], qx[up]] + carried
    out = colour.copy()
    block = values.reshape(y1 - y0, s, x1 - x0, s, 3).mean(axis=(1, 3))
    inside = geometry["region"][y0:y1, x0:x1]
    out[y0:y1, x0:x1][inside] = np.clip(block, 0, 1)[inside]
    return out


def build(debug=True):
    face = load_rgba(OUT / "layers" / "face.png")
    (OUT / "eyes").mkdir(parents=True, exist_ok=True)
    meta = {}
    for side, eye in EYES.items():
        geometry = analyse(face, eye)
        rest_error = float(np.abs(render(face, eye, geometry, 0.0) - face[:, :, :3]).max() * 255)
        renders = [render(face, eye, geometry, n / FRAMES) for n in range(1, FRAMES + 1)]
        changed = np.zeros((H, W), bool)
        for rgb in renders:
            changed |= np.abs(rgb - face[:, :, :3]).max(axis=2) > 1e-4
        area = dilate(changed, 1.5) & geometry["region"]
        if (face[:, :, 3][area] < 0.999).any():
            raise SystemExit(f"{side} eye: the blink area leaves the opaque face")
        ys, xs = np.nonzero(area)
        box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        frames = []
        for n, rgb in enumerate(renders, 1):
            rgba = np.zeros((H, W, 4))
            rgba[area, :3] = rgb[area]
            rgba[area, 3] = 1.0
            name = f"{side}-{n}.png"
            save_rgba(OUT / "eyes" / name, rgba)
            frames.append(name)
        meta[side] = {"box": box, "frames": frames, "restError": rest_error}
        if debug:
            BUILD.mkdir(exist_ok=True)
            pad, scale = 12, 4
            crop = lambda rgb: Image.fromarray((np.clip(rgb[box[1] - pad:box[3] + pad, box[0] - pad:box[2] + pad], 0, 1)
                                                * 255).round().astype(np.uint8))
            tiles = [crop(face[:, :, :3])] + [crop(rgb) for rgb in renders]
            tiles = [t.resize((t.width * scale, t.height * scale), Image.LANCZOS) for t in tiles]
            columns = 3
            rows = (len(tiles) + columns - 1) // columns
            sheet = Image.new("RGB", (columns * tiles[0].width + 4 * (columns - 1), rows * tiles[0].height + 4 * (rows - 1)),
                              (255, 0, 255))
            for i, tile in enumerate(tiles):
                sheet.paste(tile, ((i % columns) * (tile.width + 4), (i // columns) * (tile.height + 4)))
            sheet.save(BUILD / f"eyes-{side}.png")
    print(json.dumps(meta))
    return meta


if __name__ == "__main__":
    build()
