"""
角色优先 Look-Dev 装配脚本（暂不加载云海与废墟大环境）：
1. 导入真实带贴图与骨骼的《黑神话》孙悟空 (sun_wukong.glb) 与二郎神 (erlang_shen_static.glb)
2. 保留原版 PBR 贴图材质，统一归一化至 1.80m 身高并面对面站位
3. 挂载二郎神天眼联动系统 (Erlang_ThirdEye) 与悟空红金披风 (Wukong_Cape)
4. 通过基于 Rest-Pose 矩阵补偿的骨骼重定向，将 CC0 战斗动作推入双方 NLA 轨道
5. 在暗调冷暖双色轮廓光棚拍舞台下渲染 Look-Dev 验证图

用法：
  D:\software\blender\blender.exe --background --python scripts/assemble_characters_focus.py
"""

import math
import sys
from pathlib import Path
import bpy
from mathutils import Matrix, Vector

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import blender_asset_prep as prep
import blender_physics_vfx as vfx
import blender_render_pipeline as rp
import blender_nla_and_bake as nla


BONE_MAP_GODOT_TO_UE5 = {
    "DEF-hips": "pelvis",
    "DEF-spine.001": "spine_01",
    "DEF-spine.002": "spine_02",
    "DEF-spine.003": "spine_03",
    "DEF-neck": "neck_01",
    "DEF-head": "head",
    "DEF-shoulder.L": "clavicle_l",
    "DEF-upper_arm.L": "upperarm_l",
    "DEF-forearm.L": "lowerarm_l",
    "DEF-hand.L": "hand_l",
    "DEF-shoulder.R": "clavicle_r",
    "DEF-upper_arm.R": "upperarm_r",
    "DEF-forearm.R": "lowerarm_r",
    "DEF-hand.R": "hand_r",
    "DEF-thigh.L": "thigh_l",
    "DEF-shin.L": "calf_l",
    "DEF-foot.L": "foot_l",
    "DEF-thigh.R": "thigh_r",
    "DEF-shin.R": "calf_r",
    "DEF-foot.R": "foot_r",
}


def _find_bone_prefix(arm: bpy.types.Object, prefix: str) -> str | None:
    for b in arm.data.bones:
        if b.name.lower().startswith(prefix.lower()):
            return b.name
    return None


def _all_descendants(root: bpy.types.Object) -> list[bpy.types.Object]:
    res = [root]
    for c in root.children:
        res.extend(_all_descendants(c))
    return res


def import_sketchfab_character(
    glb_name: str,
    char_label: str,
    target_loc: tuple,
    rot_z_deg: float,
) -> bpy.types.Object:
    """导入 Sketchfab GLB 角色，保留完整 PBR 贴图并归一化至 1.80m。"""
    glb_path = PROJECT_ROOT / "assets" / "characters" / glb_name
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    new_objs = [o for o in bpy.data.objects if o not in before]

    col = prep.get_or_create_collection(f"Char_{char_label}")
    root_empties = [o for o in new_objs if o.parent is None]
    arm = next((o for o in new_objs if o.type == "ARMATURE"), None)
    meshes = [o for o in new_objs if o.type == "MESH"]

    for o in new_objs:
        prep.move_to_collection(o, col)

    if not arm or not meshes:
        raise RuntimeError(f"{glb_name} 缺少骨架或网格")

    arm.name = f"{char_label}_Rig"

    # 计算世界空间包围盒高度并缩放到 1.80m
    bpy.context.view_layer.update()
    min_z = float("inf")
    max_z = float("-inf")
    for m in meshes:
        # 跳过武器或极高飘带造成的高度偏差，只用主体网格（或取全部网格）
        for corner in m.bound_box:
            wpt = m.matrix_world @ Vector(corner)
            min_z = min(min_z, wpt.z)
            max_z = max(max_z, wpt.z)

    cur_h = max(0.01, max_z - min_z)
    scale_f = 1.80 / cur_h

    wrapper = bpy.data.objects.new(f"{char_label}_Root", None)
    col.objects.link(wrapper)
    for re in root_empties:
        re.parent = wrapper

    wrapper.scale = (scale_f, scale_f, scale_f)
    wrapper.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
    bpy.context.view_layer.update()

    # 脚底落地 Z=0 并放到目标位置
    new_min_z = min((m.matrix_world @ Vector(c)).z for m in meshes for c in m.bound_box)
    wrapper.location = (target_loc[0], target_loc[1], target_loc[2] - new_min_z)
    bpy.context.view_layer.update()

    print(f"[char_focus] 已导入 {char_label} ({glb_name}): 原高 {cur_h:.2f} -> 1.80m, 骨骼数 {len(arm.data.bones)}")
    return arm


