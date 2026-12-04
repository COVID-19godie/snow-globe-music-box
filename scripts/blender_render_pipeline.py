"""
Blender 4.2+ EEVEE Next 渲染管线、冷暖布光与 4 镜头批渲染脚本
针对 RTX 5060 (8GB 显存) 优化：
- 自动配置 EEVEE Next 光线追踪 + 轻量化体积云参数 + AgX 电影级色彩管理
- 一键搭建孙悟空(暖金) vs 二郎神(冷青) 冷暖对撞灯光 + 双轮廓光
- 一键搭建合成器 Fog Glow 辉光节点
- 支持按镜头 (shot_01 ~ shot_04) 或全片命令行批量渲染 PNG 序列

命令行用法：
  blender scenes/main_battle.blend --background --python scripts/blender_render_pipeline.py -- --shot all
  blender scenes/main_battle.blend --background --python scripts/blender_render_pipeline.py -- --shot shot_01 --preview
"""

import argparse
import sys
from pathlib import Path
import bpy


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RENDERS_DIR = PROJECT_ROOT / "renders"

# 30 秒分镜表 (24fps, 共 720 帧)
SHOT_SPECS = {
    "shot_01": {"start": 1, "end": 144, "cam": "Cam_Shot01_Standoff", "lens": 35.0},
    "shot_02": {"start": 145, "end": 312, "cam": "Cam_Shot02_SkyCharge", "lens": 28.0},
    "shot_03": {"start": 313, "end": 528, "cam": "Cam_Shot03_Impact", "lens": 50.0},
    "shot_04": {"start": 529, "end": 720, "cam": "Cam_Shot04_Aftermath", "lens": 85.0},
}


def configure_eevee_next(preview: bool = False) -> None:
    """配置 Blender 4.2+ EEVEE Next 与 8GB 显存安全参数。"""
    scene = bpy.context.scene
    available_engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in available_engines else "BLENDER_EEVEE"

    eevee = scene.eevee
    eevee.taa_render_samples = 16 if preview else 48

    # Blender 4.2+ EEVEE Next 光线追踪与体积参数
    if hasattr(eevee, "use_raytracing"):
        eevee.use_raytracing = not preview
    if hasattr(eevee, "volumetric_tile_size"):
        eevee.volumetric_tile_size = "8" if preview else "4"
    if hasattr(eevee, "volumetric_samples"):
        eevee.volumetric_samples = 32 if preview else 64
    if hasattr(eevee, "use_shadows"):
        eevee.use_shadows = True

    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 50 if preview else 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    # AgX 色彩管理
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    print(f"[render_pipeline] 已配置 {scene.render.engine} (preview={preview}, samples={eevee.taa_render_samples})")


def setup_duel_lighting() -> None:
    """搭建悟空(暖金) vs 二郎神(冷青) 冷暖对撞布光与双轮廓光。"""
    col = bpy.data.collections.get("Duel_Lighting") or bpy.data.collections.new("Duel_Lighting")
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)

    lights_spec = [
        ("Light_Wukong_WarmKey", "AREA", (-3.5, -2.5, 3.2), (1.0, 0.55, 0.17), 95.0, 2.5),
        ("Light_Erlang_CoolKey", "AREA", (3.5, -2.5, 3.2), (0.30, 0.79, 1.0), 95.0, 2.5),
        ("Light_Wukong_Rim", "AREA", (-2.2, 3.8, 2.8), (1.0, 0.75, 0.35), 180.0, 1.8),
        ("Light_Erlang_Rim", "AREA", (2.2, 3.8, 2.8), (0.55, 0.90, 1.0), 180.0, 1.8),
    ]

    for name, ltype, loc, color, energy, size in lights_spec:
        if name in bpy.data.objects:
            continue
        ldata = bpy.data.lights.new(name=name, type=ltype)
        ldata.color = color
        ldata.energy = energy
        if hasattr(ldata, "size"):
            ldata.size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.location = loc
        col.objects.link(lobj)

    print("[render_pipeline] 已生成冷暖对撞四点布光")


