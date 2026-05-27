# Frontend — video.toolspoon.com

Single-page React + TypeScript + Tailwind app. Vite build. Deploys to Cloudflare Pages.

## Stack

- React 18 + TypeScript
- Vite 5 (no SSR — pure SPA)
- Tailwind CSS 3 with a custom dark/sepia theme
- No state library — `useState` is enough for this scope
- No routing — single page
- No external API SDK — plain `fetch`

## Layout

```
frontend/
  index.html              # entry HTML
  src/
    main.tsx              # React root
    App.tsx               # state + layout
    api.ts                # /options /preview /render /magic
    types.ts              # ClipForm, Options, MagicPreset
    index.css             # tailwind + custom slider/scrollbar
    components/
      ImageUpload.tsx     # drag/drop + file picker
      Controls.tsx        # all dials, dropdowns, toggles
      Field.tsx           # Field/Select/Slider/TextInput/Toggle primitives
      MagicBar.tsx        # one-line "warrior at dusk" → preset
      Result.tsx          # video player / preview / status
  public/
    favicon.svg
```

## Local dev

```bash
cd frontend
npm install
cp .env.example .env.local
# Edit .env.local — paste the URL Modal printed after deploy:
#   VITE_API_BASE=https://<workspace>--video-toolspoon-web.modal.run

npm run dev          # http://localhost:5173
```

If you haven't deployed Modal yet, run `modal serve backend/modal_app.py`
in another terminal — it prints a temporary dev URL you can paste into
`.env.local` for local frontend testing.

## Type-check / build

```bash
npm run lint         # tsc --noEmit
npm run build        # → dist/
npm run preview      # serve dist/ locally
```

## Deploy to Cloudflare Pages

### Option A — Pages connected to a GitHub repo (recommended)

1. Push this repo to GitHub.
2. Cloudflare dashboard → **Workers & Pages → Create → Pages → Connect to Git**.
3. Select the repo. Configure:
   - **Framework preset**: Vite
   - **Build command**: `npm run build`
   - **Build output**: `dist`
   - **Root directory**: `frontend`
   - **Environment variable**: `VITE_API_BASE` = your Modal URL
4. **Save & deploy**. CF builds and serves at `https://<project>.pages.dev`.

### Option B — Direct upload via Wrangler

```bash
cd frontend
npm install
npm run build

npx wrangler pages deploy dist \
    --project-name=video-toolspoon \
    --branch=main
```

You'll need to set `VITE_API_BASE` at build time:

```bash
VITE_API_BASE="https://<your-modal-url>" npm run build
```

### Custom domain

In CF dashboard → your Pages project → **Custom domains → Set up a custom
domain → `video.toolspoon.com`**. CF auto-creates the CNAME on the
toolspoon.com zone (since it's already on Cloudflare DNS).

### Tighten CORS (post-MVP)

Once you know the final domain, edit `backend/modal_app.py`:

```python
allow_origins=[
    "https://video.toolspoon.com",
    "https://*.video-toolspoon.pages.dev",  # CF preview deploys
]
```

Then `modal deploy backend/modal_app.py` again.

## Notes

- `/render` returns the mp4 bytes directly — the frontend wraps them in a
  Blob URL for the `<video>` element and download link. Re-rendering is
  required to re-download (no storage layer in this MVP).
- `/preview` is fast (~5-15s) since it skips parallax — only filters a still.
- `/magic` calls Gemini Flash on the backend; needs `GEMINI_API_KEY` in
  the Modal secret.
- All form state lives in `App.tsx::form` (a single `ClipForm`). Adding a
  new control is: add field to `types.ts::ClipForm`, default in
  `App.tsx::DEFAULT_FORM`, send it in `api.ts::appendFormFields`, render
  it in `components/Controls.tsx`.
