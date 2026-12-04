/**
 * Ceremonial Winding Rig:
 * 1. Desktop: Video-game safe-cracking brass dial (circular drag, scroll wheel, A/D keys)
 * 2. Mobile: DeviceOrientation clockwise wrist-twist winding + DeviceMotion shake snowstorm
 */

export function createWindingRig({
  dialEl,
  knobEl,
  sensorBtnEl,
  sensorHintEl,
  onWindDelta,
  onDetent,
  onShakeSnowstorm,
}) {
  let dialAngleDeg = 0;
  let detentAccumDeg = 0;
  let isDraggingDial = false;
  let prevMouseAngle = null;
  let sensorsActive = false;

  const DETENT_DEG = 15;
  const TENSION_PER_DEG = 1 / 1080; // 3 full turns (1080 deg) to wind 0% -> 100%

  function applyRotationDelta(degDelta) {
    if (degDelta <= 0) return;
    dialAngleDeg = (dialAngleDeg + degDelta) % 360;
    if (knobEl) {
      knobEl.style.transform = `rotate(${dialAngleDeg.toFixed(1)}deg)`;
    }
    onWindDelta(degDelta * TENSION_PER_DEG, degDelta);

    detentAccumDeg += degDelta;
    if (detentAccumDeg >= DETENT_DEG) {
      detentAccumDeg %= DETENT_DEG;
      onDetent();
      if (navigator.vibrate) {
        try {
          navigator.vibrate(8);
        } catch {}
      }
    }
  }

  // --- 1. Desktop Safe-Dial Circular Drag ---
  function getPointerAngleDeg(clientX, clientY) {
    const rect = dialEl.getBoundingClientRect();
    const cx = rect.left + rect.width * 0.5;
    const cy = rect.top + rect.height * 0.5;
    return (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI;
  }

  if (dialEl) {
    dialEl.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      isDraggingDial = true;
      prevMouseAngle = getPointerAngleDeg(e.clientX, e.clientY);
      dialEl.setPointerCapture?.(e.pointerId);
      dialEl.classList.add('active');
    });

    window.addEventListener('pointermove', (e) => {
      if (!isDraggingDial || prevMouseAngle === null) return;
      const cur = getPointerAngleDeg(e.clientX, e.clientY);
      let diff = cur - prevMouseAngle;
      if (diff > 180) diff -= 360;
      if (diff < -180) diff += 360;
      prevMouseAngle = cur;
      // Clockwise rotation winds forward; allow slight reverse feel without draining
      if (diff > 0.4) {
        applyRotationDelta(diff);
      }
    });

    window.addEventListener('pointerup', () => {
      if (isDraggingDial) {
        isDraggingDial = false;
        prevMouseAngle = null;
        dialEl.classList.remove('active');
      }
    });

    // Scroll wheel on dial
    dialEl.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        const step = Math.abs(e.deltaY) > 0 ? 15 : 0;
        if (step > 0) applyRotationDelta(step);
      },
      { passive: false }
    );
  }

  // Keyboard A/D or ArrowLeft/ArrowRight
  window.addEventListener('keydown', (e) => {
    if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return;
    if (e.key === 'd' || e.key === 'D' || e.key === 'ArrowRight') {
      applyRotationDelta(15);
    }
  });

  // --- 2. Mobile Gyroscope / Accelerometer Sensors ---
  let lastAlpha = null;
  let lastShakeTime = 0;

  function handleOrientation(ev) {
    if (ev.alpha === null && ev.gamma === null) return;
    const ang = ev.alpha ?? ev.gamma ?? 0;
    if (lastAlpha !== null) {
      let diff = ang - lastAlpha;
      if (diff > 180) diff -= 360;
      if (diff < -180) diff += 360;
      // Take clockwise or twist motion magnitude above noise floor
      const absDiff = Math.abs(diff);
      if (absDiff > 1.8 && absDiff < 45) {
        applyRotationDelta(absDiff * 1.4);
      }
    }
    lastAlpha = ang;
  }

  function handleMotion(ev) {
    const acc = ev.accelerationIncludingGravity || ev.acceleration;
    if (!acc) return;
    const mag = Math.hypot(acc.x || 0, acc.y || 0, acc.z || 0);
    const now = performance.now();
    // Typical gravity is ~9.8; > 18.5 indicates intentional shake
    if (mag > 18.5 && now - lastShakeTime > 550) {
      lastShakeTime = now;
      onShakeSnowstorm();
      applyRotationDelta(22);
    }
  }

  async function enableMobileSensors() {
    if (sensorsActive) return true;
    try {
      if (
        typeof DeviceOrientationEvent !== 'undefined' &&
        typeof DeviceOrientationEvent.requestPermission === 'function'
      ) {
        const perm = await DeviceOrientationEvent.requestPermission();
        if (perm !== 'granted') return false;
      }
      if (
        typeof DeviceMotionEvent !== 'undefined' &&
        typeof DeviceMotionEvent.requestPermission === 'function'
      ) {
        await DeviceMotionEvent.requestPermission().catch(() => {});
      }
      window.addEventListener('deviceorientation', handleOrientation);
      window.addEventListener('devicemotion', handleMotion);
      sensorsActive = true;
      if (sensorBtnEl) {
        sensorBtnEl.textContent = '📱 体感上弦已开启';
        sensorBtnEl.classList.add('active');
      }
      if (sensorHintEl) {
        sensorHintEl.textContent = '顺时针转动手腕上发条 · 轻摇唤起暴风雪';
      }
      return true;
    } catch {
      return false;
    }
  }

  const hasSensorApi =
    typeof window !== 'undefined' &&
    ('DeviceOrientationEvent' in window || 'DeviceMotionEvent' in window);
  const isTouchDevice =
    typeof window !== 'undefined' &&
    ('ontouchstart' in window || navigator.maxTouchPoints > 0);

  if (sensorBtnEl) {
    if (hasSensorApi && isTouchDevice) {
      sensorBtnEl.style.display = 'flex';
      sensorBtnEl.addEventListener('click', () => {
        enableMobileSensors();
      });
    } else {
      sensorBtnEl.style.display = 'none';
    }
  }

  return {
    applyRotationDelta,
    enableMobileSensors,
    isSensorsActive: () => sensorsActive,
  };
}
