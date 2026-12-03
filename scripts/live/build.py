"""Rebuild everything the live animation needs from the source illustration.

    python scripts/live/build.py            layers, blink frames, atlas
    python scripts/live/build.py --labels   also re-derive labels.png first

Steps (each can also be run on its own):
  bootstrap_labels.py  ownership of every visible pixel (scripts/live/data/labels.png)
  layers.py            the eight depth layers with their concealed areas painted
  eyes.py              blink frames for both eyes
  pack.py              texture atlas + metadata read by javascript/sachi-live.js
"""
from __future__ import annotations

import json
import sys

import bootstrap_labels
import eyes
import layers
import pack
from common import BUILD


def main():
    if "--labels" in sys.argv:
        bootstrap_labels.build()
    layers.build()
    # Stacked at rest, the layers must give back the illustration. A few
    # levels of difference remain on soft edges between layers of nearly the
    # same colour (see matte_layer); anything more is a broken layer.
    rest = json.loads((BUILD / "layers-report.json").read_text())["rest"]
    if rest["mean"] > 0.1 or rest["p999"] > 20 or rest["over4"] > 2500:
        raise SystemExit(f"the layers no longer reproduce the artwork at rest: {rest}")
    eye_meta = eyes.build()
    for side, meta in eye_meta.items():
        if meta["restError"] > 0.01:
            raise SystemExit(f"{side} eye does not reproduce the artwork when open")
    print(json.dumps(pack.build(eye_meta), indent=2))


if __name__ == "__main__":
    main()
