/**
 * Mechanical Foley & Music-Box Style Audio Engine
 * - Pitch-rising brass ratchet clicks & end-stop lock clunk
 * - Cartridge slide/latch click on movement swap
 * - Continuous mechanical bedplate / governor "shasha" whirr
 * - Music-box acoustic resonance filter + live 30-tooth steel comb tine pluck synth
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

export class MusicBoxSoundEngine {
  constructor(audioEl) {
    this.audioEl = audioEl;
    this.ctx = null;
    this.mode = 'musicbox_blend'; // 'musicbox_blend' | 'pure_comb' | 'original'
    this.mediaSource = null;
    this.bgmGain = null;
    this.dryGain = null;
    this.wetGain = null;
    this.whirrGain = null;
    this.whirrFilter = null;
    this.endStopPlayed = false;
  }

  ensureContext() {
    if (!this.ctx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new Ctx();
      this._setupGraph();
    }
    if (this.ctx.state === 'suspended') {
      this.ctx.resume();
    }
    return this.ctx;
  }

  _setupGraph() {
    const ctx = this.ctx;

    // 1. Route HTMLAudioElement through Music-Box Resonant Filter Chain
    try {
      this.mediaSource = ctx.createMediaElementSource(this.audioEl);
      this.bgmGain = ctx.createGain();
      this.dryGain = ctx.createGain();
      this.wetGain = ctx.createGain();

      // Strip modern sub-bass (<320Hz) & accentuate metallic box resonance (1.9kHz, 3.8kHz)
      const hp = ctx.createBiquadFilter();
      hp.type = 'highpass';
      hp.frequency.value = 340;

      const bell1 = ctx.createBiquadFilter();
      bell1.type = 'peaking';
      bell1.frequency.value = 1900;
      bell1.Q.value = 1.6;
      bell1.gain.value = 5.5;

      const bell2 = ctx.createBiquadFilter();
      bell2.type = 'peaking';
      bell2.frequency.value = 3800;
      bell2.Q.value = 1.8;
      bell2.gain.value = 4.0;

      const lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.value = 7200;

      this.mediaSource.connect(this.dryGain);
      this.dryGain.connect(this.bgmGain);

      this.mediaSource.connect(hp);
      hp.connect(bell1);
      bell1.connect(bell2);
      bell2.connect(lp);
      lp.connect(this.wetGain);
      this.wetGain.connect(this.bgmGain);

      this.bgmGain.connect(ctx.destination);
    } catch (e) {
      console.warn('MediaElementSource fallback:', e);
    }

    // 2. Continuous Mechanical Bedplate & Governor "Shasha" Noise Loop
    const bufSize = ctx.sampleRate * 2;
    const noiseBuf = ctx.createBuffer(1, bufSize, ctx.sampleRate);
    const data = noiseBuf.getChannelData(0);
    let lastOut = 0;
    for (let i = 0; i < bufSize; i++) {
      const white = Math.random() * 2 - 1;
      // Subtle pink-ish noise + micro gear ticks
      lastOut = (lastOut + 0.08 * white) / 1.08;
      data[i] = lastOut * 2.5 + (i % 1400 < 12 ? white * 0.25 : 0);
    }

    const noiseSrc = ctx.createBufferSource();
    noiseSrc.buffer = noiseBuf;
    noiseSrc.loop = true;

    this.whirrFilter = ctx.createBiquadFilter();
    this.whirrFilter.type = 'bandpass';
    this.whirrFilter.frequency.value = 2400;
    this.whirrFilter.Q.value = 1.1;

    this.whirrGain = ctx.createGain();
    this.whirrGain.gain.value = 0.0;

    noiseSrc.connect(this.whirrFilter);
    this.whirrFilter.connect(this.whirrGain);
    this.whirrGain.connect(ctx.destination);
    noiseSrc.start();

    this.setMode(this.mode);
  }

  setMode(mode) {
    this.mode = mode;
    if (!this.dryGain || !this.wetGain) return;
    const now = this.ctx.currentTime;
    if (mode === 'musicbox_blend') {
      this.dryGain.gain.setTargetAtTime(0.08, now, 0.05);
      this.wetGain.gain.setTargetAtTime(0.65, now, 0.05);
    } else if (mode === 'pure_comb') {
      this.dryGain.gain.setTargetAtTime(0.0, now, 0.05);
      this.wetGain.gain.setTargetAtTime(0.0, now, 0.05);
    } else {
      this.dryGain.gain.setTargetAtTime(0.95, now, 0.05);
      this.wetGain.gain.setTargetAtTime(0.0, now, 0.05);
    }
  }

  updateRunningMechanicalNoise(speedRate, tension) {
    if (!this.ctx || !this.whirrGain) return;
    const now = this.ctx.currentTime;
    const targetGain = speedRate > 0.01 ? 0.022 * (0.5 + 0.5 * speedRate) : 0.0;
    this.whirrGain.gain.setTargetAtTime(targetGain, now, 0.06);
    if (this.whirrFilter) {
      this.whirrFilter.frequency.setTargetAtTime(1700 + speedRate * 1100 + tension * 300, now, 0.08);
    }
  }

  /** Brass pawl-and-ratchet click whose pitch rises with spring tension. */
  playRatchetClick(tension) {
    if (!this.ctx) return;
    if (tension >= 0.995) {
      if (!this.endStopPlayed) {
        this.playEndStopClunk();
        this.endStopPlayed = true;
      }
      return;
    }
    this.endStopPlayed = false;

    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    const baseFreq = 1320 + tension * 920 + Math.random() * 110;

    osc.type = 'triangle';
    osc.frequency.setValueAtTime(baseFreq, now);
    osc.frequency.exponentialRampToValueAtTime(340 + tension * 160, now + 0.024);

    gain.gain.setValueAtTime(0.09, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.028);

    osc.connect(gain);
    gain.connect(this.ctx.destination);
    osc.start(now);
    osc.stop(now + 0.03);
  }

  /** Heavy metallic stop clunk when spring hits 100%. */
  playEndStopClunk() {
    if (!this.ctx) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(220, now);
    osc.frequency.exponentialRampToValueAtTime(68, now + 0.09);
    gain.gain.setValueAtTime(0.22, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.095);
    osc.connect(gain);
    gain.connect(this.ctx.destination);
    osc.start(now);
    osc.stop(now + 0.1);
  }

  /** Metallic rail slide & latch click when swapping BGM movement cartridge. */
  playCartridgeSlide(isInsert = true) {
    if (!this.ctx) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(isInsert ? 420 : 620, now);
    osc.frequency.exponentialRampToValueAtTime(isInsert ? 760 : 320, now + 0.12);
    gain.gain.setValueAtTime(0.05, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.13);
    osc.connect(gain);
    gain.connect(this.ctx.destination);
    osc.start(now);
    osc.stop(now + 0.14);
  }

  /** Synthesize a crystalline 30-tooth steel comb pluck synced with cylinder pins. */
  playCombToothPluck(toothIndex, strength = 0.8) {
    if (!this.ctx || this.mode === 'original') return;
    const midi = COMB_30_MIDI[toothIndex];
    if (!midi) return;
    const freq = midiToFreq(midi);
    const now = this.ctx.currentTime;
    const vol = (this.mode === 'pure_comb' ? 0.13 : 0.055) * (0.45 + 0.55 * strength);

    // Fundamental steel tine tone
    const osc1 = this.ctx.createOscillator();
    const gain1 = this.ctx.createGain();
    osc1.type = 'sine';
    osc1.frequency.setValueAtTime(freq, now);
    gain1.gain.setValueAtTime(0.001, now);
    gain1.gain.linearRampToValueAtTime(vol, now + 0.004);
    gain1.gain.exponentialRampToValueAtTime(0.0008, now + 1.15);
    osc1.connect(gain1);
    gain1.connect(this.ctx.destination);
    osc1.start(now);
    osc1.stop(now + 1.18);

    // Metallic 2.756x cantilever overtone (decays quickly)
    const osc2 = this.ctx.createOscillator();
    const gain2 = this.ctx.createGain();
    osc2.type = 'sine';
    osc2.frequency.setValueAtTime(freq * 2.756, now);
    gain2.gain.setValueAtTime(vol * 0.28, now);
    gain2.gain.exponentialRampToValueAtTime(0.0005, now + 0.16);
    osc2.connect(gain2);
    gain2.connect(this.ctx.destination);
    osc2.start(now);
    osc2.stop(now + 0.18);
  }
}
