# WorldForge generation service — GPU worker (HunyuanWorld-1.0).
# Python 3.10 + PyTorch 2.5.0+cu124 per the upstream repository.
#
# Build (from the repo root; the build context is the repo root):
#   docker build -t <registry>/pokebio-worldforge:1.0 -f worldforge-service/Dockerfile .
# The image is large (CUDA devel + torch + the full upstream stack,
# ~15-20 GB) and the first build takes 30-60 minutes, mostly the
# pytorch3d source build and the pip install. That is expected.
#
# The upstream HunyuanWorld-1.0 code is cloned at build time into
# /app/hunyuanworld-upstream (it is NOT vendored in this repo). Model
# weights (~60-70 GB) are NOT baked into the image: they download on
# first container start into /cache (attach a RunPod network volume
# there, or a Modal Volume) using HF_TOKEN.
#
# Runtime is selected with WORLDFORGE_RUNTIME (see entrypoint.py):
#   runpod (default) — RunPod Serverless worker
#   space            — HF Space (uvicorn + Gradio on $PORT)
#   smoke            — import/config check only, no GPU
FROM nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    HUNYUANWORLD_CACHE_DIR=/cache/hunyuanworld \
    HUNYUANWORLD_UPSTREAM_DIR=/app/hunyuanworld-upstream \
    WORLDFORGE_JOBS_DIR=/cache/jobs \
    HF_HOME=/cache/huggingface

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 python3.10-venv python3-pip git cmake build-essential ninja-build \
    libgl1 libglib2.0-0 libsm6 libxext6 ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY worldforge-service/requirements.txt ./requirements.txt
RUN python3.10 -m pip install --no-cache-dir -r requirements.txt

# Upstream HunyuanWorld-1.0 checkout (demo scripts + hy3dworld package).
RUN git clone --depth 1 https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0.git \
    /app/hunyuanworld-upstream

# Real-ESRGAN (super-resolution), per the upstream README.
RUN git clone --depth 1 https://github.com/xinntao/Real-ESRGAN.git /tmp/Real-ESRGAN \
    && cd /tmp/Real-ESRGAN \
    && python3.10 -m pip install --no-cache-dir basicsr-fixed facexlib gfpgan \
        -r requirements.txt \
    && python3.10 setup.py develop

# ZIM segmentation: pip install + ONNX checkpoints into the path the
# upstream code hardcodes (./ZIM/zim_vit_l_2092 relative to the checkout).
RUN git clone --depth 1 https://github.com/naver-ai/ZIM.git /tmp/ZIM \
    && cd /tmp/ZIM && python3.10 -m pip install --no-cache-dir -e . \
    && mkdir -p /app/hunyuanworld-upstream/ZIM/zim_vit_l_2092 \
    && python3.10 -c "import urllib.request; \
        base='https://huggingface.co/naver-iv/zim-anything-vitl/resolve/main/zim_vit_l_2092/'; \
        [urllib.request.urlretrieve(base+n, '/app/hunyuanworld-upstream/ZIM/zim_vit_l_2092/'+n) \
         for n in ('encoder.onnx','decoder.onnx')]"

# Draco mesh compression is optional (only for --export_drc). Uncomment
# to build it (~10 min); the default pipeline exports GLB via trimesh.
# RUN git clone --depth 1 https://github.com/google/draco.git /tmp/draco \
#     && mkdir -p /tmp/draco/build && cd /tmp/draco/build \
#     && cmake .. && make -j$(nproc) && make install

COPY worldforge-service/ ./worldforge-service/
WORKDIR /app/worldforge-service
ENV PYTHONPATH=/app/worldforge-service

# Default runtime is RunPod Serverless; override WORLDFORGE_RUNTIME
# for HF Spaces (space) or import checks (smoke).
CMD ["python", "entrypoint.py"]
