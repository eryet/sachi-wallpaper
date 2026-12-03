"""Create scripts/live/data/labels.png: one owner layer for every visible pixel.

The coarse regions come from the earlier 52-part separation in
images/sachi-rig/layers (kept for provenance). They are regrouped into the
eight depth layers of the live rig, and the ink lines between layers are
handed to whichever layer is in front. Run this only to re-derive the label
map; the rest of the pipeline reads the committed labels.png, which may also
be corrected by hand in any paint program (indexed colour, one index per
layer, index 0 = transparent).
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from common import H, INDEX, OLD_LAYERS, ROOT, STACK, W, dilate, load_source, luminance, polygon_mask

DATA = ROOT / "scripts/live/data"
PALETTE = {
    0: (0, 0, 0), "back": (230, 70, 70), "lockL": (70, 220, 90), "neck": (240, 230, 60),
    "face": (255, 150, 200), "wisp": (0, 230, 230), "lockR": (255, 140, 0),
    "top": (240, 240, 240), "body": (60, 140, 255),
}

GROUPS = {
    "back": ["hair-back"],
    "lockL": ["hair-side-left"],
    "neck": ["neck"],
    "wisp": ["hair-face-strand"],
    "lockR": ["hair-side-right"],
    "top": ["hair-crown", "hair-fringe-left", "hair-fringe-center", "hair-fringe-right", "hair-clip"],
}
BODY_PREFIXES = ("coat", "collar", "sleeve", "shoulder", "clasp", "strap", "cord")


def old_labels():
    meta = json.loads((OLD_LAYERS / "layers.json").read_text(encoding="utf-8"))
    labels = np.zeros((H, W), np.uint8)
    best = np.zeros((H, W), np.float32)
    for layer in meta["layers"]:
        if layer["kind"] != "art":
            continue
        ident = layer["id"]
        group = next((name for name, ids in GROUPS.items() if ident in ids), None)
        if group is None:
            group = "body" if ident.startswith(BODY_PREFIXES) else "face"
        alpha = np.asarray(Image.open(OLD_LAYERS / layer["file"]).convert("RGBA"))[:, :, 3].astype(np.float32)
        take = alpha > best
        labels[take] = INDEX[group]
        best[take] = alpha[take]
    return labels


def absorb_ink(labels, ink, front, behind, reach, region=None):
    """Hand `behind`-owned ink that touches `front` to `front` (geodesic growth)."""
    grown = labels == INDEX[front]
    candidates = ink & (labels == INDEX[behind])
    if region is not None:
        candidates &= region
    changed = 0
    for _ in range(reach):
        step = ndi.binary_dilation(grown, structure=np.ones((3, 3), bool)) & candidates & ~grown
        if not step.any():
            break
        grown |= step
        changed += int(step.sum())
    labels[grown] = INDEX[front]
    return changed


def reclaim_before_ink(labels, lum, under, front, depth=3.5, ink=0.045):
    """Where a lock slips behind the hood, the hood starts at its ink line.

    Pixels labelled `front` on the lock's side of that line that are not ink
    are the lock's own colour (its highlight, or its soft edge against the
    line); left with the hood they would stay behind as specks when the lock
    swings away. Only colour that continues from the lock's own coloured
    pixels is taken, so the hood's rim light next to the crossing stays."""
    behind = labels == INDEX[under]
    candidates = (labels == INDEX[front]) & (ndi.distance_transform_edt(~behind) <= depth) & (lum > ink)
    seeds = dilate(behind & (lum > ink), 1.5) & candidates
    grown = ndi.binary_propagation(seeds, structure=np.ones((3, 3), bool), mask=candidates)
    labels[grown] = INDEX[under]
    return int(grown.sum())


def trim_outline(labels, lum, front, under, limit=4.6, near=14.0):
    """Where a lock slips behind the hood their outlines merge into one black
    mass. The hood keeps an outline of its usual thickness, so its edge stays
    an even line when the lock swings away; the rest travels with the lock."""
    mine = labels == INDEX[front]
    behind = labels == INDEX[under]
    depth = ndi.distance_transform_edt(~(mine & (lum >= 0.12)))
    spare = mine & (lum < 0.12) & (depth > limit) & (ndi.distance_transform_edt(~behind) <= near)
    grown = ndi.binary_propagation(dilate(behind, 1.5) & spare, structure=np.ones((3, 3), bool), mask=spare)
    labels[grown] = INDEX[under]
    return int(grown.sum())


