export type Quality = "draft" | "final";
export type Speed = 0.5 | 1.0 | 2.0;

export interface Options {
  shots: string[];
  looks: string[];
  look_descriptions: Record<string, string>;
  aspects: string[];
  qualities: Quality[];
  speeds: Speed[];
  text_positions: string[];
  sfx: string[];
  music: string[];
  overlays: string[];
}

export interface ClipForm {
  // Core
  shot: string;
  look: string;
  duration: number;
  aspect: string;
  quality: Quality;
  vignette: number | null;     // null = use look default
  speed: Speed;

  // Add-ons
  text: string;
  text_position: string;
  text_size: number;
  text_color: string;
  text_start: number;
  text_end: number | null;

  sfx: string;
  sfx_at: number;
  sfx_volume: number;

  music: string;
  music_volume: number;

  overlay: string;
  overlay_opacity: number;
  overlay_blend: string;

  letterbox: boolean;
  watermark: boolean;
}

export interface MagicPreset {
  shot?: string;
  look?: string;
  vignette?: number;
  speed?: number;
  overlay?: string | null;
  letterbox?: boolean;
  duration?: number;
}
