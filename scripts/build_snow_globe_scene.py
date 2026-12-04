"""
Build the 22-second (528 frames @ 24fps, 1920x1080) "Snow Within Snow" (雪中之雪)
Snow Globe Reveal 3D animated scene in Blender 5.1 EEVEE Next.

Uses downloaded CC0 open-source 3D models (Quaternius medieval village, snow nature,
rigged animals; Poly Haven lanterns, PBR snow/wood textures, and lakeside night HDRI).

Usage:
  blender --background --python scripts/build_snow_globe_scene.py
"""

import math
import random
from pathlib import Path
import bmesh
import bpy
from bpy_extras import anim_utils
from mathutils import Euler, Vector

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSET_DIR = PROJECT_ROOT / "assets" / "snow_globe"
MODELS_DIR = ASSET_DIR / "models"
PH_MODELS_DIR = ASSET_DIR / "polyhaven_models"
TEXTURES_DIR = ASSET_DIR / "textures"
HDRI_DIR = ASSET_DIR / "hdri"
SCENES_DIR = PROJECT_ROOT / "scenes"

FPS = 24
TOTAL_FRAMES = 528  # 22 seconds @ 24fps

GLOBE_CENTER = Vector((0.0, 0.0, 2.25))
GLOBE_RADIUS = 2.65
TERRAIN_BASE_Z = 0.755
TERRAIN_RADIUS = 2.22


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_or_create_collection(name: str, parent=None):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        target = parent if parent else bpy.context.scene.collection
        target.children.link(col)
    return col


def move_objects_to_collection(objs, col) -> None:
    for obj in objs:
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)


def import_gltf(filepath: Path, name_prefix: str, col=None, return_actions: bool = False):
    before_objs = set(bpy.data.objects)
    before_acts = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(filepath))
    added = [o for o in bpy.data.objects if o not in before_objs]
    new_actions = [a for a in bpy.data.actions if a not in before_acts]
    kept = []
    for obj in added:
        if obj.name.startswith("Icosphere"):
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        obj.name = f"{name_prefix}_{obj.name}"
        if obj.type == "MESH":
            for poly in obj.data.polygons:
                poly.use_smooth = True
        kept.append(obj)
    if col is not None:
        move_objects_to_collection(kept, col)
    if return_actions:
        return kept, new_actions
    return kept


def find_roots(objs):
    obj_set = set(objs)
    return [o for o in objs if o.parent is None or o.parent not in obj_set]


def apply_smooth_subsurf(objs, levels: int = 0, weld_threshold: float = 0.0001) -> None:
    """Weld split glTF vertices so smooth normals interpolate cleanly without shrinking thin limbs or snow caps."""
    for obj in objs:
        if obj.type != "MESH":
            continue
        for poly in obj.data.polygons:
            poly.use_smooth = True
        weld = obj.modifiers.new("Smooth_Weld", "WELD")
        weld.merge_threshold = weld_threshold
        if levels > 0:
            subsurf = obj.modifiers.new("Smooth_Subsurf", "SUBSURF")
            subsurf.levels = min(1, levels)
            subsurf.render_levels = levels
            subsurf.boundary_smooth = "PRESERVE_CORNERS"
        else:
            # Subtle corrective smooth / weighted normal keeps silhouette intact while removing harsh faceted edges
            wn = obj.modifiers.new("Smooth_WeightedNormal", "WEIGHTED_NORMAL")
            wn.keep_sharp = True


def setup_animal_nla_sequence(objs, new_actions, clip_keywords, speed: float = 1.0):
    """Clear default glTF actions/tracks and chain a continuous 528+ frame NLA sequence."""
    armatures = [o for o in objs if o.type == "ARMATURE"]
    for arm in armatures:
        if not arm.animation_data:
            arm.animation_data_create()
        arm.animation_data.action = None
        for tr in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(tr)

        track = arm.animation_data.nla_tracks.new()
        track.name = "Continuous_Animal_Loop"
        cur_frame = 1.0
        idx = 0
        while cur_frame <= TOTAL_FRAMES + 60:
            kw = clip_keywords[idx % len(clip_keywords)]
            matched = next((a for a in new_actions if kw.lower() in a.name.lower()), None)
            if not matched and new_actions:
                matched = next((a for a in new_actions if "idle" in a.name.lower()), new_actions[0])
            if not matched:
                break
            strip = track.strips.new(f"{matched.name}_{idx}", int(round(cur_frame)), matched)
            strip.scale = speed
            strip.repeat = 1.0
            dur = max(12.0, (matched.frame_range[1] - matched.frame_range[0]) * speed)
            cur_frame += dur
            idx += 1


def load_image(path: Path, colorspace: str = "sRGB"):
    img = bpy.data.images.load(str(path), check_existing=True)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    return img