def strand_edge(labels, lum, front, behinds, rows, inside, outside, bright=None):
    """Redraw the boundary between a strand and what lies behind it.

    Lines of the layers behind (the folds of the ear, the line of the neck)
    run into the strand's outline, and the old cut wandered into them, so
    both layers ended up with a ragged edge that shows once they move apart.
    The strand's outline is found row by row, scanning from column `inside`
    (within the strand) toward `outside`: the first ink, after the strand's
    highlight when `bright` is given. Its width is taken from the rows where
    nothing else touches it. Ink up to that width is the strand; everything
    beyond belongs to the layers behind."""
    step = 1 if outside > inside else -1
    ys = np.arange(*rows)
    start = np.full(len(ys), np.nan)
    width = np.full(len(ys), np.nan)
    for i, y in enumerate(ys):
        seen = bright is None
        for x in range(inside, outside, step):
            if not seen:
                seen = lum[y, x] > bright
            elif lum[y, x] < 0.06:
                end = x
                while 0 < end < W - 1 and lum[y, end] < 0.1:
                    end += step
                start[i], width[i] = x, abs(end - x)
                break
    known = ~np.isnan(start)
    start = np.interp(ys, ys[known], start[known])
    width = np.interp(ys, ys[known], width[known])
    start = ndi.gaussian_filter1d(ndi.median_filter(start, size=7, mode="nearest"), 2.0, mode="nearest")
    width = np.minimum(ndi.percentile_filter(width, 25, size=29, mode="nearest"), 4.0)
    # centre of the first pixel beyond the outline
    edge = start + step * ndi.gaussian_filter1d(width, 3.0, mode="nearest")
    lower = np.isin(labels, [INDEX[name] for name in behinds])
    _, (iy, ix) = ndi.distance_transform_edt(~lower, return_indices=True)
    changed = 0
    for y, limit in zip(ys, edge):
        x0, x1 = int(limit) - 10, int(limit) + 11
        xs = np.arange(x0, x1)
        row = labels[y, x0:x1]
        pair = (row == INDEX[front]) | lower[y, x0:x1]
        within = (xs - limit) * step < 0
        wanted = np.where(within, INDEX[front], labels[iy[y, x0:x1], ix[y, x0:x1]])
        changed += int((pair & (row != wanted)).sum())
        row[pair] = wanted[pair]
    return changed


# Where the jaw ends on the lit side of the neck (no outline there, only the
# step from skin in shadow to skin in light).
JAW_LINE = [(300, 607), (330, 592), (360, 577), (398, 553), (448, 522)]


def lit_neck(labels, lum, colour):
    """Give the lit wedge under the jaw to the neck on both sides of the wisp.

    The old cut followed the thin strands that hang in front of the neck, so
    the same lit surface belonged to the face on one side of them and to the
    neck on the other, and what the strands conceal could only be guessed
    from one side at a time. With the whole wedge on the neck, the concealed
    strip is continued from both sides and the strands can move freely."""
    face, neck = INDEX["face"], INDEX["neck"]
    xs = np.array([p[0] for p in JAW_LINE], dtype=np.float64)
    ys = np.array([p[1] for p in JAW_LINE], dtype=np.float64)
    yy, xx = np.mgrid[:H, :W]
    line = np.interp(xx, xs, ys)
    zone = (labels == face) & (xx >= xs[0]) & (xx <= xs[-1]) & (yy < 650)
    below = yy - line
    # Skin in shadow is violet (red = green); lit skin turns cyan.
    lit = colour[:, :, 1] - colour[:, :, 0] > 0.05
    move = zone & (((below > 5) & (lum > 0.2)) | ((np.abs(below) <= 8) & lit))
    labels[move] = neck
    return int(move.sum())


