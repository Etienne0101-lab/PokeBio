# Modal Deployment — WorldForge (HunyuanWorld-1.0)

**Recommended path.** Modal's Starter plan is $0/month with **$30/month
free compute credits, recurring** (verified on modal.com/pricing, Dec 11,
2026). No card is required for pay-as-you-go. An A10G world costs roughly
$0.20–$0.50 inside the free credit — about 60–150 worlds/month free.

## 1. Prerequisites (Stephen does these)

1. **Modal account** — sign up at https://modal.com (Starter plan, free).
2. **Hugging Face account + FLUX licence** — the pipeline needs
   `black-forest-labs/FLUX.1-dev` and `black-forest-labs/FLUX.1-Fill-dev`,
   which are **gated**: open each model page on huggingface.co, accept the
   licence, then create a **read** token (Settings → Access Tokens).
   Without this, the first container start fails with a 401 naming the
   gated repos.
3. **Modal CLI + token** on your machine:
   ```bash
   pip install modal
   modal setup        # opens a browser to create a token, or:
   # modal token new  # prints a token to paste into ~/.modal.toml
   ```

## 2. Create the secret (HF token)

```bash
modal secret create hunyuanworld-secrets HF_TOKEN=<your HF read token>
```

Optional: add `WORLDFORGE_WORKER_TOKEN=<a random shared token>` to the
same secret to require a Bearer token on the worker endpoints. If you set
it, the backend must send the same value as `MODAL_API_KEY`.

## 3. Deploy

From the repo root:

```bash
modal deploy worldforge-service/workers/modal_app.py
```

What happens on deploy: Modal builds the image (CUDA 12.4.1 devel +
Python 3.11 + the pinned upstream stack, clones HunyuanWorld-1.0,
installs Real-ESRGAN + ZIM). Python 3.11 — not 3.10 — because Modal's
2026.10 image builder dropped 3.10 (even with a `modal<1.7` CLI); the
upstream code runs on 3.11. The **first container start** downloads the
~60–70 GB of weights into the Modal Volume `hunyuanworld-cache` — this
takes a while (tens of minutes on first cold start) and happens once;
later starts reuse the cached weights.

`modal deploy` prints the web URL of the ASGI app, e.g.
`https://<workspace>--pokebio-worldforge-fastapi-app.modal.run`. Copy it.

GPU selection: the default is **A10G (24 GB)** with the FP8 lite path
(auto-enabled when VRAM < 32 GB). For full bf16 quality, deploy with:

```bash
WORLDFORGE_MODAL_GPU=A100-40GB modal deploy worldforge-service/workers/modal_app.py
```

(A100-40GB ~$2.10/hr vs A10G $1.10/hr — roughly double the cost per world.)

## 4. Connect POKÉBIO

In the backend environment:

```env
WORLDFORGE_PROVIDER=modal
MODAL_ENDPOINT_URL=https://<workspace>--pokebio-worldforge-fastapi-app.modal.run
# Only if you set WORLDFORGE_WORKER_TOKEN on the worker:
MODAL_API_KEY=<same shared token>
```

## 5. First-generation test

```bash
# Submit a job (returns immediately with a job id)
curl -s -X POST "$MODAL_ENDPOINT_URL/generate" \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"vast temperate forest with a river and waterfall","stage":"full"}'
# Poll until status is "ready" (minutes)
curl -s "$MODAL_ENDPOINT_URL/jobs/<job_id>"
# Fetch the merged world payload
curl -s "$MODAL_ENDPOINT_URL/worlds/<world_id>"
# Download the mesh
curl -s -o scene.glb "$MODAL_ENDPOINT_URL/worlds/<world_id>/assets/scene.glb"
```

Or through the backend: `POST /worldforge/generate` with
`{"prompt": "...", "provider": "modal"}` (note: this request stays open
for the whole generation — minutes).

## 6. Cost math

- A10G $1.10/hr = $0.000306/s. A 5-minute world ≈ $0.09 of GPU time
  plus cold-start weight loading on the very first run; realistically
  **$0.20–$0.50 per world** including startup overhead.
- $30 free credit ≈ **60–150 A10G worlds/month**. After the credit,
  the same worlds cost $0.20–$0.50 each, billed per second.
- The worker scales to zero: idle costs $0 (plus the first 1 TiB of
  Volume storage is free — the weight cache fits).
- 1 TiB/month free egress covers serving generated assets to browsers.

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `401` on first start naming FLUX repos | HF token missing or the FLUX licence not accepted — redo step 1.2 and recreate the secret. |
| Job fails with CUDA out-of-memory | GPU too small for bf16 — deploy with the A10G default (FP8 auto-enabled) or `WORLDFORGE_MODAL_GPU=A100-40GB`. |
| First generation very slow | Weights downloading into the Volume (once). Watch the Modal dashboard logs for the download progress. |
| `TimeoutError` from the backend | Generation exceeded `WORLDFORGE_JOB_TIMEOUT_S` (default 1800 s). Raise it, or check the worker logs — a cold start + A10G scene stage can run long. |
| `404` on `/jobs/<id>` | The job store lives on the shared Volume; a 404 means the id was never submitted to *this* deployment (check the endpoint URL). |
| `modal deploy` fails on image build | The image is large; a transient registry/pip failure is the usual cause — retry. Do not edit the Dockerfile's base image without re-checking the upstream env. |

## 8. License compliance

The deployed service must identify its provider and state Tencent does
not endorse or sponsor it (the Gradio demo in `workers/hf_space_app.py`
carries this wording; add the same to any public UI that serves generated
worlds). HunyuanWorld-1.0 is excluded in the EU/UK/South Korea and needs
a commercial licence above 1M MAU — see `docs/WORLDFORGE_LICENSE.md`.
The FLUX.1-dev / FLUX.1-Fill-dev weights are non-commercial.
