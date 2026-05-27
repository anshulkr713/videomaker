import { useState } from "react";

interface Props {
  busy: boolean;
  onApply: (prompt: string) => Promise<void>;
}

export function MagicBar({ busy, onApply }: Props) {
  const [prompt, setPrompt] = useState("");
  const [magicBusy, setMagicBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim() || magicBusy || busy) return;
    setMagicBusy(true);
    try {
      await onApply(prompt.trim());
    } finally {
      setMagicBusy(false);
    }
  };

  const disabled = busy || magicBusy;

  return (
    <form
      onSubmit={submit}
      className="flex w-full items-center gap-2 rounded-xl border border-ink-700 bg-ink-900/60 p-1 shadow-inner focus-within:border-accent"
    >
      <span className="pl-3 text-accent-glow">✦</span>
      <input
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder='Magic: "warrior at dusk, dramatic"  →  picks shot, look, vignette…'
        disabled={disabled}
        className="flex-1 bg-transparent px-2 py-2 text-sm text-ink-glow placeholder-ink-glow/35 focus:outline-none"
      />
      <button
        type="submit"
        disabled={disabled || !prompt.trim()}
        className="rounded-lg bg-accent-dim px-3 py-2 text-xs font-semibold uppercase tracking-wider text-accent-glow transition hover:bg-accent disabled:cursor-not-allowed disabled:opacity-40"
      >
        {magicBusy ? "thinking…" : "apply"}
      </button>
    </form>
  );
}
