"""
构建中国工笔水墨风 3D 短片场景：《松溪双鹿图》(Twin Deer by the Pine Stream)
使用下载的 CC0 开源模型 (Quaternius Stag/Deer/Koi/Bamboo + Poly Haven pine_tree_01/rock_07)。

用法：
  blender --background --python scripts/build_gongbi_scene.py
"""

import math
from pathlib import Path
import bpy

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets" / "gongbi"
SCENES_DIR = PROJECT_ROOT / "scenes"

PAPER_COLOR = (0.85, 0.80, 0.69, 1.0)  # 宣纸暖底色
INK_COLOR = (0.045, 0.040, 0.036, 1.0)  # 焦墨色


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_gltf(filepath: Path, name_prefix: str):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(filepath))
    added = [obj for obj in bpy.data.objects if obj not in before]
    kept = []
    for obj in added:
        if obj.name.startswith("Icosphere"):
            bpy.data.objects.remove(obj, do_unlink=True)
        else:
            obj.name = f"{name_prefix}_{obj.name}"
            kept.append(obj)
    return kept


def find_root_objects(objs):
    obj_set = set(objs)
    return [o for o in objs if o.parent is None or o.parent not in obj_set]


def set_action_loop(armature_obj, action_keyword: str, frame_start: int = 1, speed: float = 1.0):
    if not armature_obj or armature_obj.type != "ARMATURE":
        return
    matched = None
    for act in bpy.data.actions:
        if action_keyword.lower() in act.name.lower():
            matched = act
            break
    if not matched:
        return
    if not armature_obj.animation_data:
        armature_obj.animation_data_create()
    track = armature_obj.animation_data.nla_tracks.new()
    track.name = matched.name
    strip = track.strips.new(matched.name, frame_start, matched)
    strip.repeat = 10.0
    strip.scale = speed


def build_gongbi_material(
    orig_mat,
    pigment_light,
    pigment_mid,
    pigment_dark,
    paper_mix: float = 0.08,
    noise_scale: float = 18.0,
    is_alpha_foliage: bool = False,
):
    """将原有材质转化为中国工笔淡彩+水墨晕染着色器 (EEVEE ShaderToRGB)。"""
    mat_name = f"Gongbi_{orig_mat.name}" if orig_mat else "Gongbi_Default"
    mat = bpy.data.materials.new(name=mat_name)
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links

    base_tex_img = None
    if orig_mat and orig_mat.node_tree:
        for n in orig_mat.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image is not None:
                iname = n.image.name.lower()
                if "nor" not in iname and "rough" not in iname and "arm" not in iname:
                    base_tex_img = n.image
                    break

    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (950, 0)

    # Lighting response via Diffuse -> ShaderToRGB
    diff = nodes.new("ShaderNodeBsdfDiffuse")
    diff.location = (-650, 200)
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-430, 200)
    links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])

    # Paper/ink granulation noise (皴法肌理)
    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-880, -150)

    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-650, -150)
    noise.inputs["Scale"].default_value = noise_scale
    noise.inputs["Detail"].default_value = 7.0
    noise.inputs["Roughness"].default_value = 0.68
    links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    # Perturb shading with ink-wash granulation
    mix_lum = nodes.new("ShaderNodeMix")
    mix_lum.data_type = "FLOAT"
    mix_lum.location = (-220, 160)
    mix_lum.inputs["Factor"].default_value = 0.22
    links.new(s2rgb.outputs["Color"], mix_lum.inputs["A"])
    links.new(noise.outputs["Fac"], mix_lum.inputs["B"])

    # Gongbi 3-stop ColorRamp (墨色 -> 淡彩 -> 留白高光)
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (20, 180)
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = 0.26
    cr.elements[0].color = pigment_dark
    cr.elements[1].position = 0.82
    cr.elements[1].color = pigment_light
    mid_el = cr.elements.new(0.54)
    mid_el.color = pigment_mid
    links.new(mix_lum.outputs["Result"], ramp.inputs["Fac"])

    # Edge ink pooling (积墨轮廓晕染) via Layer Weight Facing
    lw = nodes.new("ShaderNodeLayerWeight")
    lw.location = (-220, -130)
    lw.inputs["Blend"].default_value = 0.42

    edge_ramp = nodes.new("ShaderNodeValToRGB")
    edge_ramp.location = (20, -130)
    edge_ramp.color_ramp.elements[0].position = 0.45
    edge_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    edge_ramp.color_ramp.elements[1].position = 0.88
    edge_ramp.color_ramp.elements[1].color = (0.72, 0.72, 0.72, 1.0)
    links.new(lw.outputs["Facing"], edge_ramp.inputs["Fac"])

    mix_ink_edge = nodes.new("ShaderNodeMix")
    mix_ink_edge.data_type = "RGBA"
    mix_ink_edge.location = (310, 100)
    links.new(edge_ramp.outputs["Color"], mix_ink_edge.inputs["Factor"])
    links.new(ramp.outputs["Color"], mix_ink_edge.inputs["A"])
    mix_ink_edge.inputs["B"].default_value = pigment_dark

    # Blend subtle Xuan paper warmth
    mix_paper = nodes.new("ShaderNodeMix")
    mix_paper.data_type = "RGBA"
    mix_paper.location = (520, 100)
    mix_paper.inputs["Factor"].default_value = paper_mix
    links.new(mix_ink_edge.outputs["Result"], mix_paper.inputs["A"])
    mix_paper.inputs["B"].default_value = PAPER_COLOR

    emis = nodes.new("ShaderNodeEmission")
    emis.location = (730, 100)
    emis.inputs["Strength"].default_value = 1.0
    links.new(mix_paper.outputs["Result"], emis.inputs["Color"])

    if is_alpha_foliage and base_tex_img is not None:
        img_node = nodes.new("ShaderNodeTexImage")
        img_node.location = (200, -320)
        img_node.image = base_tex_img

        transp = nodes.new("ShaderNodeBsdfTransparent")
        transp.location = (500, -250)

        mix_shader = nodes.new("ShaderNodeMixShader")
        mix_shader.location = (760, -80)
        links.new(img_node.outputs["Alpha"], mix_shader.inputs["Fac"])
        links.new(transp.outputs["BSDF"], mix_shader.inputs[1])
        links.new(emis.outputs["Emission"], mix_shader.inputs[2])
        links.new(mix_shader.outputs["Shader"], out.inputs["Surface"])
    else:
        links.new(emis.outputs["Emission"], out.inputs["Surface"])

    return mat