def make_principled_material(name: str):
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (200, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def create_snow_material(name: str = "Mat_Snow_Sparkle"):
    """PBR snow material with subtle subsurface scattering and micro-glint highlights."""
    mat, nt, bsdf, out = make_principled_material(name)
    nodes, links = nt.nodes, nt.links

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-900, 0)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-700, 0)
    mapping.inputs["Scale"].default_value = (3.5, 3.5, 3.5)
    links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])

    diff_path = TEXTURES_DIR / "snow_02" / "snow_02_Diffuse_1k.jpg"
    rough_path = TEXTURES_DIR / "snow_02" / "snow_02_Rough_1k.jpg"
    nor_path = TEXTURES_DIR / "snow_02" / "snow_02_nor_gl_1k.jpg"

    if diff_path.exists():
        tex_d = nodes.new("ShaderNodeTexImage")
        tex_d.image = load_image(diff_path, "sRGB")
        tex_d.location = (-450, 240)
        links.new(mapping.outputs["Vector"], tex_d.inputs["Vector"])

        tint = nodes.new("ShaderNodeMix")
        tint.data_type = "RGBA"
        tint.blend_type = "MULTIPLY"
        tint.location = (-120, 240)
        tint.inputs["Factor"].default_value = 0.18
        tint.inputs["B"].default_value = (0.96, 0.98, 1.0, 1.0)
        links.new(tex_d.outputs["Color"], tint.inputs["A"])

        bright = nodes.new("ShaderNodeBrightContrast")
        bright.location = (40, 240)
        bright.inputs["Bright"].default_value = 0.08
        links.new(tint.outputs["Result"], bright.inputs["Color"])
        links.new(bright.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (0.96, 0.98, 1.0, 1.0)

    # Sparkle micro-facets using high-frequency Voronoi mixed into Roughness
    vor = nodes.new("ShaderNodeTexVoronoi")
    vor.location = (-450, -60)
    vor.inputs["Scale"].default_value = 180.0
    links.new(tex_coord.outputs["Object"], vor.inputs["Vector"])

    sparkle_ramp = nodes.new("ShaderNodeValToRGB")
    sparkle_ramp.location = (-200, -60)
    sparkle_ramp.color_ramp.elements[0].position = 0.0
    sparkle_ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
    sparkle_ramp.color_ramp.elements[1].position = 0.14
    sparkle_ramp.color_ramp.elements[1].color = (0.58, 0.58, 0.58, 1.0)
    links.new(vor.outputs["Distance"], sparkle_ramp.inputs["Fac"])

    if rough_path.exists():
        tex_r = nodes.new("ShaderNodeTexImage")
        tex_r.image = load_image(rough_path, "Non-Color")
        tex_r.location = (-450, -320)
        links.new(mapping.outputs["Vector"], tex_r.inputs["Vector"])

        mix_r = nodes.new("ShaderNodeMix")
        mix_r.data_type = "FLOAT"
        mix_r.location = (20, -140)
        mix_r.inputs["Factor"].default_value = 0.45
        links.new(tex_r.outputs["Color"], mix_r.inputs["A"])
        links.new(sparkle_ramp.outputs["Color"], mix_r.inputs["B"])
        links.new(mix_r.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        links.new(sparkle_ramp.outputs["Color"], bsdf.inputs["Roughness"])

    if nor_path.exists():
        tex_n = nodes.new("ShaderNodeTexImage")
        tex_n.image = load_image(nor_path, "Non-Color")
        tex_n.location = (-450, -560)
        links.new(mapping.outputs["Vector"], tex_n.inputs["Vector"])
        nmap = nodes.new("ShaderNodeNormalMap")
        nmap.location = (-120, -480)
        nmap.inputs["Strength"].default_value = 0.22
        links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
        links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Subsurface Weight"].default_value = 0.30
    bsdf.inputs["Subsurface Radius"].default_value = (0.45, 0.72, 1.0)
    bsdf.inputs["Subsurface Scale"].default_value = 0.05
    bsdf.inputs["Coat Weight"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.32
    return mat


def create_dark_wood_material(name: str = "Mat_DarkWood_Frosted", add_frost_edges: bool = False):
    mat, nt, bsdf, out = make_principled_material(name)
    nodes, links = nt.nodes, nt.links

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-950, 0)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-750, 0)
    mapping.inputs["Scale"].default_value = (1.6, 1.6, 1.6)
    links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])

    diff_path = TEXTURES_DIR / "dark_wooden_planks" / "dark_wooden_planks_Diffuse_1k.jpg"
    rough_path = TEXTURES_DIR / "dark_wooden_planks" / "dark_wooden_planks_Rough_1k.jpg"
    nor_path = TEXTURES_DIR / "dark_wooden_planks" / "dark_wooden_planks_nor_gl_1k.jpg"

    if diff_path.exists():
        tex_d = nodes.new("ShaderNodeTexImage")
        tex_d.image = load_image(diff_path, "sRGB")
        tex_d.location = (-450, 250)
        links.new(mapping.outputs["Vector"], tex_d.inputs["Vector"])
        base_color_out = tex_d.outputs["Color"]
    else:
        rgb = nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = (0.08, 0.045, 0.025, 1.0)
        base_color_out = rgb.outputs[0]

    if rough_path.exists():
        tex_r = nodes.new("ShaderNodeTexImage")
        tex_r.image = load_image(rough_path, "Non-Color")
        tex_r.location = (-450, -30)
        links.new(mapping.outputs["Vector"], tex_r.inputs["Vector"])
        rough_out = tex_r.outputs["Color"]
    else:
        rough_out = None

    if add_frost_edges:
        # Subtle frost dust near the back window edge (Y > 1.8) + noise patches
        sep = nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-680, -350)
        links.new(tex_coord.outputs["Object"], sep.inputs["Vector"])

        noise = nodes.new("ShaderNodeTexNoise")
        noise.location = (-680, -520)
        noise.inputs["Scale"].default_value = 6.5
        noise.inputs["Detail"].default_value = 8.0
        links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        map_y = nodes.new("ShaderNodeMapRange")
        map_y.location = (-450, -350)
        map_y.inputs["From Min"].default_value = 1.1
        map_y.inputs["From Max"].default_value = 2.85
        links.new(sep.outputs["Y"], map_y.inputs["Value"])

        mult_frost = nodes.new("ShaderNodeMath")
        mult_frost.operation = "MULTIPLY"
        mult_frost.location = (-250, -400)
        links.new(map_y.outputs["Result"], mult_frost.inputs[0])
        links.new(noise.outputs["Fac"], mult_frost.inputs[1])

        frost_ramp = nodes.new("ShaderNodeValToRGB")
        frost_ramp.location = (-60, -400)
        frost_ramp.color_ramp.elements[0].position = 0.18
        frost_ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
        frost_ramp.color_ramp.elements[1].position = 0.55
        frost_ramp.color_ramp.elements[1].color = (0.75, 0.75, 0.75, 1)
        links.new(mult_frost.outputs["Value"], frost_ramp.inputs["Fac"])

        mix_c = nodes.new("ShaderNodeMix")
        mix_c.data_type = "RGBA"
        mix_c.location = (-60, 220)
        mix_c.inputs["B"].default_value = (0.78, 0.88, 0.98, 1.0)
        links.new(frost_ramp.outputs["Color"], mix_c.inputs["Factor"])
        links.new(base_color_out, mix_c.inputs["A"])
        links.new(mix_c.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(base_color_out, bsdf.inputs["Base Color"])

    if rough_out is not None:
        links.new(rough_out, bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = 0.42

    if nor_path.exists():
        tex_n = nodes.new("ShaderNodeTexImage")
        tex_n.image = load_image(nor_path, "Non-Color")
        tex_n.location = (-450, -280)
        links.new(mapping.outputs["Vector"], tex_n.inputs["Vector"])
        nmap = nodes.new("ShaderNodeNormalMap")
        nmap.location = (-120, -240)
        nmap.inputs["Strength"].default_value = 0.65
        links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
        links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Coat Weight"].default_value = 0.18
    bsdf.inputs["Coat Roughness"].default_value = 0.25
    return mat


def create_brass_material(name: str = "Mat_BrushedBrass"):
    mat, nt, bsdf, _ = make_principled_material(name)
    bsdf.inputs["Base Color"].default_value = (0.82, 0.61, 0.26, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.94
    bsdf.inputs["Roughness"].default_value = 0.24
    return mat


def enhance_cottage_materials(house_objs) -> None:
    """Make House_2 windows glow 2700K warm amber and dust upward roof surfaces with snow."""
    for obj in house_objs:
        if obj.type != "MESH":
            continue
        for idx, mat in enumerate(obj.data.materials):
            if mat is None:
                continue
            mname = mat.name.lower()
            if "window" in mname:
                m_new, nt, bsdf, _ = make_principled_material(f"Cottage_WindowGlow_{idx}")
                bsdf.inputs["Base Color"].default_value = (1.0, 0.72, 0.34, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.15
                bsdf.inputs["Emission Color"].default_value = (1.0, 0.56, 0.18, 1.0)
                bsdf.inputs["Emission Strength"].default_value = 8.5
                obj.data.materials[idx] = m_new
            elif any(k in mname for k in ("roof", "wood", "stone", "beige", "plaster")):
                # Add procedural top-surface snow accumulation onto existing material
                if not mat.node_tree:
                    continue
                nt = mat.node_tree
                nodes, links = nt.nodes, nt.links
                bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
                if bsdf is None:
                    continue
                geom = nodes.new("ShaderNodeNewGeometry")
                geom.location = (-700, 420)
                sep = nodes.new("ShaderNodeSeparateXYZ")
                sep.location = (-500, 420)
                links.new(geom.outputs["Normal"], sep.inputs["Vector"])

                noise = nodes.new("ShaderNodeTexNoise")
                noise.location = (-500, 260)
                noise.inputs["Scale"].default_value = 10.0
                noise.inputs["Detail"].default_value = 6.0
                links.new(geom.outputs["Position"], noise.inputs["Vector"])

                sub = nodes.new("ShaderNodeMath")
                sub.operation = "ADD"
                sub.location = (-300, 380)
                links.new(sep.outputs["Z"], sub.inputs[0])

                # Weight noise gently
                nmul = nodes.new("ShaderNodeMath")
                nmul.operation = "MULTIPLY"
                nmul.location = (-350, 240)
                nmul.inputs[1].default_value = 0.35
                links.new(noise.outputs["Fac"], nmul.inputs[0])
                links.new(nmul.outputs["Value"], sub.inputs[1])

                ramp = nodes.new("ShaderNodeValToRGB")
                ramp.location = (-120, 380)
                threshold = 0.58 if "roof" in mname else 0.78
                ramp.color_ramp.elements[0].position = threshold
                ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
                ramp.color_ramp.elements[1].position = min(0.95, threshold + 0.14)
                ramp.color_ramp.elements[1].color = (0.94, 0.94, 0.94, 1)
                links.new(sub.outputs["Value"], ramp.inputs["Fac"])

                # Capture existing Base Color input
                bc_in = bsdf.inputs["Base Color"]
                orig_link = bc_in.links[0].from_socket if bc_in.links else None
                orig_val = tuple(bc_in.default_value)

                mix_snow = nodes.new("ShaderNodeMix")
                mix_snow.data_type = "RGBA"
                mix_snow.location = (120, 340)
                mix_snow.inputs["B"].default_value = (0.92, 0.96, 1.0, 1.0)
                if orig_link:
                    links.new(orig_link, mix_snow.inputs["A"])
                else:
                    mix_snow.inputs["A"].default_value = orig_val
                links.new(ramp.outputs["Color"], mix_snow.inputs["Factor"])
                links.new(mix_snow.outputs["Result"], bc_in)


def enhance_bonfire_materials(bonfire_objs) -> None:
    for obj in bonfire_objs:
        if obj.type != "MESH":
            continue
        for idx, mat in enumerate(obj.data.materials):
            if mat and "fire" in mat.name.lower():
                m_new, nt, bsdf, _ = make_principled_material("Bonfire_EmberGlow")
                bsdf.inputs["Base Color"].default_value = (1.0, 0.45, 0.08, 1.0)
                bsdf.inputs["Emission Color"].default_value = (1.0, 0.42, 0.07, 1.0)
                bsdf.inputs["Emission Strength"].default_value = 14.0
                obj.data.materials[idx] = m_new


def enhance_lantern_glass(objs, mat_keyword: str, emission_strength: float = 12.0) -> None:
    for obj in objs:
        if obj.type != "MESH":
            continue
        for idx, mat in enumerate(obj.data.materials):
            if mat and mat_keyword.lower() in mat.name.lower():
                m_new, nt, bsdf, _ = make_principled_material(f"{mat.name}_WarmCandle")
                bsdf.inputs["Base Color"].default_value = (1.0, 0.72, 0.32, 1.0)
                bsdf.inputs["Emission Color"].default_value = (1.0, 0.58, 0.16, 1.0)
                bsdf.inputs["Emission Strength"].default_value = emission_strength
                obj.data.materials[idx] = m_new


def build_snow_terrain_inside(col, snow_mat) -> bpy.types.Object:
    """Create sculpted circular snow bed inside the globe with a gentle hill behind the cottage."""
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=96, y_subdivisions=96, size=TERRAIN_RADIUS * 2.0, location=(0, 0, TERRAIN_BASE_Z))
    terr = bpy.context.active_object
    terr.name = "Snow_Ground_Inside"
    move_objects_to_collection([terr], col)

    bm = bmesh.new()
    bm.from_mesh(terr.data)
    bm.verts.ensure_lookup_table()

    # Keep only vertices within circle + gently sculpt hills & front yard clearing
    for v in bm.verts:
        x, y = v.co.x, v.co.y
        r = math.hypot(x, y)
        # Clamp radial distance neatly inside the globe collar
        if r > TERRAIN_RADIUS:
            scale = TERRAIN_RADIUS / r
            x *= scale
            y *= scale
            v.co.x = x
            v.co.y = y
            r = TERRAIN_RADIUS

        # Gentle rolling snow mound: higher at back (+Y), flat courtyard in front-center
        back_hill = max(0.0, (y + 0.25)) * 0.18
        rim_taper = max(0.0, 1.0 - (r / TERRAIN_RADIUS) ** 4)
        ripple = 0.032 * math.sin(x * 2.2 + 0.5) * math.cos(y * 1.9 - 0.3)
        yard_flatten = 1.0 - 0.75 * math.exp(-((x + 0.1) ** 2 + (y + 0.35) ** 2) / 0.85)
        dz = max(0.0, (back_hill + ripple) * rim_taper * yard_flatten)
        # Slight edge lip tucked smoothly into brass collar
        if r > TERRAIN_RADIUS * 0.95:
            dz -= (r - TERRAIN_RADIUS * 0.95) * 0.22
        v.co.z = dz

    bm.to_mesh(terr.data)
    bm.free()

    for poly in terr.data.polygons:
        poly.use_smooth = True
    terr.data.materials.append(snow_mat)
    return terr


def build_globe_pedestal(col, dark_wood_mat, brass_mat) -> None:
    """Build an ornate lathe-turned dark walnut and brushed brass snow globe pedestal."""
    # Profile points (radius, z) from Z=0.0 up to Z=0.78
    wood_profile = [
        (2.68, 0.00),
        (2.70, 0.07),
        (2.58, 0.14),
        (2.44, 0.24),
        (2.38, 0.40),
        (2.46, 0.56),
        (2.34, 0.68),
        (2.26, 0.74),
        (0.00, 0.74),
    ]
    mesh = bpy.data.meshes.new("SnowGlobe_Pedestal_Mesh")
    obj = bpy.data.objects.new("SnowGlobe_Pedestal", mesh)
    col.objects.link(obj)

    bm = bmesh.new()
    segs = 80
    rings = []
    for rad, z in wood_profile:
        if rad == 0.0:
            center_v = bm.verts.new((0.0, 0.0, z))
            rings.append([center_v])
        else:
            ring = []
            for s in range(segs):
                a = 2.0 * math.pi * s / segs
                ring.append(bm.verts.new((rad * math.cos(a), rad * math.sin(a), z)))
            rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        if len(r1) == 1:
            c = r1[0]
            for s in range(segs):
                bm.faces.new((r0[s], r0[(s + 1) % segs], c))
        else:
            for s in range(segs):
                ns = (s + 1) % segs
                bm.faces.new((r0[s], r0[ns], r1[ns], r1[s]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.materials.append(dark_wood_mat)

    # Brushed brass trim rings (bottom foot ring & upper glass collar ring)
    for r_idx, (rad_maj, rad_min, z_pos) in enumerate([(2.66, 0.045, 0.08), (2.25, 0.06, 0.75)]):
        bpy.ops.mesh.primitive_torus_add(
            major_segments=80,
            minor_segments=20,
            major_radius=rad_maj,
            minor_radius=rad_min,
            location=(0.0, 0.0, z_pos),
        )
        ring = bpy.context.active_object
        ring.name = f"SnowGlobe_BrassRing_{r_idx}"
        move_objects_to_collection([ring], col)
        for p in ring.data.polygons:
            p.use_smooth = True
        ring.data.materials.append(brass_mat)

    # Front curved brass plaque
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -2.41, 0.38))
    plaque = bpy.context.active_object
    plaque.name = "SnowGlobe_BrassPlaque"
    plaque.scale = (0.76, 0.08, 0.24)
    move_objects_to_collection([plaque], col)
    bev = plaque.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.02
    bev.segments = 3
    plaque.data.materials.append(brass_mat)


def build_glass_dome(col) -> tuple:
    """Create the crystal glass snow globe dome with seamless camera-crossing transition."""
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=96,
        ring_count=64,
        radius=GLOBE_RADIUS,
        location=GLOBE_CENTER,
    )
    dome = bpy.context.active_object
    dome.name = "SnowGlobe_GlassDome"
    move_objects_to_collection([dome], col)

    # Trim vertices below Z = 0.73 so the glass seats cleanly into the brass collar
    bm = bmesh.new()
    bm.from_mesh(dome.data)
    bm.verts.ensure_lookup_table()
    cutoff_local_z = 0.73 - GLOBE_CENTER.z
    to_del = [v for v in bm.verts if v.co.z < cutoff_local_z]
    bmesh.ops.delete(bm, geom=to_del, context="VERTS")
    bm.to_mesh(dome.data)
    bm.free()

    for p in dome.data.polygons:
        p.use_smooth = True

    mat = bpy.data.materials.new("Mat_SnowGlobe_CrystalGlass")
    mat.surface_render_method = "BLENDED"
    mat.show_transparent_back = False
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (800, 0)

    # Glass surface (reflective glossy + frosty edge coat)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 140)
    bsdf.inputs["Base Color"].default_value = (0.86, 0.94, 1.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.03
    bsdf.inputs["IOR"].default_value = 1.50
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.02
    bsdf.inputs["Specular IOR Level"].default_value = 0.9

    # Frost near the bottom rim & Fresnel rim reflection
    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-780, -100)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-560, -240)
    links.new(tex_coord.outputs["Object"], sep.inputs["Vector"])

    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-560, -40)
    noise.inputs["Scale"].default_value = 14.0
    noise.inputs["Detail"].default_value = 8.0
    links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    # Lower rim frost mask (local z < -0.95 -> near brass collar)
    rim_map = nodes.new("ShaderNodeMapRange")
    rim_map.location = (-340, -240)
    rim_map.inputs["From Min"].default_value = -0.75
    rim_map.inputs["From Max"].default_value = -1.48
    links.new(sep.outputs["Z"], rim_map.inputs["Value"])

    frost_mult = nodes.new("ShaderNodeMath")
    frost_mult.operation = "MULTIPLY"
    frost_mult.location = (-120, -160)
    links.new(rim_map.outputs["Result"], frost_mult.inputs[0])
    links.new(noise.outputs["Fac"], frost_mult.inputs[1])

    lw = nodes.new("ShaderNodeLayerWeight")
    lw.location = (-340, 160)
    lw.inputs["Blend"].default_value = 0.32

    # Base exterior alpha = Fresnel * 0.78 + bottom_frost * 0.42 + tiny center sheen 0.04
    fresnel_scale = nodes.new("ShaderNodeMath")
    fresnel_scale.operation = "MULTIPLY"
    fresnel_scale.location = (-120, 160)
    fresnel_scale.inputs[1].default_value = 0.80
    links.new(lw.outputs["Fresnel"], fresnel_scale.inputs[0])

    add_rim = nodes.new("ShaderNodeMath")
    add_rim.operation = "ADD"
    add_rim.location = (80, 100)
    links.new(fresnel_scale.outputs["Value"], add_rim.inputs[0])
    links.new(frost_mult.outputs["Value"], add_rim.inputs[1])

    # Keyframed exterior reveal visibility multiplier (0.0 inside -> 1.0 outside)
    reveal_val = nodes.new("ShaderNodeValue")
    reveal_val.name = "GlassRevealFactor"
    reveal_val.label = "GlassRevealFactor"
    reveal_val.location = (-120, -340)
    reveal_val.outputs[0].default_value = 0.0

    # When Backfacing == 1 (looking out from inside), make glass transparent
    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (-120, 320)
    inv_back = nodes.new("ShaderNodeMath")
    inv_back.operation = "SUBTRACT"
    inv_back.location = (80, 320)
    inv_back.inputs[0].default_value = 1.0
    links.new(geom.outputs["Backfacing"], inv_back.inputs[1])

    mult_vis = nodes.new("ShaderNodeMath")
    mult_vis.operation = "MULTIPLY"
    mult_vis.location = (280, -40)
    links.new(add_rim.outputs["Value"], mult_vis.inputs[0])
    links.new(reveal_val.outputs[0], mult_vis.inputs[1])

    mult_front = nodes.new("ShaderNodeMath")
    mult_front.operation = "MULTIPLY"
    mult_front.location = (440, 40)
    mult_front.use_clamp = True
    links.new(mult_vis.outputs["Value"], mult_front.inputs[0])
    links.new(inv_back.outputs["Value"], mult_front.inputs[1])

    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (220, -180)
    mix_shader = nodes.new("ShaderNodeMixShader")
    mix_shader.location = (600, 20)
    links.new(mult_front.outputs["Value"], mix_shader.inputs["Fac"])
    links.new(transp.outputs["BSDF"], mix_shader.inputs[1])
    links.new(bsdf.outputs["BSDF"], mix_shader.inputs[2])
    links.new(mix_shader.outputs["Shader"], out.inputs["Surface"])

    # Animate smooth glass emergence dynamically via return ref (keyframed in setup_camera_choreography)
    reveal_val.outputs[0].default_value = 0.0
    dome.data.materials.append(mat)
    dome.visible_shadow = False
    return dome, reveal_val