def face_contour(labels, lum, rows, opaque):
    """Give the face exactly its own outline where the far lock passes behind it.

    The lock is nearly black there, so "dark pixels beside the face" is not
    enough: the outline is the run of pure black that starts at the skin and
    is at most a stroke's width deep. Everything darker than skin beyond it
    is the lock (including the lock's own outline)."""
    face, lock = INDEX["face"], INDEX["lockL"]
    zone = rows & dilate(labels == lock, 16.0) & ((labels == face) | (labels == lock))
    skin = (labels == face) & (lum > 0.3) & opaque
    depth = ndi.distance_transform_edt(~skin)
    near_skin = depth <= 2.0                                   # antialiased rim of the stroke
    black = zone & (lum < 0.025) & (depth <= 6.5)
    stroke = ndi.binary_propagation(dilate(near_skin, 1.0) & black, structure=np.ones((3, 3), bool), mask=black)
    stroke = dilate(stroke, 1.0) & zone & (lum < 0.2) & (depth <= 7.5)      # its outer antialiased rim
    before = labels.copy()
    labels[zone & (stroke | near_skin)] = face
    passable = zone & (labels == face) & (lum < 0.2) & ~stroke & ~near_skin
    back = ndi.binary_propagation(dilate(labels == lock, 1.5) & passable, structure=np.ones((3, 3), bool), mask=passable)
    labels[back] = lock
    return int((labels != before).sum())


