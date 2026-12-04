# 《孙悟空大战二郎神》30 秒 3D 动作短片混合流水线

面向 **RTX 5060 (8GB 显存) + 本地 ComfyUI (Z-Image + 混元3D) + Blender 4.2+ EEVEE Next** 的实战项目骨架与自动化脚本集。

---

## 目录结构

```text
3dSunvsErlang/
├── assets/
│   ├── characters/     # 模之屋 / Sketchfab 下载的悟空、二郎神带绑定成品模型 (.fbx / .glb / .pmx)
│   ├── props_ai/       # 本地 Z-Image → 混元3D 生成的补充硬表面道具 (.glb / .obj)
│   ├── env_vdb/        # 体积云 VDB 文件（控制在 3-5 个低精度 VDB）
│   ├── hdri/           # Poly Haven 风暴云层 HDRI (.exr / .hdr)
│   └── animations/     # Mixamo 下载的武打/飞行/受击动作 (.fbx)
├── scenes/             # Blender 工程文件 (.blend) 与物理缓存
├── renders/            # 分镜头输出图像序列（建议先出 PNG 序列再合成 MP4）
├── scripts/            # Blender Python (bpy) 自动化脚本
│   ├── blender_asset_prep.py       # 资产导入、归一化(1.8m)、AI模型减面、低模碰撞代理生成
│   ├── blender_physics_vfx.py      # 披风布料、雉鸡翎软体/骨骼、天眼驱动器+几何节点电弧、碎石刚体
│   └── blender_render_pipeline.py  # EEVEE Next 4.2+ 光追/体积配置、合成器辉光、多机位分镜批渲染
└── docs/
    ├── storyboard_30s.md           # 30 秒（720 帧 @ 24fps）4 镜头分镜与 NLA 动作规划
    └── prompts_comfyui.md          # 本地 ComfyUI (Z-Image + 混元3D) 提示词与防爆显存指南
```

---

## 核心管线与 8GB 显存避坑规范

1. **显存错峰调度（RTX 5060 8GB）**：
   - **阶段 A**：只开本地 ComfyUI，集中用 `Z-Image → 混元3D` 批量生成所有缺失的硬表面道具（三尖两刃刀、凤翅紫金冠、金箍棒端箍等），导出 `.glb` 到 `assets/props_ai/` 后**彻底关闭 ComfyUI**释放显存。
   - **阶段 B**：只开 Blender 4.2+，执行组装、物理烘焙与 EEVEE Next 渲染。
2. **角色与 Mixamo 动作复用**：
   - 从模之屋 / Sketchfab 获取悟空与二郎神带骨骼模型后，若骨骼命名与 Mixamo 不一致，使用 **Rokoko Studio Live (免费插件)** 或 **Auto-Rig Pro** 将 `assets/animations/*.fbx` 的动作重定向到角色骨骼，再用 **NLA Editor** 拼接 4 个镜头的动作过渡。
3. **物理模拟铁律**：
   - **严禁**对 混元3D 导出的三角面网格直接加 Cloth/SoftBody。
   - 使用 `scripts/blender_asset_prep.py` 生成极简胶囊碰撞代理（Collision Proxy），隐藏渲染并开启碰撞，披风解算速度可提升 10 倍且不穿模。
   - 所有模型导入后必须统一缩放到真实人体比例（1.8m）并执行 `Apply Scale`。
4. **渲染策略**：
   - 使用 **Blender 4.2+ EEVEE Next**，开启 Raytracing（屏幕空间全局光照+反射）和轻量化 Volumetrics（体积步长 0.2m-0.5m 兼顾云海质感与 8GB 显存稳定）。
   - 720 帧（30s @ 24fps）务必按镜头输出 PNG 序列到 `renders/shot_01/` ~ `renders/shot_04/`，防止中途断电/崩溃前功尽弃。

---

## 快速使用脚本

在 Blender 的 `Scripting` 工作区打开对应 `.py` 文件运行，或在命令行无头模式运行：

```powershell
# 示例：用 Blender 命令行批量初始化分镜与 EEVEE Next 渲染参数
blender scenes/main_battle.blend --background --python scripts/blender_render_pipeline.py -- --shot all --preview
```
