/* ============================================================================
   Rinne · Winter-Window Live2D Cel-Shaded Companion Engine
   - Multi-Layer Scheme-A Live2D Stage (plumb-straight snowy window + articulated bangs/braid + 6-frame mouth atlas)
   - 100-expression repertoire & 10 tactile interaction zones
   - Bilingual static & personalized dynamic voice pack (local locked-timbre Qwen3-TTS + silent fallback)
   - Page-refresh open/size/widget persistence & Settings enable/disable sync
   - Cinema-grade multi-act Winter-Window Awakening sequence + Hidden UR Achievement
   ============================================================================ */
import * as THREE from "three";
import { GLTFLoader } from "/static/vendor/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";

const S3D_OPEN_KEY = "gc_secret_3d_open_v1";
const S3D_LARGE_KEY = "gc_secret_3d_large_v1";
const S3D_WIDGET_KEY = "gc_secret_3d_widget_v1";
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

const OPEN_EYE_WEIGHT = {
  calm_smirk:   1.0,
  gentle_smile: 0.0,
  wink_tease:   0.52,
  shy_avert:    0.72,
  curious_wide: 1.0,
  sleepy_daze:  0.80,
  pout_hmph:    0.92,
  laugh_bright: 0.0,
  serious_cool: 1.0,
  blink_closed: 0.0,
};

const CLOSED_EYE_FACES = new Set(["gentle_smile", "laugh_bright", "blink_closed"]);

/* Per-face base mouth openness mode for real-time formant lip-sync:
   0.0 = closed mouth (full procedural cel-shaded anime open mouth)
   0.45 = tiny parted mouth (seamless erase + full procedural anime open mouth)
   1.0 = already wide-open laugh/grin (dynamic vertical aperture sync with syllables) */
const FACE_MOUTH_MODE = {
  calm_smirk:   0.0,
  gentle_smile: 0.0,
  wink_tease:   1.0,
  shy_avert:    0.0,
  curious_wide: 0.45,
  sleepy_daze:  0.45,
  pout_hmph:    0.0,
  laugh_bright: 1.0,
  serious_cool: 0.0,
  blink_closed: 0.0,
};

/* ── 100 Distinct Random Expressions (10 base faces × 10 nuanced Live2D states) ── */
const _BASE_MOOD_SPEC = [
  { face: "calm_smirk",   moods: ["smirk", "tease", "cool"],     vrm: "relaxed",   blushBase: 0.06 },
  { face: "gentle_smile", moods: ["smile", "warm"],              vrm: "happy",     blushBase: 0.14 },
  { face: "wink_tease",   moods: ["wink", "tease", "smirk"],     vrm: "happy",     blushBase: 0.16 },
  { face: "shy_avert",    moods: ["shy", "warm"],                vrm: "relaxed",   blushBase: 0.56 },
  { face: "curious_wide", moods: ["curious", "surprised"],       vrm: "surprised", blushBase: 0.10 },
  { face: "sleepy_daze",  moods: ["sleepy", "warm"],             vrm: "relaxed",   blushBase: 0.12 },
  { face: "pout_hmph",    moods: ["pout", "tease"],              vrm: "angry",     blushBase: 0.28 },
  { face: "laugh_bright", moods: ["laugh", "smile", "wink"],     vrm: "happy",     blushBase: 0.26 },
  { face: "serious_cool", moods: ["cool", "serious", "curious"], vrm: "neutral",   blushBase: 0.00 },
  { face: "blink_closed", moods: ["warm", "sleepy", "smile"],    vrm: "relaxed",   blushBase: 0.10 },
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

class Spring {
  constructor(val = 0, stiffness = 95, damping = 14) {
    this.val = val;
    this.vel = 0;
    this.target = val;
    this.stiffness = stiffness;
    this.damping = damping;
  }
  impulse(v) { this.vel += v; }
  step(dt) {
    const f = (this.target - this.val) * this.stiffness - this.vel * this.damping;
    this.vel += f * dt;
    this.val += this.vel * dt;
    return this.val;
  }
}

/* 10 Full-Body Tactile Zones (measured in top-down portrait UV 0..1) */
const HIT_ZONES = {
  clasp:    { x0: 0.43, x1: 0.52, y0: 0.73, y1: 0.81 },
  ear:      { x0: 0.64, x1: 0.70, y0: 0.35, y1: 0.45 },
  mouth:    { x0: 0.44, x1: 0.53, y0: 0.49, y1: 0.55 },
  eyes:     { x0: 0.33, x1: 0.61, y0: 0.34, y1: 0.43 },
  cheek_l:  { x0: 0.34, x1: 0.44, y0: 0.43, y1: 0.53 },
  cheek_r:  { x0: 0.53, x1: 0.62, y0: 0.42, y1: 0.52 },
  braid:    { x0: 0.60, x1: 0.73, y0: 0.45, y1: 0.75 },
  hand:     { x0: 0.27, x1: 0.44, y0: 0.54, y1: 0.82 },
  bangs_t:  { x0: 0.30, x1: 0.63, y0: 0.23, y1: 0.34 },
  bangs_l:  { x0: 0.23, x1: 0.34, y0: 0.24, y1: 0.58 },
  bangs_r:  { x0: 0.70, x1: 0.79, y0: 0.25, y1: 0.59 },
  headpat:  { x0: 0.29, x1: 0.68, y0: 0.06, y1: 0.24 },
  cloak_l:  { x0: 0.12, x1: 0.28, y0: 0.66, y1: 0.98 },
  cloak_r:  { x0: 0.52, x1: 0.92, y0: 0.63, y1: 0.98 },
  collar:   { x0: 0.41, x1: 0.58, y0: 0.57, y1: 0.73 },
};

/* Curated pre-baked static line IDs matching each fine tactile body zone (0ms locked voice!) */
const ZONE_LINE_IDS = {
  bangs: new Set([1, 5, 9, 17, 19, 63, 66, 67, 69]),
  ear:   new Set([23, 45, 53, 54, 57, 892]),
  braid: new Set([61, 62, 64, 65, 68, 70, 896]),
  eyes:  new Set([838, 842, 844, 847, 857, 863, 879, 903]),
  mouth: new Set([49, 58, 840, 854, 861, 886, 889, 905]),
  hand:  new Set([74, 75, 76, 77, 80, 83]),
  clasp: new Set([71, 72, 78, 79, 85, 901]),
  cloak: new Set([73, 81, 82, 84, 684, 887]),
};

/* ── Runtime State ── */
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

let activeMode = "builtin";
let activeModelName = "builtin";
let modelsCache = [];
let builtinRig = null;
let currentVrm = null;
let currentGlb = null;
let lookTargetObj = null;
let snowBackPoints = null;
let snowFrontPoints = null;

const pointerNdc = { x: 0, y: 0 };
const spGazeX = new Spring(0, 62, 12);
const spGazeY = new Spring(0, 62, 12);
const spEyeX = new Spring(0, 140, 18);
const spEyeY = new Spring(0, 140, 18);
const spHeadZ = new Spring(0, 58, 11);
const spHeadX = new Spring(0, 64, 12);
const spHeadY = new Spring(0, 64, 12);
const spLeanZ = new Spring(0, 55, 11);
const spHairX = new Spring(0, 38, 6.2);
const spHairY = new Spring(0, 42, 7.0);
const spBangsLift = new Spring(0, 52, 7.4);
const spBangsSwing = new Spring(0, 46, 6.6);
const spBangsPart = new Spring(0, 48, 7.2);
const spBraidSwingX = new Spring(0, 32, 4.2);
const spBraidLiftY = new Spring(0, 48, 6.4);
const spCloakRipple = new Spring(0, 62, 12.5);
const spClaspGlow = new Spring(0, 36, 7.5);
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

let hoverZone = "";
let stagePointerDown = false;
let stageDragTotal = 0;
let suppressNextStageClick = false;
let isPetting = false;
let petStrokeAccum = 0;
let lastPetX = 0;
let lastPetY = 0;
let lastPetAt = 0;
let lastPetSpeakAt = 0;
let lastTouchDialogueAt = 0;
let lastSpeechEndedAt = 0;
let lastSparkAt = 0;
let petHighlightTimer = 0;
let pokeUv = { x: 0.5, y: 0.5 };
let bangsFocusX = 0.46;
let cloakUv = { x: 0.50, y: 0.24 };
let earBlushTimer = 0;
let bangsStrokeAccum = 0;
let lastBangsSpeakAt = 0;
let braidSwingAccum = 0;
let lastBraidSpeakAt = 0;
let cloakStrokeAccum = 0;
let lastCloakSpeakAt = 0;
let handStrokeAccum = 0;
let lastHandSpeakAt = 0;
let cheekStrokeAccum = 0;
let lastCheekSpeakAt = 0;
let claspStrokeAccum = 0;
let lastClaspSpeakAt = 0;
let earStrokeAccum = 0;
let lastEarSpeakAt = 0;
let testPoseOverride = null;

// Persisted Rinne settings & voice audition state
let rinneUnlocked = false;
let rinneEnabled = true;
let voiceEnabled = true;
let voiceLang = "zh";
let voicePreset = "rinne_cool_muse_clone";
let voicePresetsMeta = null;
let bakedDynamicPool = [];
let lastDynamicPoolSyncAt = 0;
let auditioningPresetId = "";
let aiMode = false;
let hasAiKey = false;
let libContext = { count: 0, hours: 0, recent_games: [], favorites: [], backlog_gems: [], unfinished: [], retro_gems: [], platforms: [], top_genres: [] };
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
let audioFreqArr = null;
let audioFetchCtrl = null;
let voicePlaySeq = 0;
let voiceEnergy = 0;
let mouthOpen = 0;
let mouthWide = 0;
let mouthRound = 0;
let mouthSib = 0;
let mouthIdxPrev = 0;
let mouthIdxCurr = 0;
let mouthFrameMix = 1.0;
let mouthActive = 0.0;
let lipStepAccum = 0.0;
let rollingPeakRms = 0.12;
let activeLipTrack = null;
let isSpeaking = false;
const ttsBlobCache = new Map();
const ttsLipTrackCache = new Map();

let isLarge = false;
let isWidgetMode = false;
let isDrawerOpen = false;
let isInitialized = false;
let cachedStageRect = null;
let cachedWinW = window.innerWidth || 1280;
let cachedWinH = window.innerHeight || 720;

function refreshStageRect() {
  cachedWinW = window.innerWidth || 1280;
  cachedWinH = window.innerHeight || 720;
  if (stageEl && dockEl && dockEl.classList.contains("open")) {
    const r = stageEl.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      cachedStageRect = r;
      return r;
    }
  }
  cachedStageRect = null;
  return null;
}

function _esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function _inZone(ux, uy, z) {
  return ux >= z.x0 && ux <= z.x1 && uy >= z.y0 && uy <= z.y1;
}

function detectHitZone(ux, uy) {
  if (_inZone(ux, uy, HIT_ZONES.clasp)) return "clasp";
  if (_inZone(ux, uy, HIT_ZONES.ear)) return "ear";
  if (_inZone(ux, uy, HIT_ZONES.mouth)) return "mouth";
  if (_inZone(ux, uy, HIT_ZONES.eyes)) return "eyes";
  if (_inZone(ux, uy, HIT_ZONES.cheek_l) || _inZone(ux, uy, HIT_ZONES.cheek_r)) return "cheek";
  if (_inZone(ux, uy, HIT_ZONES.braid)) return "braid";
  if (_inZone(ux, uy, HIT_ZONES.hand)) return "hand";
  if (_inZone(ux, uy, HIT_ZONES.bangs_t) || _inZone(ux, uy, HIT_ZONES.bangs_l) || _inZone(ux, uy, HIT_ZONES.bangs_r)) return "bangs";
  if (_inZone(ux, uy, HIT_ZONES.headpat)) return "headpat";
  if (_inZone(ux, uy, HIT_ZONES.cloak_l) || _inZone(ux, uy, HIT_ZONES.cloak_r) || _inZone(ux, uy, HIT_ZONES.collar)) return "cloak";
  return "";
}

function _saveOpenPrefs() {
  try {
    const isOpen = Boolean(dockEl && dockEl.classList.contains("open"));
    localStorage.setItem(S3D_OPEN_KEY, isOpen ? "1" : "0");
    localStorage.setItem(S3D_LARGE_KEY, isLarge ? "1" : "0");
    localStorage.setItem(S3D_WIDGET_KEY, isWidgetMode ? "1" : "0");
  } catch { }
}

function _syncGlobalEntryVisibility() {
  const showRinne = Boolean(rinneUnlocked && rinneEnabled);
  const btn = document.getElementById("btnMascotSecret3D");
  if (btn) btn.style.display = showRinne ? "inline-flex" : "none";
  const sbBtn = document.getElementById("btnSidebarSecret3D");
  if (sbBtn) {
    sbBtn.style.display = showRinne ? "inline-flex" : "none";
    const isOpen = Boolean(dockEl && dockEl.classList.contains("open"));
    sbBtn.classList.toggle("active", showRinne && isOpen);
  }
  const sbRow = document.getElementById("sidebarSecretRow");
  if (sbRow) {
    const sbArc = document.getElementById("btnSidebarSecretArcade");
    const showArc = Boolean(sbArc && sbArc.style.display !== "none");
    sbRow.style.display = (showRinne || showArc) ? "flex" : "none";
  }
  const row = document.getElementById("settingsRinneRow");
  if (row) row.style.display = rinneUnlocked ? "" : "none";
  const chk = document.getElementById("setRinneEnabled");
  if (chk) chk.checked = rinneEnabled;
}

