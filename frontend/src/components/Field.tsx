import type { ReactNode } from "react";

interface FieldProps {
  label: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}

export function Field({ label, hint, children, className }: FieldProps) {
  return (
    <label className={`block ${className ?? ""}`}>
      <div className="mb-1.5 flex items-baseline justify-between">
        <span className="text-sm font-medium text-accent-glow/90">{label}</span>
        {hint && (
          <span className="font-mono text-xs text-ink-glow/40">{hint}</span>
        )}
      </div>
      {children}
    </label>
  );
}

interface SelectProps<T extends string> {
  value: T;
  onChange: (v: T) => void;
  options: ReadonlyArray<T>;
  labels?: Record<string, string>;
  disabled?: boolean;
}

export function Select<T extends string>({
  value,
  onChange,
  options,
  labels,
  disabled,
}: SelectProps<T>) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value as T)}
      disabled={disabled}
      className="w-full rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-sm text-ink-glow shadow-inner focus:border-accent focus:outline-none disabled:opacity-50"
    >
      {options.map((o) => (
        <option key={o} value={o}>
          {labels?.[o] ?? o}
        </option>
      ))}
    </select>
  );
}

interface SliderProps {
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  step: number;
  disabled?: boolean;
}

export function Slider({ value, onChange, min, max, step, disabled }: SliderProps) {
  return (
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(parseFloat(e.target.value))}
      disabled={disabled}
      className="w-full"
    />
  );
}

interface TextProps {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  disabled?: boolean;
}

export function TextInput({ value, onChange, placeholder, disabled }: TextProps) {
  return (
    <input
      type="text"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      disabled={disabled}
      className="w-full rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-sm text-ink-glow placeholder-ink-glow/30 shadow-inner focus:border-accent focus:outline-none disabled:opacity-50"
    />
  );
}

interface ToggleProps {
  value: boolean;
  onChange: (v: boolean) => void;
  label: string;
  hint?: string;
}

export function Toggle({ value, onChange, label, hint }: ToggleProps) {
  return (
    <button
      type="button"
      onClick={() => onChange(!value)}
      className={[
        "flex w-full items-center justify-between rounded-md border px-3 py-2 text-left text-sm transition-colors",
        value
          ? "border-accent/60 bg-accent/10 text-accent-glow"
          : "border-ink-700 bg-ink-850 text-ink-glow/70 hover:border-ink-600",
      ].join(" ")}
    >
      <span>
        <span className="font-medium">{label}</span>
        {hint && <span className="ml-2 text-xs text-ink-glow/40">{hint}</span>}
      </span>
      <span
        className={[
          "h-4 w-7 rounded-full transition-colors",
          value ? "bg-accent" : "bg-ink-700",
        ].join(" ")}
      >
        <span
          className={[
            "block h-4 w-4 rounded-full bg-ink-glow transition-transform",
            value ? "translate-x-3" : "translate-x-0",
          ].join(" ")}
        />
      </span>
    </button>
  );
}
