# Borrowed GPUs: Wan 2.2 and ACE-Step on Kaggle (Colab as backup)

The local pipeline never loads a model. Each server here runs in a notebook, exposes one Gradio endpoint, and returns `(file, gpu_seconds)`. The client stages log `gpu_seconds`, so GPU minutes and cost show up in `python -m pipeline.report`.

## Kaggle (about 30 GPU h/week, phone verification needed)

1. New notebook → Settings → Accelerator **GPU T4 ×2** → Internet **on**.
2. Upload `wan_server.py` (or paste it into a cell as `%%writefile wan_server.py`).
3. Install the dependencies and start the server:
   ```
   !pip install -q "diffusers>=0.35" transformers accelerate ftfy imageio-ffmpeg gradio
   !WAN_STEPS=30 python wan_server.py
   ```
4. Copy the `https://….gradio.live` URL into your local `.env` as `WAN_ENDPOINT=`.
5. Run `python -m pipeline.smoke --gpu` locally. It sends one 2 s clip and logs its latency.

The server uses one of the two T4s. Running a second copy with `CUDA_VISIBLE_DEVICES=1` on another port, and listing both endpoints, is a ceiling idea (not implemented).

**Make the quota last:**
- **Draft at 480:** `WAN_SIZE=480` in `.env`, then final shots at 704 with `--shots … --force`.
- **Fewer steps:** `WAN_STEPS=20` on the server for drafts.
- **Only the shots that need motion:** for example, run Wan on hands, walking and mist, and use Ken Burns on faces. `PROVIDERS_SHOTS=kenburns python -m pipeline.run --shots s06 --force` pins one shot to the fallback.
- **Batch:** the pipeline sends shots in sequence while the server queue keeps the GPU busy. Start the run and leave it.

A Gradio share link lives about 72 h, and a Kaggle session ends when the notebook stops. A dead URL makes the provider fail with `TransientError`, and after the retries the chain falls back to Ken Burns. That shot's meta records `kenburns`, so you can re-run it later with `--force`.

## ACE-Step 1.5

The same steps apply with `acestep_server.py`, setting `ACESTEP_ENDPOINT=`. Install ACE-Step 1.5 following its repository README. If its Python entry point differs from the v1-style call in `_ace_generate`, adapt that one function and note the change in FAILURES.md. Set `music.candidates` to 3 in `storyboard.json`: the stage generates `score_c1..c3.wav` with seeds `seed, seed+1, seed+2`. Listen to them, set `music.chosen` and `music.chosen_reason`, and record the comparison in EXPERIMENTS.md.

## Colab (backup)
The same scripts work. Colab's free T4 sessions are shorter and can disconnect when idle.
