"""
Blender 4.2+ 资产预处理自动化脚本
功能：
1. 批量导入 assets/props_ai/ 中的混元3D 硬表面道具 (.glb/.obj/.fbx)，自动 Apply Scale 并 Decimate 减面
2. 将角色骨架及网格统一归一化到真实人体高度 (1.8m) 并 Apply Scale
3. 为角色自动生成低模碰撞代理 (Collision Proxies)，隐藏渲染并挂载到骨骼，加速披风解算
4. 提供一键 Bone Parenting 工具函数将头冠/武器/护肩绑定到指定骨骼

用法：在 Blender Scripting 编辑器中运行，或通过命令行导入调用。
"""

import os
from pathlib import Path
import bpy
from mathutils import Vector


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROPS_AI_DIR = PROJECT_ROOT / "assets" / "props_ai"


def get_or_create_collection(name: str) -> bpy.types.Collection:
    """获取或创建指定名称的集合并链接到当前场景。"""
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def move_to_collection(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    """将对象移动到目标集合，移除其他集合链接。"""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def apply_scale(obj: bpy.types.Object) -> None:
    """对单个对象执行 Ctrl+A -> Apply Scale。"""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)


def decimate_to_budget(obj: bpy.types.Object, target_tris: int = 25000) -> None:
    """如果网格三角面数超过预算，使用 Decimate 修改器自动精简。"""
    if obj.type != "MESH" or not obj.data.polygons:
        return
    tri_count = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
    if tri_count <= target_tris:
        return

    ratio = max(0.05, min(1.0, target_tris / float(tri_count)))
    mod = obj.modifiers.new(name="AI_Decimate", type="DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)


def import_ai_props(props_dir: Path = PROPS_AI_DIR, target_tris: int = 25000) -> list[bpy.types.Object]:
    """批量导入混元3D 道具并执行归一化与减面。"""
    if not props_dir.exists():
        print(f"[asset_prep] 目录不存在: {props_dir}")
        return []

    col = get_or_create_collection("AI_Props")
    imported_objs: list[bpy.types.Object] = []
    supported = {".glb", ".gltf", ".obj", ".fbx"}

    for file_path in sorted(props_dir.iterdir()):
        if file_path.suffix.lower() not in supported:
            continue

        before = set(bpy.data.objects)
        ext = file_path.suffix.lower()
        if ext in {".glb", ".gltf"}:
            bpy.ops.import_scene.gltf(filepath=str(file_path))
        elif ext == ".obj":
            bpy.ops.wm.obj_import(filepath=str(file_path))
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=str(file_path))

        new_objs = [o for o in bpy.data.objects if o not in before]
        for idx, obj in enumerate(new_objs):
            obj.name = file_path.stem if idx == 0 else f"{file_path.stem}_{idx}"
            move_to_collection(obj, col)
            if obj.type == "MESH":
                apply_scale(obj)
                decimate_to_budget(obj, target_tris=target_tris)
            imported_objs.append(obj)

        print(f"[asset_prep] 已导入并处理: {file_path.name} ({len(new_objs)} 个对象)")

    return imported_objs


def normalize_character_height(armature_name: str, target_height_m: float = 1.8) -> None:
    """将带骨骼角色整体缩放到目标高度（默认 1.8m）并 Apply Scale。"""
    arm = bpy.data.objects.get(armature_name)
    if not arm or arm.type != "ARMATURE":
        raise ValueError(f"未找到骨架对象: {armature_name}")

    child_meshes = [c for c in arm.children if c.type == "MESH"]
    if not child_meshes:
        raise ValueError(f"骨架 {armature_name} 下没有子网格，无法计算身高")

    min_z = float("inf")
    max_z = float("-inf")
    for mesh in child_meshes:
        for corner in mesh.bound_box:
            world_pt = mesh.matrix_world @ Vector(corner)
            min_z = min(min_z, world_pt.z)
            max_z = max(max_z, world_pt.z)

    current_height = max_z - min_z
    if current_height <= 1e-4:
        raise ValueError(f"角色 {armature_name} 高度异常: {current_height}")

    scale_factor = target_height_m / current_height
    arm.scale = (arm.scale.x * scale_factor, arm.scale.y * scale_factor, arm.scale.z * scale_factor)
    bpy.context.view_layer.update()

    # 将脚底对齐到 Z=0 并应用缩放
    arm.location.z -= min_z * scale_factor
    apply_scale(arm)
    for mesh in child_meshes:
        apply_scale(mesh)

    print(f"[asset_prep] {armature_name} 已归一化至 {target_height_m:.2f}m (原高 {current_height:.2f}m)")


