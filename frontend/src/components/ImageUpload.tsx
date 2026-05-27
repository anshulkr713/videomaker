import { useCallback, useEffect, useState } from "react";

interface Props {
  file: File | null;
  onChange: (file: File | null) => void;
}

export function ImageUpload({ file, onChange }: Props) {
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);

  useEffect(() => {
    if (!file) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const onDrop = useCallback(
    (e: React.DragEvent<HTMLDivElement>) => {
      e.preventDefault();
      setDragOver(false);
      const f = e.dataTransfer.files?.[0];
      if (f && f.type.startsWith("image/")) onChange(f);
    },
    [onChange]
  );

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={onDrop}
      className={[
        "relative aspect-video w-full overflow-hidden rounded-2xl border-2 border-dashed transition-colors",
        dragOver
          ? "border-accent bg-ink-800/60"
          : "border-ink-700 bg-ink-900/60 hover:border-accent-dim",
      ].join(" ")}
    >
      {previewUrl ? (
        <img
          src={previewUrl}
          alt={file?.name ?? ""}
          className="h-full w-full object-contain"
        />
      ) : (
        <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
          <div className="text-5xl text-accent-dim">+</div>
          <div className="font-medium">Drop an image here</div>
          <div className="text-sm text-ink-glow/50">
            PNG · JPG · WebP — 16:9 or 9:16 looks best
          </div>
        </div>
      )}

      <label className="absolute inset-0 cursor-pointer">
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp"
          className="sr-only"
          onChange={(e) => onChange(e.target.files?.[0] ?? null)}
        />
      </label>

      {file && (
        <button
          type="button"
          onClick={(e) => {
            e.preventDefault();
            onChange(null);
          }}
          className="absolute right-3 top-3 rounded-md bg-ink-950/80 px-2 py-1 text-xs text-accent-glow backdrop-blur transition hover:bg-ink-950"
        >
          remove
        </button>
      )}
    </div>
  );
}
