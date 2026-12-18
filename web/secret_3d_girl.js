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
const S3D_CHAT_HIST_KEY = "gc_rinne_chat_hist_v1";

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
  wink_tease:   0.0,
  shy_avert:    0.72,
  curious_wide: 1.0,
  sleepy_daze:  0.80,
  pout_hmph:    0.92,
  laugh_bright: 0.0,
  serious_cool: 1.0,
  blink_closed: 0.0,
};

const CLOSED_EYE_FACES = new Set(["gentle_smile", "laugh_bright", "wink_tease", "blink_closed"]);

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

/* 14 Full-Body Tactile Zones in Exact Portrait Texture UV Space (tu, tv_top ∈ [0..1], 100% body coverage, 0 dead pixels!) */
const HIT_ZONES = {
  clasp:       { x0: 0.435, x1: 0.530, y0: 0.705, y1: 0.822 },
  ear:         { x0: 0.638, x1: 0.698, y0: 0.345, y1: 0.460 },
  nose:        { x0: 0.440, x1: 0.512, y0: 0.425, y1: 0.486 },
  mouth:       { x0: 0.432, x1: 0.542, y0: 0.486, y1: 0.548 },
  chin:        { x0: 0.430, x1: 0.545, y0: 0.548, y1: 0.592 },
  eyes:        { x0: 0.345, x1: 0.608, y0: 0.340, y1: 0.428 },
  cheek_l:     { x0: 0.335, x1: 0.445, y0: 0.425, y1: 0.555 },
  cheek_r:     { x0: 0.512, x1: 0.632, y0: 0.422, y1: 0.555 },
  braid:       { x0: 0.598, x1: 0.718, y0: 0.445, y1: 0.760 },
  hand:        { x0: 0.240, x1: 0.442, y0: 0.545, y1: 0.855 },
  bangs:       { x0: 0.320, x1: 0.615, y0: 0.215, y1: 0.348 },
  side_hair_l: { x0: 0.215, x1: 0.355, y0: 0.200, y1: 0.605 },
  side_hair_r: { x0: 0.670, x1: 0.795, y0: 0.200, y1: 0.620 },
  headpat:     { x0: 0.245, x1: 0.745, y0: 0.065, y1: 0.235 },
  collar:      { x0: 0.432, x1: 0.588, y0: 0.565, y1: 0.725 },
  cloak:       { x0: 0.090, x1: 0.945, y0: 0.600, y1: 1.000 },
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
const spBangsLift = new Spring(0, 62, 11.2);
const spBangsSwing = new Spring(0, 56, 10.2);
const spBangsPart = new Spring(0, 58, 10.8);
const spSideHairLX = new Spring(0, 44, 7.6);
const spSideHairLY = new Spring(0, 48, 8.2);
const spSideHairRX = new Spring(0, 44, 7.6);
const spSideHairRY = new Spring(0, 48, 8.2);
const spBraidSwingX = new Spring(0, 36, 5.8);
const spBraidLiftY = new Spring(0, 52, 8.4);
const spHandX = new Spring(0, 64, 10.5);
const spHandY = new Spring(0, 68, 11.0);
const spCloakPullX = new Spring(0, 58, 11.0);
const spCloakPullY = new Spring(0, 58, 11.0);
const spClaspGlow = new Spring(0, 36, 7.5);
const spSquish = new Spring(0, 96, 15.0);
const spPokeX = new Spring(0, 115, 14.5);
const spPokeY = new Spring(0, 115, 14.5);
const spBlush = new Spring(0.06, 26, 8.5);
const spEarBlush = new Spring(0.0, 28, 8.0);
const spTouchGlow = new Spring(0.0, 42, 9.5);
const spSnowGustX = new Spring(0.0, 18, 5.5);
const spSnowGustY = new Spring(0.0, 18, 5.5);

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
let activeDragZone = "";
let dragStartTex = { tu: 0.5, tvGl: 0.5 };
let dragHold = {
  bangsLift: 0, bangsSwing: 0, bangsPart: 0,
  sideLX: 0, sideLY: 0, sideRX: 0, sideRY: 0,
  braidX: 0, braidY: 0,
  handX: 0, handY: 0,
  cloakX: 0, cloakY: 0,
  pokeX: 0, pokeY: 0,
  headZ: 0, headX: 0, headY: 0,
};
let stageDragTotal = 0;
let suppressNextStageClick = false;
let isPetting = false;
let petStrokeAccum = 0;
let lastPetX = 0;
let lastPetY = 0;
let lastPetAt = 0;
let lastHoverX = 0;
let lastHoverY = 0;
let lastPetSpeakAt = 0;
let lastTouchDialogueAt = 0;
let lastSpeechEndedAt = 0;
let lastSparkAt = 0;
let petHighlightTimer = 0;
let pokeUv = { x: 0.5, y: 0.5 }; // WebGL texture UV (u, vGl)
let bangsFocusX = 0.46;
let cloakUv = { x: 0.50, y: 0.24 }; // WebGL texture UV (u, vGl)
let touchGlowUv = { x: 0.50, y: 0.65 }; // WebGL texture UV (u, vGl)
let touchGlowCol = [0.95, 0.97, 1.0];
let touchGlowTimer = 0;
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
let faceDetailStrokeAccum = 0;
let lastFaceDetailSpeakAt = 0;
let testPoseOverride = null;

// Persisted Rinne settings & voice audition state
let rinneUnlocked = false;
let rinneEnabled = true;
let voiceEnabled = true;
let voiceLang = "zh";
let voicePreset = "rinne_cool_muse_clone";
let voiceMode = "async_only";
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
let thinkingTimer = 0;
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
let staticLipSyncData = null;
let staticLipSyncPromise = null;
let zhCharVisMap = null; // char -> [bilabialBool, visemeId]
let jaCharVisMap = null; // char -> [bilabialBool, visemeId]

let isLarge = false;
let isWidgetMode = false;
let isDrawerOpen = false;
let isChatOpen = false;
let chatInFlight = false;
let chatSynthInFlight = false;
let chatHistory = [];
let chatErrorNote = "";
let chatModelName = "";
let chatProviderName = "";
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

function _inZone(tu, tv, z) {
  return tu >= z.x0 && tu <= z.x1 && tv >= z.y0 && tv <= z.y1;
}

// Exact inverse camera projection: screen (ux, uy ∈ [0..1]) -> portrait texture UV (tu, tvTop, tvGl)
function screenToTexUv(ux, uy) {
  const aspect = (camera && camera.aspect) ? camera.aspect : 1.0;
  const visH = 2.15195; // 2 * (3.92 - 0.04) * tan(31deg / 2)
  const visW = visH * aspect;
  const wx = (ux - 0.5) * visW;
  const wy = (0.5 - uy) * visH;
  const tu = wx / 2.38 + 0.5;
  const tvGl = (wy + 0.02) / 2.38 + 0.5;
  return { tu, tvTop: 1.0 - tvGl, tvGl };
}

function detectHitZone(ux, uy) {
  const { tu, tvTop: tv } = screenToTexUv(ux, uy);
  if (_inZone(tu, tv, HIT_ZONES.clasp)) return "clasp";
  if (_inZone(tu, tv, HIT_ZONES.ear)) return "ear";
  if (_inZone(tu, tv, HIT_ZONES.nose)) return "nose";
  if (_inZone(tu, tv, HIT_ZONES.mouth)) return "mouth";
  if (_inZone(tu, tv, HIT_ZONES.chin)) return "chin";
  if (_inZone(tu, tv, HIT_ZONES.eyes)) return "eyes";
  if (_inZone(tu, tv, HIT_ZONES.cheek_l) || _inZone(tu, tv, HIT_ZONES.cheek_r)) return "cheek";
  if (_inZone(tu, tv, HIT_ZONES.braid)) return "braid";
  if (_inZone(tu, tv, HIT_ZONES.hand)) return "hand";
  if (_inZone(tu, tv, HIT_ZONES.bangs)) return "bangs";
  if (_inZone(tu, tv, HIT_ZONES.side_hair_l)) return "side_hair_l";
  if (_inZone(tu, tv, HIT_ZONES.side_hair_r)) return "side_hair_r";
  if (_inZone(tu, tv, HIT_ZONES.headpat)) return "headpat";
  if (_inZone(tu, tv, HIT_ZONES.collar)) return "collar";
  if (_inZone(tu, tv, HIT_ZONES.cloak)) return "cloak";
  // Zero-dead-zone silhouette fallback so EVERY pixel on Rinne is interactive
  if (tu >= 0.16 && tu <= 0.84 && tv >= 0.06 && tv <= 0.62) {
    if (tv < 0.26) return "headpat";
    if (tu < 0.38) return "side_hair_l";
    if (tu > 0.64) return "side_hair_r";
    if (tv < 0.45) return "eyes";
    return "collar";
  }
  if (tu >= 0.06 && tu <= 0.96 && tv >= 0.58) return "cloak";
  return "window";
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
  const underPatchTex = loadTex("/static/mascots/rinne_underlayer_patch.webp?v=6");
  const layerMaskTex = loadTex("/static/mascots/rinne_layer_masks.png?v=7", true);
  const bangsTex = loadTex("/static/mascots/rinne_layer_bangs.webp?v=7");
  const braidTex = loadTex("/static/mascots/rinne_layer_braid.webp?v=6");
  const mouthAtlasTex = loadTex("/static/mascots/rinne_mouth_atlas.webp?v=5");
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
    uSideHairL:    { value: new THREE.Vector2(0, 0) },
    uSideHairR:    { value: new THREE.Vector2(0, 0) },
    uBraidSwing:   { value: new THREE.Vector2(0, 0) },
    uHandMove:     { value: new THREE.Vector2(0, 0) },
    uCloakUv:      { value: new THREE.Vector2(0.50, 0.24) },
    uCloakPull:    { value: new THREE.Vector2(0, 0) },
    uClaspGlow:    { value: 0.0 },
    uBlush:        { value: 0.06 },
    uEarBlush:     { value: 0.0 },
    uTouchGlowUv:  { value: new THREE.Vector2(0.50, 0.65) },
    uTouchGlow:    { value: 0.0 },
    uTouchGlowCol: { value: new THREE.Vector3(0.95, 0.97, 1.0) },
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
    uPokeVec:      { value: new THREE.Vector2(0, 0) },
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
      float rz = clamp(uHeadPivotRot.z, -0.35, 0.35) * headWeight;
      float cz = cos(rz);
      float sz = sin(rz);
      p.xy = pivot + vec2(rel.x * cz - rel.y * sz, rel.x * sz + rel.y * cz);
      p.x += clamp(uHeadPivotRot.y, -0.35, 0.35) * 0.14 * headWeight * (0.4 + p.z * 2.2);
      p.y += clamp(uHeadPivotRot.x, -0.28, 0.28) * 0.11 * headWeight;
      p.z += clamp(uHeadPivotRot.y, -0.35, 0.35) * rel.x * 0.22 * headWeight;

      float chestW = smoothstep(0.05, 0.50, uv.y) * (1.0 - smoothstep(0.65, 0.96, uv.y));
      p.y += uBreath * 0.015 * smoothstep(0.04, 0.85, uv.y);
      p.x *= 1.0 + uBreath * 0.006 * chestW;

      // Gentle rigid-preserving anime head-pat dip (pivots at neck so skull NEVER flattens or balloons!)
      if (abs(uSquish) > 0.0005) {
        float sq = clamp(uSquish, -0.35, 0.65);
        float neckW = smoothstep(0.26, 0.54, uv.y);
        p.y -= sq * 0.024 * neckW;
        p.z += sq * 0.009 * neckW;
      }

      // Soft synchronized 2D cheek/face elasticity shared identically across Base, Bangs & Braid (zero layer drift!)
      if (length(uPokeVec) > 0.0005) {
        float dPoke = length(uv - uPokeUv);
        float pokeW = exp(-dPoke * dPoke * 32.0);
        vec2 pv = clamp(uPokeVec, vec2(-0.85), vec2(0.85));
        p.x += pv.x * 0.026 * pokeW;
        p.y += pv.y * 0.020 * pokeW;
        p.z -= length(pv) * 0.012 * pokeW;
      }
      return p;
    }
  `;

  // --- Layer 2A: Base Character Mesh (Clean Under-Layer Forehead/Cloak + Hand-Drawn 8-Viseme Cel Mouth Atlas) ---
  const charGeo = buildCurvedPortraitGeo(48, 48);
  const charMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec2  uPokeUv;
      uniform vec2  uPokeVec;
      uniform vec2  uSideHairL;
      uniform vec2  uSideHairR;
      uniform vec2  uHandMove;
      uniform vec2  uCloakUv;
      uniform vec2  uCloakPull;
      uniform vec3  uHeadPivotRot;
      varying vec2 vUv;
      varying float vDepth;
      ${SHARED_HEAD_DEFORM}
      void main() {
        vUv = uv;
        vec3 p = deformBodyHead(position, uv);

        // Articulated Left Side-Hair Pendulum (wide C1-smooth temple-pivot arc, Jacobian < 0.28 -> ZERO kink/break!)
        if (length(uSideHairL) > 0.001) {
          float lx = 1.0 - smoothstep(0.225, 0.362, uv.x);
          float tL = clamp((0.83 - uv.y) / 0.45, 0.0, 1.0);
          float lyBot = smoothstep(0.25, 0.38, uv.y);
          float bendL = (tL * tL) * lx * lyBot;
          vec2 sL = vec2(clamp(uSideHairL.x, -1.0, 0.55), clamp(uSideHairL.y, -0.6, 1.0));
          // Pure circular-arc rotation around upper-left temple pivot (preserves 100% continuous hair curve!)
          vec2 pivL = deformBodyHead(vec3(-0.452, 0.785, 0.0), vec2(0.31, 0.83)).xy;
          vec2 relL = p.xy - pivL;
          float angL = (sL.x * 0.085 - sL.y * 0.032) * bendL;
          float cL = cos(angL);
          float snL = sin(angL);
          p.xy = pivL + vec2(relL.x * cL - relL.y * snL, relL.x * snL + relL.y * cL);
          p.z += abs(sL.x) * 0.020 * bendL;
        }

        // Articulated Right Outer Side-Hair Pendulum (wide C1-smooth temple-pivot arc, ZERO kink/break!)
        if (length(uSideHairR) > 0.001) {
          float rx = smoothstep(0.655, 0.788, uv.x);
          float tR = clamp((0.83 - uv.y) / 0.45, 0.0, 1.0);
          float ryBot = smoothstep(0.25, 0.38, uv.y);
          float bendR = (tR * tR) * rx * ryBot;
          vec2 sR = vec2(clamp(uSideHairR.x, -0.55, 1.0), clamp(uSideHairR.y, -0.6, 1.0));
          vec2 pivR = deformBodyHead(vec3(0.476, 0.785, 0.0), vec2(0.70, 0.83)).xy;
          vec2 relR = p.xy - pivR;
          float angR = (sR.x * 0.085 + sR.y * 0.032) * bendR;
          float cR = cos(angR);
          float snR = sin(angR);
          p.xy = pivR + vec2(relR.x * cR - relR.y * snR, relR.x * snR + relR.y * cR);
          p.z += abs(sR.x) * 0.020 * bendR;
        }

        // Responsive Raised Hand & Wrist Nudge (wide Jacobian-safe envelope, zero finger/collar crease!)
        if (length(uHandMove) > 0.001) {
          float hxW = smoothstep(0.16, 0.28, uv.x) * (1.0 - smoothstep(0.375, 0.475, uv.x));
          float hyW = smoothstep(0.11, 0.25, uv.y) * (1.0 - smoothstep(0.405, 0.495, uv.y));
          float hw = hxW * hyW;
          vec2 hm = clamp(uHandMove, vec2(-1.0), vec2(1.0));
          vec2 wristPivot = deformBodyHead(vec3(-0.476, -0.714, 0.0), vec2(0.30, 0.20)).xy;
          vec2 relH = p.xy - wristPivot;
          float hAng = hm.x * 0.055 * hw;
          float ch = cos(hAng);
          float sh = sin(hAng);
          p.xy = wristPivot + vec2(relH.x * ch - relH.y * sh, relH.x * sh + relH.y * ch);
          p.y += hm.y * 0.022 * hw;
          p.z += (abs(hm.x) * 0.014 + max(0.0, hm.y) * 0.016) * hw;
        }

        // 2D Directional Wool-Cape / Cloak Fabric Pull (wide Gaussian drape, Jacobian < 0.26 -> zero pinch!)
        if (length(uCloakPull) > 0.001) {
          float dC = length(uv - uCloakUv);
          float cZone = 1.0 - smoothstep(0.30, 0.44, uv.y);
          float cW = exp(-dC * dC * 10.0) * cZone;
          vec2 cp = clamp(uCloakPull, vec2(-1.0), vec2(1.0));
          p.x += cp.x * 0.030 * cW;
          p.y += cp.y * 0.026 * cW;
          p.z += length(cp) * 0.014 * cW;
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
      uniform float uBangsPart;
      uniform float uBangsFocusX;
      uniform vec2  uBraidSwing;
      uniform vec2  uCloakUv;
      uniform vec2  uCloakPull;
      uniform float uClaspGlow;
      uniform float uBlush;
      uniform float uEarBlush;
      uniform vec2  uTouchGlowUv;
      uniform float uTouchGlow;
      uniform vec3  uTouchGlowCol;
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
        float u = (clamp(idx, 0.0, 7.0) + clamp(localUv.x, 0.005, 0.995)) / 8.0;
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
        uv.x -= clamp(uHairSway.x, -1.2, 1.2) * 0.0032 * outerHairM;
        uv.y -= clamp(uHairSway.y, -1.2, 1.2) * 0.0020 * outerHairM;

        // Subtle directional cloth-fold tension highlight when pulling cloak
        float cloakFoldShade = 0.0;
        if (length(uCloakPull) > 0.002) {
          float cloakZone = 1.0 - smoothstep(0.34, 0.44, vUv.y);
          vec2 dVec = vUv - uCloakUv;
          float dC = length(dVec);
          vec2 cp = clamp(uCloakPull, vec2(-1.0), vec2(1.0));
          float tugEnv = exp(-dC * dC * 22.0) * cloakZone;
          uv -= cp * 0.0025 * tugEnv;
          cloakFoldShade = dot(dVec, cp) * 1.8 * tugEnv;
        }

        if (irisM > 0.04 && uEyeTrackW > 0.01) {
          vec2 eyeUv = uv - uEyeOffset * irisM * uEyeTrackW;
          // Strict eyeball-interior clip guard: NEVER pull dark upper-eyelash or eyelid skin into the iris!
          float dstEye = texture2D(uMask, clamp(eyeUv, vec2(0.001), vec2(0.999))).r;
          float clipW = smoothstep(0.08, 0.55, irisM) * smoothstep(0.02, 0.28, dstEye);
          uv = mix(uv, eyeUv, clipW);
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
          float blinkW = smoothstep(0.16, 0.84, clamp(uBlink, 0.0, 1.0)) * eyeMask;
          if (blinkW > 0.002) {
            col.rgb = mix(col.rgb, sampleFace(uTexBlink, vUv).rgb, blinkW);
          }
        }

        float alpha = mix(colPrev.a, colCurr.a, eMix);

        // 3-Stage Zero-Bleed Handoff:
        // Stage 1: Overlay mesh fades 0->1 at 0px offset (100% identical pixels)
        // Stage 2: Underlayer swaps 0->1 completely hidden behind the 100% opaque overlay (ZERO skin bleed!)
        // Stage 3: Vertex deformation ramps up smoothly ONLY after both layers are at 1.0!
        float bangsMotion = abs(uBangsLift) + abs(uBangsSwing) + abs(uBangsPart);
        float bangsEraseGate = smoothstep(0.010, 0.016, bangsMotion);
        float effBangsErase = bangsErase * bangsEraseGate;
        float braidMotion = abs(uBraidSwing.x) + abs(uBraidSwing.y);
        float braidEraseGate = smoothstep(0.012, 0.020, braidMotion);
        float effBraidErase = braidErase * braidEraseGate;

        float underM = max(effBangsErase, effBraidErase);
        if (underM > 0.01) {
          vec4 up = texture2D(uUnderPatch, vUv);
          if (effBraidErase > effBangsErase && isCloakUnder < 0.5) {
            alpha *= (1.0 - effBraidErase);
          } else if (up.a > 0.05) {
            col.rgb = mix(col.rgb, up.rgb, underM);
          }
        }
        if (alpha < 0.02) discard;

        // Delicate dynamic cast shadow on the spotless forehead beneath parted bangs (strictly arc-matched, never muddy!)
        if (vUv.x > 0.34 && vUv.x < 0.59 && vUv.y > 0.60 && vUv.y < 0.77) {
          float bangsDeformGate = smoothstep(0.016, 0.038, bangsMotion);
          float liftMag = clamp(abs(uBangsSwing) * 0.7 + abs(uBangsPart) * 0.65 + abs(uBangsLift) * 0.35, 0.0, 0.85) * bangsDeformGate;
          if (liftMag > 0.02) {
            vec2 shadowUv = vUv + vec2(-clamp(uBangsSwing, -0.9, 0.9) * 0.011, 0.005);
            float bShad = texture2D(uBangsTex, clamp(shadowUv, vec2(0.001), vec2(0.999))).a;
            float onForehead = smoothstep(0.10, 0.70, effBangsErase);
            col.rgb = mix(col.rgb, col.rgb * vec3(0.95, 0.91, 0.92), bShad * 0.11 * liftMag * onForehead);
          }
        }

        // Hand-Drawn Cel-Shaded 8-Viseme Mouth Atlas (unified across ALL 10 base faces — including laugh/wink/curious/sleepy!)
        if (uMouthActive > 0.005) {
          // Exact UV rect matching rinne_mouth_atlas.webp (144x112 at x=304..448, y_img=344..456 on 768x768)
          vec2 mLocal = vec2((vUv.x - 0.395833) / 0.187500, (vUv.y - 0.406250) / 0.145833);
          if (mLocal.x > 0.0 && mLocal.x < 1.0 && mLocal.y > 0.0 && mLocal.y < 1.0) {
            vec4 mp = sampleMouthFrame(uMouthIdxCurr, mLocal);
            if (mp.a > 0.005) {
              col.rgb = mix(col.rgb, mp.rgb, mp.a * clamp(uMouthActive, 0.0, 1.0));
            }
          }
        }

        if (uBlush > 0.02 && blushM > 0.01) {
          col.rgb = mix(col.rgb, vec3(0.99, 0.62, 0.69), clamp(blushM * uBlush * 0.42, 0.0, 0.46));
        }

        // Dedicated sensitive ear-tip rosy anime blush directly on her right ear!
        if (uEarBlush > 0.01) {
          vec2 ed = (vUv - vec2(0.666, 0.598)) / vec2(0.026, 0.044);
          float earSpot = 1.0 - smoothstep(0.25, 1.15, dot(ed, ed));
          float isSkin = smoothstep(0.04, 0.14, col.r - col.b);
          col.rgb = mix(col.rgb, vec3(0.99, 0.54, 0.62), clamp(earSpot * isSkin * uEarBlush * 0.58, 0.0, 0.52));
        }

        // Subtle localized tactile glow / hair sheen right beneath the user's touch point!
        if (uTouchGlow > 0.01) {
          float td = length(vUv - uTouchGlowUv);
          float tAura = exp(-td * td * 95.0) * clamp(uTouchGlow, 0.0, 1.0);
          col.rgb = mix(col.rgb, clamp(col.rgb + uTouchGlowCol * 0.22, 0.0, 1.0), tAura * 0.55);
        }

        if (abs(cloakFoldShade) > 0.002) {
          col.rgb += vec3(0.10, 0.12, 0.18) * clamp(cloakFoldShade, -0.35, 0.35);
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

  // --- Layer 2B: Independent Articulated Center Forehead Bangs Mesh (Zero-Ghosting, Crown-Pinned!) ---
  const bangsGeo = buildCurvedPortraitGeo(28, 28);
  const bangsMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec2  uPokeUv;
      uniform vec2  uPokeVec;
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
        float bangsMotion = abs(uBangsLift) + abs(uBangsSwing) + abs(uBangsPart);
        // Zero-ghosting deadzone: vertices stay 100% locked until Stage 1 (overlay) & Stage 2 (underlayer) finish!
        float bangsDeformGate = smoothstep(0.016, 0.038, bangsMotion);
        // Strictly pinned at crown hinge uv.y=0.742 (y_img=198, well below top feather y=174..194 -> ZERO seam!)
        float lenW = clamp((0.742 - uv.y) / 0.145, 0.0, 1.0);
        float bend = pow(lenW, 1.50) * bangsDeformGate;
        float dxF = uv.x - uBangsFocusX;
        float partSign = sign(dxF) * smoothstep(0.0, 0.075, abs(dxF));
        float locW = 0.50 + 0.50 * exp(-(dxF * dxF) / 0.032);

        float effSwing = clamp(uBangsSwing, -0.90, 0.90);
        float effPart  = clamp(uBangsPart, 0.0, 0.95);
        float effLift  = clamp(uBangsLift, -0.18, 0.90);

        // True length-preserving cohesive pendulum curtain sway (ZERO taffy-stretch, ZERO vertical chop, ZERO side-seam wedge!)
        float edgeTaper = smoothstep(0.374, 0.418, uv.x) * (1.0 - smoothstep(0.508, 0.552, uv.x));
        float hairBend = bend * edgeTaper;
        vec2 crownPivot = deformBodyHead(vec3(-0.0833, 0.5760, 0.0), vec2(0.465, 0.742)).xy;
        vec2 relB = p.xy - crownPivot;
        float strandWave = 0.85 + 0.15 * cos(dxF * 18.0);
        float sweepAng = (effSwing * 0.145 + effPart * 0.055 * sin(dxF * 14.0)) * hairBend * locW * strandWave;
        float cb = cos(sweepAng);
        float sb = sin(sweepAng);
        p.xy = crownPivot + vec2(relB.x * cb - relB.y * sb, relB.x * sb + relB.y * cb);

        // Whisper-light 3D forward fluff (+Z) with ZERO vertical length compression!
        float liftK = clamp(effLift, -0.10, 0.50) * hairBend * locW;
        p.y += liftK * 0.004;
        p.x += clamp(uHairSway.x, -1.0, 1.0) * 0.006 * hairBend;
        p.z += 0.0005 + (max(0.0, liftK) * 0.036 + abs(effPart) * 0.018 * hairBend);
        vDepth = p.z;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D uBangsTex;
      uniform float uBangsLift;
      uniform float uBangsSwing;
      uniform float uBangsPart;
      uniform vec2 uLight;
      uniform vec3 uTint;
      varying vec2 vUv;
      varying float vDepth;
      void main() {
        float bangsActive = smoothstep(0.002, 0.010, abs(uBangsLift) + abs(uBangsSwing) + abs(uBangsPart));
        if (bangsActive < 0.005) discard;
        vec4 col = texture2D(uBangsTex, vUv);
        col.a *= bangsActive;
        if (col.a < 0.02) discard;
        float rim = smoothstep(0.02, 0.24, vDepth);
        float glint = clamp((vUv.x - 0.48) * uLight.x * 0.07 + (vUv.y - 0.5) * uLight.y * 0.05, -0.025, 0.045);
        col.rgb = col.rgb * mix(vec3(1.0), uTint, 0.45) + vec3(0.94, 0.97, 1.0) * glint * rim;
        gl_FragColor = col;
      }
    `,
  });

  // --- Layer 2C: Independent Articulated Side-Braid Pendulum Mesh (Zero-Ghosting, Root-Pinned!) ---
  const braidGeo = buildCurvedPortraitGeo(18, 28);
  const braidMat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      uniform float uBreath;
      uniform float uSquish;
      uniform vec2  uPokeUv;
      uniform vec2  uPokeVec;
      uniform vec3  uHeadPivotRot;
      uniform vec2  uBraidSwing;
      uniform vec2  uHairSway;
      varying vec2 vUv;
      varying float vDepth;
      ${SHARED_HEAD_DEFORM}
      void main() {
        vUv = uv;
        vec3 p = deformBodyHead(position, uv);
        float braidMotion = abs(uBraidSwing.x) + abs(uBraidSwing.y);
        float braidDeformGate = smoothstep(0.020, 0.044, braidMotion);
        // Strictly pinned at ear root uv.y=0.552 (y_img=344, below root feather y=326..344 -> ZERO root seam!)
        float bT = clamp((0.552 - uv.y) / 0.30, 0.0, 1.0);
        float bend = pow(bT, 1.25) * braidDeformGate;
        vec2 earPivot = deformBodyHead(vec3(0.3927, 0.1238, 0.0), vec2(0.665, 0.552)).xy;
        vec2 rel = p.xy - earPivot;
        float effBx = clamp(uBraidSwing.x, -1.20, 1.20);
        float effBy = clamp(uBraidSwing.y, -0.35, 1.00);
        float ang = (effBx * 0.24 + clamp(uHairSway.x, -1.0, 1.0) * 0.022) * bend;
        float cb = cos(ang);
        float sb = sin(ang);
        p.xy = earPivot + vec2(rel.x * cb - rel.y * sb, rel.x * sb + rel.y * cb);
        p.y += effBy * 0.060 * bend;
        p.z += 0.0005 + (abs(effBx) * 0.036 + abs(effBy) * 0.044) * bend;
        vDepth = p.z;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D uBraidTex;
      uniform vec2 uBraidSwing;
      uniform vec2 uLight;
      uniform vec3 uTint;
      varying vec2 vUv;
      varying float vDepth;
      void main() {
        float braidActive = smoothstep(0.004, 0.012, abs(uBraidSwing.x) + abs(uBraidSwing.y));
        if (braidActive < 0.005) discard;
        vec4 col = texture2D(uBraidTex, vUv);
        col.a *= braidActive;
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
function stepSnowField(pts, dt, t, speed, gustX = 0, gustY = 0) {
  if (!pts) return;
  pts.visible = !isWidgetMode;
  if (!pts.visible) return;
  const arr = pts.geometry.attributes.position.array;
  for (let i = 0; i < arr.length; i += 3) {
    arr[i + 1] -= dt * (speed - gustY * 0.45);
    arr[i + 0] += (Math.sin(t * 0.75 + i) * 0.025 + gustX * 0.65) * dt;
    if (arr[i + 1] < -1.35) arr[i + 1] = 1.35;
    else if (arr[i + 1] > 1.35) arr[i + 1] = -1.35;
    if (arr[i + 0] < -1.42) arr[i + 0] = 1.42;
    else if (arr[i + 0] > 1.42) arr[i + 0] = -1.42;
  }
  pts.geometry.attributes.position.needsUpdate = true;
}

/* ============================================================================
   Scheme C · Forced-Alignment 8-Viseme Anime Lip-Sync Engine (ZH + JA Full)
   Viseme Atlas (8 cel frames, zero double-mouth ghosting):
     0: Closed / bilabial (b, p, m) / silence
     1: Soft narrow crack (apical zh/ch/sh/zi/ci/si, f, soft close transition)
     2: Round O (o, uo, ong, お段)
     3: Spread smile I (i, yi, い段)
     4: Clear open A (a, ai, an, あ段)
     5: Emphatic open A+ (high-energy stressed A peaks only)
     6: Tight pursed U (u, ü, wu, う段)
     7: Calm half-open E (e, er, en, え段)
   - Static 2,000 lines (zh 1000 + ja 1000): pre-baked GPU MMS_FA millisecond RLE
   - Dynamic / AI / custom lines (zh + ja): zero-dep Text-Phoneme x Audio Voiced-Island Aligner
   ============================================================================ */
const _VISEME_OPEN_LEVEL = [0.0, 0.22, 0.54, 0.44, 0.78, 0.95, 0.36, 0.56];
const _BUCKET_TO_VISEME = { a: 4, o: 2, u: 6, i: 3, e: 7, s: 1 };

// Exact Japanese Hiragana / Katakana -> [bilabial, visemeId]
const _JA_KANA_ROWS = [
  ["あかさたなはやらかがざだわぁゃアカサタナハヤラカガザダワァャ", 0, 4],
  ["まばぱマバパ", 1, 4],
  ["いきしちにひりぎじぢゐぃイキシチニヒリギジヂヰィ", 0, 3],
  ["みびぴミビピ", 1, 3],
  ["うくすつぬふゆるぐずづぅゅウクスツヌフユルグズヅゥュヴ", 0, 6],
  ["むぶぷムブプ", 1, 6],
  ["えけせてねへれげぜでゑぇエケセテネヘレゲゼデヱェ", 0, 7],
  ["めべぺメベペ", 1, 7],
  ["おこそとのほよろごぞどをぉょオコソトノホヨロゴゾドヲォョ", 0, 2],
  ["もぼぽモボポ", 1, 2],
  ["っッ", 1, 0],
  ["んン", 0, 1],
];
const _JA_KANA_MAP = new Map();
for (const [chars, bilab, vid] of _JA_KANA_ROWS) {
  for (const ch of chars) _JA_KANA_MAP.set(ch, [bilab, vid]);
}

function _buildPhonemeLookupMaps(data) {
  if (!data || typeof data !== "object") return;
  if (data.zh_map && !zhCharVisMap) {
    const m = new Map();
    for (const [k, str] of Object.entries(data.zh_map)) {
      const bilab = k.startsWith("b") ? 1 : 0;
      const vid = _BUCKET_TO_VISEME[bilab ? k.slice(1) : k] ?? 7;
      for (const ch of str) m.set(ch, [bilab, vid]);
    }
    zhCharVisMap = m;
  }
  if (data.ja_map && !jaCharVisMap) {
    const m = new Map();
    for (const [k, str] of Object.entries(data.ja_map)) {
      const bilab = k.startsWith("b") ? 1 : 0;
      const vid = _BUCKET_TO_VISEME[bilab ? k.slice(1) : k] ?? 7;
      for (const ch of str) m.set(ch, [bilab, vid]);
    }
    jaCharVisMap = m;
  }
}

function ensureStaticLipSyncLoaded() {
  if (staticLipSyncData) return Promise.resolve(staticLipSyncData);
  if (staticLipSyncPromise) return staticLipSyncPromise;
  staticLipSyncPromise = fetch("/static/mascots/rinne_static_lipsync.json?v=2")
    .then((r) => (r.ok ? r.json() : null))
    .then((j) => {
      if (j && (j.zh || j.ja)) {
        staticLipSyncData = j;
        _buildPhonemeLookupMaps(j);
      }
      return staticLipSyncData;
    })
    .catch(() => null);
  return staticLipSyncPromise;
}

function _lookupStaticLipTrack(lineObj, lang) {
  if (!staticLipSyncData || !lineObj || lineObj.id == null) return null;
  if (lineObj.is_dynamic || lineObj.is_ai || lineObj.is_chat || lineObj.text_key) return null;
  const numId = Number(lineObj.id);
  if (!Number.isInteger(numId) || numId <= 0) return null;
  const lk = lang === "ja" ? "ja" : "zh";
  const bucket = staticLipSyncData[lk];
  if (!bucket) return null;
  const rle = bucket[String(numId)];
  if (!Array.isArray(rle) || rle.length < 2) return null;
  const fps = Number(staticLipSyncData.fps) || 100;
  return { kind: "rle", fps, rle, duration: (rle[rle.length - 2] || 0) / fps + 0.15 };
}

function _sampleRleViseme(rle, tCs) {
  const n = rle.length >> 1;
  if (n <= 0) return 0;
  if (tCs < rle[0]) return 0;
  let lo = 0, hi = n - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (rle[mid << 1] <= tCs) lo = mid;
    else hi = mid - 1;
  }
  return rle[(lo << 1) + 1] || 0;
}

function _textToClauseVisemes(text, lang) {
  const clauses = String(text || "")
    .split(/[，。！？、；：…,.!?;:\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const out = [];
  for (const cl of clauses) {
    const seq = [];
    let prevVowel = 7;
    for (let i = 0; i < cl.length; i++) {
      const ch = cl[i];
      if (ch === "ー" || ch === "〜" || ch === "~") {
        if (seq.length) seq.push(prevVowel);
        continue;
      }
      if (lang === "ja") {
        const km = _JA_KANA_MAP.get(ch);
        if (km) {
          if (km[0]) seq.push(0); // crisp b/p/m bilabial closure or sokuon
          if (km[1] !== 0) { seq.push(km[1]); prevVowel = km[1]; }
          continue;
        }
        const jm = jaCharVisMap && jaCharVisMap.get(ch);
        if (jm) {
          if (jm[0]) seq.push(0);
          seq.push(jm[1]);
          prevVowel = jm[1];
          continue;
        }
      } else {
        const zm = zhCharVisMap && zhCharVisMap.get(ch);
        if (zm) {
          if (zm[0]) seq.push(0); // crisp b/p/m bilabial closure!
          seq.push(zm[1]);
          prevVowel = zm[1];
          continue;
        }
      }
      // Latin letters / digits fallback (e.g. Steam, RPG, PS5)
      const lo = ch.toLowerCase();
      if (lo === "b" || lo === "p" || lo === "m") seq.push(0);
      else if (lo === "a") { seq.push(4); prevVowel = 4; }
      else if (lo === "o") { seq.push(2); prevVowel = 2; }
      else if (lo === "u" || lo === "w") { seq.push(6); prevVowel = 6; }
      else if (lo === "i" || lo === "y") { seq.push(3); prevVowel = 3; }
      else if (lo === "e") { seq.push(7); prevVowel = 7; }
      else if (/[\u4e00-\u9fff]/.test(ch)) { seq.push(7); prevVowel = 7; }
    }
    if (seq.length) out.push(seq);
  }
  return out;
}

async function _buildLipSyncTrackFromArrayBuffer(arrayBuf, text = "", lang = "zh") {
  if (!arrayBuf || arrayBuf.byteLength < 256 || !audioCtx) return null;
  try {
    const audioBuf = await audioCtx.decodeAudioData(arrayBuf.slice(0));
    const sr = audioBuf.sampleRate || 24000;
    const ch = audioBuf.getChannelData(0);
    const totalLen = ch.length;
    if (totalLen < 256) return null;

    // 10ms RMS grid (matches static RLE 100fps resolution)
    const hopSec = 0.010;
    const hop = Math.max(64, Math.round(sr * hopSec));
    const winLen = Math.min(1024, Math.max(192, Math.round(sr * 0.025)));
    const nCs = Math.max(1, Math.floor((totalLen - winLen) / hop) + 1);

    const rmsArr = new Float32Array(nCs);
    const voicedRms = [];
    for (let f = 0; f < nCs; f++) {
      const off = f * hop;
      if (off + winLen > totalLen) break;
      let sumSq = 0;
      for (let i = 0; i < winLen; i++) {
        const s = ch[off + i];
        sumSq += s * s;
      }
      const rms = Math.sqrt(sumSq / winLen);
      rmsArr[f] = rms;
      if (rms > 0.010) voicedRms.push(rms);
    }

    let p90 = 0.12, p95 = 0.14;
    if (voicedRms.length >= 5) {
      voicedRms.sort((a, b) => a - b);
      p90 = Math.max(0.035, voicedRms[Math.min(voicedRms.length - 1, Math.floor(voicedRms.length * 0.90))]);
      p95 = Math.max(p90, voicedRms[Math.min(voicedRms.length - 1, Math.floor(voicedRms.length * 0.95))]);
    } else if (voicedRms.length > 0) {
      p90 = p95 = Math.max(0.035, voicedRms[voicedRms.length - 1]);
    }
    const noiseFloor = Math.max(0.009, p90 * 0.13);

    // Smooth 3-frame RMS
    const smRms = new Float32Array(nCs);
    for (let f = 0; f < nCs; f++) {
      smRms[f] = rmsArr[Math.max(0, f - 1)] * 0.25 + rmsArr[f] * 0.50 + rmsArr[Math.min(nCs - 1, f + 1)] * 0.25;
    }

    // Extract voiced speech islands (bridging tiny < 80ms consonant dips)
    const rawIslands = [];
    let inV = false, stV = 0;
    for (let f = 0; f < nCs; f++) {
      if (smRms[f] > noiseFloor) {
        if (!inV) { inV = true; stV = f; }
      } else if (inV) {
        rawIslands.push([stV, f]);
        inV = false;
      }
    }
    if (inV) rawIslands.push([stV, nCs]);

    const islands = [];
    for (const isl of rawIslands) {
      if (islands.length && isl[0] - islands[islands.length - 1][1] < 8) {
        islands[islands.length - 1][1] = isl[1];
      } else if (isl[1] - isl[0] >= 4) {
        islands.push(isl);
      }
    }

    const clauses = _textToClauseVisemes(text, lang);
    const flatPhonemes = clauses.flat();
    const grid = new Uint8Array(nCs); // defaults to 0 (closed)

    if (islands.length && flatPhonemes.length) {
      // Distribute clause phonemes proportionally across detected voiced speech islands
      const totalVoicedTicks = islands.reduce((acc, x) => acc + (x[1] - x[0]), 0);
      // Weight bilabials (0) shorter (0.42x) than vowels (1.0x) for natural speech rhythm
      const weights = flatPhonemes.map((v) => (v === 0 ? 0.42 : 1.0));
      const totalW = weights.reduce((a, b) => a + b, 0) || 1;
      let cumW = 0;
      const pBounds = weights.map((w) => {
        const s = cumW / totalW;
        cumW += w;
        return [s, cumW / totalW];
      });

      let voicedCursor = 0;
      let pIdx = 0;
      for (const [ist, ien] of islands) {
        for (let t = ist; t < ien; t++) {
          const frac = voicedCursor / Math.max(1, totalVoicedTicks);
          while (pIdx + 1 < pBounds.length && frac >= pBounds[pIdx][1]) pIdx++;
          let v = flatPhonemes[pIdx] || 7;
          const e = smRms[t];
          if (e <= noiseFloor) {
            v = 0;
          } else {
            const normE = (e - noiseFloor) / (p90 - noiseFloor + 1e-5);
            if (v === 4 && e >= p95 * 0.92 && normE >= 0.90) v = 5;
            else if ((v === 4 || v === 5) && normE < 0.22) v = 7;
            else if ((v === 2 || v === 3 || v === 7) && normE < 0.14) v = 1;
          }
          grid[t] = v;
          voicedCursor++;
        }
      }
    } else {
      // Pure RMS fallback if text has no recognizable symbols
      for (let t = 0; t < nCs; t++) {
        const e = smRms[t];
        if (e <= noiseFloor) grid[t] = 0;
        else {
          const op = Math.min(1.0, (e - noiseFloor) / (p90 - noiseFloor + 1e-5));
          grid[t] = op < 0.28 ? 1 : (op < 0.64 ? 7 : 4);
        }
      }
    }

    // Anime anti-flicker cleanup (>= 60ms vowel hold, >= 40ms bilabial closure) + graceful close step-down
    let segs = [];
    let cur = grid[0], segSt = 0;
    for (let t = 1; t < nCs; t++) {
      if (grid[t] !== cur) {
        segs.push([segSt, t, cur]);
        segSt = t;
        cur = grid[t];
      }
    }
    segs.push([segSt, nCs, cur]);

    const mergeAdj = (arr) => {
      const m = [];
      for (const s of arr) {
        if (m.length && m[m.length - 1][2] === s[2]) m[m.length - 1][1] = s[1];
        else m.push([s[0], s[1], s[2]]);
      }
      return m;
    };

    for (const minV of [4, 6]) {
      let changed = true;
      while (changed && segs.length > 1) {
        changed = false;
        for (let i = 0; i < segs.length; i++) {
          const [st, en, v] = segs[i];
          const req = v === 0 ? 4 : minV;
          if (en - st < req) {
            const p = i > 0 ? segs[i - 1] : null;
            const nx = i + 1 < segs.length ? segs[i + 1] : null;
            if (p && nx) {
              if ((p[1] - p[0]) >= (nx[1] - nx[0])) p[1] = en;
              else nx[0] = st;
            } else if (p) p[1] = en;
            else if (nx) nx[0] = st;
            segs.splice(i, 1);
            changed = true;
            break;
          }
        }
        segs = mergeAdj(segs);
      }
    }

    const polished = [];
    for (const [st, en, v] of segs) {
      if (polished.length && (polished[polished.length - 1][2] === 4 || polished[polished.length - 1][2] === 5) && v === 0 && (en - st) >= 10) {
        polished.push([st, st + 4, 1], [st + 4, en, 0]);
      } else {
        polished.push([st, en, v]);
      }
    }
    const finalSegs = mergeAdj(polished);
    if (finalSegs.length && finalSegs[finalSegs.length - 1][2] !== 0) {
      finalSegs.push([nCs, nCs + 1, 0]);
    }
    const rle = [];
    for (const [st, _en, v] of finalSegs) rle.push(st, v);
    return { kind: "rle", fps: 100, rle, duration: audioBuf.duration || (nCs * hopSec) };
  } catch {
    return null;
  }
}

function updateAudioAmplitude(dt) {
  const playingNow = Boolean(
    isSpeaking && currentAudio && !currentAudio.paused && !currentAudio.ended
  );
  const openBaseFace = (FACE_MOUTH_MODE[currFaceKey] || 0) > 0.2 || (FACE_MOUTH_MODE[prevFaceKey] || 0) > 0.2;

  if (!playingNow && (!isSpeaking || !audioAnalyser || !audioDataArr)) {
    const kDecay = 1 - Math.exp(-dt * 14.0);
    voiceEnergy += (0 - voiceEnergy) * kDecay;
    mouthOpen   += (0 - mouthOpen)   * kDecay;
    mouthWide   += (0 - mouthWide)   * kDecay;
    mouthRound  += (0 - mouthRound)  * kDecay;
    mouthSib    += (0 - mouthSib)    * kDecay;
    mouthIdxPrev = 0;
    mouthIdxCurr = 0;
    mouthFrameMix = 1.0;
    // After finishing a spoken line on an open-mouth base face (laugh/wink/curious/sleepy),
    // keep her mouth gently closed (Frame 0) until the expression relaxes back to idle!
    const holdClosed = openBaseFace && lastSpeechEndedAt > 0 && (performance.now() - lastSpeechEndedAt) < 18500 && (speechTimer > 0 || exprIdleTimer > 0);
    const idleTargetActive = holdClosed ? 1.0 : 0.0;
    mouthActive += (idleTargetActive - mouthActive) * Math.min(1, dt * 16.0);
    return;
  }

  // Crisp anime cel hard-cut (ZERO double-mouth ghosting!)
  mouthFrameMix = 1.0;

  // Path 1 (Preferred): Forced-Aligned / Text-Aligned 8-Viseme RLE synced to currentAudio.currentTime (+30ms anticipation)
  if (activeLipTrack && activeLipTrack.kind === "rle" && currentAudio) {
    const tLook = (Number(currentAudio.currentTime) || 0) + 0.030;
    const tr = activeLipTrack;
    let nextIdx = 0;
    if (playingNow && tLook >= 0 && tLook <= tr.duration + 0.05) {
      nextIdx = _sampleRleViseme(tr.rle, Math.round(tLook * (tr.fps || 100)));
    }
    const targetOpen = _VISEME_OPEN_LEVEL[nextIdx] ?? 0;
    const kEnv = 1 - Math.exp(-dt * 18.0);
    mouthOpen   += (targetOpen - mouthOpen) * kEnv;
    voiceEnergy += (targetOpen - voiceEnergy) * kEnv;
    // Also populate formant-style channels so VRM BlendShapes stay synced
    const tWide  = (nextIdx === 3 ? 0.92 : (nextIdx === 7 ? 0.55 : 0.08));
    const tRound = (nextIdx === 2 ? 0.90 : (nextIdx === 6 ? 0.85 : 0.05));
    mouthWide  += (tWide  - mouthWide)  * kEnv;
    mouthRound += (tRound - mouthRound) * kEnv;

    if (nextIdx !== mouthIdxCurr) {
      mouthIdxPrev = mouthIdxCurr;
      mouthIdxCurr = nextIdx;
    }
    // Keep mouth atlas 100% active during speech EVEN on frame 0 (closed/bilabial) so open-mouth base faces close cleanly!
    const targetActive = playingNow ? 1.0 : (openBaseFace ? 1.0 : 0.0);
    mouthActive += (targetActive - mouthActive) * Math.min(1, dt * 28.0);
    return;
  }

  // Path 2 (Real-time fallback if RLE track isn't ready yet): Calm 110ms cadence over 0 -> 1 -> 7 -> 4
  if (!audioAnalyser || !audioDataArr) return;
  audioAnalyser.getByteTimeDomainData(audioDataArr);
  let sum = 0;
  for (let i = 0; i < audioDataArr.length; i++) {
    const v = (audioDataArr[i] - 128) / 128;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / audioDataArr.length);
  if (rms > rollingPeakRms) rollingPeakRms += (rms - rollingPeakRms) * 0.25;
  else rollingPeakRms = Math.max(0.075, rollingPeakRms * (1 - dt * 0.20));
  const floor = Math.max(0.014, rollingPeakRms * 0.14);
  const targetOpen = rms <= floor ? 0 : Math.min(1.0, (rms - floor) / (rollingPeakRms - floor + 1e-4));
  const kOpen = 1 - Math.exp(-dt * 14.0);
  mouthOpen   += (targetOpen - mouthOpen) * kOpen;
  voiceEnergy += (targetOpen - voiceEnergy) * kOpen;

  lipStepAccum += dt;
  if (lipStepAccum >= 0.110) {
    lipStepAccum = 0;
    let nextIdx = 0;
    if (mouthOpen < 0.10) nextIdx = (mouthIdxCurr === 4 || mouthIdxCurr === 5) ? 1 : 0;
    else if (mouthOpen < 0.34) nextIdx = 1;
    else if (mouthOpen < 0.68) nextIdx = 7;
    else nextIdx = 4;
    if (nextIdx !== mouthIdxCurr) {
      mouthIdxPrev = mouthIdxCurr;
      mouthIdxCurr = nextIdx;
    }
  }
  const targetActive = playingNow ? 1.0 : (openBaseFace ? 1.0 : 0.0);
  mouthActive += (targetActive - mouthActive) * Math.min(1, dt * 24.0);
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
      blinkPhase += dt * 9.6;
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

    spHeadY.target = gx * 0.20 + activeExpr.turnY + Math.sin(t * 0.55) * 0.016 + dragHold.headY;
    spHeadX.target = -gy * 0.12 + activeExpr.nodX + speakNod + (isPetting ? 0.055 : 0) + dragHold.headX;
    spHeadZ.target = activeExpr.tiltZ + Math.sin(t * 0.85) * 0.010 + speakTilt + petLeanZ + gx * 0.025 + dragHold.headZ;
    spLeanZ.target = activeExpr.leanZ + (isPetting ? 0.07 : 0);

    const hy = spHeadY.step(dt);
    const hx = spHeadX.step(dt);
    const hz = spHeadZ.step(dt);
    const lz = spLeanZ.step(dt);

    spHairX.target = -spHeadY.vel * 0.32 - spHeadZ.vel * 1.15 + Math.sin(t * 1.35) * 0.14;
    spHairY.target = -spHeadX.vel * 0.25 + Math.cos(t * 1.65) * 0.08;
    const hairX = spHairX.step(dt);
    const hairY = spHairY.step(dt);

    spBangsLift.target = dragHold.bangsLift;
    spBangsSwing.target = dragHold.bangsSwing + (Math.abs(spHeadZ.vel) > 0.08 ? (-spHeadZ.vel * 0.14) : 0.0);
    spBangsPart.target = dragHold.bangsPart;
    let bangsLift = spBangsLift.step(dt);
    let bangsSwing = spBangsSwing.step(dt);
    let bangsPart = spBangsPart.step(dt);
    let effBangsFocusX = bangsFocusX;

    // Left & Right articulated side-hair locks (coupled softly to head-tilt inertia + direct drag!)
    const headSideInertia = Math.abs(spHeadZ.vel) > 0.06 ? (-spHeadZ.vel * 0.32) : 0.0;
    spSideHairLX.target = dragHold.sideLX + headSideInertia;
    spSideHairLY.target = dragHold.sideLY;
    spSideHairRX.target = dragHold.sideRX + headSideInertia;
    spSideHairRY.target = dragHold.sideRY;
    let sideHairLX = spSideHairLX.step(dt);
    let sideHairLY = spSideHairLY.step(dt);
    let sideHairRX = spSideHairRX.step(dt);
    let sideHairRY = spSideHairRY.step(dt);

    spBraidSwingX.target = dragHold.braidX + (Math.abs(spHeadZ.vel) > 0.06 ? (-spHeadZ.vel * 0.46) : 0.0);
    spBraidLiftY.target = dragHold.braidY;
    let braidSwingX = spBraidSwingX.step(dt);
    let braidLiftY = spBraidLiftY.step(dt);

    spHandX.target = dragHold.handX;
    spHandY.target = dragHold.handY;
    let handMoveX = spHandX.step(dt);
    let handMoveY = spHandY.step(dt);

    spCloakPullX.target = dragHold.cloakX;
    spCloakPullY.target = dragHold.cloakY;
    let cloakPullX = spCloakPullX.step(dt);
    let cloakPullY = spCloakPullY.step(dt);

    spClaspGlow.target = hoverZone === "clasp" ? 0.65 : 0.0;
    let claspGlow = Math.max(0, spClaspGlow.step(dt));

    if (earBlushTimer > 0) earBlushTimer = Math.max(0, earBlushTimer - dt);
    if (touchGlowTimer > 0) touchGlowTimer = Math.max(0, touchGlowTimer - dt);

    spSquish.target = isPetting ? 0.36 + Math.sin(t * 5.4) * 0.08 : 0.0;
    let squish = spSquish.step(dt);
    spPokeX.target = dragHold.pokeX;
    spPokeY.target = dragHold.pokeY;
    let pokeX = spPokeX.step(dt);
    let pokeY = spPokeY.step(dt);
    let effPokeUvX = pokeUv.x;
    let effPokeUvY = pokeUv.y;
    let effCloakUvX = cloakUv.x;
    let effCloakUvY = cloakUv.y;

    spBlush.target = Math.min(
      1.0,
      activeExpr.blush
        + (isPetting ? 0.45 : 0)
        + (hoverZone === "cheek" ? 0.22 : 0)
        + (hoverZone === "ear" ? 0.42 : 0)
        + (hoverZone === "collar" ? 0.14 : 0)
        + (earBlushTimer > 0 ? 0.55 : 0)
    );
    const blush = spBlush.step(dt);

    spEarBlush.target = Math.min(
      1.0,
      (hoverZone === "ear" ? 0.52 : 0.0)
        + (earBlushTimer > 0 ? Math.min(0.95, 0.35 + earBlushTimer * 0.25) : 0.0)
    );
    let earBlush = Math.max(0, spEarBlush.step(dt));

    spTouchGlow.target = touchGlowTimer > 0 ? Math.min(1.0, touchGlowTimer * 2.2) : 0.0;
    let touchGlow = Math.max(0, spTouchGlow.step(dt));

    spSnowGustX.target = 0.0;
    spSnowGustY.target = 0.0;
    const snowGustX = spSnowGustX.step(dt);
    const snowGustY = spSnowGustY.step(dt);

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
      if (typeof testPoseOverride.sideHairLX === "number") sideHairLX = testPoseOverride.sideHairLX;
      if (typeof testPoseOverride.sideHairLY === "number") sideHairLY = testPoseOverride.sideHairLY;
      if (typeof testPoseOverride.sideHairRX === "number") sideHairRX = testPoseOverride.sideHairRX;
      if (typeof testPoseOverride.sideHairRY === "number") sideHairRY = testPoseOverride.sideHairRY;
      if (typeof testPoseOverride.braidSwingX === "number") braidSwingX = testPoseOverride.braidSwingX;
      if (typeof testPoseOverride.braidLiftY === "number") braidLiftY = testPoseOverride.braidLiftY;
      if (typeof testPoseOverride.handMoveX === "number") handMoveX = testPoseOverride.handMoveX;
      if (typeof testPoseOverride.handMoveY === "number") handMoveY = testPoseOverride.handMoveY;
      if (typeof testPoseOverride.cloakPullX === "number") cloakPullX = testPoseOverride.cloakPullX;
      if (typeof testPoseOverride.cloakPullY === "number") cloakPullY = testPoseOverride.cloakPullY;
      if (typeof testPoseOverride.cloakUvX === "number") effCloakUvX = testPoseOverride.cloakUvX;
      if (typeof testPoseOverride.cloakUvY === "number") effCloakUvY = testPoseOverride.cloakUvY;
      if (typeof testPoseOverride.claspGlow === "number") claspGlow = testPoseOverride.claspGlow;
      if (typeof testPoseOverride.earBlush === "number") earBlush = testPoseOverride.earBlush;
      if (typeof testPoseOverride.touchGlow === "number") touchGlow = testPoseOverride.touchGlow;
      if (typeof testPoseOverride.squish === "number") squish = testPoseOverride.squish;
      if (typeof testPoseOverride.pokeX === "number") pokeX = testPoseOverride.pokeX;
      if (typeof testPoseOverride.pokeY === "number") pokeY = testPoseOverride.pokeY;
      if (typeof testPoseOverride.pokeUvX === "number") effPokeUvX = testPoseOverride.pokeUvX;
      if (typeof testPoseOverride.pokeUvY === "number") effPokeUvY = testPoseOverride.pokeUvY;
    }

    stepSnowField(snowBackPoints, dt, t, 0.12, snowGustX * 0.7, snowGustY * 0.7);
    stepSnowField(snowFrontPoints, dt, t, 0.17, snowGustX * 1.15, snowGustY * 1.15);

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
      u.uSideHairL.value.set(sideHairLX, sideHairLY);
      u.uSideHairR.value.set(sideHairRX, sideHairRY);
      u.uBraidSwing.value.set(braidSwingX, braidLiftY);
      u.uHandMove.value.set(handMoveX, handMoveY);
      u.uCloakUv.value.set(effCloakUvX, effCloakUvY);
      u.uCloakPull.value.set(cloakPullX, cloakPullY);
      u.uClaspGlow.value = claspGlow;
      u.uBlush.value = blush;
      u.uEarBlush.value = earBlush;
      u.uTouchGlowUv.value.set(touchGlowUv.x, touchGlowUv.y);
      u.uTouchGlow.value = touchGlow;
      u.uTouchGlowCol.value.set(touchGlowCol[0], touchGlowCol[1], touchGlowCol[2]);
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
      u.uPokeUv.value.set(effPokeUvX, effPokeUvY);
      u.uPokeVec.value.set(pokeX, pokeY);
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
  clearTimeout(thinkingTimer);
  thinkingTimer = 0;
  chatSynthInFlight = false;
  if (audioFetchCtrl) { try { audioFetchCtrl.abort(); } catch { } audioFetchCtrl = null; }
  if (currentAudio) {
    try { currentAudio.pause(); currentAudio.currentTime = 0; } catch { }
  }
  isSpeaking = false;
  _resetLipSyncState(Boolean(immediateLipReset));
  auditioningPresetId = "";
  if (dotEl && !chatInFlight) dotEl.classList.remove("speaking", "thinking");
  else if (dotEl) dotEl.classList.remove("speaking");
  _updateAuditionBtnStates();
  _syncChatStatusBadge();
}

function ensureAudioElementAndAnalyser() {
  if (!currentAudio) {
    currentAudio = new Audio();
    currentAudio.preload = "auto";
    const onStop = () => {
      isSpeaking = false;
      chatSynthInFlight = false;
      lastSpeechEndedAt = performance.now();
      _resetLipSyncState(false);
      auditioningPresetId = "";
      if (dotEl) dotEl.classList.remove("speaking");
      _updateAuditionBtnStates();
      _syncChatStatusBadge();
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

async function speakLineVoice(lineObj, presetOverride = "", forcePlay = false, isAudition = false, opts = {}) {
  stopCurrentVoice(true);
  if ((!voiceEnabled && !forcePlay) || !lineObj) return;
  const lang = voiceLang === "ja" ? "ja" : "zh";
  const text = (lang === "ja" ? lineObj.ja : lineObj.zh) || lineObj.zh || "";
  const mood = lineObj.mood || "warm";
  const effPreset = presetOverride || voicePreset;
  const isRealtimeChat = Boolean(opts && opts.realtimeChat);
  if (!text.trim()) return;

  const mySeq = voicePlaySeq;
  const cacheKey = `${effPreset}|${lang}|${lineObj.id || ""}|${isAudition ? "aud" : (isRealtimeChat ? "chat" : "dlg")}|${text}`;
  const ctrl = new AbortController();
  audioFetchCtrl = ctrl;
  if (presetOverride) {
    auditioningPresetId = presetOverride;
    _updateAuditionBtnStates();
  }

  try {
    let blobUrl = ttsBlobCache.get(cacheKey);
    let rawArrayBuf = null;
    const tFetchStart = performance.now();
    if (blobUrl) {
      // Refresh LRU position on hit
      ttsBlobCache.delete(cacheKey);
      ttsBlobCache.set(cacheKey, blobUrl);
    } else {
      if (isRealtimeChat) {
        chatSynthInFlight = true;
        _syncChatStatusBadge();
      }
      if ((voiceMode === "realtime" || isRealtimeChat) && dotEl) {
        clearTimeout(thinkingTimer);
        thinkingTimer = setTimeout(() => {
          if (mySeq === voicePlaySeq && dotEl && !isSpeaking) dotEl.classList.add("thinking");
        }, isRealtimeChat ? 120 : 220);
      }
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
          realtime_chat: isRealtimeChat,
        }),
        signal: ctrl.signal,
      });
      clearTimeout(thinkingTimer);
      thinkingTimer = 0;
      chatSynthInFlight = false;
      if (dotEl && !chatInFlight) dotEl.classList.remove("thinking");
      if (mySeq !== voicePlaySeq || ctrl.signal.aborted || resp.status !== 200) {
        if (mySeq === voicePlaySeq) {
          auditioningPresetId = "";
          _updateAuditionBtnStates();
          _syncChatStatusBadge();
        }
        return;
      }
      const blob = await resp.blob();
      if (mySeq !== voicePlaySeq || ctrl.signal.aborted || !blob || blob.size < 400) {
        if (mySeq === voicePlaySeq) {
          auditioningPresetId = "";
          _updateAuditionBtnStates();
          _syncChatStatusBadge();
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

    // Priority 0: Pre-baked GPU MMS_FA millisecond forced-alignment timeline (all 2,000 zh+ja static lines!)
    if (!staticLipSyncData) {
      const staticProm = ensureStaticLipSyncLoaded();
      await Promise.race([staticProm, new Promise((r) => setTimeout(r, 250))]);
      if (!staticLipSyncData) {
        staticProm.then(() => {
          if (mySeq === voicePlaySeq && isSpeaking && !isAudition) {
            const lateTr = _lookupStaticLipTrack(lineObj, lang);
            if (lateTr) activeLipTrack = lateTr;
          }
        });
      }
    }
    let lipTrack = (!isAudition ? _lookupStaticLipTrack(lineObj, lang) : null) || ttsLipTrackCache.get(cacheKey) || null;
    // Priority 1: Dynamic / AI / Chat / Audition lines -> exact Text-Phoneme x Audio Voiced-Island Alignment (<2ms)
    if (!lipTrack) {
      if (!rawArrayBuf && blobUrl) {
        try { rawArrayBuf = await fetch(blobUrl).then((r) => r.arrayBuffer()); } catch { rawArrayBuf = null; }
      }
      if (rawArrayBuf) {
        const trackProm = _buildLipSyncTrackFromArrayBuffer(rawArrayBuf, text, lang).then((tr) => {
          if (tr) {
            ttsLipTrackCache.set(cacheKey, tr);
            if (mySeq === voicePlaySeq && isSpeaking) activeLipTrack = tr;
          }
          return tr;
        });
        lipTrack = await Promise.race([trackProm, new Promise((r) => setTimeout(() => r(null), 70))]);
      }
    }
    if (mySeq !== voicePlaySeq || ctrl.signal.aborted) return;

    activeLipTrack = lipTrack;
    currentAudio.src = blobUrl;
    isSpeaking = true;
    chatSynthInFlight = false;
    if (dotEl) {
      dotEl.classList.remove("thinking");
      dotEl.classList.add("speaking");
    }
    _syncChatStatusBadge();
    // If real-time GPU synthesis took >450ms, keep subtitle fresh through playback & softly sync dynamic pool (skip for ephemeral 1-on-1 chat)
    if (performance.now() - tFetchStart > 450 && !isAudition) {
      showSubtitle(lineObj);
      if (!isRealtimeChat) setTimeout(() => refreshBakedDynamicPool(), 1800);
    }
    await currentAudio.play().catch(() => {
      if (mySeq !== voicePlaySeq) return;
      isSpeaking = false;
      chatSynthInFlight = false;
      _resetLipSyncState(true);
      auditioningPresetId = "";
      if (dotEl) dotEl.classList.remove("speaking", "thinking");
      _updateAuditionBtnStates();
      _syncChatStatusBadge();
    });
  } catch {
    if (mySeq !== voicePlaySeq) return;
    clearTimeout(thinkingTimer);
    thinkingTimer = 0;
    isSpeaking = false;
    chatSynthInFlight = false;
    _resetLipSyncState(true);
    auditioningPresetId = "";
    if (dotEl && !chatInFlight) dotEl.classList.remove("speaking", "thinking");
    else if (dotEl) dotEl.classList.remove("speaking");
    _updateAuditionBtnStates();
    _syncChatStatusBadge();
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
  // Normalize fine sub-zones to canonical 10 achievement zones so counters stay 100% aligned
  const canon = (zone === "side_hair_l" || zone === "side_hair_r") ? "bangs"
    : (zone === "nose") ? "eyes"
    : (zone === "chin") ? "mouth"
    : (zone === "collar") ? "cloak"
    : zone;
  window.gcRecordEvent("rinne_talks", 1);
  if (canon === "headpat") window.gcRecordEvent("rinne_headpats", 1);
  else if (canon === "bangs" || canon === "braid") window.gcRecordEvent("rinne_hair_touches", 1);
  else if (canon === "cheek" || canon === "ear" || canon === "cloak") window.gcRecordEvent("rinne_shy_touches", 1);
  else if (canon === "clasp") window.gcRecordEvent("rinne_clasp_touches", 1);

  if (_RINNE_TOUCH_ZONES.has(canon)) {
    try {
      const raw = JSON.parse(localStorage.getItem("gc_rinne_zones_touched") || "[]");
      const set = new Set(Array.isArray(raw) ? raw : []);
      const prevSz = set.size;
      set.add(canon);
      if (set.size !== prevSz || (!_rinneZonesSyncedOnce && set.size > 0)) {
        _rinneZonesSyncedOnce = true;
        localStorage.setItem("gc_rinne_zones_touched", JSON.stringify([...set]));
        window.gcRecordEvent("rinne_zones_count", set.size);
      }
    } catch { }
  }
}

function _canTriggerHoverDialogue(now, lastZoneAt) {
  if (isSpeaking || chatInFlight) return false;
  if (lastSpeechEndedAt && now - lastSpeechEndedAt < 3000) return false;
  if (lastTouchDialogueAt && now - lastTouchDialogueAt < 9000) return false;
  if (lastZoneAt && now - lastZoneAt < 13000) return false;
  return true;
}

function _canTriggerClickDialogue(now) {
  if (isSpeaking || chatInFlight) return false;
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
      voiceMode = st.voice_mode === "realtime" ? "realtime" : "async_only";
      aiMode = Boolean(st.ai_mode);
      hasAiKey = Boolean(st.has_ai_key);
      chatModelName = String(st.chat_model || "");
      chatProviderName = String(st.chat_provider || "");
      if (st.context) libContext = st.context;
      _syncGlobalEntryVisibility();
      syncTopBarControls();
      _syncChatModelBtn();
    }
  } catch { }

  if (!linesLoaded) {
    try {
      const res = await fetch("/api/rinne/lines").then((r) => r.json());
      if (res && Array.isArray(res.lines) && res.lines.length) {
        allLines = res.lines;
        linesLoaded = true;
        ensureStaticLipSyncLoaded();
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
  const curVoiceMode = (vp.voice_mode === "realtime") ? "realtime" : "async_only";
  voiceMode = curVoiceMode;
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

  const vramTxt = (canLocal && wk.loaded && wk.vram_mb > 0)
    ? ` · 显存 ${Number(wk.vram_mb)} MB${wk.dual_graph ? " · ⚡双图" : ""}`
    : "";
  const pol = pk.policy || {};
  const aiNewsH = Number(pol.ai_news_ttl_hours || 24);
  const aiDefH = Number(pol.ai_ttl_hours || 48);

  const modeRowHtml = canLocal ? `
    <div class="s3d-model-tiers s3d-voice-modes" role="radiogroup" aria-label="语音生成模式">
      <button
        type="button"
        class="s3d-tier-btn s3d-mode-btn ${curVoiceMode === "realtime" ? "active" : ""}"
        data-mode="realtime"
        role="radio"
        aria-checked="${curVoiceMode === "realtime" ? "true" : "false"}"
        title="启用全双图 CUDA Graph 实时发声：未预烤的 AI 台词与动态库台词约 1.2–1.7 秒直接发声并自动缓存复用；开启游戏立即释放显存"
      >
        <span class="s3d-tier-top">
          <span class="s3d-tier-name">⚡ 实时对话</span>
          <span class="s3d-tier-size">~1.5s</span>
        </span>
        <span class="s3d-mode-desc">双图实时发声 + 异步烘焙</span>
      </button>
      <button
        type="button"
        class="s3d-tier-btn s3d-mode-btn ${curVoiceMode === "async_only" ? "active" : ""}"
        data-mode="async_only"
        role="radio"
        aria-checked="${curVoiceMode === "async_only" ? "true" : "false"}"
        title="仅播放预烘焙语音，聊天绝不临时唤醒显卡；未烘焙台词保持静音并排队等空闲异步生成"
      >
        <span class="s3d-tier-top">
          <span class="s3d-tier-name">💎 仅异步精修</span>
          <span class="s3d-tier-size">0 等待</span>
        </span>
        <span class="s3d-mode-desc">仅后台烘焙 · 不临时占显存</span>
      </button>
    </div>
  ` : "";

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

  const staticTot = Number(pk.static_total || 1000);
  const staticZh = Number(pk.static_zh_baked || 0);
  const staticJa = Number(pk.static_ja_baked || 0);
  const staticMissing = staticZh < staticTot || staticJa < staticTot;

  const staticInstallHtml = staticMissing ? `
    <div class="s3d-vp-ops" style="margin-top:4px;margin-bottom:4px">
      <button type="button" class="s3d-ico active" id="s3dBtnInstallStaticPack" title="优先自动解压同目录/根目录已下载的语音压缩包，未找到时自动从 GitHub Releases 双通道下载并解压 2,000 句中/日语音">📥 一键下载并解压语音包 (${staticZh + staticJa}/${staticTot * 2})</button>
      <button type="button" class="s3d-ico" id="s3dBtnImportStaticZip" title="选择本机已下载的 GameChronicle-*-rinne-voice-pack.zip 自动解压安装">📂 导入语音 .zip</button>
      <input type="file" id="s3dInputStaticZip" accept=".zip" style="display:none" />
    </div>
  ` : "";

  panel.innerHTML = `
    <div class="s3d-vp-head">${badge}${vramTxt}</div>
    <div class="s3d-vp-stat">${statTxt}</div>
    ${staticInstallHtml}
    ${canLocal ? `
      ${modeRowHtml}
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

  const btnInstallStatic = document.getElementById("s3dBtnInstallStaticPack");
  if (btnInstallStatic) {
    btnInstallStatic.addEventListener("click", async () => {
      btnInstallStatic.disabled = true;
      try {
        const res = await fetch("/api/rinne/voice-pack/install-static", { method: "POST" }).then((r) => r.json());
        if (res && res.ok) {
          const attached = (res.task && typeof window.attachSubmittedTask === "function")
            ? window.attachSubmittedTask(res.task, true)
            : false;
          if (typeof window.toast === "function") {
            window.toast(attached ? "已启动凛音 2,000 句语音包自动安装，可在右下角查看进度" : "已启动凛音 2,000 句语音包自动安装任务");
          }
        } else {
          if (typeof window.toast === "function") window.toast((res && res.detail) || "启动语音包安装失败", true);
        }
      } catch (err) {
        if (typeof window.toast === "function") window.toast("语音包安装失败：" + (err && err.message ? err.message : err), true);
      } finally {
        btnInstallStatic.disabled = false;
      }
    });
  }
  const btnImportZip = document.getElementById("s3dBtnImportStaticZip");
  const inpImportZip = document.getElementById("s3dInputStaticZip");
  if (btnImportZip && inpImportZip) {
    btnImportZip.addEventListener("click", () => inpImportZip.click());
    inpImportZip.addEventListener("change", async () => {
      const f = inpImportZip.files && inpImportZip.files[0];
      inpImportZip.value = "";
      if (!f) return;
      btnImportZip.disabled = true;
      btnImportZip.textContent = "⏳ 解压中...";
      try {
        const fd = new FormData();
        fd.append("file", f);
        const res = await fetch("/api/rinne/voice-pack/import-zip", { method: "POST", body: fd }).then((r) => r.json());
        if (res && res.ok) {
          if (res.voice_pack && voicePresetsMeta) {
            voicePresetsMeta.voice_pack = res.voice_pack;
            renderVoicePackPanel();
          } else {
            await loadVoicePresetsList();
          }
          if (typeof window.toast === "function") window.toast(res.summary_text || "凛音语音包导入解压完成");
        } else {
          if (typeof window.toast === "function") window.toast((res && res.detail) || "导入解压失败", true);
        }
      } catch (err) {
        if (typeof window.toast === "function") window.toast("导入失败：" + (err && err.message ? err.message : err), true);
      } finally {
        btnImportZip.disabled = false;
      }
    });
  }

  panel.querySelectorAll(".s3d-mode-btn").forEach((modeBtn) => {
    modeBtn.addEventListener("click", async () => {
      if (modeBtn.disabled || modeBtn.classList.contains("active")) return;
      const nextMode = modeBtn.dataset.mode === "realtime" ? "realtime" : "async_only";
      const allModeBtns = Array.from(panel.querySelectorAll(".s3d-mode-btn"));
      allModeBtns.forEach((b) => { b.disabled = true; });
      try {
        await persistRinneSetting({ voice_mode: nextMode });
        voiceMode = nextMode;
        if (voicePresetsMeta && voicePresetsMeta.voice_pack) {
          voicePresetsMeta.voice_pack.voice_mode = nextMode;
          renderVoicePackPanel();
        } else {
          await loadVoicePresetsList();
        }
        if (typeof window.toast === "function") {
          window.toast(
            nextMode === "realtime"
              ? `已开启「实时对话模式」：${activeTier} 双图加速 1–2 秒实时发声（玩游戏自动释放显存）`
              : "已切回「仅异步精修模式」：仅秒播预烘焙语音，绝不临时唤醒显卡"
          );
        }
      } catch (e) {
        allModeBtns.forEach((b) => { b.disabled = false; });
        if (typeof window.toast === "function") window.toast((e && e.message) || "切换模式失败", true);
      }
    });
  });

  panel.querySelectorAll(".s3d-tier-btn:not(.s3d-mode-btn)").forEach((tierBtn) => {
    tierBtn.addEventListener("click", async () => {
      if (tierBtn.disabled || tierBtn.classList.contains("active")) return;
      const tierId = tierBtn.dataset.tier || "";
      const tierLabel = tierBtn.dataset.tierLabel || tierId;
      if (!tierId) return;
      const allTierBtns = Array.from(panel.querySelectorAll(".s3d-tier-btn:not(.s3d-mode-btn)"));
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

function _resetDragHold() {
  dragHold.bangsLift = 0; dragHold.bangsSwing = 0; dragHold.bangsPart = 0;
  dragHold.sideLX = 0; dragHold.sideLY = 0; dragHold.sideRX = 0; dragHold.sideRY = 0;
  dragHold.braidX = 0; dragHold.braidY = 0;
  dragHold.handX = 0; dragHold.handY = 0;
  dragHold.cloakX = 0; dragHold.cloakY = 0;
  dragHold.pokeX = 0; dragHold.pokeY = 0;
  dragHold.headZ = 0; dragHold.headX = 0; dragHold.headY = 0;
}

function _pulseTouchGlow(tu, tvGl, col = [0.95, 0.97, 1.0], dur = 0.45) {
  touchGlowUv = { x: Math.max(0.05, Math.min(0.95, tu)), y: Math.max(0.05, Math.min(0.95, tvGl)) };
  touchGlowCol = col;
  touchGlowTimer = Math.max(touchGlowTimer, dur);
}

function handleStagePointerDown(e) {
  if (!stageEl || document.hidden) return;
  // Only left mouse button (or touch primary contact) initiates petting / hair strokes / grabs
  if (e.pointerType === "mouse" && e.button !== 0) return;
  const r = refreshStageRect();
  stagePointerDown = true;
  stageDragTotal = 0;
  suppressNextStageClick = false;
  _resetDragHold();
  if (r) {
    const ux = (e.clientX - r.left) / Math.max(1, r.width);
    const uy = (e.clientY - r.top) / Math.max(1, r.height);
    const { tu, tvGl } = screenToTexUv(ux, uy);
    activeDragZone = detectHitZone(ux, uy);
    dragStartTex = { tu, tvGl };
    if (activeDragZone === "cloak" || activeDragZone === "collar") {
      cloakUv = { x: tu, y: tvGl };
    } else if (activeDragZone === "cheek" || activeDragZone === "mouth" || activeDragZone === "nose" || activeDragZone === "chin") {
      pokeUv = { x: tu, y: tvGl };
    }
  } else {
    activeDragZone = "";
  }
  lastPetX = e.clientX;
  lastPetY = e.clientY;
  lastPetAt = performance.now();
  try { stageEl.setPointerCapture(e.pointerId); } catch { }
}

function endStagePointer(e) {
  if (!stagePointerDown) return;
  stagePointerDown = false;
  activeDragZone = "";
  _resetDragHold();
  if (stageDragTotal > 8) suppressNextStageClick = true;
  petStrokeAccum = 0;
  bangsStrokeAccum = 0;
  braidSwingAccum = 0;
  cloakStrokeAccum = 0;
  handStrokeAccum = 0;
  cheekStrokeAccum = 0;
  claspStrokeAccum = 0;
  earStrokeAccum = 0;
  faceDetailStrokeAccum = 0;
  if (stageEl) stageEl.classList.remove("petting");
  if (e && e.pointerId != null && stageEl) {
    try {
      if (stageEl.hasPointerCapture(e.pointerId)) stageEl.releasePointerCapture(e.pointerId);
    } catch { }
  }
}

const _HAIR_FLOW_ZONES = new Set(["headpat", "bangs", "side_hair_l", "side_hair_r", "braid"]);

function handleStagePointerMove(e) {
  if (!stageEl || document.hidden) return;
  const r = cachedStageRect || refreshStageRect();
  if (!r) return;
  const ux = (e.clientX - r.left) / Math.max(1, r.width);
  const uy = (e.clientY - r.top) / Math.max(1, r.height);
  const { tu, tvGl } = screenToTexUv(ux, uy);
  const hovered = detectHitZone(ux, uy);
  hoverZone = hovered;
  stageEl.classList.toggle(
    "zone-headpat",
    hovered === "headpat" || hovered === "bangs" || hovered === "side_hair_l" || hovered === "side_hair_r" || hovered === "braid"
  );
  stageEl.classList.toggle(
    "zone-delicate",
    hovered === "ear" || hovered === "cheek" || hovered === "clasp" || hovered === "hand" || hovered === "nose" || hovered === "mouth" || hovered === "chin" || hovered === "collar" || hovered === "eyes" || hovered === "cloak"
  );

  // Require left mouse button pressed for active interaction (passive hover only gives whisper-soft hair breeze!)
  const primaryHeld = stagePointerDown && (e.pointerType !== "mouse" || (e.buttons & 1) === 1);
  if (!primaryHeld) {
    if (stagePointerDown) endStagePointer(e);
    // Whisper-subtle passive hair breeze as cursor glides across her side locks or braid (zero voice spam!)
    const hdx = lastHoverX ? (e.clientX - lastHoverX) : 0;
    const hdy = lastHoverY ? (e.clientY - lastHoverY) : 0;
    lastHoverX = e.clientX;
    lastHoverY = e.clientY;
    const hDist = Math.hypot(hdx, hdy);
    if (hDist > 2.5 && hDist < 48) {
      if (hovered === "side_hair_l") {
        spSideHairLX.impulse(Math.max(-0.32, Math.min(0.32, hdx * 0.012)));
        spSideHairLY.impulse(Math.max(-0.12, Math.min(0.22, -hdy * 0.008)));
      } else if (hovered === "side_hair_r") {
        spSideHairRX.impulse(Math.max(-0.32, Math.min(0.32, hdx * 0.012)));
        spSideHairRY.impulse(Math.max(-0.12, Math.min(0.22, -hdy * 0.008)));
      } else if (hovered === "braid") {
        spBraidSwingX.impulse(Math.max(-0.42, Math.min(0.42, hdx * 0.016)));
      }
    }
    return;
  }

  const now = performance.now();
  const dtMove = lastPetAt ? (now - lastPetAt) : 999;
  const dx = dtMove < 380 ? (e.clientX - lastPetX) : (e.movementX || 0);
  const dy = dtMove < 380 ? (e.clientY - lastPetY) : (e.movementY || 0);
  const dist = Math.hypot(dx, dy);
  stageDragTotal += dist;

  // Seamless flow across hair zones, while keeping grabbed zones (braid/cloak/hand/cheek) locked smoothly!
  let zone = activeDragZone || hovered;
  if (_HAIR_FLOW_ZONES.has(zone) && _HAIR_FLOW_ZONES.has(hovered)) {
    if (zone !== "braid") zone = hovered;
  }

  const relTu = tu - dragStartTex.tu;
  const relTv = tvGl - dragStartTex.tvGl;
  const px = e.clientX - r.left;
  const py = e.clientY - r.top;

  if (zone === "headpat") {
    if (dtMove < 380 && dist > 1.4 && dist < 80) {
      petStrokeAccum += dist;
      isPetting = true;
      petHighlightTimer = 0.72;
      stageEl.classList.add("petting");
      bangsFocusX = Math.max(0.38, Math.min(0.55, tu));
      _pulseTouchGlow(tu, tvGl, [0.96, 0.94, 1.0], 0.42);
      // Gentle head nuzzle following hand + full coiffure harmonic wave (bangs + side locks + braid!)
      dragHold.headZ = Math.max(-0.11, Math.min(0.11, relTu * 0.65));
      dragHold.headX = 0.045;
      spBangsSwing.impulse(Math.max(-0.75, Math.min(0.75, dx * 0.026)));
      spBangsLift.impulse(Math.max(-0.15, Math.min(0.55, -dy * 0.018 + 0.08)));
      spSideHairLX.impulse(Math.max(-0.55, Math.min(0.55, dx * 0.022)));
      spSideHairRX.impulse(Math.max(-0.55, Math.min(0.55, dx * 0.022)));
      spBraidSwingX.impulse(Math.max(-0.65, Math.min(0.65, dx * 0.024)));
      spHeadZ.impulse(Math.max(-0.08, Math.min(0.08, dx * 0.0034)));
      spHairX.impulse(Math.max(-0.65, Math.min(0.65, -dx * 0.018)));
      if (currFaceKey !== "gentle_smile" && currFaceKey !== "shy_avert" && currFaceKey !== "laugh_bright") {
        prevFaceKey = currFaceKey;
        currFaceKey = "gentle_smile";
        exprCrossfade = 0.0;
      }
      if (now - lastSparkAt > 200) {
        lastSparkAt = now;
        const isH = Math.random() < 0.65;
        spawnTouchSpark(px, py, isH ? "♡" : "✦", isH);
      }
      if (petStrokeAccum > 155 && _canTriggerHoverDialogue(now, lastPetSpeakAt)) {
        petStrokeAccum = 0;
        lastPetSpeakAt = now;
        triggerDialogue(pickNextLine("touch_headpat"));
        _recordRinneInteraction("headpat");
      }
    }
  } else if (zone === "bangs") {
    // True articulated 2.5D bangs lift, sweep & parting smoothly tracking cursor!
    if (dist > 1.2 && dist < 85) {
      stageEl.classList.add("petting");
      bangsFocusX = Math.max(0.38, Math.min(0.55, tu));
      _pulseTouchGlow(tu, tvGl, [0.92, 0.96, 1.0], 0.36);
      dragHold.bangsSwing = Math.max(-0.75, Math.min(0.75, relTu * 5.2));
      dragHold.bangsLift = Math.max(-0.12, Math.min(0.78, relTv * 5.8 + Math.abs(relTu) * 2.2));
      dragHold.bangsPart = Math.min(0.80, Math.hypot(relTu, relTv) * 4.8);
      spBangsSwing.impulse(Math.max(-1.1, Math.min(1.1, dx * 0.040)));
      spBangsLift.impulse(Math.max(-0.22, Math.min(1.1, -dy * 0.044 + Math.abs(dx) * 0.016)));
      spBangsPart.impulse(Math.min(1.0, dist * 0.028));
      spSideHairLX.impulse(Math.max(-0.45, Math.min(0.45, dx * 0.016)));
      spSideHairRX.impulse(Math.max(-0.45, Math.min(0.45, dx * 0.016)));
      spHairX.impulse(Math.max(-0.7, Math.min(0.7, -dx * 0.018)));
      spHairY.impulse(Math.max(-0.5, Math.min(0.5, -dy * 0.012)));
      bangsStrokeAccum += dist;
      if (now - lastSparkAt > 260) {
        lastSparkAt = now;
        spawnTouchSpark(px, py, "✨", false);
      }
      if (bangsStrokeAccum > 165 && _canTriggerHoverDialogue(now, lastBangsSpeakAt)) {
        bangsStrokeAccum = 0;
        lastBangsSpeakAt = now;
        triggerDialogue(pickNextLine("zone:bangs"));
        _recordRinneInteraction("bangs");
      }
    }
  } else if (zone === "side_hair_l" || zone === "side_hair_r") {
    // Dedicated articulated left/right side-hair brush & tuck-behind-ear!
    if (dist > 1.2 && dist < 85) {
      stageEl.classList.add("petting");
      _pulseTouchGlow(tu, tvGl, [0.92, 0.96, 1.0], 0.38);
      const isLeft = zone === "side_hair_l";
      if (isLeft) {
        dragHold.sideLX = Math.max(-0.92, Math.min(0.92, relTu * 6.5));
        dragHold.sideLY = Math.max(-0.35, Math.min(0.85, relTv * 5.2 + Math.abs(relTu) * 1.8));
        spSideHairLX.impulse(Math.max(-1.8, Math.min(1.8, dx * 0.068)));
        spSideHairLY.impulse(Math.max(-0.5, Math.min(1.3, -dy * 0.052 + Math.abs(dx) * 0.020)));
      } else {
        dragHold.sideRX = Math.max(-0.92, Math.min(0.92, relTu * 6.5));
        dragHold.sideRY = Math.max(-0.35, Math.min(0.85, relTv * 5.2 + Math.abs(relTu) * 1.8));
        spSideHairRX.impulse(Math.max(-1.8, Math.min(1.8, dx * 0.068)));
        spSideHairRY.impulse(Math.max(-0.5, Math.min(1.3, -dy * 0.052 + Math.abs(dx) * 0.020)));
        spBraidSwingX.impulse(Math.max(-1.1, Math.min(1.1, dx * 0.042)));
      }
      spBangsSwing.impulse(Math.max(-0.45, Math.min(0.45, dx * 0.016)));
      spHeadZ.impulse(Math.max(-0.07, Math.min(0.07, dx * 0.0028)));
      spHairX.impulse(Math.max(-0.8, Math.min(0.8, -dx * 0.024)));
      bangsStrokeAccum += dist;
      if (now - lastSparkAt > 260) {
        lastSparkAt = now;
        spawnTouchSpark(px, py, "✨", false);
      }
      if (bangsStrokeAccum > 160 && _canTriggerHoverDialogue(now, lastBangsSpeakAt)) {
        bangsStrokeAccum = 0;
        lastBangsSpeakAt = now;
        triggerDialogue(pickNextLine(isLeft ? "zone:bangs" : (Math.random() < 0.5 ? "zone:bangs" : "zone:braid")));
        _recordRinneInteraction(zone);
      }
    }
  } else if (zone === "braid") {
    // Interactive grab-and-swing side-braid pendulum + weighted release bounce!
    if (dist > 1.2 && dist < 85) {
      stageEl.classList.add("petting");
      _pulseTouchGlow(tu, tvGl, [0.90, 0.94, 1.0], 0.36);
      dragHold.braidX = Math.max(-1.15, Math.min(1.15, relTu * 7.2));
      dragHold.braidY = Math.max(-0.28, Math.min(0.92, relTv * 5.6 + Math.abs(relTu) * 2.2));
      spBraidSwingX.impulse(Math.max(-2.0, Math.min(2.0, dx * 0.072)));
      spBraidLiftY.impulse(Math.max(-0.35, Math.min(1.3, -dy * 0.048 + Math.abs(dx) * 0.022)));
      spSideHairRX.impulse(Math.max(-0.9, Math.min(0.9, dx * 0.035)));
      spHairX.impulse(Math.max(-0.8, Math.min(0.8, -dx * 0.022)));
      braidSwingAccum += dist;
      if (now - lastSparkAt > 280) {
        lastSparkAt = now;
        spawnTouchSpark(px, py, "♪", false);
      }
      if (braidSwingAccum > 165 && _canTriggerHoverDialogue(now, lastBraidSpeakAt)) {
        braidSwingAccum = 0;
        lastBraidSpeakAt = now;
        triggerDialogue(pickNextLine("zone:braid"));
        _recordRinneInteraction("braid");
      }
    }
  } else if (zone === "cloak" && dist > 1.2 && dist < 85) {
    // 2D directional wool-cape pull + subtle snow-dust gust!
    stageEl.classList.add("petting");
    cloakUv = { x: tu, y: tvGl };
    dragHold.cloakX = Math.max(-0.92, Math.min(0.92, relTu * 6.0));
    dragHold.cloakY = Math.max(-0.85, Math.min(0.85, relTv * 6.0));
    spCloakPullX.impulse(Math.max(-1.4, Math.min(1.4, dx * 0.048)));
    spCloakPullY.impulse(Math.max(-1.4, Math.min(1.4, -dy * 0.048)));
    spSnowGustX.impulse(Math.max(-1.2, Math.min(1.2, dx * 0.04)));
    spHeadZ.impulse(Math.max(-0.08, Math.min(0.08, -dx * 0.003)));
    spLeanZ.impulse(-0.025);
    cloakStrokeAccum += dist;
    if (now - lastSparkAt > 300) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "❄", false);
    }
    if (cloakStrokeAccum > 130 && _canTriggerHoverDialogue(now, lastCloakSpeakAt)) {
      cloakStrokeAccum = 0;
      lastCloakSpeakAt = now;
      earBlushTimer = Math.max(earBlushTimer, 2.6);
      spHeadZ.impulse(tu < 0.5 ? 0.20 : -0.20);
      const reactExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "pout");
      triggerDialogue(pickNextLine("zone:cloak"), reactExpr);
      _recordRinneInteraction("cloak");
    }
  } else if (zone === "collar" && dist > 1.2 && dist < 80) {
    // Ticklish neck / white stand-collar hunch & shy chin-tuck!
    stageEl.classList.add("petting");
    cloakUv = { x: tu, y: Math.min(0.40, tvGl) };
    earBlushTimer = Math.max(earBlushTimer, 2.8);
    _pulseTouchGlow(tu, tvGl, [1.0, 0.78, 0.84], 0.42);
    dragHold.headX = 0.14;
    dragHold.headZ = tu < 0.5 ? -0.10 : 0.10;
    spCloakPullY.impulse(Math.max(-0.8, Math.min(0.8, -dy * 0.03)));
    spBraidSwingX.impulse(Math.max(-0.7, Math.min(0.7, dx * 0.025)));
    spSquish.impulse(0.24);
    cloakStrokeAccum += dist;
    if (now - lastSparkAt > 260) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "///", true);
    }
    if (cloakStrokeAccum > 105 && _canTriggerHoverDialogue(now, lastCloakSpeakAt)) {
      cloakStrokeAccum = 0;
      lastCloakSpeakAt = now;
      const shyExpr = pickExpressionForMood("shy");
      triggerDialogue(pickNextLine(Math.random() < 0.55 ? "zone:cloak" : "zone:ear"), shyExpr);
      _recordRinneInteraction("collar");
    }
  } else if (zone === "clasp" && dist > 1.2 && dist < 75) {
    // Silver crescent brooch moonlight shimmer & collar pulse!
    stageEl.classList.add("petting");
    spClaspGlow.impulse(Math.min(1.8, dist * 0.095));
    cloakUv = { x: 0.474, y: 0.230 };
    spCloakPullY.impulse(Math.max(-0.5, Math.min(0.5, -dy * 0.022)));
    claspStrokeAccum += dist;
    if (now - lastSparkAt > 230) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "☾", false);
    }
    if (claspStrokeAccum > 95 && _canTriggerHoverDialogue(now, lastClaspSpeakAt)) {
      claspStrokeAccum = 0;
      lastClaspSpeakAt = now;
      spClaspGlow.impulse(4.2);
      triggerDialogue(pickNextLine("zone:clasp"));
      _recordRinneInteraction("clasp");
    }
  } else if (zone === "hand" && dist > 1.2 && dist < 80) {
    // Articulated raised hand & fingers responsive tilt + cozy palm glow!
    stageEl.classList.add("petting");
    _pulseTouchGlow(tu, tvGl, [1.0, 0.86, 0.88], 0.45);
    dragHold.handX = Math.max(-0.90, Math.min(0.90, relTu * 6.5));
    dragHold.handY = Math.max(-0.65, Math.min(0.90, relTv * 6.5 + 0.16));
    spHandX.impulse(Math.max(-1.4, Math.min(1.4, dx * 0.052)));
    spHandY.impulse(Math.max(-1.2, Math.min(1.4, -dy * 0.052 + 0.12)));
    spHeadZ.impulse(Math.max(-0.07, Math.min(0.07, dx * 0.003)));
    handStrokeAccum += dist;
    if (now - lastSparkAt > 250) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "♡", true);
    }
    if (handStrokeAccum > 115 && _canTriggerHoverDialogue(now, lastHandSpeakAt)) {
      handStrokeAccum = 0;
      lastHandSpeakAt = now;
      earBlushTimer = Math.max(earBlushTimer, 2.4);
      const warmExpr = pickExpressionForMood(Math.random() < 0.6 ? "warm" : "shy");
      triggerDialogue(pickNextLine("zone:hand"), warmExpr);
      _recordRinneInteraction("hand");
    }
  } else if (zone === "cheek" && dist > 1.2 && dist < 75) {
    // Cozy continuous 2D cheek nuzzle & soft elastic squish!
    stageEl.classList.add("petting");
    pokeUv = { x: tu, y: tvGl };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.72, 0.78], 0.46);
    dragHold.pokeX = Math.max(-0.78, Math.min(0.78, relTu * 6.5));
    dragHold.pokeY = Math.max(-0.62, Math.min(0.62, relTv * 6.0));
    // Warmly lean cheek into user's palm
    dragHold.headZ = tu < 0.48 ? 0.09 : -0.09;
    dragHold.headY = tu < 0.48 ? -0.07 : 0.07;
    spPokeX.impulse(Math.max(-1.2, Math.min(1.2, dx * 0.050)));
    spPokeY.impulse(Math.max(-1.0, Math.min(1.0, -dy * 0.045)));
    spHeadZ.impulse(Math.max(-0.06, Math.min(0.06, -dx * 0.003)));
    earBlushTimer = Math.max(earBlushTimer, 2.4);
    cheekStrokeAccum += dist;
    if (now - lastSparkAt > 260) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "✿", true);
    }
    if (cheekStrokeAccum > 110 && _canTriggerHoverDialogue(now, lastCheekSpeakAt)) {
      cheekStrokeAccum = 0;
      lastCheekSpeakAt = now;
      const shyExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "warm");
      triggerDialogue(pickNextLine("touch_cheek"), shyExpr);
      _recordRinneInteraction("cheek");
    }
  } else if (zone === "ear" && dist > 1.2 && dist < 75) {
    // Sensitive ear tickle: rosy ear-tip blush + shy recoil away + braid shudder!
    stageEl.classList.add("petting");
    earBlushTimer = Math.max(earBlushTimer, 4.0);
    _pulseTouchGlow(0.666, 0.598, [1.0, 0.62, 0.70], 0.55);
    dragHold.headZ = -0.15;
    dragHold.headY = -0.11;
    spHeadZ.impulse(-0.10);
    spBraidSwingX.impulse(Math.max(-0.9, Math.min(0.9, dx * 0.032 + 0.25)));
    spSideHairRX.impulse(Math.max(-0.8, Math.min(0.8, dx * 0.030 + 0.18)));
    earStrokeAccum += dist;
    if (now - lastSparkAt > 240) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "///", true);
    }
    if (earStrokeAccum > 90 && _canTriggerHoverDialogue(now, lastEarSpeakAt)) {
      earStrokeAccum = 0;
      lastEarSpeakAt = now;
      spHeadZ.impulse(-0.34);
      spHeadY.impulse(-0.18);
      const shyExpr = pickExpressionForMood("shy");
      triggerDialogue(pickNextLine("zone:ear"), shyExpr);
      _recordRinneInteraction("ear");
    }
  } else if (zone === "eyes" && dist > 1.5 && dist < 80) {
    // Playful peek-a-boo blink flutter & lean-back!
    stageEl.classList.add("petting");
    if (blinkPhase === 0) blinkPhase = 0.001;
    dragHold.headX = -0.06;
    spLeanZ.impulse(-0.04);
    faceDetailStrokeAccum += dist;
    if (now - lastSparkAt > 280) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "✦", false);
    }
    if (faceDetailStrokeAccum > 110 && _canTriggerHoverDialogue(now, lastFaceDetailSpeakAt)) {
      faceDetailStrokeAccum = 0;
      lastFaceDetailSpeakAt = now;
      const eyeExpr = pickExpressionForMood(Math.random() < 0.5 ? "tease" : "curious");
      triggerDialogue(pickNextLine("zone:eyes"), eyeExpr);
      _recordRinneInteraction("eyes");
    }
  } else if ((zone === "nose" || zone === "mouth" || zone === "chin") && dist > 1.2 && dist < 75) {
    // Nose rub / lip touch / chin tickle micro-details!
    stageEl.classList.add("petting");
    pokeUv = { x: tu, y: tvGl };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.78, 0.84], 0.42);
    earBlushTimer = Math.max(earBlushTimer, 2.2);
    if (zone === "chin") {
      // Playful chin-lift nod upward!
      dragHold.headX = -0.14;
      dragHold.pokeY = Math.max(-0.2, Math.min(0.55, relTv * 4.5 + 0.18));
    } else if (zone === "nose") {
      dragHold.pokeX = Math.max(-0.45, Math.min(0.45, relTu * 4.5));
      if (blinkPhase === 0 && dist > 4) blinkPhase = 0.001;
    } else {
      dragHold.pokeX = Math.max(-0.52, Math.min(0.52, relTu * 4.8));
      dragHold.pokeY = Math.max(-0.35, Math.min(0.35, relTv * 4.2));
    }
    spPokeX.impulse(Math.max(-0.8, Math.min(0.8, dx * 0.032)));
    faceDetailStrokeAccum += dist;
    if (now - lastSparkAt > 260) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, zone === "nose" ? "✦" : "✿", zone !== "nose");
    }
    if (faceDetailStrokeAccum > 105 && _canTriggerHoverDialogue(now, lastFaceDetailSpeakAt)) {
      faceDetailStrokeAccum = 0;
      lastFaceDetailSpeakAt = now;
      const mood = zone === "nose" ? "curious" : (Math.random() < 0.55 ? "shy" : "smirk");
      triggerDialogue(pickNextLine(zone === "nose" ? "zone:eyes" : "zone:mouth"), pickExpressionForMood(mood));
      _recordRinneInteraction(zone);
    }
  } else if (zone === "window" && dist > 1.5 && dist < 95) {
    // Interactive snowy winter glass: swirl the 3D falling snow in drag direction!
    spSnowGustX.impulse(Math.max(-2.6, Math.min(2.6, dx * 0.11)));
    spSnowGustY.impulse(Math.max(-2.0, Math.min(2.0, -dy * 0.08)));
    if (now - lastSparkAt > 220) {
      lastSparkAt = now;
      spawnTouchSpark(px, py, "❄", false);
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
  const { tu, tvGl } = screenToTexUv(ux, uy);
  const px = e.clientX - r.left;
  const py = e.clientY - r.top;
  const zone = detectHitZone(ux, uy);
  const nowClick = performance.now();
  const canSpeakNow = _canTriggerClickDialogue(nowClick);
  _recordRinneInteraction(zone || "");

  if (zone === "headpat") {
    isPetting = true;
    petHighlightTimer = 0.90;
    bangsFocusX = Math.max(0.38, Math.min(0.55, tu));
    _pulseTouchGlow(tu, tvGl, [0.96, 0.94, 1.0], 0.55);
    spBangsLift.impulse(0.95);
    spBangsSwing.impulse((Math.random() - 0.5) * 0.85);
    spSideHairLX.impulse(-0.65);
    spSideHairRX.impulse(0.65);
    spBraidSwingX.impulse(0.70);
    spSquish.impulse(1.0);
    spHairX.impulse((Math.random() - 0.5) * 0.65);
    spawnTouchSpark(px, py, "♡", true);
    spawnTouchSpark(px + 12, py - 8, "✦", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("touch_headpat"));
    return;
  }
  if (zone === "bangs") {
    // Graceful articulated upward lift + parting revealing spotless eyebrow-free forehead!
    bangsFocusX = Math.max(0.38, Math.min(0.55, tu));
    const outDir = tu < 0.48 ? -1 : 1;
    _pulseTouchGlow(tu, tvGl, [0.92, 0.96, 1.0], 0.48);
    spBangsLift.impulse(2.2);
    spBangsPart.impulse(2.1);
    spBangsSwing.impulse(outDir * 1.25);
    spSideHairLX.impulse(-0.55);
    spSideHairRX.impulse(0.55);
    spHairX.impulse(-outDir * 0.65);
    spHeadZ.impulse(-outDir * 0.10);
    spawnTouchSpark(px, py, "✨", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:bangs"));
    return;
  }
  if (zone === "side_hair_l" || zone === "side_hair_r") {
    // Silky outward flick & curl of the exact left or right side-hair lock!
    const isLeft = zone === "side_hair_l";
    _pulseTouchGlow(tu, tvGl, [0.92, 0.96, 1.0], 0.50);
    if (isLeft) {
      spSideHairLX.impulse(-2.5);
      spSideHairLY.impulse(1.4);
      spHeadZ.impulse(0.14);
      spBangsSwing.impulse(-0.65);
    } else {
      spSideHairRX.impulse(2.5);
      spSideHairRY.impulse(1.4);
      spBraidSwingX.impulse(1.8);
      spBraidLiftY.impulse(0.8);
      spHeadZ.impulse(-0.14);
      spBangsSwing.impulse(0.65);
    }
    spHairX.impulse(isLeft ? 0.9 : -0.9);
    spawnTouchSpark(px, py, "✨", false);
    spawnTouchSpark(px + (isLeft ? -10 : 10), py - 8, "✦", false);
    if (canSpeakNow) triggerDialogue(pickNextLine(isLeft ? "zone:bangs" : (Math.random() < 0.5 ? "zone:bangs" : "zone:braid")));
    return;
  }
  if (zone === "ear") {
    // Sensitive ear touch: instant rosy ear-tip blush + startled head-tilt away + braid shudder!
    earBlushTimer = 4.2;
    _pulseTouchGlow(0.666, 0.598, [1.0, 0.60, 0.68], 0.65);
    spHeadZ.impulse(-0.36);
    spHeadY.impulse(-0.20);
    spSquish.impulse(0.55);
    spBraidSwingX.impulse(1.35);
    spSideHairRX.impulse(1.15);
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
    spLeanZ.impulse(-0.14);
    spHeadX.impulse(-0.10);
    spawnTouchSpark(px, py, "✦", false);
    const eyeExpr = pickExpressionForMood(Math.random() < 0.5 ? "tease" : "curious");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:eyes"), eyeExpr);
    return;
  }
  if (zone === "nose") {
    // Cute playful nose-boop recoil + double-blink + tiny startled hop!
    pokeUv = { x: tu, y: tvGl };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.84, 0.88], 0.45);
    blinkPhase = 0.001;
    doubleBlinkPending = true;
    spPokeY.impulse(1.5);
    spLeanZ.impulse(-0.18);
    spHeadX.impulse(-0.16);
    spSquish.impulse(-0.45);
    earBlushTimer = Math.max(earBlushTimer, 2.2);
    spawnTouchSpark(px, py, "✦", false);
    spawnTouchSpark(px + 8, py - 10, "✿", true);
    const boopExpr = pickExpressionForMood(Math.random() < 0.5 ? "curious" : "pout");
    if (canSpeakNow) triggerDialogue(pickNextLine(Math.random() < 0.5 ? "zone:eyes" : "touch_cheek"), boopExpr);
    return;
  }
  if (zone === "mouth") {
    pokeUv = { x: tu, y: tvGl };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.74, 0.80], 0.48);
    earBlushTimer = 2.8;
    spPokeX.impulse(1.5);
    spPokeY.impulse(-0.5);
    spHeadZ.impulse(0.14);
    spawnTouchSpark(px, py, "✿", true);
    const shyExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "smirk");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:mouth"), shyExpr);
    return;
  }
  if (zone === "chin") {
    // Playful chin-tickle upward tilt + warm/shy blush!
    pokeUv = { x: tu, y: tvGl };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.82, 0.86], 0.50);
    earBlushTimer = Math.max(earBlushTimer, 2.4);
    spHeadX.impulse(-0.34);
    spPokeY.impulse(1.6);
    spHeadZ.impulse(0.14);
    spawnTouchSpark(px, py, "♡", true);
    const chinExpr = pickExpressionForMood(Math.random() < 0.55 ? "smirk" : "shy");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:mouth"), chinExpr);
    return;
  }
  if (zone === "cheek") {
    pokeUv = { x: tu, y: tvGl };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.70, 0.76], 0.52);
    const dir = tu < 0.48 ? 1 : -1;
    spPokeX.impulse(dir * 2.8);
    spPokeY.impulse(0.5);
    spHeadZ.impulse(-dir * 0.24);
    spHairX.impulse(dir * 0.65);
    spSideHairLX.impulse(dir * 0.55);
    spSideHairRX.impulse(dir * 0.55);
    earBlushTimer = Math.max(earBlushTimer, 2.4);
    spawnTouchSpark(px, py, "✿", true);
    if (canSpeakNow) triggerDialogue(pickNextLine("touch_cheek"));
    return;
  }
  if (zone === "braid") {
    _pulseTouchGlow(tu, tvGl, [0.90, 0.94, 1.0], 0.46);
    spBraidSwingX.impulse(2.6);
    spBraidLiftY.impulse(1.4);
    spSideHairRX.impulse(1.2);
    spHairX.impulse(1.0);
    spHeadZ.impulse(0.16);
    spawnTouchSpark(px, py, "♪", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:braid"));
    return;
  }
  if (zone === "clasp") {
    // Silver crescent brooch moonlight shimmer burst!
    spClaspGlow.impulse(4.8);
    cloakUv = { x: 0.474, y: 0.230 };
    spCloakPullY.impulse(0.75);
    spSquish.impulse(0.45);
    spawnTouchSpark(px, py, "☾", false);
    spawnTouchSpark(px + 10, py - 8, "✦", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:clasp"));
    return;
  }
  if (zone === "collar") {
    // Ticklish collar / neck hunch & shy duck!
    cloakUv = { x: tu, y: Math.min(0.40, tvGl) };
    _pulseTouchGlow(tu, tvGl, [1.0, 0.78, 0.84], 0.50);
    earBlushTimer = Math.max(earBlushTimer, 3.0);
    spHeadX.impulse(0.28);
    spHeadZ.impulse(tu < 0.5 ? -0.22 : 0.22);
    spSquish.impulse(0.75);
    spCloakPullY.impulse(-0.65);
    spBraidSwingX.impulse(0.85);
    spawnTouchSpark(px, py, "///", true);
    const shyExpr = pickExpressionForMood("shy");
    if (canSpeakNow) triggerDialogue(pickNextLine(Math.random() < 0.5 ? "zone:cloak" : "zone:ear"), shyExpr);
    return;
  }
  if (zone === "cloak") {
    cloakUv = { x: tu, y: tvGl };
    const outX = tu < 0.48 ? -1.4 : 1.4;
    spCloakPullX.impulse(outX);
    spCloakPullY.impulse(-1.1);
    spSnowGustX.impulse(outX * 0.9);
    spHeadZ.impulse(tu < 0.5 ? 0.18 : -0.18);
    earBlushTimer = Math.max(earBlushTimer, 2.4);
    spawnTouchSpark(px, py, "❄", false);
    const reactExpr = pickExpressionForMood(Math.random() < 0.55 ? "shy" : "pout");
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:cloak"), reactExpr);
    return;
  }
  if (zone === "hand") {
    // Responsive raised hand lift & gentle wave-back + warm heart glow!
    _pulseTouchGlow(tu, tvGl, [1.0, 0.86, 0.88], 0.55);
    spHandX.impulse(1.8);
    spHandY.impulse(2.1);
    spSquish.impulse(0.45);
    spHeadZ.impulse(0.16);
    earBlushTimer = Math.max(earBlushTimer, 2.0);
    spawnTouchSpark(px, py, "♡", true);
    spawnTouchSpark(px - 8, py - 10, "✦", false);
    if (canSpeakNow) triggerDialogue(pickNextLine("zone:hand"));
    return;
  }

  // Snowy window glass click: gentle snowflake gust + casual chat!
  spSnowGustX.impulse((tu - 0.5) * 2.4);
  spSnowGustY.impulse(0.9);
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

/* ============================================================================
   7b. Interactive Multi-Turn AI + Real-Time Voice Chat with Rinne
   ============================================================================ */
const _CHAT_STARTER_CHIPS = [
  "今晚推荐玩什么？",
  "点评下我的游戏库",
  "最近有什么值得玩的新游？",
];

function _loadChatHistory() {
  try {
    const raw = JSON.parse(sessionStorage.getItem(S3D_CHAT_HIST_KEY) || "[]");
    if (Array.isArray(raw)) {
      chatHistory = raw.filter((m) => m && (m.role === "user" || m.role === "rinne")).slice(-20);
    }
  } catch {
    chatHistory = [];
  }
}

function _saveChatHistory() {
  try {
    sessionStorage.setItem(S3D_CHAT_HIST_KEY, JSON.stringify(chatHistory.slice(-20)));
  } catch { }
}

function _syncChatModelBtn() {
  const btn = document.getElementById("s3dChatModelBtn");
  if (!btn) return;
  const shortModel = (chatModelName || "").split("/").pop() || "配置模型";
  btn.textContent = `⚙ ${shortModel}`;
  btn.title = chatModelName
    ? `当前实时聊天模型：${chatProviderName ? chatProviderName + " / " : ""}${chatModelName}（点击单独设置聊天模型）`
    : "点击前往「设置与 AI」单独设置实时聊天模型";
}

window.gcRefreshRinneChatModel = async () => {
  try {
    const st = await fetch("/api/rinne/state").then((r) => r.json());
    if (st && st.ok) {
      hasAiKey = Boolean(st.has_ai_key);
      chatModelName = String(st.chat_model || "");
      chatProviderName = String(st.chat_provider || "");
      _syncChatModelBtn();
      syncTopBarControls();
    }
  } catch { }
};

function _syncChatStatusBadge() {
  const badge = document.getElementById("s3dChatStatus");
  if (!badge) return;
  badge.classList.remove("busy", "speaking");
  if (chatInFlight) {
    badge.textContent = "AI 思考中…";
    badge.classList.add("busy");
  } else if (chatSynthInFlight) {
    badge.textContent = "合成实时语音…";
    badge.classList.add("busy");
  } else if (isSpeaking) {
    badge.textContent = "正在开口说话";
    badge.classList.add("speaking");
  } else {
    badge.textContent = voiceEnabled ? "实时语音" : "静音文字";
  }
}

function renderChatLog() {
  const log = document.getElementById("s3dChatLog");
  if (!log) return;

  if (!chatHistory.length && !chatInFlight && !chatErrorNote) {
    const chipsHtml = _CHAT_STARTER_CHIPS
      .map((c) => `<button type="button" class="s3d-chat-chip" data-chip="${_esc(c)}">${_esc(c)}</button>`)
      .join("");
    log.innerHTML = `
      <div class="s3d-chat-empty">
        <div class="s3d-chat-welcome">窗外飘着雪呢——想问游戏库里的某款作品、让我挑今晚玩的，还是随便聊几句？</div>
        <div class="s3d-chat-chips">${chipsHtml}</div>
      </div>
    `;
    log.querySelectorAll(".s3d-chat-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const prompt = btn.dataset.chip || "";
        if (prompt) sendRinneChatMessage(prompt);
      });
    });
    return;
  }

  const parts = [];
  chatHistory.forEach((m, idx) => {
    if (m.role === "user") {
      parts.push(`<div class="s3d-chat-msg user">${_esc(m.text || "")}</div>`);
    } else {
      const mainText = (voiceLang === "ja" && m.ja) ? m.ja : (m.zh || m.ja || "");
      const subHtml = (voiceLang === "ja" && m.ja && m.zh && m.ja !== m.zh)
        ? `<span class="s3d-chat-msg-sub">${_esc(m.zh)}</span>`
        : "";
      parts.push(`
        <div class="s3d-chat-msg rinne">
          ${_esc(mainText)}${subHtml}
          <button type="button" class="s3d-chat-replay" data-idx="${idx}" title="重播这句语音">🔊</button>
        </div>
      `);
    }
  });

  if (chatInFlight) {
    parts.push(`
      <div class="s3d-chat-msg rinne typing">
        凛音正在想怎么回答你<span class="s3d-chat-dots"><span></span><span></span><span></span></span>
      </div>
    `);
  }

  if (chatErrorNote) {
    parts.push(`<div class="s3d-chat-msg error">${_esc(chatErrorNote)}</div>`);
  }

  log.innerHTML = parts.join("");
  log.querySelectorAll(".s3d-chat-replay").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const item = chatHistory[idx];
      if (!item || item.role !== "rinne") return;
      applyExpressionObj(pickExpressionForMood(item.mood || "warm"), false);
      showSubtitle(item);
      speakLineVoice(item, "", true, false, { realtimeChat: true });
      _recordRinneLangHeard(voiceLang);
    });
  });
  log.scrollTop = log.scrollHeight;
}

