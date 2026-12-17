/* ============================================================================
   Rinne · Winter-Window Live2D Cel-Shaded Companion Engine
   - 2-Layer True 3D Scene:
       Layer 1 (Back): Plumb-straight snowy-window ceramic room (ZERO tilt ever!)
       Layer 2 (Front): Pixel-locked flat-cel RGBA character with real-time Live2D
       GLSL shader (cursor eye-tracking, smooth expression crossfade, independent
       organic blinking, spring hair/braid physics, headpat squish, cheek poke,
       and WebAudio-reactive lip-sync!)
   - 100-expression random repertoire (click window to discover, zero button bar)
   - 1,050+ curated bilingual (Mandarin + Japanese) lines + silent grounded AI mode
   - Expressive anime-grade Mandarin / Japanese voice acting (toggleable)
   ============================================================================ */
import * as THREE from "three";
import { GLTFLoader } from "/static/vendor/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";

const S3D_UNLOCK_KEY = "gc_secret_3d_unlocked_v1";
const S3D_POS_KEY = "gc_secret_3d_pos_v1";

/* ── 10 Pixel-Locked Flat-Cel Base Faces ── */
const FACE_KEYS = [
  "calm_smirk",
  "gentle_smile",
  "wink_tease",
  "shy_avert",
  "curious_wide",
  "sleepy_daze",
  "pout_hmph",
  "laugh_bright",
  "serious_cool",
  "blink_closed",
];

// Which base faces have open pupils that should smoothly track the mouse cursor
const OPEN_EYE_WEIGHT = {
  calm_smirk:   1.0,
  gentle_smile: 0.0,
  wink_tease:   0.52, // left eye open!
  shy_avert:    0.72,
  curious_wide: 1.0,
  sleepy_daze:  0.80,
  pout_hmph:    0.92,
  laugh_bright: 0.0,
  serious_cool: 1.0,
  blink_closed: 0.0,
};

const CLOSED_EYE_FACES = new Set(["gentle_smile", "laugh_bright", "blink_closed"]);

/* ── 100 Distinct Random Expressions (10 base faces × 10 nuanced Live2D states) ── */
const _BASE_MOOD_SPEC = [
  { face: "calm_smirk",   moods: ["smirk", "tease", "cool"],        vrm: "relaxed",   blushBase: 0.06 },
  { face: "gentle_smile", moods: ["smile", "warm"],                 vrm: "happy",     blushBase: 0.14 },
  { face: "wink_tease",   moods: ["wink", "tease", "smirk"],        vrm: "happy",     blushBase: 0.16 },
  { face: "shy_avert",    moods: ["shy", "warm"],                   vrm: "relaxed",   blushBase: 0.56 },
  { face: "curious_wide", moods: ["curious", "surprised"],          vrm: "surprised", blushBase: 0.10 },
  { face: "sleepy_daze",  moods: ["sleepy", "warm"],                vrm: "relaxed",   blushBase: 0.12 },
  { face: "pout_hmph",    moods: ["pout", "tease"],                 vrm: "angry",     blushBase: 0.28 },
  { face: "laugh_bright", moods: ["laugh", "smile", "wink"],        vrm: "happy",     blushBase: 0.26 },
  { face: "serious_cool", moods: ["cool", "serious", "curious"],    vrm: "neutral",   blushBase: 0.00 },
  { face: "blink_closed", moods: ["warm", "sleepy", "smile"],       vrm: "relaxed",   blushBase: 0.10 },
];

const _MICRO_VARIANTS = [
  { tiltZ:  0.000, nodX:  0.00, turnY:  0.00, leanZ: 0.00, blushAdd: 0.00, eyeX:  0.00, eyeY:  0.00, tint: [1.00, 1.00, 1.00], breathSpd: 1.65, emote: ""  },
  { tiltZ: -0.042, nodX: -0.02, turnY:  0.04, leanZ: 0.05, blushAdd: 0.05, eyeX:  0.18, eyeY:  0.06, tint: [0.99, 1.00, 1.03], breathSpd: 1.80, emote: "✦" },
  { tiltZ:  0.044, nodX:  0.02, turnY: -0.05, leanZ: 0.04, blushAdd: 0.10, eyeX: -0.18, eyeY:  0.04, tint: [1.03, 0.99, 1.00], breathSpd: 1.72, emote: "♪" },
  { tiltZ: -0.024, nodX: -0.04, turnY: -0.03, leanZ: 0.07, blushAdd: 0.16, eyeX:  0.06, eyeY:  0.14, tint: [1.04, 0.98, 1.01], breathSpd: 1.92, emote: "♡" },
  { tiltZ:  0.028, nodX:  0.04, turnY:  0.05, leanZ: -0.02, blushAdd: 0.02, eyeX: -0.22, eyeY: -0.08, tint: [0.96, 0.99, 1.04], breathSpd: 1.48, emote: "❄" },
  { tiltZ: -0.052, nodX:  0.01, turnY:  0.06, leanZ: 0.06, blushAdd: 0.08, eyeX:  0.24, eyeY: -0.04, tint: [1.02, 1.01, 0.98], breathSpd: 1.85, emote: "?" },
  { tiltZ:  0.050, nodX: -0.03, turnY: -0.06, leanZ: 0.03, blushAdd: 0.22, eyeX: -0.14, eyeY: -0.12, tint: [1.04, 0.97, 0.99], breathSpd: 1.55, emote: "☾" },
  { tiltZ: -0.016, nodX:  0.05, turnY:  0.02, leanZ: -0.03, blushAdd: 0.04, eyeX:  0.00, eyeY: -0.14, tint: [0.97, 0.99, 1.03], breathSpd: 1.32, emote: "…" },
  { tiltZ:  0.034, nodX: -0.05, turnY:  0.03, leanZ: 0.08, blushAdd: 0.14, eyeX:  0.10, eyeY:  0.10, tint: [1.03, 1.01, 0.99], breathSpd: 2.02, emote: "☆" },
  { tiltZ: -0.036, nodX:  0.03, turnY: -0.04, leanZ: 0.02, blushAdd: 0.18, eyeX: -0.10, eyeY:  0.08, tint: [1.01, 0.98, 1.04], breathSpd: 1.60, emote: "✿" },
];

const RINNE_100_EXPRESSIONS = [];
for (let b = 0; b < _BASE_MOOD_SPEC.length; b++) {
  const spec = _BASE_MOOD_SPEC[b];
  for (let v = 0; v < _MICRO_VARIANTS.length; v++) {
    const mv = _MICRO_VARIANTS[v];
    // Contextualize emote slightly for sleepy/pout/curious so it always fits personality!
    let emote = mv.emote;
    if (spec.face === "sleepy_daze" && (v === 4 || v === 7)) emote = "zz";
    if (spec.face === "curious_wide" && (v === 1 || v === 8)) emote = "!";
    if (spec.face === "pout_hmph" && (v === 3 || v === 5)) emote = "💢";
    if (spec.face === "shy_avert" && (v === 3 || v === 6)) emote = "♡";
    if (spec.face === "serious_cool" && (v === 2 || v === 3)) emote = "";
    RINNE_100_EXPRESSIONS.push({
      idx: b * 10 + v,
      face: spec.face,
      moods: spec.moods,
      primaryMood: spec.moods[v % spec.moods.length],
      vrm: spec.vrm,
      tiltZ: mv.tiltZ,
      nodX: mv.nodX,
      turnY: mv.turnY,
      leanZ: mv.leanZ,
      blush: Math.min(1.0, spec.blushBase + mv.blushAdd),
      eyeX: mv.eyeX,
      eyeY: mv.eyeY,
      tint: mv.tint,
      breathSpd: mv.breathSpd,
      emote,
    });
  }
}

/* ── Live2D 2nd-Order Spring Damper ── */
class Spring {
  constructor(val = 0, stiffness = 95, damping = 14) {
    this.val = val;
    this.vel = 0;
    this.target = val;
    this.stiffness = stiffness;
    this.damping = damping;
  }
  impulse(v) {
    this.vel += v;
  }
  step(dt) {
    const f = (this.target - this.val) * this.stiffness - this.vel * this.damping;
    this.vel += f * dt;
    this.val += this.vel * dt;
    return this.val;
  }
}

/* ── Hit Zones (normalized stage coordinates 0..1, matching rinne_rig_meta.json) ── */
const HIT_ZONES = {
  headpat: { x0: 0.27, x1: 0.69, y0: 0.06, y1: 0.34 },
  cheek_l: { x0: 0.33, x1: 0.45, y0: 0.42, y1: 0.53 },
  cheek_r: { x0: 0.52, x1: 0.63, y0: 0.40, y1: 0.51 },
  braid:   { x0: 0.60, x1: 0.78, y0: 0.42, y1: 0.77 },
  hand:    { x0: 0.25, x1: 0.44, y0: 0.54, y1: 0.85 },
  clasp:   { x0: 0.43, x1: 0.56, y0: 0.68, y1: 0.86 },
};

