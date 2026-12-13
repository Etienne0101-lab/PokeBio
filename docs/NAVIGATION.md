# Navigation — navmesh from generated 3D habitats

Organisms navigate, traverse, and interact with the rendered 3D
environment through a grid navmesh generated from the same GLB the
frontend displays. Stephen's directive 2026-12-13: environments
"fully meshed" so simulated organisms can navigate/traverse/interact
through the 3D models in 3D space.

## Coordinate contract (critical)

- **Geometry meshed:** the decimated generated scene
  `scene-web.glb` (grassland biome, world `hw-24dbc464315e`,
  1,521,789 triangles rasterized from layers `layer0`+`layer1`;
  `layer2` excluded as sky/background shell — bounds span the whole
  scene on every axis and vertex colour is blue-dominant).
- **Transform:** heights/masks are already in **simulation metres**,
  matching the frontend `normalizeScene` contract (larger horizontal
  extent scaled to the 240 m terrain size, XZ centred on origin,
  lowest scene point at y=0). The artifact carries the explicit
  transform from GLB scene units to simulation metres:

  ```json
  "transform": {
    "scale": 8.161843158543178,
    "offset": [-0.00771, 119.968009, -0.0],
    "axis": "glTF Y-up to simulation Y-up, no axis swap or flip: sim = scene * scale + offset per axis (x east, y up, z south)"
  }
  ```

  i.e. `sim_x = scene_x*scale + offset_x`, likewise y/z. Bounds are
  x/z ∈ [-120, 120] m, y ∈ [0, 240] m. A navmesh position maps 1:1
  onto the displayed GLB terrain; no further conversion is needed
  (or permitted) in the frontend.
- Grid: 256×256 cells, 0.9375 m/cell, row-major `iz*nx+ix`
  (ix east/+x, iz south/+z), cell centres from `origin_x/origin_z`.

## Pipeline (`backend/app/navigation/build.py`)

Offline generation; the artifact ships in
`backend/data/navigation/<biome>.json` (included in the Modal image)
and the runtime API is stdlib-only.

1. **Decode GLB** — plain glTF binary in pure Python; meshopt-
   compressed/quantized GLBs (the decimation pipeline's output) via
   `backend/scripts/decode_glb.mjs` (node + @gltf-transform, resolved
   from `$POKEBIO_GLTF_NODE_MODULES`).
2. **Transform** node/world geometry to simulation metres (above).
3. **Exclude sky layers** (heuristic above, recorded in
   `generated_from.layers_excluded_sky`).
4. **Rasterize** triangle centroids into the grid. Per cell:
   - ground height = 20th percentile of up-facing (normal.y > 0.55)
     triangle heights — the frontend heightfield contract (max would
     be treetops, min falls into pits); fallback to any surface.
   - slope from the height gradient.
   - **walkable**: ground present, slope ≤ 35°, not water/obstacle,
     some up-facing surface; isolated specks dropped.
   - **obstacle**: >50% steep triangles within 3 m of ground
     (trunks/walls/structure).
   - **water**: blue-dominant vertex colour on flat near-ground
     up-facing triangles. **Vegetation**: green-dominant likewise.
     Colour classes are heuristics — low confidence, labelled.
   - **steep**: slope > 35° (too steep to walk; climb/crawl terrain).
5. **Connected components** (4-connected) over walkable cells.
6. **Interaction points** — deterministic farthest-point sampling in
   the largest component: spawn (6), food (vegetation cells), water
   (shore cells; labelled lowest-cell fallback if no water class is
   reached), shelter (beside obstacles), rest (flattest cells).

Regenerate / add a biome when its GLB exists:

```bash
cd backend
POKEBIO_GLTF_NODE_MODULES=<node_modules with @gltf-transform> \
  python scripts/build_navmesh.py <scene-web.glb> \
  --biome grassland --world-id hw-24dbc464315e
```

## Grassland mesh stats (2026-12-13)

65,536 cells; geometry present in 10,393 cells; **1,365 walkable
cells (2.08% of grid, 13.13% of geometry cells)**; 50 components,
largest 602 cells; water 9, obstacle 752, steep 8,898, vegetation 47;
15 interaction points. The generated scene is a layered hemisphere
shell scaled to 240 m, so floor-like terrain is a minority of the
grid — walkable coverage is reported against both denominators and
not inflated. Example: walk path spawn (50.16, 17.34) → food
(60.47, 18.28) = 10.36 m over the terrain surface; walk to scene
centre honestly returns no route (disconnected component), while
fly crosses the full diagonal (282 m).

## Pathfinding (`backend/app/navigation/pathfind.py`)

A* over the grid, 8-connected with corner-cut prevention, cost =
distance × slope/terrain factors, greedy line-of-sight smoothing.
Locomotion profiles mirror UORIE families
(`app.services.model_registry`):

| Profile | Families | Rules |
|---|---|---|
| walk / run | bipedal, quadrupedal | walkable cells, slope ≤ 35°/30° |
| slither / crawl | serpentine / insectoid, amorphous | walkable+vegetation, slope ≤ 40°/45° |
| climb | multilimbed | + steep/obstacle cells at high cost, ≤ 75° |
| swim | aquatic | water cells + adjacent shore only |
| fly | avian | ignores slope/obstacles, cruises above highest ground on route |
| hover | floating | ignores slope/obstacles, 2 m above surface |
| burrow | burrow-capable species | under obstacle/steep slowly, no water |
| — | plant | rooted: no traversal, honestly reported |

Start/goal snap to the nearest traversable cell for the profile;
disconnected regions return `found: false` with a reason, never a
fabricated path. Path points are `[x, y, z]` simulation metres with
y = ground height + profile altitude.

## API

- `GET /api/v1/navigation` — available biomes, profiles, family map.
- `GET /api/v1/navigation/mesh?biome=grassland` — full artifact:
  grid, bounds, transform, stats, interaction points, classification
  notes, and base64 flat arrays (`heights_f32_b64`, `mask_u8_b64`,
  `slope_u8_b64`, `component_i16_b64`). `summary_only=true` omits
  arrays. Mask bits: 1 walkable, 2 water, 4 obstacle, 8 steep,
  16 vegetation, 32 has_ground.
- `GET /api/v1/navigation/path?from=x,z&to=x,z&locomotion=walk&biome=grassland`
  — locomotion accepts a profile or UORIE family name.
- `POST /api/v1/navigation/height` `{points: [[x, z], ...], biome}`
  — batch bilinear height + cell flags/slope/component (≤1000 pts).

Unknown biome → 404 listing available biomes (only grassland has a
generated GLB today; other compartments are spec-only until their
scenes are generated, then one script run each).

## Honest limits

- Heightfield grid: no overhangs, bridges, interiors, or multi-level
  routes; resolution 0.9375 m.
- Vertex-colour water/vegetation classification is a heuristic
  (blue paint ≠ water); geometry classes (walkable/slope/components)
  are high confidence, colour classes low.
- Ground height is a percentile surface, not a physics collision
  mesh; organisms may still clip props above ground level.
- Walkable terrain is fragmented (50 components) because the source
  scene is a layered shell, not a flat terrain; ground profiles
  cannot cross between components — fly/hover/climb can.