/* ============================================================================
   1. Multi-Layer 2.5D Live2D Cel-Shaded Stage Builder (Scheme A)
      - Layer 1: Stationary plumb-straight snowy-window wall
      - Layer 2A: Base character + clean forehead/cloak under-layer + 6-frame hand-drawn cel mouth atlas
      - Layer 2B: Independent articulated forehead bangs mesh (root-anchored lift & part + soft cast shadow)
      - Layer 2C: Independent articulated side-braid mesh (behind-ear multi-segment pendulum physics)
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

  // Layer 1: Stationary plumb-straight snowy-window wall (rotation === 0 ALWAYS!)
  const bgTex = loadTex("/static/mascots/rinne_bg_window.webp?v=4");
  const bgGeo = new THREE.PlaneGeometry(3.04, 3.04, 1, 1);
  const bgMat = new THREE.MeshBasicMaterial({ map: bgTex, depthWrite: false });
  const bgMesh = new THREE.Mesh(bgGeo, bgMat);
  bgMesh.position.set(0, 0, -0.44);
  bgMesh.rotation.set(0, 0, 0);
  container.add(bgMesh);

  // Layer 2 textures: 10 expressions + Live2D mask + Scheme-A clean under-layer, bangs, braid & 6-frame mouth atlas!
  const textures = {};
  for (const k of FACE_KEYS) {
    textures[k] = loadTex(`/static/mascots/rinne_face_${k}.webp?v=3`);
  }
  const maskTex = loadTex("/static/mascots/rinne_live2d_mask.png?v=5", true);
  const underPatchTex = loadTex("/static/mascots/rinne_underlayer_patch.webp?v=4");
  const layerMaskTex = loadTex("/static/mascots/rinne_layer_masks.png?v=4", true);
  const bangsTex = loadTex("/static/mascots/rinne_layer_bangs.webp?v=4");
  const braidTex = loadTex("/static/mascots/rinne_layer_braid.webp?v=4");
  const mouthAtlasTex = loadTex("/static/mascots/rinne_mouth_atlas.webp?v=4");
  mouthAtlasTex.minFilter = THREE.LinearFilter;
  mouthAtlasTex.generateMipmaps = false;

  const buildCurvedPortraitGeo = (segX, segY) => {
    const geo = new THREE.PlaneGeometry(2.38, 2.38, segX, segY);
    const pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const y = pos.getY(i);
      const dHead = Math.hypot((x + 0.03) * 1.15, (y - 0.16) * 1.04);
      const headBump = Math.exp(-dHead * dHead * 2.2) * 0.22;
      const dTorso = Math.hypot((x + 0.01) * 0.85, (y + 0.62) * 1.15);
      const torsoBump = Math.exp(-dTorso * dTorso * 1.5) * 0.14;
      pos.setZ(i, headBump + torsoBump);
    }
    geo.computeVertexNormals();
    return geo;
  };

  // Shared uniforms referenced across charMesh, bangsMesh, and braidMesh so all layers stay 100% locked!
  const uniforms = {
    uTexPrev:      { value: textures.calm_smirk },
    uTexCurr:      { value: textures.calm_smirk },
    uTexBlink:     { value: textures.blink_closed },
    uMask:         { value: maskTex },
    uUnderPatch:   { value: underPatchTex },
    uLayerMask:    { value: layerMaskTex },
    uBangsTex:     { value: bangsTex },
    uBraidTex:     { value: braidTex },
    uMouthAtlas:   { value: mouthAtlasTex },
    uTime:         { value: 0.0 },
    uExprMix:      { value: 1.0 },
    uBlink:        { value: 0.0 },
    uEyeOffset:    { value: new THREE.Vector2(0, 0) },
    uEyeTrackW:    { value: 1.0 },
    uHairSway:     { value: new THREE.Vector2(0, 0) },
    uBangsLift:    { value: 0.0 },
    uBangsSwing:   { value: 0.0 },
    uBangsPart:    { value: 0.0 },
    uBangsFocusX:  { value: 0.46 },
    uBraidSwing:   { value: new THREE.Vector2(0, 0) },
    uCloakUv:      { value: new THREE.Vector2(0.50, 0.24) },
    uCloakRipple:  { value: 0.0 },
    uClaspGlow:    { value: 0.0 },
    uBlush:        { value: 0.06 },
    uMouthIdxPrev: { value: 0.0 },
    uMouthIdxCurr: { value: 0.0 },
    uMouthMix:     { value: 1.0 },
    uMouthActive:  { value: 0.0 },
    uMouthOpen:    { value: 0.0 },
    uMouthMode:    { value: 0.0 },
    uSpeaking:     { value: 0.0 },
    uBreath:       { value: 0.0 },
    uSquish:       { value: 0.0 },
    uPokeUv:       { value: new THREE.Vector2(0.5, 0.5) },
    uPokeForce:    { value: 0.0 },
    uHeadPivotRot: { value: new THREE.Vector3(0, 0, 0) },
    uLight:        { value: new THREE.Vector2(0, 0) },
    uTint:         { value: new THREE.Vector3(1, 1, 1) },
  };

  // Shared body/head skeletal transform snippet so Base, Bangs, and Braid never drift by even 0.1px!
  const SHARED_HEAD_DEFORM = `
    vec3 deformBodyHead(vec3 baseP, vec2 uv) {
      vec3 p = baseP;
      float headWeight = smoothstep(0.32, 0.68, uv.y);
      vec2 pivot = vec2(0.0, -0.18);
      vec2 rel = p.xy - pivot;
      float rz = uHeadPivotRot.z * headWeight;
      float cz = cos(rz);
      float sz = sin(rz);
      p.xy = pivot + vec2(rel.x * cz - rel.y * sz, rel.x * sz + rel.y * cz);
      p.x += uHeadPivotRot.y * 0.14 * headWeight * (0.4 + p.z * 2.2);
      p.y += uHeadPivotRot.x * 0.11 * headWeight;
      p.z += uHeadPivotRot.y * rel.x * 0.22 * headWeight;

      float chestW = smoothstep(0.05, 0.50, uv.y) * (1.0 - smoothstep(0.65, 0.96, uv.y));
      p.y += uBreath * 0.015 * smoothstep(0.04, 0.85, uv.y);
      p.x *= 1.0 + uBreath * 0.006 * chestW;

      if (abs(uSquish) > 0.0005) {
        float topW = smoothstep(0.34, 0.92, uv.y);
        p.y -= uSquish * 0.055 * topW;
        p.x *= 1.0 + uSquish * 0.022 * topW;
      }
      return p;
    }
  `;

  // --- Layer 2A: Base Character Mesh (Clean Under-Layer Forehead/Cloak + Hand-Drawn 6-Frame Cel Mouth Atlas) ---
  const charGeo = buildCurvedPortraitGeo(44, 44);
  const charMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec2  uPokeUv;
      uniform float uPokeForce;
      uniform vec2  uCloakUv;
      uniform float uCloakRipple;
      uniform vec3  uHeadPivotRot;
      varying vec2 vUv;
      varying float vDepth;
      ${SHARED_HEAD_DEFORM}
      void main() {
        vUv = uv;
        vec3 p = deformBodyHead(position, uv);
        if (abs(uPokeForce) > 0.0005) {
          float dPoke = length(uv - uPokeUv);
          float pokeW = exp(-dPoke * dPoke * 34.0);
          p.x += uPokeForce * 0.055 * pokeW;
          p.z -= abs(uPokeForce) * 0.03 * pokeW;
        }
        if (abs(uCloakRipple) > 0.001) {
          float dC = length(uv - uCloakUv);
          float cW = exp(-dC * dC * 32.0) * (1.0 - smoothstep(0.32, 0.44, uv.y));
          float clamped = clamp(uCloakRipple, -0.75, 0.75);
          p.y -= clamped * 0.011 * cW;
          p.z -= abs(clamped) * 0.009 * cW;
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
      uniform sampler2D uUnderPatch;
      uniform sampler2D uLayerMask;
      uniform sampler2D uBangsTex;
      uniform sampler2D uMouthAtlas;
      uniform float uTime;
      uniform float uExprMix;
      uniform float uBlink;
      uniform vec2  uEyeOffset;
      uniform float uEyeTrackW;
      uniform vec2  uHairSway;
      uniform float uBangsLift;
      uniform float uBangsSwing;
      uniform float uBangsFocusX;
      uniform vec2  uCloakUv;
      uniform float uCloakRipple;
      uniform float uClaspGlow;
      uniform float uBlush;
      uniform float uMouthIdxPrev;
      uniform float uMouthIdxCurr;
      uniform float uMouthMix;
      uniform float uMouthActive;
      uniform float uMouthOpen;
      uniform float uMouthMode;
      uniform float uSpeaking;
      uniform vec2  uLight;
      uniform vec3  uTint;
      varying vec2 vUv;
      varying float vDepth;
      vec4 sampleFace(sampler2D tex, vec2 uv) {
        return texture2D(tex, clamp(uv, vec2(0.001), vec2(0.999)));
      }
      vec4 sampleMouthFrame(float idx, vec2 localUv) {
        float u = (clamp(idx, 0.0, 5.0) + clamp(localUv.x, 0.005, 0.995)) / 6.0;
        return texture2D(uMouthAtlas, vec2(u, clamp(localUv.y, 0.005, 0.995)));
      }
      void main() {
        vec4 m = texture2D(uMask, vUv);
        float irisM = m.r, hairM = m.g, blushM = m.b, mouthM = m.a;
        vec4 lm = texture2D(uLayerMask, vUv);
        float bangsErase = lm.r;
        float braidErase = lm.g;
        float isCloakUnder = lm.b;

        vec2 uv = vUv;
        // Subtle natural ambient hair breeze ONLY on non-separated outer locks (zero UV smudging!)
        float outerHairM = hairM * (1.0 - max(bangsErase, braidErase));
        uv.x -= uHairSway.x * 0.0045 * outerHairM;
        uv.y -= uHairSway.y * 0.0030 * outerHairM;

        // Gentle cloth-tug shading instead of bouncy sine-wave jelly distortion
        if (abs(uCloakRipple) > 0.002) {
          float cloakZone = 1.0 - smoothstep(0.32, 0.42, vUv.y);
          float dC = length(vUv - uCloakUv);
          float tug = exp(-dC * dC * 36.0) * clamp(uCloakRipple, -0.75, 0.75) * cloakZone;
          uv.y += tug * 0.0022;
        }

        if (irisM > 0.04 && uEyeTrackW > 0.01) {
          vec2 eyeUv = uv - uEyeOffset * irisM * uEyeTrackW;
          // Strict eyeball-interior clip guard: NEVER pull dark upper-eyelash or eyelid skin into the iris!
          float dstEye = texture2D(uMask, clamp(eyeUv, vec2(0.001), vec2(0.999))).r;
          float clipW = smoothstep(0.08, 0.55, irisM) * smoothstep(0.02, 0.28, dstEye);
          uv = mix(uv, eyeUv, clipW);
        }

        // Gentle syllable sync for already wide-open expressions (laugh_bright / wink_tease)
        float pinchGate = smoothstep(0.65, 0.90, uMouthMode);
        if (pinchGate > 0.01 && uSpeaking > 0.5 && mouthM > 0.03) {
          float pinch = (0.42 - clamp(uMouthOpen, 0.0, 1.0)) * 0.28 * pinchGate;
          uv.y += (vUv.y - 0.487) * pinch * mouthM;
        }

        float eMix = smoothstep(0.0, 1.0, clamp(uExprMix, 0.0, 1.0));
        vec4 colPrev = sampleFace(uTexPrev, uv);
        vec4 colCurr = sampleFace(uTexCurr, uv);
        vec4 col = mix(colPrev, colCurr, eMix);

        if (uBlink > 0.005) {
          // Dual-ellipse eye-only blink mask so expression eyebrows, cheek blush & mouth NEVER flicker during blink!
          vec2 dl = (vUv - vec2(0.395, 0.596)) / vec2(0.072, 0.046);
          vec2 dr = (vUv - vec2(0.544, 0.607)) / vec2(0.070, 0.048);
          float eyeMask = max(
            1.0 - smoothstep(0.68, 1.08, dot(dl, dl)),
            1.0 - smoothstep(0.68, 1.08, dot(dr, dr))
          );
          float blinkW = clamp(uBlink, 0.0, 1.0) * eyeMask;
          if (blinkW > 0.002) {
            col.rgb = mix(col.rgb, sampleFace(uTexBlink, vUv).rgb, blinkW);
          }
        }

        float alpha = mix(colPrev.a, colCurr.a, eMix);

        // Replace baked-in bangs & side braid strictly with spotless hand-drawn under-layer (clean forehead & dark cloak!)
        float underM = max(bangsErase, braidErase);
        if (underM > 0.01) {
          vec4 up = texture2D(uUnderPatch, vUv);
          if (braidErase > bangsErase && isCloakUnder < 0.5) {
            alpha *= (1.0 - braidErase);
          } else if (up.a > 0.05) {
            col.rgb = mix(col.rgb, up.rgb, underM);
          }
        }
        if (alpha < 0.02) discard;

        // Soft dynamic cast shadow on the clean forehead directly beneath the separated bangs layer!
        if (vUv.x > 0.28 && vUv.x < 0.65 && vUv.y > 0.60 && vUv.y < 0.84) {
          float liftMag = clamp(abs(uBangsLift) + abs(uBangsSwing) * 0.6, 0.0, 1.0);
          if (liftMag > 0.02) {
            vec2 shadowUv = vUv + vec2(-uBangsSwing * 0.016, 0.012 - max(0.0, uBangsLift) * 0.016);
            float bShad = texture2D(uBangsTex, clamp(shadowUv, vec2(0.001), vec2(0.999))).a;
            float onForehead = smoothstep(0.08, 0.60, bangsErase);
            col.rgb = mix(col.rgb, col.rgb * vec3(0.93, 0.87, 0.89), bShad * 0.22 * liftMag * onForehead);
          }
        }

        // 6-Frame Pixel-Locked Hand-Drawn Cel-Shaded Mouth Atlas (both textures in identical Three.js linear space -> ZERO color seam!)
        float atlasGate = 1.0 - smoothstep(0.65, 0.90, uMouthMode);
        if (uMouthActive > 0.005 && atlasGate > 0.01) {
          // Exact UV rect matching rinne_mouth_atlas.webp (144x112 at x=304..448, y_img=344..456 on 768x768)
          vec2 mLocal = vec2((vUv.x - 0.395833) / 0.187500, (vUv.y - 0.406250) / 0.145833);
          if (mLocal.x > 0.0 && mLocal.x < 1.0 && mLocal.y > 0.0 && mLocal.y < 1.0) {
            vec4 mpPrev = sampleMouthFrame(uMouthIdxPrev, mLocal);
            vec4 mpCurr = sampleMouthFrame(uMouthIdxCurr, mLocal);
            float mm = smoothstep(0.0, 1.0, clamp(uMouthMix, 0.0, 1.0));
            vec4 mp = mix(mpPrev, mpCurr, mm);
            if (mp.a > 0.005) {
              col.rgb = mix(col.rgb, mp.rgb, mp.a * clamp(uMouthActive, 0.0, 1.0) * atlasGate);
            }
          }
        }

        if (uBlush > 0.02 && blushM > 0.01) {
          col.rgb = mix(col.rgb, vec3(0.99, 0.62, 0.69), clamp(blushM * uBlush * 0.42, 0.0, 0.46));
        }

        if (uClaspGlow > 0.01) {
          vec2 cd = vUv - vec2(0.474, 0.230);
          float cDist = length(cd);
          float aura = exp(-cDist * cDist * 480.0);
          float starCross = (exp(-abs(cd.x) * 210.0) * exp(-abs(cd.y) * 34.0)
                          +  exp(-abs(cd.y) * 210.0) * exp(-abs(cd.x) * 34.0)) * 0.58;
          float twinkle = 0.80 + 0.20 * sin(uTime * 11.0);
          float gCap = min(1.15, uClaspGlow);
          col.rgb += vec3(0.72, 0.88, 1.0) * (aura * 0.48 + starCross * 0.44) * gCap * twinkle;
        }

        float rim = smoothstep(0.02, 0.22, vDepth);
        float glint = clamp((vUv.x - 0.48) * uLight.x * 0.07 + (vUv.y - 0.5) * uLight.y * 0.05, -0.025, 0.045);
        col.rgb = col.rgb * mix(vec3(1.0), uTint, 0.45) + vec3(0.94, 0.97, 1.0) * glint * rim;
        gl_FragColor = vec4(col.rgb, alpha);
      }
    `,
  });

  // --- Layer 2B: Independent Articulated Forehead Bangs Mesh (True Root-Anchored Hair Lift & Part!) ---
  const bangsGeo = buildCurvedPortraitGeo(28, 28);
  const bangsMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec3  uHeadPivotRot;
      uniform float uBangsLift;
      uniform float uBangsSwing;
      uniform float uBangsPart;
      uniform float uBangsFocusX;
      uniform vec2  uHairSway;
      varying vec2 vUv;
      varying float vDepth;
      ${SHARED_HEAD_DEFORM}
      void main() {
        vUv = uv;
        vec3 p = deformBodyHead(position, uv);
        // Hairline-hinge 3D curtain rotation & parting (keeps anime bangs tips 100% razor-sharp, zero accordion squash!)
        float lenW = clamp((0.832 - uv.y) / 0.21, 0.0, 1.0);
        float bend = pow(lenW, 1.15);
        float dxF = uv.x - uBangsFocusX;
        float partSign = sign(dxF) * smoothstep(0.0, 0.075, abs(dxF));
        float locW = 0.45 + 0.55 * exp(-(dxF * dxF) / 0.036);

        // Rotate smoothly around crown hairline pivot so bangs sweep sideways & lift forward in 3D space!
        vec2 crownPivot = deformBodyHead(vec3(-0.08, 0.79, 0.0), vec2(0.465, 0.832)).xy;
        vec2 relB = p.xy - crownPivot;
        float sweepAng = (uBangsSwing * 0.24 + partSign * uBangsPart * 0.16) * bend * locW;
        float cb = cos(sweepAng);
        float sb = sin(sweepAng);
        p.xy = crownPivot + vec2(relB.x * cb - relB.y * sb, relB.x * sb + relB.y * cb);

        // Gentle 3D forward curl off forehead (+Z) & slight natural arc lift without squishing strand length!
        float liftK = clamp(uBangsLift, -0.3, 1.2) * bend * locW;
        p.y += liftK * 0.048;
        p.x += uHairSway.x * 0.011 * bend;
        p.z += 0.016 + max(0.0, liftK) * 0.16 + abs(uBangsPart) * 0.05 * bend;
        vDepth = p.z;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D uBangsTex;
      uniform vec2 uLight;
      uniform vec3 uTint;
      varying vec2 vUv;
      varying float vDepth;
      void main() {
        vec4 col = texture2D(uBangsTex, vUv);
        if (col.a < 0.02) discard;
        float rim = smoothstep(0.02, 0.24, vDepth);
        float glint = clamp((vUv.x - 0.48) * uLight.x * 0.07 + (vUv.y - 0.5) * uLight.y * 0.05, -0.025, 0.045);
        col.rgb = col.rgb * mix(vec3(1.0), uTint, 0.45) + vec3(0.94, 0.97, 1.0) * glint * rim;
        gl_FragColor = col;
      }
    `,
  });

  // --- Layer 2C: Independent Articulated Side-Braid Pendulum Mesh (True Behind-Ear Skeletal Bend!) ---
  const braidGeo = buildCurvedPortraitGeo(18, 28);
  const braidMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec3  uHeadPivotRot;
      uniform vec2  uBraidSwing;
      uniform vec2  uHairSway;
      varying vec2 vUv;
      varying float vDepth;
      ${SHARED_HEAD_DEFORM}
      void main() {
        vUv = uv;
        vec3 p = deformBodyHead(position, uv);
        // Pivot behind right ear in mesh coordinates: uv=(0.665, 0.56) -> xy=(+0.3927, +0.1428)
        float bT = clamp((0.56 - uv.y) / 0.30, 0.0, 1.0);
        float bend = pow(bT, 1.22);
        vec2 earPivot = deformBodyHead(vec3(0.3927, 0.1428, 0.0), vec2(0.665, 0.56)).xy;
        vec2 rel = p.xy - earPivot;
        float ang = (uBraidSwing.x * 0.28 + uHairSway.x * 0.035) * bend;
        float cb = cos(ang);
        float sb = sin(ang);
        p.xy = earPivot + vec2(rel.x * cb - rel.y * sb, rel.x * sb + rel.y * cb);
        p.y += uBraidSwing.y * 0.085 * bend;
        p.z += 0.022 + (abs(uBraidSwing.x) * 0.055 + abs(uBraidSwing.y) * 0.065) * bend;
        vDepth = p.z;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D uBraidTex;
      uniform vec2 uLight;
      uniform vec3 uTint;
      varying vec2 vUv;
      varying float vDepth;
      void main() {
        vec4 col = texture2D(uBraidTex, vUv);
        if (col.a < 0.02) discard;
        float rim = smoothstep(0.02, 0.24, vDepth);
        float glint = clamp((vUv.x - 0.48) * uLight.x * 0.07 + (vUv.y - 0.5) * uLight.y * 0.05, -0.025, 0.045);
        col.rgb = col.rgb * mix(vec3(1.0), uTint, 0.45) + vec3(0.94, 0.97, 1.0) * glint * rim;
        gl_FragColor = col;
      }
    `,
  });

  const charGroup = new THREE.Group();
  charGroup.position.set(0, -0.02, 0.04);

  const charMesh = new THREE.Mesh(charGeo, charMat);
  charMesh.renderOrder = 1;
  const bangsMesh = new THREE.Mesh(bangsGeo, bangsMat);
  bangsMesh.renderOrder = 2;
  const braidMesh = new THREE.Mesh(braidGeo, braidMat);
  braidMesh.renderOrder = 3;

  charGroup.add(charMesh);
  charGroup.add(bangsMesh);
  charGroup.add(braidMesh);
  container.add(charGroup);

  return {
    root: container,
    bgMesh,
    charMesh: charGroup,
    bangsMesh,
    braidMesh,
    uniforms,
    textures,
    geometries: [bgGeo, charGeo, bangsGeo, braidGeo],
    materials: [bgMat, charMat, bangsMat, braidMat],
    allTextures: [
      bgTex,
      maskTex,
      underPatchTex,
      layerMaskTex,
      bangsTex,
      braidTex,
      mouthAtlasTex,
      ...Object.values(textures),
    ],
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

  scene.add(new THREE.HemisphereLight(0xf4f8ff, 0x7c86a8, 1.35));
  const keyLight = new THREE.DirectionalLight(0xfff7f2, 1.2);
  keyLight.position.set(2.2, 3.0, 2.8);
  scene.add(keyLight);
  const rimLight = new THREE.DirectionalLight(0xbfd8ff, 0.65);
  rimLight.position.set(-2.5, 1.6, -2.0);
  scene.add(rimLight);

  lookTargetObj = new THREE.Object3D();
  lookTargetObj.position.set(0, 0.25, 2.2);
  scene.add(lookTargetObj);

  snowBackPoints = createSnowField(26, -0.26, -0.08, 0.024, 0.55);
  snowFrontPoints = createSnowField(12, 0.26, 0.52, 0.020, 0.34);
  scene.add(snowBackPoints);
  scene.add(snowFrontPoints);

  clock = new THREE.Clock();
  loadBuiltinCharacter();
  startLoop();
}

function _disposeMaterialTextures(mat) {
  if (!mat) return;
  const texProps = [
    "map", "alphaMap", "aoMap", "bumpMap", "displacementMap", "emissiveMap",
    "envMap", "lightMap", "metalnessMap", "normalMap", "roughnessMap", "specularMap",
  ];
  for (const prop of texProps) {
    if (mat[prop] && typeof mat[prop].dispose === "function") {
      try { mat[prop].dispose(); } catch { }
    }
  }
  if (mat.uniforms) {
    for (const u of Object.values(mat.uniforms)) {
      if (u && u.value && u.value.isTexture && typeof u.value.dispose === "function") {
        try { u.value.dispose(); } catch { }
      }
    }
  }
}

function _disposeThreeObject(obj) {
  if (!obj) return;
  const disposedTex = new Set();
  obj.traverse((child) => {
    if (child.geometry && typeof child.geometry.dispose === "function") {
      try { child.geometry.dispose(); } catch { }
    }
    if (child.material) {
      const mats = Array.isArray(child.material) ? child.material : [child.material];
      for (const mat of mats) {
        if (!mat) continue;
        for (const val of Object.values(mat)) {
          if (val && val.isTexture && !disposedTex.has(val)) {
            disposedTex.add(val);
            try { val.dispose(); } catch { }
          }
        }
        _disposeMaterialTextures(mat);
        try { mat.dispose(); } catch { }
      }
    }
  });
}

function clearActiveModels() {
  if (builtinRig) {
    if (builtinRig.root && scene) scene.remove(builtinRig.root);
    for (const geo of (builtinRig.geometries || [])) {
      try { geo.dispose(); } catch { }
    }
    for (const mat of (builtinRig.materials || [])) {
      try { mat.dispose(); } catch { }
    }
    const seenTex = new Set();
    for (const tex of (builtinRig.allTextures || [])) {
      if (tex && !seenTex.has(tex)) {
        seenTex.add(tex);
        try { tex.dispose(); } catch { }
      }
    }
    builtinRig = null;
  }
  if (currentVrm) {
    if (scene) scene.remove(currentVrm.scene);
    try { VRMUtils.deepDispose(currentVrm.scene); } catch { }
    currentVrm = null;
  }
  if (currentGlb) {
    if (scene) scene.remove(currentGlb);
    _disposeThreeObject(currentGlb);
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

/* ============================================================================
   Audio-Locked 5-Band Female-Formant Lip-Sync Pre-Analyzer (Zero-Lag Lookahead)
   - Runs < 2ms on decoded OGG/WAV AudioBuffer, cached per utterance
   - Auto-calibrates per-sentence loudness (92nd-percentile RMS) -> never sticks wide-open
   - Detects inter-syllable consonant/plosive valleys -> crisp open-close on every syllable
   - Goertzel 5-band female vocal formant classifier -> accurate 0..5 visemes (closed/slight/ou/ie/a/awide)
   ============================================================================ */
