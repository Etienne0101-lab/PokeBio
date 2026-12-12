# WorldForge Hosting — Free-Tier GPU Options for HunyuanWorld-1.0

**Verdict first: "free + realtime HD in-browser dynamic generation" is not
achievable with HunyuanWorld-1.0 on any free tier.** Generation is a
minutes-long batch pipeline (diffusion panorama → depth/segmentation →
mesh reconstruction), not realtime rendering. What *is* achievable — and
what this repo now implements — is **async generation**: the user asks for
a world, a GPU job runs for minutes, and the browser loads the completed
GLB + panorama when it is ready. This document explains the numbers, the
cheapest actually-free path, and what Stephen must do himself.

## 1. What HunyuanWorld-1.0 actually needs

Verified against the upstream repo (`Tencent-Hunyuan/HunyuanWorld-1.0`):

| Requirement | Value |
|---|---|
| Python / PyTorch | 3.10 / 2.5.0+cu124 |
| Weights | ~60–70 GB total: FLUX.1-dev (~23.8 GB) + FLUX.1-Fill-dev, 3× 478 MB LoRAs, 120 MB sky LoRA, Real-ESRGAN, ZIM vit_l, Grounding-DINO-tiny, MoGe vitl |
| VRAM, full pipeline | ~32 GB (A100-40GB class) |
| VRAM, FP8 "lite" path | <17 GB (RTX 4090 / A10G 24 GB class) |
| Panorama stage | ~25 s on an A100 (50 diffusion steps) |
| Scene stage | dominant cost; no vendor end-to-end figure — honest estimate **3–8 min on A100-class, longer on A10G** |
| Output | `panorama.png` (1920×960) + `mesh_layer{0,1,2}.ply` + foreground bbox JSONs — **no GLB**; POKÉBIO converts PLY → GLB with trimesh |

Two facts shape everything else:

1. **FLUX.1-dev and FLUX.1-Fill-dev are gated on Hugging Face** — you must
   accept the licence on each model page and use a read token. They are
   under the FLUX.1 [dev] Non-Commercial License (weights may not be used
   commercially).
2. **The pipeline is two stages** (panorama, then scene) and reports no
   per-step progress — progress is coarse (stage boundaries only).

## 2. Free-tier GPU hosting, as of December 2026

| Platform | Free tier | GPU you can get | Verdict for HunyuanWorld |
|---|---|---|---|
| **Modal** | **$30/month free compute credits, recurring**; $0/mo Starter; per-second billing; scale to zero; 10 GPU concurrency; 1 TiB/mo free egress | A10G 24 GB $1.10/hr, L4 $0.80/hr, A100-40GB ~$2.10/hr, A100-80GB ~$2.50/hr, H100 ~$3.95/hr | **Recommended.** A10G + FP8 fits in the free credit. ~$0.20–$0.50 per world inside the credit; roughly **60–150 worlds/month free** at A10G prices. |
| Hugging Face Spaces (ZeroGPU) | Free, but quota is **5 min/day for a signed-in free account** (2 min/day unauthenticated); default per-call GPU duration 60 s; **the quota belongs to the visitor, not the Space owner** | Half/full RTX Pro 6000 Blackwell (48/96 GB) via ZeroGPU | **Not a service path.** One multi-minute world eats a visitor's whole daily quota. Gradio-only, shared queue. |
| Hugging Face Spaces (paid GPU) | No free tier; **creating GPU Spaces requires PRO ($9/mo)** | T4 $0.40/hr, L4 $0.80/hr, A10G $1.00/hr, L40S $1.80/hr, A100 $2.50/hr | Viable paid fallback; disk is ephemeral (weights re-download on restart). |
| RunPod Serverless | **No free tier** — prepaid account, card on file, no free credit | 24 GB class ~$0.75/hr, A100 80GB ~$2.99/hr, H100 ~$5.89/hr | Viable paid path, cheapest per-hour after Modal's credit runs out. Requires S3 for assets (workers are ephemeral). |
| Google Colab free | T4 16 GB, session limits, no persistent serving | 16 GB — below the FP8 path's needs | No. |
| Oracle Always Free | Ampere A1 ARM **CPU only** | No GPU | No. |
| Fly.io | Free allowance is small CPU VMs only | No free GPU | No. |
| Vast.ai | No free tier | — | No. |

## 3. The real architecture

