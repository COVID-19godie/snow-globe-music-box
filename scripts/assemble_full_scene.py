"""
全流程自动化组装脚本：
将下载的开源角色+动作库、Poly Haven HDRI/岩石、WDAS 云海 VDB、
以及本地 ComfyUI (Z-Image + Hunyuan3D) 生成的道具全部装配进 scenes/main_battle.blend，
完成骨骼绑定、NLA 4镜头动作编排、相机切换标记与物理烘焙。

用法：
  D:\software\blender\blender.exe --background --python scripts/assemble_full_scene.py
"""

import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import blender_asset_prep as prep
import blender_physics_vfx as vfx
import blender_render_pipeline as rp
import blender_nla_and_bake as nla
import build_starter_scene as starter


def _set_solid_tint(obj: bpy.types.Object, name: str, base_color: tuple, metallic: float = 0.7, roughness: float = 0.35) -> None:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def import_character_instance(char_name: str, location: tuple, rot_z_deg: float, tint_rgb: tuple) -> bpy.types.Object:
    """导入 CC0 人形绑定角色并重命名骨架与网格。"""
    gltf_path = PROJECT_ROOT / "assets" / "characters" / "AnimationLibrary_Godot_Standard.gltf"
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    new_objs = [o for o in bpy.data.objects if o not in before]

    col = prep.get_or_create_collection(f"Char_{char_name}")
    arm = None
    for obj in new_objs:
        # 删除 GLTF 自带的测试棱角球
        if obj.type == "MESH" and ("棱角球" in obj.name or "Icosphere" in obj.name):
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        prep.move_to_collection(obj, col)
        if obj.type == "ARMATURE":
            arm = obj
            arm.name = f"{char_name}_Rig"
        elif obj.type == "MESH":
            obj.name = f"{char_name}_Mesh"
            _set_solid_tint(obj, f"Mat_{char_name}_Armor", tint_rgb)

    if not arm:
        raise RuntimeError(f"导入 {gltf_path} 未找到骨架")

    arm.location = location
    arm.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
    prep.normalize_character_height(arm.name, target_height_m=1.8)
    arm.location = location
    prep.create_collision_proxies(arm.name, prefix="Proxy")
    return arm


def _fit_prop_size(obj: bpy.types.Object, target_max_dim: float) -> None:
    """将混元3D 生成的道具缩放到合理物理尺寸并 Apply Scale。"""
    dims = obj.dimensions
    max_d = max(dims.x, dims.y, dims.z)
    if max_d > 1e-4:
        s = target_max_dim / max_d
        obj.scale = (obj.scale.x * s, obj.scale.y * s, obj.scale.z * s)
        prep.apply_scale(obj)


def attach_ai_props_and_vfx(wukong_arm: bpy.types.Object, erlang_arm: bpy.types.Object) -> None:
    """将已导入的混元3D 道具与披风、雉鸡翎、金箍棒、天眼一起绑定到对应骨骼。"""
    ai_col = bpy.data.collections.get("AI_Props")
    props = list(ai_col.objects) if ai_col else prep.import_ai_props(target_tris=20000)

    for obj in props:
        if obj.type != "MESH":
            continue
        lname = obj.name.lower()
        if "crown" in lname:
            _fit_prop_size(obj, 0.32)
            _set_solid_tint(obj, "Mat_Wukong_Crown", (0.92, 0.68, 0.14), metallic=0.95, roughness=0.22)
            prep.bone_parent_prop(obj.name, wukong_arm.name, "DEF-head")
            obj.location = (0.0, 0.14, 0.0)
        elif "spear" in lname:
            _fit_prop_size(obj, 2.25)
            _set_solid_tint(obj, "Mat_Erlang_Spear", (0.78, 0.88, 0.96), metallic=0.95, roughness=0.18)
            prep.bone_parent_prop(obj.name, erlang_arm.name, "DEF-hand.R")
            obj.location = (0.0, 0.05, 0.0)
        elif "cuff" in lname:
            _fit_prop_size(obj, 0.12)
            _set_solid_tint(obj, "Mat_Jingu_Cuff", (0.95, 0.72, 0.15), metallic=0.95, roughness=0.20)
            stick = bpy.data.objects.get("Jingu_Bang")
            if stick:
                obj.parent = stick
                obj.location = (0.0, 0.0, 1.0)

    # 绑定披风、雉鸡翎、金箍棒到悟空
    cape = bpy.data.objects.get("Wukong_Cape")
    if cape:
        prep.bone_parent_prop(cape.name, wukong_arm.name, "DEF-spine.003")
        cape.location = (0.0, 0.05, -1.35)

    for side in ("L", "R"):
        feather = bpy.data.objects.get(f"Wukong_Feathers_{side}")
        if feather:
            prep.bone_parent_prop(feather.name, wukong_arm.name, "DEF-head")
            feather.location = (0.0, -1.65, 0.0)

    stick = bpy.data.objects.get("Jingu_Bang")
    if stick:
        prep.bone_parent_prop(stick.name, wukong_arm.name, "DEF-hand.R")
        stick.location = (0.0, 0.05, 0.0)

    # 绑定天眼系统到二郎神头部骨骼
    for eye_part in ("Erlang_ThirdEye", "Erlang_Eye_Light", "Erlang_Eye_ArcRing"):
        ep = bpy.data.objects.get(eye_part)
        if ep:
            prep.bone_parent_prop(ep.name, erlang_arm.name, "DEF-head")
            ep.location = (0.0, 0.08, -0.09)


