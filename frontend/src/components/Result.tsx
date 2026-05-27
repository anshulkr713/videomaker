interface Props {
  videoUrl: string | null;
  previewUrl: string | null;
  status: string | null;
  error: string | null;
  busy: boolean;
}

export function Result({ videoUrl, previewUrl, status, error, busy }: Props) {
  if (videoUrl) {
    return (
      <div className="space-y-3">
        <video
          key={videoUrl}
          controls
          autoPlay
          loop
          src={videoUrl}
          className="aspect-video w-full rounded-2xl border border-ink-700 bg-ink-900 shadow-glow"
        />
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-ink-glow/50">
            Click and drag the video to scrub.
          </span>
          <a
            href={videoUrl}
            download="clip.mp4"
            className="rounded-md bg-accent px-3 py-2 text-sm font-semibold text-ink-950 shadow-glow transition hover:bg-accent-glow"
          >
            Download .mp4
          </a>
        </div>
      </div>
    );
  }

  if (previewUrl) {
    return (
      <div className="space-y-3">
        <img
          src={previewUrl}
          alt="preview"
          className="aspect-video w-full rounded-2xl border border-ink-700 bg-ink-900 object-contain shadow-glow"
        />
        <div className="text-xs text-ink-glow/50">
          Single-frame preview — render to see the parallax in motion.
        </div>
      </div>
    );
  }

  return (
    <div className="flex aspect-video w-full flex-col items-center justify-center gap-4 rounded-2xl border border-dashed border-ink-700 bg-ink-900/40 p-6 text-center">
      {busy ? (
        <>
          <div className="flex items-center gap-2 text-accent-glow">
            <span className="h-2 w-2 animate-pulse-soft rounded-full bg-accent" />
            <span className="font-medium">{status ?? "Working…"}</span>
          </div>
          <div className="text-xs text-ink-glow/50">
            CPU renders take 1-3 min on draft, 2-5 min on final.
          </div>
        </>
      ) : error ? (
        <div className="space-y-2">
          <div className="text-sm font-medium text-red-300">Error</div>
          <div className="font-mono text-xs text-red-200/80">{error}</div>
        </div>
      ) : (
        <>
          <div className="text-sm text-ink-glow/60">
            Drop an image, dial in the controls, then click{" "}
            <span className="text-accent-glow">Render</span>.
          </div>
          <div className="text-xs text-ink-glow/40">
            Or hit{" "}
            <span className="text-accent-glow">Preview</span> first to see the
            grade applied to a still.
          </div>
        </>
      )}
    </div>
  );
}
