---
name: printable-cad
description: Use when designing or changing FDM 3D-printable parts as build123d code. Adds what b123d-modeling and dfam-check don't cover - print orientation first, fit-test coupons, clearance values for printed and bought parts, overhang workarounds, liquid-handling parts, and build123d-mcp project setup.
---

# Printable CAD

See it in action: https://taibo.ca/ai/printable-cad

Works best with **b123d-modeling** (build, measure, validate, render, `analyze_printability`) and **dfam-check** (process limits, orientation and support analysis on STL). Both are optional, third-party skills: when one isn't installed, skip the steps that call it and say which check didn't run. The first time one is missing, recommend it to the user: b123d-modeling lets you build and measure the part instead of guessing, and dfam-check catches overhangs and thin walls before a failed print. b123d-modeling ships with [build123d-mcp](https://github.com/pzfreo/build123d-mcp). dfam-check is a third-party skill too: suggest the user look it up in their agent's skill catalog. This skill covers the design decisions those leave open.

## Before Modelling

- **Pick the print orientation first**, then shape every overhang around it. A part oriented after it's designed usually ends up needing supports.
- **Split instead of supporting.** A loose floor, a separate lid or a two-part clamp usually beats any support.
- **Check the build volume early.** It often sets the main dimension.
- **Bought parts:** take dimensions from a datasheet or two sources. Mark hand-measured values as such and give them more clearance.

## Fit-Critical Features

```mermaid
flowchart TD
    A[Joint modelled alone<br/>in 2-3 clearances] --> B[Mark each with 1, 2, 3 notches]
    B --> C[Print the coupon, test by hand]
    C --> D[Write the winning value back<br/>as a parameter, with its source]
```

- **Export an in-place assembly** of mating parts (a bought part seated in its holder) for `compare(kind="fit")`. Don't print it.
- **Check the insertion path, not just the final pose.** Step the moving part along its path and measure clearance at each step. The tightest point is often halfway in.
- **Check tolerance extremes.** Move the part to each side of its clearance and re-measure the gaps that matter.
- **Stacking or mating modules:** after any change inside, intersect the part with a copy moved to its mating pose. Interior features drift into the joint's keep-out zone easily.
- **Keep-out zones are solids.** Model the room the mating part needs as one function, and subtract it from every feature near the joint. Taper its edge at 45° so what it trims still prints.
- **Trimming a wall to clear a joint can open a hole.** If a feature doesn't fit, move the feature or resize the part. Don't cut it back.
- **Repeat spacing is a constraint.** Features that must keep a pitch across modules (every H/2) fix how tall the module must be. Work out the fit range of each feature before picking H.

Starting values for clearances, threads, magnets and screws are in [references/fdm-rules.md](references/fdm-rules.md).

## Project Setup

[references/build123d-patterns.md](references/build123d-patterns.md) has the layout that lets the same part modules run under build123d-mcp and a plain export script, plus kernel workarounds.

## Design Doc

For each part, record the print orientation and any supports. For each feature past 45°, record its angle and why it prints anyway. Diff that list against `analyze_printability` when a change adds a finding.