function _goertzelMag(samples, offset, winLen, sampleRate, targetHz) {
  const k = (winLen * targetHz) / sampleRate;
  const omega = (2 * Math.PI * k) / winLen;
  const coeff = 2 * Math.cos(omega);
  let q0 = 0, q1 = 0, q2 = 0;
  for (let n = 0; n < winLen; n++) {
    // Lightweight Hann-like taper avoids spectral leakage across formant bands
    const w = 0.5 - 0.5 * Math.cos((2 * Math.PI * n) / (winLen - 1));
    q0 = coeff * q1 - q2 + samples[offset + n] * w;
    q2 = q1;
    q1 = q0;
  }
  const p = q1 * q1 + q2 * q2 - q1 * q2 * coeff;
  return Math.sqrt(Math.max(0, p)) / winLen;
}

async function _buildLipSyncTrackFromArrayBuffer(arrayBuf) {
  if (!arrayBuf || arrayBuf.byteLength < 256 || !audioCtx) return null;
  try {
    const audioBuf = await audioCtx.decodeAudioData(arrayBuf.slice(0));
    const sr = audioBuf.sampleRate || 24000;
    const ch = audioBuf.getChannelData(0);
    const totalLen = ch.length;
    if (totalLen < 256) return null;

    const hopSec = 0.020; // 50 Hz timeline (20ms frame resolution)
    const hop = Math.max(128, Math.round(sr * hopSec));
    const winLen = Math.min(512, Math.max(192, Math.round(sr * 0.022)));
    const nFrames = Math.max(1, Math.floor((totalLen - winLen) / hop) + 1);

    const rmsArr = new Float32Array(nFrames);
    const zcrArr = new Float32Array(nFrames);
    const f1LowArr = new Float32Array(nFrames);
    const f1HiArr = new Float32Array(nFrames);
    const f2BackArr = new Float32Array(nFrames);
    const f2FrontArr = new Float32Array(nFrames);
    const sibArr = new Float32Array(nFrames);
    const voicedRms = [];

    for (let f = 0; f < nFrames; f++) {
      const off = f * hop;
      if (off + winLen > totalLen) break;
      let sumSq = 0;
      let zc = 0;
      let prev = ch[off];
      for (let i = 0; i < winLen; i++) {
        const s = ch[off + i];
        sumSq += s * s;
        if ((s >= 0 && prev < 0) || (s < 0 && prev >= 0)) zc++;
        prev = s;
      }
      const rms = Math.sqrt(sumSq / winLen);
      rmsArr[f] = rms;
      zcrArr[f] = zc / winLen;
      if (rms > 0.012) {
        voicedRms.push(rms);
        // Female anime voice formants (f0 ~220-340Hz):
        // f1Low (340/470Hz: i,u) | f1Hi (740/980Hz: a,o,e)
        // f2Back (1180/1440Hz: o,u) | f2Front (2350/2850Hz: i,e) | sib (4800/6400Hz: s,sh,ch,ts)
        f1LowArr[f]   = (_goertzelMag(ch, off, winLen, sr, 340)  + _goertzelMag(ch, off, winLen, sr, 470))  * 0.5;
        f1HiArr[f]    = (_goertzelMag(ch, off, winLen, sr, 740)  + _goertzelMag(ch, off, winLen, sr, 980))  * 0.5;
        f2BackArr[f]  = (_goertzelMag(ch, off, winLen, sr, 1180) + _goertzelMag(ch, off, winLen, sr, 1440)) * 0.5;
        f2FrontArr[f] = (_goertzelMag(ch, off, winLen, sr, 2350) + _goertzelMag(ch, off, winLen, sr, 2850)) * 0.5;
        sibArr[f]     = (_goertzelMag(ch, off, winLen, sr, 4800) + _goertzelMag(ch, off, winLen, sr, 6400)) * 0.5;
      }
    }

    // Per-utterance auto-calibration (92nd percentile of voiced frames)
    let peakRef = 0.14;
    if (voicedRms.length >= 4) {
      voicedRms.sort((a, b) => a - b);
      peakRef = Math.max(0.038, voicedRms[Math.min(voicedRms.length - 1, Math.floor(voicedRms.length * 0.92))]);
    } else if (voicedRms.length > 0) {
      peakRef = Math.max(0.038, voicedRms[voicedRms.length - 1]);
    }
    const noiseFloor = Math.max(0.008, peakRef * 0.085);

    const openArr = new Float32Array(nFrames);
    const visArr = new Uint8Array(nFrames);

    // Local 180ms moving-average RMS to sharpen inter-syllable consonant dips
    const halfWin = 4; // +-80ms
    for (let f = 0; f < nFrames; f++) {
      const r = rmsArr[f];
      if (r <= noiseFloor) {
        openArr[f] = 0;
        visArr[f] = 0;
        continue;
      }
      let locSum = 0, locCnt = 0;
      const a0 = Math.max(0, f - halfWin), a1 = Math.min(nFrames - 1, f + halfWin);
      for (let k = a0; k <= a1; k++) { locSum += rmsArr[k]; locCnt++; }
      const locAvg = locCnt ? (locSum / locCnt) : r;

      // Normalized loudness [0..1] + syllable valley attenuation (makes every syllable open/close crisply!)
      let norm = Math.max(0, Math.min(1.0, (r - noiseFloor) / (peakRef - noiseFloor + 1e-5)));
      if (locAvg > noiseFloor * 1.6 && r < locAvg * 0.62) {
        norm *= Math.max(0.18, r / (locAvg * 0.62));
      }

      const zcr = zcrArr[f];
      const f1L = f1LowArr[f], f1H = f1HiArr[f], f2B = f2BackArr[f], f2F = f2FrontArr[f], sb = sibArr[f];
      const isFricative = (zcr > 0.18 && sb > f1H * 0.52) || (sb > (f1L + f1H) * 0.72);

      // Weight vertical openness by true vowel openness (high F1 opens jaw; close vowels i/u & sibilants keep it tighter)
      const f1OpenBias = (f1H + 1e-5) / (f1H + f1L + 1e-5);
      let open = norm * (0.64 + 0.44 * f1OpenBias);
      if (isFricative) open *= 0.42;
      open = Math.max(0, Math.min(1.0, open));
      openArr[f] = open;

      // Classify exact cel mouth frame 0..5 matching rinne_mouth_atlas.webp
      if (open < 0.09) {
        visArr[f] = 0; // 0_closed
      } else if (open < 0.21 || isFricative) {
        visArr[f] = 1; // 1_slight (consonants, sibilants, soft onset/release)
      } else if (open > 0.78 && f1H >= f1L * 0.80) {
        visArr[f] = 5; // 5_awide (emphatic stressed open 'a')
      } else if (f2F > f2B * 1.24 && f2F > f1H * 0.32 && open < 0.68) {
        visArr[f] = 3; // 3_ie (spread front vowels i / e)
      } else if ((f2B > f2F * 1.16 || f1L > f1H * 1.28) && open < 0.64) {
        visArr[f] = 2; // 2_ou (rounded back vowels o / u)
      } else {
        visArr[f] = 4; // 4_a (natural open vowel a)
      }
    }

    // 1-pass single-frame (20ms) jitter suppression while preserving crisp closures
    const cleanVis = new Uint8Array(visArr);
    for (let f = 1; f < nFrames - 1; f++) {
      if (visArr[f - 1] === visArr[f + 1] && visArr[f] !== visArr[f - 1] && visArr[f] !== 0) {
        cleanVis[f] = visArr[f - 1];
      }
    }
    // Natural anime closing in-between: wide open (4/5) -> slight (1) -> closed (0)
    for (let f = 1; f < nFrames - 1; f++) {
      if (cleanVis[f] === 0 && cleanVis[f - 1] >= 4 && cleanVis[f + 1] === 0) {
        cleanVis[f] = 1;
      }
    }

    return {
      hopSec,
      duration: audioBuf.duration || (nFrames * hopSec),
      open: openArr,
      viseme: cleanVis,
    };
  } catch {
    return null;
  }
}

function updateAudioAmplitude(dt) {
  const playingNow = Boolean(
    isSpeaking && currentAudio && !currentAudio.paused && !currentAudio.ended
  );

  if (!playingNow && (!isSpeaking || !audioAnalyser || !audioDataArr)) {
    const kDecay = 1 - Math.exp(-dt * 20.0);
    voiceEnergy += (0 - voiceEnergy) * kDecay;
    mouthOpen   += (0 - mouthOpen)   * kDecay;
    mouthWide   += (0 - mouthWide)   * kDecay;
    mouthRound  += (0 - mouthRound)  * kDecay;
    mouthSib    += (0 - mouthSib)    * kDecay;
    mouthActive += (0 - mouthActive) * Math.min(1, dt * 20.0);
    if (mouthActive < 0.015) {
      mouthIdxPrev = 0;
      mouthIdxCurr = 0;
      mouthFrameMix = 1.0;
    }
    return;
  }

  // Fast crisp cel-frame crossfade (~24ms) so mouth hits consonants cleanly without blur or lag
  mouthFrameMix = Math.min(1.0, mouthFrameMix + dt * 42.0);

  // Path 1 (Preferred): Exact audio-locked pre-analyzed 5-band formant timeline with 38ms lookahead!
  if (activeLipTrack && currentAudio) {
    const tLook = (Number(currentAudio.currentTime) || 0) + 0.038;
    const tr = activeLipTrack;
    let targetOpen = 0;
    let nextIdx = 0;
    if (playingNow && tLook >= 0 && tLook <= tr.duration + 0.02) {
      const fIdx = Math.min(tr.viseme.length - 1, Math.max(0, Math.floor(tLook / tr.hopSec)));
      targetOpen = tr.open[fIdx] || 0;
      nextIdx = tr.viseme[fIdx] || 0;
    }

    const kEnv = 1 - Math.exp(-dt * (targetOpen > mouthOpen ? 34.0 : 26.0));
    mouthOpen   += (targetOpen - mouthOpen) * kEnv;
    voiceEnergy += (targetOpen - voiceEnergy) * kEnv;
    mouthWide   += ((nextIdx === 3 ? 0.85 : 0) - mouthWide) * kEnv;
    mouthRound  += ((nextIdx === 2 ? 0.85 : 0) - mouthRound) * kEnv;
    mouthSib    += ((nextIdx === 1 ? 0.7 : 0) - mouthSib) * kEnv;

    // Responsive 40ms minimum hold only for mid-vowel transitions; closures & onsets snap immediately!
    lipStepAccum += dt;
    const isUrgent = (nextIdx === 0 && mouthIdxCurr !== 0) || (mouthIdxCurr === 0 && nextIdx !== 0);
    if (nextIdx !== mouthIdxCurr && (isUrgent || lipStepAccum >= 0.038)) {
      lipStepAccum = 0;
      mouthIdxPrev = mouthIdxCurr;
      mouthIdxCurr = nextIdx;
      mouthFrameMix = 0.0;
    }
    const targetActive = (mouthIdxCurr > 0 || (mouthIdxPrev > 0 && mouthFrameMix < 0.92)) ? 1.0 : 0.0;
    mouthActive += (targetActive - mouthActive) * Math.min(1, dt * 32.0);
    return;
  }

  // Path 2 (Real-time fallback when decodeAudioData hasn't finished yet):
  // Dynamic rolling-peak auto-gain + 5-band female formant FFT (1024-pt)
  if (!audioAnalyser || !audioDataArr) return;
  audioAnalyser.getByteTimeDomainData(audioDataArr);
  let sum = 0;
  for (let i = 0; i < audioDataArr.length; i++) {
    const v = (audioDataArr[i] - 128) / 128;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / audioDataArr.length);
  if (rms > rollingPeakRms) rollingPeakRms += (rms - rollingPeakRms) * 0.35;
  else rollingPeakRms = Math.max(0.065, rollingPeakRms * (1 - dt * 0.25));
  const floor = Math.max(0.012, rollingPeakRms * 0.11);
  const gatedRms = rms <= floor ? 0 : Math.min(1.0, (rms - floor) / (rollingPeakRms - floor + 1e-4));

  let eF1L = 0, eF1H = 0, eF2B = 0, eF2F = 0, eSib = 0;
  if (audioFreqArr && audioCtx) {
    audioAnalyser.getByteFrequencyData(audioFreqArr);
    const binHz = (audioCtx.sampleRate || 48000) / audioAnalyser.fftSize;
    let c1L = 0, c1H = 0, c2B = 0, c2F = 0, cS = 0;
    for (let i = 1; i < audioFreqArr.length; i++) {
      const hz = i * binHz;
      const val = audioFreqArr[i] / 255.0;
      if (hz >= 260 && hz < 560)       { eF1L += val; c1L++; }
      else if (hz >= 560 && hz < 1100) { eF1H += val; c1H++; }
      else if (hz >= 1100 && hz < 1750){ eF2B += val; c2B++; }
      else if (hz >= 1950 && hz < 3400){ eF2F += val; c2F++; }
      else if (hz >= 4200 && hz < 7800){ eSib += val; cS++; }
    }
    if (c1L) eF1L /= c1L;
    if (c1H) eF1H /= c1H;
    if (c2B) eF2B /= c2B;
    if (c2F) eF2F /= c2F;
    if (cS)  eSib /= cS;
  }

  const sibRatio = Math.min(1.0, eSib / (eF1L + eF1H + 0.05));
  const f1Bias = (eF1H + 0.01) / (eF1H + eF1L + 0.02);
  const targetOpen = Math.max(0, Math.min(1.0, gatedRms * (0.65 + 0.45 * f1Bias) * (1.0 - Math.min(0.55, sibRatio * 0.45))));
  const kOpen = 1 - Math.exp(-dt * (targetOpen > mouthOpen ? 30.0 : 22.0));
  mouthOpen   += (targetOpen - mouthOpen) * kOpen;
  voiceEnergy += (Math.max(gatedRms, targetOpen) - voiceEnergy) * kOpen;
  mouthSib    += (sibRatio - mouthSib) * kOpen;

  lipStepAccum += dt;
  if (lipStepAccum >= 0.042) {
    lipStepAccum = 0;
    let nextIdx = mouthIdxCurr;
    if (mouthOpen < 0.08) {
      nextIdx = mouthIdxCurr >= 4 ? 1 : 0;
    } else if (mouthOpen < 0.20 || mouthSib > 0.65) {
      nextIdx = 1;
    } else if (mouthOpen > 0.78 && eF1H >= eF1L * 0.85) {
      nextIdx = 5;
    } else if (eF2F > eF2B * 1.25 && mouthOpen < 0.68) {
      nextIdx = 3;
    } else if ((eF2B > eF2F * 1.15 || eF1L > eF1H * 1.25) && mouthOpen < 0.64) {
      nextIdx = 2;
    } else {
      nextIdx = 4;
    }
    if (nextIdx !== mouthIdxCurr) {
      mouthIdxPrev = mouthIdxCurr;
      mouthIdxCurr = nextIdx;
      mouthFrameMix = 0.0;
    }
  }
  const targetActive = (mouthIdxCurr > 0 || (mouthIdxPrev > 0 && mouthFrameMix < 0.92)) ? 1.0 : 0.0;
  mouthActive += (targetActive - mouthActive) * Math.min(1, dt * 28.0);
}

