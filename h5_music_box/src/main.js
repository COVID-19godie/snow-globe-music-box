import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { analyzeAudioFileToMovement } from './audioAnalyzer.js';
import {
  createCrystalFresnelMaterial,
  createWarmHaloMaterial,
  createStardustParticles,
} from './shaders.js';
import { createWindingRig } from './windingRig.js';
import { MusicBoxSoundEngine } from './soundEngine.js';

// Scene coordinates (Three.js Y-up, matching Blender export_yup=True)
const MOVEMENT_ORIGIN = new THREE.Vector3(0.0, 0.34, 1.52);
const CYLINDER_LOCAL_OFFSET = new THREE.Vector3(-0.08, 0.04, -0.16);
const CYLINDER_RADIUS = 0.22;
const CYLINDER_LENGTH = 0.72;
const PIN_HEIGHT = 0.018;
const PIN_RADIUS = 0.0055;

const CAMERA_PRESETS = {
  overview: { pos: new THREE.Vector3(2.25, 2.55, 7.35), target: new THREE.Vector3(0.0, 1.32, 0.0) },
  mechanism: { pos: new THREE.Vector3(0.15, 0.62, 3.55), target: new THREE.Vector3(0.0, 0.35, 1.52) },
  globe: { pos: new THREE.Vector3(-0.9, 2.25, 4.15), target: new THREE.Vector3(0.0, 1.85, 0.0) },
};

// State
let scene, camera, renderer, controls;
let stageMixer = null;
let windUpKeyRoot = null;
let windUpKeyMesh = null;
let movementGroup = new THREE.Group();
let cylinderSlotGroup = new THREE.Group();
let activeCylinderObj = null;

// Mechanical parts
const combTeeth = []; // { obj, vibPhase, vibAmp }
let gearMain = null;
let gearPinion = null;
let gearDrive = null;
let governorRoot = null;

// Dynamic Lights & Shaders
let cabinLight, lanternLight, chamberLight;
let snowPoints = null;
let shadersEnabled = true;
const shaderGroup = new THREE.Group();
let fresnelMat = null;
let cabinHaloMat = null;
let lanternHaloMat = null;
let stardustPoints = null;

// Spring & Playback Physics
let springTension = 0.0; // 0..1
let snowStormBoost = 0.0; // boosted by mobile shake
let isWindingBtn = false;
let isDraggingKey = false;
let lastPointerY = 0;
let ratchetAccum = 0;
let cylinderAngle = 0;
let lastAngleForPluck = 0;

// Camera Tween
let camTween = null;

// Audio & Sound Engine
const audioEl = new Audio();
audioEl.crossOrigin = 'anonymous';
audioEl.loop = true;
const soundEngine = new MusicBoxSoundEngine(audioEl);

const AUDIO_MODES = [
  { key: 'musicbox_blend', label: '🎼 音色: 八音盒' },
  { key: 'pure_comb', label: '🎼 音色: 纯音梳' },
  { key: 'original', label: '🎼 音色: 原曲' },
];
let audioModeIdx = 0;

let manifest = [];
let currentMovement = null;
const movementDataCache = new Map();
const cylinderGlbCache = new Map();
const gltfLoader = new GLTFLoader();

// DOM
const loadingOverlay = document.getElementById('loading-overlay');
const loadingText = document.getElementById('loading-text');
const tensionPctEl = document.getElementById('tension-pct');
const tensionBarEl = document.getElementById('tension-bar');
const windBtn = document.getElementById('wind-btn');
const trayEl = document.getElementById('movement-tray');
const activeTitleEl = document.getElementById('active-movement-title');
const activeStatsEl = document.getElementById('active-movement-stats');
const audioUploadEl = document.getElementById('audio-upload');
const shaderToggleBtn = document.getElementById('shader-toggle');
const audioModeBtn = document.getElementById('audio-mode-btn');