def setup_studio_stage() -> None:
    """搭建暗调棚拍级冷暖轮廓光舞台（角色优先阶段，不加杂乱环境）。"""
    world = bpy.context.scene.world or bpy.data.worlds.new("World_CharLookDev")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.015, 0.022, 0.04, 1.0)
    bg.inputs["Strength"].default_value = 0.6
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # 极简深色哑光接影地面
    col = prep.get_or_create_collection("Studio_Stage")
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "Studio_Floor"
    prep.move_to_collection(floor, col)
    mat = bpy.data.materials.new("Mat_Studio_Floor")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.025, 0.028, 0.035, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.75
    floor.data.materials.append(mat)


def retarget_action_to_ue5_armature(
    src_arm: bpy.types.Object,
    tgt_arm: bpy.types.Object,
    action_name: str,
    new_action_name: str,
    rot_z_deg: float = 0.0,
    frame_step: int = 2,
) -> bpy.types.Action:
    """
    通过 Rest-Pose 矩阵差值补偿，将 Godot 骨骼动作精准烘焙重定向到 UE5 骨架：
    先将源骨架对齐到目标朝向，再逐骨骼更新 view_layer 确保父子矩阵链精确传递。
    """
    src_act = bpy.data.actions.get(action_name)
    if not src_act:
        raise ValueError(f"动作不存在: {action_name}")

    old_src_rot = tuple(src_arm.rotation_euler)
    src_arm.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
    bpy.context.view_layer.update()

    if not src_arm.animation_data:
        src_arm.animation_data_create()

    # 先在 Rest Pose 下读取源骨架与目标骨架的真实 PoseBone 世界朝向（兼容 Bip_06 等中间骨骼）
    src_arm.animation_data.action = None
    bpy.context.view_layer.update()

    mapping: list[tuple[str, str, Matrix]] = []
    src_world_no_rot = src_arm.matrix_world.to_3x3().normalized()
    tgt_world_no_rot = tgt_arm.matrix_world.to_3x3().normalized()

    for s_name, t_prefix in BONE_MAP_GODOT_TO_UE5.items():
        if s_name not in src_arm.pose.bones:
            continue
        t_name = _find_bone_prefix(tgt_arm, t_prefix)
        if not t_name:
            continue
        s_rest = (src_world_no_rot @ src_arm.pose.bones[s_name].matrix.to_3x3()).normalized()
        t_rest = (tgt_world_no_rot @ tgt_arm.pose.bones[t_name].matrix.to_3x3()).normalized()
        offset = s_rest.inverted() @ t_rest
        mapping.append((s_name, t_name, offset))

    src_arm.animation_data.action = src_act

    f_start = int(src_act.frame_range[0])
    f_end = int(src_act.frame_range[1])

    new_act = bpy.data.actions.new(name=new_action_name)
    if not tgt_arm.animation_data:
        tgt_arm.animation_data_create()
    tgt_arm.animation_data.action = new_act

    scene = bpy.context.scene
    for f in range(f_start, f_end + 1, frame_step):
        scene.frame_set(f)
        bpy.context.view_layer.update()

        for s_name, t_name, offset in mapping:
            s_pb = src_arm.pose.bones[s_name]
            t_pb = tgt_arm.pose.bones[t_name]

            s_pose_w = (src_world_no_rot @ s_pb.matrix.to_3x3()).normalized()
            desired_w = s_pose_w @ offset
            desired_arm = (tgt_world_no_rot.inverted() @ desired_w).to_4x4()
            desired_arm.translation = t_pb.matrix.to_translation()

            local_m = tgt_arm.convert_space(pose_bone=t_pb, matrix=desired_arm, from_space="POSE", to_space="LOCAL")
            t_pb.rotation_mode = "QUATERNION"
            t_pb.rotation_quaternion = local_m.to_quaternion()
            bpy.context.view_layer.update()
            t_pb.keyframe_insert(data_path="rotation_quaternion", frame=f)

    src_arm.rotation_euler = old_src_rot
    return new_act


