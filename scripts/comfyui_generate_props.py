"""
通过本地 ComfyUI HTTP API (127.0.0.1:8188) 串联：
  Z-Image Turbo (GGUF) 生图  -->  Hunyuan3D 2.1 (hunyuan_3d_v2.1.safetensors) 生成 .glb 网格
并将生成的硬表面道具拷贝至 assets/props_ai/。

用法：
  python scripts/comfyui_generate_props.py
"""

import json
import shutil
import time
import urllib.request
import uuid
from pathlib import Path


COMFY_URL = "http://127.0.0.1:8188"
COMFY_OUTPUT_DIR = Path(r"D:\ComfyUI\ComfyUI_windows_portable\ComfyUI\output")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROPS_AI_DIR = PROJECT_ROOT / "assets" / "props_ai"
PROPS_REF_DIR = PROJECT_ROOT / "assets" / "props_ai" / "refs"

PROPS_SPEC = [
    (
        "wukong_crown",
        "Chinese mythological Sun Wukong Phoenix Wing Golden Crown, ornate gold filigree dragon and cloud engravings, dark purple metal base, symmetrical front view, isolated on pure white background, studio flat lighting, no shadows, 3D game prop",
        4201,
    ),
    (
        "erlang_spear",
        "Chinese mythological Erlang Shen Three-Pointed Double-Edged Spear Blade San Jian Liang Ren Dao, ornate silver and dark steel blade with dragon head guard, symmetrical full weapon vertical view, isolated on pure white background, studio flat lighting, no shadows, 3D weapon asset",
        4202,
    ),
    (
        "jingubang_cuff",
        "Ornate ancient Chinese golden metal ring cuff with embossed dragon and cloud relief patterns, cylindrical collar prop, isolated on pure white background, studio flat lighting, no shadows, 3D asset",
        4203,
    ),
]


def _post_prompt(prompt_graph: dict, client_id: str) -> str:
    payload = json.dumps({"prompt": prompt_graph, "client_id": client_id}).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_URL}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    return res["prompt_id"]


def _wait_history(prompt_id: str, timeout_sec: int = 300) -> dict:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        with urllib.request.urlopen(f"{COMFY_URL}/history/{prompt_id}", timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if prompt_id in data:
            entry = data[prompt_id]
            if entry.get("status", {}).get("completed", False) or entry.get("outputs"):
                return entry
        time.sleep(2.0)
    raise TimeoutError(f"ComfyUI 任务超时: {prompt_id}")


def build_zimage_graph(prompt_text: str, seed: int, prefix: str) -> dict:
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "z_image_turbo-Q4_K.gguf"}},
        "2": {
            "class_type": "CLIPLoaderGGUF",
            "inputs": {"clip_name": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "type": "lumina2"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt_text, "clip": ["2", 0]}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
        "7": {"class_type": "ModelSamplingAuraFlow", "inputs": {"shift": 3.0, "model": ["1", 0]}},
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": 8,
                "cfg": 1.0,
                "sampler_name": "res_multistep",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["7", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["6", 0],
            },
        },
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"filename_prefix": f"zimage_{prefix}", "images": ["9", 0]}},
    }


def build_hy3d_graph(image_filename: str, seed: int, prefix: str) -> dict:
    return {
        "1": {"class_type": "ImageOnlyCheckpointLoader", "inputs": {"ckpt_name": "hunyuan_3d_v2.1.safetensors"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": image_filename}},
        "3": {
            "class_type": "CLIPVisionEncode",
            "inputs": {"clip_vision": ["1", 1], "image": ["2", 0], "crop": "center"},
        },
        "4": {"class_type": "Hunyuan3Dv2Conditioning", "inputs": {"clip_vision_output": ["3", 0]}},
        "5": {"class_type": "EmptyLatentHunyuan3Dv2", "inputs": {"resolution": 3072, "batch_size": 1}},
        "6": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": 25,
                "cfg": 5.5,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["4", 0],
                "negative": ["4", 1],
                "latent_image": ["5", 0],
            },
        },
        "7": {
            "class_type": "VAEDecodeHunyuan3D",
            "inputs": {"samples": ["6", 0], "vae": ["1", 2], "num_chunks": 8000, "octree_resolution": 256},
        },
        "8": {"class_type": "VoxelToMeshBasic", "inputs": {"voxel": ["7", 0], "threshold": 0.6}},
        "9": {"class_type": "SaveGLB", "inputs": {"mesh": ["8", 0], "filename_prefix": f"hy3d_{prefix}"}},
    }


def main() -> None:
    PROPS_AI_DIR.mkdir(parents=True, exist_ok=True)
    PROPS_REF_DIR.mkdir(parents=True, exist_ok=True)
    client_id = str(uuid.uuid4())

    for name, prompt_text, seed in PROPS_SPEC:
        print(f"[comfyui] 1/2 Z-Image 生图: {name}...")
        pid_img = _post_prompt(build_zimage_graph(prompt_text, seed, name), client_id)
        hist_img = _wait_history(pid_img, timeout_sec=180)
        img_info = hist_img["outputs"]["10"]["images"][0]
        img_name = img_info["filename"]
        src_img = COMFY_OUTPUT_DIR / img_info.get("subfolder", "") / img_name
        shutil.copy2(src_img, PROPS_REF_DIR / f"{name}.png")

        # 将图片拷贝到 ComfyUI/input 供 LoadImage 读取
        comfy_input = COMFY_OUTPUT_DIR.parent / "input" / img_name
        shutil.copy2(src_img, comfy_input)
        print(f"[comfyui]   参考图已生成: {PROPS_REF_DIR / f'{name}.png'}")

        print(f"[comfyui] 2/2 Hunyuan3D 2.1 生成 3D 网格: {name}...")
        pid_3d = _post_prompt(build_hy3d_graph(img_name, seed + 100, name), client_id)
        hist_3d = _wait_history(pid_3d, timeout_sec=360)

        # 查找生成的 .glb
        out_3d = hist_3d.get("outputs", {}).get("9", {})
        glb_rel = None
        for key in ("3d", "meshes", "files", "result"):
            items = out_3d.get(key)
            if items and isinstance(items, list):
                first = items[0]
                glb_rel = first.get("filename") if isinstance(first, dict) else first
                break
        if not glb_rel:
            candidates = sorted(COMFY_OUTPUT_DIR.glob(f"hy3d_{name}*.glb"), key=lambda p: p.stat().st_mtime, reverse=True)
            if candidates:
                glb_rel = candidates[0].name

        if not glb_rel:
            raise RuntimeError(f"未在 ComfyUI 输出中找到 {name} 的 .glb: {out_3d}")

        src_glb = COMFY_OUTPUT_DIR / glb_rel
        dst_glb = PROPS_AI_DIR / f"{name}.glb"
        shutil.copy2(src_glb, dst_glb)
        print(f"[comfyui]   3D 道具已导出: {dst_glb}")


if __name__ == "__main__":
    main()
