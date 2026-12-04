"""
Render keyframes, full 528-frame PNG sequence, and assemble final MP4 for the Snow Globe animation.

Usage:
  blender scenes/snow_globe.blend --background --python scripts/render_snow_globe.py -- --keyframes
  blender scenes/snow_globe.blend --background --python scripts/render_snow_globe.py -- --full
  blender --background --python scripts/render_snow_globe.py -- --assemble
"""

import argparse
import subprocess
import sys
from pathlib import Path
import bpy

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RENDERS_DIR = PROJECT_ROOT / "renders"
KEYFRAME_DIR = RENDERS_DIR / "snow_globe_keyframes"
SEQ_DIR = RENDERS_DIR / "snow_globe"
EXR_DIR = RENDERS_DIR / "snow_globe_exr"
DEFAULT_BGM = PROJECT_ROOT / "assets" / "snow_globe" / "bgm" / "bgm_28s_seed2026.wav"
FFMPEG_EXE = Path(r"D:\software\ffmpeg\bin\ffmpeg.exe")


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser()
    parser.add_argument("--keyframes", action="store_true", help="Render 6 key frames for visual inspection")
    parser.add_argument("--full", action="store_true", help="Render all 528 frames at 1080p")
    parser.add_argument("--hdr", action="store_true", help="Render 16-bit OpenEXR sequence and encode 10-bit HLG HDR MP4")
    parser.add_argument("--assemble", action="store_true", help="Assemble PNG/EXR sequence into MP4")
    parser.add_argument("--bgm", type=str, default=str(DEFAULT_BGM), help="Optional WAV/MP3 BGM path to mux")
    return parser.parse_args(argv)


def render_keyframes() -> None:
    KEYFRAME_DIR.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.resolution_percentage = 50  # 960x540 fast visual check
    scene.eevee.taa_render_samples = 24
    scene.render.image_settings.file_format = "PNG"

    frames = [1, 120, 250, 355, 420, 528]
    for f in frames:
        scene.frame_set(f)
        out_path = KEYFRAME_DIR / f"key_{f:04d}.png"
        scene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)
        print(f"[render] Keyframe {f} -> {out_path}")


def render_full_sequence(hdr: bool = False) -> None:
    out_dir = EXR_DIR if hdr else SEQ_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = 36
    if hdr:
        scene.render.image_settings.file_format = "OPEN_EXR"
        scene.render.image_settings.color_depth = "16"
        scene.render.image_settings.exr_codec = "ZIP"
    else:
        scene.render.image_settings.file_format = "PNG"
    scene.frame_start = 1
    scene.frame_end = 528
    scene.render.filepath = str(out_dir / "frame_")
    print(f"[render] Rendering frames 1..528 @ 1920x1080 ({'HDR EXR' if hdr else 'PNG'}) -> {out_dir}")
    bpy.ops.render.render(animation=True)
    print("[render] Full sequence complete.")


def assemble_mp4(output_name: str = "snow_globe_22s.mp4", bgm_path: Path | None = None, hdr: bool = False) -> None:
    src_dir = EXR_DIR if hdr else SEQ_DIR
    ext = ".exr" if hdr else ".png"
    frames = sorted(p for p in src_dir.iterdir() if p.suffix.lower() == ext)
    if not frames:
        print(f"[assemble] No {ext} files found in {src_dir}")
        return

    out_path = RENDERS_DIR / ("snow_globe_22s_hdr_hlg.mp4" if hdr and output_name == "snow_globe_22s.mp4" else output_name)
    if FFMPEG_EXE.exists():
        cmd = [
            str(FFMPEG_EXE),
            "-y",
            "-framerate", "24",
            "-i", str(src_dir / f"frame_%04d{ext}"),
        ]
        if bgm_path and bgm_path.exists():
            cmd.extend([
                "-i", str(bgm_path),
                "-af", "atrim=0:22.0,asetpts=PTS-STARTPTS,volume=4.5dB,afade=t=in:st=0:d=0.8,afade=t=out:st=20.2:d=1.8",
                "-c:a", "aac",
                "-b:a", "192k",
            ])
        if hdr:
            cmd.extend([
                "-vf", "zscale=pin=bt709:tin=linear:p=bt2020:t=arib-std-b67:m=bt2020nc:r=limited,format=yuv420p10le",
                "-c:v", "libx265",
                "-preset", "medium",
                "-crf", "16",
                "-x265-params", "colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc",
                "-tag:v", "hvc1",
            ])
        else:
            cmd.extend([
                "-c:v", "libx264",
                "-preset", "slow",
                "-crf", "16",
                "-pix_fmt", "yuv420p",
            ])
        cmd.extend([
            "-t", "22.0",
            "-movflags", "+faststart",
            str(out_path),
        ])
        print(f"[assemble] Running ffmpeg mux -> {out_path}")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            print(proc.stderr)
            raise RuntimeError(f"ffmpeg failed with code {proc.returncode}")
        print(f"[assemble] Exported MP4: {out_path}")
        return

    # Fallback: Blender VSE export
    scene = bpy.context.scene
    if scene.sequence_editor is None:
        scene.sequence_editor_create()
    seq = scene.sequence_editor

    strips_col = seq.strips if hasattr(seq, "strips") else seq.sequences
    strips_all = seq.strips_all if hasattr(seq, "strips_all") else seq.sequences_all

    for st in list(strips_all):
        strips_col.remove(st)

    strip = strips_col.new_image(
        name="SnowGlobe_Seq",
        filepath=str(pngs[0]),
        channel=1,
        frame_start=1,
    )
    for p in pngs[1:]:
        strip.elements.append(p.name)

    strip.frame_final_duration = len(pngs)
    if bgm_path and bgm_path.exists():
        strips_col.new_sound(name="BGM", filepath=str(bgm_path), channel=2, frame_start=1)
    scene.frame_start = 1
    scene.frame_end = len(pngs)
    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100

    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.audio_codec = "AAC"

    scene.render.filepath = str(out_path)
    print(f"[assemble] Encoding {len(pngs)} frames -> {out_path}")
    bpy.ops.render.render(animation=True)
    print(f"[assemble] Exported MP4: {out_path}")


if __name__ == "__main__":
    args = parse_args()
    if args.keyframes:
        render_keyframes()
    if args.full:
        render_full_sequence(hdr=args.hdr)
    if args.assemble:
        bgm = Path(args.bgm) if args.bgm else None
        assemble_mp4(bgm_path=bgm, hdr=args.hdr)
