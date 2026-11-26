"""Wan 2.2 TI2V-5B image-to-video server for a free Colab/Kaggle GPU.

Contract with pipeline/shots.py (do not change without changing the client):
    /generate(image: file, prompt: str, negative: str, seconds: float, seed: int, size: int)
        -> (video_path: str, gpu_seconds: float)

Run in a notebook cell:
    !pip install -q "diffusers>=0.35" transformers accelerate ftfy imageio-ffmpeg gradio
    !python wan_server.py          # prints a public *.gradio.live URL -> put it in .env as WAN_ENDPOINT

Expected on a 16 GB T4 (record your own numbers in COSTS.md):
  * the 5B model needs CPU offload on a T4; expect several minutes per 5 s clip
  * TI2V-5B is trained at 1280x704 / 704x1280; square 704x704 is our experiment (EXPERIMENTS.md)
  * frames must be 4k+1 (121 = 5 s @ 24 fps)
"""
import os
import tempfile
import time

import gradio as gr
import torch
from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
from diffusers.utils import export_to_video, load_image

MODEL = os.environ.get("WAN_MODEL", "Wan-AI/Wan2.2-TI2V-5B-Diffusers")
dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
vae = AutoencoderKLWan.from_pretrained(MODEL, subfolder="vae", torch_dtype=torch.float32)
pipe = WanImageToVideoPipeline.from_pretrained(MODEL, vae=vae, torch_dtype=dtype)
if torch.cuda.get_device_properties(0).total_memory < 40e9:
    pipe.enable_model_cpu_offload()
else:
    pipe.to("cuda")
STEPS = int(os.environ.get("WAN_STEPS", "30"))


def generate(image, prompt, negative, seconds, seed, size):
    t0 = time.perf_counter()
    size = int(size) // 32 * 32
    frames = int(float(seconds) * 24) // 4 * 4 + 1
    img = load_image(image).resize((size, size))
    out = pipe(image=img, prompt=prompt, negative_prompt=negative, height=size, width=size, num_frames=frames,
               num_inference_steps=STEPS, guidance_scale=5.0,
               generator=torch.Generator("cuda").manual_seed(int(seed))).frames[0]
    path = tempfile.mktemp(suffix=".mp4")
    export_to_video(out, path, fps=24)
    return path, time.perf_counter() - t0


with gr.Blocks() as demo:
    inputs = [gr.Image(type="filepath"), gr.Textbox(), gr.Textbox(), gr.Number(value=5), gr.Number(value=0), gr.Number(value=704)]
    outputs = [gr.Video(), gr.Number()]
    gr.Button("generate").click(generate, inputs, outputs, api_name="generate")

demo.queue(max_size=4).launch(share=True)