function shouldRunLoop() {
  return Boolean(
    isInitialized && renderer && scene && camera &&
    dockEl && dockEl.classList.contains("open") &&
    !document.hidden
  );
}

function stopLoop() {
  if (rafId) {
    cancelAnimationFrame(rafId);
    rafId = 0;
  }
}

function startLoop() {
  if (!shouldRunLoop()) {
    stopLoop();
    return;
  }
  if (rafId) return;
  // Reset clock delta so resuming from closed or hidden tab never causes a large dt spike
  if (clock) clock.getDelta();
  const tick = () => {
    if (!shouldRunLoop()) {
      rafId = 0;
      return;
    }
    rafId = requestAnimationFrame(tick);

    const dt = Math.min(0.05, clock.getDelta());
    const t = clock.elapsedTime;
    updateAudioAmplitude(dt);

    if (exprCrossfade < 1.0) exprCrossfade = Math.min(1.0, exprCrossfade + dt * 4.4);
    if (petHighlightTimer > 0) {
      petHighlightTimer = Math.max(0, petHighlightTimer - dt);
      if (petHighlightTimer <= 0 && isPetting) {
        isPetting = false;
        if (stageEl) stageEl.classList.remove("petting");
      }
    }
    if (exprIdleTimer > 0 && !isPetting && !isSpeaking) {
      exprIdleTimer -= dt;
      if (exprIdleTimer <= 0 && activeExpr.idx !== 0) applyExpressionObj(RINNE_100_EXPRESSIONS[0], false);
    }

    if (t >= nextBlinkAt && blinkPhase === 0) blinkPhase = 0.001;
    if (blinkPhase > 0) {
      blinkPhase += dt * 7.8;
      if (blinkPhase < 1.0) blinkVal = blinkPhase;
      else if (blinkPhase < 2.0) blinkVal = 2.0 - blinkPhase;
      else {
        blinkVal = 0;
        blinkPhase = 0;
        if (doubleBlinkPending) { doubleBlinkPending = false; nextBlinkAt = t + 0.14; }
        else { doubleBlinkPending = Math.random() < 0.18; nextBlinkAt = t + 2.4 + Math.random() * 3.2; }
      }
    }

    spGazeX.target = pointerNdc.x;
    spGazeY.target = pointerNdc.y;
    const gx = spGazeX.step(dt);
    const gy = spGazeY.step(dt);

    spEyeX.target = Math.max(-1, Math.min(1, pointerNdc.x * 0.92 + activeExpr.eyeX));
    spEyeY.target = Math.max(-1, Math.min(1, pointerNdc.y * 0.85 + activeExpr.eyeY));
    const ex = spEyeX.step(dt);
    const ey = spEyeY.step(dt);

    const speakNod = isSpeaking ? Math.sin(t * 7.2) * voiceEnergy * 0.035 : 0;
    const speakTilt = isSpeaking ? Math.sin(t * 3.1) * voiceEnergy * 0.018 : 0;
    const petLeanZ = isPetting ? Math.sin(t * 6.5) * 0.032 : 0;

    spHeadY.target = gx * 0.20 + activeExpr.turnY + Math.sin(t * 0.55) * 0.016;
    spHeadX.target = -gy * 0.12 + activeExpr.nodX + speakNod + (isPetting ? 0.055 : 0);
    spHeadZ.target = activeExpr.tiltZ + Math.sin(t * 0.85) * 0.010 + speakTilt + petLeanZ + gx * 0.025;
    spLeanZ.target = activeExpr.leanZ + (isPetting ? 0.07 : 0);

    const hy = spHeadY.step(dt);
    const hx = spHeadX.step(dt);
    const hz = spHeadZ.step(dt);
    const lz = spLeanZ.step(dt);

    spHairX.target = -spHeadY.vel * 0.32 - spHeadZ.vel * 1.15 + Math.sin(t * 1.35) * 0.14;
    spHairY.target = -spHeadX.vel * 0.25 + Math.cos(t * 1.65) * 0.08;
    const hairX = spHairX.step(dt);
    const hairY = spHairY.step(dt);

    spBangsLift.target = 0.0;
    spBangsSwing.target = -spHeadZ.vel * 0.25 + Math.sin(t * 1.25) * 0.015;
    spBangsPart.target = 0.0;
    let bangsLift = spBangsLift.step(dt);
    let bangsSwing = spBangsSwing.step(dt);
    let bangsPart = spBangsPart.step(dt);
    let effBangsFocusX = bangsFocusX;

    spBraidSwingX.target = -spHeadZ.vel * 0.72 + Math.sin(t * 1.45) * 0.04;
    spBraidLiftY.target = 0.0;
    let braidSwingX = spBraidSwingX.step(dt);
    let braidLiftY = spBraidLiftY.step(dt);

    spCloakRipple.target = 0.0;
    const cloakRipple = spCloakRipple.step(dt);

    spClaspGlow.target = hoverZone === "clasp" ? 0.58 : 0.0;
    let claspGlow = Math.max(0, spClaspGlow.step(dt));

    if (earBlushTimer > 0) earBlushTimer = Math.max(0, earBlushTimer - dt);

    spSquish.target = isPetting ? 0.58 + Math.sin(t * 8.5) * 0.14 : 0.0;
    const squish = spSquish.step(dt);
    spPokeX.target = 0.0;
    const pokeX = spPokeX.step(dt);
    spBlush.target = Math.min(
      1.0,
      activeExpr.blush
        + (isPetting ? 0.45 : 0)
        + (hoverZone === "cheek" ? 0.16 : 0)
        + (hoverZone === "ear" ? 0.38 : 0)
        + (earBlushTimer > 0 ? 0.55 : 0)
    );
    const blush = spBlush.step(dt);

    let effMouthOpen = mouthOpen;
    let effMouthWide = mouthWide;
    let effMouthRound = mouthRound;
    let effMouthIdxPrev = mouthIdxPrev;
    let effMouthIdxCurr = mouthIdxCurr;
    let effMouthMix = mouthFrameMix;
    let effMouthActive = mouthActive;
    let effSpeaking = isSpeaking ? 1.0 : 0.0;
    let effEx = ex;
    let effEy = ey;
    if (testPoseOverride) {
      if (typeof testPoseOverride.eyeX === "number") effEx = testPoseOverride.eyeX;
      if (typeof testPoseOverride.eyeY === "number") effEy = testPoseOverride.eyeY;
      if (typeof testPoseOverride.mouthIdx === "number") {
        effMouthIdxPrev = testPoseOverride.mouthIdx;
        effMouthIdxCurr = testPoseOverride.mouthIdx;
        effMouthMix = 1.0;
        effMouthActive = testPoseOverride.mouthIdx > 0 ? 1.0 : 0.0;
      }
      if (typeof testPoseOverride.mouthOpen === "number") effMouthOpen = testPoseOverride.mouthOpen;
      if (typeof testPoseOverride.speaking === "number") effSpeaking = testPoseOverride.speaking;
      if (typeof testPoseOverride.bangsLift === "number") bangsLift = testPoseOverride.bangsLift;
      if (typeof testPoseOverride.bangsSwing === "number") bangsSwing = testPoseOverride.bangsSwing;
      if (typeof testPoseOverride.bangsPart === "number") bangsPart = testPoseOverride.bangsPart;
      if (typeof testPoseOverride.bangsFocusX === "number") effBangsFocusX = testPoseOverride.bangsFocusX;
      if (typeof testPoseOverride.braidSwingX === "number") braidSwingX = testPoseOverride.braidSwingX;
      if (typeof testPoseOverride.braidLiftY === "number") braidLiftY = testPoseOverride.braidLiftY;
      if (typeof testPoseOverride.claspGlow === "number") claspGlow = testPoseOverride.claspGlow;
    }

    stepSnowField(snowBackPoints, dt, t, 0.12);
    stepSnowField(snowFrontPoints, dt, t, 0.17);

    if (activeMode === "builtin" && builtinRig) {
      const bSpd = activeExpr.breathSpd || 1.65;
      const breath = Math.sin(t * bSpd) * 0.8 + Math.sin(t * bSpd * 0.5) * 0.2;

      // Layer 1: Background ALWAYS 100.00% straight & upright!
      builtinRig.bgMesh.visible = !isWidgetMode;
      builtinRig.bgMesh.rotation.set(0, 0, 0);
      builtinRig.bgMesh.position.x = -gx * 0.048;
      builtinRig.bgMesh.position.y = -gy * 0.032;

      // Layer 2: Multi-layer Live2D character group (Base + Bangs + Braid move in exact lockstep!)
      builtinRig.charMesh.position.x = gx * 0.038;
      builtinRig.charMesh.position.y = -0.02 + breath * 0.011;
      builtinRig.charMesh.position.z = 0.04 + lz;
      builtinRig.charMesh.rotation.y = hy * 0.55;
      builtinRig.charMesh.rotation.x = hx * 0.42;
      builtinRig.charMesh.rotation.z = hz * 0.22;

      const u = builtinRig.uniforms;
      u.uTime.value = t;
      u.uTexPrev.value = builtinRig.textures[prevFaceKey] || builtinRig.textures.calm_smirk;
      u.uTexCurr.value = builtinRig.textures[currFaceKey] || builtinRig.textures.calm_smirk;
      u.uExprMix.value = exprCrossfade;
      u.uBlink.value = (!CLOSED_EYE_FACES.has(currFaceKey) && !isPetting) ? blinkVal : 0.0;

      const targetEyeW = isPetting ? 0.0 : (OPEN_EYE_WEIGHT[currFaceKey] ?? 0.8);
      builtinRig.curEyeTrackW += (targetEyeW - builtinRig.curEyeTrackW) * Math.min(1, dt * 10);
      u.uEyeTrackW.value = builtinRig.curEyeTrackW;
      // Asymmetric vertical clamp: looking down stays safely inside lower sclera without touching upper eyelashes!
      const eyeOffX = effEx * 0.0085;
      const eyeOffY = effEy < 0 ? (effEy * 0.0028) : (effEy * 0.0048);
      u.uEyeOffset.value.set(eyeOffX, eyeOffY);
      u.uHairSway.value.set(hairX, hairY);
      u.uBangsLift.value = bangsLift;
      u.uBangsSwing.value = bangsSwing;
      u.uBangsPart.value = bangsPart;
      u.uBangsFocusX.value = effBangsFocusX;
      u.uBraidSwing.value.set(braidSwingX, braidLiftY);
      u.uCloakUv.value.set(cloakUv.x, cloakUv.y);
      u.uCloakRipple.value = cloakRipple;
      u.uClaspGlow.value = claspGlow;
      u.uBlush.value = blush;
      u.uMouthIdxPrev.value = effMouthIdxPrev;
      u.uMouthIdxCurr.value = effMouthIdxCurr;
      u.uMouthMix.value = effMouthMix;
      u.uMouthActive.value = effMouthActive;
      u.uMouthOpen.value = effMouthOpen;
      const mPrev = FACE_MOUTH_MODE[prevFaceKey] ?? 0.0;
      const mCurr = FACE_MOUTH_MODE[currFaceKey] ?? 0.0;
      u.uMouthMode.value = mPrev + (mCurr - mPrev) * exprCrossfade;
      u.uSpeaking.value = effSpeaking;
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
      if (lookTargetObj) lookTargetObj.position.set(gx * 0.95, camera.position.y + 0.04 + gy * 0.55, 1.6);
      if (hum) {
        const head = hum.getNormalizedBoneNode("head");
        const spine = hum.getNormalizedBoneNode("spine");
        if (head) { head.rotation.y = hy * 1.2; head.rotation.x = hx * 1.1; head.rotation.z = hz * 1.1; }
        if (spine) spine.rotation.x = Math.sin(t * 1.7) * 0.016;
      }
      const em = currentVrm.expressionManager;
      if (em) {
        em.setValue("blink", isPetting ? 0.95 : blinkVal);
        // Full 5-viseme formant lip-sync for custom VRM models
        const vAa = Math.min(0.92, effMouthOpen * (1.0 - effMouthRound * 0.45) * (1.0 - effMouthWide * 0.35));
        const vIh = Math.min(0.85, effMouthOpen * effMouthWide * 0.92);
        const vEe = Math.min(0.75, effMouthOpen * effMouthWide * 0.58);
        const vOh = Math.min(0.85, effMouthOpen * effMouthRound * 0.88);
        const vOu = Math.min(0.75, effMouthOpen * effMouthRound * 0.52);
        try { em.setValue("aa", vAa); } catch { }
        try { em.setValue("ih", vIh); } catch { }
        try { em.setValue("ee", vEe); } catch { }
        try { em.setValue("oh", vOh); } catch { }
        try { em.setValue("ou", vOu); } catch { }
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
   4. Smart Dynamic Library Recommendations, AI Advisor, Expressions & Voice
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
  if (!pool.length) pool = RINNE_100_EXPRESSIONS.filter((e) => e.idx !== activeExpr.idx);
  return pool[Math.floor(Math.random() * pool.length)] || RINNE_100_EXPRESSIONS[0];
}

function _pickRand(arr) {
  return (Array.isArray(arr) && arr.length) ? arr[Math.floor(Math.random() * arr.length)] : null;
}

function formatDynamicTemplate(text) {
  let out = String(text || "");
  if (!out.includes("{")) return out;
  const ctx = libContext || {};
  const gRec = _pickRand(ctx.recent_games) || _pickRand(ctx.favorites);
  const gBack = _pickRand(ctx.backlog_gems) || gRec;
  const gUnfin = _pickRand(ctx.unfinished) || gRec;
  const gFav = _pickRand(ctx.favorites) || gRec;
  const gRetro = _pickRand(ctx.retro_gems) || gBack;
  const plat = (gRec && gRec.platform) || _pickRand(ctx.platforms) || "PC";
  const favGenre = _pickRand(ctx.top_genres) || "角色扮演";

  return out
    .replaceAll("{game}", (gRec && gRec.name) || "心爱的游戏")
    .replaceAll("{platform}", plat)
    .replaceAll("{count}", String(ctx.count || 1))
    .replaceAll("{hours}", String(ctx.hours || 1))
    .replaceAll("{backlog_game}", (gBack && gBack.name) || "心愿佳作")
    .replaceAll("{backlog_score}", String((gBack && gBack.score) || 88))
    .replaceAll("{backlog_plat}", (gBack && gBack.platform) || plat)
    .replaceAll("{unfinished_game}", (gUnfin && gUnfin.name) || "未完冒险")
    .replaceAll("{unfinished_hours}", String((gUnfin && gUnfin.hours) || 12))
    .replaceAll("{fav_game}", (gFav && gFav.name) || "本命大作")
    .replaceAll("{fav_hours}", String((gFav && gFav.hours) || 80))
    .replaceAll("{fav_genre}", favGenre)
    .replaceAll("{retro_game}", (gRetro && gRetro.name) || "经典老游")
    .replaceAll("{retro_sub}", (gRetro && (gRetro.sub_platform || gRetro.platform)) || "复古主机");
}

function _todayLocalYmd() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function _isDynamicEntryValid(item, isLiveAiQueue = false) {
  if (!item || (!item.zh && !item.ja)) return false;
  const nowSec = Date.now() / 1000;
  if (item.expires_at && Number(item.expires_at) > 0 && nowSec >= Number(item.expires_at)) {
    return false;
  }
  if (isLiveAiQueue) {
    if (item._fetchedAt && (Date.now() - Number(item._fetchedAt)) > 4 * 3600 * 1000) {
      return false;
    }
    if (item.generated_day && item.generated_day !== _todayLocalYmd()) {
      return false;
    }
  }
  return true;
}

function _canFillTemplateLine(item) {
  if (!item) return false;
  const txt = `${item.zh || ""} ${item.ja || ""}`;
  if (!txt.includes("{")) return true;
  const ctx = libContext || {};
  const count = Number(ctx.count || 0);
  if (count <= 0) return false;
  if (txt.includes("{backlog_") && !(Array.isArray(ctx.backlog_gems) && ctx.backlog_gems.length)) return false;
  if (txt.includes("{unfinished_") && !(Array.isArray(ctx.unfinished) && ctx.unfinished.length)) return false;
  if ((txt.includes("{fav_game}") || txt.includes("{fav_hours}")) && !(Array.isArray(ctx.favorites) && ctx.favorites.length)) return false;
  if (txt.includes("{fav_genre}") && !(Array.isArray(ctx.top_genres) && ctx.top_genres.length)) return false;
  if (txt.includes("{retro_") && !(Array.isArray(ctx.retro_gems) && ctx.retro_gems.length)) return false;
  if (txt.includes("{game}") && !(Array.isArray(ctx.recent_games) && ctx.recent_games.length) && !(Array.isArray(ctx.favorites) && ctx.favorites.length)) return false;
  if (txt.includes("{hours}") && Number(ctx.hours || 0) <= 0) return false;
  return true;
}

function pickNextLine(preferredCat = "") {
  // Always drop expired in-memory AI lines & expired pre-baked dynamic pool lines before selecting
  if (aiLineQueue.length > 0) {
    aiLineQueue = aiLineQueue.filter((x) => _isDynamicEntryValid(x, true));
  }
  if (bakedDynamicPool.length > 0) {
    bakedDynamicPool = bakedDynamicPool.filter((x) => _isDynamicEntryValid(x, false));
  }
  if (Date.now() - lastDynamicPoolSyncAt > 10 * 60 * 1000) {
    refreshBakedDynamicPool();
  }

  // 1. When AI Mode is ON, prioritize fresh grounded AI game introductions / advice / live news (~45%)
  if (!preferredCat && aiMode && aiLineQueue.length > 0 && Math.random() < 0.45) {
    const aiItem = aiLineQueue.shift();
    if (aiItem && aiItem.zh) return aiItem;
  }

  let pool = allLines;
  if (preferredCat) {
    if (preferredCat.startsWith("zone:")) {
      const zKey = preferredCat.slice(5);
      const idSet = ZONE_LINE_IDS[zKey];
      const zPool = idSet ? allLines.filter((x) => idSet.has(x.id)) : [];
      if (zPool.length) {
        pool = zPool;
      } else {
        const fbCat = (zKey === "bangs" || zKey === "braid") ? "touch_braid"
          : (zKey === "ear" || zKey === "mouth") ? "touch_cheek"
          : (zKey === "clasp" || zKey === "cloak" || zKey === "hand") ? "touch_hand"
          : "banter";
        const fbPool = allLines.filter((x) => x.cat === fbCat);
        if (fbPool.length) pool = fbPool;
      }
    } else {
      const catPool = allLines.filter((x) => x.cat === preferredCat);
      if (catPool.length) pool = catPool;
    }
  } else {
    // 2. Smart natural weighting (~32%) toward dynamic personalized game recommendations & library observations!
    // Prefer ALREADY-BAKED dynamic lines (0ms instant locked voice!) when available!
    const hasRichLib = (libContext && libContext.count >= 5);
    if (hasRichLib && Math.random() < 0.32) {
      const freshBaked = bakedDynamicPool.filter((x) => !usedLineIds.has(x.id));
      if (freshBaked.length) {
        const chosenB = freshBaked[Math.floor(Math.random() * freshBaked.length)];
        usedLineIds.add(chosenB.id);
        return chosenB;
      }
      const dynPool = allLines.filter((x) => (x.cat === "recommend" || x.cat === "library") && _canFillTemplateLine(x));
      if (dynPool.length) {
        pool = dynPool;
      } else {
        const staticGen = allLines.filter((x) => !String(x.cat || "").startsWith("touch_") && x.cat !== "recommend" && x.cat !== "library" && !String(x.zh || "").includes("{"));
        if (staticGen.length) pool = staticGen;
      }
    } else {
      const genPool = allLines.filter((x) => !String(x.cat || "").startsWith("touch_") && x.cat !== "recommend" && x.cat !== "library" && !String(x.zh || "").includes("{"));
      if (genPool.length) pool = genPool;
    }
  }

  if (!pool.length) {
    return { id: "fallback", zh: "窗外的雪落得真安静，今天想聊点什么？", ja: "外の雪、すごく静かだね。今日は何の話をしようか？", mood: "smile" };
  }
  let fresh = pool.filter((x) => !usedLineIds.has(x.id));
  if (!fresh.length) {
    pool.forEach((x) => usedLineIds.delete(x.id));
    fresh = pool;
  }
  const chosen = fresh[Math.floor(Math.random() * fresh.length)];
  usedLineIds.add(chosen.id);
  return { ...chosen, zh: formatDynamicTemplate(chosen.zh), ja: formatDynamicTemplate(chosen.ja) };
}

function _resetLipSyncState(immediate = false) {
  voiceEnergy = 0;
  mouthOpen = 0;
  mouthWide = 0;
  mouthRound = 0;
  mouthSib = 0;
  lipStepAccum = 0;
  rollingPeakRms = 0.12;
  activeLipTrack = null;
  if (immediate) {
    mouthActive = 0;
    mouthIdxPrev = 0;
    mouthIdxCurr = 0;
    mouthFrameMix = 1.0;
    if (builtinRig && builtinRig.uniforms) {
      const u = builtinRig.uniforms;
      u.uMouthActive.value = 0;
      u.uMouthOpen.value = 0;
      u.uMouthIdxPrev.value = 0;
      u.uMouthIdxCurr.value = 0;
      u.uMouthMix.value = 1.0;
      u.uSpeaking.value = 0;
    }
  }
}

function stopCurrentVoice(immediateLipReset = true) {
  voicePlaySeq += 1;
  if (audioFetchCtrl) { try { audioFetchCtrl.abort(); } catch { } audioFetchCtrl = null; }
  if (currentAudio) {
    try { currentAudio.pause(); currentAudio.currentTime = 0; } catch { }
  }
  isSpeaking = false;
  _resetLipSyncState(Boolean(immediateLipReset));
  auditioningPresetId = "";
  if (dotEl) dotEl.classList.remove("speaking");
  _updateAuditionBtnStates();
}

function ensureAudioElementAndAnalyser() {
  if (!currentAudio) {
    currentAudio = new Audio();
    currentAudio.preload = "auto";
    const onStop = () => {
      isSpeaking = false;
      lastSpeechEndedAt = performance.now();
      _resetLipSyncState(false);
      auditioningPresetId = "";
      if (dotEl) dotEl.classList.remove("speaking");
      _updateAuditionBtnStates();
    };
    currentAudio.addEventListener("ended", onStop);
    currentAudio.addEventListener("error", onStop);
  }
  if (!audioCtx) {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        audioCtx = new AC();
        const src = audioCtx.createMediaElementSource(currentAudio);
        audioAnalyser = audioCtx.createAnalyser();
        audioAnalyser.fftSize = 1024;
        audioAnalyser.smoothingTimeConstant = 0.08;
        audioDataArr = new Uint8Array(audioAnalyser.fftSize);
        audioFreqArr = new Uint8Array(audioAnalyser.frequencyBinCount);
        src.connect(audioAnalyser);
        audioAnalyser.connect(audioCtx.destination);
      }
    } catch { }
  }
  if (audioCtx && audioCtx.state === "suspended") {
    return audioCtx.resume().catch(() => { });
  }
  return Promise.resolve();
}

async function speakLineVoice(lineObj, presetOverride = "", forcePlay = false, isAudition = false) {
  stopCurrentVoice(true);
  if ((!voiceEnabled && !forcePlay) || !lineObj) return;
  const lang = voiceLang === "ja" ? "ja" : "zh";
  const text = (lang === "ja" ? lineObj.ja : lineObj.zh) || lineObj.zh || "";
  const mood = lineObj.mood || "warm";
  const effPreset = presetOverride || voicePreset;
  if (!text.trim()) return;

  const mySeq = voicePlaySeq;
  const cacheKey = `${effPreset}|${lang}|${lineObj.id || ""}|${isAudition ? "aud" : "dlg"}|${text}`;
  const ctrl = new AbortController();
  audioFetchCtrl = ctrl;
  if (presetOverride) {
    auditioningPresetId = presetOverride;
    _updateAuditionBtnStates();
  }

  try {
    let blobUrl = ttsBlobCache.get(cacheKey);
    let rawArrayBuf = null;
    if (blobUrl) {
      // Refresh LRU position on hit
      ttsBlobCache.delete(cacheKey);
      ttsBlobCache.set(cacheKey, blobUrl);
    } else {
      const resp = await fetch("/api/rinne/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          lang,
          mood,
          preset: effPreset,
          line_id: lineObj.id ?? null,
          audition: Boolean(isAudition),
        }),
        signal: ctrl.signal,
      });
      if (mySeq !== voicePlaySeq || ctrl.signal.aborted || resp.status !== 200) {
        if (mySeq === voicePlaySeq) {
          auditioningPresetId = "";
          _updateAuditionBtnStates();
        }
        return;
      }
      const blob = await resp.blob();
      if (mySeq !== voicePlaySeq || ctrl.signal.aborted || !blob || blob.size < 400) {
        if (mySeq === voicePlaySeq) {
          auditioningPresetId = "";
          _updateAuditionBtnStates();
        }
        return;
      }
      try { rawArrayBuf = await blob.arrayBuffer(); } catch { rawArrayBuf = null; }
      blobUrl = URL.createObjectURL(blob);
      if (ttsBlobCache.size >= 60) {
        for (const [oldKey, oldUrl] of ttsBlobCache.entries()) {
          if (currentAudio && currentAudio.src === oldUrl) continue;
          ttsBlobCache.delete(oldKey);
          ttsLipTrackCache.delete(oldKey);
          try { URL.revokeObjectURL(oldUrl); } catch { }
          break;
        }
      }
      ttsBlobCache.set(cacheKey, blobUrl);
    }
    if (mySeq !== voicePlaySeq || ctrl.signal.aborted) return;
    await ensureAudioElementAndAnalyser();
    if (mySeq !== voicePlaySeq || ctrl.signal.aborted) return;

    // Pre-analyze exact audio formant/syllable timeline (<2ms) with 60ms ceiling so playback never stalls
    let lipTrack = ttsLipTrackCache.get(cacheKey) || null;
    if (!lipTrack) {
      if (!rawArrayBuf && blobUrl) {
        try { rawArrayBuf = await fetch(blobUrl).then((r) => r.arrayBuffer()); } catch { rawArrayBuf = null; }
      }
      if (rawArrayBuf) {
        const trackProm = _buildLipSyncTrackFromArrayBuffer(rawArrayBuf).then((tr) => {
          if (tr) {
            ttsLipTrackCache.set(cacheKey, tr);
            if (mySeq === voicePlaySeq && isSpeaking) activeLipTrack = tr;
          }
          return tr;
        });
        lipTrack = await Promise.race([trackProm, new Promise((r) => setTimeout(() => r(null), 65))]);
      }
    }
    if (mySeq !== voicePlaySeq || ctrl.signal.aborted) return;

    activeLipTrack = lipTrack;
    currentAudio.src = blobUrl;
    isSpeaking = true;
    if (dotEl) dotEl.classList.add("speaking");
    await currentAudio.play().catch(() => {
      if (mySeq !== voicePlaySeq) return;
      isSpeaking = false;
      _resetLipSyncState(true);
      auditioningPresetId = "";
      if (dotEl) dotEl.classList.remove("speaking");
      _updateAuditionBtnStates();
    });
  } catch {
    if (mySeq !== voicePlaySeq) return;
    isSpeaking = false;
    _resetLipSyncState(true);
    auditioningPresetId = "";
    if (dotEl) dotEl.classList.remove("speaking");
    _updateAuditionBtnStates();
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
  const holdMs = Math.max(5000, Math.min(10500, (lineObj.zh || "").length * 145 + 2600));
  speechTimer = setTimeout(() => {
    if (speechEl && !isSpeaking) speechEl.classList.remove("show");
    else if (speechEl) speechTimer = setTimeout(() => speechEl && speechEl.classList.remove("show"), 2800);
  }, holdMs);
}

