# Original Hawkeye options

Review the three options in [the comparison](options.html), with [the contact sheet](options.png). Each option contains an editable complete ornament.svg, an airplane.svg detail view, and the seven individual layer SVGs.

- A uses a balanced silhouette with distinct nacelles and eight-blade propellers.
- B uses broader shapes, thicker fins and blades, and larger cockpit openings.
- C adds a refueling probe, a dome lip and restrained wing/nose detail.

All three aircraft are original vector drawings constructed from new paths. The nose-left, tail-right orientation is retained. The ornament body remains 100 mm.

The six non-airplane layers are copied byte-for-byte from approved V2. preserved-layer-hashes.json records their hashes for each option. The new airplane layer includes its own local white separation around its outline. This locally masks the sun/ray artwork where the new plane needs separation. No source edits were made to the lettering, palm, sailboat, rays, water or hanging tab.

These are Step 3 of 8 artwork drafts. The existing 30-degree V-bit remains the intended tool for the whole aircraft. Minimum lands, depth-dependent cutter reach and machining appearance need a tool-aware preview after choosing the drawing. The small details in C are particularly subject to that check.

Regenerate the editable drawings with generate_options.py. The comparison shows the complete ornament above a larger aircraft-only view. Rendering was checked in Chrome headless at 1800 x 1050 and visually inspected twice.

References were used for identifying aircraft features, not for tracing paths.

- [NAVAIR E-2D description and reference photograph](https://www.navair.navy.mil/product/E-2D)
- [NAVAIR eight-blade propeller reference](https://www.navair.navy.mil/node/13376)
- [Northrop Grumman four-fin tail and radar-dome reference](https://investor.northropgrumman.com/node/17866)
