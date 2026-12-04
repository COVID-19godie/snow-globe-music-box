import * as THREE from 'three';

/**
 * 1. Crystal Snow Globe Fresnel Iridescent Rim Shader
 * Adds a subtle winter-aurora / crystal edge refraction shimmer around the dome.
 */
export function createCrystalFresnelMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uTension: { value: 0 },
      uColorCool: { value: new THREE.Color(0x88ccff) },
      uColorWarm: { value: new THREE.Color(0xffd28a) },
    },
    vertexShader: /* glsl */ `
      varying vec3 vNormalW;
      varying vec3 vViewDirW;
      varying vec3 vLocalPos;
      void main() {
        vLocalPos = position;
        vec4 worldPos = modelMatrix * vec4(position, 1.0);
        vNormalW = normalize(mat3(modelMatrix) * normal);
        vViewDirW = normalize(cameraPosition - worldPos.xyz);
        gl_Position = projectionMatrix * viewMatrix * worldPos;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uTension;
      uniform vec3 uColorCool;
      uniform vec3 uColorWarm;
      varying vec3 vNormalW;
      varying vec3 vViewDirW;
      varying vec3 vLocalPos;

      void main() {
        float ndotv = clamp(abs(dot(normalize(vNormalW), normalize(vViewDirW))), 0.0, 1.0);
        float fresnel = pow(1.0 - ndotv, 3.2);
        float wave = 0.5 + 0.5 * sin(vLocalPos.y * 2.5 - uTime * 1.4 + vLocalPos.x * 1.8);
        vec3 col = mix(uColorCool, uColorWarm, wave * (0.25 + 0.55 * uTension));
        float alpha = fresnel * (0.34 + 0.24 * uTension);
        gl_FragColor = vec4(col, alpha);
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.FrontSide,
  });
}

/**
 * 2. Warm Volumetric Halo Billboard Shader (for cottage window & lantern)
 */
export function createWarmHaloMaterial(colorHex = 0xffb35c, baseIntensity = 0.75) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uIntensity: { value: baseIntensity },
      uColor: { value: new THREE.Color(colorHex) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        // Camera-facing billboard in view space
        vec4 mvCenter = modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0);
        vec3 scale = vec3(
          length(modelMatrix[0].xyz),
          length(modelMatrix[1].xyz),
          length(modelMatrix[2].xyz)
        );
        mvCenter.xy += position.xy * scale.xy;
        gl_Position = projectionMatrix * mvCenter;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uIntensity;
      uniform vec3 uColor;
      varying vec2 vUv;

      void main() {
        float d = length(vUv - 0.5) * 2.0;
        float glow = exp(-d * d * 3.4) * smoothstep(1.0, 0.25, d);
        float pulse = 0.92 + 0.08 * sin(uTime * 3.2);
        float alpha = glow * uIntensity * pulse;
        gl_FragColor = vec4(uColor, alpha);
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
}

/**
 * 3. Dreamy Bokeh Stardust GLSL Particle System
 */
export function createStardustParticles(count = 160) {
  const positions = new Float32Array(count * 3);
  const phases = new Float32Array(count);
  const sizes = new Float32Array(count);

  const globeCenterY = 2.25;
  const maxR = 2.0;

  for (let i = 0; i < count; i++) {
    const r = Math.cbrt(Math.random()) * maxR;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    positions[i * 3 + 1] = globeCenterY + r * Math.cos(phi);
    positions[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
    phases[i] = Math.random() * Math.PI * 2;
    sizes[i] = 16.0 + Math.random() * 24.0;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.setAttribute('aPhase', new THREE.BufferAttribute(phases, 1));
  geo.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1));

  const mat = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uTension: { value: 0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio, 2) },
    },
    vertexShader: /* glsl */ `
      attribute float aPhase;
      attribute float aSize;
      uniform float uTime;
      uniform float uTension;
      uniform float uPixelRatio;
      varying float vAlpha;

      void main() {
        vec3 pos = position;
        pos.y += sin(uTime * 0.9 + aPhase) * 0.08;
        pos.x += cos(uTime * 0.7 + aPhase * 1.3) * 0.06;

        vec4 mvPosition = modelViewMatrix * vec4(pos, 1.0);
        gl_Position = projectionMatrix * mvPosition;
        gl_PointSize = aSize * uPixelRatio * (1.0 / max(0.8, -mvPosition.z));

        float twinkle = 0.35 + 0.65 * (0.5 + 0.5 * sin(uTime * 2.6 + aPhase * 3.0));
        vAlpha = twinkle * (0.25 + 0.75 * uTension);
      }
    `,
    fragmentShader: /* glsl */ `
      varying float vAlpha;
      void main() {
        float d = length(gl_PointCoord - 0.5) * 2.0;
        if (d > 1.0) discard;
        float core = exp(-d * d * 4.5);
        vec3 col = mix(vec3(0.75, 0.9, 1.0), vec3(1.0, 0.86, 0.55), core);
        gl_FragColor = vec4(col, core * vAlpha);
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });

  return new THREE.Points(geo, mat);
}