def build_windowsill_and_window(col, dark_wood_frosted_mat, dark_wood_mat, snow_mat) -> None:
    """Create frosted wooden windowsill and multi-pane frosted winter window behind the globe."""
    # Thick rustic windowsill table top (Z <= 0.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.2, -0.22))
    sill = bpy.context.active_object
    sill.name = "Windowsill_Table"
    sill.scale = (16.0, 9.2, 0.44)
    move_objects_to_collection([sill], col)
    bev = sill.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.03
    bev.segments = 3
    sill.data.materials.append(dark_wood_frosted_mat)

    # Window ledge molding at Y = 3.15
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 3.25, 0.06))
    ledge = bpy.context.active_object
    ledge.name = "Window_LedgeTrim"
    ledge.scale = (16.0, 0.55, 0.12)
    move_objects_to_collection([ledge], col)
    ledge.data.materials.append(dark_wood_frosted_mat)

    # Multi-pane Window Frame around Y = 3.35
    frame_parts = [
        ("WinFrame_Bot", (0.0, 3.38, 0.25), (12.0, 0.28, 0.28)),
        ("WinFrame_Top", (0.0, 3.38, 6.80), (12.0, 0.28, 0.35)),
        ("WinFrame_Left", (-5.8, 3.38, 3.5), (0.35, 0.28, 6.8)),
        ("WinFrame_Right", (5.8, 3.38, 3.5), (0.35, 0.28, 6.8)),
        # Inner mullions creating classic 6-pane window
        ("WinMullion_V1", (-2.1, 3.38, 3.5), (0.14, 0.18, 6.4)),
        ("WinMullion_V2", (2.1, 3.38, 3.5), (0.14, 0.18, 6.4)),
        ("WinMullion_H1", (0.0, 3.38, 3.65), (11.5, 0.18, 0.14)),
        # Cozy interior room walls surrounding the window so no exterior leaks at screen edges
        ("RoomWall_Left",  (-11.8, 3.38, 3.5), (12.0, 0.40, 12.0)),
        ("RoomWall_Right", ( 11.8, 3.38, 3.5), (12.0, 0.40, 12.0)),
        ("RoomWall_Top",   (  0.0, 3.38, 9.8), (30.0, 0.40,  6.0)),
    ]
    for pname, loc, sc in frame_parts:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        p = bpy.context.active_object
        p.name = pname
        p.scale = sc
        move_objects_to_collection([p], col)
        p.data.materials.append(dark_wood_mat)

    # Frosted Window Glass Pane with procedural ice-crystal border
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 3.40, 3.55), rotation=(math.radians(90.0), 0.0, 0.0))
    pane = bpy.context.active_object
    pane.name = "Window_FrostedGlass"
    pane.scale = (11.4, 6.5, 1.0)
    move_objects_to_collection([pane], col)

    fmat = bpy.data.materials.new("Mat_Window_FrostedGlass")
    fmat.surface_render_method = "BLENDED"
    nt = fmat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (700, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (180, 120)
    bsdf.inputs["Base Color"].default_value = (0.76, 0.88, 1.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Coat Weight"].default_value = 0.6

    uv = nodes.new("ShaderNodeTexCoord")
    uv.location = (-750, 0)
    # Distance from pane center -> frost builds toward outer edges & corners
    sub_c = nodes.new("ShaderNodeVectorMath")
    sub_c.operation = "SUBTRACT"
    sub_c.location = (-540, -100)
    sub_c.inputs[1].default_value = (0.5, 0.5, 0.0)
    links.new(uv.outputs["UV"], sub_c.inputs[0])

    vlen = nodes.new("ShaderNodeVectorMath")
    vlen.operation = "LENGTH"
    vlen.location = (-360, -100)
    links.new(sub_c.outputs["Vector"], vlen.inputs[0])

    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-540, 140)
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 9.0
    noise.inputs["Roughness"].default_value = 0.72
    links.new(uv.outputs["UV"], noise.inputs["Vector"])

    add_f = nodes.new("ShaderNodeMath")
    add_f.operation = "ADD"
    add_f.location = (-160, 0)
    links.new(vlen.outputs["Value"], add_f.inputs[0])

    mul_n = nodes.new("ShaderNodeMath")
    mul_n.operation = "MULTIPLY"
    mul_n.location = (-340, 140)
    mul_n.inputs[1].default_value = 0.42
    links.new(noise.outputs["Fac"], mul_n.inputs[0])
    links.new(mul_n.outputs["Value"], add_f.inputs[1])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (20, 0)
    ramp.color_ramp.elements[0].position = 0.48
    ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
    ramp.color_ramp.elements[1].position = 0.86
    ramp.color_ramp.elements[1].color = (0.48, 0.48, 0.48, 1.0)
    links.new(add_f.outputs["Value"], ramp.inputs["Fac"])

    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (180, -140)
    mix_s = nodes.new("ShaderNodeMixShader")
    mix_s.location = (460, 20)
    links.new(ramp.outputs["Color"], mix_s.inputs["Fac"])
    links.new(transp.outputs["BSDF"], mix_s.inputs[1])
    links.new(bsdf.outputs["BSDF"], mix_s.inputs[2])
    links.new(mix_s.outputs["Shader"], out.inputs["Surface"])

    pane.data.materials.append(fmat)
    pane.visible_shadow = False

    # Deep midnight blue winter night backdrop outside the window (Y=17.5)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 17.5, 4.5), rotation=(math.radians(90.0), 0.0, 0.0))
    sky = bpy.context.active_object
    sky.name = "Exterior_MidnightBackdrop"
    sky.scale = (34.0, 18.0, 1.0)
    move_objects_to_collection([sky], col)
    sky.visible_shadow = False

    smat, snt, sbsdf, _ = make_principled_material("Mat_MidnightSky")
    snodes, slinks = snt.nodes, snt.links
    scoord = snodes.new("ShaderNodeTexCoord")
    scoord.location = (-500, 0)
    ssep = snodes.new("ShaderNodeSeparateXYZ")
    ssep.location = (-320, 0)
    slinks.new(scoord.outputs["UV"], ssep.inputs["Vector"])
    sramp = snodes.new("ShaderNodeValToRGB")
    sramp.location = (-120, 0)
    sramp.color_ramp.elements[0].position = 0.0
    sramp.color_ramp.elements[0].color = (0.015, 0.042, 0.115, 1.0)
    sramp.color_ramp.elements[1].position = 0.85
    sramp.color_ramp.elements[1].color = (0.005, 0.014, 0.045, 1.0)
    slinks.new(ssep.outputs["Y"], sramp.inputs["Fac"])
    sbsdf.inputs["Base Color"].default_value = (0.008, 0.02, 0.06, 1.0)
    sbsdf.inputs["Roughness"].default_value = 1.0
    slinks.new(sramp.outputs["Color"], sbsdf.inputs["Emission Color"])
    sbsdf.inputs["Emission Strength"].default_value = 1.35
    sky.data.materials.append(smat)

    # Tiny snow drift cushion sitting along the exterior window bottom ledge (Y=3.68)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 3.72, 0.14))
    ext_snow = bpy.context.active_object
    ext_snow.name = "Exterior_LedgeSnow"
    ext_snow.scale = (12.0, 0.55, 0.22)
    move_objects_to_collection([ext_snow], col)
    subd = ext_snow.modifiers.new("Subsurf", "SUBSURF")
    subd.levels = 2
    subd.render_levels = 2
    ext_snow.data.materials.append(snow_mat)


def add_chimney_and_smoke(col, cottage_loc: Vector, cottage_rot_deg: float, cottage_scale: float) -> None:
    """Emit soft wispy smoke puffs directly from House_2's built-in stone chimney."""
    # Local chimney top inside House_2.glb is (-0.895, 0.342, 2.982)
    local_mouth = Vector((-0.895, 0.342, 2.982)) * cottage_scale
    rot_mat = Euler((0.0, 0.0, math.radians(cottage_rot_deg)), "XYZ").to_matrix()
    mouth = cottage_loc + (rot_mat @ local_mouth) + Vector((0.0, 0.0, 0.04))

    # Soft wispy smoke puff material
    smat = bpy.data.materials.new("Mat_ChimneySmoke")
    smat.surface_render_method = "BLENDED"
    nt = smat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    bsdf_s = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_s.location = (180, 0)
    bsdf_s.inputs["Base Color"].default_value = (0.85, 0.90, 0.98, 1.0)
    bsdf_s.inputs["Roughness"].default_value = 1.0
    bsdf_s.inputs["Emission Color"].default_value = (0.55, 0.72, 0.95, 1.0)
    bsdf_s.inputs["Emission Strength"].default_value = 0.16

    lw = nodes.new("ShaderNodeLayerWeight")
    lw.location = (-280, -140)
    lw.inputs["Blend"].default_value = 0.35
    inv = nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.location = (-80, -140)
    inv.inputs[0].default_value = 1.0
    links.new(lw.outputs["Facing"], inv.inputs[1])

    fade_mul = nodes.new("ShaderNodeMath")
    fade_mul.operation = "MULTIPLY"
    fade_mul.location = (60, -140)
    fade_mul.inputs[1].default_value = 0.065
    links.new(inv.outputs["Value"], fade_mul.inputs[0])
    links.new(fade_mul.outputs["Value"], bsdf_s.inputs["Alpha"])
    links.new(bsdf_s.outputs["BSDF"], out.inputs["Surface"])

    # Create 14 gently rising & curling wispy smoke puffs (with CONSTANT wrap so puffs never snap downward)
    cycle = 140
    for i in range(14):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.055, location=mouth)
        puff = bpy.context.active_object
        puff.name = f"Chimney_SmokePuff_{i:02d}"
        move_objects_to_collection([puff], col)
        puff.visible_shadow = False
        for p in puff.data.polygons:
            p.use_smooth = True
        puff.data.materials.append(smat)

        phase_offset = i * (cycle // 14)
        prev_cyc = (1 + phase_offset) // cycle
        wrap_frames = set()
        for f in range(1, TOTAL_FRAMES + 1, 4):
            cyc = (f + phase_offset) // cycle
            if cyc != prev_cyc and f > 1:
                puff.location = mouth + Vector((0.24, 0.10, 0.85))
                puff.scale = (0.001, 0.001, 0.001)
                puff.keyframe_insert("location", frame=f - 1)
                puff.keyframe_insert("scale", frame=f - 1)
                wrap_frames.add(f - 1)
            prev_cyc = cyc

            t = ((f + phase_offset) % cycle) / float(cycle)
            drift_x = 0.24 * (t ** 1.2) + 0.045 * math.sin(t * 7.5 + i * 0.9)
            drift_y = 0.10 * t + 0.035 * math.cos(t * 6.0 + i * 0.7)
            rise_z = 0.85 * t
            puff.location = mouth + Vector((drift_x, drift_y, rise_z))
            sc = max(0.001, 0.35 + 2.1 * math.sin(t * math.pi))
            puff.scale = (sc * 1.1, sc * 1.1, sc * 0.72)
            puff.keyframe_insert("location", frame=f)
            puff.keyframe_insert("scale", frame=f)

        for fc in _get_fcurves(puff):
            for kp in fc.keyframe_points:
                if int(round(kp.co.x)) in wrap_frames:
                    kp.interpolation = "CONSTANT"


def _get_fcurves(obj):
    ad = obj.animation_data
    if not ad or not ad.action:
        return []
    if hasattr(ad.action, "fcurves"):
        return ad.action.fcurves
    cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
    return cb.fcurves if cb else []


def _animate_falling_flake(obj, x_fn, y_fn, z_min: float, z_max: float, t_offset: float, fall_speed: float, base_scale: float) -> None:
    """Keyframe downward-only snow motion with CONSTANT wrap & scale fade so snow never flies upward."""
    prev_cyc = int(t_offset + 1 * fall_speed)
    wrap_frames = set()
    for f in range(1, TOTAL_FRAMES + 1, 4):
        raw = t_offset + f * fall_speed
        cyc = int(raw)
        if cyc != prev_cyc and f > 1:
            # Hold invisible at bottom on f-1, teleport to top at f with scale=0
            obj.location = (x_fn(f - 1), y_fn(f - 1), z_min)
            obj.scale = (0.0, 0.0, 0.0)
            obj.keyframe_insert("location", frame=f - 1)
            obj.keyframe_insert("scale", frame=f - 1)
            wrap_frames.add(f - 1)
        prev_cyc = cyc

        prog = raw % 1.0
        z = z_max - prog * (z_max - z_min)
        fade = min(1.0, prog / 0.08, (1.0 - prog) / 0.08)
        sc = base_scale * max(0.0, fade)
        obj.location = (x_fn(f), y_fn(f), z)
        obj.scale = (sc, sc, sc)
        obj.keyframe_insert("location", frame=f)
        obj.keyframe_insert("scale", frame=f)

    for fc in _get_fcurves(obj):
        for kp in fc.keyframe_points:
            if int(round(kp.co.x)) in wrap_frames:
                kp.interpolation = "CONSTANT"
            elif fc.data_path == "location":
                kp.interpolation = "LINEAR"


def create_snow_particles(col) -> None:
    """Create deterministic swirling snowflakes inside the globe and quiet blue snow outside the window."""
    # 1. Inside globe warm-lit snowflakes (smooth high-subdiv tiny motes)
    in_mat, _, bsdf_in, _ = make_principled_material("Mat_Snowflake_Inside")
    bsdf_in.inputs["Base Color"].default_value = (1.0, 0.98, 0.96, 1.0)
    bsdf_in.inputs["Roughness"].default_value = 0.25
    bsdf_in.inputs["Emission Color"].default_value = (0.92, 0.96, 1.0, 1.0)
    bsdf_in.inputs["Emission Strength"].default_value = 1.45

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.0085)
    proto_in = bpy.context.active_object
    proto_in.name = "Proto_Snowflake_Inside"
    proto_in.data.materials.append(in_mat)
    proto_mesh_in = proto_in.data
    bpy.data.objects.remove(proto_in, do_unlink=True)

    rng = random.Random(20261203)
    inside_count = 230
    for idx in range(inside_count):
        obj = bpy.data.objects.new(f"SnowIn_{idx:03d}", proto_mesh_in)
        col.objects.link(obj)
        obj.visible_shadow = False

        rad = rng.uniform(0.32, TERRAIN_RADIUS * 0.90)
        angle0 = rng.uniform(0.0, 2.0 * math.pi)
        z_min = TERRAIN_BASE_Z + 0.08
        z_max = GLOBE_CENTER.z + math.sqrt(max(0.1, (GLOBE_RADIUS - 0.18) ** 2 - rad ** 2))
        if z_max <= z_min + 0.3:
            z_max = z_min + 0.8
        t_offset = rng.random()
        fall_speed = rng.uniform(0.0020, 0.0042)
        swirl_speed = rng.uniform(0.009, 0.022)
        fl_scale = rng.uniform(0.60, 1.30)

        _animate_falling_flake(
            obj,
            x_fn=lambda f, r=rad, a0=angle0, ss=swirl_speed, i=idx: (r + 0.07 * math.sin(f * 0.05 + i * 0.7)) * math.cos(a0 + f * ss + 0.35 * math.sin(f * 0.03 + i)),
            y_fn=lambda f, r=rad, a0=angle0, ss=swirl_speed, i=idx: (r + 0.07 * math.sin(f * 0.05 + i * 0.7)) * math.sin(a0 + f * ss + 0.35 * math.sin(f * 0.03 + i)),
            z_min=z_min,
            z_max=z_max,
            t_offset=t_offset,
            fall_speed=fall_speed,
            base_scale=fl_scale,
        )

    # 2. Exterior quiet blue snow outside the window (Y = 4.2 .. 12.5)
    out_mat, _, bsdf_out, _ = make_principled_material("Mat_Snowflake_Outside")
    bsdf_out.inputs["Base Color"].default_value = (0.76, 0.90, 1.0, 1.0)
    bsdf_out.inputs["Emission Color"].default_value = (0.58, 0.82, 1.0, 1.0)
    bsdf_out.inputs["Emission Strength"].default_value = 2.0

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.018)
    proto_out = bpy.context.active_object
    proto_out.name = "Proto_Snowflake_Outside"
    proto_out.data.materials.append(out_mat)
    proto_mesh_out = proto_out.data
    bpy.data.objects.remove(proto_out, do_unlink=True)

    outside_count = 170
    for idx in range(outside_count):
        obj = bpy.data.objects.new(f"SnowOut_{idx:03d}", proto_mesh_out)
        col.objects.link(obj)
        obj.visible_shadow = False
        x0 = rng.uniform(-6.2, 6.2)
        y0 = rng.uniform(4.2, 11.5)
        t_offset = rng.random()
        fall_speed = rng.uniform(0.0018, 0.0038)
        sc = rng.uniform(0.6, 1.65)
        _animate_falling_flake(
            obj,
            x_fn=lambda f, x_start=x0, i=idx: x_start + 0.35 * math.sin(f * 0.025 + i) + 0.0018 * f,
            y_fn=lambda f, y_fixed=y0: y_fixed,
            z_min=0.0,
            z_max=7.2,
            t_offset=t_offset,
            fall_speed=fall_speed,
            base_scale=sc,
        )


