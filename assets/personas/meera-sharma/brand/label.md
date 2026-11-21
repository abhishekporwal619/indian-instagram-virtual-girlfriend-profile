# AI-generated label placement (brand kit)

**Text:** `AI-GENERATED • fictional character`
**Font:** bold sans (Arial / Segoe UI), white on a 165-alpha black bar.
**Placement:** bottom-left, anchored to the corner. The bar's outer edge is inset
`2%` of width from the left and `2%` of height from the bottom; padding `3%`/`2%`.
**Crop survival:** because the bar is anchored to the bottom-left corner and spans
~35% of the width, cropping from the top or the right (the common Instagram crops)
leaves the label intact. Cropping from the bottom/left is not possible without
removing the corner the bar is anchored to.
**Also:** PNG text metadata (`studio.ai_generated`, `studio.synthetic_origin`) and a
`.c2pa.json` sidecar. The pipeline never strips any of the three.