/* ── State ── */
let dockEl = null;
let stageEl = null;
let speechEl = null;
let emoteEl = null;
let fxLayerEl = null;
let loadingEl = null;
let dotEl = null;
let renderer = null;
let scene = null;
let camera = null;
let rafId = 0;
let clock = null;

let activeMode = "builtin"; // "builtin" | "vrm" | "glb"
let activeModelName = "builtin";
let modelsCache = [];
let builtinRig = null;
let currentVrm = null;
let currentGlb = null;
let lookTargetObj = null;
let snowBackPoints = null;
let snowFrontPoints = null;

// Live2D continuous animation & spring rig
const pointerNdc = { x: 0, y: 0 };
const spGazeX = new Spring(0, 62, 12);
const spGazeY = new Spring(0, 62, 12);
const spEyeX = new Spring(0, 140, 18);
const spEyeY = new Spring(0, 140, 18);
const spHeadZ = new Spring(0, 58, 11);
const spHeadX = new Spring(0, 64, 12);
const spHeadY = new Spring(0, 64, 12);
const spLeanZ = new Spring(0, 55, 11);
const spHairX = new Spring(0, 38, 6.2);  // lower damping = lively anime hair & braid follow-through!
const spHairY = new Spring(0, 42, 7.0);
const spSquish = new Spring(0, 110, 13);
const spPokeX = new Spring(0, 130, 12);
const spBlush = new Spring(0.06, 26, 8.5);

let activeExpr = RINNE_100_EXPRESSIONS[0];
let prevFaceKey = "calm_smirk";
let currFaceKey = "calm_smirk";
let exprCrossfade = 1.0;
let exprIdleTimer = 0;

let blinkVal = 0;
let blinkPhase = 0;
let nextBlinkAt = 2.8;
let doubleBlinkPending = false;

// Interactive touch / petting state
let hoverZone = "";
let isPetting = false;
let petStrokeAccum = 0;
let lastPetX = 0;
let lastPetAt = 0;
let lastPetSpeakAt = 0;
let lastSparkAt = 0;
let petHighlightTimer = 0;
let pokeUv = { x: 0.5, y: 0.5 };

// Dialogue, AI Mode & Bilingual TTS
let voiceEnabled = true;
let voiceLang = "zh"; // "zh" | "ja"
let aiMode = false;
let hasAiKey = false;
let libContext = { count: 0, hours: 0, recent_games: [], platforms: [] };
let allLines = [];
let linesLoaded = false;
let usedLineIds = new Set();
let aiLineQueue = [];
let aiFetchInFlight = false;
let aiInteractionsSinceFetch = 0;
let lastAiFetchAt = 0;

let speechTimer = 0;
let emoteTimer = 0;
let currentAudio = null;
let audioCtx = null;
let audioAnalyser = null;
let audioDataArr = null;
let audioFetchCtrl = null;
let voiceEnergy = 0;
let isSpeaking = false;
const ttsBlobCache = new Map();

let isLarge = false;
let isWidgetMode = false;
let isDrawerOpen = false;
let isInitialized = false;

function _esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function _inZone(ux, uy, z) {
  return ux >= z.x0 && ux <= z.x1 && uy >= z.y0 && uy <= z.y1;
}

function detectHitZone(ux, uy) {
  if (_inZone(ux, uy, HIT_ZONES.headpat)) return "headpat";
  if (_inZone(ux, uy, HIT_ZONES.cheek_l) || _inZone(ux, uy, HIT_ZONES.cheek_r)) return "cheek";
  if (_inZone(ux, uy, HIT_ZONES.braid)) return "braid";
  if (_inZone(ux, uy, HIT_ZONES.hand)) return "hand";
  if (_inZone(ux, uy, HIT_ZONES.clasp)) return "clasp";
  return "";
}

/* ============================================================================
   1. 2-Layer Live2D Cel-Shaded Stage Builder
      - Layer 1 (bgMesh): Plumb-straight snowy-window ceramic room (rotation = 0 ALWAYS!)
      - Layer 2 (charMesh): Transparent RGBA Rinne relief mesh with GLSL Live2D shader
   ============================================================================ */
