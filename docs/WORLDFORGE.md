# POKÉBIO WorldForge

AI-generated, biologically interactive 3D habitats. **HunyuanWorld generates
the world. POKÉBIO makes that world alive.**

WorldForge is an additive expansion of POKÉBIO v1.0: it adds a
provider-independent world-generation layer on top of the existing
physiology, behaviour and simulation engines. Nothing in v1.0 was removed
or changed to make room for it.

## Architecture — the five components

```
POKÉBIO WORLD FORGE
        |
        v
HUNYUANWORLD GENERATOR          (provider interface — see below)
        |
        v
GENERATED WORLD                 (render geometry + sim geometry, separate)
        |
        v
WORLD INTERPRETATION            (POKÉBIO rules -> environmental entities)
        |
        v
ENVIRONMENTAL ENTITY MAP        (object_registry)
        |
   +----+----------------+
   |                     |
   v                     v
PHYSICS ENGINE        NAVIGATION ENGINE   (navmesh from heightfield, A*)
   |                     |
   +----------+----------+
              |
              v
     POKÉBIO SIMULATION         (authoritative; renderer only displays)
        |            |           |
        v            v           v
  PHYSIOLOGY    BEHAVIOR     ECOLOGY
        |            |           |
        +------------+-----------+
                     |
                     v
              LIVE WORLD STATE     (render-state DTO + state hash)
                     |
                     v
              THREE.JS RENDERER    (React Three Fiber)
```

### A. HunyuanWorld Generation Service — `worldforge-service/`

Runs separately from the backend (GPU + heavy dependencies). Two-stage
pipeline preserving the upstream structure:

- Stage 1 — panorama generation (`demo_panogen.py` equivalent):
  text/image prompt → panoramic environmental representation.
- Stage 2 — 3D scene generation (`demo_scenegen.py` equivalent):
  panorama → hierarchical 3D reconstruction, semantic decomposition,
  exported scene assets.

### B. World Interpretation Engine — `backend/app/worldforge/world_interpreter.py`

POKÉBIO's rules map generated objects to environmental entities with
biological meaning. A generated tree is visually a tree; only the
interpreter decides it is climbable, provides shade/shelter, and is a
potential nesting site. Rules are POKÉBIO's — never assumed from
HunyuanWorld output. Example entity:

```json
{"object_id": "habitat_tree_001", "category": "vegetation",
 "subtype": "large_deciduous_tree", "position": [12.4, 0.0, 8.2],
 "properties": {"climbable": true, "provides_shade": true,
                "provides_shelter": true, "potential_nesting_site": true},
 "ecological_roles": ["habitat_structure", "cover", "nesting_resource"]}
```

### C. Environmental Physics and Interaction Engine

`backend/app/simulation/navigation.py` (grid navmesh from the sim
heightfield, slope limits, water as barrier / traversable, A*) and
`organism_controller.py` (need-driven movement, weather response).
Terrain collision, walkable surfaces, elevation, water boundaries,
climbable surfaces, obstacles, shelter volumes, navigation meshes and
resource interaction points are all derived from simulation geometry.

### D. Biological Environment Interaction Engine

`backend/app/simulation/environmental_interactions.py`: capabilities are
derived from each organism's morphology, physiology and behaviour —
never hard-coded per species in the core. Pikachu seeks shelter in rain;
Bulbasaur seeks light and moisture; Squirtle enters and leaves water;
Pidgeotto flies and nests; Caterpie forages on vegetation; Oddish
photosynthesises. Species profiles supply capability flags; the demo
population config (`living_forest.LIVING_FOREST_CAPABILITIES`) only fills
gaps the seed profiles do not declare.

### E. Live Ecosystem Synchronisation — `backend/app/simulation/world_sync.py`

Simulation state → render-state DTO (positions, physiology, behaviour,
events, SHA-256 state hash). Deterministic: same seed + config ⇒ identical
render state. The Three.js renderer displays the DTO verbatim.

## Dual geometry

Every world stores render geometry (visual meshes, LOD levels, instancing)
**separate** from simulation geometry (simplified terrain mesh, collision
volumes, nav surfaces, resource zones). Visual geometry is never used for
collision or navigation, and simulation geometry is never rendered as the
visual scene. Enforced by schema (`worldforge/models.py`) and by test
(`test_dual_geometry_separation`).

## API — `/api/v1/worldforge`

| Endpoint | Function |
|---|---|
| `POST /worldforge/generate` | Generate a new environment (async job) |
| `POST /worldforge/generate-from-image` | Generate from a reference image |
| `GET /worldforge/jobs/{id}` | Check generation progress |
| `GET /worldforge/worlds` / `GET /worldforge/worlds/{id}` | List / retrieve world metadata |
| `GET /worldforge/worlds/{id}/assets` | Asset manifest + geometry counts |
| `POST /worldforge/worlds/{id}/analyze` | Interpret environmental objects |
| `POST /worldforge/worlds/{id}/populate` | Populate with Pokémon |
| `POST /worldforge/worlds/{id}/simulate` | Start ecosystem simulation |
| `GET /worldforge/worlds/{id}/state` | Retrieve current world state |
| `POST /worldforge/worlds/{id}/experiments/drought` | Drought experiment (baseline vs drought) |
| `POST /worldforge/worlds/{id}/upload` | Manual GLB/GLTF world upload |
| `GET /worldforge/worlds/{id}/fields` | Light / moisture / resource sample |
| `GET /worldforge/providers` | Available generation providers |