def apply_gongbi_palette(objs, palette_map, default_palette):
    for obj in objs:
        if obj.type != "MESH":
            continue
        for i, slot in enumerate(obj.material_slots):
            orig = slot.material
            mname = orig.name.lower() if orig else ""
            chosen = default_palette
            is_alpha = False
            for key, pal in palette_map.items():
                if key in mname:
                    chosen = pal
                    if "twig" in key:
                        is_alpha = True
                    break
            new_mat = build_gongbi_material(
                orig,
                pigment_light=chosen[0],
                pigment_mid=chosen[1],
                pigment_dark=chosen[2],
                paper_mix=chosen[3] if len(chosen) > 3 else 0.08,
                noise_scale=chosen[4] if len(chosen) > 4 else 18.0,
                is_alpha_foliage=is_alpha,
            )
            obj.material_slots[i].material = new_mat


def create_water_plane():
    """Opaque ink-wash water surface with soft ripples (avoids stochastic alpha depth noise)."""
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    water = bpy.context.active_object
    water.name = "InkStream_Water"

    mat = bpy.data.materials.new("Gongbi_Water")
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-600, 0)

    wave = nodes.new("ShaderNodeTexWave")
    wave.location = (-350, 0)
    wave.wave_type = "RINGS"
    wave.inputs["Scale"].default_value = 2.6
    wave.inputs["Distortion"].default_value = 7.5
    wave.inputs["Detail"].default_value = 4.0
    links.new(tc.outputs["Object"], wave.inputs["Vector"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-80, 0)
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.74, 0.72, 0.64, 1.0)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (0.85, 0.80, 0.70, 1.0)
    links.new(wave.outputs["Fac"], ramp.inputs["Fac"])

    emis = nodes.new("ShaderNodeEmission")
    emis.location = (250, 0)
    links.new(ramp.outputs["Color"], emis.inputs["Color"])
    links.new(emis.outputs["Emission"], out.inputs["Surface"])

    water.data.materials.append(mat)
    return water


