"""FFmpeg assembly engine — stitches clips with transitions, voiceover, BGM, and SFX.

This is the final stage that produces the output video:
1. Stitch clips with crossfade transitions (or simple concat as fallback)
2. Overlay the voiceover MP3 (aligned to clips)
3. Mix BGM with sidechain ducking under voiceover
4. Place SFX at exact timestamps
5. Final encode to H.264 + AAC
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

# Map audio_plan transition names → valid FFmpeg xfade transition names.
# See: https://ffmpeg.org/ffmpeg-filters.html#xfade
_XFADE_MAP: dict[str, str | None] = {
    "crossfade": "fade",
    "fade": "fade",
    "fade_to_black": "fade",
    "dissolve": "dissolve",
    "wipeleft": "wipeleft",
    "wiperight": "wiperight",
    "none": None,       # no transition — hard cut
    "cut": None,        # hard cut
    "silence_gap": None,  # handled at concat level, not xfade
}


def _run_ffmpeg(cmd: list[str], label: str = "ffmpeg") -> None:
    """Run an ffmpeg command, raise on failure."""
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"{label} failed:\n{result.stderr[-2000:]}"
        )


def stitch_with_transitions(
    clip_paths: list[str],
    output: str | Path,
    transitions: list[dict] | None = None,
    default_transition: str = "fade",
    default_duration: float = 0.75,
) -> Path:
    """Concatenate clips into a single video.

    For large numbers of clips (>10), uses simple concat (copy) for speed
    and reliability. For small numbers, attempts chained xfade transitions.
    """
    output = Path(output)
    clips = [Path(p) for p in clip_paths]

    if len(clips) == 0:
        raise ValueError("No clips to stitch")
    if len(clips) == 1:
        import shutil
        shutil.copy2(clips[0], output)
        return output

    # For many clips (like 86), chained xfade is extremely expensive and
    # fragile. Use simple concat demuxer (stream copy) instead.
    if len(clips) > 10:
        print(f"    Using fast concat for {len(clips)} clips...")
        return _concat_simple(clips, output)

    # For small number of clips, try xfade transitions
    try:
        return _stitch_xfade(clips, output, transitions, default_transition, default_duration)
    except RuntimeError as e:
        print(f"    xfade failed, falling back to simple concat: {e}")
        return _concat_simple(clips, output)


def _concat_simple(clips: list[Path], output: Path) -> Path:
    """Robust concat using MPEG-TS intermediate (fixes frozen frames and timestamp drift)."""
    ts_dir = Path(tempfile.mkdtemp(prefix="ts_clips_"))
    try:
        list_file = ts_dir / "list.txt"
        with list_file.open("w", encoding="utf-8") as f:
            for i, c in enumerate(clips):
                ts_path = ts_dir / f"{i:04d}.ts"
                cmd = [
                    "ffmpeg", "-y", "-v", "error", "-i", str(c),
                    "-c:v", "copy", "-an", "-bsf:v", "h264_mp4toannexb",
                    "-f", "mpegts", str(ts_path)
                ]
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode != 0:
                    raise RuntimeError(f"TS conversion failed for {c}:\n{result.stderr}")
                f.write(f"file '{ts_path.resolve().as_posix()}'\n")
        
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-c:v", "copy",
            str(output),
        ]
        _run_ffmpeg(cmd, "concat_simple")
    finally:
        import shutil
        shutil.rmtree(ts_dir, ignore_errors=True)
    return output


def _stitch_xfade(
    clips: list[Path],
    output: Path,
    transitions: list[dict] | None,
    default_transition: str,
    default_duration: float,
) -> Path:
    """Stitch clips using chained xfade filters (for small clip counts)."""
    inputs: list[str] = []
    for c in clips:
        inputs.extend(["-i", str(c)])

    durations = [_get_duration(c) for c in clips]

    filter_parts: list[str] = []

    def get_transition(idx: int) -> tuple[str | None, float]:
        """Return (ffmpeg_xfade_name_or_None, duration)."""
        raw_type = default_transition
        dur = default_duration
        if transitions and idx < len(transitions):
            t = transitions[idx]
            raw_type = t.get("type", default_transition) or default_transition
            dur = t.get("duration", default_duration)
        # Map to valid FFmpeg xfade name (or None for hard cut)
        mapped = _XFADE_MAP.get(raw_type, "fade")
        return mapped, dur

    trans_type, td = get_transition(0)
    # If first transition is None (hard cut), use zero-duration
    if trans_type is None:
        td = 0
    offset = max(0, durations[0] - td)

    if len(clips) == 2:
        if trans_type:
            filter_parts.append(
                f"[0:v][1:v]xfade=transition={trans_type}:duration={td}:offset={offset:.3f}[vout]"
            )
        else:
            # Hard cut — just concat
            return _concat_simple(clips, output)
        last_v = "vout"
    else:
        # First transition
        if trans_type:
            filter_parts.append(
                f"[0:v][1:v]xfade=transition={trans_type}:duration={td}:offset={offset:.3f}[v1]"
            )
        else:
            filter_parts.append(
                f"[0:v][1:v]xfade=transition=fade:duration=0.001:offset={durations[0]:.3f}[v1]"
            )
        accumulated = offset + durations[1] - td

        for i in range(2, len(clips)):
            trans_type, td = get_transition(i - 1)
            if trans_type is None:
                trans_type = "fade"
                td = 0.001  # near-instant cut

            in_label = f"v{i-1}"
            out_label = f"v{i}" if i < len(clips) - 1 else "vout"
            filter_parts.append(
                f"[{in_label}][{i}:v]xfade=transition={trans_type}:"
                f"duration={td}:offset={accumulated:.3f}[{out_label}]"
            )
            if i < len(clips) - 1:
                accumulated += durations[i] - td

        last_v = "vout"

    filter_complex = ";".join(filter_parts)

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", f"[{last_v}]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        str(output),
    ]
    _run_ffmpeg(cmd, "stitch_xfade")
    return output


def mix_audio(
    video_path: str | Path,
    voiceover_path: str | Path,
    bgm_segments: list[dict],
    sfx_placements: list[dict],
    output: str | Path,
    assets_dir: str | Path,
    duck_threshold: float = 0.03,
    duck_ratio: float = 4,
    vo_volume: float = 1.0,
) -> Path:
    """Mix voiceover, BGM (with ducking), and SFX onto the video.

    Args:
        video_path: Stitched video (video only or with silent audio)
        voiceover_path: The big voiceover MP3
        bgm_segments: [{bgm, start, end, volume_db}, ...]
        sfx_placements: [{name, global_at, volume}, ...]
        output: Final output path
        assets_dir: Path to assets/ directory
        duck_threshold: Sidechain compress threshold
        duck_ratio: Sidechain compress ratio
    """
    output = Path(output)
    assets_dir = Path(assets_dir)
    audio_exts = (".mp3", ".wav", ".ogg", ".flac", ".m4a")
    video_duration = _get_required_duration(video_path, "stitched video")
    voiceover_duration = _get_required_duration(voiceover_path, "voiceover")

    if video_duration + 1.0 < voiceover_duration:
        raise RuntimeError(
            "Stitched video is shorter than the voiceover "
            f"({video_duration:.2f}s video vs {voiceover_duration:.2f}s voiceover). "
            "Re-render clips from the repaired alignment before assembly."
        )

    inputs = ["-i", str(video_path), "-i", str(voiceover_path)]
    input_count = 2  # 0=video, 1=voiceover

    filter_parts: list[str] = []

    # ── Prepare voiceover ──
    if bgm_segments:
        # Split voiceover for use as sidechain + mix
        filter_parts.append(f"[1:a]volume={vo_volume:.3f},asplit=2[vo][sc]")
    else:
        filter_parts.append(f"[1:a]volume={vo_volume:.3f}[vo]")

    # ── Prepare BGM tracks ──
    bgm_labels: list[str] = []
    if bgm_segments:
        # Deduplicate BGM tracks and add as inputs
        bgm_tracks: dict[str, int] = {}
        for seg in bgm_segments:
            bgm_name = seg.get("bgm", "")
            if not bgm_name or bgm_name in bgm_tracks:
                continue
            bgm_path = _find_audio(assets_dir / "music", bgm_name, audio_exts)
            if bgm_path:
                inputs.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
                bgm_tracks[bgm_name] = input_count
                input_count += 1

        # For each BGM segment, trim and volume-adjust
        for i, seg in enumerate(bgm_segments):
            bgm_name = seg.get("bgm", "")
            if bgm_name not in bgm_tracks:
                continue
            idx = bgm_tracks[bgm_name]
            start = seg.get("start", 0)
            end = seg.get("end", 9999)
            vol_db = seg.get("volume_db", -22)
            # Convert dB to linear: 10^(dB/20)
            vol_linear = 10 ** (vol_db / 20)
            label = f"bgm{i}"

            filter_parts.append(
                f"[{idx}:a]atrim=0:{end-start},asetpts=PTS-STARTPTS,"
                f"adelay={int(start*1000)}|{int(start*1000)},"
                f"volume={vol_linear:.4f}[{label}]"
            )
            bgm_labels.append(label)

    # Mix all BGM segments together
    if len(bgm_labels) > 1:
        joined = "".join(f"[{l}]" for l in bgm_labels)
        filter_parts.append(
            f"{joined}amix=inputs={len(bgm_labels)}:duration=longest:normalize=0[bgm_mix]"
        )
        bgm_out = "bgm_mix"
    elif len(bgm_labels) == 1:
        bgm_out = bgm_labels[0]
    else:
        bgm_out = None

    # ── Sidechain compress BGM under voiceover ──
    if bgm_out:
        filter_parts.append(
            f"[{bgm_out}][sc]sidechaincompress="
            f"threshold={duck_threshold}:ratio={duck_ratio}:"
            f"attack=200:release=1000[bgm_ducked]"
        )
        bgm_final = "bgm_ducked"
    else:
        bgm_final = None

    # ── SFX ──
    sfx_labels: list[str] = []
    for i, sfx in enumerate(sfx_placements):
        sfx_name = sfx.get("name", "")
        sfx_path = _find_audio(assets_dir / "sfx", sfx_name, audio_exts)
        if not sfx_path:
            continue
        offset = sfx.get("global_at", 0.0)
        volume = sfx.get("volume", 0.7)

        inputs.extend(["-i", str(sfx_path)])
        label = f"sfx{i}"
        filter_parts.append(
            f"[{input_count}:a]adelay={int(offset*1000)}|{int(offset*1000)},"
            f"volume={volume:.3f}[{label}]"
        )
        sfx_labels.append(label)
        input_count += 1

    # ── Final mix: voiceover + ducked BGM + SFX ──
    all_audio = ["vo"]
    if bgm_final:
        all_audio.append(bgm_final)
    all_audio.extend(sfx_labels)

    if len(all_audio) == 1:
        final_audio = all_audio[0]
    else:
        joined = "".join(f"[{l}]" for l in all_audio)
        filter_parts.append(
            f"{joined}amix=inputs={len(all_audio)}:duration=longest:normalize=0[aout]"
        )
        final_audio = "aout"

    # ── Build ffmpeg command ──
    filter_complex = ";".join(filter_parts)

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "0:v",
        "-map", f"[{final_audio}]",
        "-c:v", "copy",  # Video is already encoded, just copy
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{voiceover_duration:.3f}",
        str(output),
    ]
    _run_ffmpeg(cmd, "mix_audio")
    return output


def _get_duration(video: Path) -> float:
    """Get video duration in seconds via ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 8.0  # fallback


def _get_required_duration(media: str | Path, label: str) -> float:
    """Get media duration and fail loudly if ffprobe cannot read it."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(media),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"Cannot read {label} duration: {result.stderr.strip()}")
    try:
        return float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(f"Cannot parse {label} duration: {result.stdout!r}") from exc


def _find_audio(directory: Path, name: str, exts: tuple[str, ...]) -> Path | None:
    """Find an audio file by stem name in a directory."""
    if not directory.exists():
        return None
    for ext in exts:
        p = directory / f"{name}{ext}"
        if p.exists():
            return p
    # Try exact name
    p = directory / name
    if p.exists():
        return p
    return None
