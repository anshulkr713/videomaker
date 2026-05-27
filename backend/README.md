# Backend — Modal deployment

CPU-only. Hosts a single FastAPI ASGI app on Modal.

## Endpoints

| Method | Path        | Body                  | Returns        |
|--------|-------------|-----------------------|----------------|
| GET    | `/health`   | —                     | `{status}`     |
| GET    | `/options`  | —                     | dropdown catalog (shots, looks, sfx, music, overlays) |
| POST   | `/preview`  | multipart: image + form fields | `image/png` (1 frame, no parallax) |
| POST   | `/render`   | multipart: image + all clip flags | `video/mp4`     |
| POST   | `/magic`    | JSON: `{"prompt": "..."}` | preset JSON via Gemini Flash |

`/render` blocks for the full render (~2-5 min on CPU for an 8s 1080p clip).
Use `quality=draft` from the frontend for ~30-60s iterations.

## One-time setup

```bash
pip install modal
modal token new
```

Add the Gemini key as a Modal Secret (only needed for `/magic`):

```bash
modal secret create gemini-api-key GEMINI_API_KEY=<your-key>
```

Get a free Gemini key at https://aistudio.google.com/apikey.

## Deploy

From the **repo root** (so `assets/` and the project Python files resolve):

```bash
modal deploy backend/modal_app.py
```

First deploy takes 5-10 min — Modal builds the container image
(installs PyTorch CPU + DepthFlow + ffmpeg). Subsequent deploys are fast.

After deploy, Modal prints a URL like:

```
https://<workspace>--video-toolspoon-web.modal.run
```

Copy that into `frontend/.env.local`:

```
VITE_API_BASE=https://<workspace>--video-toolspoon-web.modal.run
```

Then redeploy the frontend (`cd frontend && npm run build` + push to CF Pages).

## Local smoke test (no deploy)

```bash
modal serve backend/modal_app.py
```

This spins up a hot-reload dev container and prints a temp URL you can hit
from the local frontend (`npm run dev`).

## Notes / gotchas

- **First render is slow** even after deploy because the DepthAnythingV2
  weights (~100 MB) download on first use. We mount a Modal Volume at
  `/root/.cache` so the second render onwards skips that download.
- **Max concurrent inputs = 1 per container**. `clip._render_one`
  monkey-patches `config.SHOT_RECIPES` — concurrent inputs in the same
  container would race. Modal scales horizontally to handle traffic.
- **CPU/memory**: 2 CPU + 4 GB RAM. DepthAnythingV2 small needs ~2 GB.
- **CORS**: currently `allow_origins=["*"]` for MVP. Tighten to your
  CF Pages domain after first deploy:
  ```python
  allow_origins=["https://video.toolspoon.com", "https://*.pages.dev"]
  ```
- **Custom domain** (`api.video.toolspoon.com`):
  ```bash
  modal app domain add video-toolspoon api.video.toolspoon.com
  ```
  Then add the printed CNAME to Cloudflare DNS.

## Cost estimate (CPU)

Modal CPU pricing is roughly `$0.000056/sec * cpu_count + $0.000004/sec/GB`.
At 2 CPU + 4 GB and a 3-min render: ~$0.022 per render. The free $30/mo
credit covers ~1300 full renders or ~5000 draft renders.