function setChatDockOpen(open) {
  isChatOpen = Boolean(open);
  const chatDock = document.getElementById("s3dChatDock");
  const btnChat = document.getElementById("s3dBtnChat");
  if (chatDock) chatDock.classList.toggle("open", isChatOpen);
  if (dockEl) dockEl.classList.toggle("chat-open", isChatOpen);
  if (btnChat) btnChat.classList.toggle("active", isChatOpen);

  if (isChatOpen) {
    // Mutually exclusive with Settings Drawer so the Snow Window stays compact
    if (isDrawerOpen) {
      isDrawerOpen = false;
      document.getElementById("s3dDrawer")?.classList.remove("open");
      dockEl?.classList.remove("drawer-open");
      document.getElementById("s3dBtnSettings")?.classList.remove("active");
    }
    renderChatLog();
    _syncChatStatusBadge();
    _syncChatModelBtn();
    window.gcRefreshRinneChatModel?.();
    if (voiceEnabled) {
      fetch("/api/rinne/voice-pack/warmup?force=true", { method: "POST" }).catch(() => { });
    }
    requestAnimationFrame(() => {
      clampDockToViewport();
      const inp = document.getElementById("s3dChatInput");
      if (inp && !inp.disabled) inp.focus();
    });
    setTimeout(resizeRenderer, 230);
  } else {
    requestAnimationFrame(refreshStageRect);
    setTimeout(resizeRenderer, 230);
  }
}