const _RINNE_TOUCH_ZONES = new Set(["headpat", "bangs", "braid", "cheek", "ear", "eyes", "mouth", "clasp", "hand", "cloak"]);
let _rinneLangSyncedOnce = false;
let _rinneZonesSyncedOnce = false;

function _recordRinneLangHeard(lang) {
  if (typeof window.gcRecordEvent !== "function") return;
  const code = lang === "ja" ? "ja" : "zh";
  try {
    const raw = JSON.parse(localStorage.getItem("gc_rinne_langs_heard") || "[]");
    const set = new Set(Array.isArray(raw) ? raw : []);
    const prevSz = set.size;
    set.add(code);
    if (set.size !== prevSz || (!_rinneLangSyncedOnce && set.size > 0)) {
      _rinneLangSyncedOnce = true;
      localStorage.setItem("gc_rinne_langs_heard", JSON.stringify([...set]));
      window.gcRecordEvent("rinne_langs_count", set.size);
    }
  } catch { }
}

function _recordRinneInteraction(zone = "") {
  if (typeof window.gcRecordEvent !== "function") return;
  window.gcRecordEvent("rinne_talks", 1);
  if (zone === "headpat") window.gcRecordEvent("rinne_headpats", 1);
  else if (zone === "bangs" || zone === "braid") window.gcRecordEvent("rinne_hair_touches", 1);
  else if (zone === "cheek" || zone === "ear" || zone === "cloak") window.gcRecordEvent("rinne_shy_touches", 1);
  else if (zone === "clasp") window.gcRecordEvent("rinne_clasp_touches", 1);

  if (_RINNE_TOUCH_ZONES.has(zone)) {
    try {
      const raw = JSON.parse(localStorage.getItem("gc_rinne_zones_touched") || "[]");
      const set = new Set(Array.isArray(raw) ? raw : []);
      const prevSz = set.size;
      set.add(zone);
      if (set.size !== prevSz || (!_rinneZonesSyncedOnce && set.size > 0)) {
        _rinneZonesSyncedOnce = true;
        localStorage.setItem("gc_rinne_zones_touched", JSON.stringify([...set]));
        window.gcRecordEvent("rinne_zones_count", set.size);
      }
    } catch { }
  }
}

function _canTriggerHoverDialogue(now, lastZoneAt) {
  if (isSpeaking) return false;
  if (lastSpeechEndedAt && now - lastSpeechEndedAt < 3000) return false;
  if (lastTouchDialogueAt && now - lastTouchDialogueAt < 9000) return false;
  if (lastZoneAt && now - lastZoneAt < 13000) return false;
  return true;
}

function _canTriggerClickDialogue(now) {
  if (isSpeaking) return false;
  if (lastSpeechEndedAt && now - lastSpeechEndedAt < 1500) return false;
  if (lastTouchDialogueAt && now - lastTouchDialogueAt < 3200) return false;
  return true;
}

function triggerDialogue(lineObj, exprOverride = null, speakAudio = true) {
  lastTouchDialogueAt = performance.now();
  petStrokeAccum = 0;
  bangsStrokeAccum = 0;
  braidSwingAccum = 0;
  cloakStrokeAccum = 0;
  claspStrokeAccum = 0;
  handStrokeAccum = 0;
  cheekStrokeAccum = 0;
  earStrokeAccum = 0;
  const expr = exprOverride || pickExpressionForMood(lineObj.mood);
  applyExpressionObj(expr, true);
  showSubtitle(lineObj);
  if (speakAudio) {
    speakLineVoice(lineObj);
    if (voiceEnabled) _recordRinneLangHeard(voiceLang);
  }

  if (aiMode) {
    aiInteractionsSinceFetch++;
    const elapsed = Date.now() - lastAiFetchAt;
    if ((aiLineQueue.length <= 2 && aiInteractionsSinceFetch >= 5) || elapsed > 10 * 60 * 1000) {
      prefetchSilentAiLines();
    }
  }
}

function prefetchSilentAiLines() {
  if (!aiMode || aiFetchInFlight) return;
  aiFetchInFlight = true;
  aiInteractionsSinceFetch = 0;
  lastAiFetchAt = Date.now();
  fetch("/api/rinne/ai-lines", { method: "POST" })
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data && Array.isArray(data.lines) && data.lines.length) {
        const fetchedAt = Date.now();
        const todayYmd = _todayLocalYmd();
        aiLineQueue = aiLineQueue.filter((x) => _isDynamicEntryValid(x, true));
        for (const item of data.lines) {
          if (item && item.zh) {
            aiLineQueue.push({
              ...item,
              _fetchedAt: fetchedAt,
              generated_day: item.generated_day || todayYmd,
              expires_at: item.expires_at || (fetchedAt / 1000 + 24 * 3600),
            });
          }
        }
        if (aiLineQueue.length > 18) aiLineQueue = aiLineQueue.slice(-18);
      }
    })
    .catch(() => { })
    .finally(() => { aiFetchInFlight = false; });
}