def setup_world_and_volumetrics() -> None:
    scene = bpy.context.scene
    world = bpy.data.worlds.new("SnowNight_World")
    scene.world = world
    nt = world.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (600, 0)
    bg = nodes.new("ShaderNodeBackground")
    bg.location = (250, 100)
    bg.inputs["Strength"].default_value = 0.24

    hdri_path = HDRI_DIR / "lakeside_night_2k.exr"
    if hdri_path.exists():
        tex_coord = nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-550, 100)
        mapping = nodes.new("ShaderNodeMapping")
        mapping.location = (-350, 100)
        mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(145.0))
        links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])

        env = nodes.new("ShaderNodeTexEnvironment")
        env.location = (-120, 100)
        env.image = load_image(hdri_path, "Linear Rec.709")
        links.new(mapping.outputs["Vector"], env.inputs["Vector"])

        tint = nodes.new("ShaderNodeMix")
        tint.data_type = "RGBA"
        tint.blend_type = "MULTIPLY"
        tint.location = (80, 100)
        tint.inputs["Factor"].default_value = 0.85
        tint.inputs["B"].default_value = (0.06, 0.16, 0.42, 1.0)
        links.new(env.outputs["Color"], tint.inputs["A"])
        links.new(tint.outputs["Result"], bg.inputs["Color"])
    else:
        bg.inputs["Color"].default_value = (0.02, 0.05, 0.12, 1.0)

    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Gentle atmospheric volumetric domain for warm-lantern halos & blue moonlight haze
    vol_col = get_or_create_collection("Volumetrics")
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 3.0, 3.5))
    vbox = bpy.context.active_object
    vbox.name = "Atmosphere_VolumeBox"
    vbox.scale = (26.0, 26.0, 14.0)
    move_objects_to_collection([vbox], vol_col)
    vbox.display_type = "WIRE"

    vmat = bpy.data.materials.new("Mat_WinterHazeVolume")
    vnt = vmat.node_tree
    vnodes, vlinks = vnt.nodes, vnt.links
    vnodes.clear()
    vout = vnodes.new("ShaderNodeOutputMaterial")
    vout.location = (400, 0)
    pvol = vnodes.new("ShaderNodeVolumePrincipled")
    pvol.location = (100, 0)
    pvol.inputs["Color"].default_value = (0.58, 0.74, 0.98, 1.0)
    pvol.inputs["Density"].default_value = 0.0085
    pvol.inputs["Anisotropy"].default_value = 0.55
    vlinks.new(pvol.outputs["Volume"], vout.inputs["Volume"])
    vbox.data.materials.append(vmat)


