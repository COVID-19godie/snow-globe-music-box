"""
一键构建《孙悟空大战二郎神》初始工程文件 scenes/main_battle.blend
整合：
- 舞台废墟平台 + Shot 03/04 刚体碎石群 + 金箍棒基础棒身
- 世界环境节点（预留 Poly Haven 风暴 HDRI 槽位）
- 悟空披风、雉鸡翎、高空风场/湍流场、二郎神天眼 Driver 系统
- EEVEE Next 4.2+ 光追/体积配置 + 冷暖对撞四点布光 + 合成器 Fog Glow + 4 个分镜机位

用法：
  blender --background --python scripts/build_starter_scene.py
"""

import random
import sys
from pathlib import Path
import bpy

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import blender_asset_prep as prep
import blender_physics_vfx as vfx
import blender_render_pipeline as rp


def clear_default_scene() -> None:
    """清理 Blender 默认自带的 Cube / Light / Camera，保持场景整洁。"""
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def setup_world_hdri_slot() -> None:
    """搭建世界节点树，优先自动加载 assets/hdri/ 中的首个 HDRI，否则使用风暴暗调底色。"""
    world = bpy.context.scene.world or bpy.data.worlds.new("World_StormSky")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (400, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (180, 0)
    bg.inputs["Strength"].default_value = 0.85

    env_tex = nt.nodes.new("ShaderNodeTexEnvironment")
    env_tex.location = (-120, 0)

    hdri_dir = PROJECT_ROOT / "assets" / "hdri"
    hdri_files = [
        p for p in sorted(hdri_dir.iterdir())
        if p.is_file() and p.suffix.lower() in {".exr", ".hdr"}
    ] if hdri_dir.exists() else []

    if hdri_files:
        env_tex.image = bpy.data.images.load(str(hdri_files[0]))
        nt.links.new(env_tex.outputs["Color"], bg.inputs["Color"])
        print(f"[build_starter] 已自动加载 HDRI: {hdri_files[0].name}")
    else:
        bg.inputs["Color"].default_value = (0.03, 0.045, 0.075, 1.0)
        print("[build_starter] assets/hdri/ 暂无文件，已预留 Environment Texture 节点并设置暗调风暴底色")

    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def setup_stage_and_debris(num_rocks: int = 24) -> None:
    """创建 Shot 03/04 的南天门废墟平台、碎石刚体群以及金箍棒基础棒身。"""
    stage_col = prep.get_or_create_collection("Stage_Ruins")
    debris_col = prep.get_or_create_collection("Debris_Rocks")

    # 1. 废墟平台（Shot 03-04 地面碰撞体，Shot 01-02 可通过渲染/视图偏移或移至低空 Z=-12m 避免入镜）
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=10.0, depth=1.0, location=(0.0, 0.0, -0.5))
    platform = bpy.context.active_object
    platform.name = "Stage_Ruins_Platform"
    prep.move_to_collection(platform, stage_col)

    bpy.context.view_layer.objects.active = platform
    bpy.ops.rigidbody.object_add()
    platform.rigid_body.type = "PASSIVE"
    platform.rigid_body.collision_shape = "MESH"

    # 2. 散落碎石（Active 刚体，待金箍棒砸击飞溅）
    rng = random.Random(42)
    for i in range(num_rocks):
        ang = rng.uniform(0.0, 6.283)
        dist = rng.uniform(0.4, 3.8)
        x = dist * (1.0 if i % 2 == 0 else -1.0) * abs(rng.uniform(0.2, 1.0))
        y = dist * rng.uniform(-0.8, 0.8)
        size = rng.uniform(0.10, 0.28)

        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=size, location=(x, y, size * 0.8))
        rock = bpy.context.active_object
        rock.name = f"Debris_Rock_{i:02d}"
        rock.scale = (rng.uniform(0.7, 1.4), rng.uniform(0.7, 1.4), rng.uniform(0.5, 1.1))
        prep.apply_scale(rock)
        prep.move_to_collection(rock, debris_col)

    # 3. 金箍棒基础棒身（原生圆柱体，两端可后续拼装 hy3d 金箍）
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.028, depth=2.1, location=(-0.8, 0.0, 1.4))
    stick = bpy.context.active_object
    stick.name = "Jingu_Bang"
    prep.move_to_collection(stick, stage_col)

    stick_mat = bpy.data.materials.new(name="Mat_JinguBang_Body")
    stick_mat.use_nodes = True
    bsdf = stick_mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.75, 0.12, 0.06, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.85
        bsdf.inputs["Roughness"].default_value = 0.25
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.65, 0.15, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 1.5
    stick.data.materials.append(stick_mat)


def build_all() -> None:
    clear_default_scene()
    setup_world_hdri_slot()
    setup_stage_and_debris()

    # 若 assets/props_ai/ 已有导出道具，顺便导入并减面
    prep.import_ai_props()

    # 搭建物理与特效
    vfx.create_wukong_cape()
    vfx.create_wind_and_turbulence()
    vfx.create_pheasant_feathers()
    vfx.setup_erlang_third_eye_system()
    vfx.setup_debris_rigid_body(striker_name="Jingu_Bang", debris_collection_name="Debris_Rocks", frame_end=720)

    # 搭建 EEVEE Next + 灯光 + 合成器 + 4 镜头机位
    rp.configure_eevee_next(preview=False)
    rp.setup_duel_lighting()
    rp.setup_compositor()
    rp.ensure_shot_cameras()

    out_blend = PROJECT_ROOT / "scenes" / "main_battle.blend"
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"[build_starter] 初始工程已保存至: {out_blend}")


if __name__ == "__main__":
    build_all()
