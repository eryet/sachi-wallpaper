# Sachi character animation

The wallpaper plays a deterministic **20-second loop**: Sachi breathes and
blinks, and three gusts of wind blow through toward screen left. A gust
streams her hair out, pushes her head and shoulders, makes her narrow her
eyes, and ripples her coat; then everything swings back. Between gusts a
breeze keeps her hair swaying and she never stands quite still. Every
movement is a function of the loop time alone, so the loop closes exactly, any
moment can be drawn directly (scrubbing, GIF export), and nothing drifts
however long the wallpaper runs. The loop starts from the original
illustration, and with every movement at 0% the picture is that illustration.

- **Wind.** Gusts start at 0.8 s (strong, about four seconds), 8.6 s (medium)
  and 14.4 s (short and lighter). While one blows it surges at about the
  pace the long hair swings at, so the locks flap out and back instead of
  being held out. In the calm after each gust a light puff of air follows
  (5.7, 12.5 and 17.3 s) on top of a breeze that never quite stops.
- **Hair.** Each strand is a damped spring driven by the wind: it answers late,
  overshoots, swings back past rest and settles. The strands do not move as
  one piece: the wind reaches the fringe from the right, the near lock next
  and the far lock last, which also swings more slowly, so the two locks are
  up to 36 px out of step. A wave runs down every strand toward its tip,
  large in a gust and slight in the breeze. At the default strength the
  longest lock's tip travels about 56 px (in the 708 × 970 px artwork) and
  the fringe and side hair up to about 22 px; with hair and wind both at
  150% the lock reaches about 81 px. Between gusts the lock tips still
  travel 11 to 17 px and nothing hangs still for more than a moment.
- **Face.** The head sways slowly about the neck (under one degree) with
  smaller, quicker movements on top, and eyes, nose and mouth slide up to
  three pixels over the skull as it turns. A gust tips the head about one
  degree with the wind (some eight pixels at the crown), and she narrows her
  eyes against it (roughly a quarter closed in the strong gust, less in the
  others).
  Eight blinks per loop at 1.0, 3.6, 6.9 + 7.27 (a double blink), 8.86, 11.8,
  14.6 and 18.7 s; three of them answer a gust arriving. Lids fall faster than
  they rise.
- **Body and coat.** Five breaths per loop of slightly different depth lift
  the shoulders; the head follows a moment later, and she shifts her weight
  by about a pixel either way. In a gust she leans about three pixels with
  it and ripples run across the coat (about nine pixels of travel in all). The lower edge of the artwork does not move. Wallpaper
  Engine calls this control “Clothing movement”.

The strength sliders multiply: hair movement × wind strength, clothing
movement × wind strength. Above 100% the product is soft-limited, so both at
150% give about 1.45 times the default travel, not 2.25 times.

## Responsive wallpaper

`index.html` fills the current viewport, including mobile browser height changes.
The original 1920 × 1080 character framing is retained on that screen size.
Other landscape sizes scale the illustration proportionally and anchor the
clock within the usable screen. Portrait layouts put the clock above the
character, with space for screen notches and rounded corners. The background
covers the viewport with a separate focal position for portrait compositions.

`javascript/sachi-layout.js` calculates placement for both the static fallback
and animated atlas, so they share the same framing. Pointer parallax is bounded
on desktop and disabled for touch, portrait, and reduced-motion settings.
Stars use viewport coordinates and a capped high-DPI canvas. The star-count
setting is the density at 1920 × 1080; fewer particles appear on smaller screens,
with a cap on very large screens. Both character animation and particles respect
the host's pause state and frame-rate limit; particles also pause when hidden or
reduced motion is requested.

Browser checks cover 12 sizes from 320 × 568 through 5120 × 1440 and 3840 × 2160,
plus rotation, changing viewport height, safe areas, host controls, and missing
atlas fallback. See `images/sachi-animation/responsive-validation.json` (recorded
with the earlier player; the layout code has not changed since).
The phone, tablet, and laptop layouts also pass WebKit checks, including mobile
rotation. These are browser viewport and touch emulations; physical device and
native Wallpaper Engine checks remain useful before a workshop release.

## Review

Open `animation-preview.html` through a local server (for example
`python -m http.server`, then `http://localhost:8000/animation-preview.html`).

- **01 Hair / 02 Face / 03 Body and coat / Whole animation** isolate one group.
- The speed slider and presets run from 0.1× to 2×. Scrub the timeline to
  inspect any moment; **Original rest pose** shows the untouched illustration.