def add_light(col, name: str, ltype: str, loc, color, energy: float, size: float = 0.5, rot=(0, 0, 0), cast_shadow: bool = True):
    ldata = bpy.data.lights.new(name=name, type=ltype)
    ldata.color = color
    ldata.energy = energy
    ldata.use_shadow = cast_shadow
    if hasattr(ldata, "shadow_soft_size"):
        ldata.shadow_soft_size = size
    if hasattr(ldata, "size") and ltype == "AREA":
        ldata.size = size
    if hasattr(ldata, "angle") and ltype == "SUN":
        ldata.angle = math.radians(8.0)
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    lobj.location = loc
    lobj.rotation_euler = rot
    col.objects.link(lobj)
    return lobj


def setup_lighting(col, cottage_loc: Vector, lantern_in_loc: Vector, bonfire_loc: Vector, sill_lantern_loc: Vector) -> None:
    """Dual-tone cinema lighting: 2700K warm cottage/lanterns vs tranquil icy-blue moonlight."""
    # 1. Interior warm cottage window spill lights (front-left arched windows & upper gable)
    add_light(
        col,
        "Light_Cottage_FrontWarm",
        "POINT",
        cottage_loc + Vector((-0.55, -0.58, 0.58)),
        (1.0, 0.56, 0.18),
        energy=18.0,
        size=0.30,
    )
    add_light(
        col,
        "Light_Cottage_SideWarm",
        "POINT",
        cottage_loc + Vector((0.35, -0.52, 0.55)),
        (1.0, 0.58, 0.20),
        energy=11.0,
        size=0.28,
        cast_shadow=False,
    )

    # 2. Interior wooden lantern warm glow (lights up the fox & snow path)
    add_light(
        col,
        "Light_LanternInside_Warm",
        "POINT",
        lantern_in_loc + Vector((0.0, 0.0, 0.24)),
        (1.0, 0.64, 0.26),
        energy=16.0,
        size=0.28,
    )

    # Soft cozy bounce light in front of Fox & Husky so smoothed curves have velvety shading
    add_light(
        col,
        "Light_Courtyard_SoftFill",
        "AREA",
        (-0.25, -1.65, 1.35),
        (1.0, 0.84, 0.68),
        energy=3.8,
        size=1.4,
        rot=(math.radians(78.0), 0.0, math.radians(-10.0)),
    )

    # 3. Flickering bonfire warm light
    bf_light = add_light(
        col,
        "Light_Bonfire_Flicker",
        "POINT",
        bonfire_loc + Vector((0.0, 0.0, 0.22)),
        (1.0, 0.45, 0.10),
        energy=11.0,
        size=0.22,
    )
    rng = random.Random(77)
    for f in range(1, TOTAL_FRAMES + 1, 4):
        bf_light.data.energy = 9.5 + rng.uniform(-2.2, 3.2)
        bf_light.data.keyframe_insert("energy", frame=f)

    # 4. Cool winter moonlight streaming through the exterior window (illuminates trees, snow, & globe rim)
    add_light(
        col,
        "Light_Window_MoonKey",
        "AREA",
        (1.5, 7.2, 5.2),
        (0.45, 0.72, 1.0),
        energy=260.0,
        size=4.5,
        rot=(math.radians(58.0), 0.0, math.radians(162.0)),
    )

    # 5. Soft cool rim/sky fill inside & above the globe
    add_light(
        col,
        "Light_Globe_BlueRim",
        "AREA",
        (-2.8, 2.4, 4.6),
        (0.42, 0.68, 1.0),
        energy=95.0,
        size=3.2,
        rot=(math.radians(52.0), 0.0, math.radians(-135.0)),
        cast_shadow=False,
    )

    # 6. Exterior antique hurricane lantern warm glow on the windowsill
    add_light(
        col,
        "Light_SillLantern_Warm",
        "POINT",
        sill_lantern_loc + Vector((0.0, 0.0, 0.22)),
        (1.0, 0.60, 0.22),
        energy=18.0,
        size=0.20,
    )

    # 7. Subtle warm indoor bounce fill from behind camera so the dark wooden sill & brass show rich texture
    add_light(
        col,
        "Light_Room_CozyFill",
        "AREA",
        (-2.8, -8.5, 3.2),
        (1.0, 0.80, 0.62),
        energy=36.0,
        size=4.5,
        rot=(math.radians(74.0), 0.0, math.radians(-18.0)),
        cast_shadow=False,
    )

    # 8. Exterior night tree moonlight rim so snowy pines outside the window read as misty blue silhouettes
    add_light(
        col,
        "Light_ExteriorTrees_Moon",
        "AREA",
        (-1.5, 14.5, 6.2),
        (0.32, 0.58, 1.0),
        energy=145.0,
        size=7.0,
        rot=(math.radians(65.0), 0.0, math.radians(180.0)),
        cast_shadow=False,
    )


