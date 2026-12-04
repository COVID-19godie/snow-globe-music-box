# 雪中雪 · 3D 机械八音盒 (Snow Globe 3D Mechanical Music Box)

集 **音频-机芯音钉映射算法 + Blender 5.1 Cycles AO 烘焙 + Three.js 交互式 H5 3D 音乐水晶盒** 于一体的完整开源项目。

> 核心体验：在浏览器中旋转、上弦、更换真实 30 音阶八音盒机芯，观察音筒上的黄铜音钉实时拨动钢制音梳、驱动调速风轮与水晶球内的小动物雪景。

---

## 核心特性

1. **音频到 30 音阶机械机芯映射 (`scripts/audio_to_musicbox.py`)**
   - 参考真实 Sankyo 30 音阶（`F3–F6`）音梳物理规格，通过 STFT 对数频带滤波器组 + 频谱通量（Spectral Flux）起音检测 + BPM 节拍估计，将 WAV/MP3 音频映射为音筒柱面音钉坐标。
   - 严格遵循八音盒机械约束：单音齿最小重击间隔保护、同时拨齿扭矩上限（≤ 4 音），防止物理卡齿。
2. **Blender 5.1 机芯建模、Cycles 烘焙与 GLB 导出 (`scripts/bake_music_box_assets.py`)**
   - 为胡桃木水晶球底座雕刻正面弧形**黄铜玻璃透视橱窗**与右侧**径向 3D 发条钥匙**。
   - 构建 30 音阶机芯（铸件基板、发条盒、传动齿轮组、空气阻尼调速风轮、带低音配重块的 30 根独立命名钢制音齿），通过 Cycles 烘焙 Ambient Occlusion 贴图并导出轻量化 `.glb`。
   - 按每首 BGM 的音钉映射 JSON 分别烘焙带真实 3D 黄铜音钉的音筒模型。
3. **H5 Three.js 交互与声光引擎 (`h5_music_box/`)**
   - **自定义 GLSL 光效 + 省电开关**：水晶球菲涅尔彩虹边缘光、木屋/路灯暖光体积光晕、梦幻星尘 Bokeh 粒子，支持顶部一键「✨ 光效: 开/关」节省 GPU 与电量。
   - **仪式感上发条**：
     - **桌面端**：类游戏开保险箱黄铜刻度转盘（鼠标画圆拖拽 / 滚轮 / `D` 键），支持直接拖拽 3D 发条钥匙，每 `15°` 触发棘轮咔哒反馈；
     - **移动端**：`DeviceOrientation` 手腕旋拧上弦 + 震动反馈、`DeviceMotion` 轻摇唤起漫天飞雪。
   - **八音盒声学与拟音引擎**：随发条张力升调的棘轮声、满弦止挡闷响、换芯卡扣声、运转时的齿轮底板「沙沙」声，以及高通金属共振滤波 + 30 音梳实时拨弦合成。
   - **换芯与实时制芯**：内置 4 首预烘焙机芯卡带（切换时镜头推入橱窗滑出换芯），同时支持**上传本地 MP3/WAV** 在浏览器端实时 FFT 制芯。

---

## 目录结构

```text
├── h5_music_box/                 # Vite + Three.js H5 交互应用
│   ├── index.html
│   ├── package.json
│   ├── public/
│   │   ├── audio/                # 4 首轻量 M4A 背景音乐
│   │   ├── models/               # Blender 烘焙导出的舞台与机芯 GLB
│   │   └── movements/            # 30 音阶音钉映射 JSON 与 manifest
│   └── src/
│       ├── main.js               # Three.js 主场景、动画循环与换芯逻辑
│       ├── shaders.js            # GLSL 菲涅尔、暖光光晕、星尘粒子着色器
│       ├── windingRig.js         # 桌面保险箱转盘 + 移动端陀螺仪/摇晃体感
│       ├── soundEngine.js        # 机械拟音 + 八音盒声学滤波与实时音梳合成
│       └── audioAnalyzer.js      # 浏览器端实时 FFT 音频-音钉映射器
├── scripts/
│   ├── audio_to_musicbox.py      # Python 音频分析与 30 音阶音钉映射脚本
│   ├── bake_music_box_assets.py  # Blender 5.1 机芯烘焙与 GLB 导出脚本
│   ├── build_snow_globe_scene.py # 水晶球雪景 Blender 场景构建脚本
│   └── render_snow_globe.py      # 10-bit HLG HDR 视频离线渲染脚本
└── README.md
```

---

## 快速启动 H5 音乐盒

```bash
cd h5_music_box
npm install
npm run dev
```

浏览器打开 `http://localhost:5173` 即可体验。
