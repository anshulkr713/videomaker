"""Generate / download CC0 placeholder assets for the pipeline.

Run once after clone:  python tools/build_assets.py

What you get (all CC0 / public domain):
  assets/sfx/
    sword_clash.mp3   (real CC0, downloaded from PanderMusubi/sound-effects-library-weapons)
    war_drum.wav      (synthesized: low sine + envelope)
    lightning.wav     (synthesized: noise crack + low rumble)
    whoosh.wav        (synthesized: noise + bandpass sweep)
    om.wav            (synthesized: layered sine harmonics, drone)
  assets/music/
    war_bed.wav       (synthesized: drum loop + drone)
    divine_bed.wav    (synthesized: harmonic drone with gentle modulation)
  assets/overlays/
    light_leak.mp4    (synthesized: rotating colored gradient with blur)
    dust.mp4          (synthesized: random sparse white particles)
    grain.mp4         (synthesized: monochrome noise)

These are all PLACEHOLDERS. They sound / look generic. Replace any of them
with real downloads from Pixabay / Mixkit / Freesound by dropping a file
with the same stem (e.g. assets/sfx/sword_clash.wav) — enrich.py resolves
by stem, so any extension works.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SFX = ROOT / "assets" / "sfx"
MUSIC = ROOT / "assets" / "music"
OVERLAYS = ROOT / "assets" / "overlays"
FONTS = ROOT / "assets" / "fonts"

for d in (SFX, MUSIC, OVERLAYS, FONTS):
    d.mkdir(parents=True, exist_ok=True)


def _check_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        sys.exit("ERROR: ffmpeg not on PATH. Install ffmpeg first (see setup.txt).")


def _ff(args: list[str], desc: str) -> None:
    """Run ffmpeg silently; print one line; bail on failure."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *args]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"ERROR: {desc}\n{' '.join(cmd)}\n{r.stderr}")
    print(f"  ok   {desc}")


def _download(url: str, dst: Path, desc: str) -> bool:
    if dst.exists():
        print(f"  skip {desc} (already exists)")
        return True
    try:
        print(f"  ... {desc}")
        urllib.request.urlretrieve(url, dst)
        print(f"  ok   {desc}")
        return True
    except Exception as e:
        print(f"  fail {desc} — {e}")
        return False


# -------------------------------------------------------------- SFX
def build_sfx() -> None:
    print("\nSFX")

    # Real CC0 download — public domain sword/axe blade-on-blade clash.
    _download(
        "https://raw.githubusercontent.com/PanderMusubi/sound-effects-library-weapons/master/samples/axe-norse-sword-blade-on-blade.mp3",
        SFX / "sword_clash.mp3",
        "sword_clash.mp3 (CC0 download)",
    )

    # War drum: 60Hz sine + click transient, sharp envelope.
    out = SFX / "war_drum.wav"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "sine=f=58:duration=0.6",
            "-f", "lavfi",
            "-i", "anoisesrc=color=brown:duration=0.05:amplitude=0.5",
            "-filter_complex",
            "[0]afade=t=in:d=0.005,afade=t=out:st=0.05:d=0.55,volume=1.5[d];"
            "[1]afade=t=in:d=0.001,afade=t=out:st=0.02:d=0.03,volume=0.6[c];"
            "[d][c]amix=inputs=2:duration=longest:normalize=0,"
            "aformat=channel_layouts=stereo:sample_rates=48000",
            str(out),
        ], "war_drum.wav (synthesis)")

    # Lightning: low rumble + sharp noise crack.
    out = SFX / "lightning.wav"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "anoisesrc=color=white:duration=0.25:amplitude=0.7",
            "-f", "lavfi",
            "-i", "anoisesrc=color=brown:duration=2.0:amplitude=0.4",
            "-filter_complex",
            "[0]highpass=f=2000,afade=t=in:d=0.005,afade=t=out:st=0.05:d=0.20[crack];"
            "[1]lowpass=f=180,afade=t=in:d=0.05:curve=exp,afade=t=out:st=1.2:d=0.8,volume=1.4[boom];"
            "[crack][boom]amix=inputs=2:duration=longest:normalize=0,"
            "aformat=channel_layouts=stereo:sample_rates=48000",
            str(out),
        ], "lightning.wav (synthesis)")

    # Whoosh: noise with bandpass sweep — quick blade-cut feel.
    out = SFX / "whoosh.wav"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "anoisesrc=color=white:duration=0.8:amplitude=0.5",
            "-af",
            "bandpass=f=1500:width_type=h:w=1200,"
            "afade=t=in:d=0.05:curve=qua,"
            "afade=t=out:st=0.4:d=0.4,"
            "volume=1.3,"
            "aformat=channel_layouts=stereo:sample_rates=48000",
            str(out),
        ], "whoosh.wav (synthesis)")

    # Om: layered sine harmonics — meditative drone.
    out = SFX / "om.wav"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "sine=f=110:duration=3.0",
            "-f", "lavfi",
            "-i", "sine=f=220:duration=3.0",
            "-f", "lavfi",
            "-i", "sine=f=165:duration=3.0",
            "-filter_complex",
            "[0]volume=0.5[a];[1]volume=0.25[b];[2]volume=0.18[c];"
            "[a][b][c]amix=inputs=3:duration=longest:normalize=0,"
            "afade=t=in:d=0.4,afade=t=out:st=2.4:d=0.6,"
            "aformat=channel_layouts=stereo:sample_rates=48000",
            str(out),
        ], "om.wav (synthesis)")


