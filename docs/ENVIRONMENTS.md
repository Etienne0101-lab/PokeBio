# Virtual Environments — species-tailored ecosystem compartments

Stephen's directive (2026-12-12): *"extend to Virtual environments
that allow these sentient creatures to explore and roam their
ecosystem tailored specifically to each of their Environmental
conditions. Work on perfecting the back end infrastructure for this
and then we will work on rendering per Pokemon based virtual
environments that can be compartmentalized and miniaturized as we've
done with the decimation. Do not compromise or delete anything in
terms of our current operational capacity."*

This document covers the backend phase. Rendering per-Pokémon
compartment scenes is the next phase; the scene-spec contract it
will consume is defined here (§7).

## 1. Architecture

```
backend/app/environment/
  biomes.py        14-biome catalogue: base microclimate, resource
                   regime, modulation amplitudes, scene spec
  niches.py        niche profile loading + comfort scoring +
                   bounded physiology factors
  compartments.py  compartment graph, microclimate/resource tick,
                   preference-driven roaming, serialize/restore
backend/data/niche_profiles.json      151 species niche profiles
backend/scripts/generate_niche_profiles.py   deterministic generator
backend/scripts/environment_demo.py          roaming demo
backend/app/routers/environments.py          read-only API
```

Integration is opt-in everywhere, following the established pattern
(personalities / day_night): `EcosystemModel(environments=True)`.
Default off — Living Forest parity (11 pairings / 8 hatchings / 106
care feedings, seed 42) is bit-identical, tested. The automation
flag is feature-detected and env-gated
(`POKEBIO_AUTOMATION_ENVIRONMENTS`, default `0`): the living
persistent world is untouched until deliberately flipped.

## 2. Species niche profiles (151)

Each profile carries: preferred biomes (ranked), terrain,
temperature preferred/min/max, humidity preferred/range, water
proximity + depth preferred/max, vegetation density, light level,
altitude preferred/range, salinity where apt (null otherwise),
shelter preference, confidence, and provenance.

Derivation (deterministic, `generate_niche_profiles.py`):
benchmark habitat sets the base microclimate → primary/secondary
types shift it (fire +11 °C/−humidity, ice −19 °C, water raises
proximity/depth, ghost dims light, …) → locomotion family from the
model registry sets water/altitude/vegetation needs → curated
overrides for clear portrayals (Gyarados deep water, Charmander
warm/dry/water-averse, Articuno cold tundra, Oddish humid shade,
~70 curated entries). Analogue organisms are recorded in
provenance. Classification on every profile:
`evidence_derived_model_parameters_not_canon`. Confidence 0.8
curated, 0.55 derived, 0.4 for `rare`-habitat species.

Generator is merge-only by default: existing entries win, missing
species are added; `--refresh` regenerates.

## 3. Biomes and compartments

14 biomes: temperate forest, canopy, grassland, wetland, pond/lake,
river, deep water, coastal, rocky highland, cave, volcanic, desert,
tundra, urban edge. Each defines base temperature/humidity/light
factor/water coverage+depth/vegetation/food/water/shelter/altitude/
salinity/terrain, diurnal + seasonal temperature amplitudes,
resource regeneration rates, soft carrying capacity, and a scene
spec (§7).

Default world: 20 compartments (5×4 grid over the 100×100 sim
world), cold/high ground north, forest heartland, wetland/river
mid, desert/pond/coastal/deep-water south. Every biome appears at
least once, so every niche has a reachable home. Compartments have
bounds, centre, adjacency (4-neighbour graph), capacity, and live
state: temperature, humidity, light, water coverage, vegetation,
food/water/shelter resources, occupancy.

Per tick (`EnvironmentSystem.tick`, driven by the same fluid
day/night light the agents experience):

- Temperature = biome base + diurnal swing with light + seasonal
  swing (cave amplitude ~0, desert 9 °C diurnal).
- Light = ambient × biome light factor (cave stays dark at noon).
- Humidity/water coverage breathe around base with season.
- Resources regenerate toward biome equilibrium (season- and
  crowding-modulated); feeding/drinking depletes them. Floors
  (food ≥ 0.12, water ≥ 0.10) mean a compartment is never a death
  trap — organisms can always leave and always find something.

## 4. Comfort, roaming, behaviour

Comfort (0..1) is a weighted score over temperature (0.26), water
proximity/depth (0.22), humidity (0.14), biome rank (0.12),
vegetation (0.08), light (0.08), altitude (0.05), salinity (0.05).
Each dimension is monotonic in distance from preferred. Crowding
above 70% of soft capacity erodes comfort by up to 25%.