def create_distant_ink_mountains():
    """在远景放置几层水墨山峦剪影，体现山水画的深远意境。"""
    mountain_configs = [
        ("InkMountain_Mid", (0.5, 25.0, -0.5), (36.0, 6.0, 6.2), (0.42, 0.41, 0.38, 1.0), 12.0),
        ("InkMountain_Far", (-6.0, 40.0, -0.5), (56.0, 8.0, 10.5), (0.62, 0.60, 0.54, 1.0), 21.0),
    ]
    for name, loc, scale, col, seed in mountain_configs:
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=48, y_subdivisions=12, size=1.0, location=loc)
        m = bpy.context.active_object
        m.name = name
        m.scale = scale
        for p in m.data.polygons:
            p.use_smooth = True
        for v in m.data.vertices:
            nx = v.co.x * 3.5 + seed
            ridge = (
                0.45 * math.sin(nx * 1.3)
                + 0.25 * math.cos(nx * 2.9 + 1.1)
                + 0.15 * math.sin(nx * 5.7)
            )
            falloff = max(0.0, 1.0 - abs(v.co.y) * 1.8) * max(0.0, 1.0 - (v.co.x * 1.8) ** 2)
            v.co.z = max(0.0, (0.45 + ridge) * falloff)

        mat = bpy.data.materials.new(f"Mat_{name}")
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emis = nt.nodes.new("ShaderNodeEmission")
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.08
        ramp.color_ramp.elements[0].color = PAPER_COLOR
        ramp.color_ramp.elements[1].position = 0.72
        ramp.color_ramp.elements[1].color = col
        nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], emis.inputs["Color"])
        nt.links.new(emis.outputs["Emission"], out.inputs["Surface"])
        m.data.materials.append(mat)


def setup_world_and_lighting():
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Gongbi_Paper_World")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = PAPER_COLOR
    bg.inputs["Strength"].default_value = 0.55
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Directional sun light to create clear light/shadow contrast for gongbi fenshu
    bpy.ops.object.light_add(type="SUN", location=(6.0, -6.0, 10.0))
    sun = bpy.context.active_object
    sun.name = "Gongbi_KeySun"
    sun.data.energy = 2.4
    sun.data.angle = math.radians(18.0)
    sun.rotation_euler = (math.radians(52.0), math.radians(18.0), math.radians(42.0))

    # Subtle cool-paper fill
    bpy.ops.object.light_add(type="AREA", location=(-6.0, -4.0, 4.0))
    fill = bpy.context.active_object
    fill.name = "Gongbi_Fill"
    fill.data.energy = 45.0
    fill.data.size = 8.0