def setup_compositor() -> None:
    """Configure Blender 5.1 Fog Glow glare and subtle warm-cold vignette."""
    scene = bpy.context.scene
    tree = bpy.data.node_groups.get("SnowGlobe_Compositor") or bpy.data.node_groups.new(
        "SnowGlobe_Compositor", "CompositorNodeTree"
    )
    scene.compositing_node_group = tree
    if not any(item.in_out == "OUTPUT" for item in tree.interface.items_tree):
        tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")

    nodes, links = tree.nodes, tree.links
    nodes.clear()

    rl = nodes.new("CompositorNodeRLayers")
    rl.location = (-320, 0)

    glare = nodes.new("CompositorNodeGlare")
    glare.location = (40, 0)
    glare.inputs["Type"].default_value = "Fog Glow"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 1.05
    glare.inputs["Size"].default_value = 7
    glare.inputs["Strength"].default_value = 0.85

    comp = nodes.new("NodeGroupOutput")
    comp.location = (380, 0)

    links.new(rl.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], comp.inputs["Image"])


def configure_render_settings() -> None:
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES
    scene.render.fps = FPS
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    scene.render.engine = "BLENDER_EEVEE"
    ee = scene.eevee
    ee.taa_render_samples = 48
    ee.use_raytracing = True
    ee.use_shadows = True
    ee.shadow_pool_size = "1024"
    ee.shadow_resolution_scale = 0.75
    ee.volumetric_tile_size = "4"
    ee.volumetric_samples = 48
    ee.use_volumetric_shadows = True

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"