function buildTwoLayerLive2DCharacter() {
  const container = new THREE.Group();
  const loader = new THREE.TextureLoader();

  const loadTex = (url, isMask = false) => {
    const tx = loader.load(url);
    tx.colorSpace = isMask ? THREE.NoColorSpace : THREE.SRGBColorSpace;
    tx.minFilter = THREE.LinearMipmapLinearFilter;
    tx.magFilter = THREE.LinearFilter;
    tx.anisotropy = 4;
    return tx;
  };

  // Layer 1: Stationary plumb-straight background wall & snowy window
  const bgTex = loadTex("/static/mascots/rinne_bg_window.webp?v=3");
  const bgGeo = new THREE.PlaneGeometry(3.04, 3.04, 1, 1);
  const bgMat = new THREE.MeshBasicMaterial({ map: bgTex, depthWrite: false });
  const bgMesh = new THREE.Mesh(bgGeo, bgMat);
  bgMesh.position.set(0, 0, -0.44);
  bgMesh.rotation.set(0, 0, 0); // LOCKED UPRIGHT FOREVER — ZERO CROOKED WALLS!
  container.add(bgMesh);

  // Layer 2: Pixel-locked 10 RGBA faces + Live2D interaction mask
  const textures = {};
  for (const k of FACE_KEYS) {
    textures[k] = loadTex(`/static/mascots/rinne_face_${k}.webp?v=3`);
  }
  const maskTex = loadTex("/static/mascots/rinne_live2d_mask.png?v=3", true);

  // Sculpted 3D relief mesh for foreground character ONLY
  const charGeo = new THREE.PlaneGeometry(2.38, 2.38, 44, 44);
  const pos = charGeo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const dHead = Math.hypot((x + 0.03) * 1.15, (y - 0.16) * 1.04);
    const headBump = Math.exp(-dHead * dHead * 2.2) * 0.22;
    const dTorso = Math.hypot((x + 0.01) * 0.85, (y + 0.62) * 1.15);
    const torsoBump = Math.exp(-dTorso * dTorso * 1.5) * 0.14;
    pos.setZ(i, headBump + torsoBump);
  }
  charGeo.computeVertexNormals();

  const uniforms = {
    uTexPrev:       { value: textures.calm_smirk },
    uTexCurr:       { value: textures.calm_smirk },
    uTexBlink:      { value: textures.blink_closed },
    uMask:          { value: maskTex },
    uExprMix:       { value: 1.0 },
    uBlink:         { value: 0.0 },
    uEyeOffset:     { value: new THREE.Vector2(0, 0) },
    uEyeTrackW:     { value: 1.0 },
    uHairSway:      { value: new THREE.Vector2(0, 0) },
    uBlush:         { value: 0.06 },
    uTalk:          { value: 0.0 },
    uBreath:        { value: 0.0 },
    uSquish:        { value: 0.0 },
    uPokeUv:        { value: new THREE.Vector2(0.5, 0.5) },
    uPokeForce:     { value: 0.0 },
    uHeadPivotRot:  { value: new THREE.Vector3(0, 0, 0) },
    uLight:         { value: new THREE.Vector2(0, 0) },
    uTint:          { value: new THREE.Vector3(1, 1, 1) },
  };

  const charMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec2  uPokeUv;
      uniform float uPokeForce;
      uniform vec3  uHeadPivotRot;
      varying vec2 vUv;
      varying float vDepth;

      void main() {
        vUv = uv;
        vec3 p = position;

        // Torso-anchored Live2D neck articulation: head turns & tilts MORE than lower shoulders/cape!
        float headWeight = smoothstep(0.32, 0.68, uv.y);
        vec2 pivot = vec2(0.0, -0.18);
        vec2 rel = p.xy - pivot;

        // Smooth head roll around neck pivot (ONLY foreground character — background wall stays 100% plumb!)
        float rz = uHeadPivotRot.z * headWeight;
        float cz = cos(rz);
        float sz = sin(rz);
        vec2 rotXY = vec2(rel.x * cz - rel.y * sz, rel.x * sz + rel.y * cz);
        p.xy = pivot + rotXY;

        // Subtle head yaw/pitch perspective parallax relative to shoulders
        p.x += uHeadPivotRot.y * 0.14 * headWeight * (0.4 + p.z * 2.2);
        p.y += uHeadPivotRot.x * 0.11 * headWeight;
        p.z += uHeadPivotRot.y * rel.x * 0.22 * headWeight;

        // Organic chest breathing (gentle rise & subtle shoulder expansion)
        float chestW = smoothstep(0.05, 0.50, uv.y) * (1.0 - smoothstep(0.65, 0.96, uv.y));
        p.y += uBreath * 0.015 * smoothstep(0.04, 0.85, uv.y);
        p.x *= 1.0 + uBreath * 0.006 * chestW;

        // Headpat elastic crown squish (soft squash & stretch when stroked!)
        if (abs(uSquish) > 0.0005) {
          float topW = smoothstep(0.34, 0.92, uv.y);
          p.y -= uSquish * 0.055 * topW;
          p.x *= 1.0 + uSquish * 0.022 * topW;
        }

        // Cheek poke gentle localized elastic nudge
        if (abs(uPokeForce) > 0.0005) {
          float dPoke = length(uv - uPokeUv);
          float pokeW = exp(-dPoke * dPoke * 34.0);
          p.x += uPokeForce * 0.055 * pokeW;
          p.z -= abs(uPokeForce) * 0.03 * pokeW;
        }

        vDepth = p.z;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D uTexPrev;
      uniform sampler2D uTexCurr;
      uniform sampler2D uTexBlink;
      uniform sampler2D uMask;
      uniform float uExprMix;
      uniform float uBlink;
      uniform vec2  uEyeOffset;
      uniform float uEyeTrackW;
      uniform vec2  uHairSway;
      uniform float uBlush;
      uniform float uTalk;
      uniform vec2  uLight;
      uniform vec3  uTint;

      varying vec2 vUv;
      varying float vDepth;

      vec4 sampleFace(sampler2D tex, vec2 uv) {
        return texture2D(tex, clamp(uv, vec2(0.001), vec2(0.999)));
      }

      void main() {
        vec4 m = texture2D(uMask, vUv);
        float irisM  = m.r; // Open-eye iris zone
        float hairM  = m.g; // Silver bangs & side-braid sway zone
        float blushM = m.b; // Rosy cheeks zone
        float mouthM = m.a; // Lips talking zone

        // 1. Live2D secondary spring hair & side-braid sway
        vec2 uv = vUv;
        uv.x -= uHairSway.x * 0.011 * hairM;
        uv.y -= uHairSway.y * 0.007 * hairM;

        // 2. Live2D smooth mouse-pointer eye tracking (shifts iris smoothly inside sclera!)
        if (irisM > 0.02 && uEyeTrackW > 0.01) {
          vec2 eyeUv = uv - uEyeOffset * irisM * uEyeTrackW;
          // Only pull pixels inside the eye opening (preserve dark upper lash line cleanly!)
          uv = mix(uv, eyeUv, smoothstep(0.05, 0.55, irisM));
        }

        // 3. Subtle audio-reactive lip-sync motion while speaking
        if (mouthM > 0.03 && uTalk > 0.01) {
          float mouthDy = (vUv.y - 0.488) * uTalk * 0.22 * mouthM;
          uv.y -= mouthDy;
        }

        // 4. Smooth continuous expression crossfade (zero harsh snapping!)
        vec4 cPrev = sampleFace(uTexPrev, uv);
        vec4 cCurr = sampleFace(uTexCurr, uv);
        float mixK = smoothstep(0.0, 1.0, clamp(uExprMix, 0.0, 1.0));
        vec4 col = mix(cPrev, cCurr, mixK);

        // 5. Independent natural eyelid blinking layer (using exact aligned blink_closed!)
        if (uBlink > 0.005) {
          vec4 cBlink = sampleFace(uTexBlink, vUv);
          col.rgb = mix(col.rgb, cBlink.rgb, clamp(uBlink, 0.0, 1.0));
        }

        // Preserve exact crisp master silhouette alpha
        float alpha = texture2D(uTexCurr, clamp(vUv - vec2(uHairSway.x * 0.008 * hairM, 0.0), vec2(0.001), vec2(0.999))).a;
        if (alpha < 0.02) discard;

        // 6. Soft dynamic rosy anime blush bloom (headpat / cheek poke / shy)
        if (uBlush > 0.02 && blushM > 0.01) {
          float bAmt = clamp(blushM * uBlush * 0.42, 0.0, 0.44);
          col.rgb = mix(col.rgb, vec3(0.99, 0.62, 0.69), bAmt);
        }

        // 7. Gentle snowy-window daylight sheen & mood ambient tint
        float rim = smoothstep(0.02, 0.22, vDepth);
        float glint = clamp((vUv.x - 0.48) * uLight.x * 0.07 + (vUv.y - 0.5) * uLight.y * 0.05, -0.025, 0.045);
        col.rgb = col.rgb * mix(vec3(1.0), uTint, 0.45) + vec3(0.94, 0.97, 1.0) * glint * rim;

        gl_FragColor = vec4(col.rgb, alpha);
      }
    `,
  });

  const charMesh = new THREE.Mesh(charGeo, charMat);
  charMesh.position.set(0, -0.02, 0.04);
  container.add(charMesh);

  return {
    root: container,
    bgMesh,
    charMesh,
    uniforms,
    textures,
    curTint: new THREE.Vector3(1, 1, 1),
    curEyeTrackW: 1.0,
  };
}

/* ============================================================================
   2. Three.js Stage Setup, Layered 3D Snow & Custom VRM / GLB Loader
   ============================================================================ */
function createSnowField(count, zMin, zMax, size, opacity) {
  const sPos = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    sPos[i * 3 + 0] = (Math.random() - 0.5) * 2.8;
    sPos[i * 3 + 1] = (Math.random() - 0.5) * 2.6;
    sPos[i * 3 + 2] = zMin + Math.random() * (zMax - zMin);
  }
  const sGeo = new THREE.BufferGeometry();
  sGeo.setAttribute("position", new THREE.BufferAttribute(sPos, 3));
  const sMat = new THREE.PointsMaterial({ color: 0xffffff, size, transparent: true, opacity, depthWrite: false });
  return new THREE.Points(sGeo, sMat);
}

function initThreeStage() {
  if (isInitialized || !stageEl) return;
  isInitialized = true;

  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;
  stageEl.appendChild(renderer.domElement);

  scene = new THREE.Scene();

  const w = Math.max(240, stageEl.clientWidth || 336);
  const h = Math.max(240, stageEl.clientHeight || 336);
  camera = new THREE.PerspectiveCamera(31, w / h, 0.1, 40);
  camera.position.set(0, 0.0, 3.92);
  camera.lookAt(0, 0.0, 0);
  renderer.setSize(w, h, false);

  const hemi = new THREE.HemisphereLight(0xf4f8ff, 0x7c86a8, 1.35);
  scene.add(hemi);
  const keyLight = new THREE.DirectionalLight(0xfff7f2, 1.2);
  keyLight.position.set(2.2, 3.0, 2.8);
  scene.add(keyLight);
  const rimLight = new THREE.DirectionalLight(0xbfd8ff, 0.65);
  rimLight.position.set(-2.5, 1.6, -2.0);
  scene.add(rimLight);

  lookTargetObj = new THREE.Object3D();
  lookTargetObj.position.set(0, 0.25, 2.2);
  scene.add(lookTargetObj);

  // Snowflakes ONLY in the snowy window band / airy 3D depth (subtle & dreamy!)
  snowBackPoints = createSnowField(26, -0.26, -0.08, 0.024, 0.55);
  snowFrontPoints = createSnowField(12, 0.26, 0.52, 0.020, 0.34);
  scene.add(snowBackPoints);
  scene.add(snowFrontPoints);

  clock = new THREE.Clock();
  loadBuiltinCharacter();
  startLoop();
}

function clearActiveModels() {
  if (builtinRig && builtinRig.root) {
    scene.remove(builtinRig.root);
    builtinRig = null;
  }
  if (currentVrm) {
    scene.remove(currentVrm.scene);
    try { VRMUtils.deepDispose(currentVrm.scene); } catch { }
    currentVrm = null;
  }
  if (currentGlb) {
    scene.remove(currentGlb);
    currentGlb = null;
  }
}

function loadBuiltinCharacter() {
  clearActiveModels();
  activeMode = "builtin";
  activeModelName = "builtin";
  builtinRig = buildTwoLayerLive2DCharacter();
  scene.add(builtinRig.root);
  camera.position.set(0, 0.0, 3.92);
  camera.lookAt(0, 0.0, 0);
  updateHeaderTitle("凛音");
}

function setLoading(show, text = "正在加载...") {
  if (!loadingEl) return;
  loadingEl.textContent = text;
  loadingEl.classList.toggle("show", Boolean(show));
}

async function loadLocalCustomModel(filename, url) {
  if (!scene) initThreeStage();
  setLoading(true, `正在加载 ${filename}...`);
  try {
    const loader = new GLTFLoader();
    const isVrm = /\.vrm$/i.test(filename);
    if (isVrm) loader.register((parser) => new VRMLoaderPlugin(parser));
    const gltf = await new Promise((resolve, reject) => loader.load(url, resolve, undefined, reject));
    clearActiveModels();
    activeModelName = filename;

    if (isVrm && gltf.userData && gltf.userData.vrm) {
      const vrm = gltf.userData.vrm;
      try { VRMUtils.removeUnnecessaryVertices(gltf.scene); } catch { }
      try { VRMUtils.removeUnnecessaryJoints(gltf.scene); } catch { }
      try { VRMUtils.rotateVRM0(vrm); } catch { }
      vrm.scene.traverse((obj) => { obj.frustumCulled = false; });
      scene.add(vrm.scene);
      currentVrm = vrm;
      activeMode = "vrm";

      const hum = vrm.humanoid;
      if (hum) {
        const lArm = hum.getNormalizedBoneNode("leftUpperArm");
        const rArm = hum.getNormalizedBoneNode("rightUpperArm");
        if (lArm) lArm.rotation.z = -1.18;
        if (rArm) rArm.rotation.z = 1.18;
        const headNode = hum.getNormalizedBoneNode("head");
        vrm.scene.updateMatrixWorld(true);
        if (headNode) {
          const hp = new THREE.Vector3();
          headNode.getWorldPosition(hp);
          camera.position.set(0, hp.y - 0.04, 1.38);
          camera.lookAt(0, hp.y - 0.09, 0);
          lookTargetObj.position.set(0, hp.y, 1.6);
        }
      }
      if (vrm.lookAt) vrm.lookAt.target = lookTargetObj;
      updateHeaderTitle(filename.replace(/\.(vrm|glb)$/i, ""));
      triggerDialogue({ zh: "新形象已经换好了，移鼠看看我的眼神吧。", ja: "着替え終わったよ。カーソルを動かしてみて。", mood: "smile" });
    } else {
      const root = gltf.scene;
      const box = new THREE.Box3().setFromObject(root);
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const scale = 1.35 / Math.max(0.01, size.x, size.y, size.z);
      root.scale.setScalar(scale);
      root.position.sub(center.multiplyScalar(scale));
      scene.add(root);
      currentGlb = root;
      activeMode = "glb";
      camera.position.set(0, 0.14, 2.2);
      camera.lookAt(0, 0.04, 0);
      updateHeaderTitle(filename.replace(/\.(vrm|glb)$/i, ""));
      triggerDialogue({ zh: "换上新外观啦，随时可以点击互动。", ja: "新しい姿になったよ、いつでも話しかけてね。", mood: "smile" });
    }
  } catch (e) {
    loadBuiltinCharacter();
    if (typeof window.toast === "function") window.toast("加载模型失败：" + (e.message || e), true);
  } finally {
    setLoading(false);
  }
}

/* ============================================================================
   3. Live2D Continuous Physics & Animation Loop
   ============================================================================ */
function stepSnowField(pts, dt, t, speed) {
  if (!pts) return;
  pts.visible = !isWidgetMode;
  if (!pts.visible) return;
  const arr = pts.geometry.attributes.position.array;
  for (let i = 0; i < arr.length; i += 3) {
    arr[i + 1] -= dt * speed;
    arr[i + 0] += Math.sin(t * 0.75 + i) * dt * 0.025;
    if (arr[i + 1] < -1.35) arr[i + 1] = 1.35;
  }
  pts.geometry.attributes.position.needsUpdate = true;
}

function updateAudioAmplitude() {
  if (!isSpeaking || !audioAnalyser || !audioDataArr) {
    voiceEnergy += (0 - voiceEnergy) * 0.22;
    return;
  }
  audioAnalyser.getByteTimeDomainData(audioDataArr);
  let sum = 0;
  for (let i = 0; i < audioDataArr.length; i++) {
    const v = (audioDataArr[i] - 128) / 128;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / audioDataArr.length);
  const target = Math.min(1.0, rms * 5.2);
  voiceEnergy += (target - voiceEnergy) * 0.38;
}

function startLoop() {
  if (rafId) cancelAnimationFrame(rafId);
  const tick = () => {
    rafId = requestAnimationFrame(tick);
    if (!dockEl || !dockEl.classList.contains("open") || !renderer || !scene || !camera) return;

    const dt = Math.min(0.05, clock.getDelta());
    const t = clock.elapsedTime;

    updateAudioAmplitude();

    // Advance smooth expression crossfade (240ms Live2D morph!)
    if (exprCrossfade < 1.0) {
      exprCrossfade = Math.min(1.0, exprCrossfade + dt * 4.4);
    }

    // Petting highlight decays smoothly when hand leaves head
    if (petHighlightTimer > 0) {
      petHighlightTimer = Math.max(0, petHighlightTimer - dt);
      if (petHighlightTimer <= 0 && isPetting) {
        isPetting = false;
        if (stageEl) stageEl.classList.remove("petting");
      }
    }

    // Idle return gently toward signature calm_smirk after 16s of silence
    if (exprIdleTimer > 0 && !isPetting && !isSpeaking) {
      exprIdleTimer -= dt;
      if (exprIdleTimer <= 0 && activeExpr.idx !== 0) {
        applyExpressionObj(RINNE_100_EXPRESSIONS[0], false);
      }
    }

    // Organic irregular blinking + occasional natural double-blink
    if (t >= nextBlinkAt && blinkPhase === 0) {
      blinkPhase = 0.001;
    }
    if (blinkPhase > 0) {
      blinkPhase += dt * 7.8;
      if (blinkPhase < 1.0) blinkVal = blinkPhase;
      else if (blinkPhase < 2.0) blinkVal = 2.0 - blinkPhase;
      else {
        blinkVal = 0;
        blinkPhase = 0;
        if (doubleBlinkPending) {
          doubleBlinkPending = false;
          nextBlinkAt = t + 0.14;
        } else {
          doubleBlinkPending = Math.random() < 0.18;
          nextBlinkAt = t + 2.4 + Math.random() * 3.2;
        }
      }
    }

    // Update 2nd-order Live2D spring targets!
    spGazeX.target = pointerNdc.x;
    spGazeY.target = pointerNdc.y;
    const gx = spGazeX.step(dt);
    const gy = spGazeY.step(dt);

    // Eyes track mouse pointer swiftly + subtle expression bias
    spEyeX.target = Math.max(-1, Math.min(1, pointerNdc.x * 0.92 + activeExpr.eyeX));
    spEyeY.target = Math.max(-1, Math.min(1, pointerNdc.y * 0.85 + activeExpr.eyeY));
    const ex = spEyeX.step(dt);
    const ey = spEyeY.step(dt);

    // Head turns & tilts smoothly toward cursor + expression pose + speaking nod
    const speakNod = isSpeaking ? Math.sin(t * 7.2) * voiceEnergy * 0.035 : 0;
    const speakTilt = isSpeaking ? Math.sin(t * 3.1) * voiceEnergy * 0.018 : 0;
    const idleSwayZ = Math.sin(t * 0.85) * 0.010;
    const petLeanZ = isPetting ? Math.sin(t * 6.5) * 0.032 : 0;

    spHeadY.target = gx * 0.20 + activeExpr.turnY + Math.sin(t * 0.55) * 0.016;
    spHeadX.target = -gy * 0.12 + activeExpr.nodX + speakNod + (isPetting ? 0.055 : 0);
    spHeadZ.target = activeExpr.tiltZ + idleSwayZ + speakTilt + petLeanZ + gx * 0.025;
    spLeanZ.target = activeExpr.leanZ + (isPetting ? 0.07 : 0);

    const hy = spHeadY.step(dt);
    const hx = spHeadX.step(dt);
    const hz = spHeadZ.step(dt);
    const lz = spLeanZ.step(dt);

    // Hair & side-braid spring physics: dragged smoothly by head velocity + gentle winter breeze!
    spHairX.target = -spHeadY.vel * 0.32 - spHeadZ.vel * 1.15 + Math.sin(t * 1.35) * 0.14;
    spHairY.target = -spHeadX.vel * 0.25 + Math.cos(t * 1.65) * 0.08;
    const hairX = spHairX.step(dt);
    const hairY = spHairY.step(dt);

    spSquish.target = isPetting ? 0.58 + Math.sin(t * 8.5) * 0.14 : 0.0;
    const squish = spSquish.step(dt);

    spPokeX.target = 0.0;
    const pokeX = spPokeX.step(dt);

    spBlush.target = Math.min(1.0, activeExpr.blush + (isPetting ? 0.45 : 0) + (hoverZone === "cheek" ? 0.16 : 0));
    const blush = spBlush.step(dt);

    // Snowfall layers
    stepSnowField(snowBackPoints, dt, t, 0.12);
    stepSnowField(snowFrontPoints, dt, t, 0.17);

    if (activeMode === "builtin" && builtinRig) {
      const bSpd = activeExpr.breathSpd || 1.65;
      // Organic breath curve (gentle pause at exhale)
      const breath = Math.sin(t * bSpd) * 0.8 + Math.sin(t * bSpd * 0.5) * 0.2;

      // Layer 1 (Background): ALWAYS 100.00% STRAIGHT & UPRIGHT (rotation === 0 ALWAYS!)
      builtinRig.bgMesh.visible = !isWidgetMode;
      builtinRig.bgMesh.rotation.set(0, 0, 0);
      builtinRig.bgMesh.position.x = -gx * 0.048;
      builtinRig.bgMesh.position.y = -gy * 0.032;

      // Layer 2 (Foreground Character): Alive, fluid Live2D motion!
      builtinRig.charMesh.position.x = gx * 0.038;
      builtinRig.charMesh.position.y = -0.02 + breath * 0.011;
      builtinRig.charMesh.position.z = 0.04 + lz;
      // Subtle 3D relief parallax rotation (torso stays grounded; head articulates in shader!)
      builtinRig.charMesh.rotation.y = hy * 0.55;
      builtinRig.charMesh.rotation.x = hx * 0.42;
      builtinRig.charMesh.rotation.z = hz * 0.22; // major head roll happens cleanly around neck pivot in vertex shader!

      const u = builtinRig.uniforms;
      u.uTexPrev.value = builtinRig.textures[prevFaceKey] || builtinRig.textures.calm_smirk;
      u.uTexCurr.value = builtinRig.textures[currFaceKey] || builtinRig.textures.calm_smirk;
      u.uExprMix.value = exprCrossfade;

      // Blink ONLY when current face has open eyes (never fight closed-eye smiles!)
      const allowBlink = !CLOSED_EYE_FACES.has(currFaceKey) && !isPetting;
      u.uBlink.value = allowBlink ? blinkVal : 0.0;

      // Smooth Live2D eye-tracking UV shift (left/right/up/down clamped gently inside sclera!)
      const targetEyeW = isPetting ? 0.0 : (OPEN_EYE_WEIGHT[currFaceKey] ?? 0.8);
      builtinRig.curEyeTrackW += (targetEyeW - builtinRig.curEyeTrackW) * Math.min(1, dt * 10);
      u.uEyeTrackW.value = builtinRig.curEyeTrackW;
      u.uEyeOffset.value.set(ex * 0.0135, ey * 0.0082);

      u.uHairSway.value.set(hairX, hairY);
      u.uBlush.value = blush;
      u.uTalk.value = voiceEnergy;
      u.uBreath.value = breath;
      u.uSquish.value = squish;
      u.uPokeUv.value.set(pokeUv.x, 1.0 - pokeUv.y);
      u.uPokeForce.value = pokeX;
      u.uHeadPivotRot.value.set(hx, hy, hz);
      u.uLight.value.set(gx, gy);

      const tArr = activeExpr.tint || [1, 1, 1];
      builtinRig.curTint.x += (tArr[0] - builtinRig.curTint.x) * Math.min(1, dt * 6);
      builtinRig.curTint.y += (tArr[1] - builtinRig.curTint.y) * Math.min(1, dt * 6);
      builtinRig.curTint.z += (tArr[2] - builtinRig.curTint.z) * Math.min(1, dt * 6);
      u.uTint.value.copy(builtinRig.curTint);
    } else if (activeMode === "vrm" && currentVrm) {
      const hum = currentVrm.humanoid;
      if (lookTargetObj) {
        const baseY = camera.position.y + 0.04;
        lookTargetObj.position.set(gx * 0.95, baseY + gy * 0.55, 1.6);
      }
      if (hum) {
        const head = hum.getNormalizedBoneNode("head");
        const spine = hum.getNormalizedBoneNode("spine");
        if (head) {
          head.rotation.y = hy * 1.2;
          head.rotation.x = hx * 1.1;
          head.rotation.z = hz * 1.1;
        }
        if (spine) spine.rotation.x = Math.sin(t * 1.7) * 0.016;
      }
      const em = currentVrm.expressionManager;
      if (em) {
        em.setValue("blink", isPetting ? 0.95 : blinkVal);
        try { em.setValue("aa", Math.min(0.85, voiceEnergy * 0.95)); } catch { }
        for (const k of ["happy", "relaxed", "surprised", "angry"]) {
          try { em.setValue(k, k === activeExpr.vrm ? (exprIdleTimer > 0 ? 0.72 : 0.25) : 0); } catch { }
        }
      }
      currentVrm.update(dt);
    } else if (activeMode === "glb" && currentGlb) {
      currentGlb.rotation.y = hy * 1.4 + Math.sin(t * 0.7) * 0.05;
      currentGlb.rotation.x = hx * 0.9;
      currentGlb.position.y = Math.sin(t * 1.7) * 0.022;
    }

    renderer.render(scene, camera);
  };
  rafId = requestAnimationFrame(tick);
}

/* ============================================================================
   4. 100-Expression Selector, 1,050+ Dialogue Engine, Silent AI Mode & Voice
   ============================================================================ */
function applyExpressionObj(expr, showEmote = true) {
  if (!expr) return;
  if (expr.face !== currFaceKey) {
    prevFaceKey = currFaceKey;
    currFaceKey = expr.face;
    exprCrossfade = 0.0;
  }
  activeExpr = expr;
  exprIdleTimer = 16.0;

  // Lively Live2D spring micro-impulse on expression transition
  spHeadZ.impulse((expr.tiltZ - spHeadZ.val) * 5.2);
  spHairX.impulse((Math.random() - 0.5) * 0.7);
  spSquish.impulse(0.24);

  if (showEmote && emoteEl) {
    clearTimeout(emoteTimer);
    if (expr.emote) {
      emoteEl.textContent = expr.emote;
      emoteEl.classList.add("show");
      emoteTimer = setTimeout(() => emoteEl && emoteEl.classList.remove("show"), 2400);
    } else {
      emoteEl.classList.remove("show");
    }
  }
}

function pickExpressionForMood(mood) {
  const m = String(mood || "").toLowerCase();
  let pool = RINNE_100_EXPRESSIONS.filter((e) => e.moods.includes(m) && e.idx !== activeExpr.idx);
  if (!pool.length) {
    pool = RINNE_100_EXPRESSIONS.filter((e) => e.idx !== activeExpr.idx);
  }
  return pool[Math.floor(Math.random() * pool.length)] || RINNE_100_EXPRESSIONS[0];
}

function formatDynamicTemplate(text) {
  let out = String(text || "");
  if (!out.includes("{")) return out;
  const recent = (libContext && libContext.recent_games) || [];
  const gObj = recent.length ? recent[Math.floor(Math.random() * recent.length)] : null;
  const gameName = (gObj && gObj.name) || "心爱的游戏";
  const plats = (libContext && libContext.platforms) || [];
  const plat = (gObj && gObj.platform) || (plats.length ? plats[Math.floor(Math.random() * plats.length)] : "PC");
  const count = (libContext && libContext.count) || 1;
  const hours = (libContext && libContext.hours) || 1;
  return out
    .replaceAll("{game}", gameName)
    .replaceAll("{platform}", plat)
    .replaceAll("{count}", String(count))
    .replaceAll("{hours}", String(hours));
}

function pickNextLine(preferredCat = "") {
  // If AI Mode is ON and this is a general click (not specific touch reaction), blend ephemeral grounded lines (~30%)
  if (!preferredCat && aiMode && aiLineQueue.length > 0 && Math.random() < 0.34) {
    const aiItem = aiLineQueue.shift();
    if (aiItem && aiItem.zh) return aiItem;
  }

  let pool = allLines;
  if (preferredCat) {
    const catPool = allLines.filter((x) => x.cat === preferredCat);
    if (catPool.length) pool = catPool;
  } else {
    // General click: draw from all non-touch categories (or all lines)
    const genPool = allLines.filter((x) => !String(x.cat || "").startsWith("touch_"));
    if (genPool.length) pool = genPool;
  }

  if (!pool.length) {
    return {
      id: "fallback",
      zh: "窗外的雪落得真安静，今天想聊点什么？",
      ja: "外の雪、すごく静かだね。今日は何の話をしようか？",
      mood: "smile",
    };
  }

  let fresh = pool.filter((x) => !usedLineIds.has(x.id));
  if (!fresh.length) {
    // Reset only this pool's IDs so we cycle cleanly without short-term repeats
    pool.forEach((x) => usedLineIds.delete(x.id));
    fresh = pool;
  }
  const chosen = fresh[Math.floor(Math.random() * fresh.length)];
  usedLineIds.add(chosen.id);
  return {
    ...chosen,
    zh: formatDynamicTemplate(chosen.zh),
    ja: formatDynamicTemplate(chosen.ja),
  };
}

function stopCurrentVoice() {
  if (audioFetchCtrl) {
    try { audioFetchCtrl.abort(); } catch { }
    audioFetchCtrl = null;
  }
  if (currentAudio) {
    try {
      currentAudio.pause();
      currentAudio.currentTime = 0;
    } catch { }
  }
  isSpeaking = false;
  voiceEnergy = 0;
  if (dotEl) dotEl.classList.remove("speaking");
}

function ensureAudioElementAndAnalyser() {
  if (!currentAudio) {
    currentAudio = new Audio();
    currentAudio.preload = "auto";
    currentAudio.addEventListener("ended", () => {
      isSpeaking = false;
      if (dotEl) dotEl.classList.remove("speaking");
    });
    currentAudio.addEventListener("error", () => {
      isSpeaking = false;
      if (dotEl) dotEl.classList.remove("speaking");
    });
  }
  if (!audioCtx) {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        audioCtx = new AC();
        const src = audioCtx.createMediaElementSource(currentAudio);
        audioAnalyser = audioCtx.createAnalyser();
        audioAnalyser.fftSize = 256;
        audioDataArr = new Uint8Array(audioAnalyser.frequencyBinCount);
        src.connect(audioAnalyser);
        audioAnalyser.connect(audioCtx.destination);
      }
    } catch { }
  }
  if (audioCtx && audioCtx.state === "suspended") {
    audioCtx.resume().catch(() => { });
  }
}

async function speakLineVoice(lineObj) {
  stopCurrentVoice();
  if (!voiceEnabled || !lineObj) return;
  const lang = voiceLang === "ja" ? "ja" : "zh";
  const text = (lang === "ja" ? lineObj.ja : lineObj.zh) || lineObj.zh || "";
  const mood = lineObj.mood || "smile";
  if (!text.trim()) return;

  const cacheKey = `${lang}|${mood}|${text}`;
  const ctrl = new AbortController();
  audioFetchCtrl = ctrl;

  try {
    let blobUrl = ttsBlobCache.get(cacheKey);
    if (!blobUrl) {
      const resp = await fetch("/api/rinne/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, lang, mood }),
        signal: ctrl.signal,
      });
      if (ctrl.signal.aborted || resp.status !== 200) return;
      const blob = await resp.blob();
      if (ctrl.signal.aborted || !blob || blob.size < 400) return;
      blobUrl = URL.createObjectURL(blob);
      // Trim memory cache cleanly
      if (ttsBlobCache.size >= 60) {
        const firstKey = ttsBlobCache.keys().next().value;
        const oldUrl = ttsBlobCache.get(firstKey);
        ttsBlobCache.delete(firstKey);
        try { URL.revokeObjectURL(oldUrl); } catch { }
      }
      ttsBlobCache.set(cacheKey, blobUrl);
    }

    if (ctrl.signal.aborted || !dockEl || !dockEl.classList.contains("open")) return;
    ensureAudioElementAndAnalyser();
    currentAudio.src = blobUrl;
    isSpeaking = true;
    if (dotEl) dotEl.classList.add("speaking");
    await currentAudio.play().catch(() => {
      isSpeaking = false;
      if (dotEl) dotEl.classList.remove("speaking");
    });
  } catch {
    // Silent fallback when aborted or offline
  }
}

function showSubtitle(lineObj) {
  if (!speechEl || !lineObj) return;
  if (voiceLang === "ja" && lineObj.ja && lineObj.ja !== lineObj.zh) {
    speechEl.innerHTML = `${_esc(lineObj.ja)}<span class="s3d-speech-sub">${_esc(lineObj.zh)}</span>`;
  } else {
    speechEl.textContent = lineObj.zh || lineObj.ja || "";
  }
  speechEl.classList.add("show");
  clearTimeout(speechTimer);
  const holdMs = Math.max(4600, Math.min(9200, (lineObj.zh || "").length * 145 + 2400));
  speechTimer = setTimeout(() => {
    if (speechEl && !isSpeaking) speechEl.classList.remove("show");
    else if (speechEl) {
      // Wait gently until voice finishes
      speechTimer = setTimeout(() => speechEl && speechEl.classList.remove("show"), 2600);
    }
  }, holdMs);
}

function triggerDialogue(lineObj, exprOverride = null) {
  const expr = exprOverride || pickExpressionForMood(lineObj.mood);
  applyExpressionObj(expr, true);
  showSubtitle(lineObj);
  speakLineVoice(lineObj);

  // Low-frequency silent AI background prefetch (never blocks, never surfaces errors!)
  if (aiMode) {
    aiInteractionsSinceFetch++;
    const elapsed = Date.now() - lastAiFetchAt;
    if ((aiLineQueue.length <= 2 && aiInteractionsSinceFetch >= 6) || elapsed > 10 * 60 * 1000) {
      prefetchSilentAiLines();
    }
  }
}

/* ── Silent Low-Frequency Grounded AI Prefetch ── */
function prefetchSilentAiLines() {
  if (!aiMode || aiFetchInFlight) return;
  aiFetchInFlight = true;
  aiInteractionsSinceFetch = 0;
  lastAiFetchAt = Date.now();
  fetch("/api/rinne/ai-lines", { method: "POST" })
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data && Array.isArray(data.lines) && data.lines.length) {
        for (const item of data.lines) {
          if (item && item.zh) aiLineQueue.push(item);
        }
        if (aiLineQueue.length > 18) aiLineQueue = aiLineQueue.slice(-18);
      }
    })
    .catch(() => { /* 100% silent by design */ })
    .finally(() => { aiFetchInFlight = false; });
}

/* ── Load State & 1,050+ Corpus from Backend ── */
async function ensurePersonaDataLoaded() {
  try {
    const st = await fetch("/api/rinne/state").then((r) => r.json());
    if (st && st.ok) {
      voiceEnabled = Boolean(st.voice_enabled);
      voiceLang = st.voice_lang === "ja" ? "ja" : "zh";
      aiMode = Boolean(st.ai_mode);
      hasAiKey = Boolean(st.has_ai_key);
      if (st.context) libContext = st.context;
      syncTopBarControls();
    }
  } catch { }

  if (!linesLoaded) {
    try {
      const res = await fetch("/api/rinne/lines").then((r) => r.json());
      if (res && Array.isArray(res.lines) && res.lines.length) {
        allLines = res.lines;
        linesLoaded = true;
      }
    } catch { }
  }

  // Kick off one quiet background prefetch if AI mode is enabled
  if (aiMode && aiLineQueue.length === 0) {
    setTimeout(() => prefetchSilentAiLines(), 3200);
  }
}

async function persistRinneSetting(patch) {
  try {
    await fetch("/api/rinne/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
  } catch { }
}

/* ============================================================================
   5. Interactive Touch FX (Sparks, Headpat Stroking, Cheek Poke, Braid Tug)
   ============================================================================ */
function spawnTouchSpark(xPx, yPx, symbol = "✦", isHeart = false) {
  if (!fxLayerEl) return;
  const el = document.createElement("span");
  el.className = "s3d-spark" + (isHeart ? " heart" : "");
  el.textContent = symbol;
  el.style.left = `${xPx + (Math.random() - 0.5) * 22}px`;
  el.style.top = `${yPx + (Math.random() - 0.5) * 14}px`;
  fxLayerEl.appendChild(el);
  setTimeout(() => el.remove(), 980);
}

function handleStagePointerMove(e) {
  if (!stageEl) return;
  const r = stageEl.getBoundingClientRect();
  const ux = (e.clientX - r.left) / Math.max(1, r.width);
  const uy = (e.clientY - r.top) / Math.max(1, r.height);
  const zone = detectHitZone(ux, uy);
  hoverZone = zone;
  stageEl.classList.toggle("zone-headpat", zone === "headpat");

  const now = performance.now();

  // Continuous Live2D Headpat Stroking (works naturally just by gently rubbing cursor over her hair!)
  if (zone === "headpat") {
    if (lastPetAt && now - lastPetAt < 380) {
      const dx = e.clientX - lastPetX;
      const dist = Math.abs(dx);
      if (dist > 1.8 && dist < 70) {
        petStrokeAccum += dist;
        isPetting = true;
        petHighlightTimer = 0.65;
        stageEl.classList.add("petting");

        // Follow stroke direction organically with head tilt & hair sway!
        spHeadZ.impulse(dx * 0.0045);
        spHairX.impulse(-dx * 0.025);

        // Morph gently to happy closed-eyes smile while being petted
        if (currFaceKey !== "gentle_smile" && currFaceKey !== "shy_avert" && currFaceKey !== "laugh_bright") {
          prevFaceKey = currFaceKey;
          currFaceKey = "gentle_smile";
          exprCrossfade = 0.0;
        }

        if (now - lastSparkAt > 210) {
          lastSparkAt = now;
          const isH = Math.random() < 0.65;
          spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, isH ? "♡" : "✦", isH);
        }

        if (petStrokeAccum > 145 && now - lastPetSpeakAt > 4600) {
          petStrokeAccum = 0;
          lastPetSpeakAt = now;
          const line = pickNextLine("touch_headpat");
          triggerDialogue(line);
        }
      }
    }
    lastPetX = e.clientX;
    lastPetAt = now;
  } else if (zone === "braid") {
    // Gently swishing cursor past her side braid sends a spring ripple through the braid!
    if (e.movementX && Math.abs(e.movementX) > 2) {
      spHairX.impulse(Math.max(-1.2, Math.min(1.2, -e.movementX * 0.04)));
    }
  }
}

function handleStageClick(e) {
  if (!stageEl) return;
  const r = stageEl.getBoundingClientRect();
  const ux = (e.clientX - r.left) / Math.max(1, r.width);
  const uy = (e.clientY - r.top) / Math.max(1, r.height);
  const px = e.clientX - r.left;
  const py = e.clientY - r.top;
  const zone = detectHitZone(ux, uy);

  if (zone === "headpat") {
    isPetting = true;
    petHighlightTimer = 0.85;
    spSquish.impulse(1.8);
    spHairX.impulse((Math.random() - 0.5) * 1.1);
    spawnTouchSpark(px, py, "♡", true);
    spawnTouchSpark(px + 12, py - 8, "✦", false);
    const line = pickNextLine("touch_headpat");
    triggerDialogue(line);
    return;
  }

  if (zone === "cheek") {
    pokeUv = { x: ux, y: uy };
    const dir = ux < 0.48 ? 1 : -1;
    spPokeX.impulse(dir * 5.2);
    spHeadZ.impulse(-dir * 0.38);
    spHairX.impulse(dir * 0.9);
    spawnTouchSpark(px, py, "✿", true);
    const line = pickNextLine("touch_cheek");
    triggerDialogue(line);
    return;
  }

  if (zone === "braid") {
    spHairX.impulse(2.4);
    spHairY.impulse(1.1);
    spHeadZ.impulse(0.26);
    spawnTouchSpark(px, py, "♪", false);
    const line = pickNextLine("touch_braid");
    triggerDialogue(line);
    return;
  }

  if (zone === "hand" || zone === "clasp") {
    spSquish.impulse(0.6);
    spawnTouchSpark(px, py, zone === "clasp" ? "☾" : "✦", false);
    const line = pickNextLine("touch_hand");
    triggerDialogue(line);
    return;
  }

  // Click anywhere else: fresh expression from the 100-expression repertoire + fresh line from 1,050+ corpus!
  spawnTouchSpark(px, py, "✦", false);
  const line = pickNextLine("");
  triggerDialogue(line);
}

/* ============================================================================
   6. Minimalist Immersive UI Shell, Controls & Quiet Settings Drawer
   ============================================================================ */
function updateHeaderTitle(name) {
  const tEl = document.getElementById("s3dTitle");
  if (tEl) tEl.textContent = name;
}

function syncTopBarControls() {
  const btnVoice = document.getElementById("s3dBtnVoice");
  const btnLang = document.getElementById("s3dBtnLang");
  const swAi = document.getElementById("s3dSwitchAi");
  const aiHint = document.getElementById("s3dAiHint");

  if (btnVoice) {
    btnVoice.textContent = voiceEnabled ? "🔊" : "🔇";
    btnVoice.classList.toggle("active", voiceEnabled);
    btnVoice.classList.toggle("muted", !voiceEnabled);
    btnVoice.title = voiceEnabled ? "关闭语音" : "开启语音";
  }
  if (btnLang) {
    btnLang.textContent = voiceLang === "ja" ? "日" : "中";
    btnLang.classList.toggle("active", voiceLang === "ja");
    btnLang.title = voiceLang === "ja" ? "当前日语配音 · 点击切换普通话" : "当前普通话配音 · 点击切换日语";
  }
  if (swAi) {
    swAi.classList.toggle("on", aiMode);
    swAi.setAttribute("aria-checked", aiMode ? "true" : "false");
  }
  if (aiHint) {
    aiHint.textContent = aiMode
      ? (hasAiKey ? "已开启 · 偶发结合现实动态与游戏库生成临时台词" : "已开启 · 在设置页配置 API Key 后自动生效")
      : "开启后偶发结合现实热点、电影动画与游戏库生成临时台词";
  }
}

async function refreshModelsList(autoLoadActive = false) {
  try {
    const res = await fetch("/api/mascot/models").then((r) => r.json());
    modelsCache = (res && res.models) || [];
    const active = (res && res.active_model) || "builtin";
    renderModelsDrawer(active);
    if (autoLoadActive) {
      if (active !== "builtin") {
        const hit = modelsCache.find((m) => m.filename === active);
        if (hit) {
          await loadLocalCustomModel(hit.filename, hit.url);
          return;
        }
      }
      if (activeMode !== "builtin") loadBuiltinCharacter();
    }
  } catch { }
}

function renderModelsDrawer(activeVal) {
  const box = document.getElementById("s3dModelsList");
  if (!box) return;
  const rows = [
    `
      <div class="s3d-model-item ${activeVal === "builtin" ? "active" : ""}">
        <span class="s3d-model-name">❄️ 凛音 · 雪窗</span>
        <button type="button" class="s3d-ico s3d-sel-btn" data-m="builtin">${activeVal === "builtin" ? "使用中" : "切换"}</button>
      </div>
    `,
    ...modelsCache.map((m) => `
      <div class="s3d-model-item ${activeVal === m.filename ? "active" : ""}">
        <span class="s3d-model-name" title="${_esc(m.filename)}">🎭 ${_esc(m.filename)} (${m.size_mb} MB)</span>
        <button type="button" class="s3d-ico s3d-sel-btn" data-m="${_esc(m.filename)}">${activeVal === m.filename ? "使用中" : "切换"}</button>
        <button type="button" class="s3d-ico s3d-del-btn" data-m="${_esc(m.filename)}" title="移除">🗑</button>
      </div>
    `),
  ];
  box.innerHTML = rows.join("");

  box.querySelectorAll(".s3d-sel-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const m = btn.dataset.m || "builtin";
      try {
        await fetch("/api/mascot/models/select", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model: m }),
        });
        if (m === "builtin") {
          loadBuiltinCharacter();
          triggerDialogue({ zh: "欢迎回到雪窗边。", ja: "雪窓へおかえりなさい。", mood: "smile" });
        } else {
          const hit = modelsCache.find((x) => x.filename === m);
          if (hit) await loadLocalCustomModel(hit.filename, hit.url);
        }
        renderModelsDrawer(m);
      } catch (e) {
        if (typeof window.toast === "function") window.toast("切换失败：" + e.message, true);
      }
    });
  });

  box.querySelectorAll(".s3d-del-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const m = btn.dataset.m || "";
      if (!m) return;
      try {
        await fetch(`/api/mascot/models/${encodeURIComponent(m)}`, { method: "DELETE" });
        if (activeModelName === m) loadBuiltinCharacter();
        await refreshModelsList(false);
      } catch (e) {
        if (typeof window.toast === "function") window.toast("移除失败：" + e.message, true);
      }
    });
  });
}

async function uploadLocalModel(file) {
  if (!file) return;
  setLoading(true, `正在导入 ${file.name}...`);
  try {
    const fd = new FormData();
    fd.append("file", file);
    const resp = await fetch("/api/mascot/models/upload", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `导入失败 (${resp.status})`);
    await refreshModelsList(false);
    await loadLocalCustomModel(data.filename, data.url);
  } catch (e) {
    setLoading(false);
    if (typeof window.toast === "function") window.toast("导入失败：" + e.message, true);
  }
}

function resizeRenderer() {
  if (!renderer || !camera || !stageEl) return;
  const w = Math.max(220, stageEl.clientWidth || 336);
  const h = Math.max(220, stageEl.clientHeight || 336);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h, false);
}

function ensureDockDom() {
  if (dockEl) return;
  dockEl = document.createElement("aside");
  dockEl.id = "gcSecret3DDock";
  dockEl.className = "s3d-dock";
  dockEl.setAttribute("aria-label", "凛音");
  dockEl.innerHTML = `
    <div class="s3d-head" id="s3dDragHead" title="按住顶部拖动位置">
      <div class="s3d-title-wrap">
        <span class="s3d-dot" id="s3dDot"></span>
        <span class="s3d-title" id="s3dTitle">凛音</span>
      </div>
      <div class="s3d-head-ops">
        <button type="button" class="s3d-ico active" id="s3dBtnVoice" title="关闭语音">🔊</button>
        <button type="button" class="s3d-ico" id="s3dBtnLang" title="切换配音语言（普通话 / 日语）">中</button>
        <button type="button" class="s3d-ico" id="s3dBtnSize" title="切换窗口尺寸">⤢</button>
        <button type="button" class="s3d-ico" id="s3dBtnWidget" title="无框透明挂件模式">🪟</button>
        <button type="button" class="s3d-ico" id="s3dBtnSettings" title="对话灵感与外观设置">⚙</button>
        <button type="button" class="s3d-ico" id="s3dBtnClose" title="收起">✕</button>
      </div>
    </div>
    <div class="s3d-stage" id="s3dStage">
      <div class="s3d-emote" id="s3dEmote"></div>
      <div class="s3d-fx-layer" id="s3dFxLayer"></div>
      <div class="s3d-speech" id="s3dSpeech"></div>
      <div class="s3d-loading" id="s3dLoading">正在加载...</div>
    </div>
    <div class="s3d-drawer" id="s3dDrawer">
      <div class="s3d-set-row">
        <div class="s3d-set-label">
          <span class="s3d-set-title">✨ AI 灵感模式</span>
          <span class="s3d-set-desc" id="s3dAiHint">开启后偶发结合现实热点、电影动画与游戏库生成临时台词</span>
        </div>
        <button type="button" class="s3d-switch" id="s3dSwitchAi" role="switch" aria-checked="false" title="开启 / 关闭 AI 灵感模式"></button>
      </div>
      <div class="s3d-divider"></div>
      <div class="s3d-set-row">
        <span class="s3d-set-title">外观与形象</span>
        <button type="button" class="s3d-ico active" id="s3dUploadBtn">+ 导入 .vrm / .glb</button>
      </div>
      <input type="file" id="s3dFileInput" accept=".vrm,.glb" style="display:none" />
      <div id="s3dModelsList" style="display:flex;flex-direction:column;gap:5px;max-height:110px;overflow-y:auto"></div>
    </div>
  `;
  document.body.appendChild(dockEl);

  stageEl = document.getElementById("s3dStage");
  speechEl = document.getElementById("s3dSpeech");
  emoteEl = document.getElementById("s3dEmote");
  fxLayerEl = document.getElementById("s3dFxLayer");
  loadingEl = document.getElementById("s3dLoading");
  dotEl = document.getElementById("s3dDot");

  // Restore saved floating position cleanly within viewport
  try {
    const p = JSON.parse(localStorage.getItem(S3D_POS_KEY) || "null");
    if (p && typeof p.left === "number" && typeof p.top === "number") {
      dockEl.style.right = "auto";
      dockEl.style.bottom = "auto";
      dockEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 344, p.left))}px`;
      dockEl.style.top = `${Math.max(12, Math.min(window.innerHeight - 200, p.top))}px`;
    }
  } catch { }

  // Drag handle
  const head = document.getElementById("s3dDragHead");
  let dragging = false, dx = 0, dy = 0;
  head.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button")) return;
    dragging = true;
    const r = dockEl.getBoundingClientRect();
    dx = e.clientX - r.left;
    dy = e.clientY - r.top;
    head.setPointerCapture(e.pointerId);
  });
  head.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const nx = Math.max(8, Math.min(window.innerWidth - dockEl.offsetWidth - 8, e.clientX - dx));
    const ny = Math.max(8, Math.min(window.innerHeight - 80, e.clientY - dy));
    dockEl.style.right = "auto";
    dockEl.style.bottom = "auto";
    dockEl.style.left = `${nx}px`;
    dockEl.style.top = `${ny}px`;
  });
  head.addEventListener("pointerup", () => {
    if (!dragging) return;
    dragging = false;
    const r = dockEl.getBoundingClientRect();
    try { localStorage.setItem(S3D_POS_KEY, JSON.stringify({ left: Math.round(r.left), top: Math.round(r.top) })); } catch { }
  });

  // Global smooth mouse gaze tracking across the entire browser window!
  window.addEventListener("pointermove", (e) => {
    if (!dockEl || !dockEl.classList.contains("open") || !stageEl) return;
    const r = stageEl.getBoundingClientRect();
    const cx = r.left + r.width * 0.48;
    const cy = r.top + r.height * 0.40;
    pointerNdc.x = Math.max(-1, Math.min(1, (e.clientX - cx) / Math.max(200, window.innerWidth * 0.30)));
    pointerNdc.y = Math.max(-1, Math.min(1, -(e.clientY - cy) / Math.max(180, window.innerHeight * 0.30)));
  });

  // Stage interactive petting, cheek poke, braid sway & 100-expression discovery
  stageEl.addEventListener("pointermove", handleStagePointerMove);
  stageEl.addEventListener("pointerleave", () => {
    hoverZone = "";
    petStrokeAccum = 0;
    stageEl.classList.remove("zone-headpat", "petting");
  });
  stageEl.addEventListener("click", handleStageClick);

  // Voice toggle
  document.getElementById("s3dBtnVoice").addEventListener("click", () => {
    voiceEnabled = !voiceEnabled;
    if (!voiceEnabled) stopCurrentVoice();
    syncTopBarControls();
    persistRinneSetting({ voice_enabled: voiceEnabled });
  });

  // Language switch (Mandarin / Japanese)
  document.getElementById("s3dBtnLang").addEventListener("click", () => {
    voiceLang = voiceLang === "ja" ? "zh" : "ja";
    syncTopBarControls();
    persistRinneSetting({ voice_lang: voiceLang });
    const greet = voiceLang === "ja"
      ? { zh: "好呀，接下来就用日语陪你聊吧。", ja: "うん、ここからは日本語でお話ししようね。", mood: "wink" }
      : { zh: "切回普通话啦，听起来顺耳吗？", ja: "中国語に戻したよ、こっちのほうが馴染むかな？", mood: "smile" };
    triggerDialogue(greet);
  });

  // Size toggle
  document.getElementById("s3dBtnSize").addEventListener("click", (e) => {
    isLarge = !isLarge;
    dockEl.classList.toggle("large", isLarge);
    e.currentTarget.classList.toggle("active", isLarge);
    setTimeout(resizeRenderer, 230);
  });

  // Transparent cutout widget toggle
  document.getElementById("s3dBtnWidget").addEventListener("click", (e) => {
    isWidgetMode = !isWidgetMode;
    dockEl.classList.toggle("widget-mode", isWidgetMode);
    e.currentTarget.classList.toggle("active", isWidgetMode);
  });

  // Quiet settings drawer toggle
  document.getElementById("s3dBtnSettings").addEventListener("click", (e) => {
    isDrawerOpen = !isDrawerOpen;
    document.getElementById("s3dDrawer").classList.toggle("open", isDrawerOpen);
    dockEl.classList.toggle("drawer-open", isDrawerOpen);
    e.currentTarget.classList.toggle("active", isDrawerOpen);
    if (isDrawerOpen) refreshModelsList(false);
  });

  // AI Mode switch
  document.getElementById("s3dSwitchAi").addEventListener("click", () => {
    aiMode = !aiMode;
    syncTopBarControls();
    persistRinneSetting({ ai_mode: aiMode });
    if (aiMode) {
      prefetchSilentAiLines();
    } else {
      aiLineQueue = [];
    }
  });

  // Close
  document.getElementById("s3dBtnClose").addEventListener("click", () => {
    stopCurrentVoice();
    dockEl.classList.remove("open");
  });

  // Custom local .vrm/.glb import
  const fileInp = document.getElementById("s3dFileInput");
  document.getElementById("s3dUploadBtn").addEventListener("click", () => {
    fileInp.value = "";
    fileInp.click();
  });
  fileInp.addEventListener("change", () => {
    const f = fileInp.files && fileInp.files[0];
    if (f) uploadLocalModel(f);
  });

  window.addEventListener("resize", () => {
    if (dockEl && dockEl.classList.contains("open")) resizeRenderer();
  });

  syncTopBarControls();
}