def _find_bone_fuzzy(arm: bpy.types.Object, keywords: list[str]) -> str | None:
    """按关键词模糊匹配骨骼名，兼容 Mixamo / MMD / Sketchfab 常见命名。"""
    bones = arm.data.bones
    for kw in keywords:
        kw_lower = kw.lower()
        for bone in bones:
            if kw_lower in bone.name.lower():
                return bone.name
    return None


def create_collision_proxies(armature_name: str, prefix: str = "Proxy") -> list[bpy.types.Object]:
    """
    为角色生成极简圆柱体碰撞代理（隐藏渲染，仅用于披风/软体物理碰撞），
    避免高面数盔甲直接参与布料解算导致卡顿和穿模。
    """
    arm = bpy.data.objects.get(armature_name)
    if not arm or arm.type != "ARMATURE":
        raise ValueError(f"未找到骨架对象: {armature_name}")

    col = get_or_create_collection(f"{armature_name}_CollisionProxies")
    proxies: list[bpy.types.Object] = []

    # (代理名, 骨骼匹配关键词, 半径, 高度)
    proxy_specs = [
        ("Torso", ["Spine2", "UpperChest", "Chest", "上半身2", "Spine1"], 0.22, 0.45),
        ("Pelvis", ["Hips", "Pelvis", "下半身", "Root"], 0.20, 0.30),
        ("Head", ["Head", "頭", "Neck"], 0.14, 0.25),
        ("UpperArm_L", ["LeftArm", "UpperArm.L", "左腕", "arm_l"], 0.08, 0.30),
        ("UpperArm_R", ["RightArm", "UpperArm.R", "右腕", "arm_r"], 0.08, 0.30),
    ]

    for part_name, keywords, radius, depth in proxy_specs:
        bone_name = _find_bone_fuzzy(arm, keywords)
        if not bone_name:
            print(f"[asset_prep] 跳过 {part_name}: 未在 {armature_name} 中匹配到骨骼 {keywords}")
            continue

        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=radius, depth=depth)
        proxy = bpy.context.active_object
        proxy.name = f"{prefix}_{armature_name}_{part_name}"
        proxy.display_type = "WIRE"
        proxy.hide_render = True
        move_to_collection(proxy, col)

        # 添加物理碰撞修改器
        col_mod = proxy.modifiers.new(name="ClothCollision", type="COLLISION")
        proxy.collision.thickness_outer = 0.025
        proxy.collision.thickness_inner = 0.01

        # 父级绑定到对应骨骼
        bone = arm.data.bones[bone_name]
        proxy.parent = arm
        proxy.parent_type = "BONE"
        proxy.parent_bone = bone_name
        # 将代理对齐到骨骼中点
        proxy.location = (0.0, bone.length * 0.5, 0.0)
        proxies.append(proxy)

    print(f"[asset_prep] 已为 {armature_name} 生成 {len(proxies)} 个低模碰撞代理")
    return proxies


def bone_parent_prop(prop_name: str, armature_name: str, bone_name: str) -> None:
    """将硬表面道具父级绑定到角色指定骨骼。"""
    prop = bpy.data.objects.get(prop_name)
    arm = bpy.data.objects.get(armature_name)
    if not prop or not arm:
        raise ValueError(f"对象不存在: prop={prop_name}, armature={armature_name}")
    if bone_name not in arm.data.bones:
        raise ValueError(f"骨骼 {bone_name} 不在骨架 {armature_name} 中")

    prop.parent = arm
    prop.parent_type = "BONE"
    prop.parent_bone = bone_name
    print(f"[asset_prep] 已将 {prop_name} 绑定到 {armature_name}.{bone_name}")


if __name__ == "__main__":
    # 默认执行批量导入 AI 道具（在已有场景中运行即可）
    import_ai_props()
