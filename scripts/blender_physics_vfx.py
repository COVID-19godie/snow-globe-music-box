"""
Blender 4.2+ 物理与特效自动化搭建脚本
功能：
1. 孙悟空披风：规整四边面网格 + Pin 顶点组 + Cloth 布料模拟 + Wind/Turbulence 高空风场
2. 凤翅紫金冠·雉鸡翎：双条带四边面 + 根部 Pin 固定 + Soft Body 软体模拟
3. 二郎神天眼联动系统：Shape Keys (闭眼->睁开) + Driver 驱动器联动发光材质、额前点光源与几何节点电弧环
4. 金箍棒砸地刚体系统：金箍棒设为主动动画碰撞体 (Animated Rigid Body)，废墟碎石设为 Active 刚体

用法：在 Blender Scripting 中运行，或按需调用对应函数。
"""

import bpy
import bmesh


def _ensure_collection(name: str) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def _link_only_to(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def create_wukong_cape(
    name: str = "Wukong_Cape",
    width: float = 0.75,
    length: float = 1.35,
    subdiv_x: int = 16,
    subdiv_y: int = 28,
    frame_end: int = 720,
) -> bpy.types.Object:
    """创建规整四边面悟空披风，并配置 Cloth 布料物理与 Pin 领口顶点组。"""
    col = _ensure_collection("Physics_Cloth")

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    obj = bpy.data.objects.new(name, mesh)
    _link_only_to(obj, col)

    bm = bmesh.new()
    verts_grid = []
    for iy in range(subdiv_y + 1):
        row = []
        v_frac = iy / float(subdiv_y)
        # 领口窄、下摆宽的梯形披风轮廓
        half_w = (width * 0.5) * (0.55 + 0.45 * v_frac)
        z_pos = 1.45 - v_frac * length
        for ix in range(subdiv_x + 1):
            u_frac = (ix / float(subdiv_x)) * 2.0 - 1.0
            x_pos = u_frac * half_w
            row.append(bm.verts.new((x_pos, 0.15 + v_frac * 0.08, z_pos)))
        verts_grid.append(row)

    for iy in range(subdiv_y):
        for ix in range(subdiv_x):
            v1 = verts_grid[iy][ix]
            v2 = verts_grid[iy][ix + 1]
            v3 = verts_grid[iy + 1][ix + 1]
            v4 = verts_grid[iy + 1][ix]
            bm.faces.new((v1, v2, v3, v4))

    bm.to_mesh(mesh)
    bm.free()

    # 领口第一行顶点加入 Pin 组
    pin_group = obj.vertex_groups.new(name="Pin")
    top_indices = list(range(subdiv_x + 1))
    pin_group.add(top_indices, 1.0, "REPLACE")

    # 平滑着色 + 实体化厚度
    for poly in obj.data.polygons:
        poly.use_smooth = True

    cloth_mod = obj.modifiers.new(name="Cloth", type="CLOTH")
    settings = cloth_mod.settings
    settings.quality = 6
    settings.mass = 0.35
    settings.air_damping = 1.2
    settings.pin_stiffness = 1.0
    settings.vertex_group_mass = "Pin"

    col_settings = cloth_mod.collision_settings
    col_settings.use_collision = True
    col_settings.use_self_collision = True
    col_settings.distance_min = 0.015

    cloth_mod.point_cache.frame_start = 1
    cloth_mod.point_cache.frame_end = frame_end

    solidify = obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    solidify.thickness = 0.008
    solidify.offset = 0.0

    # 添加披风红金双面基础材质槽（方便后续替换 PBR 贴图）
    mat = bpy.data.materials.new(name="Mat_Wukong_Cape")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.55, 0.04, 0.03, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.65
    obj.data.materials.append(mat)

    print(f"[physics_vfx] 已创建悟空披风 {name}（四边面 + Cloth 1-{frame_end} 帧）")
    return obj


def create_wind_and_turbulence() -> tuple[bpy.types.Object, bpy.types.Object]:
    """创建高空风场与湍流场，驱动披风与雉鸡翎剧烈飘动。"""
    col = _ensure_collection("Physics_Forces")

    bpy.ops.object.effector_add(type="WIND", location=(0.0, -3.0, 1.5), rotation=(1.35, 0.0, 0.25))
    wind = bpy.context.active_object
    wind.name = "Force_HighAltitude_Wind"
    wind.field.strength = 280.0
    wind.field.noise = 1.5
    wind.field.flow = 0.5
    _link_only_to(wind, col)

    bpy.ops.object.effector_add(type="TURBULENCE", location=(0.0, 0.0, 1.5))
    turb = bpy.context.active_object
    turb.name = "Force_Battle_Turbulence"
    turb.field.strength = 65.0
    turb.field.size = 1.2
    turb.field.noise = 2.0
    _link_only_to(turb, col)

    print("[physics_vfx] 已创建高空 Wind 与 Turbulence 力场")
    return wind, turb


def create_pheasant_feathers(name: str = "Wukong_Feathers", length: float = 1.1, segments: int = 20) -> list[bpy.types.Object]:
    """创建两根凤翅紫金冠雉鸡翎（原生四边面 + Soft Body 软体物理）。"""
    col = _ensure_collection("Physics_Cloth")
    feathers = []

    for side, sign in [("L", -1.0), ("R", 1.0)]:
        mesh = bpy.data.meshes.new(f"{name}_{side}_Mesh")
        obj = bpy.data.objects.new(f"{name}_{side}", mesh)
        _link_only_to(obj, col)

        bm = bmesh.new()
        prev_l = prev_r = None
        for i in range(segments + 1):
            t = i / float(segments)
            w = 0.025 * (1.0 - 0.65 * t)
            x = sign * (0.08 + 0.32 * t)
            y = 0.35 * (t ** 1.6)
            z = 1.85 + length * (t ** 0.85) - 0.25 * (t ** 3)
            vl = bm.verts.new((x - w, y, z))
            vr = bm.verts.new((x + w, y, z))
            if prev_l is not None:
                bm.faces.new((prev_l, prev_r, vr, vl))
            prev_l, prev_r = vl, vr

        bm.to_mesh(mesh)
        bm.free()

        pin = obj.vertex_groups.new(name="Pin")
        pin.add([0, 1, 2, 3], 1.0, "REPLACE")

        sb = obj.modifiers.new(name="SoftBody", type="SOFT_BODY")
        sb.settings.vertex_group_goal = "Pin"
        sb.settings.goal_default = 0.15
        sb.settings.goal_spring = 0.85
        sb.settings.bend = 0.6
        sb.settings.mass = 0.15
        feathers.append(obj)

    print("[physics_vfx] 已创建左右两根雉鸡翎（Soft Body + Pin）")
    return feathers


def _add_driver(target_struct, data_path: str, src_obj: bpy.types.Object, custom_prop: str, expr: str) -> None:
    fcurve = target_struct.driver_add(data_path)
    drv = fcurve.driver
    drv.type = "SCRIPTED"
    var = drv.variables.new()
    var.name = "val"
    var.type = "SINGLE_PROP"
    var.targets[0].id = src_obj
    var.targets[0].data_path = f'["{custom_prop}"]'
    drv.expression = expr


def setup_erlang_third_eye_system(
    eye_name: str = "Erlang_ThirdEye",
    light_name: str = "Erlang_Eye_Light",
    arc_name: str = "Erlang_Eye_ArcRing",
) -> bpy.types.Object:
    """
    搭建二郎神天眼 Driver 联动系统：
    拉动自定义属性 eye_open (0~1)，同步控制：
    1. 天眼 Shape Key 睁开幅度
    2. 发光材质 Emission 强度
    3. 额前点光源亮度
    4. 几何节点能量环半径与外放
    """
    col = _ensure_collection("VFX_ThirdEye")

    # 1. 创建天眼基础网格与 Shape Keys
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.025, location=(0.0, -0.11, 1.70))
    eye = bpy.context.active_object
    eye.name = eye_name
    eye.scale = (0.7, 0.35, 1.35)
    _link_only_to(eye, col)

    eye["eye_open"] = 0.0
    id_props = eye.id_properties_ui("eye_open")
    id_props.update(min=0.0, max=1.0, soft_min=0.0, soft_max=1.0, description="天眼睁开与能量爆发总控滑块")

    eye.shape_key_add(name="Basis", from_mix=False)
    sk_open = eye.shape_key_add(name="Open", from_mix=False)
    # 睁开形态：沿局部 X 撑开并微微前凸
    for v in sk_open.data:
        v.co.x *= 1.45
        v.co.y -= 0.008

    _add_driver(sk_open, "value", eye, "eye_open", "val")

    # 2. 发光材质 + Driver
    mat = bpy.data.materials.new(name="Mat_Erlang_ThirdEye")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.2, 0.85, 1.0, 1.0)
        bsdf.inputs["Emission Color"].default_value = (0.25, 0.9, 1.0, 1.0)
        _add_driver(bsdf.inputs["Emission Strength"], "default_value", eye, "eye_open", "val * 35.0")
    eye.data.materials.append(mat)

    # 3. 额前局部点光源 + Driver
    light_data = bpy.data.lights.new(name=light_name, type="POINT")
    light_data.color = (0.3, 0.88, 1.0)
    light_data.shadow_soft_size = 0.05
    light_obj = bpy.data.objects.new(name=light_name, object_data=light_data)
    light_obj.location = (0.0, -0.18, 1.70)
    _link_only_to(light_obj, col)
    _add_driver(light_data, "energy", eye, "eye_open", "val * 450.0")

    # 4. 几何节点能量光环 + Driver
    bpy.ops.mesh.primitive_plane_add(size=0.1, location=(0.0, -0.14, 1.70))
    arc_obj = bpy.context.active_object
    arc_obj.name = arc_name
    _link_only_to(arc_obj, col)

    gn_mod = arc_obj.modifiers.new(name="EyeEnergyRing", type="NODES")
    ng = bpy.data.node_groups.new(name="GN_EyeEnergyRing", type="GeometryNodeTree")
    gn_mod.node_group = ng

    ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    out_node = ng.nodes.new("NodeGroupOutput")
    circle = ng.nodes.new("GeometryNodeCurvePrimitiveCircle")
    circle.inputs["Resolution"].default_value = 48
    curve_to_mesh = ng.nodes.new("GeometryNodeCurveToMesh")
    profile = ng.nodes.new("GeometryNodeCurvePrimitiveCircle")
    profile.inputs["Radius"].default_value = 0.004
    set_mat = ng.nodes.new("GeometryNodeSetMaterial")
    set_mat.inputs["Material"].default_value = mat

    ng.links.new(circle.outputs["Curve"], curve_to_mesh.inputs["Curve"])
    ng.links.new(profile.outputs["Curve"], curve_to_mesh.inputs["Profile Curve"])
    ng.links.new(curve_to_mesh.outputs["Mesh"], set_mat.inputs["Geometry"])
    ng.links.new(set_mat.outputs["Geometry"], out_node.inputs["Geometry"])

    # 旋转光环使其朝向正面，并用 eye_open 驱动半径
    arc_obj.rotation_euler = (1.5708, 0.0, 0.0)
    _add_driver(circle.inputs["Radius"], "default_value", eye, "eye_open", "0.01 + val * 0.14")

    print(f"[physics_vfx] 已创建天眼联动系统：{eye_name}['eye_open'] 驱动形态/自发光/点光/能量环")
    return eye