function revealHiddenEntry() {
  try { localStorage.setItem(S3D_UNLOCK_KEY, "1"); } catch { }
  const btn = document.getElementById("btnMascotSecret3D");
  if (btn) btn.style.display = "inline-flex";
}

window.openSecret3DCompanion = async (greeting = "") => {
  revealHiddenEntry();
  ensureDockDom();
  const wasOpen = dockEl.classList.contains("open");
  dockEl.classList.add("open");
  if (!isInitialized) {
    initThreeStage();
    await Promise.all([refreshModelsList(true), ensurePersonaDataLoaded()]);
  } else {
    resizeRenderer();
    ensurePersonaDataLoaded();
  }
  if (!wasOpen) {
    const line = greeting
      ? { zh: greeting, ja: greeting, mood: "smile" }
      : pickNextLine("");
    triggerDialogue(line);
  }
};

window.closeSecret3DCompanion = () => {
  stopCurrentVoice();
  if (dockEl) dockEl.classList.remove("open");
};

window.toggleSecret3DCompanion = () => {
  if (dockEl && dockEl.classList.contains("open")) window.closeSecret3DCompanion();
  else window.openSecret3DCompanion();
};

// Expose quiet inspection helper for runtime sanity checks
window.__rinneDebug = () => ({
  expressionCount: RINNE_100_EXPRESSIONS.length,
  lineCount: allLines.length,
  activeFace: currFaceKey,
  activeExprIdx: activeExpr.idx,
  voiceEnabled,
  voiceLang,
  aiMode,
  bgRotZ: builtinRig ? builtinRig.bgMesh.rotation.z : null,
  triggerExpr: (idx) => {
    const e = RINNE_100_EXPRESSIONS[idx % RINNE_100_EXPRESSIONS.length];
    applyExpressionObj(e, true);
    return { idx: e.idx, face: e.face, tiltZ: e.tiltZ, bgRotZ: builtinRig ? builtinRig.bgMesh.rotation.z : 0 };
  },
  simulateHeadpat: () => {
    isPetting = true;
    petHighlightTimer = 2.0;
    spSquish.impulse(1.8);
    const line = pickNextLine("touch_headpat");
    triggerDialogue(line);
    return line;
  },
});

document.addEventListener("DOMContentLoaded", () => {
  if (localStorage.getItem(S3D_UNLOCK_KEY) === "1" || localStorage.getItem("gc_secret_arcade_unlocked_v1") === "1") {
    const btn = document.getElementById("btnMascotSecret3D");
    if (btn) btn.style.display = "inline-flex";
  }
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.shiftKey && (e.code === "Digit3" || e.key === "3" || e.key === "#")) {
      e.preventDefault();
      window.toggleSecret3DCompanion();
    }
  });
});
