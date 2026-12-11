# POKÉBIO WorldForge Service — HunyuanWorld-1.0 generation service.
#
# Runs SEPARATELY from the main POKÉBIO backend: HunyuanWorld needs a GPU
# (PyTorch 2.5.0+cu124, Real-ESRGAN, ZIM, Draco) and must never be installed
# into the backend environment. The main app talks to this service through
# the provider interface (backend/app/worldforge/generator.py) or to a
# hosted deployment (RunPod Serverless / Modal / Hugging Face Space).
#
# HunyuanWorld-1.0 is under the Tencent HunyuanWorld-1.0 Community License,
# NOT MIT/Apache — see docs/WORLDFORGE_LICENSE.md before hosting publicly.
# Model: tencent/HunyuanWorld-1 (Hugging Face). No weights are vendored here;
# the worker downloads them on first init (env HF_TOKEN if gated).

"""WorldForge generation service — HunyuanWorld two-stage pipeline."""