def setup_ink_compositor():
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 24
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.use_freestyle = False  # Use fast GPU Normal/Depth Kirsch ink lines in Compositor!

    view_layer = scene.view_layers[0]
    view_layer.use_pass_mist = True
    view_layer.use_pass_z = True
    scene.world.mist_settings.use_mist = True
    scene.world.mist_settings.start = 16.0
    scene.world.mist_settings.depth = 42.0
    scene.world.mist_settings.falloff = "QUADRATIC"

    if hasattr(scene, "compositing_node_group"):
        if scene.compositing_node_group is None:
            scene.compositing_node_group = bpy.data.node_groups.new("Gongbi_Compositor", "CompositorNodeTree")
        nt = scene.compositing_node_group
    else:
        scene.use_nodes = True
        nt = scene.node_tree

    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    rl = nodes.new("CompositorNodeRLayers")
    rl.location = (-800, 0)

    try:
        comp = nodes.new("CompositorNodeComposite")
    except RuntimeError:
        comp = nodes.new("NodeGroupOutput")
        if "Image" not in nt.interface.items_tree:
            nt.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    comp.location = (800, 0)

    # 1. Mist blend into Xuan Paper color (only far mountains fade)
    mix_mist = nodes.new("ShaderNodeMix")
    mix_mist.data_type = "RGBA"
    mix_mist.location = (-350, 200)
    mix_mist.inputs["B"].default_value = PAPER_COLOR
    links.new(rl.outputs["Mist"], mix_mist.inputs["Factor"])
    links.new(rl.outputs["Image"], mix_mist.inputs["A"])

    # 2. Gongbi Fine Ink Contours via Kirsch Filter on normalized Depth pass!
    depth_map = nodes.new("ShaderNodeMapRange")
    depth_map.location = (-600, -180)
    depth_map.inputs["From Min"].default_value = 2.0
    depth_map.inputs["From Max"].default_value = 22.0
    depth_map.inputs["To Min"].default_value = 0.0
    depth_map.inputs["To Max"].default_value = 1.0
    links.new(rl.outputs["Depth"], depth_map.inputs["Value"])

    kirsch = nodes.new("CompositorNodeFilter")
    kirsch.inputs["Type"].default_value = "Kirsch"
    kirsch.location = (-400, -180)
    links.new(depth_map.outputs["Result"], kirsch.inputs["Image"])

    rgb2bw = nodes.new("CompositorNodeRGBToBW")
    rgb2bw.location = (-200, -180)
    links.new(kirsch.outputs["Image"], rgb2bw.inputs["Image"])

    # Threshold & soften ink line mask (工笔铁线描)
    ink_ramp = nodes.new("ShaderNodeValToRGB")
    ink_ramp.location = (-20, -180)
    ink_ramp.color_ramp.elements[0].position = 0.045
    ink_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ink_ramp.color_ramp.elements[1].position = 0.20
    ink_ramp.color_ramp.elements[1].color = (0.92, 0.92, 0.92, 1.0)
    links.new(rgb2bw.outputs["Val"], ink_ramp.inputs["Fac"])

    # Fade ink lines in distant mist so background mountains stay soft ink-wash
    ink_mist_fade = nodes.new("ShaderNodeMath")
    ink_mist_fade.operation = "SUBTRACT"
    ink_mist_fade.location = (-20, -380)
    ink_mist_fade.inputs[0].default_value = 1.0
    links.new(rl.outputs["Mist"], ink_mist_fade.inputs[1])

    ink_mask = nodes.new("ShaderNodeMath")
    ink_mask.operation = "MULTIPLY"
    ink_mask.location = (230, -220)
    links.new(ink_ramp.outputs["Color"], ink_mask.inputs[0])
    links.new(ink_mist_fade.outputs["Value"], ink_mask.inputs[1])

    # Composite ink lines over painted image
    mix_ink = nodes.new("ShaderNodeMix")
    mix_ink.data_type = "RGBA"
    mix_ink.location = (480, 120)
    mix_ink.inputs["B"].default_value = INK_COLOR
    links.new(ink_mask.outputs["Value"], mix_ink.inputs["Factor"])
    links.new(mix_mist.outputs["Result"], mix_ink.inputs["A"])

    links.new(mix_ink.outputs["Result"], comp.inputs["Image"])


def setup_camera_and_animation():
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 144
    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100

    bpy.ops.object.camera_add(location=(-3.8, -8.8, 2.05))
    cam = bpy.context.active_object
    cam.name = "Gongbi_ScrollCam"
    scene.camera = cam

    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(-0.2, 0.8, 1.15))
    target = bpy.context.active_object
    target.name = "Cam_Target"

    c = cam.constraints.new(type="TRACK_TO")
    c.target = target
    c.track_axis = "TRACK_NEGATIVE_Z"
    c.up_axis = "UP_Y"

    cam.data.lens = 50.0
    cam.data.dof.use_dof = False

    # Slow handscroll pan + gentle push-in (frame 1 -> 144)
    cam.location = (-3.9, -9.0, 2.05)
    cam.keyframe_insert(data_path="location", frame=1)
    cam.location = (-1.4, -7.5, 1.85)
    cam.keyframe_insert(data_path="location", frame=144)

    target.location = (-0.8, 0.5, 1.05)
    target.keyframe_insert(data_path="location", frame=1)
    target.location = (0.3, 1.2, 1.38)
    target.keyframe_insert(data_path="location", frame=144)


