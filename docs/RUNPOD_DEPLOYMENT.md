# RunPod Serverless Deployment — WorldForge (HunyuanWorld-1.0)

Paid fallback hosted backend for real HunyuanWorld generation (no free
tier — see docs/WORLDFORGE_HOSTING.md; Modal is the recommended free
path). The GPU worker scales to zero when idle, so no GPU machine runs
continuously.

## 1. Build and push the worker image

```bash
cd PokeBio
docker build -t <registry>/pokebio-worldforge:1.0 -f worldforge-service/Dockerfile .
docker push <registry>/pokebio-worldforge:1.0
```

The image is Python 3.10 + PyTorch 2.5.0+cu124 (upstream spec) with the
POKÉBIO worker code. The upstream HunyuanWorld-1.0 checkout is cloned
into `/app/hunyuanworld-upstream` **at build time** — it is not vendored
in this repo. The image is ~15–20 GB; the first build takes 30–60 min.
The container's runtime is selected with `WORLDFORGE_RUNTIME`
(`runpod` is the default — see `worldforge-service/entrypoint.py`).

## 2. Create the RunPod Serverless endpoint

1. RunPod console → Serverless → New Endpoint → from the image above.
2. GPU: A10G (minimum viable, FP8 lite path auto-enabled) or A100 / L40S
   for faster scene generation.
3. Environment variables:

| Variable | Value |
|---|---|
| `HUNYUANWORLD_MODEL_ID` | `tencent/HunyuanWorld-1` |
| `HUNYUANWORLD_CACHE_DIR` | `/cache/hunyuanworld` (attach a network volume) |
| `S3_BUCKET` | **Required** — object-storage bucket for generated assets (workers are ephemeral; the backend cannot fetch files from them) |
| `S3_ENDPOINT_URL` | S3-compatible endpoint (omit for AWS S3) |
| `HF_TOKEN` | Hugging Face read token — **required** for the gated FLUX.1-dev / FLUX.1-Fill-dev weights (accept the licence on each model page first) |

4. Workers: min 0, max 2–3 (each generation is minutes-long; scale with demand).
5. Note the endpoint ID and API key.

Weights download once on first worker init into the cache volume; later
cold starts reuse them.

## 3. Connect POKÉBIO

In the backend environment:

```env
WORLDFORGE_PROVIDER=runpod
RUNPOD_ENDPOINT_URL=https://api.runpod.ai/v2/<endpoint-id>
RUNPOD_API_KEY=<your RunPod API key>
```

The RunPod provider speaks **RunPod's native Serverless REST API**
(`POST {endpoint}/run`, `GET {endpoint}/status/{id}`) — not the generic
worker job protocol the Modal/HF workers use. Each job runs one stage
(`panorama` | `scene` | `full`, chosen by the provider) and returns its
payload in the completed job's `output`; assets are uploaded to S3 by the
handler (`worldforge/worlds/<world-id>/...`).

`POST /worldforge/generate` awaits the whole generation before returning
(minutes). The backend polls the RunPod job until it completes or
`WORLDFORGE_JOB_TIMEOUT_S` (default 1800 s) expires. POKÉBIO calls the
provider → panorama (Stage 1) → scene (Stage 2) → assets are stored in
object storage → POKÉBIO retrieves metadata + asset locations and
interprets the world with its own rules. The browser loads the completed
environment independently of the GPU service.

Note: RunPod has no `GET /worlds` endpoint, so `retrieve_world` raises a
clear `KeyError` for this provider — the world payload only exists in the
completed `/status/{job_id}` response. Use `generate()` (which returns
the World) or fetch the job status directly.

## 4. Asset storage

Generated assets must survive worker shutdown: panorama images, meshes,
textures, environmental metadata, collision geometry, navigation data and
world configuration all go to the configured object-storage bucket under
`worldforge/worlds/<world-id>/`. The browser fetches them from there (or
through the backend's `/worldforge/worlds/{id}/assets` manifest).

## 5. Alternatives

| Platform | How | Assessment |
|---|---|---|
| Modal | `modal deploy worldforge-service/workers/modal_app.py` | **Recommended free path** — $30/mo free credit, A10G + FP8; see docs/MODAL_DEPLOYMENT.md |
| Hugging Face Spaces | Deploy `workers/hf_space_app.py` as a Docker GPU Space (`WORLDFORGE_RUNTIME=space`) | Needs PRO ($9/mo) + a paid GPU tier; disk is ephemeral (weights re-download on restart). ZeroGPU cannot run it (5 min/day visitor quota, 60 s default call). |

None of these provides a ready-made HunyuanWorld API — in every case you
deploy the actual inference pipeline yourself. The provider interface
means switching between them needs no frontend or simulation changes.
See docs/WORLDFORGE_HOSTING.md for the full comparison.

## 6. Cost notes

- **No free tier** — RunPod Serverless is prepaid with a card on file;
  there is no free credit. Serverless bills per second of GPU while a
  job runs; idle costs ~0. Current serverless pricing (Nov 2026):
  24 GB class (L4/A10G) ~$0.75/hr, A100 80GB ~$2.99/hr,
  H100 80GB ~$5.89/hr — a 5-minute A10G-class world is roughly $0.06–$0.15
  of GPU time, plus cold-start weight loading on the first run.
- A10G is the cheapest workable GPU for the pipeline; expect minutes per
  world, not seconds. Cache weights on a network volume to avoid paying
  for re-downloads on every cold start.
- Keep the main POKÉBIO app deployable without this service: if the
  endpoint is down, the `local` provider (Living Forest) still works.

## 7. Licensing reminder

HunyuanWorld-1.0 is under the Tencent HunyuanWorld-1.0 Community License
(see `docs/WORLDFORGE_LICENSE.md`): EU/UK/South Korea exclusion, commercial
licensing above 1M MAU, hosted services must identify their actual provider
and state Tencent does not endorse or sponsor the service, outputs must not
be used to improve unrelated AI models. Build compliance into the hosted
service; routing through a third party does not remove the restrictions.
