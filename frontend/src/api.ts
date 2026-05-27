import type { ClipForm, MagicPreset, Options } from "./types";

// Set in .env.local: VITE_API_BASE=https://<workspace>--video-toolspoon-web.modal.run
const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(
  /\/+$/,
  ""
) ?? "";

if (!API_BASE && import.meta.env.PROD) {
  // eslint-disable-next-line no-console
  console.warn(
    "VITE_API_BASE is not set — the frontend will hit the same origin."
  );
}

function url(path: string): string {
  return API_BASE ? `${API_BASE}${path}` : path;
}

function appendFormFields(fd: FormData, form: ClipForm): void {
  fd.append("shot", form.shot);
  fd.append("look", form.look);
  fd.append("duration", String(form.duration));
  fd.append("aspect", form.aspect);
  fd.append("quality", form.quality);
  if (form.vignette != null) fd.append("vignette", String(form.vignette));
  fd.append("speed", String(form.speed));

  if (form.text.trim()) {
    fd.append("text", form.text);
    fd.append("text_position", form.text_position);
    fd.append("text_size", String(form.text_size));
    fd.append("text_color", form.text_color);
    fd.append("text_start", String(form.text_start));
    if (form.text_end != null) fd.append("text_end", String(form.text_end));
  }
  if (form.sfx) {
    fd.append("sfx", form.sfx);
    fd.append("sfx_at", String(form.sfx_at));
    fd.append("sfx_volume", String(form.sfx_volume));
  }
  if (form.music) {
    fd.append("music", form.music);
    fd.append("music_volume", String(form.music_volume));
  }
  if (form.overlay) {
    fd.append("overlay", form.overlay);
    fd.append("overlay_opacity", String(form.overlay_opacity));
    fd.append("overlay_blend", form.overlay_blend);
  }
  fd.append("letterbox", String(form.letterbox));
  fd.append("watermark", String(form.watermark));
}

export async function getOptions(): Promise<Options> {
  const r = await fetch(url("/options"));
  if (!r.ok) throw new Error(`/options failed: ${r.status}`);
  return r.json();
}

export async function getHealth(): Promise<{ status: string }> {
  const r = await fetch(url("/health"));
  if (!r.ok) throw new Error(`/health failed: ${r.status}`);
  return r.json();
}

export async function postPreview(
  image: File,
  form: ClipForm,
  signal?: AbortSignal
): Promise<Blob> {
  const fd = new FormData();
  fd.append("image", image, image.name);
  fd.append("look", form.look);
  fd.append("aspect", form.aspect);
  fd.append("quality", form.quality);
  if (form.vignette != null) fd.append("vignette", String(form.vignette));
  fd.append("letterbox", String(form.letterbox));

  const r = await fetch(url("/preview"), { method: "POST", body: fd, signal });
  if (!r.ok) throw new Error(await readError(r));
  return r.blob();
}

export async function postRender(
  image: File,
  form: ClipForm,
  signal?: AbortSignal
): Promise<Blob> {
  const fd = new FormData();
  fd.append("image", image, image.name);
  appendFormFields(fd, form);

  const r = await fetch(url("/render"), { method: "POST", body: fd, signal });
  if (!r.ok) throw new Error(await readError(r));
  return r.blob();
}

export async function postMagic(prompt: string): Promise<MagicPreset> {
  const r = await fetch(url("/magic"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt }),
  });
  if (!r.ok) throw new Error(await readError(r));
  return r.json();
}

async function readError(r: Response): Promise<string> {
  try {
    const j = await r.json();
    return `${r.status}: ${j.detail ?? j.message ?? r.statusText}`;
  } catch {
    return `${r.status}: ${r.statusText}`;
  }
}
