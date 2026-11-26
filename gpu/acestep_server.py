"""ACE-Step music server for a free Colab/Kaggle GPU (ACE-Step 1.5 runs in < 4 GB).

Contract with pipeline/music.py (do not change without changing the client):
    /generate(prompt: str, lyrics: str, duration: float, seed: int) -> (wav_path: str, gpu_seconds: float)

Setup in a notebook:
    install ACE-Step 1.5 following its repository README, then: pip install gradio
    !python acestep_server.py      # put the printed *.gradio.live URL in .env as ACESTEP_ENDPOINT

The only ACE-Step-specific code is `_ace_generate`. The import below follows the
ACE-Step v1 Python API; if your installed release exposes a different entry point,
adapt that one function (check the repo README) and keep the /generate contract.
Record what you changed in FAILURES.md.
"""
import tempfile
import time

import gradio as gr

try:
    from acestep.pipeline_ace_step import ACEStepPipeline  # v1-style API
except ImportError as e:  # pragma: no cover
    raise SystemExit(f"ACE-Step not importable ({e}); see the setup notes at the top of this file") from e

PIPE = ACEStepPipeline(checkpoint_dir=None, dtype="bfloat16", torch_compile=False)


def _ace_generate(prompt: str, lyrics: str, duration: float, seed: int, path: str) -> None:
    PIPE(audio_duration=float(duration), prompt=prompt, lyrics=lyrics, infer_step=60, guidance_scale=15.0,
         scheduler_type="euler", cfg_type="apg", omega_scale=10.0, manual_seeds=[int(seed)], save_path=path)


def generate(prompt, lyrics, duration, seed):
    t0 = time.perf_counter()
    path = tempfile.mktemp(suffix=".wav")
    _ace_generate(prompt, lyrics or "[instrumental]", duration, seed, path)
    return path, time.perf_counter() - t0


with gr.Blocks() as demo:
    inputs = [gr.Textbox(), gr.Textbox(), gr.Number(value=75), gr.Number(value=0)]
    outputs = [gr.Audio(type="filepath"), gr.Number()]
    gr.Button("generate").click(generate, inputs, outputs, api_name="generate")

demo.queue(max_size=4).launch(share=True)
