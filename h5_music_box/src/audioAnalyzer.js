/**
 * Browser-side Audio-to-Music-Box 30-Note Cylinder Pin Mapper.
 * Mirrors scripts/audio_to_musicbox.py for user-uploaded MP3/WAV files.
 */

export const COMB_30_MIDI = [
  53, 55, 57, 59,
  60, 62, 64, 65, 67, 69, 70, 71,
  72, 73, 74, 75, 76, 77, 78, 79,
  80, 81, 82, 83, 84, 85, 86, 87,
  88, 89,
];

function midiToFreq(midi) {
  return 440.0 * Math.pow(2.0, (midi - 69) / 12.0);
}

/** Lightweight radix-2 Cooley-Tukey FFT on real input of power-of-2 length. */
function fftMagnitude(frame) {
  const N = frame.length;
  const re = new Float32Array(N);
  const im = new Float32Array(N);
  for (let i = 0; i < N; i++) re[i] = frame[i];

  // Bit-reversal permutation
  let j = 0;
  for (let i = 0; i < N; i++) {
    if (i < j) {
      const tr = re[i];
      re[i] = re[j];
      re[j] = tr;
    }
    let m = N >> 1;
    while (m >= 1 && j >= m) {
      j -= m;
      m >>= 1;
    }
    j += m;
  }

  for (let size = 2; size <= N; size <<= 1) {
    const half = size >> 1;
    const step = (-2.0 * Math.PI) / size;
    for (let start = 0; start < N; start += size) {
      for (let k = 0; k < half; k++) {
        const ang = k * step;
        const wr = Math.cos(ang);
        const wi = Math.sin(ang);
        const idx1 = start + k;
        const idx2 = idx1 + half;
        const tr = wr * re[idx2] - wi * im[idx2];
        const ti = wr * im[idx2] + wi * re[idx2];
        re[idx2] = re[idx1] - tr;
        im[idx2] = im[idx1] - ti;
        re[idx1] += tr;
        im[idx1] += ti;
      }
    }
  }

  const bins = N >> 1;
  const mag = new Float32Array(bins);
  for (let i = 0; i < bins; i++) {
    mag[i] = Math.hypot(re[i], im[i]);
  }
  return mag;
}

export async function analyzeAudioFileToMovement(file, audioCtx) {
  const arrayBuf = await file.arrayBuffer();
  const decoded = await audioCtx.decodeAudioData(arrayBuf.slice(0));
  const sr = decoded.sampleRate;
  const duration = decoded.duration;

  // Mix down to mono
  const len = decoded.length;
  const mono = new Float32Array(len);
  const chCount = decoded.numberOfChannels;
  for (let c = 0; c < chCount; c++) {
    const ch = decoded.getChannelData(c);
    for (let i = 0; i < len; i++) {
      mono[i] += ch[i] / chCount;
    }
  }

  const nFft = 2048;
  const hop = 1024;
  const nFrames = Math.max(1, Math.floor((len - nFft) / hop));
  const win = new Float32Array(nFft);
  for (let i = 0; i < nFft; i++) {
    win[i] = 0.5 * (1 - Math.cos((2 * Math.PI * i) / (nFft - 1)));
  }

  const bins = nFft >> 1;
  const toothFreqs = COMB_30_MIDI.map(midiToFreq);
  const filterbank = toothFreqs.map((tf) => {
    const row = new Float32Array(bins);
    const logT = Math.log2(tf);
    let sum = 0;
    for (let b = 1; b < bins; b++) {
      const f = (b * sr) / nFft;
      const d = (Math.log2(f) - logT) / 0.055;
      const w = Math.exp(-0.5 * d * d);
      row[b] = w;
      sum += w;
    }
    if (sum > 1e-8) {
      for (let b = 1; b < bins; b++) row[b] /= sum;
    }
    return row;
  });

  // Compute 30-band energy over frames
  const frameBuf = new Float32Array(nFft);
  const energies = Array.from({ length: 30 }, () => new Float32Array(nFrames));
  for (let f = 0; f < nFrames; f++) {
    const offset = f * hop;
    for (let i = 0; i < nFft; i++) frameBuf[i] = mono[offset + i] * win[i];
    const mag = fftMagnitude(frameBuf);
    for (let t = 0; t < 30; t++) {
      const fb = filterbank[t];
      let e = 0;
      for (let b = 1; b < bins; b++) e += fb[b] * mag[b];
      energies[t][f] = e;
    }
  }

  // Spectral flux onsets + peak picking
  const candidates = [];
  const minDistFrames = Math.max(2, Math.round((0.09 * sr) / hop));
  for (let t = 0; t < 30; t++) {
    const row = energies[t];
    const flux = new Float32Array(nFrames);
    let sumFlux = 0;
    for (let f = 1; f < nFrames; f++) {
      const d = Math.max(0, row[f] - row[f - 1]);
      flux[f] = d;
      sumFlux += d;
    }
    const meanFlux = sumFlux / Math.max(1, nFrames);
    let lastPeak = -minDistFrames;
    for (let f = 1; f < nFrames - 1; f++) {
      if (
        f - lastPeak >= minDistFrames &&
        flux[f] > meanFlux * 1.8 &&
        flux[f] >= flux[f - 1] &&
        flux[f] >= flux[f + 1]
      ) {
        const timeSec = (f * hop + nFft * 0.5) / sr;
        if (timeSec >= 0.05 && timeSec <= duration - 0.05) {
          candidates.push({ strength: flux[f], tooth: t, timeSec });
          lastPeak = f;
        }
      }
    }
  }

  candidates.sort((a, b) => b.strength - a.strength);
  const maxStr = candidates.length ? candidates[0].strength : 1.0;

  // Enforce mechanical constraints (320 steps, max 4 polyphony, min gap 4)
  const nSteps = 320;
  const colCounts = new Map();
  const toothSteps = Array.from({ length: 30 }, () => []);
  const pins = [];

  for (const c of candidates) {
    if (pins.length >= 210) break;
    const col = Math.round((c.timeSec / duration) * nSteps) % nSteps;
    if ((colCounts.get(col) || 0) >= 4) continue;

    let tooClose = false;
    for (const prev of toothSteps[c.tooth]) {
      const diff = Math.abs(col - prev);
      if (Math.min(diff, nSteps - diff) < 4) {
        tooClose = true;
        break;
      }
    }
    if (tooClose) continue;

    colCounts.set(col, (colCounts.get(col) || 0) + 1);
    toothSteps[c.tooth].push(col);
    pins.push({
      tooth: c.tooth,
      col,
      angle_rad: Number(((col / nSteps) * Math.PI * 2).toFixed(5)),
      time_sec: Number(((col / nSteps) * duration).toFixed(4)),
      strength: Number(Math.min(1, c.strength / maxStr).toFixed(3)),
    });
  }

  pins.sort((a, b) => a.col - b.col || a.tooth - b.tooth);

  const objectUrl = URL.createObjectURL(file);
  const baseName = file.name.replace(/\.[^/.]+$/, "");
  return {
    id: `custom_${Date.now()}`,
    title: baseName.slice(0, 14),
    subtitle: "实时频谱制芯 · 30-Note",
    duration: Number(duration.toFixed(3)),
    bpm: 100,
    num_teeth: 30,
    pin_count: pins.length,
    audio_url: objectUrl,
    isCustom: true,
    pins,
  };
}