Roaming: each awake tick (threat flight and mate-seeking take
precedence; rest is respected unless comfort < 0.5), the organism
scores compartments reachable within 4 hops by comfort +
need-weighted resources (food when hungry, water when thirsty,
shelter when fatigued) − travel cost, and moves toward the best
only if it beats staying by a hysteresis margin (curiosity lowers
it slightly). Same speed budget as the legacy random walk — only
direction is purposeful. Settled organisms (comfort ≥ 0.65) range
locally (home-range fidelity) instead of random-walking out of
their niche.

Behaviour utility tilt (instincts unscaled): discomfort boosts
explore/investigate preference (×1.0–1.33), comfort supports
rest/social/play (×0.9–1.15).

## 5. Physiology coupling (bounded contract)

- Experienced conditions are **buffered**: physiology sees
  temperature damped 55% toward the compartment value and clamped
  to [8, 32] °C, food availability `0.45 + 0.55·food`, water
  `0.4 + 0.6·water`. True microclimate is still reported and drives
  comfort/roaming. (Unbuffered extremes collapsed test populations
  before roaming could rescue them — buffering models microhabitat
  choice: shelter, shade, burrows.)
- Comfort factors: basal metabolic cost ×0.90–1.15, recovery rate
  ×0.85–1.20, water loss ×0.85–1.20. Comfort modulates at the
  margins; intake and sleep metabolic suppression remain dominant.
- Stress: −0.002/tick at comfort ≥ 0.7, +0.004/tick below 0.35.
- Survival instincts are never scaled; sleep behaviour is
  unchanged (asleep organisms neither roam nor interact).

Verified stability: mixed-species demo (28 organisms, 8 species,
480 ticks, personalities + day/night + environments) — 28/28 alive,
mean comfort 0.62 → 0.68, 39 migrations. With evolution on: 43
alive vs 41 environments-off. Living Forest automation-like config
480 ticks: 50 alive environments-on vs 58 off (dynamics change
materially — hence automation default off, §8).

## 6. Persistence

Additive schema, backward compatible both ways:

- `dynamics.environment` in the world state: compartment
  microclimate/resource state + stats (null when feature off; old
  readers ignore it).
- Per-agent `compartment_id` / `env_comfort` in agent dynamics
  (missing in pre-environment states → derived from position).
- Restore never breaks automation: missing/corrupt environment
  state starts fresh at biome base.
- Determinism: the environment system consumes no RNG of its own;
  roaming jitter draws from the model seed. Same seed + config →
  identical run.

## 7. Rendering contract (next phase)

`GET /api/v1/environments` returns biomes + compartments;
`GET /api/v1/environments/compartments/{id}` one compartment;
`GET /api/v1/environments/niche/{species}` the niche profile plus
compartment comfort ranking. When persistent state carries
environment dynamics, responses reflect live state
(`source: "persistent_automation"`, `world_tick`); otherwise the
biome-base layout, labelled `biome_base_default`. Occupancy always
reflects persisted agent positions when state exists.

Per-compartment `scene_spec` fields for miniaturized rendering:
`compartment_id`, `biome`, `bounds`, `palette {ground, water,
sky_tint}`, `fog {color, density}`, `props[]`, `canopy_density`,
`particles[]`, `terrain`, `water_coverage`, `water_depth_m`,
`vegetation_density`, `light_factor`, `temperature_c`, `humidity`.
Agent DTOs gain `compartment_id` + `env_comfort` when the feature
is on, so the frontend can place organisms in compartment scenes
and tint by comfort. Decimation-style miniaturization applies per
compartment: one small scene per biome, instanced/shared across
compartments of that biome, microclimate driving palette/fog/water
level — the backend state here is the single source of truth.

## 8. Automation decision

Default **off** in the persistent automation
(`POKEBIO_AUTOMATION_ENVIRONMENTS=0`). The infrastructure is
verified stable in isolation, but environments materially change
population dynamics (roaming redistributes mates/resources), and
the living world (tick 288+, emergent traits promoting) should not
have its dynamics changed silently. Recommendation: flip to `1`
deliberately, ideally alongside the compartment rendering phase so
the change is visible as it happens; state then persists via
`dynamics.environment` from the first run, and flipping back to
`0` resumes prior dynamics (compartment state simply stops
advancing; nothing is deleted).

## 9. Honest limits

- Niche values are derived model parameters, not measurements;
  `rare`-habitat and derived-only profiles are lower confidence.
- Sorting is partial by design: needs (food/water/shelter),
  crowding and hysteresis compete with niche comfort, so organisms
  distribute across good-enough habitat rather than stacking into
  one optimal compartment.
- Compartments are grid cells with adjacency roaming, not
  continuous terrain navigation; within-compartment movement is
  still the legacy walk (home-range damped).
- Seasonal cycle is a sinusoidal hook (`season_ticks`,
  `season_phase` options), not yet aligned to real calendar dates
  in automation.
- No frontend rendering yet — §7 is the contract for that phase.
