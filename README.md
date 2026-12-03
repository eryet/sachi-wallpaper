# sachi-wallpaper
 A wallpaper with Sachi from SAO, made for Wallpaper Engine

The wallpaper includes a 20-second character loop: Sachi breathes and blinks
while gusts of wind stream her hair out, push her head and shoulders, and
ripple her coat. Review
[hair, face, and body](animation-preview.html) separately or together, or
export the loop as a GIF. Wallpaper Engine exposes character animation, motion
strengths, wind gust strength, and playback speed in its settings.

The wallpaper adapts to laptops, ultrawide and 4K monitors, tablets, and phones.
Landscape screens keep the character on the left and clock on the right;
portrait screens center the character below a notch-safe clock. Rotation and
window resizing update the layout automatically. Stars scale with the viewport,
and touch screens keep a steady composition without pointer parallax.

The character is animated from the one flattened illustration: eight depth
layers, with the areas hidden behind hair and clothing painted in, are built
by `scripts/live` and played by `javascript/sachi-live.js`. See the
[animation guide](ANIMATION.md) for the controls, how the layers are made, and
how to rebuild or retouch them.

An earlier rig ([layer rig editor](rig-editor.html), [rig guide](RIG.md),
[SVG part editor](svg-preview.html)) remains in the repository; the wallpaper
no longer uses it.
