# P3DES — PokeBio Autonomous 3D Engineering Studio

Async engineering department, separate from the live simulation.
DeepSeek directs; deterministic tools diagnose; Blender plans/executes
candidate operations; validation gates; Stephen approves. Candidate
assets only — nothing auto-applies, auto-deploys, or auto-pushes.
Models/textures remain URL-only (licence); Blender work happens on
candidate working copies, never bundled or redistributed.

## Architecture

- `backend/app/ai_3d_studio/deepseek_client.py` — provider-agnostic
  DeepSeek-compatible client. Key from env (Modal secret
  `pokebio-backend-secrets`), referenced by name only, never printed
  or returned. Preferred env name `pokebio6ai_api` (matching the
  GitHub project secret name), then `POKEBIO_API` /
  `DEEPSEEK_API_KEY`; status reports which name is configured.
  GitHub Actions secrets are write-only and do not reach Modal:
  Stephen must add the same value to the Modal secret
  `pokebio-backend-secrets` under the name `pokebio6ai_api` for
  runtime use — the GitHub secret alone does not activate the
  backend. Models configurable (`POKEBIO_API_MODEL`,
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
  animation, materials, optimization, QA) plus remote-worker
  status probe (cached), candidate registry reads from the shared
  Volume, and bounded dispatch. Plan-only operations still produce
  dry-run plans; 7 operations execute for real in the worker app.
- `studio.py` — Chief orchestrator + C3DRO refinement engine:
  inspect -> diagnose -> plan -> RSI-governance candidate envelope ->
  Stephen decision -> remeasure.
- API (`backend/app/routers/ai_3d_studio.py`): `GET /api/v1/studio/
  status|agents|pqi|species/{id}|candidates|candidates/{job_id}`,
  `POST /api/v1/studio/diagnose|plan|candidate-job` (bounded,
  6/min rate limit; candidate-job dispatches to the Blender worker).
- Blender worker app (`backend/modal_blender_worker_app.py`,
  `pokebio-blender-worker`): separate CPU-only Modal app, Blender
  4.3.2 headless (apt + python3-numpy for the glTF exporter).
  Job function 2 CPU / 4 GiB / 600s timeout / scaledown 60s /
  max 1 container; API function 0.5 CPU / 1 GiB / scaledown 60s.
  Executable operations (`backend/blender_worker/blender_ops.py`):
  inspect_mesh, analyze_topology, analyze_normals, generate_lod,
  validate_deformation, render_model_turntable (Cycles CPU,
  4 samples, 320px), validate_gltf_export. Input is a procedural
  proxy generated in Blender or a transient https GLB fetch from
  the model CDN allowlist (`cdn.jsdelivr.net`, 25 MB cap, source
  deleted after the job, never stored/bundled). Outputs are
  candidate artefacts on the shared Volume
  (`ai_3d_studio/candidates/<job_id>/`: candidate.glb, LOD GLBs,
  render.png, result.json, metadata.json) requiring Stephen's
  approval for production use. Candidate visibility in the backend
  can lag ~1-2 min (Volume reload throttle). Proof job
  `cand-20261215231245-ae84b5b1` (procedural proxy, all 7 ops,
  7.3s): watertight topology, consistent normals, LOD1 394 tris /
  LOD2 192 tris, deformation tested (111/162 verts moved), render
  + candidate GLB exported.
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
Partial: Blender execution for 7 of 34 operations (rest plan-only);
visual perception loop (renders exist via visual QA + worker
turntable; DeepSeek image input not wired); animation generation
(plans + procedural runtime; authored clip generation not yet a
worker operation); automated refinement scheduler (weekly RSI cron
covers digest; studio tasks are on-demand); revision manager
(candidate store + registry exist; approval/promotion UI pending).
Worker HTTP surface is unauthenticated like the rest of the API —
bounded job spec, CDN allowlist, rate limit on backend dispatch;
worst case is bounded CPU spend on candidate artefacts.
Governance unchanged: Stephen approval for every production change,
deploy, and push.
