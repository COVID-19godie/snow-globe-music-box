"""
使用 Blender 内置视频序列编辑器 (VSE) 将 renders/shot_01..04/ 的 PNG 序列
自动拼接并导出为 1080p 24fps H.264 MP4 (renders/final_30s.mp4)，无需额外安装 FFmpeg。

用法：
  blender --background --python scripts/assemble_video.py
"""

from pathlib import Path
import bpy


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RENDERS_DIR = PROJECT_ROOT / "renders"
SHOT_ORDER = ["shot_01", "shot_02", "shot_03", "shot_04"]


def assemble_final_mp4(output_name: str = "final_30s.mp4") -> None:
    scene = bpy.context.scene
    scene.sequence_editor_create()
    seq = scene.sequence_editor

    # 清空已有序列条
    for strip in list(seq.sequences_all):
        seq.sequences.remove(strip)

    current_frame = 1
    total_frames = 0

    for shot_id in SHOT_ORDER:
        shot_dir = RENDERS_DIR / shot_id
        if not shot_dir.exists():
            print(f"[assemble] 跳过缺失目录: {shot_dir}")
            continue

        pngs = sorted(p for p in shot_dir.iterdir() if p.suffix.lower() == ".png")
        if not pngs:
            print(f"[assemble] 目录为空，跳过: {shot_dir}")
            continue

        strip = seq.sequences.new_image(
            name=shot_id,
            filepath=str(pngs[0]),
            channel=1,
            frame_start=current_frame,
        )
        for p in pngs[1:]:
            strip.elements.append(p.name)

        count = len(pngs)
        strip.frame_final_duration = count
        current_frame += count
        total_frames += count
        print(f"[assemble] 已载入 {shot_id}: {count} 帧")

    if total_frames == 0:
        print("[assemble] 未找到任何可拼接的 PNG 序列，终止导出。")
        return

    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100

    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"

    out_path = RENDERS_DIR / output_name
    scene.render.filepath = str(out_path)

    print(f"[assemble] 开始导出 {total_frames} 帧视频 -> {out_path}")
    bpy.ops.render.render(animation=True)
    print(f"[assemble] 视频合成完成: {out_path}")


if __name__ == "__main__":
    assemble_final_mp4()
