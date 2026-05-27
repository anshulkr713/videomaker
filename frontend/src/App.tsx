import { useEffect, useRef, useState } from "react";
import { Controls } from "./components/Controls";
import { ImageUpload } from "./components/ImageUpload";
import { MagicBar } from "./components/MagicBar";
import { Result } from "./components/Result";
import { TimelineEditor } from "./components/TimelineEditor";
import { PipelineDashboard } from "./components/PipelineDashboard";
import { getOptions, postMagic, postPreview, postRender } from "./api";
import type { ClipForm, MagicPreset, Options, Speed } from "./types";

const DEFAULT_FORM: ClipForm = {
  shot: "push",
  look: "rajput",
  duration: 8,
  aspect: "16:9",
  quality: "draft",
  vignette: null,
  speed: 1.0,

  text: "",
  text_position: "bottom-center",
  text_size: 64,
  text_color: "#F5DEB3",
  text_start: 0.5,
  text_end: null,

  sfx: "",
  sfx_at: 0,
  sfx_volume: 0.9,

  music: "",
  music_volume: 0.18,

  overlay: "",
  overlay_opacity: 0.3,
  overlay_blend: "screen",

  letterbox: false,
  watermark: false,
};

export default function App() {
  const [mode, setMode] = useState<"clip" | "timeline" | "pipeline">("clip");
  const [timelineInitialProject, setTimelineInitialProject] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);

  function openInTimeline(name: string) {
    setTimelineInitialProject(name);
    setMode("timeline");
  }
  const [form, setForm] = useState<ClipForm>(DEFAULT_FORM);
  const [options, setOptions] = useState<Options | null>(null);

  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    getOptions()
      .then(setOptions)
      .catch((e) => console.warn("could not load /options:", e.message));
  }, []);

  useEffect(() => {
    return () => {
      if (videoUrl) URL.revokeObjectURL(videoUrl);
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [videoUrl, previewUrl]);

  if (mode === "timeline") {
    return (
      <>
        <div className="bg-gray-900 p-2 text-center text-white border-b border-gray-700 space-x-6">
          <button onClick={() => setMode("clip")} className="underline">Single Clip Generator</button>
          <button onClick={() => setMode("pipeline")} className="underline">Pipeline Dashboard</button>
        </div>
        <TimelineEditor initialProject={timelineInitialProject} />
      </>
    );
  }

  if (mode === "pipeline") {
    return (
      <>
        <div className="bg-gray-900 p-2 text-center text-white border-b border-gray-700 space-x-6">
          <button onClick={() => setMode("clip")} className="underline">Single Clip Generator</button>
          <button onClick={() => setMode("timeline")} className="underline">Timeline Editor</button>
        </div>
        <PipelineDashboard onOpenInTimeline={openInTimeline} />
      </>
    );
  }

  function update<K extends keyof ClipForm>(key: K, value: ClipForm[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function clearOutputs() {
    if (videoUrl) URL.revokeObjectURL(videoUrl);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setVideoUrl(null);
    setPreviewUrl(null);
    setError(null);
  }

  async function handlePreview() {
    if (!file || busy) return;
    clearOutputs();
    setBusy(true);
    setStatus("Rendering preview frame…");
    abortRef.current = new AbortController();
    try {
      const blob = await postPreview(file, form, abortRef.current.signal);
      const url = URL.createObjectURL(blob);
      setPreviewUrl(url);
    } catch (e) {
      setError(asMessage(e));
    } finally {
      setBusy(false);
      setStatus(null);
    }
  }

  async function handleRender() {
    if (!file || busy) return;
    clearOutputs();
    setBusy(true);
    setStatus(
      form.quality === "draft"
        ? "Rendering draft (1-2 min)…"
        : "Rendering final (2-5 min)…"
    );
    abortRef.current = new AbortController();
    try {
      const blob = await postRender(file, form, abortRef.current.signal);
      const url = URL.createObjectURL(blob);
      setVideoUrl(url);
    } catch (e) {
      setError(asMessage(e));
    } finally {
      setBusy(false);
      setStatus(null);
    }
  }

  function handleCancel() {
    abortRef.current?.abort();
    setBusy(false);
    setStatus(null);
  }

  async function handleMagic(prompt: string) {
    try {
      const preset = await postMagic(prompt);
      setForm((f) => mergePreset(f, preset));
    } catch (e) {
      setError(asMessage(e));
    }
  }

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-7xl flex-col gap-6 px-6 py-6 lg:py-10">
      <Header />
      <div className="flex justify-end gap-3">
        <button
          onClick={() => setMode("pipeline")}
          className="rounded bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500"
        >
          Pipeline Dashboard
        </button>
        <button
          onClick={() => setMode("timeline")}
          className="rounded bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500"
        >
          Open Timeline Editor
        </button>
      </div>

      <main className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* LEFT — image + result */}
        <section className="flex flex-col gap-5 lg:col-span-7">
          <ImageUpload file={file} onChange={setFile} />

          <MagicBar busy={busy} onApply={handleMagic} />

          <Result
            videoUrl={videoUrl}
            previewUrl={previewUrl}
            status={status}
            error={error}
            busy={busy}
          />

          <ActionBar
            file={file}
            busy={busy}
            onPreview={handlePreview}
            onRender={handleRender}
            onCancel={handleCancel}
          />
        </section>

        {/* RIGHT — controls */}
        <aside className="lg:col-span-5">
          <div className="lg:sticky lg:top-6 max-h-[calc(100vh-3rem)] overflow-y-auto pr-1 scrollbar-thin">
            <Controls
              form={form}
              options={options}
              busy={busy}
              onChange={update}
            />
          </div>
        </aside>
      </main>

      <Footer />
    </div>
  );
}

function Header() {
  return (
    <header className="flex items-center justify-between">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-accent-glow via-accent to-accent-dim text-ink-950">
          <span className="text-sm font-bold">▶</span>
        </div>
        <div>
          <h1 className="font-semibold tracking-tight text-accent-glow">
            video<span className="text-ink-glow/40">.</span>toolspoon
          </h1>
          <p className="text-xs text-ink-glow/50">
            One image → one cinematic clip. 1-20 seconds. CPU only, free tier
            friendly.
          </p>
        </div>
      </div>
      <a
        href="https://toolspoon.com"
        className="hidden text-xs text-ink-glow/50 hover:text-accent-glow sm:inline"
      >
        toolspoon.com →
      </a>
    </header>
  );
}

interface ActionBarProps {
  file: File | null;
  busy: boolean;
  onPreview: () => void;
  onRender: () => void;
  onCancel: () => void;
}

function ActionBar({ file, busy, onPreview, onRender, onCancel }: ActionBarProps) {
  return (
    <div className="flex items-center gap-3">
      {!busy ? (
        <>
          <button
            type="button"
            onClick={onPreview}
            disabled={!file}
            className="rounded-lg border border-ink-700 bg-ink-850 px-4 py-2.5 text-sm font-medium text-ink-glow transition hover:border-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            Preview frame
          </button>
          <button
            type="button"
            onClick={onRender}
            disabled={!file}
            className="flex-1 rounded-lg bg-accent px-4 py-2.5 text-sm font-bold uppercase tracking-wider text-ink-950 shadow-glow transition hover:bg-accent-glow disabled:cursor-not-allowed disabled:opacity-40"
          >
            Render clip
          </button>
        </>
      ) : (
        <button
          type="button"
          onClick={onCancel}
          className="flex-1 rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-sm font-medium text-red-200 transition hover:border-red-500/60"
        >
          Cancel
        </button>
      )}
    </div>
  );
}

function Footer() {
  return (
    <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-ink-800 pt-4 text-xs text-ink-glow/40">
      <div>
        Same engine as the local <code className="font-mono">clip.py</code>{" "}
        terminal command.
      </div>
      <div>
        Backend on Modal · Frontend on Cloudflare Pages · CPU only
      </div>
    </footer>
  );
}

function mergePreset(form: ClipForm, preset: MagicPreset): ClipForm {
  const next = { ...form };
  if (preset.shot) next.shot = preset.shot;
  if (preset.look) next.look = preset.look;
  if (preset.vignette != null) next.vignette = preset.vignette;
  if (preset.speed != null) next.speed = preset.speed as Speed;
  if (preset.overlay !== undefined)
    next.overlay = preset.overlay ?? "";
  if (preset.letterbox != null) next.letterbox = preset.letterbox;
  if (preset.duration != null) next.duration = preset.duration;
  return next;
}

function asMessage(e: unknown): string {
  if (e instanceof Error) {
    if (e.name === "AbortError") return "Cancelled.";
    return e.message;
  }
  return String(e);
}