async function ensurePersonaDataLoaded() {
  try {
    const st = await fetch("/api/rinne/state").then((r) => r.json());
    if (st && st.ok) {
      rinneUnlocked = Boolean(st.unlocked);
      rinneEnabled = st.enabled !== false;
      voiceEnabled = Boolean(st.voice_enabled);
      voiceLang = st.voice_lang === "ja" ? "ja" : "zh";
      if (st.voice_preset) voicePreset = st.voice_preset;
      aiMode = Boolean(st.ai_mode);
      hasAiKey = Boolean(st.has_ai_key);
      if (st.context) libContext = st.context;
      _syncGlobalEntryVisibility();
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

  if (aiMode && aiLineQueue.length === 0) {
    setTimeout(() => prefetchSilentAiLines(), 2400);
  }
  refreshBakedDynamicPool();
}

async function refreshBakedDynamicPool() {
  lastDynamicPoolSyncAt = Date.now();
  try {
    const res = await fetch(`/api/rinne/dynamic-pool?lang=${encodeURIComponent(voiceLang)}`).then((r) => r.json());
    if (res && Array.isArray(res.lines)) {
      bakedDynamicPool = res.lines.filter((x) => _isDynamicEntryValid(x, false));
    }
  } catch { }
}

async function loadVoicePresetsList() {
  try {
    const res = await fetch("/api/rinne/voices").then((r) => r.json());
    if (res && res.ok) {
      voicePresetsMeta = res;
      if (res.current) voicePreset = res.current;
      renderVoicePresetsDrawer();
    }
  } catch { }
}

function _updateAuditionBtnStates() {
  const listEl = document.getElementById("s3dVoiceList");
  if (!listEl) return;
  listEl.querySelectorAll(".s3d-voice-play-btn").forEach((btn) => {
    const pid = btn.dataset.preset || "";
    const active = auditioningPresetId && auditioningPresetId === pid;
    btn.textContent = active ? "⏹ 停止" : "▶ 试听";
    btn.classList.toggle("active", active);
  });
}

function renderVoicePresetsDrawer() {
  renderVoicePackPanel();
  if (typeof clampDockToViewport === "function") requestAnimationFrame(clampDockToViewport);
}

function renderVoicePackPanel() {
  const panel = document.getElementById("s3dVoicePackPanel");
  if (!panel || !voicePresetsMeta || !voicePresetsMeta.voice_pack) return;
  const vp = voicePresetsMeta.voice_pack;
  const hw = vp.hardware || {};
  const pk = vp.pack || {};
  const wk = vp.worker || {};
  const canLocal = Boolean(hw.can_local_clone != null ? hw.can_local_clone : hw.ready);
  const envInstalled = Boolean(hw.env_installed != null ? hw.env_installed : hw.ready);
  const modelDownloaded = Boolean(hw.model_downloaded);
  const ready = Boolean(hw.ready != null ? hw.ready : (canLocal && envInstalled));
  const idleOn = vp.idle_bake_enabled !== false;
  const availModels = Array.isArray(hw.available_models) ? hw.available_models : [];
  const selectedModel = availModels.find((m) => m && m.selected);
  const activeTier = (hw.tier && hw.tier !== "static_only")
    ? String(hw.tier)
    : ((selectedModel && selectedModel.id) ? String(selectedModel.id) : "0.6B");

  let badge = "✨ 凛音专属声线已就绪";
  if (canLocal) {
    if (ready && modelDownloaded) {
      badge = `🟢 本地专属语音就绪 · ${_esc(hw.gpu_name || activeTier)} (${_esc(activeTier)})`;
    } else if (envInstalled) {
      badge = `📦 环境已就绪 · 待下载 ${_esc(activeTier)} 模型`;
    } else {
      badge = `⚡ 检测到 ${_esc(hw.gpu_name || "NVIDIA 独显")} · 一键自动配环境与模型`;
    }
  }

  const aiSubTxt = (pk.dynamic_ai_count || 0) > 0 ? `（含 AI 实时 ${Number(pk.dynamic_ai_count)} 句）` : "";
  const expCnt = Number(pk.dynamic_expired_count || 0);
  const expSubTxt = expCnt > 0 ? ` · 待清理过期 ${expCnt} 条` : "";
  const statTxt = canLocal
    ? `有效专属语音：中 ${Number(pk.dynamic_zh_baked || 0)} 句 · 日 ${Number(pk.dynamic_ja_baked || 0)} 句${aiSubTxt}${expSubTxt}`
    : "配备 4 GB 以上 N 卡时，还可额外为你的游戏库作品生成专属语音";

  const vramTxt = (canLocal && wk.loaded && wk.vram_mb > 0) ? ` · 显存 ${Number(wk.vram_mb)} MB` : "";
  const pol = pk.policy || {};
  const aiNewsH = Number(pol.ai_news_ttl_hours || 24);
  const aiDefH = Number(pol.ai_ttl_hours || 48);

  const tierRowHtml = (canLocal && availModels.length > 0) ? `
    <div class="s3d-model-tiers" role="radiogroup" aria-label="本地语音模型档位">
      ${availModels.map((m) => {
        const tierId = String((m && m.id) || "");
        const tierLabel = (m && (m.short_label || m.label)) || (tierId === "1.7B" ? "1.7B 旗舰" : (tierId === "0.6B" ? "0.6B 轻量" : tierId));
        const dlRaw = m && m.download_gb;
        const dlNum = Number(dlRaw);
        const sizeTxt = (dlRaw != null && dlRaw !== "" && Number.isFinite(dlNum) && dlNum > 0)
          ? `~${Number.isInteger(dlNum) ? dlNum : dlNum.toFixed(1).replace(/\.0$/, "")}G`
          : (typeof dlRaw === "string" && dlRaw.trim() ? dlRaw.trim() : (tierId === "1.7B" ? "~4.2G" : "~1.8G"));
        const allowed = Boolean(m && m.allowed);
        const downloaded = Boolean(m && m.downloaded);
        const selected = Boolean((m && m.selected != null) ? m.selected : (tierId === activeTier));
        const minVramMb = Number((m && m.min_vram_mb) || 0);
        const minGb = minVramMb > 0 ? Math.ceil(minVramMb / 1024) : (tierId === "1.7B" ? 8 : 4);
        const tipTxt = allowed
          ? ((m && m.vram_hint) ? `${(m && m.desc) || tierLabel}（显存占用约 ${m.vram_hint}）` : ((m && m.desc) || tierLabel))
          : ((m && m.disabled_reason) || `需要 ≥ ${minGb} GB 显存`);
        const statusBadge = !allowed
          ? `<span class="s3d-tier-badge locked">🔒 需≥${minGb}G</span>`
          : (downloaded
            ? `<span class="s3d-tier-badge ok">✓ 已下载</span>`
            : `<span class="s3d-tier-badge pending">待下载</span>`);
        return `
          <button
            type="button"
            class="s3d-tier-btn ${selected ? "active" : ""} ${!allowed ? "locked" : ""}"
            data-tier="${_esc(tierId)}"
            data-tier-label="${_esc(tierLabel)}"
            role="radio"
            aria-checked="${selected ? "true" : "false"}"
            ${!allowed ? "disabled" : ""}
            title="${_esc(tipTxt)}"
          >
            <span class="s3d-tier-top">
              <span class="s3d-tier-name">${_esc(tierLabel)}</span>
              <span class="s3d-tier-size">${_esc(sizeTxt)}</span>
            </span>
            <span class="s3d-tier-meta">
              ${statusBadge}
              ${selected && allowed ? `<span class="s3d-tier-state">当前</span>` : ""}
            </span>
          </button>
        `;
      }).join("")}
    </div>
  ` : "";

  const isFullyReady = ready && modelDownloaded;
  const bakeBtnLabel = isFullyReady ? "✨ 为游戏库生成专属语音" : "✨ 一键配置并生成专属语音";
  const bakeBtnTitle = isFullyReady
    ? "先自动清理过期语音，再把你游戏库里的真实游戏名和推荐台词提前合成为凛音专属语音"
    : `一键自动完成：${!envInstalled ? "自动安装独立本地语音环境、" : ""}6 路并发下载当前所选 ${activeTier} 模型（右下角实时进度条），完成后自动为你游戏库里的作品生成凛音专属语音`;
  const dlBtnLabel = !envInstalled
    ? `⬇ 仅安装环境与模型 (${_esc(activeTier)})`
    : `⬇ 下载 ${_esc(activeTier)} 模型`;
  const dlBtnTitle = !envInstalled
    ? `自动安装独立本地语音环境并从 ModelScope 6 路并发高速下载 ${activeTier} 模型（右下角实时进度条）`
    : `从 ModelScope 6 路并发高速下载 ${activeTier} 本地语音模型（右下角实时进度条）`;

  panel.innerHTML = `
    <div class="s3d-vp-head">${badge}${vramTxt}</div>
    <div class="s3d-vp-stat">${statTxt}</div>
    ${canLocal ? `
      ${tierRowHtml}
      <div class="s3d-vp-ops">
        <button type="button" class="s3d-ico active" id="s3dBtnBakeDyn" title="${_esc(bakeBtnTitle)}">${bakeBtnLabel}</button>
        ${(!envInstalled || !modelDownloaded) ? `<button type="button" class="s3d-ico" id="s3dBtnDlModel" title="${_esc(dlBtnTitle)}">${dlBtnLabel}</button>` : ""}
        <button type="button" class="s3d-ico" id="s3dBtnPruneDyn" title="立即校验动态游戏库台词与 AI 实时语音，清理超时或与当前游戏库状态不再相符的过期语音">🔄 校验过期${expCnt > 0 ? ` (${expCnt})` : ""}</button>
        ${wk.loaded ? `<button type="button" class="s3d-ico" id="s3dBtnUnloadVram" title="立刻释放本地语音占用的显卡显存">🧹 释放显存</button>` : ""}
      </div>
      <div class="s3d-set-desc">会把常玩、收藏与待玩游戏提前合成语音；AI 台词 ${aiNewsH}–${aiDefH} 小时过期，游戏库状态变动（如待玩已开玩/已通关/时长大涨）会自动判定过期并清理重烤。</div>
      <div class="s3d-set-row" style="margin-top:4px">
        <span class="s3d-set-desc">电脑空闲时自动为游戏库新游戏生成语音并清理过期音频（玩游戏立刻暂停并释放显存）</span>
        <button type="button" class="s3d-switch ${idleOn ? "on" : ""}" id="s3dSwitchIdleBake" role="switch" aria-checked="${idleOn ? "true" : "false"}"></button>
      </div>
    ` : ""}
  `;

  panel.querySelectorAll(".s3d-tier-btn").forEach((tierBtn) => {
    tierBtn.addEventListener("click", async () => {
      if (tierBtn.disabled || tierBtn.classList.contains("active")) return;
      const tierId = tierBtn.dataset.tier || "";
      const tierLabel = tierBtn.dataset.tierLabel || tierId;
      if (!tierId) return;
      const allTierBtns = Array.from(panel.querySelectorAll(".s3d-tier-btn"));
      const prevDisabled = allTierBtns.map((b) => b.disabled);
      allTierBtns.forEach((b) => { b.disabled = true; });
      try {
        const r = await fetch("/api/rinne/voice-pack/select-model", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tier: tierId }),
        });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || `切换失败 (${r.status})`);
        if (j.voice_pack && voicePresetsMeta) {
          voicePresetsMeta.voice_pack = j.voice_pack;
          renderVoicePackPanel();
        } else {
          await loadVoicePresetsList();
        }
        if (typeof clampDockToViewport === "function") requestAnimationFrame(clampDockToViewport);
        if (typeof window.toast === "function") {
          const toastName = tierLabel.endsWith("模型") ? tierLabel : `${tierLabel}模型`;
          window.toast(`已切换至 ${toastName}`);
        }
      } catch (e) {
        allTierBtns.forEach((b, idx) => { b.disabled = prevDisabled[idx]; });
        if (typeof window.toast === "function") window.toast(e.message || "切换模型失败", true);
      }
    });
  });

  panel.querySelector("#s3dBtnDlModel")?.addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const oldTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "启动中...";
    try {
      const r = await fetch("/api/rinne/voice-pack/download-model", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tier: activeTier }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || `启动失败 (${r.status})`);
      const attached = (j.task && typeof window.attachSubmittedTask === "function")
        ? window.attachSubmittedTask(j.task, true)
        : true;
      if (attached && typeof window.toast === "function") {
        window.toast(
          envInstalled
            ? `已开始 6 路并发下载 ${activeTier} 本地语音模型，可在右下角进度栏查看网速与剩余时间`
            : `已开始自动配置本地语音环境并下载 ${activeTier} 模型，可在右下角进度栏查看实时进度`
        );
      }
    } catch (e) {
      if (typeof window.toast === "function") window.toast(e.message || "下载失败", true);
    } finally {
      btn.disabled = false;
      btn.textContent = oldTxt;
    }
  });

  panel.querySelector("#s3dBtnBakeDyn")?.addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    if (Number((libContext && libContext.count) || 0) === 0 && aiLineQueue.length === 0) {
      if (typeof window.toast === "function") window.toast("当前游戏库还是空的，添加或导入游戏后再为你生成专属游戏库语音哦", true);
      return;
    }
    const oldTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "提交中...";
    try {
      const r = await fetch("/api/rinne/voice-pack/bake-dynamic", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ langs: [voiceLang], max_new: 16 }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || `启动失败 (${r.status})`);
      const attached = (j.task && typeof window.attachSubmittedTask === "function")
        ? window.attachSubmittedTask(j.task, true)
        : true;
      if (attached && typeof window.toast === "function") {
        window.toast(
          isFullyReady
            ? "正在后台为你游戏库里的作品生成凛音专属语音，完成后自动生效"
            : "已启动一键配置与专属语音生成任务，可在右下角进度栏查看安装、下载与合成进度"
        );
      }
    } catch (e) {
      if (typeof window.toast === "function") window.toast(e.message || "启动失败", true);
    } finally {
      btn.disabled = false;
      btn.textContent = oldTxt;
    }
  });

  panel.querySelector("#s3dBtnPruneDyn")?.addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const oldTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "校验中...";
    try {
      const r = await fetch("/api/rinne/voice-pack/prune", { method: "POST" });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || `校验失败 (${r.status})`);
      const pr = j.pruned || {};
      const rem = Number(pr.removed_entries || 0);
      const delF = Number(pr.deleted_files || 0);
      const val = Number(pr.valid_entries || 0);
      if (j.voice_pack && voicePresetsMeta) {
        voicePresetsMeta.voice_pack = j.voice_pack;
        renderVoicePackPanel();
      } else {
        loadVoicePresetsList();
      }
      refreshBakedDynamicPool();
      if (typeof window.toast === "function") {
        if (rem > 0 || delF > 0) {
          window.toast(`已清理 ${rem} 条过期专属语音（删除 ${delF} 个旧音频），当前保留 ${val} 条有效语音`);
        } else {
          window.toast(`校验完成：当前 ${val} 条专属语音均在有效期内且与游戏库一致`);
        }
      }
    } catch (e) {
      btn.disabled = false;
      btn.textContent = oldTxt;
      if (typeof window.toast === "function") window.toast(e.message || "校验失败", true);
    }
  });

  panel.querySelector("#s3dBtnUnloadVram")?.addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const oldTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "释放中...";
    try {
      const r = await fetch("/api/rinne/voice-pack/unload", { method: "POST" });
      if (!r.ok) throw new Error(`释放失败 (${r.status})`);
      const vpStatus = await r.json().catch(() => null);
      if (vpStatus && voicePresetsMeta) {
        voicePresetsMeta.voice_pack = vpStatus;
        renderVoicePackPanel();
      } else {
        loadVoicePresetsList();
      }
      if (typeof window.toast === "function") window.toast("已释放本地语音显存");
    } catch (e) {
      btn.disabled = false;
      btn.textContent = oldTxt;
      if (typeof window.toast === "function") window.toast(e.message || "释放显存失败", true);
    }
  });

  panel.querySelector("#s3dSwitchIdleBake")?.addEventListener("click", async (ev) => {
    const sw = ev.currentTarget;
    const next = !sw.classList.contains("on");
    sw.classList.toggle("on", next);
    sw.setAttribute("aria-checked", next ? "true" : "false");
    const ok = await persistRinneSetting({ idle_bake_enabled: next });
    if (ok) {
      if (voicePresetsMeta && voicePresetsMeta.voice_pack) {
        voicePresetsMeta.voice_pack.idle_bake_enabled = next;
      }
    } else {
      sw.classList.toggle("on", !next);
      sw.setAttribute("aria-checked", !next ? "true" : "false");
    }
  });
}

