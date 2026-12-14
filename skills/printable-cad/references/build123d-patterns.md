# build123d Patterns

Project setup that works with build123d-mcp, and kernel quirks found on real parts. General build123d workflow lives in b123d-modeling.

## Project Layout

build123d-mcp runs scripts in a sandbox that blocks filesystem imports (`pathlib`, `os`) and any module outside its allowlist. Keep part modules geometry-only and let one runner write files.

```mermaid
flowchart TD
    A[part modules: geometry only,<br/>FOLDER + parts&#40;&#41;] --> B[build.py: uv run, exports<br/>STEP + STL per part]
    A --> C[build123d-mcp execute_file:<br/>result for measure, render, compare]
```

- **Each module** defines `FOLDER` and `parts() -> {name: shape}`. Shared interfaces (joints, outlines) live in one module the others import.
- **Local imports in the sandbox:** set `"env": {"PYTHONPATH": "<parts dir>"}` on the server in `.mcp.json`. Pure-Python modules whose imports are all allowlisted then load automatically.
- **`result` for execute_file:** guard it with `if __name__ == "builtins":`, the name the sandbox runs scripts under. Plain imports then don't build anything.
- **Avoid helper packages the sandbox blocks.** Use build123d faces (`offset`, `&`, `-`, `.center()`) for 2D outline work, not shapely.
- **The sandbox caches imports.** A changed part module doesn't reload in build123d-mcp. Validate with `uv run python`, then `import_cad_file` the exported STEP to render it.
- **Script edits on Windows:** open files with `encoding="utf-8"`. The default cp1252 turns `°` in docstrings into bytes Python won't load.
- **Git:** commit the scripts and the STL exports, since GitHub renders STL in 3D. Ignore STEP exports, which are regenerated and diff badly.

## Kernel Quirks

- **`Plane.move(Pos(...))` moves along the plane's own axes.** To place a profile at a global point, build the plane with an explicit origin: `Plane((x, y, z), x_dir, z_dir)`.
- **Extrude with an explicit `dir`.** A face's normal follows its winding, so `extrude(face, h)` can go the wrong way.
- **Helical ridges don't fuse** reliably with their core. Keep the thread ridge a separate solid overlapping the core by 0.2 mm, export both in one `Compound`, and let the slicer merge them.
- **Booleans fail on coincident helical surfaces** and on compounds of overlapping solids. To compare two versions, pair solids one by one. Where a cut silently returns nothing, check that the intersection equals the full volume.
- **Unions drop solids silently.** The result stays valid, but the added solid is missing. After each feature union, check that `(result & feature).volume` equals `feature.volume`. A body that comes out at a fraction of its expected volume means a boolean collapsed.
- **Check `is_valid` on each feature before adding it.** A cone with a zero-radius apex, cut by a wedge prism, came out invalid on one side only. Its mirror image was valid. Build cone sectors with `revolve(profile, Axis.Z, angle)` instead.
- **Booleans can fail at one size and work at another.** Bisect the parameter, then record the limit in the constant's comment.
- **Fillets fail on edges next to trimmed geometry.** Fillet first and trim after, or keep trims clear of the filleted edges.
- **Cutters overshoot.** Start a cut 1 mm before the face and end it 1 mm past, to avoid coincident faces.

## Porting From Another Kernel

Rebuild each part and compare it with the old STEP: volume, bounding box, and exact boolean difference both ways (`compare(kind="fit")` reports `a_volume_outside_b` and `b_volume_outside_a`). Zero both ways means the port is exact.