def import_environment_assets() -> None:
    """导入 WDAS 体积云 VDB 与 Poly Haven 岩石模型。"""
    env_col = prep.get_or_create_collection("Env_CloudSea")

    vdb_path = PROJECT_ROOT / "assets" / "env_vdb" / "wdas_cloud_quarter.vdb"
    if vdb_path.exists():
        bpy.ops.object.volume_import(filepath=str(vdb_path))
        cloud = bpy.context.active_object
        cloud.name = "Env_WDAS_Cloud"
        cloud.location = (0.0, 6.0, 1.5)
        cloud.scale = (0.12, 0.12, 0.12)
        prep.move_to_collection(cloud, env_col)

        mat = bpy.data.materials.new(name="Mat_CloudVolume")
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled Volume")
        if bsdf:
            bsdf.inputs["Color"].default_value = (0.45, 0.52, 0.65, 1.0)
            bsdf.inputs["Density"].default_value = 0.25
        cloud.data.materials.append(mat)
        print("[assemble_full] 已导入体积云 wdas_cloud_quarter.vdb")

    rock_path = PROJECT_ROOT / "assets" / "env_vdb" / "coast_rocks_01" / "coast_rocks_01_1k.gltf"
    if rock_path.exists():
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(rock_path))
        for o in bpy.data.objects:
            if o not in before:
                prep.move_to_collection(o, env_col)
                o.location = (-4.5, 4.0, -0.2)
                o.scale = (1.5, 1.5, 1.5)
        print("[assemble_full] 已导入 Poly Haven 岩石 coast_rocks_01")


def _find_action(prefix: str) -> str | None:
    for a in bpy.data.actions:
        if a.name == prefix or a.name.startswith(prefix):
            return a.name
    return None


def setup_nla_choreography(wukong_arm: bpy.types.Object, erlang_arm: bpy.types.Object) -> None:
    """为悟空与二郎神编排 4 个镜头的 NLA 动作序列及角色位移关键帧。"""
    for arm in (wukong_arm, erlang_arm):
        if arm.animation_data:
            arm.animation_data.action = None

    wukong_plan = [
        (1, "Sword_Idle", 3.5),
        (145, "Sprint_Loop", 2.5),
        (220, "Jump_Loop", 2.5),
        (313, "Sword_Attack", 2.0),
        (420, "Jump_Land", 2.0),
        (529, "Sword_Idle", 4.0),
    ]
    erlang_plan = [
        (1, "Spell_Simple_Idle_Loop", 3.5),
        (145, "Spell_Simple_Shoot", 2.0),
        (240, "Sword_Idle", 2.0),
        (313, "Hit_Chest", 2.0),
        (420, "Sword_Attack", 2.0),
        (529, "Sword_Idle", 4.0),
    ]

    for start_f, act_key, rep in wukong_plan:
        act_name = _find_action(act_key)
        if act_name:
            nla.push_action_to_nla(wukong_arm.name, act_name, "Wukong_NLA", start_f, repeat=rep)

    for start_f, act_key, rep in erlang_plan:
        act_name = _find_action(act_key)
        if act_name:
            nla.push_action_to_nla(erlang_arm.name, act_name, "Erlang_NLA", start_f, repeat=rep)

    # 角色走位关键帧：对峙 -> 冲锋跃起 -> 硬碰硬 -> 震开收势
    for f, wx, wz, ex, ez in [
        (1, -1.8, 0.0, 1.8, 0.0),
        (145, -1.8, 0.0, 1.8, 0.0),
        (220, -0.9, 0.6, 1.5, 0.2),
        (313, -0.65, 0.35, 0.75, 0.0),
        (420, -0.8, 0.0, 0.9, 0.0),
        (529, -1.35, 0.0, 1.35, 0.0),
        (720, -1.45, 0.0, 1.45, 0.0),
    ]:
        wukong_arm.location = (wx, 0.0, wz)
        wukong_arm.keyframe_insert(data_path="location", frame=f)
        erlang_arm.location = (ex, 0.0, ez)
        erlang_arm.keyframe_insert(data_path="location", frame=f)


