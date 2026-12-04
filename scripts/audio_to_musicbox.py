"""Audio-to-Music-Box 30-Note Cylinder Pin Mapping Algorithm.

Analyzes WAV audio tracks using STFT + 30-note Sankyo-style log-frequency
comb filterbank, spectral flux onset detection, and mechanical music box
constraints (per-tooth repeat clearance and polyphony torque cap).
Exports pin layout JSON files and compressed M4A audio for the H5 app.
"""

from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import find_peaks

ROOT = Path(__file__).resolve().parent.parent
BGM_DIR = ROOT / "assets" / "snow_globe" / "bgm"
MOVEMENTS_DIR = ROOT / "assets" / "snow_globe" / "movements"
H5_PUBLIC_DIR = ROOT / "h5_music_box" / "public"
FFMPEG_EXE = Path(r"D:\software\ffmpeg\bin\ffmpeg.exe")

# Standard 30-note Sankyo-style comb MIDI layout (bass F3..B3 + C4..F6)
COMB_30_MIDI = [
    53, 55, 57, 59,                     # F3, G3, A3, B3 (weighted bass teeth)
    60, 62, 64, 65, 67, 69, 70, 71,     # C4, D4, E4, F4, G4, A4, A#4, B4
    72, 73, 74, 75, 76, 77, 78, 79,     # C5..G5 (chromatic)
    80, 81, 82, 83, 84, 85, 86, 87,     # G#5..D#6
    88, 89,                             # E6, F6
]

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

TRACKS = [
    {
        "id": "winter_bell",
        "wav": "bgm_28s_seed2026.wav",
        "title": "冬夜八音盒",
        "subtitle": "Snow Within Snow · 30-Note Cylinder",
        "bpm_hint": 96.0,
    },
    {
        "id": "moonlight_waltz",
        "wav": "bgm_28s_seed888.wav",
        "title": "星河圆舞曲",
        "subtitle": "Moonlight Waltz · 30-Note Cylinder",
        "bpm_hint": 108.0,
    },
    {
        "id": "cabin_lullaby",
        "wav": "bgm_seed42.wav",
        "title": "暖炉摇篮曲",
        "subtitle": "Cabin Lullaby · 30-Note Cylinder",
        "bpm_hint": 84.0,
    },
    {
        "id": "starlight_chime",
        "wav": "bgm_seed777.wav",
        "title": "极光风铃",
        "subtitle": "Starlight Chime · 30-Note Cylinder",
        "bpm_hint": 112.0,
    },
]

# Physical cylinder geometry (meters in Blender / Three.js scene scale)
CYLINDER_RADIUS = 0.22
CYLINDER_LENGTH = 0.72
PIN_HEIGHT = 0.018
PIN_RADIUS = 0.0055


def midi_to_name(midi: int) -> str:
    return f"{NOTE_NAMES_SHARP[midi % 12]}{(midi // 12) - 1}"


