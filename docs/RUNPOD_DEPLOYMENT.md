# RunPod Serverless Deployment — WorldForge (HunyuanWorld-1.0)

Recommended hosted backend for real HunyuanWorld generation. The GPU
worker scales to zero when idle, so no GPU machine runs continuously.

## 1. Build and push the worker image

```bash
cd PokeBio
docker build -t <registry>/pokebio-worldforge:1.0 -f worldforge-service/Dockerfile .
docker push <registry>/pokebio-worldforge:1.0
```

The image is Python 3.10 + PyTorch 2.5.0+cu124 (upstream spec) with the
POKÉBIO wrapper and the RunPod handler. The upstream HunyuanWorld-1.0 demo
modules (`demo_panogen.py` / `demo_scenegen.py` and model code) are mounted
into `hunyuanworld/` at deploy time — they are not vendored in this repo.

## 2. Create the RunPod Serverless endpoint

1. RunPod console → Serverless → New Endpoint → from the image above.
2. GPU: A10G (minimum viable) or A100 / L40S for faster scene generation.
3. Environment variables:

| Variable | Value |
|---|---|
| `HUNYUANWORLD_MODEL_ID` | `tencent/HunyuanWorld-1` |
| `HUNYUANWORLD_CACHE_DIR` | `/cache/hunyuanworld` (attach a network volume) |
| `S3_BUCKET` | Object-storage bucket for generated assets |
| `S3_ENDPOINT_URL` | S3-compatible endpoint (omit for AWS S3) |
| `HF_TOKEN` | Hugging Face token, if the weights are gated |

4. Workers: min 0, max 2–3 (each generation is minutes-long; scale with demand).
5. Note the endpoint URL and API key.

Weights download once on first worker init into the cache volume; later
cold starts reuse them.

## 3. Connect POKÉBIO

In the backend environment:

```env
WORLDFORGE_PROVIDER=runpod
RUNPOD_ENDPOINT_URL=https://api.runpod.ai/v2/<endpoint-id>
RUNPOD_API_KEY=<your RunPod API key>
```

POKÉBIO calls `POST /worldforge/generate` → the RunPod provider posts the
prompt to the worker → panorama (Stage 1) → scene (Stage 2) → assets are
stored in object storage → POKÉBIO retrieves metadata + asset locations
and interprets the world with its own rules. The browser loads the
completed environment independently of the GPU service.

## 4. Asset storage

Generated assets must survive worker shutdown: panorama images, meshes,
textures, environmental metadata, collision geometry, navigation data and
world configuration all go to the configured object-storage bucket under
`worldforge/worlds/<world-id>/`. The browser fetches them from there (or
through the backend's `/worldforge/worlds/{id}/assets` manifest).

## 5. Alternatives

| Platform | How | Assessment |
|---|---|---|
| Modal | `modal deploy worldforge-service/workers/modal_app.py` | Cleanest Python-native developer experience |
| Hugging Face Spaces | Deploy `workers/hf_space_app.py` as a GPU Space | Excellent prototype; check GPU availability, runtime limits, storage persistence |
| Hugging Face Inference Endpoints | Custom deployment packaging the full pipeline | Good managed option if the deployment supports the custom pipeline |
| Dedicated GPU VM | Run the Docker image on a cloud GPU VM | Most infrastructure management |

None of these provides a ready-made HunyuanWorld API — in every case you
deploy the actual inference pipeline yourself. The provider interface
means switching between them needs no frontend or simulation changes.

## 6. Cost notes

- Serverless bills per second of GPU while a job runs; idle costs ~0.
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
