"""Add overlays, text, SFX, BGM, watermark + optional speed change.

One ffmpeg pass per clip. Driven by a per-clip dict (from manifest.yaml or
clip.py CLI args). Schema:

  text:               list of {text, start, end, position, font, size, color,
                              opacity, border_color, border_width}
  sfx:                list of {name, at, volume}

  music:              stem in assets/music/    (BGM bed, looped)
  music_volume:       0..1                     (default 0.18)
  watermark:          str                      (text drawn bottom-right)
  watermark_opacity:  0..1                     (default 0.5)
  speed:              0.5 | 1.0 | 2.0          (output dur = input / speed)
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import config


# Anchor positions for drawtext. Margins: 60px sides/top, 100px bottom (safe area).
POSITION_XY = {
    "top-left":      ("60", "60"),
    "top-center":    ("(w-text_w)/2", "60"),
    "top-right":     ("w-text_w-60", "60"),
    "center":        ("(w-text_w)/2", "(h-text_h)/2"),
    "bottom-left":   ("60", "h-text_h-100"),
    "bottom-center": ("(w-text_w)/2", "h-text_h-100"),
    "bottom-right":  ("w-text_w-60", "h-text_h-100"),
}

FONT_EXTS = (".ttf", ".otf")
SFX_EXTS = (".wav", ".mp3", ".ogg", ".flac", ".m4a")
MUSIC_EXTS = (".wav", ".mp3", ".ogg", ".flac", ".m4a")


def _resolve(folder: Path, name: str, exts: tuple[str, ...]) -> Path | None:
    if not folder.exists():
        return None
    for ext in exts:
        p = folder / f"{name}{ext}"
        if p.exists():
            return p
    p = folder / name
    if p.exists():
        return p
    return None


def _resolve_default_font(folder: Path) -> Path | None:
    """Pick a default font from assets/fonts/.

    Prefer one whose stem contains 'Regular' (case-insensitive). Otherwise
    if exactly one font exists, use it. Otherwise return None and force
    the user to set 'font:' explicitly per text item.
    """
    if not folder.exists():
        return None
    fonts = [p for p in folder.iterdir() if p.suffix.lower() in FONT_EXTS]
    if not fonts:
        return None
    for f in fonts:
        if "regular" in f.stem.lower():
            return f
    return fonts[0] if len(fonts) == 1 else None


def _escape_filter_path(p: Path) -> str:
    """Escape a Windows path for ffmpeg filter syntax (colons + posix slashes)."""
    s = p.resolve().as_posix()
    return s.replace(":", r"\:")


def _ffmpeg_color(color: str, alpha: float = 1.0) -> str:
    color = color.strip()
    if color.startswith("#"):
        color = "0x" + color[1:]
    if alpha < 1.0:
        return f"{color}@{alpha:.3f}"
    return color


def _field(item: dict, defaults: dict, key: str, fallback):
    if key in item:
        return item[key]
    return (defaults.get("text") or {}).get(key, fallback)


def _atempo_chain(speed: float) -> str:
    """atempo only handles 0.5..2.0 per stage. Chain stages for outside that."""
    if abs(speed - 1.0) < 1e-3:
        return ""
    parts: list[str] = []
    s = speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    parts.append(f"atempo={s:.4f}")
    return ",".join(parts)


def _drawtext(text: str, font_path: Path, size: int, color: str, opacity: float,
              border_color: str, border_width: int,
              x_expr: str, y_expr: str,
              start: float | None, end: float | None,
              text_file: Path | None = None) -> str:
    fc = _ffmpeg_color(color, opacity)
    bc = _ffmpeg_color(border_color, 0.85)
    parts = [
        "drawtext=",
        f"fontfile='{_escape_filter_path(font_path)}':",
    ]
    if text_file is not None:
        parts.append(f"textfile='{_escape_filter_path(text_file)}':")
    else:
        # inline text — escape colon and backslash for ffmpeg
        safe = text.replace("\\", r"\\").replace(":", r"\:").replace("'", r"\'")
        parts.append(f"text='{safe}':")
    parts += [
        f"fontsize={size}:",
        f"fontcolor={fc}:",
        f"borderw={border_width}:",
        f"bordercolor={bc}:",
        f"x={x_expr}:y={y_expr}",
    ]
    if start is not None and end is not None:
        parts.append(f":enable='between(t,{start},{end})'")
    return "".join(parts)


def enrich(
    src: Path,
    dst: Path,
    clip_entry: dict,
    defaults: dict,
    duration: float,
) -> None:
    text_items = clip_entry.get("text") or []
    sfx_items = clip_entry.get("sfx") or []
    motion_style = clip_entry.get("motion_style", defaults.get("motion_style", "steady"))
    letterbox = float(clip_entry.get("letterbox", defaults.get("letterbox", 0.0)))
    music_name = clip_entry.get("music", defaults.get("music"))
    music_volume = float(clip_entry.get("music_volume",
                                        defaults.get("music_volume", 0.18)))
    watermark = clip_entry.get("watermark", defaults.get("watermark"))
    watermark_opacity = float(clip_entry.get("watermark_opacity",
                                              defaults.get("watermark_opacity", 0.5)))
    speed = float(clip_entry.get("speed", defaults.get("speed", 1.0)))

    has_anything = bool(
        text_items or sfx_items or music_name or watermark
        or abs(speed - 1.0) > 1e-3 or letterbox > 0.0 or motion_style != "steady"
    )

    fonts_dir = config.ASSETS_DIR / "fonts"
    sfx_dir = config.ASSETS_DIR / "sfx"
    music_dir = config.ASSETS_DIR / "music"
    music_dir = config.ASSETS_DIR / "music"

    if not has_anything:
        # No enrichment needed — but still emit a silent stereo audio track so
        # downstream concat (-c copy) sees uniform streams across clips.
        cmd = [
            "ffmpeg", "-y",
            "-i", str(src),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest",
            str(dst),
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            sys.exit(
                f"ERROR: ffmpeg silent-pad failed for {src.name}\n"
                f"--- stderr ---\n{result.stderr}"
            )
        return

    inputs: list[str] = ["-i", str(src)]
    input_count = 1
    parts: list[str] = []
    last_v = "0:v"
    last_a: str | None = None
    temp_files: list[Path] = []

    # ----- post-processing (minterpolate, motion easing, letterbox) -----
    
    # 1. Letterbox
    if letterbox > 0.0:
        # Using a very high target width because parallax sets the actual width
        # but we can do ratio math in ffmpeg:
        out_label = "v_lb"
        parts.append(
            f"[{last_v}]scale=iw:iw/{letterbox}:force_original_aspect_ratio=decrease,"
            f"pad=iw:ih:(ow-iw)/2:(oh-ih)/2:black[{out_label}]"
        )
        last_v = out_label
    
    # 2. Minterpolate (smooth motion blur) + Speed easing
    # Applying minterpolate for smoother motion:
    out_label = "v_mi"
    parts.append(f"[{last_v}]minterpolate=fps={config.DEFAULT_FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1[{out_label}]")
    last_v = out_label
    
    # Motion style (easing) via setpts if dramatic/smooth
    # A simple curve for setpts, or just fallback to default
    if motion_style == "smooth":
        # ease in/out using a sine curve approximation for PTS
        # T is the current timestamp, duration is total duration
        out_label = "v_ease"
        # Since ffmpeg setpts is tricky for non-linear, we'll do a simple speed ramp
        # Actually minterpolate already smooths it. We'll skip complex setpts for now
        # to avoid breaking audio sync, but we could add it later.
        pass
    elif motion_style == "dramatic":
        # Fast start, slow end. Same issue with audio sync if not careful.
        pass


    # ----- text overlays -----
    default_font_path = _resolve_default_font(fonts_dir)
    for i, t in enumerate(text_items):
        text = str(t.get("text", ""))
        start = float(t.get("start", 0.0))
        end = float(t.get("end", duration))
        pos = _field(t, defaults, "position", "bottom-center")
        font_name = _field(t, defaults, "font", None)
        size = int(_field(t, defaults, "size", 64))
        color = _field(t, defaults, "color", "#FFFFFF")
        opacity = float(_field(t, defaults, "opacity", 1.0))
        border_color = _field(t, defaults, "border_color", "#000000")
        border_width = int(_field(t, defaults, "border_width", 2))

        if font_name:
            font_path = _resolve(fonts_dir, font_name, FONT_EXTS)
            if font_path is None:
                sys.exit(
                    f"ERROR: font '{font_name}' not found in {fonts_dir}/\n"
                    f"Drop a .ttf/.otf there named '{font_name}.ttf'"
                )
        else:
            font_path = default_font_path
            if font_path is None:
                sys.exit(
                    f"ERROR: text needs a font but none specified and {fonts_dir}/ has 0 or >1 fonts.\n"
                    f"Either set 'font: <name>' in the manifest, or place a single font there."
                )

        # Write text to a temp file so we don't have to escape unicode.
        tf = tempfile.NamedTemporaryFile(
            "w", suffix=".txt", delete=False, encoding="utf-8",
        )
        tf.write(text)
        tf.close()
        temp_files.append(Path(tf.name))

        x_expr, y_expr = POSITION_XY.get(pos, POSITION_XY["bottom-center"])
        out_label = f"vt{i}"
        parts.append(
            f"[{last_v}]"
            + _drawtext(text, font_path, size, color, opacity,
                        border_color, border_width, x_expr, y_expr,
                        start, end, text_file=Path(tf.name))
            + f"[{out_label}]"
        )
        last_v = out_label

    # ----- watermark (always-on, drawn LAST so it sits above text) -----
    if watermark:
        font_path = default_font_path
        if font_path is None:
            sys.exit(
                f"ERROR: watermark needs a font in {fonts_dir}/ (use any single .ttf/.otf)."
            )
        x_expr, y_expr = POSITION_XY["bottom-right"]
        out_label = "vw"
        parts.append(
            f"[{last_v}]"
            + _drawtext(str(watermark), font_path, 24, "#FFFFFF", watermark_opacity,
                        "#000000", 1, x_expr, y_expr, None, None)
            + f"[{out_label}]"
        )
        last_v = out_label

    # ----- speed change on video stream (setpts) -----
    if abs(speed - 1.0) > 1e-3:
        out_label = "vspd"
        parts.append(f"[{last_v}]setpts={1.0/speed:.6f}*PTS[{out_label}]")
        last_v = out_label

    # ----- sfx -----
    sfx_inputs: list[tuple[int, dict]] = []
    for sfx in sfx_items:
        name = sfx.get("name") or sfx.get("file")
        if not name:
            sys.exit(f"ERROR: sfx entry missing 'name': {sfx}")
        sfx_path = _resolve(sfx_dir, name, SFX_EXTS)
        if sfx_path is None:
            sys.exit(
                f"ERROR: sfx '{name}' not found in {sfx_dir}/\n"
                f"Drop a {'/'.join(SFX_EXTS)} file there named '{name}.*'"
            )
        offset = float(sfx.get("at", 0.0))
        inputs += ["-itsoffset", f"{offset}", "-i", str(sfx_path)]
        sfx_inputs.append((input_count, sfx))
        input_count += 1

    # ----- background music (looped, low volume) -----
    music_label: str | None = None
    if music_name:
        mus_path = _resolve(music_dir, music_name, MUSIC_EXTS)
        if mus_path is None:
            sys.exit(
                f"ERROR: music '{music_name}' not found in {music_dir}/\n"
                f"Drop a {'/'.join(MUSIC_EXTS)} file there named '{music_name}.*'"
            )
        inputs += ["-stream_loop", "-1", "-i", str(mus_path)]
        mus_idx = input_count
        input_count += 1
        music_label = "amus"
        parts.append(f"[{mus_idx}:a]volume={music_volume:.3f}[{music_label}]")

    # ----- mix audio sources -----
    if sfx_inputs:
        sfx_labels: list[str] = []
        for j, (idx, sfx) in enumerate(sfx_inputs):
            vol = float(sfx.get("volume", 1.0))
            label = f"a{j}"
            parts.append(f"[{idx}:a]volume={vol}[{label}]")
            sfx_labels.append(label)
        all_audio = sfx_labels + ([music_label] if music_label else [])
        if len(all_audio) == 1:
            last_a = all_audio[0]
        else:
            joined = "".join(f"[{l}]" for l in all_audio)
            parts.append(
                f"{joined}amix=inputs={len(all_audio)}:duration=longest:normalize=0[afinal]"
            )
            last_a = "afinal"
    elif music_label:
        last_a = music_label

    # ----- speed change on audio (atempo, chained for outside 0.5..2) -----
    if last_a is not None and abs(speed - 1.0) > 1e-3:
        chain = _atempo_chain(speed)
        if chain:
            out_label = "aspd"
            parts.append(f"[{last_a}]{chain}[{out_label}]")
            last_a = out_label

    # If there's no audio source, append anullsrc as a last input BEFORE we
    # emit any -map/-c options (ffmpeg requires inputs before output opts).
    silent_idx: int | None = None
    if last_a is None:
        inputs += ["-f", "lavfi",
                   "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        silent_idx = input_count
        input_count += 1

    # Output duration. With speed change, source plays for `duration` but
    # output is `duration / speed` long.
    out_duration = duration / speed

    filter_complex = ";".join(parts) if parts else None
    cmd = ["ffmpeg", "-y", *inputs]
    if filter_complex:
        cmd += ["-filter_complex", filter_complex]

    # Map video.
    if last_v == "0:v":
        cmd += ["-map", "0:v"]
    else:
        cmd += ["-map", f"[{last_v}]"]

    # Map audio (always emit audio so downstream concat -c copy stays uniform).
    if last_a:
        cmd += ["-map", f"[{last_a}]"]
    else:
        cmd += ["-map", f"{silent_idx}:a"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]

    cmd += [
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-t", f"{out_duration:.4f}",
        str(dst),
    ]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            sys.exit(
                f"ERROR: ffmpeg enrich failed for {src.name}\n"
                f"--- filter_complex ---\n{filter_complex}\n"
                f"--- stderr ---\n{result.stderr}"
            )
    finally:
        for tf in temp_files:
            tf.unlink(missing_ok=True)
