# WorldForge Service — HunyuanWorld-1.0 generation worker

Separate GPU service for POKÉBIO WorldForge. It is **not** part of the main
backend: the main app stays deployable without a GPU, and this service is
only needed when a user asks for an AI-generated world.

## Two-stage pipeline (upstream structure preserved)

1. **Panorama generation** — `hunyuanworld/pipeline.py:generate_panorama`
   (upstream `demo_panogen.py`): text/image prompt → panoramic representation.
2. **3D scene generation** — `hunyuanworld/pipeline.py:generate_scene`
   (upstream `demo_scenegen.py`): panorama → hierarchical 3D reconstruction,
   semantic decomposition, exported scene assets.

The upstream HunyuanWorld-1.0 demo modules (`demo_panogen.py`,
`demo_scenegen.py` and their model code) are **not vendored here**: at deploy
time, check out Tencent/HunyuanWorld-1.0 into `hunyuanworld/` (or mount it)
so `hunyuanworld.panogen` / `hunyuanworld.scenegen` resolve. The wrapper
raises a clear error if the GPU stack or the upstream modules are absent.

## Hosting options

| Option | Entry point |
|---|---|
| RunPod Serverless (recommended) | `workers/runpod_handler.py` — `runpod.serverless.start` |
| Modal | `workers/modal_app.py` — `modal deploy` |
| Hugging Face Space | `workers/hf_space_app.py` — Gradio app |

See `docs/RUNPOD_DEPLOYMENT.md` for the full RunPod spec.

## Configuration

| Variable | Meaning |
|---|---|
| `HUNYUANWORLD_MODEL_ID` | Model id, default `tencent/HunyuanWorld-1` |
| `HUNYUANWORLD_CACHE_DIR` | Weight cache dir (downloaded once on init) |
| `WORLDFORGE_DEVICE` | `cuda` (default) |
| `S3_BUCKET` / `S3_ENDPOINT_URL` | Object storage for generated assets |
| `HF_TOKEN` | Hugging Face token if the weights are gated |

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