def build_scene():
    clear_scene()
    setup_world_and_lighting()
    create_water_plane()
    create_distant_ink_mountains()

    def smooth_meshes(objs):
        for o in objs:
            if o.type == "MESH":
                for p in o.data.polygons:
                    p.use_smooth = True

    # 1. Import Stag (雄鹿) standing on main rock bank
    stag_objs = import_gltf(ASSETS_DIR / "Stag.glb", "Stag")
    smooth_meshes(stag_objs)
    for r in find_root_objects(stag_objs):
        r.rotation_mode = "XYZ"
        r.location = (0.35, 1.35, 0.52)
        r.scale = (0.42, 0.42, 0.42)
        r.rotation_euler = (0.0, 0.0, math.radians(-35.0))
        if r.type == "ARMATURE":
            set_action_loop(r, "Idle_2", frame_start=1, speed=1.2)
    apply_gongbi_palette(
        stag_objs,
        {
            "material.010": ((0.88, 0.83, 0.72, 1.0), (0.68, 0.60, 0.48, 1.0), (0.24, 0.19, 0.15, 1.0), 0.08),
            "material.011": ((0.62, 0.48, 0.34, 1.0), (0.40, 0.29, 0.20, 1.0), (0.11, 0.08, 0.06, 1.0), 0.06),
        },
        default_palette=((0.74, 0.52, 0.32, 1.0), (0.50, 0.32, 0.19, 1.0), (0.14, 0.09, 0.06, 1.0), 0.08),
    )

    # 2. Import Deer (雌鹿) grazing beside the stag
    deer_objs = import_gltf(ASSETS_DIR / "Deer.glb", "Deer")
    smooth_meshes(deer_objs)
    for r in find_root_objects(deer_objs):
        r.rotation_mode = "XYZ"
        r.location = (-1.05, 1.75, 0.44)
        r.scale = (0.36, 0.36, 0.36)
        r.rotation_euler = (0.0, 0.0, math.radians(32.0))
        if r.type == "ARMATURE":
            set_action_loop(r, "Eating", frame_start=1, speed=1.0)
    apply_gongbi_palette(
        deer_objs,
        {
            "main_light": ((0.89, 0.83, 0.72, 1.0), (0.70, 0.61, 0.49, 1.0), (0.26, 0.20, 0.15, 1.0), 0.08),
            "main_dark": ((0.54, 0.36, 0.22, 1.0), (0.35, 0.22, 0.14, 1.0), (0.11, 0.07, 0.05, 1.0), 0.06),
            "eye": ((0.14, 0.12, 0.10, 1.0), (0.07, 0.06, 0.05, 1.0), (0.02, 0.02, 0.02, 1.0), 0.02),
        },
        default_palette=((0.76, 0.54, 0.34, 1.0), (0.52, 0.35, 0.21, 1.0), (0.16, 0.10, 0.07, 1.0), 0.08),
    )

    # 3. Import Koi (双鲤戏水) swimming sideways in the open foreground stream
    koi_configs = [
        ("KoiA", (-2.6, -1.6, 0.015), (-0.4, -1.3, 0.015), math.radians(-82.0), 0.11, 1),
        ("KoiB", (-0.6, -2.1, 0.015), (-2.7, -1.8, 0.015), math.radians(98.0), 0.095, 18),
    ]
    for kname, loc_start, loc_end, rot_z, sc, offset in koi_configs:
        koi_objs = import_gltf(ASSETS_DIR / "Koi.glb", kname)
        smooth_meshes(koi_objs)
        for r in find_root_objects(koi_objs):
            r.rotation_mode = "XYZ"
            r.location = loc_start
            r.scale = (sc, sc, sc)
            r.rotation_euler = (0.0, 0.0, rot_z)
            r.keyframe_insert(data_path="location", frame=1)
            r.location = loc_end
            r.keyframe_insert(data_path="location", frame=144)
            if r.type == "ARMATURE":
                set_action_loop(r, "Swimming_Normal", frame_start=offset, speed=1.0)
        apply_gongbi_palette(
            koi_objs,
            {
                "koi_main": ((0.84, 0.28, 0.16, 1.0), (0.62, 0.16, 0.10, 1.0), (0.20, 0.05, 0.04, 1.0), 0.06),
                "koi_light": ((0.90, 0.84, 0.74, 1.0), (0.74, 0.66, 0.56, 1.0), (0.28, 0.22, 0.18, 1.0), 0.08),
            },
            default_palette=((0.18, 0.16, 0.14, 1.0), (0.09, 0.08, 0.075, 1.0), (0.03, 0.03, 0.025, 1.0), 0.05),
        )

    # 4. Import Rocks (溪石/太湖石感) - flatter river bank + rugged side stones
    rock_placements = [
        ("Rock_MainBank", (-0.35, 1.55, 0.05), (10.5, 9.0, 2.8), 12.0),
        ("Rock_LeftBank", (-2.8, 2.2, 0.15), (6.5, 6.0, 4.6), 75.0),
        ("Rock_RightBank", (2.9, 1.4, 0.15), (7.8, 7.0, 4.4), -40.0),
        ("Rock_Stream", (1.65, -1.4, -0.05), (3.6, 3.0, 1.9), 30.0),
    ]
    for rname, loc, sc, rz in rock_placements:
        r_objs = import_gltf(ASSETS_DIR / "rock_07" / "rock_07_1k.gltf", rname)
        for r in find_root_objects(r_objs):
            r.rotation_mode = "XYZ"
            r.location = loc
            r.scale = sc
            r.rotation_euler = (0.0, 0.0, math.radians(rz))
        for obj in r_objs:
            if obj.type == "MESH":
                dec = obj.modifiers.new("Gongbi_Cunfa_Decimate", "DECIMATE")
                dec.ratio = 0.08
        apply_gongbi_palette(
            r_objs,
            {},
            default_palette=((0.68, 0.64, 0.56, 1.0), (0.36, 0.34, 0.30, 1.0), (0.08, 0.075, 0.07, 1.0), 0.08, 26.0),
        )

    # 5. Import Bamboo (翠竹摇曳)
    bamboo_placements = [
        ("Bamboo_L1", ASSETS_DIR / "Bamboo_3.glb", (-3.4, 2.1, 0.2), 1.7, 15.0, 0.0),
        ("Bamboo_L2", ASSETS_DIR / "Bamboo_1.glb", (-3.8, 2.6, 0.2), 2.3, -25.0, 1.2),
        ("Bamboo_L3", ASSETS_DIR / "Bamboo_3.glb", (-2.9, 3.1, 0.2), 2.0, 65.0, 2.4),
        ("Bamboo_L4", ASSETS_DIR / "Bamboo_3.glb", (-4.1, 1.8, 0.15), 1.45, -55.0, 1.9),
        ("Bamboo_R1", ASSETS_DIR / "Bamboo_3.glb", (3.7, 2.6, 0.2), 1.8, -40.0, 0.7),
    ]
    for bname, bpath, loc, sc, rz, phase in bamboo_placements:
        b_objs = import_gltf(bpath, bname)
        smooth_meshes(b_objs)
        for r in find_root_objects(b_objs):
            r.rotation_mode = "XYZ"
            r.location = loc
            r.scale = (sc, sc, sc)
            r.rotation_euler = (0.0, 0.0, math.radians(rz))
            for f in (1, 48, 96, 144):
                sway = math.radians(2.2 * math.sin(f * 0.06 + phase))
                r.rotation_euler.x = sway
                r.keyframe_insert(data_path="rotation_euler", index=0, frame=f)
        apply_gongbi_palette(
            b_objs,
            {},
            default_palette=((0.44, 0.54, 0.38, 1.0), (0.20, 0.31, 0.20, 1.0), (0.06, 0.10, 0.07, 1.0), 0.08),
        )

    # 6. Import Pine Tree (苍松) - dramatic leaning pine framing upper right
    pine_objs = import_gltf(ASSETS_DIR / "pine_tree_01" / "pine_tree_01_1k.gltf", "Pine")
    kept_pine = []
    for obj in list(pine_objs):
        if "b_LOD0" in obj.name or "c_LOD0" in obj.name:
            bpy.data.objects.remove(obj, do_unlink=True)
        else:
            kept_pine.append(obj)
    pine_objs = kept_pine
    for r in find_root_objects(pine_objs):
        r.rotation_mode = "XYZ"
        r.location = (3.3, 2.2, -0.2)
        r.scale = (0.40, 0.40, 0.40)
        r.rotation_euler = (math.radians(12.0), math.radians(-22.0), math.radians(135.0))
    apply_gongbi_palette(
        pine_objs,
        {
            "twig": ((0.36, 0.46, 0.32, 1.0), (0.16, 0.26, 0.17, 1.0), (0.05, 0.08, 0.06, 1.0), 0.08),
        },
        default_palette=((0.42, 0.34, 0.27, 1.0), (0.20, 0.16, 0.13, 1.0), (0.05, 0.045, 0.04, 1.0), 0.08, 28.0),
    )

    setup_ink_compositor()
    setup_camera_and_animation()

    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    blend_path = SCENES_DIR / "gongbi_ink_wash.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[build_gongbi] Saved scene to {blend_path}")


if __name__ == "__main__":
    build_scene()