def setup_camera_cuts() -> None:
    """配置 4 个分镜机位位置与时间轴自动切镜标记。"""
    scene = bpy.context.scene
    scene.timeline_markers.clear()

    cam_poses = {
        "shot_01": ((0.0, -6.2, 1.35), (1.48, 0.0, 0.0)),
        "shot_02": ((-0.8, -5.8, 1.95), (1.38, 0.0, -0.15)),
        "shot_03": ((0.0, -5.5, 1.15), (1.50, 0.0, 0.0)),
        "shot_04": ((1.4, -5.0, 1.40), (1.48, 0.0, 0.28)),
    }

    for shot_id, spec in rp.SHOT_SPECS.items():
        cam = bpy.data.objects.get(spec["cam"])
        if not cam:
            continue
        loc, rot = cam_poses[shot_id]
        cam.location = loc
        cam.rotation_euler = rot
        marker = scene.timeline_markers.new(name=f"Cut_{shot_id}", frame=spec["start"])
        marker.camera = cam


def apply_dark_storm_stage_look() -> None:
    """搭建暗调风暴天界云海背景，并给废墟平台与碎石赋予深色玄石材质，突出冷暖对撞光效。"""
    world = bpy.context.scene.world
    if world:
        world.use_nodes = True
        nt = world.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputWorld")
        bg = nt.nodes.new("ShaderNodeBackground")
        bg.inputs["Strength"].default_value = 0.45
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 3.2
        noise.inputs["Detail"].default_value = 6.0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[0].color = (0.015, 0.022, 0.045, 1.0)
        ramp.color_ramp.elements[1].position = 0.78
        ramp.color_ramp.elements[1].color = (0.08, 0.11, 0.18, 1.0)
        nt.links.new(tex_coord.outputs["Generated"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    platform = bpy.data.objects.get("Stage_Ruins_Platform")
    if platform:
        _set_solid_tint(platform, "Mat_Ruins_Platform", (0.05, 0.055, 0.065), metallic=0.15, roughness=0.80)

    debris_col = bpy.data.collections.get("Debris_Rocks")
    if debris_col:
        rock_mat = bpy.data.materials.new(name="Mat_Debris_Rock")
        rock_mat.use_nodes = True
        bsdf = rock_mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.10, 0.10, 0.12, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.85
        for o in debris_col.objects:
            if o.type == "MESH":
                o.data.materials.clear()
                o.data.materials.append(rock_mat)


def main() -> None:
    starter.build_all()
    wukong_arm = import_character_instance("Wukong", (-1.8, 0.0, 0.0), 90.0, (0.85, 0.55, 0.12))
    erlang_arm = import_character_instance("Erlang", (1.8, 0.0, 0.0), -90.0, (0.70, 0.80, 0.90))

    attach_ai_props_and_vfx(wukong_arm, erlang_arm)
    import_environment_assets()
    setup_nla_choreography(wukong_arm, erlang_arm)
    setup_camera_cuts()
    apply_dark_storm_stage_look()

    nla.keyframe_third_eye_story()
    nla.keyframe_wind_dynamics()
    nla.bake_all_physics()

    out_blend = PROJECT_ROOT / "scenes" / "main_battle.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"[assemble_full] 全场景装配与烘焙完成: {out_blend}")


if __name__ == "__main__":
    main()