async function persistRinneSetting(patch) {
  try {
    const r = await fetch("/api/rinne/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    return Boolean(r && r.ok);
  } catch {
    return false;
  }
}

window.gcRefreshRinneVoicePack = () => {
  loadVoicePresetsList();
  refreshBakedDynamicPool();
};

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

function handleStagePointerDown(e) {
  if (!stageEl || document.hidden) return;
  // Only left mouse button (or touch primary contact) initiates petting / hair strokes
  if (e.pointerType === "mouse" && e.button !== 0) return;
  refreshStageRect();
  stagePointerDown = true;
  stageDragTotal = 0;
  suppressNextStageClick = false;
  lastPetX = e.clientX;
  lastPetY = e.clientY;
  lastPetAt = performance.now();
  try { stageEl.setPointerCapture(e.pointerId); } catch { }
}

function endStagePointer(e) {
  if (!stagePointerDown) return;
  stagePointerDown = false;
  if (stageDragTotal > 8) suppressNextStageClick = true;
  petStrokeAccum = 0;
  bangsStrokeAccum = 0;
  braidSwingAccum = 0;
  cloakStrokeAccum = 0;
  handStrokeAccum = 0;
  cheekStrokeAccum = 0;
  claspStrokeAccum = 0;
  earStrokeAccum = 0;
  if (stageEl) stageEl.classList.remove("petting");
  if (e && e.pointerId != null && stageEl) {
    try {
      if (stageEl.hasPointerCapture(e.pointerId)) stageEl.releasePointerCapture(e.pointerId);
    } catch { }
  }
}

function handleStagePointerMove(e) {
  if (!stageEl || document.hidden) return;
  const r = cachedStageRect || refreshStageRect();
  if (!r) return;
  const ux = (e.clientX - r.left) / Math.max(1, r.width);
  const uy = (e.clientY - r.top) / Math.max(1, r.height);
  const zone = detectHitZone(ux, uy);
  hoverZone = zone;
  stageEl.classList.toggle("zone-headpat", zone === "headpat" || zone === "bangs" || zone === "braid");
  stageEl.classList.toggle("zone-delicate", zone === "ear" || zone === "cheek" || zone === "clasp");

  // Require left mouse button pressed while moving (prevents accidental triggers on passive hover!)
  const primaryHeld = stagePointerDown && (e.pointerType !== "mouse" || (e.buttons & 1) === 1);
  if (!primaryHeld) {
    if (stagePointerDown) endStagePointer(e);
    return;
  }

  const now = performance.now();
  const dtMove = lastPetAt ? (now - lastPetAt) : 999;
  const dx = dtMove < 380 ? (e.clientX - lastPetX) : (e.movementX || 0);
  const dy = dtMove < 380 ? (e.clientY - lastPetY) : (e.movementY || 0);
  const dist = Math.hypot(dx, dy);
  stageDragTotal += dist;

  if (zone === "headpat") {
    if (dtMove < 380 && dist > 1.8 && dist < 72) {
      petStrokeAccum += dist;
      isPetting = true;
      petHighlightTimer = 0.65;
      stageEl.classList.add("petting");
      bangsFocusX = Math.max(0.32, Math.min(0.60, ux));
      spBangsSwing.impulse(Math.max(-1.6, Math.min(1.6, dx * 0.055)));
      spBangsLift.impulse(Math.max(-0.4, Math.min(1.2, -dy * 0.035 + 0.14)));
      spHeadZ.impulse(dx * 0.0045);
      spHairX.impulse(-dx * 0.028);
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
      if (petStrokeAccum > 160 && _canTriggerHoverDialogue(now, lastPetSpeakAt)) {
        petStrokeAccum = 0;
        lastPetSpeakAt = now;
        triggerDialogue(pickNextLine("touch_headpat"));
        _recordRinneInteraction("headpat");
      }
    }
  } else if (zone === "bangs") {
    // True articulated 2.5D bangs lift & parting over clean hand-drawn forehead!
    if (dist > 1.6 && dist < 80) {
      stageEl.classList.add("petting");
      bangsFocusX = Math.max(0.32, Math.min(0.60, ux));
      spBangsSwing.impulse(Math.max(-2.6, Math.min(2.6, dx * 0.095)));
      spBangsLift.impulse(Math.max(-0.6, Math.min(2.6, -dy * 0.10 + Math.abs(dx) * 0.038)));
      spBangsPart.impulse(Math.min(2.4, dist * 0.065));
      spHairX.impulse(-dx * 0.030);
      spHairY.impulse(-dy * 0.020);
      bangsStrokeAccum += dist;
      if (now - lastSparkAt > 280) {
        lastSparkAt = now;
        spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "✨", false);
      }
      if (bangsStrokeAccum > 175 && _canTriggerHoverDialogue(now, lastBangsSpeakAt)) {
        bangsStrokeAccum = 0;
        lastBangsSpeakAt = now;
        triggerDialogue(pickNextLine("zone:bangs"));
        _recordRinneInteraction("bangs");
      }
    }
  } else if (zone === "braid") {
    // True articulated side-braid pendulum flick & lift over spotless dark cloak!
    if (dist > 1.8 && dist < 80) {
      stageEl.classList.add("petting");
      spBraidSwingX.impulse(Math.max(-3.0, Math.min(3.0, dx * 0.11)));
      spBraidLiftY.impulse(Math.max(-0.6, Math.min(2.2, -dy * 0.065 + Math.abs(dx) * 0.035)));
      spHairX.impulse(Math.max(-1.2, Math.min(1.2, -dx * 0.035)));
      braidSwingAccum += dist;
      if (braidSwingAccum > 175 && _canTriggerHoverDialogue(now, lastBraidSpeakAt)) {
        braidSwingAccum = 0;
        lastBraidSpeakAt = now;
        spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "♪", false);
        triggerDialogue(pickNextLine("zone:braid"));
        _recordRinneInteraction("braid");
      }
    }
  } else if (zone === "cloak" && dist > 1.8 && dist < 75) {
    // Crisp, subtle cloth tug (no jelly wobble) + genuine shy/startled reaction!
    stageEl.classList.add("petting");
    cloakUv = { x: ux, y: 1.0 - uy };
    spCloakRipple.impulse(Math.min(0.45, dist * 0.014));
    spHeadZ.impulse(Math.max(-0.08, Math.min(0.08, -dx * 0.003)));
    spLeanZ.impulse(-0.025);
    cloakStrokeAccum += dist;
    if (now - lastSparkAt > 320) {
      lastSparkAt = now;
      spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "❄", false);
    }
    if (cloakStrokeAccum > 130 && _canTriggerHoverDialogue(now, lastCloakSpeakAt)) {
      cloakStrokeAccum = 0;
      lastCloakSpeakAt = now;
      earBlushTimer = Math.max(earBlushTimer, 2.8);
      spHeadZ.impulse(ux < 0.5 ? 0.22 : -0.22);
      const reactExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "pout");
      triggerDialogue(pickNextLine("zone:cloak"), reactExpr);
      _recordRinneInteraction("cloak");
    }
  } else if (zone === "clasp" && dist > 1.5 && dist < 70) {
    stageEl.classList.add("petting");
    spClaspGlow.impulse(Math.min(1.6, dist * 0.08));
    claspStrokeAccum += dist;
    if (now - lastSparkAt > 260) {
      lastSparkAt = now;
      spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "☾", false);
    }
    if (claspStrokeAccum > 100 && _canTriggerHoverDialogue(now, lastClaspSpeakAt)) {
      claspStrokeAccum = 0;
      lastClaspSpeakAt = now;
      spClaspGlow.impulse(3.8);
      triggerDialogue(pickNextLine("zone:clasp"));
      _recordRinneInteraction("clasp");
    }
  } else if (zone === "hand" && dist > 1.6 && dist < 75) {
    stageEl.classList.add("petting");
    spHeadZ.impulse(Math.max(-0.06, Math.min(0.06, dx * 0.0025)));
    handStrokeAccum += dist;
    if (now - lastSparkAt > 260) {
      lastSparkAt = now;
      spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "♡", true);
    }
    if (handStrokeAccum > 120 && _canTriggerHoverDialogue(now, lastHandSpeakAt)) {
      handStrokeAccum = 0;
      lastHandSpeakAt = now;
      earBlushTimer = Math.max(earBlushTimer, 2.4);
      const warmExpr = pickExpressionForMood(Math.random() < 0.6 ? "warm" : "shy");
      triggerDialogue(pickNextLine("zone:hand"), warmExpr);
      _recordRinneInteraction("hand");
    }
  } else if (zone === "cheek" && dist > 1.5 && dist < 70) {
    stageEl.classList.add("petting");
    pokeUv = { x: ux, y: uy };
    spPokeX.impulse(Math.max(-1.6, Math.min(1.6, dx * 0.08)));
    spHeadZ.impulse(Math.max(-0.08, Math.min(0.08, -dx * 0.004)));
    earBlushTimer = Math.max(earBlushTimer, 2.2);
    cheekStrokeAccum += dist;
    if (now - lastSparkAt > 280) {
      lastSparkAt = now;
      spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "✿", true);
    }
    if (cheekStrokeAccum > 115 && _canTriggerHoverDialogue(now, lastCheekSpeakAt)) {
      cheekStrokeAccum = 0;
      lastCheekSpeakAt = now;
      const shyExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "pout");
      triggerDialogue(pickNextLine("touch_cheek"), shyExpr);
      _recordRinneInteraction("cheek");
    }
  } else if (zone === "ear" && dist > 1.4 && dist < 70) {
    stageEl.classList.add("petting");
    earBlushTimer = Math.max(earBlushTimer, 3.8);
    spHeadZ.impulse(-0.12);
    earStrokeAccum += dist;
    if (now - lastSparkAt > 260) {
      lastSparkAt = now;
      spawnTouchSpark(e.clientX - r.left, e.clientY - r.top, "///", true);
    }
    if (earStrokeAccum > 95 && _canTriggerHoverDialogue(now, lastEarSpeakAt)) {
      earStrokeAccum = 0;
      lastEarSpeakAt = now;
      spHeadZ.impulse(-0.40);
      spHeadY.impulse(-0.20);
      const shyExpr = pickExpressionForMood("shy");
      triggerDialogue(pickNextLine("zone:ear"), shyExpr);
      _recordRinneInteraction("ear");
    }
  }

  lastPetX = e.clientX;
  lastPetY = e.clientY;
  lastPetAt = now;
}

function handleStageClick(e) {
  if (!stageEl) return;
  if (suppressNextStageClick) {
    suppressNextStageClick = false;
    return;
  }
  const r = refreshStageRect() || stageEl.getBoundingClientRect();
  const ux = (e.clientX - r.left) / Math.max(1, r.width);
  const uy = (e.clientY - r.top) / Math.max(1, r.height);
  const px = e.clientX - r.left;
  const py = e.clientY - r.top;
  const zone = detectHitZone(ux, uy);
  const nowClick = performance.now();
  const canSpeakNow = _canTriggerClickDialogue(nowClick);
  _recordRinneInteraction(zone || "");

  if (zone === "headpat") {
    isPetting = true;
    petHighlightTimer = 0.85;
    bangsFocusX = Math.max(0.32, Math.min(0.60, ux));
    spBangsLift.impulse(1.8);
    spBangsSwing.impulse((Math.random() - 0.5) * 1.6);
    spSquish.impulse(1.8);
    spHairX.impulse((Math.random() - 0.5) * 1.1);
    spawnTouchSpark(px, py, "♡", true);
    spawnTouchSpark(px + 12, py - 8, "✦", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("touch_headpat"));
    return;
  }
  if (zone === "bangs") {
    // Graceful articulated upward lift + parting revealing clean forehead underneath!
    bangsFocusX = Math.max(0.32, Math.min(0.60, ux));
    const outDir = ux < 0.48 ? -1 : 1;
    spBangsLift.impulse(4.8);
    spBangsPart.impulse(4.2);
    spBangsSwing.impulse(outDir * 2.4);
    spHairX.impulse(-outDir * 1.1);
    spHeadZ.impulse(-outDir * 0.14);
    spawnTouchSpark(px, py, "✨", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:bangs"));
    return;
  }
  if (zone === "ear") {
    // Sensitive ear touch: instant shy blush spike + tiny startled head-tilt away
    earBlushTimer = 4.2;
    spHeadZ.impulse(-0.46);
    spHeadY.impulse(-0.24);
    spSquish.impulse(0.95);
    spBraidSwingX.impulse(1.3);
    spawnTouchSpark(px, py, "♡", true);
    spawnTouchSpark(px + 10, py - 10, "///", true);
    const shyExpr = pickExpressionForMood("shy");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:ear"), shyExpr);
    return;
  }
  if (zone === "eyes") {
    // Forced playful double-blink + subtle lean back
    blinkPhase = 0.001;
    doubleBlinkPending = true;
    spLeanZ.impulse(-0.18);
    spHeadX.impulse(-0.14);
    spawnTouchSpark(px, py, "✦", false);
    const eyeExpr = pickExpressionForMood(Math.random() < 0.5 ? "tease" : "curious");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:eyes"), eyeExpr);
    return;
  }
  if (zone === "mouth") {
    pokeUv = { x: ux, y: uy };
    earBlushTimer = 2.6;
    spPokeX.impulse(2.8);
    spHeadZ.impulse(0.22);
    spawnTouchSpark(px, py, "✿", true);
    const shyExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "smirk");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:mouth"), shyExpr);
    return;
  }
  if (zone === "cheek") {
    pokeUv = { x: ux, y: uy };
    const dir = ux < 0.48 ? 1 : -1;
    spPokeX.impulse(dir * 5.2);
    spHeadZ.impulse(-dir * 0.38);
    spHairX.impulse(dir * 0.9);
    spawnTouchSpark(px, py, "✿", true);
    if (canSpeakNow) triggerDialogue(pickNextLine("touch_cheek"));
    return;
  }
  if (zone === "braid") {
    spBraidSwingX.impulse(3.8);
    spBraidLiftY.impulse(2.4);
    spHairX.impulse(1.8);
    spHeadZ.impulse(0.22);
    spawnTouchSpark(px, py, "♪", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:braid"));
    return;
  }
  if (zone === "clasp") {
    // Silver crescent brooch moonlight shimmer burst!
    spClaspGlow.impulse(4.2);
    spSquish.impulse(0.55);
    spawnTouchSpark(px, py, "☾", false);
    spawnTouchSpark(px + 10, py - 8, "✦", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:clasp"));
    return;
  }
  if (zone === "cloak") {
    cloakUv = { x: ux, y: 1.0 - uy };
    spCloakRipple.impulse(0.65);
    spHeadZ.impulse(ux < 0.5 ? 0.18 : -0.18);
    earBlushTimer = Math.max(earBlushTimer, 2.4);
    spawnTouchSpark(px, py, "❄", false);
    const reactExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "pout");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:cloak"), reactExpr);
    return;
  }
  if (zone === "hand") {
    spSquish.impulse(0.65);
    spHeadZ.impulse(0.16);
    spawnTouchSpark(px, py, "♡", true);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:hand"));
    return;
  }

  spawnTouchSpark(px, py, "❄", false);
  if (canSpeakNow) triggerDialogue(pickNextLine(""));
}

/* ============================================================================
   6. CINEMA-GRADE MULTI-ACT WINTER-WINDOW AWAKENING ANIMATION
      - Act I  (0.0-1.4s): Procedural branching fractal frost crystals + Celesta chime
      - Act II (1.4-2.9s): Rotating silver astrolabe & crescent + 3D double-leaf window opens
      - Act III(2.9-5.3s): Illuminated Rinne reveal + UR Achievement Plaque + Acted Voice
      - Act IV (5.3-6.4s): Graceful snow-mist dissolve directly into live desktop dock!
   ============================================================================ */
function _playWinterCelestaScore() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    const ctx = new AC();
    if (ctx.state === "suspended") ctx.resume().catch(() => { });
    const master = ctx.createGain();
    master.gain.value = 0.22;
    master.connect(ctx.destination);

    // Ethereal D-flat / E-flat Lydian winter celesta arpeggio -> shimmering major 9th chord
    const notes = [
      [554.37, 0.05, 1.3], [659.25, 0.28, 1.3], [830.61, 0.52, 1.4],
      [1046.50, 0.78, 1.6], [1108.73, 1.10, 1.7], [1318.51, 1.48, 2.0],
      // Window-open glowing triad + bell overtone
      [554.37, 2.05, 2.8], [830.61, 2.08, 2.8], [1046.50, 2.12, 2.9], [1661.22, 2.18, 2.7],
      // Achievement silver bell sparkle
      [1244.51, 3.15, 2.4], [1661.22, 3.30, 2.6], [2093.00, 3.45, 2.8],
    ];
    const now = ctx.currentTime;
    for (const [freq, delay, dur] of notes) {
      const osc = ctx.createOscillator();
      const over = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = "sine";
      over.type = "triangle";
      osc.frequency.setValueAtTime(freq, now + delay);
      over.frequency.setValueAtTime(freq * 2.0, now + delay);
      g.gain.setValueAtTime(0.0001, now + delay);
      g.gain.linearRampToValueAtTime(0.32, now + delay + 0.025);
      g.gain.exponentialRampToValueAtTime(0.0008, now + delay + dur);
      const og = ctx.createGain();
      og.gain.value = 0.14;
      osc.connect(g);
      over.connect(og);
      og.connect(g);
      g.connect(master);
      osc.start(now + delay);
      over.start(now + delay);
      osc.stop(now + delay + dur + 0.05);
      over.stop(now + delay + dur + 0.05);
    }
    setTimeout(() => { try { ctx.close(); } catch { } }, 7000);
  } catch { }
}