```
Browser ──POST /worldforge/generate──▶ POKÉBIO backend
                                          │  (polls the worker; timeout
                                          │   WORLDFORGE_JOB_TIMEOUT_S, default 30 min)
                                          ▼
                                   Modal / RunPod / HF worker
                                          │  panorama (Stage 1) → scene (Stage 2)
                                          ▼
                                   GLB + panorama + semantic bboxes
                                          │
Browser ◀── loads completed assets ───────┘   (GLB/panorama URLs in the World)
```

`POST /worldforge/generate` currently awaits the whole generation before
returning (minutes). The worker protocol (`POST /generate`, `GET
/jobs/{id}`, `GET /worlds/{id}`, `GET /worlds/{id}/assets/...`) is fully
async-capable; making the backend endpoint return a job id immediately
and letting the frontend poll `GET /jobs/{id}` is a small follow-up.

## 4. What was built (Dec 11, 2026)

- `worldforge-service/hunyuanworld/upstream_adapter.py` — drives the **real
  upstream demo CLIs** (`demo_panogen.py` / `demo_scenegen.py`) as
  subprocesses (the importable package is `hy3dworld`; there are no
  `hunyuanworld.panogen.run_panogen` functions), downloads weights + ZIM
  checkpoints, converts PLY layers → GLB with trimesh.
- `worldforge-service/hunyuanworld/pipeline.py` — two-stage pipeline on
  the adapter.
- `worldforge-service/workers/job_api.py` — the shared worker job protocol
  (FastAPI + filesystem job store); **auto-enables FP8 when GPU VRAM < 32 GB**.
- `worldforge-service/workers/modal_app.py` — Modal app (A10G default,
  A100-40GB for full bf16 via `WORLDFORGE_MODAL_GPU`); weights download
  once into Modal Volume `hunyuanworld-cache`; secret `hunyuanworld-secrets`.
- `worldforge-service/workers/runpod_handler.py` — stage-aware RunPod
  handler; **S3_BUCKET required** (assets must outlive the worker).
- `worldforge-service/workers/hf_space_app.py` — FastAPI job protocol +
  Gradio demo on one port (`$PORT`, default 7860).
- `worldforge-service/entrypoint.py` — one Docker image, three runtimes
  (`WORLDFORGE_RUNTIME=runpod|space|smoke`).
- `worldforge-service/Dockerfile` + `requirements.txt` — pinned to the
  upstream conda env (torch 2.5.0+cu124, diffusers 0.34.0, …). Image is
  ~15–20 GB; first build takes 30–60 min.
- `backend/app/worldforge/generator.py` — `_RemoteProvider` speaks the real
  job protocol with a poll loop; `RunPodProvider` speaks RunPod's native
  REST (`/run`, `/status/{id}`); generated worlds come back as a World with
  the GLB/panorama URLs in `assets` and semantic objects in metadata.
- `docs/MODAL_DEPLOYMENT.md` — step-by-step Modal guide.
- `docs/RUNPOD_DEPLOYMENT.md` — corrected to the real handler (stage-aware,
  S3 required, RunPod REST API, current pricing).

Validated Dec 11, 2026 (no GPU in this sandbox): all new/edited files
`py_compile` clean; worker modules import cleanly; the job protocol was
exercised end-to-end against a fake runner (queued → ready, merged world
payload, 400/404 paths); the backend Modal and RunPod providers were
exercised end-to-end against fake local servers (generate → World with
absolute asset URLs, `retrieve_world`, job status, unconfigured-provider
error). **Backend test suite: 96/96 pass.** Docker was **not** validated —
`docker` is not available in this sandbox.

## 5. What remains before a first generated world loads in the browser

1. **Stephen deploys the Modal app** (checklist below) and sets the backend
   env vars.
2. **Frontend GLB display** — the current `WorldRenderer` renders from
   `heightfield` + `entities`, not from a GLB URL. Follow-up: add a GLB
   viewer route via three.js `GLTFLoader`, or a backend heightfield
   extraction from the generated mesh. Until then, `retrieve_world`
   returns a Living-Forest scaffold World with the remote GLB/panorama
   URLs in `assets` — the mesh is downloadable, not yet rendered.
3. **Asset hosting** — Modal/HF serve assets over HTTP from the worker
   (fine for a demo); for production, put a CDN or object storage in front.
4. **(Optional)** Make `POST /worldforge/generate` properly async so the
   frontend can poll `GET /jobs/{id}` instead of holding a minutes-long
   request open.

## 6. Stephen's action checklist (nothing here is done for him)