def build():
    source = load_source()
    visible = source[:, :, 3] > 0
    lum = luminance(source[:, :, :3])
    labels = old_labels()
    labels[~visible] = 0
    report = {}

    # Pixels the old separation never owned stay with their nearest layer.
    orphan = visible & (labels == 0)
    if orphan.any():
        _, (iy, ix) = ndi.distance_transform_edt(labels == 0, return_indices=True)
        labels[orphan] = labels[iy[orphan], ix[orphan]]
    report["orphans"] = int(orphan.sum())

    # The far-side lock passes BEHIND the cheek: the line between them is the
    # face contour, so that ink belongs to the face.
    ink = visible & (lum < 0.11)
    yy, xx = np.mgrid[:H, :W]
    report["face_contour_ink"] = face_contour(labels, lum, (yy > 262) & (yy < 660), source[:, :, 3] > 0.98)
    # The old cut ran down the middle of the jaw outline; the whole stroke
    # has to travel with the head.
    report["jaw_outline_ink"] = absorb_ink(labels, ink, "face", "neck", 8, region=(xx < 190) & (yy < 651))
    # Left of the chin the neck is not visible at all: slivers of it along
    # the jaw line are the soft edge of that line.
    slivers = (labels == INDEX["neck"]) & (xx < 188) & (yy < 651)
    labels[slivers] = INDEX["face"]
    report["jaw_edge_slivers"] = int(slivers.sum())

    # The folds of the ear run into the outline of the long lock in front.
    report["lit_neck"] = lit_neck(labels, lum, source[:, :, :3])
    # ...but the jaw's outline stays with the face right to its tip.
    report["jaw_line_tip"] = absorb_ink(labels, lum < 0.3, "face", "neck", 12,
                                        region=(xx > 290) & (xx < 352) & (yy > 600) & (yy < 632))
    # At its root the long lock was cut short: a sliver of it (a strand line
    # and the shadow beside it) had been left to the face above the forehead.
    root = (labels == INDEX["face"]) & (lum < 0.3) & (xx > 408) & (xx < 442) & (yy > 132) & (yy < 200)
    labels[root] = INDEX["lockR"]
    report["lock_root"] = int(root.sum())
    # The long lock in front of the ear, and of the neck below it.
    report["lock_edge_at_ear"] = strand_edge(labels, lum, "lockR", ["face"], (344, 502), 503, 546, bright=0.5)
    report["lock_edge_at_neck"] = strand_edge(labels, lum, "lockR", ["neck", "face"], (500, 566), 470, 438)

    # A highlight on the inside of the collar sits right on the hood's edge
    # but was cut out of it, leaving a notch that opens when the chest moves.
    fold = (labels == INDEX["neck"]) & (xx >= 250) & (xx <= 259) & (yy >= 653) & (yy <= 661)
    labels[fold] = INDEX["body"]
    report["collar_highlight"] = int(fold.sum())

    report["lock_ends_before_hood_ink"] = (reclaim_before_ink(labels, lum, "lockR", "body")
                                           + reclaim_before_ink(labels, lum, "lockL", "body"))

    report["hood_outline_trimmed"] = (trim_outline(labels, lum, "body", "lockL")
                                      + trim_outline(labels, lum, "body", "lockR"))

    # The old separation used the back hair as its default owner; anything it
    # left outside the bob itself belongs to whatever surrounds it.
    back = labels == INDEX["back"]
    parts, count = ndi.label(back)
    if count > 1:
        sizes = ndi.sum(back, parts, np.arange(1, count + 1))
        keep = int(np.argmax(sizes)) + 1
        stray = back & (parts != keep)
        _, (iy, ix) = ndi.distance_transform_edt(stray | (labels == 0), return_indices=True)
        labels[stray] = labels[iy[stray], ix[stray]]
        report["stray_back_pixels"] = int(stray.sum())

    # Remove one- and two-pixel teeth along the old hand-cut boundaries. A
    # pixel changes owner only when its own layer is a clear minority around
    # it, so thin strands and cords survive.
    smoothed = 0
    for _ in range(2):
        fractions = np.stack([ndi.uniform_filter((labels == INDEX[name]).astype(np.float32), size=5) for name in STACK])
        winner = fractions.argmax(axis=0) + 1
        current = np.take_along_axis(fractions, np.clip(labels.astype(np.int64) - 1, 0, None)[None], axis=0)[0]
        change = visible & (labels > 0) & (winner != labels) & (current < 0.34) & (fractions.max(axis=0) > 0.5)
        labels[change] = winner[change]
        smoothed += int(change.sum())
    report["boundary_teeth_smoothed"] = smoothed

    # Small specks of one layer isolated inside another only cause dots when
    # the layers move apart: merge anything under 12 px into its surroundings.
    removed = 0
    for name in STACK:
        mask = labels == INDEX[name]
        parts, count = ndi.label(mask)
        if count < 2:
            continue
        sizes = ndi.sum(mask, parts, np.arange(1, count + 1))
        for part in np.nonzero(sizes < 12)[0] + 1:
            speck = parts == part
            ring = dilate(speck, 1.5) & ~speck & visible
            if not ring.any():
                continue
            values, counts = np.unique(labels[ring], return_counts=True)
            labels[speck] = values[np.argmax(counts)]
            removed += 1
    report["specks_merged"] = removed

    # Above the right brow a light strand of the fringe ends in the ink the
    # fringe and the brow share. Cut off there, the fringe had a hole in its
    # lower edge that showed skin as soon as it moved: the end of the strand
    # and the ink that closes it belong to the fringe.
    strand = polygon_mask([(351.5, 246.5), (357.5, 246.5), (357.5, 253), (354, 258), (351.5, 258)])
    strand &= labels == INDEX["face"]
    labels[strand] = INDEX["top"]
    report["fringe_strand_end"] = int(strand.sum())

    # A short highlight at the outer end of the same brow lay right on the
    # cut, half of it in each layer: in motion both halves broke into dots.
    # It stays with the brow, together with the ink around it.
    glint = polygon_mask([(422.5, 283.5), (427, 283.5), (435.5, 290), (435.5, 293.5), (431, 293.5), (422.5, 287)])
    glint &= labels == INDEX["top"]
    labels[glint] = INDEX["face"]
    report["brow_highlight"] = int(glint.sum())

    # At the left temple a strand of the side hair ends in a point on the
    # long lock. Below that point the line running on down is the lock's own
    # outline, and it stays on the lock when the wind lifts the side hair
    # (the cut runs up the middle of the line the two share above the point,
    # so the strand keeps a pointed end).
    outline = polygon_mask([(62.0, 282), (64.5, 282), (64.5, 326.5), (52.5, 326.5), (52.5, 296), (53.5, 296),
                            (55.5, 294), (57.5, 292), (59.5, 290), (60.5, 288), (61.5, 284)])
    outline &= labels == INDEX["top"]
    labels[outline] = INDEX["lockL"]
    report["lock_outline"] = int(outline.sum())

    DATA.mkdir(parents=True, exist_ok=True)
    image = Image.fromarray(labels, "P")
    palette = [0] * 768
    for key, colour in PALETTE.items():
        index = 0 if key == 0 else INDEX[key]
        palette[index * 3:index * 3 + 3] = colour
    image.putpalette(palette)
    image.save(DATA / "labels.png")
    report["pixels"] = {name: int((labels == INDEX[name]).sum()) for name in STACK}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    build()
