"""
Blender 4.2+ 30秒动作编排与物理烘焙脚本
功能：
1. 为二郎神天眼 (`Erlang_ThirdEye["eye_open"]`) 写入 4 镜头自动关键帧（Shot 01 缓缓睁开，Shot 03-04 爆发保持）
2. 为高空风场 (`Force_HighAltitude_Wind`) 写入分镜风力关键帧（Shot 02 凌空突刺风力翻倍，Shot 04 回落）
3. 提供 push_action_to_nla() 工具函数，将重定向后的动作推入 NLA 轨道并按分镜帧范围拼接
4. 执行全场景物理烘焙 (`bpy.ops.ptcache.bake_all`)，防止渲染时披风/刚体乱飞

用法：
  blender scenes/main_battle.blend --background --python scripts/blender_nla_and_bake.py -- --bake
"""

import argparse
import sys
import bpy


def keyframe_third_eye_story(eye_name: str = "Erlang_ThirdEye") -> None:
    """按 30 秒分镜节奏为天眼总控滑块打关键帧。"""
    eye = bpy.data.objects.get(eye_name)
    if not eye or "eye_open" not in eye:
        print(f"[nla_bake] 未找到 {eye_name} 或 eye_open 属性，跳过天眼关键帧")
        return

    keyframes = [
        (1, 0.0),      # Shot 01 开场闭眼
        (48, 0.15),    # 微颤蓄力
        (120, 1.0),    # Shot 01 末尾完全睁开
        (312, 1.0),    # Shot 02 保持
        (360, 1.0),    # Shot 03 碰撞瞬间满载
        (720, 0.85),   # Shot 04 余波微降
    ]
    for frame, val in keyframes:
        eye["eye_open"] = val
        eye.keyframe_insert(data_path='["eye_open"]', frame=frame)

    print(f"[nla_bake] 已为 {eye_name} 写入 6 个分镜关键帧")


def keyframe_wind_dynamics(wind_name: str = "Force_HighAltitude_Wind") -> None:
    """按分镜节奏调节风场强度，配合空中突刺与落地余波。"""
    wind = bpy.data.objects.get(wind_name)
    if not wind or not wind.field:
        print(f"[nla_bake] 未找到风场 {wind_name}，跳过")
        return

    keyframes = [
        (1, 240.0),    # Shot 01 对峙强风
        (145, 520.0),  # Shot 02 凌空冲刺狂风翻倍
        (312, 480.0),
        (360, 180.0),  # Shot 03 砸落平台后减弱
        (720, 120.0),  # Shot 04 余波缓降
    ]
    for frame, strength in keyframes:
        wind.field.strength = strength
        wind.field.keyframe_insert(data_path="strength", frame=frame)

    print(f"[nla_bake] 已为 {wind_name} 写入风力动态关键帧")


def push_action_to_nla(
    armature_name: str,
    action_name: str,
    track_name: str,
    frame_start: int,
    blend_in: int = 8,
    blend_out: int = 8,
    repeat: float = 1.0,
) -> None:
    """将指定 Action 推入骨架的 NLA 轨道，便于拼接 Mixamo 分段武打动作。"""
    arm = bpy.data.objects.get(armature_name)
    action = bpy.data.actions.get(action_name)
    if not arm or not action:
        raise ValueError(f"找不到骨架或动作: armature={armature_name}, action={action_name}")

    if not arm.animation_data:
        arm.animation_data_create()

    track = arm.animation_data.nla_tracks.get(track_name) or arm.animation_data.nla_tracks.new()
    track.name = track_name

    try:
        strip = track.strips.new(name=f"{action_name}_{frame_start}", start=frame_start, action=action)
    except RuntimeError:
        # 若与同轨道前一片段重叠，自动新建叠加轨道以支持平滑交叉过渡
        track = arm.animation_data.nla_tracks.new()
        track.name = f"{track_name}_blend_{frame_start}"
        strip = track.strips.new(name=f"{action_name}_{frame_start}", start=frame_start, action=action)
    strip.blend_in = blend_in
    strip.blend_out = blend_out
    strip.repeat = repeat
    strip.extrapolation = "HOLD"
    print(f"[nla_bake] 已将 {action_name} (repeat={repeat}) 推入 {armature_name}.{track_name} @ 帧 {frame_start}")


def bake_all_physics() -> None:
    """烘焙全场景布料、软体与刚体缓存，并在结束后保存工程。"""
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = 720
    print("[nla_bake] 开始烘焙全场景物理缓存 (1-720 帧)...")
    bpy.ops.ptcache.free_bake_all()
    bpy.ops.ptcache.bake_all(bake=True)
    bpy.ops.wm.save_mainfile()
    print("[nla_bake] 物理烘焙完成并已保存当前 .blend 工程")


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="NLA 节奏关键帧与物理烘焙")
    parser.add_argument("--bake", action="store_true", help="执行全场景物理缓存烘焙并保存")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    keyframe_third_eye_story()
    keyframe_wind_dynamics()
    if args.bake:
        bake_all_physics()