def _catmull_rom(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def _eval_spline(points: list[Vector], u: float) -> Vector:
    n = len(points)
    scaled = max(0.0, min(1.0, u)) * (n - 1)
    idx = min(n - 2, int(scaled))
    local_t = scaled - idx
    p0 = points[max(0, idx - 1)]
    p1 = points[idx]
    p2 = points[idx + 1]
    p3 = points[min(n - 1, idx + 2)]
    return _catmull_rom(p0, p1, p2, p3, local_t)


def setup_camera_choreography(col, fox_loc: Vector, cottage_loc: Vector, reveal_val=None) -> None:
    """
    22-second (528 frames) silky-smooth C2 Catmull-Rom one-take journey with zero twitch/jerk:
      - Smooth ease-in-out progress across the entire 528 frames
      - Gradual glass crossing around frames 335..385
    """
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=fox_loc + Vector((0.2, 0.25, 0.35)))
    target = bpy.context.active_object
    target.name = "SnowGlobe_CamTarget"
    move_objects_to_collection([target], col)

    bpy.ops.object.camera_add(location=(0.28, -1.56, 1.24))
    cam = bpy.context.active_object
    cam.name = "SnowGlobe_MainCam"
    move_objects_to_collection([cam], col)
    bpy.context.scene.camera = cam

    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    cam.data.clip_start = 0.05
    cam.data.clip_end = 100.0
    cam.data.dof.use_dof = True
    cam.data.dof.focus_object = None
    cam.data.dof.aperture_fstop = 5.4

    # Single continuous sweeping arc (no zig-zag reversals!)
    cam_pts = [
        Vector(( 0.42, -1.48, 1.24)),
        Vector((-0.18, -1.64, 1.34)),
        Vector((-0.62, -2.00, 1.56)),
        Vector((-0.90, -4.35, 2.00)),
        Vector((-1.22, -9.80, 2.55)),
    ]
    tgt_pts = [
        Vector((-0.24, -0.22, 1.00)),
        Vector((-0.02,  0.14, 1.14)),
        Vector((-0.04,  0.16, 1.32)),
        Vector((-0.20,  0.12, 1.78)),
        Vector((-0.42,  0.15, 2.22)),
    ]

    # Build arc-length lookup table for cam_pts so speed never stalls or jerks
    n_lut = 1000
    raw_locs = [_eval_spline(cam_pts, i / float(n_lut)) for i in range(n_lut + 1)]
    cum_len = [0.0]
    for i in range(1, n_lut + 1):
        cum_len.append(cum_len[-1] + (raw_locs[i] - raw_locs[i - 1]).length)
    total_len = cum_len[-1]

    def u_at_arc_fraction(frac: float) -> float:
        target_s = max(0.0, min(1.0, frac)) * total_len
        lo, hi = 0, n_lut
        while lo < hi:
            mid = (lo + hi) // 2
            if cum_len[mid] < target_s:
                lo = mid + 1
            else:
                hi = mid
        return lo / float(n_lut)

    for f in range(1, TOTAL_FRAMES + 1):
        t = (f - 1) / float(TOTAL_FRAMES - 1)
        # Smooth cubic-blend arc progress: ~13.5s cozy inside, smooth exit ~frame 325-345, ~8s windowsill reveal
        s_ease = t * t * (3.0 - 2.0 * t)
        arc_frac = 0.86 * (t ** 3.1) + 0.14 * s_ease
        u = u_at_arc_fraction(arc_frac)

        cloc = _eval_spline(cam_pts, u)
        tloc = _eval_spline(tgt_pts, u)
        cam.location = cloc
        target.location = tloc
        cam.data.lens = 36.0 - 6.0 * (t ** 1.1)
        cam.data.dof.focus_distance = (cloc - tloc).length

        # Smoothly raise f/stop while crossing the glass shell & fade GlassRevealFactor smoothly
        dist_center = (cloc - GLOBE_CENTER).length
        if reveal_val is not None:
            if dist_center <= 2.70:
                rv = 0.0
            elif dist_center >= 3.55:
                rv = 1.0
            else:
                k_rv = (dist_center - 2.70) / 0.85
                rv = k_rv * k_rv * (3.0 - 2.0 * k_rv)
            reveal_val.outputs[0].default_value = rv
            reveal_val.outputs[0].keyframe_insert("default_value", frame=f)
        if 2.05 <= dist_center <= 3.65:
            # Smooth bell curve up to f/22 at glass boundary (2.65m)
            bell = math.sin(math.pi * (dist_center - 2.05) / 1.60)
            fstop = 6.2 + (22.0 - 6.2) * (bell ** 0.7)
        elif dist_center < 2.05:
            fstop = 5.4 + 0.8 * (dist_center / 2.05)
        else:
            fstop = 7.1
        cam.data.dof.aperture_fstop = fstop

        cam.keyframe_insert("location", frame=f)
        target.keyframe_insert("location", frame=f)
        cam.data.keyframe_insert("lens", frame=f)
        cam.data.dof.keyframe_insert("focus_distance", frame=f)
        cam.data.dof.keyframe_insert("aperture_fstop", frame=f)


def place_asset(filepath: Path, name: str, col, loc, scale, rot_deg=(0, 0, 0), return_actions: bool = False):
    res = import_gltf(filepath, name, col=col, return_actions=return_actions)
    objs, new_actions = res if return_actions else (res, [])
    roots = find_roots(objs)
    for r in roots:
        r.rotation_mode = "XYZ"
        r.location = loc
        r.scale = (scale, scale, scale) if isinstance(scale, (int, float)) else scale
        r.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if return_actions:
        return objs, roots, new_actions
    return objs, roots


