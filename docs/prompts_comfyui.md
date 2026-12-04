# 本地 ComfyUI (Z-Image + 混元3D) 道具生成指南

> **8GB 显存运行铁律**：在 ComfyUI 中批量跑完 `Z-Image → 混元3D` 并导出 `.glb` 到 `assets/props_ai/` 后，**务必完全关闭 ComfyUI** 再打开 Blender，避免与 EEVEE Next 抢占显存。

---

## 一、 Z-Image 生图通用准则（喂给混元3D 的最佳输入）

混元3D 对输入图有严格要求，生图时必须遵守：
1. **纯白无影背景**：避免任何环境光反射、地面阴影或背景云雾。
2. **平视正交视角**：正面或 45° 清晰展示结构，不要透视畸变严重的广角构图。
3. **关闭多余景深**：保持全道具清晰锐利。

### 通用正向 / 负向词底板
- **Positive Suffix**: `, isolated on pure white background, studio flat lighting, no shadows, orthographic front view, 3D game asset concept, sharp edges, high detail, clean silhouette`
- **Negative**: `shadow, dark background, gradient background, human hand, character holding it, blurry, depth of field, bokeh, watermark, text, lowres`

---

## 二、 缺失硬表面道具提示词清单

### 1. 凤翅紫金冠（主体不含长雉鸡翎）
> *注：两根长雉鸡翎必须在 Blender 中用原生四边面 + 骨骼/软体制作，不要让 AI 生成。*
- **Prompt**:
  `Chinese mythological Sun Wukong Phoenix Wing Golden Crown, intricate gold filigree dragon and cloud engravings, dark purple metal base, symmetrical front view, isolated on pure white background, flat studio lighting, no shadows, 3D game prop`

### 2. 三尖两刃刀（二郎神武器）
- **Prompt**:
  `Chinese mythological Erlang Shen Three-Pointed Double-Edged Spear Blade (San Jian Liang Ren Dao), ornate silver and dark steel blade with dragon head guard, symmetrical full weapon vertical view, isolated on pure white background, flat studio lighting, no shadows, 3D weapon asset`

### 3. 金箍棒两端金箍（棒身用 Blender 原生圆柱体）
- **Prompt**:
  `Ornate ancient Chinese golden metal ring cuff with embossed dragon and cloud relief patterns, cylindrical collar prop, isolated on pure white background, flat studio lighting, no shadows, 3D asset`

### 4. 锁子黄金甲 / 银甲局部护肩与护腕
- **Prompt**:
  `Ornate Chinese warrior shoulder pauldron armor piece, golden bronze / silver steel dragon scale relief, front 3/4 view, isolated on pure white background, flat studio lighting, no shadows, 3D game armor asset`

---

## 三、 混元3D 导出与进 Blender 前处理

1. 混元3D 导出格式首选 **`.glb`**（自带 PBR 贴图和基础 UV）。
2. 如果显存紧张，混元3D 阶段不要开过高的网格细分（后续进 Blender 会用 `Decimate` 压面数）。
3. 将导出的 `.glb` 放入 `assets/props_ai/`，随后运行 `scripts/blender_asset_prep.py` 自动完成：
   - 导入与缩放归一化（Apply Scale）
   - `Decimate` 减面到 15k-30k 三角面以内
   - 检查材质并准备 `Bone Parenting`（父级绑定到角色骨骼）