async function sendRinneChatMessage(rawText) {
  const msg = String(rawText || "").trim();
  if (!msg || chatInFlight) return;

  const inp = document.getElementById("s3dChatInput");
  const sendBtn = document.getElementById("s3dChatSend");
  if (inp) inp.value = "";

  const prevTurns = chatHistory.slice(-10).map((m) => ({
    role: m.role === "user" ? "user" : "rinne",
    text: m.role === "user" ? (m.text || "") : ((voiceLang === "ja" && m.ja) ? m.ja : (m.zh || m.ja || "")),
  }));

  chatErrorNote = "";
  chatHistory.push({ role: "user", text: msg });
  if (chatHistory.length > 20) chatHistory = chatHistory.slice(-20);
  _saveChatHistory();

  chatInFlight = true;
  if (inp) inp.disabled = true;
  if (sendBtn) sendBtn.disabled = true;
  renderChatLog();
  _syncChatStatusBadge();

  stopCurrentVoice(true);
  applyExpressionObj(pickExpressionForMood("curious"), false);
  if (dotEl) dotEl.classList.add("thinking");

  try {
    const resp = await fetch("/api/rinne/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: msg,
        history: prevTurns,
        lang: voiceLang,
      }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data || !data.ok || !data.reply) {
      const detail = (data && data.detail) ? String(data.detail) : `凛音暂时没能连通 AI（HTTP ${resp.status}）`;
      throw new Error(detail);
    }

    const r = data.reply;
    if (r.model) chatModelName = String(r.model);
    if (r.provider) chatProviderName = String(r.provider);
    _syncChatModelBtn();
    const replyObj = {
      id: r.id || `chat_${Date.now()}`,
      role: "rinne",
      zh: r.zh || r.ja || "",
      ja: r.ja || r.zh || "",
      mood: r.mood || "warm",
      is_chat: true,
    };

    chatInFlight = false;
    chatHistory.push(replyObj);
    if (chatHistory.length > 20) chatHistory = chatHistory.slice(-20);
    _saveChatHistory();
    renderChatLog();

    lastTouchDialogueAt = performance.now();
    applyExpressionObj(pickExpressionForMood(replyObj.mood), true);
    showSubtitle(replyObj);
    _recordRinneInteraction("");

    if (voiceEnabled) {
      _recordRinneLangHeard(voiceLang);
      speakLineVoice(replyObj, "", false, false, { realtimeChat: true });
    } else if (dotEl) {
      dotEl.classList.remove("thinking");
    }
  } catch (err) {
    chatInFlight = false;
    chatErrorNote = (err && err.message) ? err.message : "AI 对话请求失败，请检查设置与网络";
    if (dotEl) dotEl.classList.remove("thinking");
    applyExpressionObj(pickExpressionForMood("pout"), false);
    renderChatLog();
  } finally {
    chatInFlight = false;
    if (inp) inp.disabled = false;
    if (sendBtn) sendBtn.disabled = false;
    _syncChatStatusBadge();
    if (isChatOpen && inp) {
      setTimeout(() => { try { inp.focus(); } catch { } }, 40);
    }
  }
}

