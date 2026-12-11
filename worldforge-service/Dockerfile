# WorldForge generation service — GPU worker (HunyuanWorld-1.0).
# Python 3.10 + PyTorch 2.5.0+cu124 per the upstream repository.
# Build: docker build -t pokebio-worldforge -f worldforge-service/Dockerfile .
# The upstream HunyuanWorld-1.0 demo code (demo_panogen.py / demo_scenegen.py)
# is mounted into hunyuanworld/ at deploy time; this image ships the
# POKÉBIO wrapper and worker entry points only.
FROM nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    HUNYUANWORLD_CACHE_DIR=/cache/hunyuanworld

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 python3.10-venv python3-pip git libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY worldforge-service/requirements.txt ./requirements.txt
RUN python3.10 -m pip install --no-cache-dir -r requirements.txt
COPY worldforge-service/ ./worldforge-service/
WORKDIR /app/worldforge-service

# RunPod Serverless entry point (default); override CMD for Modal/HF usage.
CMD ["python", "-m", "workers.runpod_handler"]
