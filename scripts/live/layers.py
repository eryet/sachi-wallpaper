"""Paint the eight depth layers of the live rig from the source PNG.

For every layer, bottom to top:

1. "Reliable" pixels are the ones it owns in the label map, away from the
   outlines of layers in front of it (those neighbours bleed into its edge).
2. The area it must keep covering when a layer in front moves aside (the
   "hidden" region) is painted by continuing the surrounding colours, plus a
   few explicitly drawn shapes: the concealed hair ends behind the hood, the
   ear's outline, the neck edge and the points of the bob behind the long
   lock, and the far lock's own edges under the cheek and the side hair.
3. Its edge against the layers behind it becomes a soft matte whose colours
   are solved so that the rest pose reproduces the source. (Where the layer
   and what lies behind it have nearly the same colour the edge is shaped
   geometrically instead, which leaves a few levels of difference on about
   a thousand edge pixels; build.py fails if it grows beyond that.)
4. A handful of places where two thin lines cross are redrawn by hand
   (RETOUCH): no rule can say which line a pixel there belongs to.

Outputs: images/sachi-live/layers/<name>.png (708 x 970, aligned) and a
fidelity report. Run bootstrap_labels.py first if labels.png is missing.
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from common import (BUILD, H, INDEX, OUT, ROOT, STACK, W, dilate, erode, harmonic_fill, load_source,
                    luminance, over, polygon_mask, preview, save_rgba, smooth_path, stroke_mask)

LABELS = ROOT / "scripts/live/data/labels.png"
INK = np.array([3, 5, 16]) / 255.0

# How far (px) a layer continues underneath each layer in front of it.
# Only as much as the motion can uncover, plus a safety margin.
REACH = {
    "back": {"face": 80, "lockR": 26, "top": 10},
    "lockL": {"face": 40, "top": 40},
    "neck": {"face": 18, "wisp": 40, "lockR": 0, "body": 16},
    "face": {"wisp": 40, "lockR": 26, "top": 48, "body": 10},
    "wisp": {"lockR": 12},
    "lockR": {"top": 16},
    "top": {},
    "body": {},
}
# Layers that meet side by side under a third one: the nearer owner keeps a
# hidden pixel (with a small overlap so that no crack can open between them).
RIVALS = {
    frozenset(pair) for pair in [
        ("face", "neck"), ("face", "back"), ("neck", "back"), ("face", "lockL"), ("face", "lockR"),
        ("lockL", "lockR"), ("back", "lockR"), ("back", "lockL"),
    ]
}
RIVAL_OVERLAP = 2.5
# Skin is continued from skin only: lashes, brows and contour ink are not
# smeared into the concealed forehead, cheek and neck. (darkness limit, and
# for the neck the stroke radius below which dark counts as ink: the broad
# shadow under the chin is part of the neck and does continue.)
INK_FREE_SOURCES = {"face": (0.22, None), "neck": (0.07, 3.0)}
NEAR_FRONT = 2.0     # px of my own edge that a front layer's outline can tint
SOFT_DEPTH = 2.5
PLAUSIBLE = 0.04     # how far a solved edge colour may leave the colours around it
HALO = 0.08          # largest difference beside an edge that is treated as a sharpening halo
FEATURE = 0.16       # an edge pixel this far from the colour behind it is drawn detail, not a halo

# Hand-placed shapes, all in art coordinates and all confined to pixels that
# are covered at rest.
#
# The long lock hides the front of the ear. Nothing of that is drawn, so it
# is not invented either: behind the lock lies more hair (the bob, see
# BOB_UNDER_LOCK), and the ear ends where the lock covers it today, in an
# outline of its own. (how far the ear runs on under the lock, and the line)
EAR_STRIP = 3
EAR_EDGE = [([(533, 361), (529.2, 370), (527.2, 385), (525.6, 400), (523.6, 415), (521.6, 430), (520.6, 445),
              (518.6, 460), (517.2, 475), (516.4, 489), (516.8, 499)], 3.4, [.4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1])]
# The neck carries on a little way behind the lock before its own edge.
NECK_EDGE = [(438, 512), (461, 512), (457, 540), (454, 568), (438, 568)]
NECK_STROKES = [([(451.5, 569), (452.5, 548), (455.5, 528), (459, 513)], 4.4, [1, 1, .8, 0])]
# The bob behind the long lock. The flank of its first visible point runs on
# up under the lock (the artwork shows the background in the slit between
# the two, so it cannot hang lower there); beyond it two more points in the
# manner of the visible ones, and its edge against the neck. A hard gust
# pulls the lock aside far enough to show them.
BOB_UNDER_LOCK = [(545, 326), (476, 326), (476, 470), (462, 500), (458, 520), (461, 546), (468, 573),
                  (478, 549), (489, 579), (499, 547), (516.5, 570.5), (545, 560)]
BOB_STROKES = [
    ([(517, 571), (508, 559), (499, 547)], 4.2, [1, 1, 1]),
    ([(499, 547), (494, 563), (489, 579)], 4.0, [1, 1, 1]),
    ([(489, 579), (483.5, 564), (478, 549)], 4.0, [1, 1, 1]),
    ([(478, 549), (473, 561), (468, 573)], 4.0, [1, 1, 1]),
    ([(468, 573), (464.5, 559), (461, 546), (458.5, 520), (462, 500)], 3.6, [1, 1, 1, .7, 0]),
]
# The jaw has no outline on its lit side: the violet skin simply stops along
# this line, also underneath the thin strands that cross it.
JAW_EDGE = [(350, 584.9), (366, 573.2), (382, 563.4), (398, 553.8), (422, 539.7), (434, 532.5), (446, 524.8)]
# Flat shapes with drawn edges that run on underneath a layer in front (the
# shadow of the chin on the neck, crossed by the thin strands). What is
# concealed is continued inside and outside the shape separately, so its
# edges stay straight and sharp instead of dissolving into a blur.
SHAPES = {"neck": [[(330, 609.8), (380, 596.6), (394, 592.9), (410, 590.6), (419, 589.8), (359, 649.5),
                    (330, 649.5)]]}
# The left lock is wider than what shows: the cheek covers its right-hand
# side down to the jaw, where its outline comes out from behind the face.
# When the wind takes the lock that side slides out. It stops at the lock's
# own right-hand edge (LOCKL_EDGE: x on the jaw, x per pixel of height above
# it), along which the broad dark band of its shadowed side runs on upward.
LOCKL_EDGE = (141.0, 589.0, 0.10)
LOCKL_STROKES = [([(137.8, 593), (135.8, 570), (132.3, 535), (128.3, 495), (124.3, 455)], 7.0, [1, 1, .9, .8, .5])]
# At the temple the same lock comes out from under the side hair. Up there
# it is a strand of its own width too: nothing of it lies outside its outer
# outline (LOCKL_OUTER: x at a height, x per pixel above it), which runs on
# under the side hair as a line. Left of it the gap between the side hair
# and the lock simply opens wider when the wind lifts the side hair.
LOCKL_OUTER = (65.0, 266.0, 0.1356)
LOCKL_OUTER_STROKES = [([(66.5, 274), (69.6, 250), (72.8, 226)], 5.0, [1, 1, .6])]
# Below that the lock's outer edge shows. The line along it is shared with
# a strand of the side hair, which takes its half along when the wind lifts
# it: the lock's half is completed underneath, along the same line.
LOCKL_OUTER_LINE = [([(69.3, 262), (68.0, 266), (66.2, 272), (64.8, 276), (63.0, 280), (61.5, 284), (60.0, 288),
                      (58.6, 292), (57.6, 296)], 4.6, [1, 1, 1, 1, 1, .95, .9, .87, .8])]
# Concealed hair ends. `guides` are points along the line where the hood cuts
# a lock (left to right), each with the direction the lock runs in there.
# Where two thin ink lines cross (a fringe tip over the end of a brow) no
# rule can say which pixel belongs to which line: each layer keeps fragments
# of the other's line and shows them as soon as the two part. Such crossings
# are redrawn after matting. Per layer: (box, mode, lines) with an inclusive
# box (x0, y0, x1, y1) that is first refilled from the unlined pixels around
# it ("fill") or emptied ("clear"); the ink lines are then drawn over it.
RETOUCH = {
    "face": [((135, 247, 138, 251), "fill", []),        # faint ends of two fringe tips on the forehead
             ((212, 254, 215, 258), "fill", []),
             ((93, 277, 95, 282), "fill", []),          # the fringe tip's line, left on the forehead
             ((94, 288, 97, 295), "fill", []),          # ...and its faint end below the brow
             ((89, 287, 93, 291), "fill",               # the brow itself runs on under the tip
              [([(98.6, 282.5), (96.4, 284.5), (94.3, 286.4), (93.15, 287.5), (92.1, 288.5), (91.1, 289.5),
                 (90.2, 290.5)], 1.9, [1, 1, .85, .45, .32, .22, .1])])],
    "top": [((0, 0, -1, -1), "clear",                   # the two tips keep their faint ends
             [([(137.0, 248.5), (137.0, 249.5), (137.0, 250.6)], 1.0, [.67, .34, .06]),
              ([(214.0, 254.5), (214.2, 255.5), (214.6, 256.5), (214.9, 257.5)], 1.0, [.73, .53, .31, .1])]),
            ((89, 282, 99, 296), "clear",               # the tip without the piece of brow it crossed
             [([(94.6, 279.5), (94.7, 283), (94.9, 285.5), (95.6, 287.5), (95.8, 290), (96.0, 292.5),
                (96.05, 295)], 1.9, [1, 1, 1, .55, .42, .25, .1])])],
}

TIPS = {
    "lockL": {"guides": [((126, 727), (0.33, 1.0)), ((152, 712), (0.25, 1.0)), ((167, 704), (1.0, 1.0))],
              "reach": 56.0},
    "lockR": {"guides": [((513, 684), (0.75, 1.0)), ((551, 702), (0.435, 1.0))], "reach": 26.0},
}


def load_labels():
    labels = np.asarray(Image.open(LABELS))
    if labels.shape != (H, W):
        raise SystemExit("labels.png has the wrong size")
    return labels


def hidden_regions(labels):
    """Boolean hidden mask per layer (pixels owned by a layer in front)."""
    own = {name: labels == INDEX[name] for name in STACK}
    distance = {name: ndi.distance_transform_edt(~own[name]) for name in STACK}
    hidden = {}
    for position, name in enumerate(STACK):
        mask = np.zeros((H, W), bool)
        for front in STACK[position + 1:]:
            reach = REACH[name].get(front, 0)
            if reach <= 0:
                continue
            claim = own[front] & (distance[name] <= reach)
            for rival in STACK[:STACK.index(front)]:
                if rival != name and frozenset((name, rival)) in RIVALS:
                    claim &= distance[name] <= distance[rival] + RIVAL_OVERLAP
            mask |= claim
        hidden[name] = mask
    yy, xx = np.mgrid[:H, :W]
    # The bob only needs to exist behind the ear, not behind the whole face.
    hidden["back"] &= ~(own["face"] & (xx < 505))
    # ...and behind the long lock it has a drawn shape of its own.
    hidden["back"] &= ~(own["lockR"] & (yy > 326))
    hidden["back"] |= own["lockR"] & polygon_mask(BOB_UNDER_LOCK)
    # The ear ends just behind the lock that covers its front.
    ear = own["face"] & (xx > 500) & (yy > 340) & (yy < 510)
    hidden["face"] &= ~(own["lockR"] & (xx > 478) & (yy > 330))
    beside = np.zeros_like(ear)
    for step in range(1, EAR_STRIP + 1):
        beside[:, :-step] |= ear[:, step:]
    hidden["face"] |= own["lockR"] & (xx > 478) & beside & (yy >= 361) & (yy <= 498)
    # The left lock ends at its own right-hand edge, also behind the cheek.
    x_outer, y_outer, lean = LOCKL_OUTER
    hidden["lockL"] &= ~(own["top"] & (xx < x_outer + lean * (y_outer - yy) - 0.5))
    x_edge, y_edge, slope = LOCKL_EDGE
    hidden["lockL"] &= ~(own["face"] & (xx > x_edge - slope * (y_edge - yy) + 1.0))
    hidden["neck"] |= polygon_mask(NECK_EDGE) & own["lockR"]
    # Under the thin strands the face stops at the jaw and the neck runs on
    # a little above it, exactly as they do on either side.
    jaw = np.interp(xx, [p[0] for p in JAW_EDGE], [p[1] for p in JAW_EDGE])
    strands = own["wisp"] & (xx >= JAW_EDGE[0][0]) & (xx <= JAW_EDGE[-1][0])
    hidden["face"] &= ~(strands & (yy > jaw - 0.5))
    hidden["face"] |= strands & (yy <= jaw - 0.5) & (distance["face"] <= REACH["face"]["wisp"])
    hidden["neck"] |= strands & (yy > jaw - 8)
    return own, hidden


def coverage(points):
    """Antialiased polygon (pixel centres at whole coordinates), 0..1."""
    scale = 4
    image = Image.new("L", (W * scale, H * scale), 0)
    ImageDraw.Draw(image).polygon([((x + 0.5) * scale, (y + 0.5) * scale) for x, y in points], fill=255)
    return np.asarray(image.resize((W, H), Image.BOX), dtype=np.float64) / 255.0


def paint_layer(name, source, own, hidden):
    """Owned pixels plus painted hidden area; returns (rgba, painted_mask)."""
    position = STACK.index(name)
    mine = own[name]
    front = np.zeros((H, W), bool)
    for other in STACK[position + 1:]:
        front |= own[other]
    colour = source[:, :, :3]
    opaque = source[:, :, 3] > 0.999
    lum = luminance(colour)

    near_front = mine & dilate(front, NEAR_FRONT)
    reliable = mine & ~near_front
    known = reliable & opaque
    if name in INK_FREE_SOURCES:
        limit, stroke = INK_FREE_SOURCES[name]
        ink = mine & (lum < limit)
        if stroke:
            ink &= ~dilate(erode(ink, stroke), stroke + 1.0)
        # Keep a 2 px moat around ink so its antialiased rim is not a source.
        known &= ~dilate(ink, 2.0)
    # Never paint beyond the figure's own antialiased silhouette.
    unknown = ((hidden[name] & opaque) | near_front) & (mine | front)
    # My own edge pixels take the colour found just behind them, not a blend
    # of everything around the gap: a colour boundary that runs up to the
    # edge stays sharp. The concealed part then continues from there.
    gap, (iy, ix) = ndi.distance_transform_edt(~known, return_indices=True)
    rim = near_front & opaque & (gap <= NEAR_FRONT + 2.5)
    base = colour.copy()
    base[rim] = colour[iy, ix][rim]
    filled = harmonic_fill(base, known | rim, unknown)
    for shape in SHAPES.get(name, []):
        cover = coverage(shape)
        inner = harmonic_fill(colour.copy(), known & (erode(cover > 0.5, 1.5)), unknown & (cover > 0))
        outer = harmonic_fill(colour.copy(), known & ~dilate(cover > 0.5, 1.5), unknown & (cover < 1))
        near = unknown & dilate(cover > 0.5, 30.0)
        filled[near] = (inner * cover[:, :, None] + outer * (1 - cover[:, :, None]))[near]

    # My own edge pixels beside a front layer may carry that layer's outline
    # or rim light. A pixel is still mine when it looks like my nearest clean
    # pixel (a highlight stripe that runs under the neighbour keeps its
    # colour), or when it is my own ink (a brow or lash that runs up to the
    # neighbour's outline).
    difference = np.abs(colour - colour[iy, ix]).max(axis=2)
    own_ink = mine & (lum < 0.12)
    seeds = own_ink & reliable
    # (three steps: enough for a line to cross the edge zone, too few for
    # the neighbour's outline to be followed along it)
    connected = ndi.binary_dilation(seeds, structure=np.ones((3, 3), bool), iterations=3, mask=own_ink)
    # ...or when it is a detail of mine drawn right at the edge (a highlight
    # beside the neighbour's outline): clearly not the colour behind it, and
    # not on the way to the neighbour's colour either, as a blended or
    # sharpened edge pixel would be.
    _, (fy, fx) = ndi.distance_transform_edt(~front, return_indices=True)
    offset = colour - colour[iy, ix]
    lean = colour[fy, fx] - colour[iy, ix]
    toward = (offset * lean).sum(axis=2) / np.maximum((lean * lean).sum(axis=2), 1e-6)
    detail = (toward < 0.1) & (difference > FEATURE)
    genuine = near_front & ((difference < 0.03) | connected | detail)

    rgba = np.zeros((H, W, 4))
    rgba[mine] = source[mine]
    repaint = unknown & ~genuine
    rgba[repaint, :3] = filled[repaint]
    rgba[repaint, 3] = np.where(mine[repaint], source[repaint, 3], 1.0)
    # Where my concealed part stops (its reach, or the line it shares with a
    # layer beside it) it ends softly along a smoothed line, not in steps.
    concealed = repaint & ~mine
    cover = ndi.gaussian_filter((mine | concealed).astype(np.float64), 1.2)
    rgba[concealed, 3] *= np.clip(0.5 + (cover - 0.5) * 2.0, 0, 1)[concealed]

    yy, xx = np.mgrid[:H, :W]
    if name == "face":
        # A brow or the face contour does not stop where a bang tip covers it:
        # continue that ink a few pixels underneath the fringe's own ink.
        under_fringe = hidden[name] & own["top"] & (lum < 0.12) & opaque
        start = dilate(connected | seeds, 1.5) & under_fringe
        reach = ndi.distance_transform_edt(~(connected | seeds))
        ink_under = ndi.binary_propagation(start, structure=np.ones((3, 3), bool), mask=under_fringe & (reach <= 4.5))
        rgba[ink_under, :3] = colour[ink_under]
        strokes(rgba, EAR_EDGE, dilate(hidden[name] & own["lockR"] & (xx > 478) & (yy > 340), 3.0)
                & erode(own["lockR"], 1.5) & opaque)
    if name == "back":
        strokes(rgba, BOB_STROKES, dilate(hidden[name] & own["lockR"], 2.5) & erode(own["lockR"], 1.5) & opaque)
    if name == "lockL":
        strokes(rgba, LOCKL_STROKES, hidden[name] & erode(own["face"], 1.5) & opaque)
        strokes(rgba, LOCKL_OUTER_STROKES, hidden[name] & erode(own["top"], 1.5) & opaque)
        strokes(rgba, LOCKL_OUTER_LINE, own["top"] & opaque & (yy >= 258) & (xx < 74))
    if name == "neck":
        strokes(rgba, NECK_STROKES, hidden[name] & erode(own["lockR"], 1.5) & opaque)
    if name in TIPS:
        # (my last pixels before the hood are redrawn as well: they carry a
        # trace of the hood's outline, which would show as a dotted line
        # across the lock once it slides out)
        rim = mine & dilate(own["body"], 2.5)
        rgb, alpha = carry(rgba, mine, (own["body"] | rim) & opaque, **TIPS[name])
        tip = alpha > 0
        rgba[tip, :3] = rgb[tip]
        rgba[tip & ~mine, 3] = alpha[tip & ~mine]
        repaint = repaint | tip
    return rgba, repaint


def strokes(rgba, items, allowed):
    """Draw tapered ink lines, only where a front layer covers them at rest
    (and not under its antialiased rim, which still shows what lies behind)."""
    for points, width, taper in items:
        path = smooth_path(points, 10)
        scale = np.interp(np.linspace(0, len(points) - 1, len(path)), np.arange(len(points)), taper)
        coverage = stroke_mask(path, width, taper=list(scale)) * allowed
        rgba[:, :, :3] = rgba[:, :, :3] * (1 - coverage[:, :, None]) + INK * coverage[:, :, None]
        rgba[:, :, 3] = np.maximum(rgba[:, :, 3], coverage)


def retouch(name, rgba):
    """Redraw the hand-listed line crossings of a matted layer (see RETOUCH)."""
    for (x0, y0, x1, y1), mode, lines in RETOUCH.get(name, []):
        box = np.zeros((H, W), bool)
        box[y0:y1 + 1, x0:x1 + 1] = True
        if mode == "clear":
            rgba[box] = 0.0
        else:
            plain = (rgba[:, :, 3] > 0.999) & (luminance(rgba[:, :, :3]) > 0.3)
            rgba[:, :, :3] = harmonic_fill(rgba[:, :, :3], plain & dilate(box, 2.5) & ~box,
                                           box & (rgba[:, :, 3] > 0))
        strokes(rgba, lines, np.ones((H, W)))
    return rgba


def bilinear(image, x, y):
    x0 = np.clip(np.floor(x).astype(int), 0, W - 2)
    y0 = np.clip(np.floor(y).astype(int), 0, H - 2)
    fx = np.clip(x - x0, 0, 1)[..., None]
    fy = np.clip(y - y0, 0, 1)[..., None]
    return ((image[y0, x0] * (1 - fx) + image[y0, x0 + 1] * fx) * (1 - fy)
            + (image[y0 + 1, x0] * (1 - fx) + image[y0 + 1, x0 + 1] * fx) * fy)


def carry(rgba, mine, allowed, guides, reach):
    """Continue what is drawn up to a seam for a short way behind it.

    A swinging lock slides along the hood's edge and shows a few pixels of
    what was tucked behind it; the ear shows a little more of itself when
    the lock in front moves. `guides` are points along the seam, each with
    the direction the drawing runs in there (directions blend in between).
    Every point of the seam carries the colours just inside it onward in
    that direction, so outlines and highlights simply continue instead of
    ending in a step or a hole. Returns (rgb, alpha) for the `allowed`
    pixels; alpha fades out toward `reach`."""
    points = np.array([g[0] for g in guides], dtype=np.float64)
    directions = np.array([g[1] for g in guides], dtype=np.float64)
    directions /= np.hypot(directions[:, 0], directions[:, 1])[:, None]
    chord = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    margin = 4.0
    f = np.arange(-margin, chord[-1] + margin, 0.1)
    inside = np.clip(f, 0, chord[-1])
    base = np.column_stack([np.interp(inside, chord, points[:, 0]), np.interp(inside, chord, points[:, 1])])
    first = (points[1] - points[0]) / chord[1]
    last = (points[-1] - points[-2]) / (chord[-1] - chord[-2])
    base += np.where(f[:, None] < 0, f[:, None] * first, 0) + np.where(f[:, None] > chord[-1], (f[:, None] - chord[-1]) * last, 0)
    ray = np.column_stack([np.interp(inside, chord, directions[:, 0]), np.interp(inside, chord, directions[:, 1])])
    ray /= np.hypot(ray[:, 0], ray[:, 1])[:, None]

    own = np.zeros((H, W, 4))
    own[mine] = rgba[mine]
    premult = own.copy()
    premult[:, :, :3] *= premult[:, :, 3:4]
    solid = (mine & (own[:, :, 3] > 0.5)).astype(np.float64)[..., None]
    # Step back from the seam into the visible part, then 3 px further so
    # the outline of whatever lies in front never tints what is carried on.
    start = np.full(len(f), np.nan)
    for step in np.arange(0.0, 8.0, 0.5):
        q = base - ray * step
        hit = np.isnan(start) & (bilinear(solid, q[:, 0], q[:, 1])[:, 0] >= 0.5)
        start[hit] = step
    found = ~np.isnan(start)
    q = base - ray * (np.nan_to_num(start) + 3.0)[:, None]
    carried = bilinear(premult, q[:, 0], q[:, 1])
    carried[~found] = 0.0

    t = np.arange(-3.0, reach + 0.01, 0.25)
    grid = base[:, None, :] + ray[:, None, :] * t[None, :, None]
    tree = cKDTree(grid.reshape(-1, 2))
    ys, xs = np.nonzero(allowed & dilate(mine, reach + 4.0))
    distance, index = tree.query(np.column_stack([xs, ys]).astype(np.float64))
    column, row = np.divmod(index, len(t))
    sample = carried[column]
    value = sample[:, 3] * np.clip((reach - t[row]) / 5.0, 0, 1) * (distance < 0.6)
    keep = value > 0.01
    rgb = np.zeros((H, W, 3))
    alpha = np.zeros((H, W))
    rgb[ys[keep], xs[keep]] = (sample[:, :3] / np.maximum(sample[:, 3:4], 1e-4))[keep]
    alpha[ys[keep], xs[keep]] = value[keep]
    # The carried outline ends on whole pixels: soften it by half a pixel.
    whole = np.where(alpha > 0, alpha, np.where(mine, own[:, :, 3], 0.0))
    alpha = np.minimum(alpha, np.clip(2 * ndi.gaussian_filter(whole, 0.8) - 1, 0, 1))
    return rgb, alpha


def matte_layer(name, rgba, source, own, under):
    """Soften my edge against whatever is behind and solve exact colours."""
    position = STACK.index(name)
    mine = own[name]
    front = np.zeros((H, W), bool)
    for other in STACK[position + 1:]:
        front |= own[other]
    lower = ~front & ~mine                 # owned by layers behind me, or empty
    inside = ndi.distance_transform_edt(~lower)    # depth into me from behind
    outside = ndi.distance_transform_edt(~mine)    # distance from my pixels
    visible = source[:, :, 3] > 0
    band = ((mine & (inside <= SOFT_DEPTH)) | (lower & (outside <= NEAR_FRONT + 0.5))) & visible
    if not band.any():
        return rgba
    C, Ao = source[:, :, :3], source[:, :, 3]
    U, Au = under[:, :, :3], under[:, :, 3]
    lum = luminance(C)

    # Foreground estimate: the darkest of my pixels nearby (an outline), or
    # my nearest interior colour where the edge carries no ink.
    lum_mine = np.where(mine, lum, 9.0)
    size = 9
    darkest = ndi.minimum_filter(lum_mine, size=size)
    core = mine & (inside > SOFT_DEPTH)
    _, (iy, ix) = ndi.distance_transform_edt(~core, return_indices=True)
    nearest = C[iy, ix]
    ink_colour = np.zeros_like(C)
    ys, xs = np.nonzero(band)
    half = size // 2
    for y, x in zip(ys, xs):
        y0, y1, x0, x1 = max(0, y - half), min(H, y + half + 1), max(0, x - half), min(W, x + half + 1)
        window = lum_mine[y0:y1, x0:x1]
        wy, wx = divmod(int(np.argmin(window)), window.shape[1])
        ink_colour[y, x] = C[y0 + wy, x0 + wx]
    has_ink = darkest < 0.2
    F = np.where(has_ink[:, :, None], ink_colour, nearest)

    d = F - U
    n = (d * d).sum(axis=2)
    confident = n > 0.03
    a_colour = np.clip(((C - U) * d).sum(axis=2) / np.maximum(n, 1e-9), 0, 1)
    # Where my edge and what lies behind it have the same colour (ink meeting
    # ink, skin meeting skin) the picture cannot say where one ends: use a
    # smooth antialiased line through the label boundary instead.
    cover = ndi.gaussian_filter((mine | front).astype(np.float64), 1.1)
    a_shape = np.clip(0.5 + (cover - 0.5) * 2.0, 0, 1)
    a = np.where(confident, a_colour, a_shape)
    # A neighbour's pixels can only be mine within about two pixels of me.
    a = np.where(lower, np.minimum(a, np.clip((2.6 - outside) / 1.5, 0, 1)), a)

    # Everything deeper than the first solid pixel along the edge is mine.
    # (strictly deeper: pixels as deep as a solid one are the antialiased
    # steps of a slanted edge and keep their own coverage)
    signed = np.where(mine, inside - 0.5, -(outside - 0.5))
    solid_depth = np.where(band & (a >= 0.85), signed, 99.0)
    first_solid = ndi.minimum_filter(solid_depth, footprint=np.ones((5, 5), bool))
    a = np.where(mine & (signed >= first_solid + 0.3), 1.0, a)
    # So is a pixel that simply has my own inner colour (an edge without an
    # outline: cloth, skin or hair running straight up to the boundary).
    a = np.where(mine & (np.abs(C - nearest).max(axis=2) < 0.05), 1.0, a)
    a = np.where(mine & (first_solid > 90) & ~confident, 1.0, a)

    # Where the layers behind do not fully cover, the source alpha decides.
    see_through = Au < 0.98
    a_alpha = np.clip((Ao - Au) / np.maximum(1e-6, 1 - Au), 0, 1)
    a = np.where(see_through, np.where(mine, a_alpha, np.minimum(a, a_alpha)), a)

    # Smallest alpha that keeps the solved colour plausible: no further out
    # than the source, the layers behind and my own estimate already span
    # (plus a small margin). The rest pose is then exact however good the
    # estimate above was, and no pixel has to carry an extreme colour at a
    # tiny alpha - those turn into dots as soon as the layers shift.
    Cp, Up = C * Ao[:, :, None], U * Au[:, :, None]
    lo = np.clip(np.minimum(np.minimum(F, U), C) - PLAUSIBLE, 0, 1)
    hi = np.clip(np.maximum(np.maximum(F, U), C) + PLAUSIBLE, 0, 1)
    need_dark = np.where(Up > Cp + 1e-9, (Up - Cp) / np.maximum(Up - lo, 1e-9), 0.0)
    need_light = np.where(Cp > Up + 1e-9, (Cp - Up) / np.maximum(hi - Up, 1e-9), 0.0)
    a_gamut = np.clip(np.maximum(need_dark, need_light).max(axis=2), 0, 1)
    a_gamut = np.where(see_through, 0.0, a_gamut)
    # Outside a dark outline of mine nothing of me can be lighter than what
    # lies behind. A pixel there that is lighter in the artwork belongs to
    # the layer behind, however well that was painted: taken over, it would
    # travel with me as a pale dot beside my outline.
    outlined = ndi.minimum_filter(lum_mine, size=5) < 0.1
    pale = lower & outlined & (lum * Ao - luminance(U) * Au > 0.06)
    a_gamut = np.where(pale, 0.0, a_gamut)
    # Beside my edge the artwork often carries a faint halo (it was sharpened)
    # that the cleaned-up layers behind no longer have. It is not part of me:
    # carried along as a pale fringe it shows as soon as I move over another
    # colour, so a difference that small is simply left out.
    halo = lower & (a < 0.03) & (np.abs(Cp - Up).max(axis=2) < HALO)
    a = np.where(halo, 0.0, np.maximum(a, a_gamut))
    # Coverage cannot grow with distance from me: no pixel floats beside my
    # edge more solid than the ones between it and me.
    near = lower & (outside <= 1.5)
    a = np.where(near, np.minimum(a, ndi.maximum_filter(np.where(mine, a, 0.0), size=3)), a)
    a = np.where(lower & ~near, np.minimum(a, ndi.maximum_filter(np.where(mine | near, a, 0.0), size=3)), a)
    a = np.where(a < 0.015, 0.0, a)

    out = rgba.copy()
    solved = np.clip((Cp - (1 - a[:, :, None]) * Up) / np.maximum(a[:, :, None], 1e-9), 0, 1)
    out[band, :3] = solved[band]
    out[band, 3] = a[band]
    out[band & (a <= 0)] = 0.0
    return out


def build():
    source = load_source()
    labels = load_labels()
    own, hidden = hidden_regions(labels)
    (OUT / "layers").mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    under = np.zeros((H, W, 4))
    layers = {}
    report = {"layers": {}}
    for name in STACK:
        rgba, painted = paint_layer(name, source, own, hidden)
        rgba = retouch(name, matte_layer(name, rgba, source, own, under))
        layers[name] = rgba
        under = over(rgba, under)
        save_rgba(OUT / "layers" / f"{name}.png", rgba)
        report["layers"][name] = {"owned": int(own[name].sum()), "painted": int(painted.sum())}
    visible = source[:, :, 3] > 0
    premult = lambda image: image[:, :, :3] * image[:, :, 3:4]
    error = np.abs(premult(under) - premult(source)).max(axis=2) * 255
    alpha_error = np.abs(under[:, :, 3] - source[:, :, 3]) * 255
    report["rest"] = {"mean": float(error[visible].mean()), "max": float(error.max()),
                      "p999": float(np.quantile(error[visible], .999)),
                      "over4": int((error > 4).sum()), "alphaMax": float(alpha_error.max())}
    (BUILD / "layers-report.json").write_text(json.dumps(report, indent=2))
    preview(under).save(BUILD / "rest-composite.png")
    Image.fromarray(np.clip(error * 12, 0, 255).astype(np.uint8)).save(BUILD / "rest-error.png")
    print(json.dumps(report["rest"], indent=2))
    return layers


if __name__ == "__main__":
    build()