def setup_compositor() -> None:
    """配置合成器 Fog Glow 辉光，强化天眼与金箍棒光效（兼容 Blender 4.2 与 5.0+）。"""
    scene = bpy.context.scene
    if hasattr(scene, "compositing_node_group"):
        tree = bpy.data.node_groups.get("Battle_Compositor") or bpy.data.node_groups.new(
            "Battle_Compositor", "CompositorNodeTree"
        )
        scene.compositing_node_group = tree
        if not any(item.in_out == "OUTPUT" for item in tree.interface.items_tree):
            tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        nodes = tree.nodes
        links = tree.links
        nodes.clear()

        rl = nodes.new("CompositorNodeRLayers")
        rl.location = (-300, 0)

        glare = nodes.new("CompositorNodeGlare")
        glare.location = (0, 0)
        glare.inputs["Type"].default_value = "Fog Glow"
        glare.inputs["Quality"].default_value = "High"
        glare.inputs["Threshold"].default_value = 1.2
        glare.inputs["Size"].default_value = 7

        comp = nodes.new("NodeGroupOutput")
        comp.location = (300, 0)

        links.new(rl.outputs["Image"], glare.inputs["Image"])
        links.new(glare.outputs["Image"], comp.inputs["Image"])
    else:
        scene.use_nodes = True
        tree = scene.node_tree
        nodes = tree.nodes
        links = tree.links
        nodes.clear()

        rl = nodes.new("CompositorNodeRLayers")
        rl.location = (-300, 0)

        glare = nodes.new("CompositorNodeGlare")
        glare.location = (0, 0)
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 1.2
        glare.size = 7

        comp = nodes.new("CompositorNodeComposite")
        comp.location = (300, 0)

        links.new(rl.outputs["Image"], glare.inputs["Image"])
        links.new(glare.outputs["Image"], comp.inputs["Image"])

    print("[render_pipeline] 已配置合成器 Fog Glow")


def ensure_shot_cameras() -> None:
    """为 4 个分镜创建基础机位与焦段（若尚未存在）。"""
    col = bpy.data.collections.get("Shot_Cameras") or bpy.data.collections.new("Shot_Cameras")
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)

    for shot_id, spec in SHOT_SPECS.items():
        cam_name = spec["cam"]
        if cam_name in bpy.data.objects:
            continue
        cdata = bpy.data.cameras.new(name=cam_name)
        cdata.lens = spec["lens"]
        cobj = bpy.data.objects.new(name=cam_name, object_data=cdata)
        cobj.location = (0.0, -5.5, 1.3)
        cobj.rotation_euler = (1.48, 0.0, 0.0)
        col.objects.link(cobj)
        print(f"[render_pipeline] 已创建分镜机位 {cam_name} ({spec['lens']}mm)")

    if not bpy.context.scene.camera:
        default_cam = bpy.data.objects.get(SHOT_SPECS["shot_01"]["cam"])
        if default_cam:
            bpy.context.scene.camera = default_cam


def render_shot(shot_id: str) -> None:
    """按镜头范围输出 PNG 序列到 renders/<shot_id>/。"""
    spec = SHOT_SPECS[shot_id]
    scene = bpy.context.scene
    cam = bpy.data.objects.get(spec["cam"])
    if cam:
        scene.camera = cam

    out_dir = RENDERS_DIR / shot_id
    out_dir.mkdir(parents=True, exist_ok=True)
    scene.frame_start = spec["start"]
    scene.frame_end = spec["end"]
    scene.render.filepath = str(out_dir / f"{shot_id}_####.png")

    print(f"[render_pipeline] 开始渲染 {shot_id} ({spec['start']}-{spec['end']} 帧) -> {out_dir}")
    bpy.ops.render.render(animation=True)


def _parse_cli_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="30s 短片 EEVEE Next 批渲染脚本")
    parser.add_argument("--shot", default="none", choices=["none", "all", *SHOT_SPECS.keys()])
    parser.add_argument("--preview", action="store_true", help="开启 50% 分辨率快速预览渲染")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_cli_args()
    configure_eevee_next(preview=args.preview)
    setup_duel_lighting()
    setup_compositor()
    ensure_shot_cameras()

    if args.shot == "all":
        for sid in SHOT_SPECS:
            render_shot(sid)
    elif args.shot != "none":
        render_shot(args.shot)
