"""FCPXML 1.10 timeline export. Drag the file into DaVinci Resolve to auto-build a sequence."""
from __future__ import annotations

from pathlib import Path

import config


def write_fcpxml(
    clip_paths: list[Path],
    output: Path,
    aspect: str,
    fps: int,
    clip_len: float,
) -> Path:
    width = config.ASPECTS[aspect]["width"]
    height = config.ASPECTS[aspect]["height"]
    frame_dur = f"1/{fps}s"
    clip_frames = round(clip_len * fps)
    clip_dur = f"{clip_frames}/{fps}s"
    total_frames = clip_frames * len(clip_paths)
    total_dur = f"{total_frames}/{fps}s"

    format_id = "r1"
    format_name = f"FFVideoFormat{height}p{fps}"

    resources: list[str] = [
        f'    <format id="{format_id}" name="{format_name}" '
        f'frameDuration="{frame_dur}" width="{width}" height="{height}" '
        f'colorSpace="1-1-1 (Rec. 709)"/>'
    ]
    asset_clips: list[str] = []
    offset_frames = 0
    for i, clip in enumerate(clip_paths, 1):
        asset_id = f"a{i}"
        name = clip.stem
        uri = clip.resolve().as_uri()
        resources.append(
            f'    <asset id="{asset_id}" name="{name}" src="{uri}" '
            f'start="0s" duration="{clip_dur}" hasVideo="1" videoSources="1" format="{format_id}"/>'
        )
        offset = f"{offset_frames}/{fps}s"
        asset_clips.append(
            f'          <asset-clip ref="{asset_id}" name="{name}" '
            f'duration="{clip_dur}" offset="{offset}" start="0s"/>'
        )
        offset_frames += clip_frames

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE fcpxml>\n'
        '<fcpxml version="1.10">\n'
        '  <resources>\n'
        + '\n'.join(resources) + '\n'
        '  </resources>\n'
        '  <library>\n'
        '    <event name="Generated">\n'
        '      <project name="Generated">\n'
        f'        <sequence format="{format_id}" duration="{total_dur}" '
        'tcStart="0s" tcFormat="NDF">\n'
        '          <spine>\n'
        + '\n'.join(asset_clips) + '\n'
        '          </spine>\n'
        '        </sequence>\n'
        '      </project>\n'
        '    </event>\n'
        '  </library>\n'
        '</fcpxml>\n'
    )
    output.write_text(xml, encoding="utf-8")
    return output