window.playRinneAwakeningCinematic = (isReplay = false) => {
  return new Promise((resolve) => {
    const old = document.getElementById("gcRinneAwakening");
    if (old) old.remove();

    window.__rinneCinematicActive = true;
    const overlay = document.createElement("div");
    overlay.id = "gcRinneAwakening";
    overlay.className = "rw-cine";
    const firstLine = {
      zh: "哼哼……你居然真的穿越风雪，推开了这扇藏在角落的雪窗呀。初次见面，我是凛音。",
      ja: "ふふ……本当に雪を越えて、この秘密の窓を開けてくれたんだね。はじめまして、凛音だよ。",
      mood: "warm",
    };
    overlay.innerHTML = `
      <canvas class="rw-cine-canvas" id="rwCineCanvas"></canvas>
      <div class="rw-sunbeam"></div>
      <div class="rw-window-stage">
        <div class="rw-window-frame">
          <div class="rw-portrait-wrap">
            <img class="rw-portrait-img" src="/static/mascots/rinne_face_gentle_smile.webp?v=3" alt="凛音" />
            <div class="rw-sheen"></div>
          </div>
          <div class="rw-sash rw-sash-left"></div>
          <div class="rw-sash rw-sash-right"></div>
          <div class="rw-crest">☾</div>
        </div>
      </div>
      <div class="rw-plaque">
        <div class="rw-plaque-kicker">✦ SECRET RESONANCE · UR 传说隐藏成就 ✦</div>
        <div class="rw-plaque-title">❄️ 推开雪窗之人 <span class="rw-plaque-exp">+1,200 EXP</span></div>
        <div class="rw-plaque-sub">你在风雪尽头，推开了只属于冬日的秘密雪窗。</div>
        <div class="rw-plaque-line">「${_esc(voiceLang === "ja" ? firstLine.ja : firstLine.zh)}」</div>
      </div>
      <button type="button" class="rw-skip-btn" id="rwSkipBtn">跳过演出 ⏭</button>
    `;
    document.body.appendChild(overlay);

    const canvas = overlay.querySelector("#rwCineCanvas");
    const ctx = canvas.getContext("2d");
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => {
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();

    // Generate 4 corner frost fern roots + 90 layered depth snowflakes
    const W = window.innerWidth;
    const H = window.innerHeight;
    const frostBranches = [];
    const spawnFern = (x, y, ang, len, depth, delay) => {
      if (depth <= 0 || len < 14) return;
      const ex = x + Math.cos(ang) * len;
      const ey = y + Math.sin(ang) * len;
      frostBranches.push({ x1: x, y1: y, x2: ex, y2: ey, w: Math.max(0.7, depth * 0.65), delay });
      spawnFern(ex, ey, ang + (Math.random() - 0.5) * 0.28, len * 0.72, depth - 1, delay + 0.14);
      spawnFern(x + (ex - x) * 0.55, y + (ey - y) * 0.55, ang + 0.56, len * 0.56, depth - 1, delay + 0.18);
      spawnFern(x + (ex - x) * 0.55, y + (ey - y) * 0.55, ang - 0.56, len * 0.56, depth - 1, delay + 0.18);
    };
    const cornerSeeds = [
      [0, 0, 0.62], [0, 0, 0.96], [W, 0, Math.PI - 0.62], [W, 0, Math.PI - 0.96],
      [0, H, -0.62], [0, H, -0.96], [W, H, -Math.PI + 0.62], [W, H, -Math.PI + 0.96],
    ];
    for (const [cx, cy, a] of cornerSeeds) {
      spawnFern(cx, cy, a, Math.min(W, H) * 0.145, 4, 0.05);
    }

    const flakes = Array.from({ length: 95 }, () => ({
      x: Math.random() * W,
      y: Math.random() * H,
      r: 1.0 + Math.random() * 2.8,
      vx: -18 - Math.random() * 28,
      vy: 28 + Math.random() * 58,
      a: 0.25 + Math.random() * 0.65,
      ph: Math.random() * Math.PI * 2,
    }));

    let cRaf = 0;
    let finished = false;
    const t0 = performance.now();
    const timers = [];

    const drawFrame = (now) => {
      if (finished) return;
      cRaf = requestAnimationFrame(drawFrame);
      const sec = (now - t0) / 1000;
      const cw = window.innerWidth;
      const ch = window.innerHeight;
      ctx.clearRect(0, 0, cw, ch);

      // 1. Growing fractal ice dendrites from all 4 screen corners
      ctx.save();
      ctx.lineCap = "round";
      for (const br of frostBranches) {
        const prog = Math.max(0, Math.min(1, (sec - br.delay) / 0.55));
        if (prog <= 0) continue;
        const bx = br.x1 + (br.x2 - br.x1) * prog;
        const by = br.y1 + (br.y2 - br.y1) * prog;
        ctx.strokeStyle = `rgba(219, 234, 254, ${0.42 * prog})`;
        ctx.lineWidth = br.w;
        ctx.beginPath();
        ctx.moveTo(br.x1, br.y1);
        ctx.lineTo(bx, by);
        ctx.stroke();
      }
      ctx.restore();

      // 2. Center rotating silver astronomical astrolabe halo
      const haloAlpha = Math.max(0, Math.min(0.65, sec * 0.65)) * (sec > 3.6 ? Math.max(0.18, 1 - (sec - 3.6) * 0.35) : 1);
      if (haloAlpha > 0.02) {
        const cx = cw / 2;
        const cy = ch / 2 - 58;
        ctx.save();
        ctx.translate(cx, cy);
        ctx.strokeStyle = `rgba(216, 226, 255, ${haloAlpha * 0.55})`;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(0, 0, 198, 0, Math.PI * 2);
        ctx.stroke();

        ctx.rotate(sec * 0.28);
        ctx.setLineDash([5, 9]);
        ctx.beginPath();
        ctx.arc(0, 0, 218, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);

        // 12 precision degree ticks
        for (let i = 0; i < 12; i++) {
          const ang = (i / 12) * Math.PI * 2;
          ctx.beginPath();
          ctx.moveTo(Math.cos(ang) * 190, Math.sin(ang) * 190);
          ctx.lineTo(Math.cos(ang) * 206, Math.sin(ang) * 206);
          ctx.stroke();
        }
        ctx.restore();
      }

      // 3. Layered parallax snowstorm particles
      const windBoost = sec > 1.9 ? 1.55 : 0.85;
      for (const f of flakes) {
        f.x += (f.vx * windBoost + Math.sin(sec * 1.4 + f.ph) * 14) * 0.016;
        f.y += f.vy * windBoost * 0.016;
        if (f.x < -12) f.x = cw + 12;
        if (f.y > ch + 12) { f.y = -12; f.x = Math.random() * cw; }
        ctx.fillStyle = `rgba(241, 245, 255, ${f.a})`;
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const cleanup = () => {
      if (finished) return;
      finished = true;
      cancelAnimationFrame(cRaf);
      timers.forEach((id) => clearTimeout(id));
      document.removeEventListener("keydown", onEsc);
      overlay.classList.add("fade-out");
      setTimeout(() => {
        overlay.remove();
        window.__rinneCinematicActive = false;
        resolve();
      }, 620);
    };

    const onEsc = (ev) => {
      if (ev.key === "Escape") cleanup();
    };
    document.addEventListener("keydown", onEsc);
    const skipBtn = overlay.querySelector("#rwSkipBtn");
    skipBtn.addEventListener("click", cleanup);

    requestAnimationFrame(() => {
      overlay.classList.add("show");
      cRaf = requestAnimationFrame(drawFrame);
      _playWinterCelestaScore();
    });

    // Multi-act choreography
    timers.push(setTimeout(() => overlay.classList.add("act-seal"), 320));
    timers.push(setTimeout(() => skipBtn.classList.add("visible"), 1100));
    timers.push(setTimeout(() => overlay.classList.add("act-open"), 1750));
    timers.push(setTimeout(() => {
      overlay.classList.add("act-reveal");
      if (!isReplay || voiceEnabled) {
        speakLineVoice(firstLine, "", false);
        if (voiceEnabled) _recordRinneLangHeard(voiceLang);
      }
    }, 2650));
    timers.push(setTimeout(cleanup, 6400));
  });
};

window.unlockAndAwakenRinne = async () => {
  try {
    await fetch("/api/rinne/unlock", { method: "POST" });
  } catch { }
  rinneUnlocked = true;
  rinneEnabled = true;
  _syncGlobalEntryVisibility();

  await window.playRinneAwakeningCinematic(false);

  // Gracefully open Rinne's floating window right after the cinematic dissolves!
  await window.openSecret3DCompanion("", { silentGreeting: true });
  if (typeof window.gcCheckAchievements === "function") {
    window.gcCheckAchievements().catch(() => { });
  }
};

/* ============================================================================
   7. Minimalist Immersive UI Shell, Voice Picker & Refresh Persistence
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
      ? (hasAiKey ? "已开启 · 结合游戏库推荐作品、给出游玩建议并捕捉近期动态" : "已开启 · 在设置页配置 API Key 后自动生效")
      : "开启后结合游戏库推荐作品、介绍玩法建议并捕捉现实动态";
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
        if (hit) { await loadLocalCustomModel(hit.filename, hit.url); return; }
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
      if (!m || btn.disabled) return;
      const ok = typeof window.showConfirm === "function"
        ? await window.showConfirm(`确定移除已导入的自定义外观模型「${m}」吗？`, { title: "移除外观模型", okText: "确认移除", danger: true })
        : window.confirm(`确定移除外观模型「${m}」吗？`);
      if (!ok) return;
      btn.disabled = true;
      try {
        const r = await fetch(`/api/mascot/models/${encodeURIComponent(m)}`, { method: "DELETE" });
        if (!r.ok) throw new Error(`移除失败 (${r.status})`);
        if (activeModelName === m) loadBuiltinCharacter();
        await refreshModelsList(false);
      } catch (e) {
        btn.disabled = false;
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
  refreshStageRect();
}

function clampDockToViewport() {
  if (!dockEl || !dockEl.classList.contains("open")) return;
  const r = dockEl.getBoundingClientRect();
  if (dockEl.style.top && dockEl.style.top !== "auto") {
    const maxTop = Math.max(12, window.innerHeight - r.height - 14);
    const curTop = parseFloat(dockEl.style.top) || r.top;
    if (curTop > maxTop) dockEl.style.top = `${maxTop}px`;
    else if (curTop < 12) dockEl.style.top = "12px";
  }
  if (dockEl.style.left && dockEl.style.left !== "auto") {
    const maxLeft = Math.max(12, window.innerWidth - r.width - 14);
    const curLeft = parseFloat(dockEl.style.left) || r.left;
    if (curLeft > maxLeft) dockEl.style.left = `${maxLeft}px`;
    else if (curLeft < 12) dockEl.style.left = "12px";
  }
  refreshStageRect();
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
        <button type="button" class="s3d-ico" id="s3dBtnSettings" title="语音包、AI 灵感与外观设置">⚙</button>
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
          <span class="s3d-set-title">✨ AI 灵感与推荐模式</span>
          <span class="s3d-set-desc" id="s3dAiHint">开启后结合游戏库推荐作品、介绍玩法建议并捕捉现实动态</span>
        </div>
        <button type="button" class="s3d-switch" id="s3dSwitchAi" role="switch" aria-checked="false"></button>
      </div>
      <div class="s3d-divider"></div>
      <div class="s3d-vp-panel" id="s3dVoicePackPanel"></div>
      <div class="s3d-divider"></div>
      <div class="s3d-set-row">
        <span class="s3d-set-title">外观与形象</span>
        <button type="button" class="s3d-ico active" id="s3dUploadBtn">+ 导入 .vrm / .glb</button>
      </div>
      <input type="file" id="s3dFileInput" accept=".vrm,.glb" style="display:none" />
      <div id="s3dModelsList" style="display:flex;flex-direction:column;gap:5px;flex-shrink:0"></div>
    </div>
  `;
  document.body.appendChild(dockEl);

  stageEl = document.getElementById("s3dStage");
  speechEl = document.getElementById("s3dSpeech");
  emoteEl = document.getElementById("s3dEmote");
  fxLayerEl = document.getElementById("s3dFxLayer");
  loadingEl = document.getElementById("s3dLoading");
  dotEl = document.getElementById("s3dDot");

  // Restore saved position, size & transparent widget state across reloads!
  try {
    const p = JSON.parse(localStorage.getItem(S3D_POS_KEY) || "null");
    if (p && typeof p.left === "number" && typeof p.top === "number") {
      dockEl.style.right = "auto";
      dockEl.style.bottom = "auto";
      dockEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 344, p.left))}px`;
      dockEl.style.top = `${Math.max(12, Math.min(window.innerHeight - 200, p.top))}px`;
    }
    if (localStorage.getItem(S3D_LARGE_KEY) === "1") {
      isLarge = true;
      dockEl.classList.add("large");
      document.getElementById("s3dBtnSize")?.classList.add("active");
    }
    if (localStorage.getItem(S3D_WIDGET_KEY) === "1") {
      isWidgetMode = true;
      dockEl.classList.add("widget-mode");
      document.getElementById("s3dBtnWidget")?.classList.add("active");
    }
  } catch { }

  // Dragging
  const head = document.getElementById("s3dDragHead");
  let dragging = false, dx = 0, dy = 0;
  head.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button")) return;
    dragging = true;
    const r = dockEl.getBoundingClientRect();
    dx = e.clientX - r.left;
    dy = e.clientY - r.top;
    try { head.setPointerCapture(e.pointerId); } catch { }
  });
  head.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const nx = Math.max(8, Math.min(window.innerWidth - dockEl.offsetWidth - 8, e.clientX - dx));
    const ny = Math.max(8, Math.min(window.innerHeight - 80, e.clientY - dy));
    dockEl.style.right = "auto";
    dockEl.style.bottom = "auto";
    dockEl.style.left = `${nx}px`;
    dockEl.style.top = `${ny}px`;
    cachedStageRect = null;
  });
  const endDockDrag = () => {
    if (!dragging) return;
    dragging = false;
    const r = dockEl.getBoundingClientRect();
    try { localStorage.setItem(S3D_POS_KEY, JSON.stringify({ left: Math.round(r.left), top: Math.round(r.top) })); } catch { }
    refreshStageRect();
  };
  head.addEventListener("pointerup", endDockDrag);
  head.addEventListener("pointercancel", endDockDrag);

  window.addEventListener("pointermove", (e) => {
    if (document.hidden || !dockEl || !dockEl.classList.contains("open") || !stageEl) return;
    const r = cachedStageRect || refreshStageRect();
    if (!r) return;
    const cx = r.left + r.width * 0.48;
    const cy = r.top + r.height * 0.40;
    pointerNdc.x = Math.max(-1, Math.min(1, (e.clientX - cx) / Math.max(200, cachedWinW * 0.30)));
    pointerNdc.y = Math.max(-1, Math.min(1, -(e.clientY - cy) / Math.max(180, cachedWinH * 0.30)));
  }, { passive: true });

  stageEl.addEventListener("pointerenter", () => { refreshStageRect(); }, { passive: true });
  stageEl.addEventListener("pointerdown", handleStagePointerDown);
  stageEl.addEventListener("pointermove", handleStagePointerMove, { passive: true });
  stageEl.addEventListener("pointerup", endStagePointer);
  stageEl.addEventListener("pointercancel", endStagePointer);
  stageEl.addEventListener("pointerleave", (e) => {
    hoverZone = "";
    endStagePointer(e);
    stageEl.classList.remove("zone-headpat", "zone-delicate", "petting");
  });
  stageEl.addEventListener("click", handleStageClick);

  document.getElementById("s3dBtnVoice").addEventListener("click", () => {
    voiceEnabled = !voiceEnabled;
    if (!voiceEnabled) stopCurrentVoice();
    syncTopBarControls();
    persistRinneSetting({ voice_enabled: voiceEnabled });
  });

  document.getElementById("s3dBtnLang").addEventListener("click", () => {
    voiceLang = voiceLang === "ja" ? "zh" : "ja";
    syncTopBarControls();
    persistRinneSetting({ voice_lang: voiceLang });
    refreshBakedDynamicPool();
    const greet = voiceLang === "ja"
      ? { zh: "好呀，接下来就用日语陪你聊吧。", ja: "うん、ここからは日本語でお話ししようね。", mood: "warm" }
      : { zh: "切回普通话了，这样听起来还习惯吗？", ja: "中国語に戻したよ、こっちのほうが馴染むかな？", mood: "warm" };
    triggerDialogue(greet);
  });

  document.getElementById("s3dBtnSize").addEventListener("click", (e) => {
    isLarge = !isLarge;
    dockEl.classList.toggle("large", isLarge);
    e.currentTarget.classList.toggle("active", isLarge);
    _saveOpenPrefs();
    setTimeout(resizeRenderer, 230);
  });

  document.getElementById("s3dBtnWidget").addEventListener("click", (e) => {
    isWidgetMode = !isWidgetMode;
    dockEl.classList.toggle("widget-mode", isWidgetMode);
    e.currentTarget.classList.toggle("active", isWidgetMode);
    _saveOpenPrefs();
    requestAnimationFrame(refreshStageRect);
  });

  document.getElementById("s3dBtnSettings").addEventListener("click", (e) => {
    isDrawerOpen = !isDrawerOpen;
    document.getElementById("s3dDrawer").classList.toggle("open", isDrawerOpen);
    dockEl.classList.toggle("drawer-open", isDrawerOpen);
    e.currentTarget.classList.toggle("active", isDrawerOpen);
    if (isDrawerOpen) {
      refreshModelsList(false);
      loadVoicePresetsList();
      requestAnimationFrame(clampDockToViewport);
    } else {
      requestAnimationFrame(refreshStageRect);
    }
  });

  document.getElementById("s3dSwitchAi").addEventListener("click", () => {
    aiMode = !aiMode;
    syncTopBarControls();
    persistRinneSetting({ ai_mode: aiMode });
    if (aiMode) prefetchSilentAiLines();
    else aiLineQueue = [];
  });

  document.getElementById("s3dBtnClose").addEventListener("click", () => {
    window.closeSecret3DCompanion();
  });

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
    else cachedStageRect = null;
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stopLoop();
      hoverZone = "";
      isPetting = false;
      petHighlightTimer = 0;
      if (stageEl) stageEl.classList.remove("zone-headpat", "zone-delicate", "petting");
    } else if (dockEl && dockEl.classList.contains("open")) {
      refreshStageRect();
      startLoop();
    }
  });

  syncTopBarControls();
}

window.openSecret3DCompanion = async (greeting = "", opts = {}) => {
  ensureDockDom();
  const wasOpen = dockEl.classList.contains("open");
  dockEl.classList.add("open");
  _saveOpenPrefs();
  _syncGlobalEntryVisibility();
  if (!isInitialized) {
    initThreeStage();
    refreshStageRect();
    await Promise.all([refreshModelsList(true), ensurePersonaDataLoaded()]);
  } else {
    resizeRenderer();
    startLoop();
    ensurePersonaDataLoaded();
  }
  if (!wasOpen && !opts.silentGreeting) {
    const line = greeting ? { zh: greeting, ja: greeting, mood: "warm" } : pickNextLine("");
    triggerDialogue(line, null, !opts.noAudio);
  }
};

window.closeSecret3DCompanion = () => {
  stopCurrentVoice(true);
  stopLoop();
  cachedStageRect = null;
  hoverZone = "";
  isPetting = false;
  petHighlightTimer = 0;
  if (stageEl) stageEl.classList.remove("zone-headpat", "zone-delicate", "petting");
  if (dockEl) dockEl.classList.remove("open");
  _saveOpenPrefs();
  _syncGlobalEntryVisibility();
};

window.toggleSecret3DCompanion = () => {
  if (!rinneUnlocked) {
    window.unlockAndAwakenRinne();
    return;
  }
  if (!rinneEnabled) {
    if (typeof window.toast === "function") window.toast("雪窗伙伴当前已在设置中关闭，可前往「设置与 AI」重新启用");
    return;
  }
  if (dockEl && dockEl.classList.contains("open")) window.closeSecret3DCompanion();
  else window.openSecret3DCompanion();
};

window.setRinneEnabledFromSettings = (enabled) => {
  rinneEnabled = Boolean(enabled);
  _syncGlobalEntryVisibility();
  persistRinneSetting({ enabled: rinneEnabled });
  if (!rinneEnabled) {
    window.closeSecret3DCompanion();
  }
};

window.__rinneDebug = () => ({
  expressionCount: RINNE_100_EXPRESSIONS.length,
  lineCount: allLines.length,
  unlocked: rinneUnlocked,
  enabled: rinneEnabled,
  voicePreset,
  voiceEnabled,
  voiceLang,
  aiMode,
  hoverZone,
  mouthOpen,
  mouthWide,
  mouthRound,
  bgRotZ: builtinRig ? builtinRig.bgMesh.rotation.z : null,
});

window.__rinneTestPose = (opts = null) => {
  testPoseOverride = opts;
  if (opts && opts.face && FACE_KEYS.includes(opts.face)) {
    prevFaceKey = opts.face;
    currFaceKey = opts.face;
    exprCrossfade = 1.0;
  }
};

document.addEventListener("DOMContentLoaded", () => {
  // Bind Settings page toggle for Rinne immediately when available
  const chkRinne = document.getElementById("setRinneEnabled");
  if (chkRinne) {
    chkRinne.addEventListener("change", () => {
      window.setRinneEnabledFromSettings(chkRinne.checked);
    });
  }

  // Bootstrap persisted unlock state, Settings toggle visibility, and auto-restore open window on page refresh!
  (async () => {
    await ensurePersonaDataLoaded();
    if (rinneUnlocked && rinneEnabled) {
      try {
        if (localStorage.getItem(S3D_OPEN_KEY) === "1") {
          await window.openSecret3DCompanion("", { silentGreeting: true, noAudio: true });
        }
      } catch { }
    }
  })();

  // Secret ritual shortcut: Alt + Shift + 3 (plays full cinematic awakening if not yet unlocked!)
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.shiftKey && (e.code === "Digit3" || e.key === "3" || e.key === "#")) {
      e.preventDefault();
      window.toggleSecret3DCompanion();
    }
  });
});