- **Replay strong gust** restarts just before the first gust at 1×.
  **Review blink at 0.1×** isolates the face just before the last blink,
  in still air; **Review double blink at 0.25×** plays the pair near seven
  seconds.
- Hair, face, body and wind strengths range from 0% to 150%. Wind scales
  the gusts and what they do to her (the swing, the push, the narrowed eyes,
  the ripples); at 0% the breeze and its light puffs, the sway, blinking and
  breathing remain. Setting a strength to zero switches that group off.
- **Save motion settings** downloads the current values as JSON.

The controls affect the preview only. In Wallpaper Engine the matching
properties are **Character animation**, **Hair movement**, **Facial movement**,
**Clothing movement**, **Wind gust strength**, and **Animation speed**
(25% to 200%). Character visibility, RGB, clock, and particle options are
unchanged.

## Export a GIF

In `animation-preview.html`, choose **Export GIF** below the motion settings.
The export uses the active motion group, the movement strengths, wind, and
playback speed at the moment you press **Export animation GIF**. It renders one
complete loop from its beginning. At 2× the GIF lasts 10 seconds; at 0.5× it
lasts 40 seconds. It repeats indefinitely.

- **Compact:** longest edge 360 px, up to 12 fps.
- **Balanced:** longest edge 640 px, up to 20 fps.
- **Detailed:** longest edge 960 px, up to 25 fps.
- **High:** longest edge 1280 px, up to 30 fps.
- **Ultra:** longest edge 1920 px, up to 50 fps.

Every preset exports its selected longest-edge size, even in a narrow browser
window: a second, hidden player draws the character at the exported size, so
the on-screen preview is not a resolution cap and keeps playing meanwhile.
Larger exports take longer and produce larger files. The artwork's original
detail (the figure is 708 px wide) and GIF's 256-color palette still limit
fidelity.

The GIF follows the scene's aspect ratio, with the figure centered and the cut
lower edge of the artwork resting on the bottom of the frame, as in the
preview. **Match preview** includes the displayed wallpaper background, or the
plain blue background when that checkbox is off. **Transparent** exports the
character with GIF's binary transparency.

Rendering takes place locally. Progress and **Cancel export** remain available;
the preview's playhead and settings are not changed. A download link stays
available after completion. Slower speeds use longer frame delays instead of
more frames (at most 1,000 frames for Ultra), keeping memory bounded. Only one
RGBA frame is sent to the encoder at a time; encoded output has a 256 MiB size
guard. The palette is sampled at moments that between them show everything the
loop shows (rest, each gust at full strength, closed eyes) and stays fixed
across frames to avoid color flicker, with spatial dithering to soften color
bands. Unchanged opaque background pixels are reused to reduce file size. The
vendored gifenc 1.0.3 encoder and its MIT license are under
`javascript/vendor/`.

## Artwork and layers

There is one source: the flattened illustration `images/sachi_ai_scale.png`.
`scripts/live` separates it into **eight depth layers**, bottom to top:

| Layer | What it holds |
| --- | --- |
| `back` | the bob behind the ear |
| `lockL` | the long lock at screen left |
| `neck` | neck and the skin under the jaw |
| `face` | head, ear, and facial features |
| `wisp` | the thin strands across the cheek and jaw |
| `lockR` | the long lock in front of the ear |
| `top` | crown, fringe, and hair clip |
| `body` | hood and clothing (in front of the neck, chin, and hair ends) |

A layer is more than a cutout. Whatever a moving layer in front can uncover is
painted in: the face continues under the fringe and the locks; the ear's
outline, the neck edge and the points of the bob continue behind the long
lock; the far lock continues under the cheek and under the side hair; the
neck and its chin shadow continue under the thin strands; and hair ends
continue behind the hood, far enough for the widest swing. Edges are soft
mattes, so a layer that moves does not carry a rim of its neighbour's color
along. Stacked without movement, the layers give back the illustration (a few
levels of difference remain on about a thousand soft edge pixels where two
layers of nearly the same color meet; the build fails if that grows).

The blink is painted too: for each eye, eight stages of the lid coming down,
made by carrying the artist's own lash line from its open position to the
closed one while eyelid skin appears above it. The first stage continues the
open eye without a visible switch.

