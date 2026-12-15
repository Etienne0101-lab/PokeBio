# P3DES — PokeBio Autonomous 3D Engineering Studio

Async engineering department, separate from the live simulation.
DeepSeek directs; deterministic tools diagnose; Blender plans/executes
candidate operations; validation gates; Stephen approves. Candidate
assets only — nothing auto-applies, auto-deploys, or auto-pushes.
Models/textures remain URL-only (licence); Blender work happens on
candidate working copies, never bundled or redistributed.

## Architecture

- `backend/app/ai_3d_studio/deepseek_client.py` — provider-agnostic
  DeepSeek-compatible client. Key from `POKEBIO_API` env (Modal secret
  `pokebio-backend-secrets`), referenced by name only, never printed
  or returned. Models configurable (`POKEBIO_API_MODEL`,
  `POKEBIO_API_MODEL_COMPLEX`); tool-calling schemas for engineering
  operations. Unconfigured -> labelled deterministic local diagnosis.
- `agents.py` — 8 specialist roles (Chief Architect, Modeling,
  Rigging, Animation, Materials, Motion Physics, Optimization, QA)
  orchestrated by the Chief; each defect kind assigned to exactly one
  specialist deterministically.
- `diagnostics.py` — defect detection + PQI from the 151-model audit
  registry (`backend/data/model-audit.json`, data-only copy) and
  motion telemetry when present.
- `engineering_memory.py` — per-species technical record + persisted
  history on the Volume (`ai_3d_studio/engineering_memory.json`,
  capped 50 events/species).
- `blender_worker.py` — 34-operation registry (geometry, rigging,
  animation, materials, optimization, QA). Honest availability: no
  Blender binary in the current Modal image, so operations produce
  dry-run plans (exact bpy sketch + steps); `run_operation` executes
  background Blender on a candidate path when a binary exists.
- `studio.py` — Chief orchestrator + C3DRO refinement engine:
  inspect -> diagnose -> plan -> RSI-governance candidate envelope ->
  Stephen decision -> remeasure.
- API (`backend/app/routers/ai_3d_studio.py`): `GET /api/v1/studio/
  status|agents|pqi|species/{id}`, `POST /api/v1/studio/diagnose|plan`
  (bounded instruction, 6/min rate limit).
- Frontend: AI 3D Workshop at `/workshop` — viewer, PQI dashboard,
  engineering record/defects/memory, instruction box, diagnose/plan,
  agent roster, worst-PQI selector.

## PQI (PokeBio 3D Engineering Quality Index)

Weights: geometry 15, anatomical 15, skeleton 15, skinning 15,
animation 15, facial 10, materials 5, performance 5, UPAAS 5.
Evidence-based proxies from audit + telemetry; skinning (mapped-bone
ratio) and materials (runtime HD baseline) dimensions are labelled
proxies, not per-vertex/texture measurement. Mean PQI at build:
69.6; benchmark five 83-87; worst are static multi-body species
(magneton/exeggcute/weezing ~26.7).

## Division of responsibility

OSIA: personality/emotions/relationships. Behavior engine: intended
behavior. UPAAS: behavior -> anatomical movement (local,
deterministic). C3DRO: continuous quality improvement. Blender:
candidate asset production. DeepSeek: engineering direction,
diagnosis, planning — never live bone positions.

## Status / phases

Done: DeepSeek client + agent orchestration, automated geometry/rig
inspection from audit, AI-directed repair planning, visual-QA
integration via existing harness, Workshop UI, UPAAS/OSIA division,
benchmark-five records, Pokedex-wide PQI/defect registry.
Partial: Blender execution (dry-run until a Blender worker image is
deployed — next phase), visual perception loop (renders exist via
visual QA; DeepSeek image input not wired), animation generation
(plans + procedural runtime; authored clip generation awaits Blender
worker), automated refinement scheduler (weekly RSI cron covers
digest; studio tasks are on-demand), revision manager (candidate
envelopes + engineering memory; no candidate asset store yet).
Governance unchanged: Stephen approval for every production change,
deploy, and push.
