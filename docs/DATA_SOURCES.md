# POKÉBIO v1.0 — Data Sources, Licences & Attribution

POKÉBIO is source-aware: every imported or generated characteristic retains
its source, retrieval date, licence, and confidence. **No Pokémon artwork is
redistributed in this repo** — sprites are referenced by PokéAPI URL only.

## Pokémon (canonical fictional data)

| Source | Licence / terms |
|---|---|
| [PokéAPI](https://pokeapi.co/) — API, [GitHub](https://github.com/PokeAPI/pokeapi), [data](https://github.com/PokeAPI/api-data), [sprites](https://github.com/PokeAPI/sprites) | PokéAPI software is BSD-3-Clause. Pokémon characters, names and artwork are the IP of their respective owners; the BSD licence does not grant ownership of them. Cache locally; do not redistribute artwork. |

## Biodiversity & species

| Source | Use | Licence / terms |
|---|---|---|
| [GBIF](https://www.gbif.org/) ([API](https://techdocs.gbif.org/en/openapi/)) | Occurrence + habitat modelling | Downloads require attribution/citation (DOI retained with imported datasets). |
| [iNaturalist](https://www.inaturalist.org/) ([API](https://www.inaturalist.org/api)) | Observations, habitat associations | Observation/media licences vary per record — retain the attached licence. |
| [Catalogue of Life](https://www.catalogueoflife.org/) | Taxonomy | See source terms. |
| [NCBI Taxonomy](https://www.ncbi.nlm.nih.gov/taxonomy) | Taxonomic normalisation | Public domain (US government) where applicable; see NCBI terms. |
| [Encyclopedia of Life](https://eol.org/) | Natural history reference | CC-licensed content varies per record. |
| [Animal Diversity Web](https://animaldiversity.org/) | Comparative organism profiles | Educational use; see ADW terms. |

## Trait datasets (Open Traits Network)

| Dataset | Use |
|---|---|
| [AVONET](https://opentraits.org/datasets/avonet) | Bird morphology/ecology (Pidgeotto) |
| [AmphiBIO](https://opentraits.org/datasets/amphi-bio.html) | Amphibian traits |
| [TRY](https://www.try-db.org/) | Plant functional traits (Bulbasaur, Oddish) — registration/data request may be required |
| [PanTHERIA](https://opentraits.org/) | Mammalian life-history traits (Pikachu) |
| [EltonTraits](https://opentraits.org/) | Diet/trophic traits (Gyarados, Pidgeotto) |

Access to particular datasets may require registration; do not assume identical
redistribution permissions across records.

## Behaviour & movement

| Source | Use | Licence / terms |
|---|---|---|
| [Animal Culture Database (ACDB)](https://datadiversitylab.github.io/ACDB/) ([GitHub](https://github.com/datadiversitylab/ACDB)) | Socially learned behaviour | See repository licence. |
| [Movebank](https://www.movebank.org/) ([API docs](https://github.com/movebank/movebank-api-doc)) | Movement, home range, migration | Studies have individual data-owner permissions; access ≠ redistribution rights. |

## Scientific literature

| Source | Use |
|---|---|
| [OpenAlex](https://openalex.org/) ([API](https://help.openalex.org/api/)) | Publication discovery |
| [Europe PMC](https://europepmc.org/) ([REST API](https://dev.europepmc.org/RestfulWebService)) | Open-access full text |
| [PubMed](https://pubmed.ncbi.nlm.nih.gov/) | Biomedical/biological literature |
| [BioNumbers](https://bionumbers.hms.harvard.edu/) | Quantitative physiology measurements |

Retain DOI, authorship, source URL and licence for every extracted claim.
Do not ingest entire copyrighted articles indiscriminately.

## AI models & frameworks

| Resource | Notes |
|---|---|
| [Ollama](https://ollama.com/) / [llama.cpp](https://github.com/ggml-org/llama.cpp) | Local inference adapters |
| [Qwen](https://github.com/QwenLM/Qwen3) / [Llama](https://github.com/meta-llama) | Open-weight model candidates — check each checkpoint's licence; open weights ≠ unrestricted commercial use |
| [Mesa](https://mesa.readthedocs.io/) | Agent-based simulation (Apache-2.0) |
| [Three.js](https://threejs.org/) / React Three Fiber | 3D visualisation |
| [FastAPI](https://fastapi.tiangolo.com/), [PostgreSQL](https://www.postgresql.org/), [pgvector](https://github.com/pgvector/pgvector) | Backend / data stack |

## Standards

Darwin Core (biodiversity interchange), JSON-LD (portable relationship
records), OpenAPI (API spec), glTF (3D asset interchange).
