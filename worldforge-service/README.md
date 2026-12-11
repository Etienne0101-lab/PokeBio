# WorldForge Service — HunyuanWorld-1.0 generation worker

Separate GPU service for POKÉBIO WorldForge. It is **not** part of the main
backend: the main app stays deployable without a GPU, and this service is
only needed when a user asks for an AI-generated world.

## Two-stage pipeline (upstream structure preserved)

1. **Panorama generation** — `hunyuanworld/pipeline.py:generate_panorama`
   (upstream `demo_panogen.py`): text/image prompt → panoramic representation.
2. **3D scene generation** — `hunyuanworld/pipeline.py:generate_scene`
   (upstream `demo_scenegen.py`): panorama → hierarchical 3D reconstruction,
   semantic decomposition, exported scene assets (PLY layers → GLB).

The upstream HunyuanWorld-1.0 demo modules (`demo_panogen.py`,
`demo_scenegen.py` and their model code) are **not vendored here**. At
deploy time the upstream repo is checked out — into
`/app/hunyuanworld-upstream` at Docker build time, or into
`HUNYUANWORLD_UPSTREAM_DIR` for Modal — and
`hunyuanworld/upstream_adapter.py` drives the **real demo CLIs as
subprocesses** (cwd = the upstream checkout, so its relative paths like
`./ZIM/...` resolve). There are no `hunyuanworld.panogen.run_panogen` /
`hunyuanworld.scenegen.run_scenegen` functions upstream; the importable
package is `hy3dworld`. The adapter raises a clear error if the GPU stack
or the upstream checkout is absent.

## Hosting options

| Option | Entry point | Notes |
|---|---|---|
| **Modal (recommended — free)** | `workers/modal_app.py` — `modal deploy` | $30/mo free credit; A10G default (FP8 auto-enabled), A100-40GB via `WORLDFORGE_MODAL_GPU`. See `docs/MODAL_DEPLOYMENT.md`. |
| RunPod Serverless (paid) | `workers/runpod_handler.py` — `runpod.serverless.start` | No free tier; S3_BUCKET required. See `docs/RUNPOD_DEPLOYMENT.md`. |
| Hugging Face Space (paid GPU) | `workers/hf_space_app.py` — FastAPI + Gradio on `$PORT` | Needs PRO + paid GPU tier; ZeroGPU cannot run it. |

One Docker image serves RunPod and HF Spaces via
`entrypoint.py` (`WORLDFORGE_RUNTIME=runpod|space|smoke`). All three
workers speak the same job protocol — `POST /generate`,
`GET /jobs/{id}`, `GET /worlds/{id}`, `GET /worlds/{id}/assets/...`
(see `workers/job_api.py`) — except RunPod, which speaks its native
Serverless REST API (`/run`, `/status/{id}`). See
`docs/WORLDFORGE_HOSTING.md` for the full comparison and the honest
feasibility verdict on "free + realtime" (generation takes minutes, not
seconds — the architecture is async job → poll → load completed assets).

## Configuration

| Variable | Meaning |
|---|---|
| `HUNYUANWORLD_MODEL_ID` | Model id, default `tencent/HunyuanWorld-1` |
| `HUNYUANWORLD_CACHE_DIR` | Weight cache dir (downloaded once on init, ~60–70 GB) |
| `HUNYUANWORLD_UPSTREAM_DIR` | Upstream HunyuanWorld-1.0 checkout (cloned at image build / deploy time) |
| `WORLDFORGE_JOBS_DIR` | Job store dir (filesystem JSON, one file per job) |
| `WORLDFORGE_WORKER_TOKEN` | Optional shared Bearer token enforced on the worker endpoints |
| `WORLDFORGE_WORKER_PUBLIC_URL` | Public base URL for asset links (leave empty to use relative URLs) |
| `WORLDFORGE_MODAL_GPU` | Modal GPU class, default `A10G` (`A100-40GB` for full bf16) |
| `WORLDFORGE_RUNTIME` | Docker image runtime: `runpod` (default) \| `space` \| `smoke` |
| `WORLDFORGE_DEVICE` | `cuda` (default) |
| `S3_BUCKET` / `S3_ENDPOINT_URL` | Object storage for generated assets (**required for RunPod**) |
| `HF_TOKEN` | Hugging Face read token — **required** for the gated FLUX.1-dev / FLUX.1-Fill-dev weights |

Backend-side vars (poll timeout/interval, endpoint URLs) live in the
repo-root `.env.example` — see `docs/WORLDFORGE_HOSTING.md`.

## Licensing

HunyuanWorld-1.0 is under the **Tencent HunyuanWorld-1.0 Community
License**, not MIT/Apache. See `docs/WORLDFORGE_LICENSE.md`: EU/UK/South
Korea exclusion, commercial licensing above 1M MAU, hosted-service provider
identification, no Tencent endorsement, outputs not usable to improve
unrelated AI models. WorldForge isolates the model behind the provider
interface so another engine can substitute.

## Local demo without a GPU

Use the backend's `local` provider (seeded procedural Living Forest) —
no weights, no GPU, no service needed. This service is only for real
HunyuanWorld generation.
