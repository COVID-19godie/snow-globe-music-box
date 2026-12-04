"""Download CC0 open-source 3D models, PBR textures, and HDRI for the Snow Globe scene."""

import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSET_DIR = ROOT / "assets" / "snow_globe"
MODELS_DIR = ASSET_DIR / "models"
PH_MODELS_DIR = ASSET_DIR / "polyhaven_models"
TEXTURES_DIR = ASSET_DIR / "textures"
HDRI_DIR = ASSET_DIR / "hdri"

for d in (MODELS_DIR, PH_MODELS_DIR, TEXTURES_DIR, HDRI_DIR):
    d.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "Mozilla/5.0"}

QUATERNIUS_BASE = (
    "https://raw.githubusercontent.com/trebeljahr/quaternius-showcase/main/public/glb"
)

QUATERNIUS_FILES = [
    # Cozy Fairytale Cottages & Village Props
    "medieval_village_pack/House_1.glb",
    "medieval_village_pack/House_2.glb",
    "medieval_village_pack/House_4.glb",
    "medieval_village_pack/Fence.glb",
    "medieval_village_pack/Bench_1.glb",
    "medieval_village_pack/Well.glb",
    "medieval_village_pack/Bonfire_Lit.glb",
    "medieval_village_pack/Path_Straight.glb",
    # Rigged & Animated Cute Animals
    "animals_pack/Fox.glb",
    "animals_pack/Deer.glb",
    "animals_pack/Stag.glb",
    "animals_pack/Husky.glb",
    # Snow-Covered Nature
    "nature_pack/PineTree_Snow_1.glb",
    "nature_pack/PineTree_Snow_2.glb",
    "nature_pack/PineTree_Snow_3.glb",
    "nature_pack/PineTree_Snow_4.glb",
    "nature_pack/PineTree_Snow_5.glb",
    "nature_pack/BirchTree_Snow_1.glb",
    "nature_pack/BirchTree_Snow_2.glb",
    "nature_pack/Bush_Snow_1.glb",
    "nature_pack/Bush_Snow_2.glb",
    "nature_pack/Rock_Snow_1.glb",
    "nature_pack/Rock_Snow_2.glb",
    "nature_pack/Rock_Snow_3.glb",
    "nature_pack/TreeStump_Snow.glb",
    "nature_pack/WoodLog_Snow.glb",
]


def download_file(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 100:
        print(f"[SKIP] {dest.name} ({dest.stat().st_size} bytes)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    dest.write_bytes(data)
    print(f"[OK]   {dest.relative_to(ASSET_DIR)} ({len(data)} bytes)")


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_polyhaven_gltf(asset_id: str, out_dir: Path, res: str = "1k") -> None:
    files = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    gltf_info = files.get("gltf", {}).get(res, {}).get("gltf")
    if not gltf_info:
        # fallback resolution
        for cand in ("2k", "1k", "4k"):
            if cand in files.get("gltf", {}):
                gltf_info = files["gltf"][cand].get("gltf")
                break
    if not gltf_info:
        print(f"[WARN] No gltf found for {asset_id}")
        return
    target = out_dir / asset_id
    target.mkdir(parents=True, exist_ok=True)
    download_file(gltf_info["url"], target / f"{asset_id}_{res}.gltf")
    for rel_path, meta in gltf_info.get("include", {}).items():
        download_file(meta["url"], target / rel_path)


def download_polyhaven_texture(asset_id: str, out_dir: Path, res: str = "1k") -> None:
    files = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    target = out_dir / asset_id
    target.mkdir(parents=True, exist_ok=True)
    for map_name in ("Diffuse", "Rough", "nor_gl", "Displacement"):
        map_info = files.get(map_name, {}).get(res)
        if not map_info:
            continue
        ext_entry = map_info.get("jpg") or map_info.get("png")
        if ext_entry:
            ext = "jpg" if "jpg" in map_info else "png"
            download_file(ext_entry["url"], target / f"{asset_id}_{map_name}_{res}.{ext}")


def download_polyhaven_hdri(asset_id: str, out_dir: Path, res: str = "2k") -> None:
    files = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    hdri_info = files.get("hdri", {}).get(res, {}).get("exr")
    if not hdri_info:
        hdri_info = files.get("hdri", {}).get(res, {}).get("hdr")
    if hdri_info:
        ext = hdri_info["url"].split(".")[-1]
        download_file(hdri_info["url"], out_dir / f"{asset_id}_{res}.{ext}")


def main() -> None:
    print("=== Downloading Quaternius CC0 GLB models ===")
    for rel in QUATERNIUS_FILES:
        url = f"{QUATERNIUS_BASE}/{rel}"
        dest = MODELS_DIR / rel
        download_file(url, dest)

    print("\n=== Downloading Poly Haven CC0 props ===")
    for ph_model in ("wooden_lantern_01", "Lantern_01"):
        download_polyhaven_gltf(ph_model, PH_MODELS_DIR, res="1k")

    print("\n=== Downloading Poly Haven CC0 textures ===")
    for ph_tex in ("snow_02", "dark_wooden_planks"):
        download_polyhaven_texture(ph_tex, TEXTURES_DIR, res="1k")

    print("\n=== Downloading Poly Haven CC0 night HDRI ===")
    download_polyhaven_hdri("lakeside_night", HDRI_DIR, res="2k")
    download_polyhaven_hdri("horn-koppe_snow", HDRI_DIR, res="2k")

    print("\nDone!")


if __name__ == "__main__":
    main()