function initThree() {
  const canvas = document.getElementById('scene-canvas');
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  scene = new THREE.Scene();

  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.65;

  camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 100);
  camera.position.copy(CAMERA_PRESETS.overview.pos);

  controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.target.copy(CAMERA_PRESETS.overview.target);
  controls.minDistance = 2.0;
  controls.maxDistance = 11.0;
  controls.maxPolarAngle = Math.PI * 0.54;

  // Lighting
  const hemi = new THREE.HemisphereLight(0x88b4ff, 0x1b1410, 0.7);
  scene.add(hemi);

  const moonDir = new THREE.DirectionalLight(0xaac8ff, 1.5);
  moonDir.position.set(-4.5, 7.5, 4.0);
  moonDir.castShadow = true;
  moonDir.shadow.mapSize.set(1024, 1024);
  scene.add(moonDir);

  const rimLight = new THREE.DirectionalLight(0xffcf87, 0.9);
  rimLight.position.set(4.0, 3.0, -4.5);
  scene.add(rimLight);

  cabinLight = new THREE.PointLight(0xffa44a, 0.0, 4.5, 1.6);
  cabinLight.position.set(-0.35, 1.8, 0.25);
  scene.add(cabinLight);

  lanternLight = new THREE.PointLight(0xffb85c, 0.0, 3.5, 1.6);
  lanternLight.position.set(0.55, 1.45, 0.95);
  scene.add(lanternLight);

  chamberLight = new THREE.PointLight(0xffe0a3, 0.9, 2.5, 1.5);
  chamberLight.position.set(0.0, 0.58, 2.05);
  scene.add(chamberLight);

  // Movement assembly root
  movementGroup.position.copy(MOVEMENT_ORIGIN);
  scene.add(movementGroup);

  cylinderSlotGroup.position.copy(CYLINDER_LOCAL_OFFSET);
  movementGroup.add(cylinderSlotGroup);

  // Custom GLSL Shader FX group (toggleable for performance)
  setupShaderEffects();
  scene.add(shaderGroup);

  createSnowParticles();

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });
}

function setupShaderEffects() {
  // 1. Fresnel Iridescent Rim Shell around the snow globe glass dome
  fresnelMat = createCrystalFresnelMaterial();
  const fresnelGeo = new THREE.SphereGeometry(2.67, 48, 36);
  const fresnelMesh = new THREE.Mesh(fresnelGeo, fresnelMat);
  fresnelMesh.position.set(0, 2.25, 0);
  shaderGroup.add(fresnelMesh);

  // 2. Warm Volumetric Halos for cottage windows & courtyard lantern
  cabinHaloMat = createWarmHaloMaterial(0xffa44a, 0.72);
  const cabinHalo = new THREE.Mesh(new THREE.PlaneGeometry(1.35, 1.35), cabinHaloMat);
  cabinHalo.position.set(-0.35, 1.78, 0.35);
  shaderGroup.add(cabinHalo);

  lanternHaloMat = createWarmHaloMaterial(0xffcf78, 0.68);
  const lanternHalo = new THREE.Mesh(new THREE.PlaneGeometry(0.95, 0.95), lanternHaloMat);
  lanternHalo.position.set(0.55, 1.48, 0.95);
  shaderGroup.add(lanternHalo);

  // 3. Dreamy Bokeh Stardust GLSL Particles
  stardustPoints = createStardustParticles(150);
  shaderGroup.add(stardustPoints);
}

function toggleShaders(enabled) {
  shadersEnabled = enabled;
  shaderGroup.visible = enabled;
  renderer.setPixelRatio(enabled ? Math.min(window.devicePixelRatio, 2) : 1);
  renderer.shadowMap.enabled = enabled;
  shaderToggleBtn.classList.toggle('active', enabled);
  shaderToggleBtn.textContent = enabled ? '✨ 光效: 开' : '⚡ 光效: 关(省电)';
}

