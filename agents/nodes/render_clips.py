"""Render Clips node — creates parallax videos from images using the existing pipeline.

For each scene, this node:
1. Finds the corresponding image in the project's images/ folder
2. Applies the parallax effect (shot, intensity, depth) from scene_configs
3. Color grades with the specified look
4. Adds overlay if specified
5. Uses the aligned duration from WhisperX

This node reuses the existing parallax.py, overlay.py, and enrich.py modules.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tqdm import tqdm


def _probe_duration(path: Path) -> float | None:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        return None
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def _clip_scene_id(path: str | Path) -> int:
    try:
        return int(Path(path).stem.split("_", 1)[0])
    except (ValueError, IndexError):
        return 10**9


def _resolve_duration(scene_id: int, cfg: dict, duration_map: dict[int, float]) -> float:
    aligned_dur = duration_map.get(scene_id)
    config_dur = cfg.get("duration", 8.0)
    if aligned_dur is not None and aligned_dur >= 1.0:
        duration = aligned_dur
    else:
        duration = config_dur
    return max(1.0, float(duration or 8.0))


def render_clips_node(state: dict) -> dict:
    """LangGraph node: render parallax video clips from images."""
    project_dir = Path(state.get("project_dir", "."))
    images_dir = project_dir / "images"
    clips_dir = project_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    scene_configs = state.get("scene_configs", [])
    aligned_scenes = state.get("aligned_scenes", [])
    aspect = state.get("aspect", "16:9")
    quality = state.get("quality", "final")

    if not scene_configs:
        return {"errors": state.get("errors", []) + ["No scene configs to render"]}

    # Build duration map from alignment
    duration_map: dict[int, float] = {}
    for a in aligned_scenes:
        duration_map[a["scene_id"]] = a.get("aligned_duration", 8.0)

    # Import pipeline components (delayed to avoid import issues)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    import config as pipeline_config
    from parallax import render_parallax
    from enrich import enrich

    # Resolve dimensions
    width = pipeline_config.ASPECTS[aspect]["width"]
    height = pipeline_config.ASPECTS[aspect]["height"]
    fps = pipeline_config.DEFAULT_FPS
    depth_model = pipeline_config.DEFAULT_DEPTH_MODEL

    if quality == "draft":
        width //= 2
        height //= 2
        fps = 24
        depth_model = "small"
    width -= width % 2
    height -= height % 2

    print("  Rendering parallax video clips...")
    print(f"    Resolution: {width}x{height} @ {fps}fps")
    print(f"    Quality: {quality}")
    print(f"    Clips to render: {len(scene_configs)}")
    print()

    clip_paths: list[str] = []
    errors = list(state.get("errors", []))

    pbar = tqdm(
        total=len(scene_configs),
        desc="Rendering",
        unit="clip",
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]",
        colour="green",
    )

    for cfg in scene_configs:
        scene_id = cfg.get("scene_id", 0)
        filename = cfg.get("image_filename", cfg.get("filename", ""))
        shot = cfg.get("shot", "push")
        motion_style = cfg.get("motion_style", "smooth")
        intensity = cfg.get("intensity", 1.2)
        depth = cfg.get("depth", 0.4)

        # Duration from alignment (corrected) or config (original).
        duration = _resolve_duration(scene_id, cfg, duration_map)

        # Find image
        image_path = images_dir / filename
        if not image_path.exists():
            # Try common extensions
            found = False
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                alt = images_dir / (Path(filename).stem + ext)
                if alt.exists():
                    image_path = alt
                    found = True
                    break
            if not found:
                errors.append(f"Image not found: {filename}")
                pbar.update(1)
                continue

        stem = f"{scene_id:03d}_{image_path.stem}"
        raw = clips_dir / f".{stem}_raw.mp4"
        graded = clips_dir / f".{stem}_graded.mp4"
        final = clips_dir / f"{stem}.mp4"

        pbar.set_postfix_str(f"{image_path.name[:20]} → {shot}")

        # Create a hash of the render parameters to know if we need to re-render.
        # image_mtime is in here so replacing the source image (same filename,
        # new content) forces a re-render even when no other config changes.
        import hashlib
        import json
        try:
            image_mtime = round(image_path.stat().st_mtime, 3)
        except OSError:
            image_mtime = 0.0
        config_hash_dict = {
            "shot": shot,
            "motion_style": motion_style,
            "intensity": intensity,
            "depth": depth,
            "duration": round(duration, 2),
            "quality": quality,
            "image_mtime": image_mtime,
        }
        config_hash_str = json.dumps(config_hash_dict, sort_keys=True)
        config_hash = hashlib.md5(config_hash_str.encode()).hexdigest()
        hash_file = final.with_suffix(".hash")

        needs_render = True
        if final.exists() and hash_file.exists():
            existing_hash = hash_file.read_text().strip()
            if existing_hash == config_hash:
                existing_duration = _probe_duration(final)
                if existing_duration is not None and abs(existing_duration - duration) <= 0.35:
                    needs_render = False

        if not needs_render:
            clip_paths.append(str(final))
            pbar.update(1)
            continue

        pbar.write(
            f"  Re-rendering scene {scene_id} due to config or duration change."
        )
        final.unlink(missing_ok=True)

        try:
            # Step 1: Parallax
            shot_recipe = pipeline_config.SHOT_BY_NAME.get(
                shot, pipeline_config.SHOT_RECIPES[0]
            )
            recipe_args = list(shot_recipe["args"])
            _replace_flag(recipe_args, "--intensity", str(intensity))
            _replace_flag(recipe_args, "--depth", str(depth))
            custom_recipe = {"name": shot_recipe["name"], "args": recipe_args}

            saved = pipeline_config.SHOT_RECIPES, pipeline_config.VERTIGO_EVERY
            pipeline_config.SHOT_RECIPES = [custom_recipe]
            pipeline_config.VERTIGO_EVERY = 10**9
            try:
                render_parallax(
                    image_path, raw, aspect, duration, fps,
                    shot_index=0, width=width, height=height,
                    depth_model=depth_model,
                )
            finally:
                pipeline_config.SHOT_RECIPES, pipeline_config.VERTIGO_EVERY = saved

            # Step 2: Enrich (post-processing: motion, minterpolate, etc)
            clip_entry: dict = {"motion_style": motion_style}
            enrich(raw, final, clip_entry, defaults={}, duration=duration)
            clip_paths.append(str(final))
            hash_file.write_text(config_hash)

        except Exception as e:
            errors.append(f"Render failed for scene {scene_id}: {e}")
        finally:
            if raw and raw.exists():
                raw.unlink(missing_ok=True)

        pbar.update(1)

    pbar.close()
    print()

    failed_count = len(scene_configs) - len(clip_paths)
    if failed_count > 0:
        print(f"  ! {failed_count} clip(s) failed on first pass — retrying...")
        # Collect scene IDs that succeeded
        rendered_ids = set()
        for p in clip_paths:
            # Extract scene_id from filename like "007_brothers_conflict.mp4"
            stem = Path(p).stem
            try:
                rendered_ids.add(int(stem.split("_")[0]))
            except (ValueError, IndexError):
                pass

        retry_cfgs = [c for c in scene_configs if c.get("scene_id", 0) not in rendered_ids]
        retry_errors: list[str] = []
        for cfg in retry_cfgs:
            scene_id = cfg.get("scene_id", 0)
            filename = cfg.get("image_filename", "")
            shot = cfg.get("shot", "push")
            motion_style = cfg.get("motion_style", "smooth")
            intensity = cfg.get("intensity", 1.2)
            depth = cfg.get("depth", 0.4)
            duration = _resolve_duration(scene_id, cfg, duration_map)

            image_path = images_dir / filename
            if not image_path.exists():
                for ext in (".png", ".jpg", ".jpeg", ".webp"):
                    alt = images_dir / (Path(filename).stem + ext)
                    if alt.exists():
                        image_path = alt
                        break

            stem = f"{scene_id:03d}_{image_path.stem}"
            raw = clips_dir / f".{stem}_raw.mp4"
            graded = clips_dir / f".{stem}_graded.mp4"
            final = clips_dir / f"{stem}.mp4"

            print(f"    Retrying scene {scene_id} ({image_path.name})...")
            try:
                shot_recipe = pipeline_config.SHOT_BY_NAME.get(
                    shot, pipeline_config.SHOT_RECIPES[0]
                )
                recipe_args = list(shot_recipe["args"])
                _replace_flag(recipe_args, "--intensity", str(intensity))
                _replace_flag(recipe_args, "--depth", str(depth))
                custom_recipe = {"name": shot_recipe["name"], "args": recipe_args}

                saved = pipeline_config.SHOT_RECIPES, pipeline_config.VERTIGO_EVERY
                pipeline_config.SHOT_RECIPES = [custom_recipe]
                pipeline_config.VERTIGO_EVERY = 10**9
                try:
                    render_parallax(
                        image_path, raw, aspect, duration, fps,
                        shot_index=0, width=width, height=height,
                        depth_model=depth_model,
                    )
                finally:
                    pipeline_config.SHOT_RECIPES, pipeline_config.VERTIGO_EVERY = saved

                # Step 2: Enrich (post-processing: motion, minterpolate, etc)
                clip_entry: dict = {"motion_style": motion_style}
                enrich(raw, final, clip_entry, defaults={}, duration=duration)

                clip_paths.append(str(final))
                print(f"    OK scene {scene_id}")
            except Exception as e:
                retry_errors.append(f"Retry failed for scene {scene_id}: {e}")
                print(f"    FAIL scene {scene_id}: {e}")
            finally:
                if raw and raw.exists():
                    raw.unlink(missing_ok=True)

        errors.extend(retry_errors)

    # --- Hard-fail gate: never assemble a video with missing clips ---
    final_failed = len(scene_configs) - len(clip_paths)
    if final_failed > 0:
        summary = "; ".join(errors[-final_failed:]) if errors else "unknown"
        raise RuntimeError(
            f"{final_failed}/{len(scene_configs)} clip(s) still failed after retry. "
            f"Fix the issues before assembly. Errors: {summary}"
        )

    clip_paths = sorted(clip_paths, key=_clip_scene_id)

    target_total = sum(
        _resolve_duration(c.get("scene_id", 0), c, duration_map)
        for c in scene_configs
    )
    actual_total = 0.0
    for p in clip_paths:
        actual_total += _probe_duration(Path(p)) or 0.0

    if target_total > 0 and abs(actual_total - target_total) > max(2.0, target_total * 0.005):
        raise RuntimeError(
            f"Rendered clip duration mismatch: expected {target_total:.2f}s, "
            f"got {actual_total:.2f}s. Delete stale clips and rerun render."
        )

    print(
        f"  Rendered {len(clip_paths)}/{len(scene_configs)} clips - all OK "
        f"({actual_total:.1f}s total)"
    )

    return {
        "clip_paths": clip_paths,
        "render_complete": True,
        "errors": errors,
        "current_node": "render_clips",
    }


def _replace_flag(args: list[str], flag: str, value: str) -> None:
    """Replace or append a flag value in an args list."""
    if flag in args:
        i = args.index(flag)
        args[i + 1] = value
    else:
        # Don't append flags to commands that don't support them
        cmd = args[0] if args else ""
        if flag == "--depth" and cmd == "zoom":
            return
        args.extend([flag, value])
