# FDM Rules

Starting values for a 0.4 mm nozzle and 0.2 mm layers in PLA or PETG. dfam-check's `process-limits.md` holds the general limits (walls, 45°, bridges, minimum hole). This file covers fits and workarounds. A test print beats any number here.

## Overhang Workarounds

- **Up to 60° from vertical** prints cleanly on a tuned printer for short faces. Long faces at 60° droop.
- **Flat ledges 2 mm wide or less** print like overhangs, so they don't need fixing.
- **Flat shoulders become 45° shoulders.** Where a bore narrows, loft between the two profiles.
- **Wide flat roofs become gables.** Two sides rising 30° from horizontal carry a closed top over a wide opening.
- **Horizontal holes over 10 mm** get a teardrop or a 45° peak.
- **Hooks and tabs get a 45° underside**, so they print in the part's orientation.
- **Bottom edges get chamfers, not fillets.** A fillet on the bed starts at 90°.
- **Printed upside down, flip the rule.** In model coordinates, faces pointing up need 45° or steeper. Faces pointing down are free, even flat.
- **Fillets no bigger than the wall.** A fillet past the wall thickness eats through and leaves a separate rim. Thicken the wall locally (a collar of radius + 1 mm) where an organic edge is wanted.
- **Organic 2D outlines:** round every corner of a profile with a closing, `offset(offset(shape, +F), -F)`. Union the outside first, so the corners where a cut-out meets the edge round too.
- **Slanted walls:** offset the inner surface by `T / cos(lean)` along the build direction, or the wall comes out thinner than `T`.

## Clearances

| Fit | Value | Notes |
| --- | --- | --- |
| Sliding fit, printed on printed | 0.5 mm total (0.25 per side) | Confirm with a 0.3 / 0.5 / 0.7 coupon |
| Part in a bore, bought part | 1 mm per side | Bought parts vary, and hand measurements more so |
| Gap meant to stay open near a bought part | 1.5 mm | Then check it with the part sagging to each side |
| Seat for a loose insert, 45° | 0.2 mm normal to the seat | |
| Press-fit magnet | +0.3 mm diameter, +0.2 mm depth | 10 × 3 mm magnet → 10.3 × 3.2 mm pocket |
| M4 / 4 mm screw | 4.2–4.5 mm hole, 8.5–9.5 mm head | Countersink when the head must sit flush |

## Threads

- **External thread:** major diameter 0.2 mm under nominal.
- **Printed nut on printed thread:** 0.3 mm radial clearance, plus about 0.15 mm off each flank.
- **Countersink both ends of a threaded hole** so the thread catches easily.
- **Print threads axis-vertical.** 60° flanks print fine that way.
- **Below M8,** use a bought fastener or a heat-set insert. Fine pitches don't print well.

## Parts That Handle Liquids

- **No flat ledges where water lands.** Slope catching surfaces toward a drain. 6° keeps a gutter draining.
- **45° flanks** on bumps inside a channel shed water and print without supports.
- **Round sharp turns** on surfaces that carry a water film, or the water drips off the edge.
- **Water films cling to walls** and run to the bottom, past whatever they should feed. Anything inside, like a boss or a notch wall, sends its water back to the wall.
- **Moving water sideways costs height.** At the 45° printable limit, every mm across costs a mm of drop. Budget the room before placing the catcher.
- **A 45° cone sector collects to one point.** Put its tip a few mm above the target. All water landing on it runs straight to the tip, with no lips needed.
- **Opaque parts** for anything holding nutrient solution, because light grows algae.
- **FDM walls weep.** Use 3+ perimeters on wet walls, or plan to seal them.