def build_scene() -> None:
    clear_scene()

    col_globe = get_or_create_collection("SnowGlobe_Shell")
    col_inside = get_or_create_collection("SnowGlobe_Interior")
    col_outside = get_or_create_collection("Windowsill_And_Night")
    col_snow = get_or_create_collection("Snow_Particles")
    col_lights = get_or_create_collection("Cinema_Lighting")
    col_cam = get_or_create_collection("Camera_Rig")

    snow_mat = create_snow_material()
    dark_wood_mat = create_dark_wood_material("Mat_DarkWood", add_frost_edges=False)
    dark_wood_frosted_mat = create_dark_wood_material("Mat_DarkWood_Frosted", add_frost_edges=True)
    brass_mat = create_brass_material()

    # 1. Snow Globe Pedestal + Glass Shell + Inside Terrain
    build_globe_pedestal(col_globe, dark_wood_mat, brass_mat)
    _, reveal_val = build_glass_dome(col_globe)
    build_snow_terrain_inside(col_inside, snow_mat)

    # 2. Hero Cozy Cottage (House_2) + Chimney & Rising Smoke
    cottage_loc = Vector((0.36, 0.52, TERRAIN_BASE_Z + 0.02))
    cottage_rot = -118.0
    cottage_scale = 0.43
    house_objs, _ = place_asset(
        MODELS_DIR / "medieval_village_pack" / "House_2.glb",
        "HeroCottage",
        col_inside,
        cottage_loc,
        scale=cottage_scale,
        rot_deg=(0.0, 0.0, cottage_rot),
    )
    enhance_cottage_materials(house_objs)
    add_chimney_and_smoke(col_inside, cottage_loc, cottage_rot, cottage_scale)

    # 3. Cozy Village Props inside the globe
    lantern_in_loc = Vector((-0.12, -0.46, TERRAIN_BASE_Z + 0.01))
    lantern_in_objs, _ = place_asset(
        PH_MODELS_DIR / "wooden_lantern_01" / "wooden_lantern_01_1k.gltf",
        "LanternInside",
        col_inside,
        lantern_in_loc,
        scale=0.60,
        rot_deg=(0.0, 0.0, 22.0),
    )
    enhance_lantern_glass(lantern_in_objs, "glass", emission_strength=14.0)

    bonfire_loc = Vector((-0.88, -0.05, TERRAIN_BASE_Z + 0.01))
    bonfire_objs, _ = place_asset(
        MODELS_DIR / "medieval_village_pack" / "Bonfire_Lit.glb",
        "Bonfire",
        col_inside,
        bonfire_loc,
        scale=0.72,
        rot_deg=(0.0, 0.0, 15.0),
    )
    enhance_bonfire_materials(bonfire_objs)

    place_asset(
        MODELS_DIR / "medieval_village_pack" / "Bench_1.glb",
        "Bench",
        col_inside,
        (0.98, -0.45, TERRAIN_BASE_Z + 0.01),
        scale=0.66,
        rot_deg=(0.0, 0.0, -42.0),
    )
    place_asset(
        MODELS_DIR / "medieval_village_pack" / "Fence.glb",
        "Fence_L",
        col_inside,
        (-0.35, 1.05, TERRAIN_BASE_Z + 0.06),
        scale=0.65,
        rot_deg=(0.0, 0.0, 18.0),
    )
    place_asset(
        MODELS_DIR / "medieval_village_pack" / "Fence.glb",
        "Fence_R",
        col_inside,
        (1.12, -0.10, TERRAIN_BASE_Z + 0.02),
        scale=0.65,
        rot_deg=(0.0, 0.0, -72.0),
    )
    place_asset(
        MODELS_DIR / "nature_pack" / "WoodLog_Snow.glb",
        "WoodLogSnow",
        col_inside,
        (-1.18, -0.22, TERRAIN_BASE_Z + 0.01),
        scale=0.22,
        rot_deg=(0.0, 0.0, 52.0),
    )

    # 4. Cute Animated Animals inside the Snow Globe (continuous 22s NLA loops + subtle head/body life)
    # Fox sits/stands near the warm lantern in charming 3/4 profile looking toward the lantern & cottage
    fox_loc = Vector((-0.52, -0.52, TERRAIN_BASE_Z + 0.01))
    fox_objs, fox_roots, fox_acts = place_asset(
        MODELS_DIR / "animals_pack" / "Fox.glb",
        "Fox",
        col_inside,
        fox_loc,
        scale=0.135,
        rot_deg=(0.0, 0.0, 96.0),
        return_actions=True,
    )
    apply_smooth_subsurf(fox_objs, levels=0, weld_threshold=0.0001)
    setup_animal_nla_sequence(fox_objs, fox_acts, ["Idle_2_HeadLow", "Idle_2", "Idle"], speed=1.0)
    for r in fox_roots:
        for f in range(1, TOTAL_FRAMES + 1, 12):
            r.rotation_euler.z = math.radians(96.0 + 6.0 * math.sin(f * 0.035))
            r.keyframe_insert("rotation_euler", index=2, frame=f)

    # Husky resting comfortably on the right side of the courtyard near the cottage
    husky_objs, husky_roots, husky_acts = place_asset(
        MODELS_DIR / "animals_pack" / "Husky.glb",
        "Husky",
        col_inside,
        (0.56, -0.34, TERRAIN_BASE_Z + 0.01),
        scale=0.13,
        rot_deg=(0.0, 0.0, -125.0),
        return_actions=True,
    )
    apply_smooth_subsurf(husky_objs, levels=0, weld_threshold=0.0001)
    setup_animal_nla_sequence(husky_objs, husky_acts, ["Idle_2", "Idle"], speed=1.0)
    for r in husky_roots:
        for f in range(1, TOTAL_FRAMES + 1, 12):
            r.rotation_euler.z = math.radians(-125.0 + 4.5 * math.sin(f * 0.03 + 1.2))
            r.keyframe_insert("rotation_euler", index=2, frame=f)

    # Gentle Deer standing peacefully among the snowy pines
    deer_objs, deer_roots, deer_acts = place_asset(
        MODELS_DIR / "animals_pack" / "Deer.glb",
        "Deer",
        col_inside,
        (-1.12, 0.68, TERRAIN_BASE_Z + 0.08),
        scale=0.15,
        rot_deg=(0.0, 0.0, -52.0),
        return_actions=True,
    )
    apply_smooth_subsurf(deer_objs, levels=0, weld_threshold=0.0001)
    setup_animal_nla_sequence(deer_objs, deer_acts, ["Eating", "Idle_Headlow", "Idle_2"], speed=1.0)

    # 5. Snowy Pine & Birch Forest Ring inside the Snow Globe
    inside_trees = [
        ("PineTree_Snow_1.glb", (-1.52,  0.22, TERRAIN_BASE_Z + 0.03), 0.44, 15.0),
        ("PineTree_Snow_2.glb", (-1.28,  1.12, TERRAIN_BASE_Z + 0.10), 0.50, 72.0),
        ("PineTree_Snow_3.glb", (-0.52,  1.45, TERRAIN_BASE_Z + 0.14), 0.56, -40.0),
        ("PineTree_Snow_4.glb", ( 0.42,  1.52, TERRAIN_BASE_Z + 0.14), 0.54, 110.0),
        ("PineTree_Snow_5.glb", ( 1.24,  1.15, TERRAIN_BASE_Z + 0.10), 0.48, -85.0),
        ("PineTree_Snow_1.glb", ( 1.56,  0.32, TERRAIN_BASE_Z + 0.03), 0.42, 42.0),
        ("BirchTree_Snow_1.glb", (-1.58, -0.52, TERRAIN_BASE_Z + 0.01), 0.34, 25.0),
        ("BirchTree_Snow_2.glb", ( 1.48, -0.55, TERRAIN_BASE_Z + 0.01), 0.32, -65.0),
        ("Bush_Snow_1.glb", (-0.88, 1.15, TERRAIN_BASE_Z + 0.09), 0.24, 30.0),
        ("Bush_Snow_2.glb", ( 0.96, 0.92, TERRAIN_BASE_Z + 0.07), 0.22, -20.0),
        ("Rock_Snow_1.glb", (-1.38, -0.18, TERRAIN_BASE_Z + 0.02), 0.32, 40.0),
        ("Rock_Snow_2.glb", ( 1.25, -0.15, TERRAIN_BASE_Z + 0.02), 0.30, -55.0),
        ("TreeStump_Snow.glb", (0.72, -0.78, TERRAIN_BASE_Z + 0.01), 0.36, 12.0),
    ]
    for i, (fname, loc, sc, rz) in enumerate(inside_trees):
        t_objs, _ = place_asset(MODELS_DIR / "nature_pack" / fname, f"InNature_{i:02d}", col_inside, loc, scale=sc, rot_deg=(0, 0, rz))
        apply_smooth_subsurf(t_objs, levels=0, weld_threshold=0.0001)

    # 6. Outside World: Frosted Windowsill, Multi-Pane Window, Antique Hurricane Lantern & Night Pines
    build_windowsill_and_window(col_outside, dark_wood_frosted_mat, dark_wood_mat, snow_mat)

    sill_lantern_loc = Vector((-3.35, 0.65, 0.0))
    sill_lantern_objs, _ = place_asset(
        PH_MODELS_DIR / "Lantern_01" / "Lantern_01_1k.gltf",
        "Sill_HurricaneLantern",
        col_outside,
        sill_lantern_loc,
        scale=3.2,
        rot_deg=(0.0, 0.0, 28.0),
    )
    enhance_lantern_glass(sill_lantern_objs, "glass", emission_strength=10.0)

    # Decorative snowy bush sprig resting softly on the right windowsill corner
    sprig_objs, _ = place_asset(
        MODELS_DIR / "nature_pack" / "Bush_Snow_1.glb",
        "Sill_SnowSprig",
        col_outside,
        (4.15, 1.85, 0.0),
        scale=0.48,
        rot_deg=(0.0, 0.0, -32.0),
    )
    apply_smooth_subsurf(sprig_objs, levels=0, weld_threshold=0.0001)

    # Exterior snowy forest silhouettes visible through the frosted window ("Snow Within Snow")
    exterior_trees = [
        ("PineTree_Snow_1.glb", (-4.8, 8.2, -0.4), 1.6, 20.0),
        ("PineTree_Snow_3.glb", (-2.2, 10.0, -0.5), 1.85, -55.0),
        ("PineTree_Snow_2.glb", ( 0.9, 11.2, -0.5), 2.0, 80.0),
        ("PineTree_Snow_4.glb", ( 3.4, 9.2, -0.4), 1.75, -15.0),
        ("PineTree_Snow_5.glb", ( 5.5, 10.6, -0.5), 1.9, 130.0),
        ("BirchTree_Snow_1.glb", (-3.5, 7.0, -0.3), 1.2, 40.0),
        ("BirchTree_Snow_2.glb", ( 2.4, 7.5, -0.3), 1.15, -70.0),
    ]
    for i, (fname, loc, sc, rz) in enumerate(exterior_trees):
        et_objs, _ = place_asset(MODELS_DIR / "nature_pack" / fname, f"ExtTree_{i:02d}", col_outside, loc, scale=sc, rot_deg=(0, 0, rz))
        apply_smooth_subsurf(et_objs, levels=0, weld_threshold=0.0001)

    # 7. Swirling Snowflakes (inside + outside)
    create_snow_particles(col_snow)

    # 8. World, Volumetrics, Dual-Tone Lighting, Compositor & Camera Choreography
    setup_world_and_volumetrics()
    setup_lighting(col_lights, cottage_loc, lantern_in_loc, bonfire_loc, sill_lantern_loc)
    setup_compositor()
    setup_camera_choreography(col_cam, fox_loc, cottage_loc, reveal_val=reveal_val)
    configure_render_settings()

    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    blend_path = SCENES_DIR / "snow_globe.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[build_snow_globe] Saved complete scene -> {blend_path}")


if __name__ == "__main__":
    build_scene()