def setup_debris_rigid_body(
    striker_name: str = "Jingu_Bang",
    debris_collection_name: str = "Debris_Rocks",
    frame_end: int = 720,
) -> None:
    """配置刚体物理世界：金箍棒作为动画碰撞体，废墟碎石作为被砸飞的 Active 刚体。"""
    scene = bpy.context.scene
    if not scene.rigidbody_world:
        bpy.ops.rigidbody.world_add()

    rbw = scene.rigidbody_world
    rbw.point_cache.frame_start = 1
    rbw.point_cache.frame_end = frame_end
    rbw.substeps_per_frame = 10
    rbw.solver_iterations = 10

    striker = bpy.data.objects.get(striker_name)
    if striker:
        bpy.context.view_layer.objects.active = striker
        if not striker.rigid_body:
            bpy.ops.rigidbody.object_add()
        striker.rigid_body.type = "PASSIVE"
        striker.rigid_body.kinematic = True
        striker.rigid_body.collision_shape = "MESH"
        print(f"[physics_vfx] {striker_name} 已设为动画刚体碰撞体 (Animated Rigid Body)")

    debris_col = bpy.data.collections.get(debris_collection_name)
    if debris_col:
        count = 0
        for obj in debris_col.objects:
            if obj.type != "MESH":
                continue
            bpy.context.view_layer.objects.active = obj
            if not obj.rigid_body:
                bpy.ops.rigidbody.object_add()
            obj.rigid_body.type = "ACTIVE"
            obj.rigid_body.mass = 15.0
            obj.rigid_body.collision_shape = "CONVEX_HULL"
            count += 1
        print(f"[physics_vfx] {debris_collection_name} 中 {count} 块碎石已设为 Active 刚体")


if __name__ == "__main__":
    create_wukong_cape()
    create_wind_and_turbulence()
    create_pheasant_feathers()
    setup_erlang_third_eye_system()
