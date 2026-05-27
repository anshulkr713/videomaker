"""Re-render only the missing clips using scene_configs.json durations.

Usage:
    python rerender_missing.py --project ranasanga_v4
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8")
        except Exception:
            pass

sys.path.insert(0, str(Path(__file__).parent))

import config as pipeline_config
from parallax import render_parallax
from overlay import composite
from enrich import enrich


def _replace_flag(args: list[str], flag: str, value: str) -> None:
    if flag in args:
        i = args.index(flag)
        args[i + 1] = value
    else:
        cmd = args[0] if args else ""
        if flag == "--depth" and cmd == "zoom":
            return
        args.extend([flag, value])


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    p.add_argument("--aspect", default="16:9")
    p.add_argument("--quality", default="final")
    args = p.parse_args()

    project_dir = Path("output") / args.project
    images_dir = project_dir / "images"
    clips_dir = project_dir / "clips"
    configs_path = project_dir / "scene_configs.json"

    data = json.loads(configs_path.read_text(encoding="utf-8"))
    scenes = data.get("scenes", data) if isinstance(data, dict) else data

    width = pipeline_config.ASPECTS[args.aspect]["width"]
    height = pipeline_config.ASPECTS[args.aspect]["height"]
    fps = pipeline_config.DEFAULT_FPS
    depth_model = pipeline_config.DEFAULT_DEPTH_MODEL

    if args.quality == "draft":
        width //= 2; height //= 2; fps = 24; depth_model = "small"
    width -= width % 2; height -= height % 2

    # Find missing clips
    missing = []
    for cfg in scenes:
        scene_id = cfg.get("scene_id", 0)
        filename = cfg.get("image_filename", cfg.get("filename", ""))
        stem = f"{scene_id:03d}_{Path(filename).stem}"
        final = clips_dir / f"{stem}.mp4"
        if not final.exists():
            missing.append((cfg, final, stem))

    print(f"Missing clips: {len(missing)} / {len(scenes)}")
    if not missing:
        print("Nothing to render!")
        return

    for idx, (cfg, final, stem) in enumerate(missing):
        scene_id = cfg.get("scene_id", 0)
        filename = cfg.get("image_filename", cfg.get("filename", ""))
        shot = cfg.get("shot", "push")
        look = cfg.get("look", "cinematic")
        vignette = cfg.get("vignette", 0.5)
        intensity = cfg.get("intensity", 1.2)
        depth = cfg.get("depth", 0.4)
        overlay_name = cfg.get("overlay")
        duration = cfg.get("duration", 8.0)
        
        # Override with accurate duration if available
        accurate_durations_path = project_dir / "accurate_durations.json"
        if accurate_durations_path.exists():
            try:
                acc_durs = json.loads(accurate_durations_path.read_text(encoding="utf-8"))
                if str(scene_id) in acc_durs:
                    duration = acc_durs[str(scene_id)]
            except:
                pass
                
        duration = max(2.0, min(30.0, duration))

        # Find image
        image_path = images_dir / filename
        if not image_path.exists():
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                alt = images_dir / (Path(filename).stem + ext)
                if alt.exists():
                    image_path = alt
                    break

        if not image_path.exists():
            print(f"  [{idx+1}/{len(missing)}] SKIP scene {scene_id} — image not found: {filename}")
            continue

        raw = clips_dir / f".{stem}_raw.mp4"
        graded = clips_dir / f".{stem}_graded.mp4"

        print(f"  [{idx+1}/{len(missing)}] Scene {scene_id}: {image_path.name} → {shot}/{look} {duration:.1f}s")

        try:
            # Parallax
            shot_recipe = pipeline_config.SHOT_BY_NAME.get(shot, pipeline_config.SHOT_RECIPES[0])
            recipe_args = list(shot_recipe["args"])
            _replace_flag(recipe_args, "--intensity", str(intensity))
            _replace_flag(recipe_args, "--depth", str(depth))
            custom_recipe = {"name": shot_recipe["name"], "args": recipe_args}

            saved = pipeline_config.SHOT_RECIPES, pipeline_config.VERTIGO_EVERY
            pipeline_config.SHOT_RECIPES = [custom_recipe]
            pipeline_config.VERTIGO_EVERY = 10**9
            try:
                render_parallax(image_path, raw, args.aspect, duration, fps,
                                shot_index=0, width=width, height=height,
                                depth_model=depth_model)
            finally:
                pipeline_config.SHOT_RECIPES, pipeline_config.VERTIGO_EVERY = saved

            # Color grade
            composite(raw, graded, look, args.aspect, width, height, vignette=vignette)

            # Enrich (overlay)
            clip_entry = {}
            if overlay_name and overlay_name != "none":
                clip_entry["overlay"] = overlay_name
                clip_entry["overlay_opacity"] = overlay_opacity
            enrich(graded, final, clip_entry, defaults={}, duration=duration)

            print(f"         OK ({final.stat().st_size / 1024 / 1024:.1f} MB)")

        except Exception as e:
            print(f"         FAIL: {e}")
        finally:
            raw.unlink(missing_ok=True)
            graded.unlink(missing_ok=True)

    # Count results
    rendered = sum(1 for _, f, _ in missing if f.exists())
    print(f"\nDone: {rendered}/{len(missing)} clips rendered")


if __name__ == "__main__":
    main()