def midi_to_freq(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def read_wav_mono(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported sample width {sampwidth} in {path}")

    if n_channels > 1:
        data = data.reshape(-1, n_channels).mean(axis=1)
    return data, sr


def compute_comb_energies(audio: np.ndarray, sr: int, n_fft: int = 4096, hop: int = 512) -> tuple[np.ndarray, np.ndarray]:
    """Compute 30-tooth energy matrix (30, n_frames) via Hann-windowed STFT."""
    n_frames = 1 + max(0, (len(audio) - n_fft) // hop)
    window = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)

    # Precompute Gaussian log-frequency filterbank for the 30 comb teeth
    tooth_freqs = np.array([midi_to_freq(m) for m in COMB_30_MIDI], dtype=np.float32)
    # Avoid log(0)
    safe_freqs = np.maximum(freqs, 1.0)
    log_freqs = np.log2(safe_freqs)[None, :]  # (1, n_bins)
    log_teeth = np.log2(tooth_freqs)[:, None]  # (30, 1)

    # Bandwidth ~ 0.65 semitone (0.054 octaves)
    sigma_oct = 0.048
    fb = np.exp(-0.5 * ((log_freqs - log_teeth) / sigma_oct) ** 2)
    fb[:, 0] = 0.0
    # Normalize each filter row
    row_sums = np.maximum(fb.sum(axis=1, keepdims=True), 1e-8)
    fb = fb / row_sums

    # Vectorized framing
    indices = np.arange(n_fft)[None, :] + (np.arange(n_frames) * hop)[:, None]
    frames = audio[indices] * window[None, :]
    mag = np.abs(np.fft.rfft(frames, axis=1))  # (n_frames, n_bins)
    energies = fb @ mag.T  # (30, n_frames)
    times = (np.arange(n_frames) * hop + n_fft * 0.5) / sr
    return energies, times


def estimate_bpm(energies: np.ndarray, times: np.ndarray, bpm_hint: float) -> float:
    flux = np.maximum(0.0, np.diff(energies, axis=1, prepend=energies[:, :1])).sum(axis=0)
    if len(times) < 4:
        return bpm_hint
    dt = float(times[1] - times[0])
    flux = flux - np.mean(flux)
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1 :]
    min_lag = max(1, int(round((60.0 / 150.0) / dt)))
    max_lag = min(len(ac) - 1, int(round((60.0 / 60.0) / dt)))
    if max_lag <= min_lag:
        return bpm_hint
    best_lag = min_lag + int(np.argmax(ac[min_lag : max_lag + 1]))
    bpm = 60.0 / (best_lag * dt)
    return round(float(bpm), 1)


def map_audio_to_pins(
    energies: np.ndarray,
    times: np.ndarray,
    duration: float,
    n_steps: int = 320,
    min_tooth_gap_steps: int = 4,
    max_polyphony: int = 4,
    target_pins: int = 210,
) -> list[dict[str, Any]]:
    """Convert 30-band energies into mechanically valid cylinder pin coordinates."""
    # Positive spectral flux per tooth
    flux = np.maximum(0.0, np.diff(energies, axis=1, prepend=energies[:, :1]))
    # Smooth slightly in time (3-frame moving average)
    kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
    for i in range(flux.shape[0]):
        flux[i] = np.convolve(flux[i], kernel, mode="same")

    global_med = float(np.median(flux))
    global_std = float(np.std(flux))

    # Candidate peaks across all 30 teeth
    candidates: list[tuple[float, int, float]] = []
    min_dist_frames = max(2, int(round(0.09 / max(1e-4, times[1] - times[0]))))
    for tooth_idx in range(flux.shape[0]):
        row = flux[tooth_idx]
        prom = max(global_med * 1.15, global_std * 0.45)
        peaks, props = find_peaks(row, height=prom, distance=min_dist_frames, prominence=prom * 0.5)
        for p in peaks:
            t_sec = float(times[p])
            if 0.05 <= t_sec <= duration - 0.05:
                candidates.append((float(row[p]), tooth_idx, t_sec))

    # Sort strongest musical onsets first
    candidates.sort(key=lambda x: x[0], reverse=True)
    max_strength = candidates[0][0] if candidates else 1.0

    # Quantize to angular steps [0..n_steps-1] with mechanical constraints
    col_counts: dict[int, int] = {}
    tooth_steps: dict[int, list[int]] = {i: [] for i in range(30)}
    selected: list[dict[str, Any]] = []

    for strength, tooth_idx, t_sec in candidates:
        if len(selected) >= target_pins:
            break
        col = int(round((t_sec / duration) * n_steps)) % n_steps
        if col_counts.get(col, 0) >= max_polyphony:
            continue

        # Circular distance check on the same tooth (avoid jamming vibrating tooth)
        too_close = False
        for prev_col in tooth_steps[tooth_idx]:
            diff = abs(col - prev_col)
            circ_diff = min(diff, n_steps - diff)
            if circ_diff < min_tooth_gap_steps:
                too_close = True
                break
        if too_close:
            continue

        col_counts[col] = col_counts.get(col, 0) + 1
        tooth_steps[tooth_idx].append(col)
        angle_rad = (col / n_steps) * (2.0 * math.pi)
        selected.append(
            {
                "tooth": tooth_idx,
                "col": col,
                "angle_rad": round(angle_rad, 5),
                "time_sec": round((col / n_steps) * duration, 4),
                "strength": round(min(1.0, strength / max_strength), 3),
            }
        )

    selected.sort(key=lambda p: (p["col"], p["tooth"]))
    return selected


def transcode_m4a(wav_path: Path, out_m4a: Path) -> None:
    out_m4a.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(FFMPEG_EXE),
        "-y",
        "-i",
        str(wav_path),
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ar",
        "44100",
        str(out_m4a),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> None:
    MOVEMENTS_DIR.mkdir(parents=True, exist_ok=True)
    H5_AUDIO_DIR = H5_PUBLIC_DIR / "audio"
    H5_MOV_DIR = H5_PUBLIC_DIR / "movements"
    H5_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    H5_MOV_DIR.mkdir(parents=True, exist_ok=True)

    manifest: list[dict[str, Any]] = []

    for track in TRACKS:
        wav_path = BGM_DIR / track["wav"]
        audio, sr = read_wav_mono(wav_path)
        duration = len(audio) / sr
        energies, times = compute_comb_energies(audio, sr)
        bpm = estimate_bpm(energies, times, track["bpm_hint"])
        pins = map_audio_to_pins(energies, times, duration)

        m4a_name = f"{track['id']}.m4a"
        transcode_m4a(wav_path, H5_AUDIO_DIR / m4a_name)

        data = {
            "id": track["id"],
            "title": track["title"],
            "subtitle": track["subtitle"],
            "duration": round(duration, 3),
            "bpm": bpm,
            "num_teeth": len(COMB_30_MIDI),
            "midi_notes": COMB_30_MIDI,
            "note_names": [midi_to_name(m) for m in COMB_30_MIDI],
            "cylinder_radius": CYLINDER_RADIUS,
            "cylinder_length": CYLINDER_LENGTH,
            "pin_height": PIN_HEIGHT,
            "pin_radius": PIN_RADIUS,
            "pin_count": len(pins),
            "audio_url": f"audio/{m4a_name}",
            "glb_url": f"models/movement_{track['id']}.glb",
            "pins": pins,
        }

        json_name = f"{track['id']}_movement.json"
        for target_dir in (MOVEMENTS_DIR, H5_MOV_DIR):
            (target_dir / json_name).write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        manifest.append(
            {
                "id": track["id"],
                "title": track["title"],
                "subtitle": track["subtitle"],
                "duration": data["duration"],
                "bpm": bpm,
                "pin_count": len(pins),
                "audio_url": data["audio_url"],
                "glb_url": data["glb_url"],
                "json_url": f"movements/{json_name}",
            }
        )
        print(
            f"[OK] {track['id']}: dur={duration:.2f}s, bpm={bpm}, pins={len(pins)}"
        )

    (H5_MOV_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Wrote manifest with {len(manifest)} movements.")


if __name__ == "__main__":
    main()
