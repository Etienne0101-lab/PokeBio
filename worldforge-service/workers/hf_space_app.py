"""Hugging Face Space app for HunyuanWorld-1.0 (prototype hosting).

A Gradio interface plus a FastAPI endpoint, packaged so the same
worldforge-service code runs as a GPU Space. Good for experimentation
and demonstrating the concept; check GPU availability, runtime limits
and storage persistence before using it as the production backend.
"""
from __future__ import annotations

import os

try:
    import gradio as gr
except ImportError:  # pragma: no cover - Space-only dependency
    gr = None


def generate(prompt: str, image=None) -> str:
    """Gradio entry point: text/image -> world metadata summary."""
    from hunyuanworld.pipeline import PipelineConfig, generate_world
    config = PipelineConfig(device=os.environ.get("WORLDFORGE_DEVICE", "cuda"))
    image_path = image if isinstance(image, str) else None
    scene = generate_world(prompt, image_path=image_path, config=config)
    return (f"World {scene.world_id} generated.\n"
            f"Mesh: {scene.mesh_path}\n"
            f"Semantic objects: {len(scene.semantic_objects)}")


def build_demo():
    if gr is None:
        raise RuntimeError("gradio is required for the HF Space app")
    with gr.Blocks(title="POKÉBIO WorldForge — HunyuanWorld-1.0") as demo:
        gr.Markdown("# POKÉBIO WorldForge\nGenerate a 3D habitat with HunyuanWorld-1.0.")
        prompt = gr.Textbox(label="World prompt",
                            value="vast temperate forest with a river and waterfall")
        image = gr.Image(label="Reference image (optional)", type="filepath")
        out = gr.Textbox(label="Result")
        btn = gr.Button("Generate world")
        btn.click(generate, inputs=[prompt, image], outputs=[out])
    return demo


if __name__ == "__main__":
    build_demo().launch(server_name="0.0.0.0",
                        server_port=int(os.environ.get("PORT", "7860")))