function ensureDockDom() {
  if (dockEl) return;
  _loadChatHistory();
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
        <button type="button" class="s3d-ico" id="s3dBtnChat" title="和凛音实时聊天（AI 作答 + 实时语音）">💬</button>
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
    <div class="s3d-chat-dock" id="s3dChatDock">
      <div class="s3d-chat-head">
        <div class="s3d-chat-head-left">
          <span class="s3d-chat-title">💬 雪窗对话</span>
          <span class="s3d-chat-status" id="s3dChatStatus">实时语音</span>
        </div>
        <div class="s3d-chat-head-right">
          <button type="button" class="s3d-chat-model-btn" id="s3dChatModelBtn" title="点击前往「设置与 AI」单独设置实时聊天模型">⚙ 配置模型</button>
          <button type="button" class="s3d-chat-clear" id="s3dChatClear" title="清空当前会话记录">清空</button>
        </div>
      </div>
      <div class="s3d-chat-log" id="s3dChatLog"></div>
      <form class="s3d-chat-form" id="s3dChatForm">
        <input type="text" class="s3d-chat-input" id="s3dChatInput" maxlength="280" placeholder="对凛音说点什么… (Enter 发送)" autocomplete="off" />
        <button type="submit" class="s3d-chat-send" id="s3dChatSend">发送</button>
      </form>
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
    _syncChatStatusBadge();
    persistRinneSetting({ voice_enabled: voiceEnabled });
  });

  document.getElementById("s3dBtnLang").addEventListener("click", () => {
    voiceLang = voiceLang === "ja" ? "zh" : "ja";
    syncTopBarControls();
    persistRinneSetting({ voice_lang: voiceLang });
    refreshBakedDynamicPool();
    if (isChatOpen) renderChatLog();
    const greet = voiceLang === "ja"
      ? { zh: "好呀，接下来就用日语陪你聊吧。", ja: "うん、ここからは日本語でお話ししようね。", mood: "warm" }
      : { zh: "切回普通话了，这样听起来还习惯吗？", ja: "中国語に戻したよ、こっちのほうが馴染むかな？", mood: "warm" };
    triggerDialogue(greet);
  });

  document.getElementById("s3dBtnChat").addEventListener("click", () => {
    setChatDockOpen(!isChatOpen);
  });

  document.getElementById("s3dChatModelBtn").addEventListener("click", () => {
    if (typeof window.openRinneChatModelSettings === "function") {
      window.openRinneChatModelSettings();
    }
  });

  document.getElementById("s3dChatClear").addEventListener("click", () => {
    if (chatInFlight) return;
    chatHistory = [];
    chatErrorNote = "";
    _saveChatHistory();
    renderChatLog();
    const inp = document.getElementById("s3dChatInput");
    if (inp) inp.focus();
  });

  document.getElementById("s3dChatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("s3dChatInput");
    if (inp) sendRinneChatMessage(inp.value);
  });

  document.getElementById("s3dChatInput").addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Escape") {
      e.target.blur();
    }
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
    if (isDrawerOpen && isChatOpen) setChatDockOpen(false);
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
    await ensurePersonaDataLoaded();
  }
  if (voiceMode === "realtime" && voiceEnabled) {
    fetch("/api/rinne/voice-pack/warmup", { method: "POST" }).catch(() => { });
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