Concealed areas are inferred from one picture. They hold up at the supported
strengths (the loop was reviewed frame by frame at 100% and at 150%), but they
are a reconstruction, not the artist's drawing.

## Runtime

`javascript/sachi-live.js` draws each layer as a mesh on a 12 px grid and moves
its vertices: with the head, with the breathing torso, and with up to two
strands. `images/sachi-live/atlas.png` holds the layers and blink frames;
`atlas.js` describes them. Both are plain local files, so the wallpaper does
not need a web server.

WebGL draws the meshes with a sharper-than-bilinear filter, so line art does
not pulse between crisp and soft as it drifts by fractions of a pixel. The
canvas is drawn at the size it is shown (up to 2× the artwork). Without WebGL
a Canvas 2D renderer draws the same motion on a coarser mesh. If the atlas
cannot be loaded at all, the original PNG stays visible.

`javascript/sachi-wallpaper.js` connects the player to the page. Playback
respects reduced-motion preferences, document visibility, the host's pause
event, and the host's configured FPS limit. Pause reasons are tracked
independently so, for example, unhiding the character cannot override a host
pause. The [Wallpaper Engine property listener reference](https://docs.wallpaperengine.io/en/web/api/propertylistener.html)
describes the host callbacks used by the integration.

## Rebuild the layers

Requires Python 3.10+ with Pillow, NumPy, and SciPy.

```sh
npm run build:live      # python scripts/live/build.py
npm test
```

| Step | Result |
| --- | --- |
| `bootstrap_labels.py` (only with `--labels`) | `scripts/live/data/labels.png`: which layer owns each visible pixel |
| `layers.py` | `images/sachi-live/layers/*.png`, each aligned to the 708 × 970 artwork |
| `eyes.py` | `images/sachi-live/eyes/*.png`, the blink stages |
| `pack.py` | `images/sachi-live/atlas.png` and `atlas.js` |

`.live-build/` receives a report: `rest-composite.png` (the stacked layers),
`rest-error.png` (difference from the illustration, 12× amplified), and
`layers-report.json`.

Ways to change the artwork, from most to least automatic:

- **Move a boundary between layers:** edit `scripts/live/data/labels.png` in a
  paint program (indexed color, one index per layer in the order above, index
  0 = transparent), then run the build. `python scripts/live/build.py --labels`
  instead re-derives the label map from scratch; it starts from the earlier
  52-part separation in `images/sachi-rig/layers` and discards hand edits.
- **Change how a concealed area is painted:** the hand-placed guides (ear
  outline, neck edge, the bob's points behind the lock, jaw line, the far
  lock's edges, lock tips, and a few redrawn line crossings under `RETOUCH`)
  are the constants at the top of `scripts/live/layers.py`, in artwork pixels.
- **Retouch a layer by hand:** paint on `images/sachi-live/layers/<name>.png`,
  then run `python scripts/live/pack.py`, which repaints the blink stages and
  repacks the atlas. A full build overwrites such edits, so keep a copy.

Timing, strengths and which part follows which strand are in
`javascript/sachi-live.js` (`BLINKS`, `GUSTS`, `PUFFS`, `SPRINGS`, `BIND`).

## Validation

`npm test` covers the new player in `tests/sachi-live.test.cjs`: atlas
contents, mesh integrity, setting limits, exact loop closure and a smooth
seam, the rest pose, movement bounds and unfolded meshes at maximum strength,
fixed roots and lower edge, the delayed hair response, the breeze and puffs
between gusts, the two locks swinging out of step with a wave running down
them, the blink schedule at 30 and 60 fps, the narrowed eyes, the lean and
coat ripple in a gust, and breathing and wind ranges.

In Chromium, the full loop was captured every 0.1 s at default strength and
reviewed, and every 0.1 s at 150% and scanned for gaps between layers; the
Canvas 2D path, 2× resolution, the preview's controls, and GIF export were
exercised. Native Wallpaper Engine behavior still needs a check in Wallpaper
Engine itself.

## Earlier tools

The first animation system is still in the repository but the wallpaper no
longer loads it: `javascript/sachi-animation.js`, `sachi-wind.js`,
`sachi-rig.js`, `images/sachi-animation/`, `images/sachi-rig/`, the layered
SVG `images/sachi_ai_scale.svg` with `svg-preview.html`, the
[rig editor](rig-editor.html) described in [RIG.md](RIG.md), and
`npm run build:animation`. Rigs saved from the rig editor do not affect the
wallpaper any more.
