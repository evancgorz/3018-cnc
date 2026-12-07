# Paisley picture-frame ornament

The current [wallet-print revision](wallet-photo/photo-fit.png) fits a standard [Walgreens 2 × 3 in wallet print](https://photo.walgreens.com/store/wallet-prints-details). Separate one print from the sheet, then clip four 45° corners using the [actual-size guide](wallet-photo/wallet-trim-guide.svg). The cuts measure 5.5 mm along each edge of the top corners and 3.5 mm at the bottom. Center the print behind the front, with 1.5 mm of overlap on each side and 6.35 mm at the top and bottom. The 47.8 × 63.5 mm visible opening and four shallow dots over the photo are reflected in the new [V-bit plus flat-bit layout](wallet-photo/v-bit-engraving.svg) and [flat-bit-only layout](wallet-photo/flat-bit-only.svg). The finished outlines and staggered sheet placements are the same as the upright portrait layout below.

## Wallet-print machining review

The selected [V-bit and flat-bit plan](wallet-photo/machining-review/v-bit-engraving/preview-report.json) makes one engraved front and one matching solid backing on a single sheet. Each piece has the same outer outline and a 4.1 mm ribbon hole. The window center is waste held by two bridges until removal. The [labeled top cutter sweep](wallet-photo/machining-review/v-bit-engraving/machine-layout-top.png) and [oblique depth view](wallet-photo/machining-review/v-bit-engraving/machine-layout-depth.png) show this one layout. All geometry checks passed. The estimated cut time is 162 minutes, excluding acceleration and tool changes.

Orient the 6 × 8 in, 3.25 mm three-ply plywood with the 6 in edge along machine X. The native review places the backing 1 mm toward the front compared with the artwork layout. The contours are 3.79 mm apart, and a measured sweep of the programmed profiles leaves at least 0.59 mm to the neighboring finished edge. Set X0 at the left stock edge, Y0 on the line 16.5 mm in from the near edge, and Z0 at the stock top for each tool. This datum leaves 0.664 mm between the farthest programmed Y and the saved 170 mm travel limit if placed at the near end of usable Y. Confirm the mounted stock position within that margin, actual cutter reach, spoilboard capacity for 0.35 mm breakthrough, and clamp and holder clearance at the 3 mm retract height.

The V-bit version starts with the 30° V-bit and 0.1 mm tip, carving to 0.55 mm with 0.15 mm stepdown at 300 mm/min feed and 60 mm/min plunge. The 3.175 mm flat bit then recesses the four dots above the print to 0.80 mm. In the flat-only version the same flat bit engraves the dots and all broader flourishes to 0.80 mm. Both flat-bit sequences then cut the decorative openings and ribbon holes, relieve the window bridges to 2.00 mm, cut the rest of the window kerf through, and cut both outside profiles. Flat-bit passes use 0.35 mm maximum stepdown, 90 mm/min feed, and 25 mm/min plunge. Both use the prior S1000 spindle command. Through depth is 3.60 mm, with 1.25 mm retained in each of the eight outer tab cores and two window-bridge cores.

The current [upright portrait layout](portrait-upright/layout-preview.png) staggers the full-size front and backing on the fixed 6 × 8 in sheet. The closest edge-to-edge gap is 4.50 mm. With the 3.175 mm cutter and 0.02 mm profile allowance, the projected cutter-center span is 147.22 × 168.47 mm against the saved 290 × 170 mm profile. The projected cutter sweep stays 1.01 mm inside the left and right stock edges. The profile kerfs overlap in waste near the closest approach. Editable layouts are available for [V-bit engraving](portrait-upright/v-bit-engraving.svg) and [flat bit only](portrait-upright/flat-bit-only.svg). The machining review below applies to the earlier 8 in X layout.

The reference image supplied the proportions, scalloped profile, four paisley motifs, and two-piece construction. Each editable SVG lays out one front and one solid backing on the same sheet. The review image shows both front options before assembly.

| Dimension | Size |
| --- | --- |
| Each piece, including ribbon loop | 3 × 3.75 in (76.2 × 95.25 mm) |
| Visible photo window | 2 × 2.5 in (50.8 × 63.5 mm), with 2 mm corner radii |
| Suggested photo trim | 54 × 67 mm, centered on the window |
| Stock sheet | 6 × 8 in (152.4 × 203.2 mm) |
| Ribbon hole | 4.1 mm diameter, aligned across both pieces |
| Sheet spacing | 4.3 mm between pieces, 4.2 mm at each end |

## Front options

- [V-bit engraving and flat-bit cutouts](v-bit-engraving.svg) uses the V-bit for the inset paisley lines, dots, and leaf sprays. The flat bit cuts the eight 3.5 mm decorative holes, window, ribbon holes, and profiles.
- [Flat-bit only](flat-bit-only.svg) cuts the same eight holes and two rounded side curls through the front. The top and bottom curls and eight surrounding grooves are recessed. The intended flat cutter is 1/8 in (3.175 mm).

Blue identifies decorative through-cuts in the SVGs. Brown identifies recessed artwork. Each SVG separates the front and backing profiles, openings, and detail types into named groups. The dashed sheet outline is a layout guide. The V-bit SVG uses editable centerlines for the fine paisley outlines and filled shapes for the leaves and dots.

The centered print overlaps the window and clears the decorative openings in both drafts. The openings expose the backing in the assembled ornament. A dark finish on the backing under those openings would make them read more like the reference.

## Design checks and machining inputs

The two profiles match, each front remains one connected piece after the decorative cutouts, and the closest modeled cut-through separation is 2.00 mm at the ribbon hole to the outer edge. Each flat-bit detail includes space for the nominal cutter. Those are geometry checks. Cutter reach throughout the recesses, retained wood after engraving, and workholding still need the actual FreeCAD cutter-sweep review.

The machining review uses the usual 3.25 mm three-ply hobby plywood, a 30° included-angle V-bit with a 0.1 mm tip, and the 3.175 mm flat bit. Verify actual stock and tool reach at setup.

| Order | Operation | Planned depth below stock top |
| --- | --- | --- |
| 1 | V-bit engraving or flat-bit recessed curls and flourishes | 0.55 mm V-bit or 0.80 mm flat |
| 2 | Flat-bit decorative cutouts and both ribbon holes | 3.60 mm |
| 3 | Flat-bit relief over both photo-window bridges | 2.00 mm |
| 4 | Flat-bit photo-window breakthrough around the bridges | 3.60 mm |
| 5 | Flat-bit front and backing profiles with four tabs per piece | 3.60 mm |

The V-bit leaves at least 2.70 mm under the recesses. The flat bit leaves 2.45 mm under its recessed pattern. The V-bit is planned at 300 mm/min feed, 60 mm/min plunge, and 0.15 mm maximum stepdown. The flat bit uses 90 mm/min feed, 25 mm/min plunge, and 0.35 mm maximum stepdown. Both reuse the previous plan's 1000 RPM spindle command.

The machining layout places the 8 in edge along machine X, with the backing on the left and the front on the right. Both pieces sit sideways with their ribbon holes pointing in +X. They fit at full size with 4.3 mm between the profiles. The outside cutter sweep spans X 1.00–202.20 mm and Y 34.89–117.49 mm, leaving about 1 mm at each short end of the sheet. XY zero is the lower-left stock corner and Z zero is the stock top for each tool. Check the holder and clamps against the proposed 3 mm Z clearance. A spoilboard must accommodate the 0.35 mm breakthrough. Remove the eight outer tabs and two window bridges after machining.

`machining-review` contains the exact native preview for each option. Both retain 1.25 mm at the sampled cores of all eight outer tabs and both window bridges. Every decorative cutout and the photo-window kerf outside the bridges reaches 3.60 mm. The 0.1 mm depth sampling shows at least 99.2% breakthrough coverage for every decorative and ribbon opening, and 99.5% for the window kerf. The feed-based estimates exclude machine acceleration and tool changes.

| Option | Feed-based estimate | FreeCAD evidence |
| --- | --- | --- |
| V-bit engraving and flat-bit cuts | 164 minutes | [Preview report](machining-review/v-bit-engraving/preview-report.json), [depth checks](machining-review/v-bit-engraving/sampled-depth-checks.json) |
| Flat bit only | 156 minutes | [Preview report](machining-review/flat-bit-only/preview-report.json), [depth checks](machining-review/flat-bit-only/sampled-depth-checks.json) |

Review the [machine XY layout](machining-review/machine-layout-top.png) and [oblique depth view](machining-review/machine-layout-depth.png). The square inside the window kerf is the panel held by the two bridges. It comes out after the bridges are trimmed.

`prepare_preview.py` converts the SVGs into metric FreeCAD preview plans. Run each with the documented `ttc3018_control.cam.freecad` preview command, then pass the two preview directories to `render_preview.py` in V-bit, flat-bit order. The rendered review shows the depth sampled from the native cutter paths.