- [ ] **Modal account** — create at https://modal.com (free Starter plan,
      no card required for pay-as-you-go). Then `pip install modal` and
      `modal setup` (or `modal token new`) — see docs/MODAL_DEPLOYMENT.md.
- [ ] **Hugging Face account + FLUX licence** — accept the licence on
      `black-forest-labs/FLUX.1-dev` and `black-forest-labs/FLUX.1-Fill-dev`,
      create a **read** token, store it as the Modal Secret
      `hunyuanworld-secrets` (`HF_TOKEN`).
- [ ] **`modal deploy worldforge-service/workers/modal_app.py`** — copy the
      printed web URL into `MODAL_ENDPOINT_URL` and set
      `WORLDFORGE_PROVIDER=modal` in the backend env.
- [ ] (Optional, paid) RunPod account + funds + S3 bucket, if the Modal
      credit ever runs out — see docs/RUNPOD_DEPLOYMENT.md.

No accounts were created, no payment details entered, no paid tier signed
up for. Everything above is a step Stephen performs himself.

## 7. Licensing (hosted services)

HunyuanWorld-1.0 is under the Tencent HunyuanWorld-1.0 Community License
(see `docs/WORLDFORGE_LICENSE.md`): excluded in the EU/UK/South Korea;
commercial licensing above 1M MAU; hosted services must identify their
actual provider and state Tencent does not endorse or sponsor the service;
outputs must not be used to improve unrelated AI models. The FLUX.1-dev /
FLUX.1-Fill-dev weights are under the FLUX.1 [dev] Non-Commercial License
— no commercial use of those weights. The Modal app's Gradio demo carries
the no-endorsement statement; add the same to any public UI that serves
generated worlds.

## 8. Near-realtime alternatives (not evaluated)

Tencent has newer models claiming near-realtime generation —
HunyuanWorld-1.5 / WorldPlay ("real-time world creation and play") and
FlashWorld (3DGS world in 5–10 s on a single GPU) — but they are different
models with their own weights, VRAM, and licences, and none was evaluated
here. If realtime ever becomes a requirement, that is a separate evaluation.

## 9. Tandem mode: generated world + live simulation (Dec 12, 2026)

The worker API sends no CORS headers, so the browser (served from the
backend origin) could not fetch world metadata/assets directly
("TypeError: Failed to fetch"). The backend now proxies the worker
same-origin (`backend/app/routers/worldforge_proxy.py`):

    GET /api/v1/worldforge/generated/health
    GET /api/v1/worldforge/generated/worlds            (honest: worker has no list endpoint)
    GET /api/v1/worldforge/generated/worlds/{world_id}
    GET /api/v1/worldforge/generated/worlds/{world_id}/assets/{name}   (streaming, Range passthrough)
    GET /api/v1/worldforge/generated/jobs/{job_id}

The `generated` segment keeps these distinct from the backend's own
local worlds at `/api/v1/worldforge/worlds`. Upstream is env
`WORLDFORGE_ENDPOINT_URL`, else `MODAL_ENDPOINT_URL`, else the deployed
worker URL. Metadata asset paths are rewritten to proxy paths. The
proxy is read-only: simulation persistence, the trait ledger and the
automation heartbeat are untouched.

Frontend (`GlbWorldViewer`): default endpoint is the proxy (override
under Advanced), fields stack on phone, panorama/metadata load first,
the GLB loads only on explicit press. A decimated `scene-web.glb` is
preferred when present on the worker Volume (probed with a 1-byte
Range GET; upstream HEAD returns 405), falling back to the full
~310 MB `scene.glb` with a warning.

Tandem ("Live simulation in generated world", default on): the GLB is
scaled so its larger horizontal extent equals the simulation terrain
size in metres, centred on the origin, ground at y=0 — simulation
positions map 1:1. A 65x65 ground heightfield is sampled once from
the mesh geometry (stride-capped vertices, low-percentile height per
cell so organisms walk on ground rather than treetops, diffusion fill
+ smoothing) and handed to the same `AutonomousOrganisms` layer as
the Living Forest habitat, with resource zones carried over from the
simulation world, day/night sky/lighting, sleep states, nearest-24
full models and billboard fallback. Organism state comes from the
page's Live Simulation run; the simulation remains authoritative and
the viewer writes nothing back to persistence.

Limits: heightfield is an approximation (no overhangs/interiors;
generated-mesh obstacles are not segmented, so organisms can clip
props); until decimation lands on the Volume the scene download is
~310 MB; first render/orientation is a human visual check.
