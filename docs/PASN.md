# PASN — PokeBio Adoption & Sanctuary Network

Viability: **viable as an additive governed layer** over the existing
architecture. Population simulation supplies ecological pressure;
Evolution/genetics supply lineage; PPIL supplies personality; OSIA/LWEE
supply mutual social evaluation; HLEE/WorldForge supply habitat context;
UORIE/UCAS supply physical expression. PASN maintains no competing
physiology and never writes authoritative persistent-world state.

## Principles

- **Conservation, not collection.** Eligibility comes from assessed
  population pressure, resource scarcity, habitat stress, displacement,
  orphaning, unsuitable environment, or a conservation program.
- **No forced extraction.** Minimum-viable wild-population safeguard,
  social-essential protection, genetic-diversity proxy, habitat
  suitability + sanctuary capacity, and return-to-conservation.
- **Adoption is mutual.** The organism evaluates sociability, curiosity,
  empathy, independence, stress, sleep, habitat fit, and prior
  interaction; outcomes are accept / approach cautiously / require more
  interaction / decline.
- **Identity never duplicates.** One globally unique organism id across
  wild world, sanctuary, downloaded package, and sync. Re-adopting or
  re-hatching the same identity is refused.
- **Models URL-only.** Downloaded habitats reference artwork/model URLs;
  no Pokémon assets are bundled or redistributed. IP remains with
  Nintendo/Creatures/GAME FREAK.

## Milestones implemented

| Milestone | Implementation |
|---|---|
| 1.0 Assessment | Live-population conservation assessment: population vs 500/species soft-cap reference, pressure, habitat stress, food proxy, diversity proxy, intervention recommendation, safeguards, eligible candidates with reasons |
| 1.1 Adoption center | `/adoption` center, individual candidates with PPIL traits, spend-time interaction, mutual adoption request, habitat suitability/capacity |
| 1.2 Egg incubation | Persistent egg records, species requirements by growth rate (illustrative PokeBio values), step sources: exploration / companion / environment match / incubator quality / activity, developmental stages + observable signs |
| 1.3 Lifecycle | Hatch into a new individual (lineage, traits, newborn), lifecycle advancement newborn→juvenile→adolescent→adult |
| 2.0 Standalone sanctuary | Downloadable self-contained HTML habitat (snapshot embedded, checksum, resident identity/traits/lifecycle, artwork + model URL) |
| 2.1 Autonomous local habitat | Local explore/feed/play/rest state loop with energy/hunger/steps in the downloaded package |
| 2.2 Offline persistence + sync | localStorage save + event log in package; server sync merges client events, dedupes, server identity/roster wins on conflict |
| 3.0 Multi-organism sanctuary | Capacity-bounded residents (adoptions + hatched), shared biome/resources |
| 3.1 Conservation network | Network summary: sanctuaries by biome, active adoptions, eggs, species needing intervention, candidates available |

## API

`/api/v1/pasn/status|assessment|network|player/{id}|sanctuary|suitability|adopt|return/{id}|eggs|eggs/{id}/incubate|eggs/{id}/hatch|lifecycle/{id}|sanctuary/{id}/package|sanctuary/{id}/download|sanctuary/sync`
(aliases `/api/v1/adoption/status|assessment|adopt`). Frontend: `/adoption`.

## Honest partials

- Assessment carrying reference is the 500/species soft cap, not a
  per-compartment ecological carrying-capacity model; food/diversity are
  labelled proxies.
- Adoption does not remove the individual from the authoritative wild
  population (that write belongs to the simulation); PASN records the
  relocation and excludes adopted ids from future candidates.
- Standalone package is a self-contained HTML habitat with artwork and
  model URL reference, not a native Windows/macOS/Android/VR build, and
  its local loop is a bounded state model, not the full simulation
  runtime. Sync is event-merge, not real-time multiplayer.
- Egg requirements are illustrative PokeBio values by growth rate, not
  official game values; real-world activity input is accepted as steps
  (no GPS/health-platform verification).
- Cross-player coordination is a network summary, not matchmaking.
