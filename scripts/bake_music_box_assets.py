"""Blender 5.1 Asset Baker & GLB Exporter for the H5 3D Music Box.

1. Loads scenes/snow_globe.blend, carves a curved front (-Y) cutaway
   showcase window into SnowGlobe_Pedestal with brass arch bezel + glass,
   adds a side-front WindUp_Key, removes heavy render-only collections,
   and exports h5_music_box/public/models/snow_globe_stage.glb.
2. Builds the 30-note mechanical music box movement (cast bedplate,
   mainspring barrel, gear train, air-brake governor fan, 30 individually
   named graduated steel comb teeth with bass solder weights), bakes
   Cycles Ambient Occlusion maps onto the bedplate/comb/cylinder, and
   exports h5_music_box/public/models/movement_base.glb.
3. Reads each *_movement.json and bakes the exact 3D brass pin cylinder
   into h5_music_box/public/models/movement_<id>.glb.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector

ROOT = Path(r"D:\documents\3dSunvsErlang")
BLEND_PATH = ROOT / "scenes" / "snow_globe.blend"
MOVEMENTS_DIR = ROOT / "assets" / "snow_globe" / "movements"
OUT_MODELS_DIR = ROOT / "h5_music_box" / "public" / "models"
BAKE_TEX_DIR = ROOT / "assets" / "snow_globe" / "baked_textures"

# Placement of the mechanical movement inside the cutaway pedestal
MOVEMENT_ORIGIN = Vector((0.0, -1.52, 0.34))
CYLINDER_LOCAL_OFFSET = Vector((-0.08, 0.16, 0.04))  # relative to MOVEMENT_ORIGIN
CYLINDER_RADIUS = 0.22
CYLINDER_LENGTH = 0.72
PIN_HEIGHT = 0.018
PIN_RADIUS = 0.0055


def ensure_dirs() -> None:
    OUT_MODELS_DIR.mkdir(parents=True, exist_ok=True)
    BAKE_TEX_DIR.mkdir(parents=True, exist_ok=True)


def get_or_create_bsdf(mat: bpy.types.Material) -> bpy.types.ShaderNodeBsdfPrincipled:
    nt = mat.node_tree
    for n in nt.nodes:
        if n.type == "BSDF_PRINCIPLED":
            return n
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return bsdf


def make_pbr_material(
    name: str,
    base_color: tuple[float, float, float, float],
    metallic: float = 0.0,
    roughness: float = 0.4,
    transmission: float = 0.0,
    ior: float = 1.45,
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = get_or_create_bsdf(mat)
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 1.0:
        mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else "HASHED"
    return mat


def select_only(objs: list[bpy.types.Object]) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        if obj and obj.name in bpy.data.objects:
            obj.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def export_glb(objs: list[bpy.types.Object], out_path: Path, export_animations: bool = True) -> None:
    select_only(objs)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_animations=export_animations,
        export_nla_strips=export_animations,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_yup=True,
    )
    print(f"[EXPORTED] {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")


def carve_pedestal_window_and_add_key() -> list[bpy.types.Object]:
    """Modify SnowGlobe_Pedestal with a front (-Y) cutaway window and add WindUp_Key."""
    pedestal = bpy.data.objects.get("SnowGlobe_Pedestal")
    if pedestal is None:
        raise RuntimeError("SnowGlobe_Pedestal not found in snow_globe.blend")

    # Carve a curved front (-Y) showcase chamber using Boolean Difference
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.78, 0.37))
    cutter = bpy.context.active_object
    cutter.name = "_WindowCutter"
    cutter.scale = (1.58, 1.45, 0.50)
    bpy.ops.object.transform_apply(scale=True)

    # Bevel cutter edges for a rounded showcase opening
    bev = cutter.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.06
    bev.segments = 4

    mod = pedestal.modifiers.new("CutawayWindow", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    mod.solver = "EXACT"

    select_only([pedestal])
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(cutter, do_unlink=True)

    # Reposition SnowGlobe_BrassPlaque to the lower rim below the window
    plaque = bpy.data.objects.get("SnowGlobe_BrassPlaque")
    if plaque:
        plaque.location = (0.0, -2.57, 0.055)
        plaque.scale = (0.72, 0.04, 0.07)

    # Add brass arch frame & glass pane for the cutaway window
    brass_mat = bpy.data.materials.get("Mat_AgedBrass") or make_pbr_material(
        "Mat_H5Brass", (0.83, 0.64, 0.25, 1.0), metallic=0.95, roughness=0.22
    )
    velvet_mat = make_pbr_material(
        "Mat_ChamberVelvet", (0.04, 0.025, 0.02, 1.0), metallic=0.0, roughness=0.92
    )
    win_glass_mat = make_pbr_material(
        "Mat_ShowcaseGlass",
        (0.95, 0.98, 1.0, 1.0),
        metallic=0.0,
        roughness=0.03,
        transmission=0.92,
        ior=1.5,
        alpha=0.22,
    )

    col_shell = bpy.data.collections.get("SnowGlobe_Shell") or bpy.context.scene.collection

    # Inner dark chamber floor & back wall liner
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.52, 0.125))
    liner = bpy.context.active_object
    liner.name = "Pedestal_ChamberFloor"
    liner.scale = (1.52, 0.85, 0.02)
    bpy.ops.object.transform_apply(scale=True)
    liner.data.materials.append(velvet_mat)
    col_shell.objects.link(liner)
    if liner.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(liner)

    # Brass window bezel frame (4 border bars around front opening)
    bezel_parts = []
    bars = [
        ("Bezel_Top", (0.0, -2.35, 0.62), (1.64, 0.05, 0.045)),
        ("Bezel_Bot", (0.0, -2.44, 0.12), (1.64, 0.05, 0.045)),
        ("Bezel_Left", (-0.80, -2.395, 0.37), (0.045, 0.05, 0.54)),
        ("Bezel_Right", (0.80, -2.395, 0.37), (0.045, 0.05, 0.54)),
    ]
    for bname, bloc, bscale in bars:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=bloc)
        b = bpy.context.active_object
        b.name = bname
        b.scale = bscale
        bpy.ops.object.transform_apply(scale=True)
        b.data.materials.append(brass_mat)
        bezel_parts.append(b)
    select_only(bezel_parts)
    bpy.ops.object.join()
    bezel = bpy.context.active_object
    bezel.name = "Pedestal_WindowBezel"
    col_shell.objects.link(bezel)
    if bezel.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(bezel)

    # Front showcase glass pane
    bpy.ops.mesh.primitive_plane_add(
        size=1.0,
        location=(0.0, -2.39, 0.37),
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    wglass = bpy.context.active_object
    wglass.name = "Pedestal_WindowGlass"
    wglass.scale = (1.56, 0.48, 1.0)
    bpy.ops.object.transform_apply(scale=True)
    wglass.data.materials.append(win_glass_mat)
    col_shell.objects.link(wglass)
    if wglass.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(wglass)

    # Wind-Up Key on the front-right side of pedestal (+X, -Y), pointing radially outward
    key_anchor = bpy.data.objects.new("WindUp_KeyRoot", None)
    key_anchor.location = (2.10, -1.32, 0.36)
    key_anchor.rotation_euler = (0.0, 0.0, math.atan2(-1.32, 2.10))
    col_shell.objects.link(key_anchor)

    # Brass keyhole collar / escutcheon mounted flush on pedestal (non-rotating child of key_anchor)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=24,
        radius=0.095,
        depth=0.04,
        location=(0.0, 0.0, 0.0),
        rotation=(0.0, math.radians(90.0), 0.0),
    )
    collar = bpy.context.active_object
    collar.name = "WindUp_Collar"
    collar.data.materials.append(brass_mat)
    collar.parent = key_anchor
    col_shell.objects.link(collar)
    if collar.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(collar)

    # Shaft (along local +X)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=16,
        radius=0.04,
        depth=0.34,
        location=(0.17, 0.0, 0.0),
        rotation=(0.0, math.radians(90.0), 0.0),
    )
    shaft = bpy.context.active_object
    shaft.name = "WindUp_Shaft"
    shaft.data.materials.append(brass_mat)

    # Ornate butterfly wing handle (2 loops)
    wing_objs = [shaft]
    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.12,
            minor_radius=0.028,
            major_segments=24,
            minor_segments=10,
            location=(0.36, 0.0, sign * 0.115),
            rotation=(math.radians(90.0), 0.0, 0.0),
        )
        wing = bpy.context.active_object
        wing.scale = (1.25, 0.85, 1.0)
        bpy.ops.object.transform_apply(scale=True)
        wing.data.materials.append(brass_mat)
        wing_objs.append(wing)

    select_only(wing_objs)
    bpy.ops.object.join()
    key_mesh = bpy.context.active_object
    key_mesh.name = "WindUp_Key"
    key_mesh.parent = key_anchor
    col_shell.objects.link(key_mesh)
    if key_mesh.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(key_mesh)

    return [liner, bezel, wglass, key_anchor, collar, key_mesh]


def export_snow_globe_stage() -> None:
    bpy.ops.wm.open_mainfile(filepath=str(BLEND_PATH))

    # Remove exterior/render-only collections
    for col_name in ("Snow_Particles", "Windowsill_And_Night", "Camera_Rig", "Cinema_Lighting"):
        col = bpy.data.collections.get(col_name)
        if col:
            for obj in list(col.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)

    # Remove ChimneySmoke_* objects if heavy; Three.js will render crisp smoke/snow
    for obj in list(bpy.data.objects):
        if obj.name.startswith("ChimneySmoke"):
            bpy.data.objects.remove(obj, do_unlink=True)

    # Carve cutaway window and add WindUp_Key
    carve_pedestal_window_and_add_key()

    # Make glass dome thinner/cleaner for WebGL PBR transparency
    dome = bpy.data.objects.get("SnowGlobe_GlassDome")
    if dome and dome.data.materials:
        gmat = dome.data.materials[0]
        if gmat.use_nodes:
            bsdf = get_or_create_bsdf(gmat)
            bsdf.inputs["Roughness"].default_value = 0.04
            bsdf.inputs["Alpha"].default_value = 0.16

    # Collect all remaining objects in SnowGlobe_Shell and SnowGlobe_Interior
    stage_objs = []
    for col_name in ("SnowGlobe_Shell", "SnowGlobe_Interior"):
        col = bpy.data.collections.get(col_name)
        if col:
            stage_objs.extend(list(col.objects))

    export_glb(stage_objs, OUT_MODELS_DIR / "snow_globe_stage.glb", export_animations=True)


def bake_ao_texture(obj: bpy.types.Object, tex_name: str, size: int = 512) -> Path:
    """Smart-UV unwrap an object and bake a Cycles Ambient Occlusion texture."""
    select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")

    img = bpy.data.images.new(tex_name, width=size, height=size)
    out_png = BAKE_TEX_DIR / f"{tex_name}.png"
    img.filepath_raw = str(out_png)
    img.file_format = "PNG"

    mat = obj.data.materials[0]
    nt = mat.node_tree
    tex_node = nt.nodes.new("ShaderNodeTexImage")
    tex_node.image = img
    nt.nodes.active = tex_node

    # Configure Cycles AO bake
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.bake_type = "AO"
    bpy.ops.object.bake(type="AO")
    img.save()

    # Wire AO texture into Base Color multiply for baked crevices in WebGL
    bsdf = get_or_create_bsdf(mat)
    base_col = tuple(bsdf.inputs["Base Color"].default_value)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 0.55
    mix.inputs[6].default_value = base_col
    nt.links.new(tex_node.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    return out_png


def create_gear_mesh(name: str, radius: float, teeth: int, thickness: float, mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    inner_r = radius * 0.84
    outer_r = radius
    n_verts = teeth * 4
    ring_bot = []
    ring_top = []
    for i in range(n_verts):
        ang = (i / n_verts) * 2.0 * math.pi
        r = outer_r if (i % 4 in (1, 2)) else inner_r
        x = r * math.cos(ang)
        y = r * math.sin(ang)
        ring_bot.append(bm.verts.new((x, y, -thickness * 0.5)))
        ring_top.append(bm.verts.new((x, y, thickness * 0.5)))

    bm.faces.new(ring_bot[::-1])
    bm.faces.new(ring_top)
    for i in range(n_verts):
        j = (i + 1) % n_verts
        bm.faces.new([ring_bot[i], ring_bot[j], ring_top[j], ring_top[i]])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def build_and_bake_movement_base() -> None:
    """Build the 30-note mechanical movement base, bake AO maps, and export movement_base.glb."""
    bpy.ops.wm.read_factory_settings(use_empty=True)

    gunmetal_mat = make_pbr_material(
        "Mat_CastBedplate", (0.20, 0.21, 0.23, 1.0), metallic=0.88, roughness=0.38
    )
    steel_mat = make_pbr_material(
        "Mat_TunedSteelComb", (0.76, 0.79, 0.84, 1.0), metallic=0.96, roughness=0.18
    )
    brass_mat = make_pbr_material(
        "Mat_MovementBrass", (0.86, 0.67, 0.26, 1.0), metallic=0.95, roughness=0.22
    )
    solder_mat = make_pbr_material(
        "Mat_BassSolder", (0.45, 0.46, 0.49, 1.0), metallic=0.85, roughness=0.45
    )

    objs: list[bpy.types.Object] = []

    # 1. Cast Bedplate
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.09))
    bedplate = bpy.context.active_object
    bedplate.name = "Movement_Bedplate"
    bedplate.scale = (1.28, 0.62, 0.04)
    bpy.ops.object.transform_apply(scale=True)
    bev = bedplate.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.008
    bev.segments = 2
    bpy.ops.object.modifier_apply(modifier=bev.name)
    bedplate.data.materials.append(gunmetal_mat)
    objs.append(bedplate)

    # 2. Comb Base Block (aligned along X, positioned in front of cylinder at Y = -0.21)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-0.08, -0.22, -0.02))
    comb_base = bpy.context.active_object
    comb_base.name = "Comb_Base"
    comb_base.scale = (0.76, 0.11, 0.045)
    bpy.ops.object.transform_apply(scale=True)
    comb_base.data.materials.append(steel_mat)
    objs.append(comb_base)

    # 3. 30 Individually Named Steel Comb Teeth (pivot at comb_base front edge Y = -0.165)
    num_teeth = 30
    x_start = -0.415
    x_end = 0.255
    for i in range(num_teeth):
        t = i / (num_teeth - 1)
        x_pos = x_start + t * (x_end - x_start)
        # Bass teeth (i=0) are longer (0.145m), treble teeth (i=29) are shorter (0.095m)
        tooth_len = 0.145 - 0.050 * t

        # Create mesh with pivot at Y=0 (root) extending toward +Y (towards cylinder)
        bm = bmesh.new()
        w = 0.0085
        h = 0.0065
        v = [
            bm.verts.new((-w, 0.0, -h)),
            bm.verts.new((w, 0.0, -h)),
            bm.verts.new((w, 0.0, h)),
            bm.verts.new((-w, 0.0, h)),
            bm.verts.new((-w * 0.85, tooth_len, -h * 0.55)),
            bm.verts.new((w * 0.85, tooth_len, -h * 0.55)),
            bm.verts.new((w * 0.85, tooth_len, h * 0.55)),
            bm.verts.new((-w * 0.85, tooth_len, h * 0.55)),
        ]
        bm.faces.new([v[0], v[3], v[2], v[1]])
        bm.faces.new([v[4], v[5], v[6], v[7]])
        for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)):
            bm.faces.new([v[a], v[b], v[b + 4], v[a + 4]])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        mesh = bpy.data.meshes.new(f"Comb_Tooth_{i:02d}")
        bm.to_mesh(mesh)
        bm.free()

        tooth_obj = bpy.data.objects.new(f"Comb_Tooth_{i:02d}", mesh)
        bpy.context.scene.collection.objects.link(tooth_obj)
        tooth_obj.location = (x_pos, -0.165, 0.005)
        tooth_obj.data.materials.append(steel_mat)
        objs.append(tooth_obj)

        # Bass solder weights on lowest 8 teeth
        if i < 8:
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=(x_pos, -0.165 + tooth_len * 0.78, -0.004),
            )
            sw = bpy.context.active_object
            sw.name = f"Comb_Solder_{i:02d}"
            sw.scale = (0.015, 0.022 * (1.0 - i * 0.07), 0.012)
            bpy.ops.object.transform_apply(scale=True)
            sw.data.materials.append(solder_mat)
            sw.parent = tooth_obj
            objs.append(sw)

    # 4. Mainspring Barrel + Gear Train + Governor Fan on the right (+X)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=32, radius=0.13, depth=0.09, location=(0.44, 0.08, -0.02)
    )
    barrel = bpy.context.active_object
    barrel.name = "Movement_MainspringBarrel"
    barrel.data.materials.append(brass_mat)
    objs.append(barrel)

    gear1 = create_gear_mesh("Movement_Gear_Main", 0.145, 28, 0.022, brass_mat)
    gear1.location = (0.44, 0.08, 0.045)
    objs.append(gear1)

    gear2 = create_gear_mesh("Movement_Gear_Pinion", 0.075, 16, 0.022, steel_mat)
    gear2.location = (0.34, -0.08, 0.045)
    objs.append(gear2)

    gear3 = create_gear_mesh("Movement_Gear_Drive", 0.09, 20, 0.022, brass_mat)
    gear3.location = (0.32, 0.16, 0.045)
    gear3.rotation_euler = (0.0, math.radians(90.0), 0.0)
    objs.append(gear3)

    # Air-brake Governor Flywheel Fan
    gov_root = bpy.data.objects.new("Movement_Governor", None)
    gov_root.location = (0.48, -0.14, 0.09)
    bpy.context.scene.collection.objects.link(gov_root)
    objs.append(gov_root)

    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.012, depth=0.14, location=(0.0, 0.0, 0.0))
    gov_axle = bpy.context.active_object
    gov_axle.name = "Governor_Axle"
    gov_axle.data.materials.append(steel_mat)
    gov_axle.parent = gov_root
    objs.append(gov_axle)

    for b_idx in range(2):
        bpy.ops.mesh.primitive_cube_add(
            size=1.0,
            location=(0.045 if b_idx == 0 else -0.045, 0.0, 0.03),
            rotation=(math.radians(20.0 if b_idx == 0 else -20.0), 0.0, 0.0),
        )
        blade = bpy.context.active_object
        blade.name = f"Governor_Blade_{b_idx}"
        blade.scale = (0.08, 0.004, 0.048)
        bpy.ops.object.transform_apply(scale=True)
        blade.data.materials.append(brass_mat)
        blade.parent = gov_root
        objs.append(blade)

    # Bake AO textures onto Bedplate & Comb_Base
    print("Baking Cycles AO maps onto Movement_Bedplate and Comb_Base...")
    bake_ao_texture(bedplate, "movement_bedplate_ao", size=512)
    bake_ao_texture(comb_base, "comb_base_ao", size=512)

    export_glb(objs, OUT_MODELS_DIR / "movement_base.glb", export_animations=False)


def bake_pin_cylinder_glb(json_path: Path) -> None:
    """Create a 3D brass cylinder with exact mapped pins from JSON and export GLB."""
    data = json.loads(json_path.read_text(encoding="utf-8"))
    track_id = data["id"]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    brass_mat = make_pbr_material(
        f"Mat_CylinderBrass_{track_id}", (0.88, 0.70, 0.28, 1.0), metallic=0.96, roughness=0.20
    )
    pin_mat = make_pbr_material(
        f"Mat_BrassPin_{track_id}", (0.95, 0.80, 0.36, 1.0), metallic=0.98, roughness=0.14
    )
    steel_mat = make_pbr_material(
        f"Mat_AxleSteel_{track_id}", (0.72, 0.75, 0.80, 1.0), metallic=0.95, roughness=0.22
    )

    root = bpy.data.objects.new(f"Cylinder_Root_{track_id}", None)
    bpy.context.scene.collection.objects.link(root)

    # Main brass drum aligned along X-axis
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48,
        radius=CYLINDER_RADIUS,
        depth=CYLINDER_LENGTH,
        location=(0.0, 0.0, 0.0),
        rotation=(0.0, math.radians(90.0), 0.0),
    )
    drum = bpy.context.active_object
    drum.name = f"Cylinder_Drum_{track_id}"
    drum.data.materials.append(brass_mat)
    drum.parent = root

    # Bake subtle AO on drum
    bake_ao_texture(drum, f"cylinder_ao_{track_id}", size=256)

    # Steel axle
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=16,
        radius=0.025,
        depth=CYLINDER_LENGTH + 0.16,
        location=(0.0, 0.0, 0.0),
        rotation=(0.0, math.radians(90.0), 0.0),
    )
    axle = bpy.context.active_object
    axle.name = f"Cylinder_Axle_{track_id}"
    axle.data.materials.append(steel_mat)
    axle.parent = root

    # Build all pins in a single fast BMesh for ultra-clean GLB geometry
    bm = bmesh.new()
    x_start = -0.335
    x_end = 0.335
    num_teeth = data["num_teeth"]

    for pin in data["pins"]:
        tooth = pin["tooth"]
        angle = pin["angle_rad"]
        t = tooth / max(1, num_teeth - 1)
        x = x_start + t * (x_end - x_start)

        # Radial direction in YZ plane (cylinder axis is X)
        ny = math.cos(angle)
        nz = math.sin(angle)
        center = Vector((x, ny * (CYLINDER_RADIUS + PIN_HEIGHT * 0.4), nz * (CYLINDER_RADIUS + PIN_HEIGHT * 0.4)))

        # Orient local Z along (0, ny, nz)
        rot_quat = Vector((0.0, 0.0, 1.0)).rotation_difference(Vector((0.0, ny, nz)))
        mat = Matrix.Translation(center) @ rot_quat.to_matrix().to_4x4()
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=6,
            radius1=PIN_RADIUS,
            radius2=PIN_RADIUS * 0.72,
            depth=PIN_HEIGHT,
            matrix=mat,
        )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    pins_mesh = bpy.data.meshes.new(f"Cylinder_Pins_{track_id}")
    bm.to_mesh(pins_mesh)
    bm.free()

    pins_obj = bpy.data.objects.new(f"Cylinder_Pins_{track_id}", pins_mesh)
    bpy.context.scene.collection.objects.link(pins_obj)
    pins_obj.data.materials.append(pin_mat)
    pins_obj.parent = root

    export_glb([root, drum, axle, pins_obj], OUT_MODELS_DIR / f"movement_{track_id}.glb", export_animations=False)


def main() -> None:
    ensure_dirs()
    export_snow_globe_stage()
    if "--stage-only" in sys.argv:
        return
    build_and_bake_movement_base()
    for json_path in sorted(MOVEMENTS_DIR.glob("*_movement.json")):
        bake_pin_cylinder_glb(json_path)
    print("All Blender music box assets baked & exported successfully.")


if __name__ == "__main__":
    main()