# -------------------------------------------------------------- BGM
def build_music() -> None:
    print("\nMUSIC")

    # War bed: kick on every beat + low drone, 30s loop-friendly.
    out = MUSIC / "war_bed.wav"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "sine=f=58:duration=30",
            "-f", "lavfi",
            "-i", "sine=f=87:duration=30",
            "-filter_complex",
            # Bass drone (root + fifth-ish)
            "[0]volume=0.3[low1];"
            "[1]volume=0.18[low2];"
            "[low1][low2]amix=inputs=2:duration=longest:normalize=0,"
            "tremolo=f=2:d=0.4,"
            "afade=t=in:d=1.5,afade=t=out:st=28:d=2,"
            "aformat=channel_layouts=stereo:sample_rates=48000",
            str(out),
        ], "war_bed.wav (synthesis)")

    # Divine bed: gentle harmonic drone with slow LFO.
    out = MUSIC / "divine_bed.wav"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "sine=f=146:duration=30",
            "-f", "lavfi",
            "-i", "sine=f=220:duration=30",
            "-f", "lavfi",
            "-i", "sine=f=293:duration=30",
            "-filter_complex",
            "[0]volume=0.30[a];[1]volume=0.18[b];[2]volume=0.10[c];"
            "[a][b][c]amix=inputs=3:duration=longest:normalize=0,"
            "tremolo=f=0.3:d=0.2,"
            "afade=t=in:d=2.5,afade=t=out:st=27:d=3,"
            "aformat=channel_layouts=stereo:sample_rates=48000",
            str(out),
        ], "divine_bed.wav (synthesis)")


# -------------------------------------------------------------- OVERLAYS
def build_overlays() -> None:
    print("\nOVERLAYS")

    # Light leak: warm gradient with hue shift + blur, slow drift.
    # Render at 1280x720 — gets scaled to clip dim by enrich.py blend.
    out = OVERLAYS / "light_leak.mp4"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", (
                "color=c=black:s=1280x720:d=8:r=30,"
                "format=rgba,"
                # Warm radial gradient that drifts diagonally.
                "geq="
                "r='180+60*sin(2*PI*T/8)*exp(-((X-W*(0.3+0.4*sin(2*PI*T/8)))^2+(Y-H*(0.3+0.4*cos(2*PI*T/8)))^2)/(W*200))':"
                "g='90+30*sin(2*PI*T/8)*exp(-((X-W*(0.3+0.4*sin(2*PI*T/8)))^2+(Y-H*(0.3+0.4*cos(2*PI*T/8)))^2)/(W*200))':"
                "b='30*exp(-((X-W*(0.3+0.4*sin(2*PI*T/8)))^2+(Y-H*(0.3+0.4*cos(2*PI*T/8)))^2)/(W*200))':"
                "a=255,"
                "boxblur=40:1,"
                "format=yuv420p"
            ),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-t", "8",
            str(out),
        ], "light_leak.mp4 (synthesis)")

    # Dust: sparse white speckles. Threshold high-amplitude noise on a gray
    # source so only the brightest pixels survive — gives sparse glints.
    # Render at 640x360; enrich.py scales it up via scale2ref. Noise is
    # incompressible so high CRF keeps the file tiny.
    out = OVERLAYS / "dust.mp4"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "color=c=gray:s=640x360:d=8:r=30",
            "-vf",
            "noise=alls=100:allf=t,"
            "lutrgb=r='if(gt(val,235),255,0)':g='if(gt(val,235),255,0)':b='if(gt(val,235),255,0)',"
            "boxblur=1:1,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
            "-pix_fmt", "yuv420p", "-t", "8",
            str(out),
        ], "dust.mp4 (synthesis)")

    # Grain: monochrome noise. Same trick — small spatial res, high CRF.
    out = OVERLAYS / "grain.mp4"
    if not out.exists():
        _ff([
            "-f", "lavfi",
            "-i", "color=c=gray:s=640x360:d=8:r=30",
            "-vf",
            "noise=alls=40:allf=t,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
            "-pix_fmt", "yuv420p", "-t", "8",
            str(out),
        ], "grain.mp4 (synthesis)")


def build_fonts() -> None:
    print("\nFONTS")
    # Noto Sans Devanagari — covers Hindi + Latin, OFL license. Used for both
    # the watermark and Devanagari text overlays. From the official Google
    # Noto Fonts repo (raw GitHub URL is stable).
    _download(
        "https://raw.githubusercontent.com/notofonts/notofonts.github.io/main/fonts/NotoSansDevanagari/full/ttf/NotoSansDevanagari-Regular.ttf",
        FONTS / "NotoSansDevanagari-Regular.ttf",
        "NotoSansDevanagari-Regular.ttf (OFL)",
    )
    _download(
        "https://raw.githubusercontent.com/notofonts/notofonts.github.io/main/fonts/NotoSansDevanagari/full/ttf/NotoSansDevanagari-Bold.ttf",
        FONTS / "NotoSansDevanagari-Bold.ttf",
        "NotoSansDevanagari-Bold.ttf (OFL)",
    )


def main() -> int:
    _check_ffmpeg()
    print(f"Building assets into {ROOT / 'assets'}")
    build_fonts()
    build_sfx()
    build_music()
    build_overlays()
    print("\nDone.\nReplace any file with a real one to upgrade — same stem, any extension.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