function createSnowParticles() {
  const count = 320;
  const positions = new Float32Array(count * 3);
  const speeds = new Float32Array(count);
  const globeCenterY = 2.25;
  const maxR = 2.05;

  for (let i = 0; i < count; i++) {
    const r = Math.cbrt(Math.random()) * maxR;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    positions[i * 3 + 1] = globeCenterY + r * Math.cos(phi);
    positions[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
    speeds[i] = 0.28 + Math.random() * 0.42;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.userData = { speeds, globeCenterY, maxR };

  const mat = new THREE.PointsMaterial({
    color: 0xffffff,
    size: 0.042,
    transparent: true,
    opacity: 0.85,
    depthWrite: false,
  });

  snowPoints = new THREE.Points(geo, mat);
  scene.add(snowPoints);
}

function updateSnowParticles(dt, speedMult) {
  const effectiveSpeed = speedMult + snowStormBoost;
  if (!snowPoints || effectiveSpeed <= 0.001) return;
  const posAttr = snowPoints.geometry.getAttribute('position');
  const { speeds, globeCenterY, maxR } = snowPoints.geometry.userData;
  const arr = posAttr.array;

  for (let i = 0; i < speeds.length; i++) {
    const ix = i * 3;
    arr[ix + 1] -= speeds[i] * dt * effectiveSpeed;
    if (snowStormBoost > 0.1) {
      // Swirl horizontally during shake snowstorm
      const ang = dt * snowStormBoost * 1.8;
      const x = arr[ix];
      const z = arr[ix + 2];
      arr[ix] = x * Math.cos(ang) - z * Math.sin(ang);
      arr[ix + 2] = x * Math.sin(ang) + z * Math.cos(ang);
    }
    const dx = arr[ix];
    const dy = arr[ix + 1] - globeCenterY;
    const dz = arr[ix + 2];
    if (arr[ix + 1] < 0.82 || dx * dx + dy * dy + dz * dz > maxR * maxR) {
      const r = Math.sqrt(Math.random()) * (maxR * 0.85);
      const ang = Math.random() * Math.PI * 2;
      arr[ix] = r * Math.cos(ang);
      arr[ix + 1] = globeCenterY + Math.sqrt(Math.max(0.1, maxR * maxR - r * r)) * 0.82;
      arr[ix + 2] = r * Math.sin(ang);
    }
  }
  posAttr.needsUpdate = true;
}

function tweenCamera(presetKey) {
  const p = CAMERA_PRESETS[presetKey];
  if (!p) return;
  camTween = {
    startPos: camera.position.clone(),
    startTarget: controls.target.clone(),
    endPos: p.pos.clone(),
    endTarget: p.target.clone(),
    progress: 0,
    duration: 0.75,
  };
  document.querySelectorAll('.camera-pills .pill[data-cam]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.cam === presetKey);
  });
}

function buildCustomCylinderMesh(movementData) {
  const group = new THREE.Group();

  const brassMat = new THREE.MeshStandardMaterial({
    color: 0xe0b348,
    metalness: 0.94,
    roughness: 0.22,
  });
  const pinMat = new THREE.MeshStandardMaterial({
    color: 0xf7d26a,
    metalness: 0.96,
    roughness: 0.16,
  });

  const drumGeo = new THREE.CylinderGeometry(CYLINDER_RADIUS, CYLINDER_RADIUS, CYLINDER_LENGTH, 40);
  drumGeo.rotateZ(Math.PI / 2);
  const drum = new THREE.Mesh(drumGeo, brassMat);
  group.add(drum);

  const pinGeo = new THREE.ConeGeometry(PIN_RADIUS, PIN_HEIGHT, 6);
  const pins = movementData.pins;
  const inst = new THREE.InstancedMesh(pinGeo, pinMat, pins.length);
  const dummy = new THREE.Object3D();
  const up = new THREE.Vector3(0, 1, 0);

  for (let i = 0; i < pins.length; i++) {
    const p = pins[i];
    const t = p.tooth / 29;
    const x = -0.335 + t * 0.67;
    const ny = Math.sin(p.angle_rad);
    const nz = -Math.cos(p.angle_rad);
    const normal = new THREE.Vector3(0, ny, nz).normalize();
    dummy.position.copy(normal).multiplyScalar(CYLINDER_RADIUS + PIN_HEIGHT * 0.42);
    dummy.position.x = x;
    dummy.quaternion.setFromUnitVectors(up, normal);
    dummy.updateMatrix();
    inst.setMatrixAt(i, dummy.matrix);
  }
  inst.instanceMatrix.needsUpdate = true;
  group.add(inst);
  return group;
}

async function swapMovement(movementMeta) {
  let data = movementDataCache.get(movementMeta.id);
  if (!data) {
    if (movementMeta.pins) {
      data = movementMeta;
    } else {
      const res = await fetch(movementMeta.json_url);
      data = await res.json();
    }
    movementDataCache.set(movementMeta.id, data);
  }

  document.querySelectorAll('.movement-card').forEach((card) => {
    card.classList.toggle('active', card.dataset.id === data.id);
  });
  activeTitleEl.textContent = data.title;
  activeStatsEl.textContent = `30音梳 · ${data.pin_count} 音钉 · ${data.bpm} BPM`;

  tweenCamera('mechanism');

  if (activeCylinderObj) {
    soundEngine.playCartridgeSlide(false);
    await animateSlide(cylinderSlotGroup, 0, 0.95, 260);
    cylinderSlotGroup.remove(activeCylinderObj);
    activeCylinderObj = null;
  }

  if (data.isCustom) {
    activeCylinderObj = buildCustomCylinderMesh(data);
  } else {
    let gltf = cylinderGlbCache.get(data.id);
    if (!gltf) {
      gltf = await gltfLoader.loadAsync(data.glb_url);
      cylinderGlbCache.set(data.id, gltf);
    }
    activeCylinderObj = gltf.scene.clone(true);
  }

  cylinderSlotGroup.add(activeCylinderObj);
  cylinderAngle = 0;
  lastAngleForPluck = 0;
  activeCylinderObj.rotation.x = 0;

  soundEngine.playCartridgeSlide(true);
  await animateSlide(cylinderSlotGroup, 0.95, 0, 320);

  currentMovement = data;
  audioEl.src = data.audio_url;
  audioEl.currentTime = 0;
  if (springTension > 0.01) {
    audioEl.play().catch(() => {});
  }
}

function animateSlide(group, fromOffsetZ, toOffsetZ, ms) {
  return new Promise((resolve) => {
    const start = performance.now();
    const baseZ = CYLINDER_LOCAL_OFFSET.z;
    function step(now) {
      const t = Math.min(1, (now - start) / ms);
      const ease = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      group.position.z = baseZ + fromOffsetZ + (toOffsetZ - fromOffsetZ) * ease;
      if (t < 1) requestAnimationFrame(step);
      else resolve();
    }
    requestAnimationFrame(step);
  });
}

function renderTray() {
  trayEl.innerHTML = '';
  manifest.forEach((m) => {
    const btn = document.createElement('button');
    btn.className = 'movement-card' + (currentMovement?.id === m.id ? ' active' : '');
    btn.dataset.id = m.id;
    btn.innerHTML = `
      <div class="card-title">${m.title}</div>
      <div class="card-sub">${m.pin_count} 音钉 · ${m.duration.toFixed(0)}s</div>
    `;
    btn.addEventListener('click', () => {
      soundEngine.ensureContext();
      swapMovement(m);
    });
    trayEl.appendChild(btn);
  });
}

function setupInteractions() {
  // Camera preset pills
  document.querySelectorAll('.camera-pills .pill[data-cam]').forEach((btn) => {
    btn.addEventListener('click', () => tweenCamera(btn.dataset.cam));
  });

  // Shader FX Performance Toggle
  shaderToggleBtn.addEventListener('click', () => {
    toggleShaders(!shadersEnabled);
  });

  // Audio Style Mode Toggle
  audioModeBtn.addEventListener('click', () => {
    soundEngine.ensureContext();
    audioModeIdx = (audioModeIdx + 1) % AUDIO_MODES.length;
    const modeObj = AUDIO_MODES[audioModeIdx];
    soundEngine.setMode(modeObj.key);
    audioModeBtn.textContent = modeObj.label;
  });

  // Safe-Cracking Dial & Mobile Sensor Rig
  createWindingRig({
    dialEl: document.getElementById('safe-dial'),
    knobEl: document.getElementById('safe-knob'),
    sensorBtnEl: document.getElementById('sensor-btn'),
    sensorHintEl: document.getElementById('wind-hint'),
    onWindDelta: (deltaTension, degDelta) => {
      soundEngine.ensureContext();
      springTension = Math.min(1.0, springTension + deltaTension);
      if (windUpKeyMesh) windUpKeyMesh.rotation.x += (degDelta * Math.PI) / 180;
    },
    onDetent: () => {
      soundEngine.ensureContext();
      soundEngine.playRatchetClick(springTension);
    },
    onShakeSnowstorm: () => {
      snowStormBoost = 4.5;
    },
  });

  // Quick hold-to-wind button
  const startWind = () => {
    soundEngine.ensureContext();
    isWindingBtn = true;
    windBtn.classList.add('winding');
  };
  const stopWind = () => {
    isWindingBtn = false;
    windBtn.classList.remove('winding');
  };
  windBtn.addEventListener('pointerdown', startWind);
  window.addEventListener('pointerup', stopWind);
  windBtn.addEventListener('pointerleave', stopWind);

  // Direct 3D WindUp_Key drag raycasting
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const canvas = renderer.domElement;

  canvas.addEventListener('pointerdown', (e) => {
    if (!windUpKeyRoot) return;
    pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
    pointer.y = -(e.clientY / window.innerHeight) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hits = raycaster.intersectObject(windUpKeyRoot, true);
    if (hits.length > 0) {
      soundEngine.ensureContext();
      isDraggingKey = true;
      lastPointerY = e.clientY;
      controls.enabled = false;
      canvas.style.cursor = 'ns-resize';
    }
  });

  window.addEventListener('pointermove', (e) => {
    if (!isDraggingKey) return;
    const dy = lastPointerY - e.clientY;
    lastPointerY = e.clientY;
    const delta = Math.max(0, dy * 0.0035);
    if (delta > 0) {
      springTension = Math.min(1.0, springTension + delta);
      if (windUpKeyMesh) windUpKeyMesh.rotation.x += delta * 14.0;
      ratchetAccum += delta;
      if (ratchetAccum > 0.04) {
        soundEngine.playRatchetClick(springTension);
        ratchetAccum = 0;
      }
    }
  });

  window.addEventListener('pointerup', () => {
    if (isDraggingKey) {
      isDraggingKey = false;
      controls.enabled = true;
      canvas.style.cursor = 'grab';
    }
  });

  // Custom audio upload
  audioUploadEl.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const ctx = soundEngine.ensureContext();
    loadingText.textContent = `正在分析「${file.name}」频谱并生成 30 音阶音钉…`;
    loadingOverlay.classList.remove('hidden');
    try {
      const customMov = await analyzeAudioFileToMovement(file, ctx);
      manifest.push(customMov);
      renderTray();
      await swapMovement(customMov);
    } catch (err) {
      console.error(err);
      alert('音频解析失败，请尝试标准 MP3 或 WAV 文件。');
    } finally {
      loadingOverlay.classList.add('hidden');
      audioUploadEl.value = '';
    }
  });
}