Generation is asynchronous: submit, receive a job ID, poll the job. The
`local` provider completes in-process; cloud providers poll their own jobs.

## Provider interface

`backend/app/worldforge/generator.py` — `WorldGenerationProvider` with
`generate_panorama`, `generate_scene`, `get_job_status`, `retrieve_world`.
Selected by env `WORLDFORGE_PROVIDER`: `local` | `manual` | `runpod` |
`modal` | `huggingface`. Manual upload (`POST .../upload`) means POKÉBIO
never depends on any single generation model.

Cloud providers speak a real job protocol: Modal and Hugging Face
workers expose `POST /generate`, `GET /jobs/{id}`, `GET /worlds/{id}`,
`GET /worlds/{id}/assets/...` (see `worldforge-service/workers/job_api.py`);
the backend polls until the job is ready or `WORLDFORGE_JOB_TIMEOUT_S`
(default 1800 s) expires. RunPod is the exception — it speaks RunPod's
native Serverless REST API (`POST {endpoint}/run`,
`GET {endpoint}/status/{id}`) and requires S3 for assets. A generated
world comes back as a World whose render geometry references the remote
GLB/panorama and whose entities are filled by `/analyze`; the returned
World's simulation geometry is a Living-Forest scaffold until GLB →
heightfield extraction lands. See `docs/WORLDFORGE_HOSTING.md` for the
hosting comparison and `docs/MODAL_DEPLOYMENT.md` for the recommended
free path.

## Living Forest — first demonstration environment

`world_assets/environments/living_forest/living_forest.json` — dense
deciduous forest, grassland clearings, freshwater river + waterfall +
pond, underground burrows, rock formations, fallen logs, understory,
elevated nesting sites, 8 zones / microhabitats, 234 interpreted
entities, 48×48 heightfield over 240 m. Population: Pikachu 8, Bulbasaur 8,
Caterpie 12, Pidgeotto 4, Squirtle 6, Oddish 10.

### Drought experiment — measured, seed 42, 120 steps (API)

| Metric | Baseline | Drought (0.8) | Shift |
|---|---|---|---|
| Alive (of 48) | 32 | 25 | −7 |
| Avg hydration | 0.436 | 0.086 | −0.350 |
| Avg hunger | 0.406 | 0.511 | +0.105 |
| Avg stress | 0.470 | 0.720 | +0.250 |
| Avg energy | 0.724 | 0.686 | −0.038 |
| Competition events | 5,463 | 8,187 | +2,724 |
| Water-zone occupancy | 0.594 | 0.720 | +0.126 |

Water availability declines, vegetation/food declines, organisms crowd
onto the remaining water (pond occupancy rises), competition rises,
distributions shift. Competition events are per-pair-per-step co-location
counts of competing species sharing a food/water resource zone.

Survival tuning notes (honest): at 60 steps 41–43/48 agents are alive
with all six species present; by 120 steps 25–32 survive. Pikachu is the
most fragile (high activity cost + Pidgeotto predation) — it persists in
2 of 3 seeds at 120 steps. A scarcer-habitat calibration pass is a sensible
follow-up, not a defect in the architecture.

## WorldForge Studio (frontend)

`frontend/src/pages/WorldForgeStudio.tsx` + `components/worldforge/` +
`visualization/` (R3F WorldRenderer, OrganismRenderer, HabitatObjects,
NavigationOverlay, EnvironmentalEffects). Five areas: World Generator,
Habitat Editor, Population Manager, Live Simulation, Ecological Analytics.
The Living Forest loads and runs in-browser from the backend; the page
degrades gracefully when the backend is offline.

## Roadmap (spec §10, phases 1–8)

1. HunyuanWorld integration — provider interface + service ✓ (this release)
2. World asset pipeline — importable 3D environments ✓ (manual upload + assets)
3. WorldForge interface — interactive environment editor ✓
4. Environmental interpretation — semantic habitat mapping ✓
5. Physics and navigation — traversable environments ✓
6. Organism integration — Pokémon inhabit the environment ✓
7. Live synchronization — organisms interact in real time ✓
8. Ecological visualization — fully interactive ecosystem simulation ✓

Remaining (not in this release): live HunyuanWorld GPU inference (needs a
configured cloud provider — see `docs/RUNPOD_DEPLOYMENT.md`), multi-biome
generation presets, evolutionary ecosystem simulation (extension point).

## Licensing

HunyuanWorld-1.0 is under the Tencent HunyuanWorld-1.0 Community License,
not MIT/Apache. See `docs/WORLDFORGE_LICENSE.md`. POKÉBIO core stays MIT;
the HunyuanWorld integration is isolated behind the provider interface.
