import type { ClipForm, Options, Quality, Speed } from "../types";
import { Field, Select, Slider, TextInput, Toggle } from "./Field";

interface Props {
  form: ClipForm;
  options: Options | null;
  busy: boolean;
  onChange: <K extends keyof ClipForm>(key: K, value: ClipForm[K]) => void;
}

export function Controls({ form, options, busy, onChange }: Props) {
  const set = <K extends keyof ClipForm>(k: K) => (v: ClipForm[K]) =>
    onChange(k, v);

  // Empty options fallback so the form still renders before /options resolves.
  const opt = options ?? {
    shots: ["push", "pull", "drift", "orbital", "vertigo"],
    looks: ["raw", "rajput", "divine", "cinematic", "mythic", "bw"],
    look_descriptions: {},
    aspects: ["16:9", "9:16", "1:1", "2.40:1"],
    qualities: ["draft", "final"] as Quality[],
    speeds: [0.5, 1.0, 2.0] as Speed[],
    text_positions: [
      "top-left",
      "top-center",
      "top-right",
      "center",
      "bottom-left",
      "bottom-center",
      "bottom-right",
    ],
    sfx: [],
    music: [],
    overlays: [],
  };

  return (
    <div className="flex flex-col gap-6">
      <Section title="Core">
        <div className="grid grid-cols-2 gap-4">
          <Field label="Shot">
            <Select
              value={form.shot}
              onChange={set("shot")}
              options={opt.shots}
              disabled={busy}
            />
          </Field>
          <Field label="Look" hint={opt.look_descriptions[form.look]?.slice(0, 38)}>
            <Select
              value={form.look}
              onChange={set("look")}
              options={opt.looks}
              disabled={busy}
            />
          </Field>
          <Field label="Aspect">
            <Select
              value={form.aspect}
              onChange={set("aspect")}
              options={opt.aspects}
              disabled={busy}
            />
          </Field>
          <Field label="Quality" hint={form.quality === "draft" ? "fast" : "slow"}>
            <Select
              value={form.quality}
              onChange={(v) => set("quality")(v as Quality)}
              options={opt.qualities}
              disabled={busy}
            />
          </Field>
        </div>

        <Field label="Duration" hint={`${form.duration.toFixed(1)}s`}>
          <Slider
            value={form.duration}
            onChange={set("duration")}
            min={1}
            max={20}
            step={0.5}
            disabled={busy}
          />
        </Field>

        <div className="grid grid-cols-2 gap-4">
          <Field
            label="Vignette"
            hint={form.vignette == null ? "default" : form.vignette.toFixed(2)}
          >
            <Slider
              value={form.vignette ?? 0.5}
              onChange={set("vignette")}
              min={0}
              max={1}
              step={0.05}
              disabled={busy}
            />
          </Field>
          <Field label="Speed" hint={`${form.speed.toFixed(1)}x`}>
            <Select
              value={String(form.speed)}
              onChange={(v) => set("speed")(parseFloat(v) as Speed)}
              options={opt.speeds.map(String)}
              disabled={busy}
            />
          </Field>
        </div>
      </Section>

      <Section title="Text overlay">
        <Field label="Text" hint="Hindi or English">
          <TextInput
            value={form.text}
            onChange={set("text")}
            placeholder="e.g. हल्दीघाटी"
            disabled={busy}
          />
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Position">
            <Select
              value={form.text_position}
              onChange={set("text_position")}
              options={opt.text_positions}
              disabled={busy || !form.text.trim()}
            />
          </Field>
          <Field label="Color">
            <input
              type="color"
              value={form.text_color}
              onChange={(e) => set("text_color")(e.target.value)}
              disabled={busy || !form.text.trim()}
              className="h-10 w-full cursor-pointer rounded-md border border-ink-700 bg-ink-850 disabled:opacity-50"
            />
          </Field>
          <Field label="Size" hint={`${form.text_size}px`}>
            <Slider
              value={form.text_size}
              onChange={set("text_size")}
              min={24}
              max={140}
              step={2}
              disabled={busy || !form.text.trim()}
            />
          </Field>
          <Field label="Start" hint={`${form.text_start.toFixed(1)}s`}>
            <Slider
              value={form.text_start}
              onChange={set("text_start")}
              min={0}
              max={Math.max(0, form.duration - 0.5)}
              step={0.1}
              disabled={busy || !form.text.trim()}
            />
          </Field>
        </div>
      </Section>

      <Section title="Audio">
        <Field label="SFX">
          <Select
            value={form.sfx}
            onChange={set("sfx")}
            options={["", ...opt.sfx]}
            labels={{ "": "— none —" }}
            disabled={busy}
          />
        </Field>
        {form.sfx && (
          <div className="grid grid-cols-2 gap-4">
            <Field label="Trigger at" hint={`${form.sfx_at.toFixed(1)}s`}>
              <Slider
                value={form.sfx_at}
                onChange={set("sfx_at")}
                min={0}
                max={form.duration}
                step={0.1}
                disabled={busy}
              />
            </Field>
            <Field label="Volume" hint={form.sfx_volume.toFixed(2)}>
              <Slider
                value={form.sfx_volume}
                onChange={set("sfx_volume")}
                min={0}
                max={1.5}
                step={0.05}
                disabled={busy}
              />
            </Field>
          </div>
        )}
        <Field label="Background music">
          <Select
            value={form.music}
            onChange={set("music")}
            options={["", ...opt.music]}
            labels={{ "": "— none —" }}
            disabled={busy}
          />
        </Field>
        {form.music && (
          <Field label="Music volume" hint={form.music_volume.toFixed(2)}>
            <Slider
              value={form.music_volume}
              onChange={set("music_volume")}
              min={0}
              max={0.5}
              step={0.02}
              disabled={busy}
            />
          </Field>
        )}
      </Section>

      <Section title="Visual effects">
        <Field label="Overlay">
          <Select
            value={form.overlay}
            onChange={set("overlay")}
            options={["", ...opt.overlays]}
            labels={{ "": "— none —" }}
            disabled={busy}
          />
        </Field>
        {form.overlay && (
          <Field label="Overlay opacity" hint={form.overlay_opacity.toFixed(2)}>
            <Slider
              value={form.overlay_opacity}
              onChange={set("overlay_opacity")}
              min={0}
              max={1}
              step={0.05}
              disabled={busy}
            />
          </Field>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Toggle
            label="Letterbox"
            hint="2.40:1 bars"
            value={form.letterbox}
            onChange={set("letterbox")}
          />
          <Toggle
            label="Watermark"
            hint="bottom right"
            value={form.watermark}
            onChange={set("watermark")}
          />
        </div>
      </Section>
    </div>
  );
}

interface SectionProps {
  title: string;
  children: React.ReactNode;
}
function Section({ title, children }: SectionProps) {
  return (
    <fieldset className="rounded-2xl border border-ink-700/70 bg-ink-900/40 p-4 backdrop-blur-sm">
      <legend className="px-2 text-xs font-semibold uppercase tracking-wider text-accent-dim">
        {title}
      </legend>
      <div className="flex flex-col gap-4">{children}</div>
    </fieldset>
  );
}