def main() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    setup_studio_stage()
    rp.configure_eevee_next(preview=False)
    rp.setup_duel_lighting()
    rp.setup_compositor()
    rp.ensure_shot_cameras()

    # 1. 导入两位主角（保留黑神话原版 PBR 贴图，调整朝向使双方沿 X 轴面对面）
    wukong_arm = import_sketchfab_character("sun_wukong.glb", "Wukong", (-1.35, 0.0, 0.0), -90.0)
    erlang_arm = import_sketchfab_character("erlang_shen_static.glb", "Erlang", (1.35, 0.0, 0.0), -90.0)

    # 隐藏悟空自带的辅助/特效占位网格（如 M_Invisible / weapon_fx 避免手部尖刺伪影）
    for obj in bpy.data.objects:
        if obj.type == "MESH" and any(k in obj.name.lower() for k in ("invisible", "weapon_fx")):
            obj.hide_render = True
            obj.hide_viewport = True

    # 2. 导入 CC0 动作库作为重定向源骨架，并将核心武打动作重定向烘焙到悟空与二郎神
    src_gltf = PROJECT_ROOT / "assets" / "characters" / "AnimationLibrary_Godot_Standard.gltf"
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(src_gltf))
    src_objs = [o for o in bpy.data.objects if o not in before]
    src_arm = next((o for o in src_objs if o.type == "ARMATURE"), None)

    if src_arm:
        w_idle = retarget_action_to_ue5_armature(src_arm, wukong_arm, "Sword_Idle", "Wukong_Idle_Combat", rot_z_deg=-90.0)
        w_atk = retarget_action_to_ue5_armature(src_arm, wukong_arm, "Sword_Attack", "Wukong_Jump_Attack", rot_z_deg=-90.0)
        e_idle = retarget_action_to_ue5_armature(src_arm, erlang_arm, "Spell_Simple_Idle_Loop", "Erlang_Idle_Eye", rot_z_deg=-90.0)
        e_hit = retarget_action_to_ue5_armature(src_arm, erlang_arm, "Hit_Chest", "Erlang_Block_Impact", rot_z_deg=-90.0)

        # 清理临时源骨架与网格
        for o in src_objs:
            bpy.data.objects.remove(o, do_unlink=True)

        wukong_arm.animation_data.action = None
        erlang_arm.animation_data.action = None
        nla.push_action_to_nla(wukong_arm.name, w_idle.name, "Wukong_NLA", 1, repeat=4.0)
        nla.push_action_to_nla(wukong_arm.name, w_atk.name, "Wukong_NLA", 313, repeat=2.0)
        nla.push_action_to_nla(erlang_arm.name, e_idle.name, "Erlang_NLA", 1, repeat=4.0)
        nla.push_action_to_nla(erlang_arm.name, e_hit.name, "Erlang_NLA", 313, repeat=2.0)

    # 3. 挂载天眼联动系统到二郎神额头（使用 Child Of 约束保持世界尺寸不变）
    eye = vfx.setup_erlang_third_eye_system()
    head_bone = _find_bone_prefix(erlang_arm, "head")
    if head_bone:
        head_world = erlang_arm.matrix_world @ erlang_arm.pose.bones[head_bone].head
        forehead_world = (head_world.x - 0.11, head_world.y, head_world.z + 0.12)
        for ep_name in ("Erlang_ThirdEye", "Erlang_Eye_Light", "Erlang_Eye_ArcRing"):
            ep = bpy.data.objects.get(ep_name)
            if ep:
                ep.location = forehead_world
                if ep_name != "Erlang_Eye_Light":
                    ep.rotation_euler = (1.5708, 0.0, -1.5708)
                con = ep.constraints.new(type="CHILD_OF")
                con.target = erlang_arm
                con.subtarget = head_bone
                bpy.context.view_layer.update()

    nla.keyframe_third_eye_story()

    # 4. 设置 4 个分镜相机（聚焦双人半身到全身）
    cam_poses = {
        "shot_01": ((0.0, -4.8, 1.25), (1.50, 0.0, 0.0)),
        "shot_02": ((-0.5, -4.4, 1.45), (1.46, 0.0, -0.10)),
        "shot_03": ((0.0, -5.6, 1.20), (1.50, 0.0, 0.0)),
        "shot_04": ((0.6, -4.6, 1.35), (1.49, 0.0, 0.18)),
    }
    scene = bpy.context.scene
    scene.timeline_markers.clear()
    for shot_id, spec in rp.SHOT_SPECS.items():
        cam = bpy.data.objects.get(spec["cam"])
        if cam:
            cam.location, cam.rotation_euler = cam_poses[shot_id]
            m = scene.timeline_markers.new(name=f"Cut_{shot_id}", frame=spec["start"])
            m.camera = cam

    out_blend = PROJECT_ROOT / "scenes" / "characters_focus.blend"
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"[char_focus] 角色优先工程已保存: {out_blend}")


if __name__ == "__main__":
    main()