function triggerPlucksBetween(prevAng, nextAng) {
  if (!currentMovement || combTeeth.length === 0) return;
  const twoPi = Math.PI * 2;
  const a0 = ((prevAng % twoPi) + twoPi) % twoPi;
  const a1 = ((nextAng % twoPi) + twoPi) % twoPi;

  for (const pin of currentMovement.pins) {
    const pa = pin.angle_rad;
    const hit = a0 <= a1 ? pa >= a0 && pa < a1 : pa >= a0 || pa < a1;
    if (hit && combTeeth[pin.tooth]) {
      combTeeth[pin.tooth].vibAmp = Math.max(combTeeth[pin.tooth].vibAmp, 0.09 * pin.strength + 0.04);
      combTeeth[pin.tooth].vibPhase = 0;
      soundEngine.playCombToothPluck(pin.tooth, pin.strength);
    }
  }
}

async function boot() {
  initThree();
  setupInteractions();

  try {
    loadingText.textContent = '正在加载雪景水晶球与动画动物…';
    const [stageGltf, baseGltf, manifestRes] = await Promise.all([
      gltfLoader.loadAsync('models/snow_globe_stage.glb'),
      gltfLoader.loadAsync('models/movement_base.glb'),
      fetch('movements/manifest.json'),
    ]);

    const stageScene = stageGltf.scene;
    stageScene.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
        if (obj.name.includes('GlassDome') || obj.name.includes('WindowGlass')) {
          obj.castShadow = false;
          obj.material.transparent = true;
          obj.material.depthWrite = false;
        }
      }
      if (obj.name === 'WindUp_KeyRoot') {
        windUpKeyRoot = obj;
      } else if (obj.name === 'WindUp_Key') {
        windUpKeyMesh = obj;
      }
    });
    scene.add(stageScene);

    if (stageGltf.animations && stageGltf.animations.length > 0) {
      stageMixer = new THREE.AnimationMixer(stageScene);
      stageGltf.animations.forEach((clip) => {
        const action = stageMixer.clipAction(clip);
        action.play();
      });
    }

    loadingText.textContent = '正在装配 30 音阶钢制音梳与调速风轮…';
    const baseScene = baseGltf.scene;
    const toothPairs = [];
    baseScene.traverse((obj) => {
      if (obj.name.startsWith('Comb_Tooth_')) {
        const idx = parseInt(obj.name.replace('Comb_Tooth_', ''), 10);
        toothPairs.push({ idx, obj, vibPhase: 0, vibAmp: 0 });
      } else if (obj.name === 'Movement_Gear_Main') gearMain = obj;
      else if (obj.name === 'Movement_Gear_Pinion') gearPinion = obj;
      else if (obj.name === 'Movement_Gear_Drive') gearDrive = obj;
      else if (obj.name === 'Movement_Governor') governorRoot = obj;
    });
    toothPairs.sort((a, b) => a.idx - b.idx);
    combTeeth.push(...toothPairs);
    movementGroup.add(baseScene);

    manifest = await manifestRes.json();
    renderTray();
    if (manifest.length > 0) {
      await swapMovement(manifest[0]);
      tweenCamera('overview');
    }
  } catch (err) {
    console.error('Failed to load H5 music box assets:', err);
    loadingText.textContent = '资源加载失败，请检查控制台日志。';
    return;
  }

  loadingOverlay.classList.add('hidden');
  startLoop();
}

function startLoop() {
  let prevTime = performance.now();

  function animate(now) {
    requestAnimationFrame(animate);
    const dt = Math.min(0.05, (now - prevTime) / 1000);
    prevTime = now;
    const elapsed = now / 1000;

    // 1. Handle hold-button winding
    if (isWindingBtn) {
      const add = dt * 0.34;
      springTension = Math.min(1.0, springTension + add);
      if (windUpKeyMesh) windUpKeyMesh.rotation.x += dt * 5.2;
      ratchetAccum += add;
      if (ratchetAccum > 0.04) {
        soundEngine.playRatchetClick(springTension);
        ratchetAccum = 0;
      }
    }

    // 2. Spring unwinding & playback rate
    let speedRate = 0.0;
    if (springTension > 0.004) {
      if (!isWindingBtn && !isDraggingKey) {
        springTension = Math.max(0.0, springTension - dt / 35.0);
        if (windUpKeyMesh) windUpKeyMesh.rotation.x -= dt * 0.65;
      }
      speedRate = springTension < 0.18 ? 0.55 + (springTension / 0.18) * 0.45 : 1.0;

      if (audioEl.src && audioEl.paused) {
        audioEl.play().catch(() => {});
      }
      audioEl.playbackRate = speedRate;
      audioEl.volume = Math.min(1.0, 0.35 + springTension * 0.65);
    } else {
      if (!audioEl.paused) audioEl.pause();
    }

    soundEngine.updateRunningMechanicalNoise(speedRate, springTension);

    // Decay mobile shake snowstorm boost
    if (snowStormBoost > 0.001) {
      snowStormBoost *= Math.pow(0.25, dt);
    }

    // 3. Update tension UI
    const pct = Math.round(springTension * 100);
    tensionPctEl.textContent = `${pct}%`;
    tensionBarEl.style.width = `${pct}%`;

    // 4. Update Shader Uniforms (when enabled)
    if (shadersEnabled) {
      if (fresnelMat) {
        fresnelMat.uniforms.uTime.value = elapsed;
        fresnelMat.uniforms.uTension.value = springTension;
      }
      if (cabinHaloMat) {
        cabinHaloMat.uniforms.uTime.value = elapsed;
        cabinHaloMat.uniforms.uIntensity.value = speedRate > 0 ? 0.4 + 0.45 * springTension : 0.14;
      }
      if (lanternHaloMat) {
        lanternHaloMat.uniforms.uTime.value = elapsed;
        lanternHaloMat.uniforms.uIntensity.value = speedRate > 0 ? 0.35 + 0.45 * springTension : 0.12;
      }
      if (stardustPoints) {
        stardustPoints.material.uniforms.uTime.value = elapsed;
        stardustPoints.material.uniforms.uTension.value = Math.min(1.0, springTension + snowStormBoost * 0.2);
      }
    }

    // 5. Drive animals, lights, snow, and mechanical movement
    if (stageMixer) stageMixer.update(dt * speedRate);
    cabinLight.intensity = speedRate > 0 ? 1.8 * (0.4 + 0.6 * springTension) : 0.25;
    lanternLight.intensity = speedRate > 0 ? 1.3 * (0.4 + 0.6 * springTension) : 0.15;
    updateSnowParticles(dt, speedRate);

    if (speedRate > 0 && currentMovement && activeCylinderObj) {
      const omega = ((Math.PI * 2) / Math.max(5, currentMovement.duration)) * speedRate;
      const nextAngle = cylinderAngle + omega * dt;
      triggerPlucksBetween(lastAngleForPluck, nextAngle);
      cylinderAngle = nextAngle;
      lastAngleForPluck = nextAngle;
      activeCylinderObj.rotation.x = cylinderAngle;

      if (gearMain) gearMain.rotation.y += omega * dt * 1.4;
      if (gearPinion) gearPinion.rotation.y -= omega * dt * 2.6;
      if (gearDrive) gearDrive.rotation.x += omega * dt * 2.1;
      if (governorRoot) governorRoot.rotation.y += omega * dt * 22.0;
    }

    // 6. Update vibrating comb teeth
    for (const t of combTeeth) {
      if (t.vibAmp > 0.001) {
        t.vibPhase += dt * 85.0;
        t.obj.rotation.x = Math.sin(t.vibPhase) * t.vibAmp;
        t.vibAmp *= Math.pow(0.06, dt);
      } else if (t.obj.rotation.x !== 0) {
        t.obj.rotation.x = 0;
      }
    }

    // 7. Camera tween
    if (camTween) {
      camTween.progress += dt / camTween.duration;
      const t = Math.min(1, camTween.progress);
      const ease = 1 - Math.pow(1 - t, 3);
      camera.position.lerpVectors(camTween.startPos, camTween.endPos, ease);
      controls.target.lerpVectors(camTween.startTarget, camTween.endTarget, ease);
      if (t >= 1) camTween = null;
    }

    controls.update();
    renderer.render(scene, camera);
  }

  requestAnimationFrame(animate);
}

boot();
