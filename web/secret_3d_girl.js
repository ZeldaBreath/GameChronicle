/* ============================================================================
   GameChronicle Plan-A Hidden 3D Companion Engine (Three.js + @pixiv/three-vrm)
   - Default: 100% Original Cel-Shaded NPR 3D Character ("凛音 · Snow-Window Muse")
     inspired by the quiet cool snowy-window indie 3D-to-2D anime mood (形不似而神似),
     zero third-party meshes or textures, fully copyright-clean for open-source!
   - BYO-VRM / GLB Slot: Import any local .vrm or .glb into gitignored data/models/
     with full humanoid LookAt cursor tracking, breathing, auto-blink & expressions.
   ============================================================================ */
import * as THREE from "three";
import { GLTFLoader } from "/static/vendor/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";

const S3D_UNLOCK_KEY = "gc_secret_3d_unlocked_v1";
const S3D_POS_KEY = "gc_secret_3d_pos_v1";

const EXPR_LIST = [
  { id: "smirk",     label: "😏 偷笑", vrm: "relaxed",   lines: ["哼哼，又在偷偷看游戏库发呆了吗？", "今天打算临幸哪款吃灰大作呀？", "被你发现这扇雪窗后面的秘密房间了呢～"] },
  { id: "smile",     label: "🙂 微笑", vrm: "happy",     lines: ["窗外在下雪，屋里正适合打开一款好游戏。", "你的游戏编年史，每一页我都帮你记着哦。", "慢一点也没关系，好作品值得细细玩完。"] },
  { id: "wink",      label: "😉 眨眼", vrm: "happy",     lines: ["嘘——这是只属于你的隐藏彩蛋空间 ✨", "也可以在下方导入你自己的 .vrm / .glb 哦！", "今晚要不要挑战一下全连音游？"] },
  { id: "shy",       label: "😳 害羞", vrm: "relaxed",   lines: ["喂、别一直盯着人家看啦……", "再戳下去我可要躲回雪窗后面了！", "好啦好啦，知道你很喜欢这里就是了。"] },
  { id: "surprised", label: "😮 好奇", vrm: "surprised", lines: ["诶？你居然在库里藏了这么多神作！", "等等，这款冷门老游戏你竟然玩过？", "哇，刚解锁了什么新成就吗？快给我看看！"] },
];

let dockEl = null;
let stageEl = null;
let speechEl = null;
let loadingEl = null;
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
let snowPoints = null;

let pointerNdc = { x: 0, y: 0 };
let smoothGaze = { x: 0, y: 0 };
let exprId = "smirk";
let exprTimer = 0;
let blinkVal = 0;
let nextBlinkAt = 2.6;
let blinkPhase = 0;
let waveEnergy = 0;
let speechTimer = 0;
let isLarge = false;
let isWidgetMode = false;
let isDrawerOpen = false;
let isInitialized = false;

function _esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ============================================================================
   1. Built-In 100% Original 3D Depth-Sculpted Cel-Shaded Stage ("凛音 · Rinne")
      Renders our 4 pixel-aligned original 三渲二 expression textures onto a real
      3D convex depth-relief mesh with smooth GLSL cross-fade (natural blink +
      interactive expressions), cursor-tracked 3D perspective parallax, breathing,
      soft window sunlight sweep & 3D drifting snow particles!
   ============================================================================ */
const RINNE_TEX_URLS = {
  smirk:     "/static/mascots/rinne_smirk.webp",
  smile:     "/static/mascots/rinne_smile.webp",
  wink:      "/static/mascots/rinne_wink.webp",
  shy:       "/static/mascots/rinne_wink.webp",
  surprised: "/static/mascots/rinne_surprised.webp",
};

function buildOriginalCelCharacter() {
  const root = new THREE.Group();
  const loader = new THREE.TextureLoader();
  const textures = {};
  for (const [k, url] of Object.entries(RINNE_TEX_URLS)) {
    const tx = loader.load(url);
    tx.colorSpace = THREE.SRGBColorSpace;
    tx.minFilter = THREE.LinearMipmapLinearFilter;
    tx.magFilter = THREE.LinearFilter;
    tx.anisotropy = 4;
    textures[k] = tx;
  }

  // Sculpted 3D relief mesh: head & torso gently bulge forward toward camera while
  // snowy window & ceramic tiles stay recessed, creating true 3D perspective parallax!
  const geo = new THREE.PlaneGeometry(2.42, 2.42, 40, 40);
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    // Character silhouette relief (head centered around x=-0.04, y=0.22; torso lower)
    const dHead = Math.hypot((x + 0.04) * 1.15, (y - 0.20) * 1.02);
    const headBump = Math.exp(-dHead * dHead * 2.1) * 0.24;
    const dTorso = Math.hypot((x + 0.02) * 0.85, (y + 0.62) * 1.15);
    const torsoBump = Math.exp(-dTorso * dTorso * 1.6) * 0.16;
    const z = headBump + torsoBump - 0.08;
    pos.setZ(i, z);
  }
  geo.computeVertexNormals();

  const uniforms = {
    uTexA:   { value: textures.smirk },
    uTexB:   { value: textures.smile },
    uMix:    { value: 0.0 },
    uShy:    { value: 0.0 },
    uLight:  { value: new THREE.Vector2(0.0, 0.0) },
  };

  const mat = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: `
      varying vec2 vUv;
      varying float vDepth;
      void main() {
        vUv = uv;
        vDepth = position.z;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D uTexA;
      uniform sampler2D uTexB;
      uniform float uMix;
      uniform float uShy;
      uniform vec2 uLight;
      varying vec2 vUv;
      varying float vDepth;
      void main() {
        vec4 cA = texture2D(uTexA, vUv);
        vec4 cB = texture2D(uTexB, vUv);
        vec3 col = mix(cA.rgb, cB.rgb, clamp(uMix, 0.0, 1.0));
        // Subtle cursor-responsive snowy window daylight sheen across 3D relief
        float rim = smoothstep(0.02, 0.24, vDepth);
        float glint = clamp((vUv.x - 0.5) * uLight.x * 0.12 + (vUv.y - 0.5) * uLight.y * 0.08, -0.04, 0.06);
        col += vec3(0.92, 0.96, 1.0) * glint * rim;
        // Soft extra rosy cheek warmth when in 'shy' expression
        if (uShy > 0.01) {
          float cL = exp(-dot((vUv - vec2(0.39, 0.55)) * vec2(11.0, 15.0), (vUv - vec2(0.39, 0.55)) * vec2(11.0, 15.0)));
          float cR = exp(-dot((vUv - vec2(0.56, 0.57)) * vec2(11.0, 15.0), (vUv - vec2(0.56, 0.57)) * vec2(11.0, 15.0)));
          col = mix(col, vec3(0.99, 0.62, 0.68), clamp((cL + cR) * 0.34 * uShy, 0.0, 0.36));
        }
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });

  const plane = new THREE.Mesh(geo, mat);
  root.add(plane);

  return {
    root,
    plane,
    uniforms,
    textures,
    baseTexKey: "smirk",
    curShy: 0,
  };
}

/* ============================================================================
   4. Scene Setup, Subtle Floating Snowflakes & VRM/GLB Loader
   ============================================================================ */
function initThreeStage() {
  if (isInitialized || !stageEl) return;
  isInitialized = true;

  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;
  stageEl.appendChild(renderer.domElement);

  scene = new THREE.Scene();

  const w = Math.max(240, stageEl.clientWidth || 316);
  const h = Math.max(240, stageEl.clientHeight || 318);
  camera = new THREE.PerspectiveCamera(31, w / h, 0.1, 40);
  camera.position.set(0, 0.18, 2.35);
  camera.lookAt(0, 0.08, 0);
  renderer.setSize(w, h, false);

  // Soft cool snowy-window studio lighting (clean cel shadows!)
  const hemi = new THREE.HemisphereLight(0xf3f7ff, 0x7c84a8, 1.35);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xfff6f2, 1.25);
  keyLight.position.set(2.2, 3.0, 2.8);
  scene.add(keyLight);

  const rimLight = new THREE.DirectionalLight(0xbfd8ff, 0.65);
  rimLight.position.set(-2.5, 1.6, -2.0);
  scene.add(rimLight);

  lookTargetObj = new THREE.Object3D();
  lookTargetObj.position.set(0, 0.25, 2.2);
  scene.add(lookTargetObj);

  // Gentle drifting snow motes in front of the frosted window
  const snowCount = 42;
  const sPos = new Float32Array(snowCount * 3);
  for (let i = 0; i < snowCount; i++) {
    sPos[i * 3 + 0] = (Math.random() - 0.5) * 2.6;
    sPos[i * 3 + 1] = (Math.random() - 0.5) * 2.4;
    sPos[i * 3 + 2] = 0.22 + Math.random() * 0.45;
  }
  const sGeo = new THREE.BufferGeometry();
  sGeo.setAttribute("position", new THREE.BufferAttribute(sPos, 3));
  const sMat = new THREE.PointsMaterial({ color: 0xffffff, size: 0.026, transparent: true, opacity: 0.58 });
  snowPoints = new THREE.Points(sGeo, sMat);
  scene.add(snowPoints);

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
  builtinRig = buildOriginalCelCharacter();
  scene.add(builtinRig.root);
  camera.position.set(0, 0.0, 3.62);
  camera.lookAt(0, 0.0, 0);
  updateHeaderMeta("凛音", "原创三渲二");
}

function setLoading(show, text = "正在加载 3D 模型...") {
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
    if (isVrm) {
      loader.register((parser) => new VRMLoaderPlugin(parser));
    }
    const gltf = await new Promise((resolve, reject) => {
      loader.load(url, resolve, undefined, reject);
    });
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

      // Relaxed natural arms-down pose instead of T-pose!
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
      updateHeaderMeta(filename.replace(/\.(vrm|glb)$/i, ""), "本地 VRM");
      say("本地 VRM 模型已就位！眼神跟随与微表情已同步开启 ✨");
    } else {
      // Standard GLB auto-framed nicely
      const root = gltf.scene;
      const box = new THREE.Box3().setFromObject(root);
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const maxDim = Math.max(0.01, size.x, size.y, size.z);
      const scale = 1.35 / maxDim;
      root.scale.setScalar(scale);
      root.position.sub(center.multiplyScalar(scale));
      scene.add(root);
      currentGlb = root;
      activeMode = "glb";
      camera.position.set(0, 0.14, 2.2);
      camera.lookAt(0, 0.04, 0);
      updateHeaderMeta(filename.replace(/\.(vrm|glb)$/i, ""), "本地 GLB");
      say("本地 GLB 模型加载完成！可点击互动或随时切回原创角色 ✨");
    }
  } catch (e) {
    loadBuiltinCharacter();
    if (typeof window.toast === "function") window.toast("加载 3D 模型失败：" + (e.message || e), true);
  } finally {
    setLoading(false);
  }
}

/* ============================================================================
   5. Real-Time Animation Loop (Gaze Tracking, Natural Blink, Breathing & Physics)
   ============================================================================ */
function startLoop() {
  if (rafId) cancelAnimationFrame(rafId);
  const tick = () => {
    rafId = requestAnimationFrame(tick);
    if (!dockEl || !dockEl.classList.contains("open") || !renderer || !scene || !camera) return;

    const dt = Math.min(0.05, clock.getDelta());
    const t = clock.elapsedTime;

    // Smooth cursor gaze tracking
    smoothGaze.x += (pointerNdc.x - smoothGaze.x) * Math.min(1, dt * 6.5);
    smoothGaze.y += (pointerNdc.y - smoothGaze.y) * Math.min(1, dt * 6.5);

    // Natural irregular blinking
    if (t >= nextBlinkAt && blinkPhase === 0) {
      blinkPhase = 0.001;
    }
    if (blinkPhase > 0) {
      blinkPhase += dt * 7.2;
      if (blinkPhase < 1) blinkVal = blinkPhase;
      else if (blinkPhase < 2) blinkVal = 2 - blinkPhase;
      else {
        blinkVal = 0;
        blinkPhase = 0;
        nextBlinkAt = t + 2.6 + Math.random() * 2.8;
      }
    }

    if (waveEnergy > 0) waveEnergy = Math.max(0, waveEnergy - dt * 1.4);
    if (exprTimer > 0) {
      exprTimer -= dt;
      if (exprTimer <= 0 && exprId !== "smirk") {
        // Return gently to signature calm smirk after idle timeout
        setExpression("smirk", false);
      }
    }

    // Gentle snow fall
    if (snowPoints) {
      snowPoints.visible = !isWidgetMode;
      const arr = snowPoints.geometry.attributes.position.array;
      for (let i = 0; i < arr.length; i += 3) {
        arr[i + 1] -= dt * 0.14;
        arr[i + 0] += Math.sin(t * 0.8 + i) * dt * 0.03;
        if (arr[i + 1] < -1.3) arr[i + 1] = 1.3;
      }
      snowPoints.geometry.attributes.position.needsUpdate = true;
    }

    if (activeMode === "builtin" && builtinRig) {
      const breath = Math.sin(t * 1.75);
      // True 3D convex-relief perspective tilt & gentle breathing!
      builtinRig.root.rotation.y = smoothGaze.x * 0.15 + Math.sin(t * 0.55) * 0.015;
      builtinRig.root.rotation.x = -smoothGaze.y * 0.10 + breath * 0.01;
      builtinRig.root.rotation.z = (exprId === "wink" ? -0.025 : (exprId === "shy" ? 0.03 : 0)) + Math.sin(t * 0.85) * 0.008;
      builtinRig.root.position.y = breath * 0.014 + Math.sin(t * 9) * waveEnergy * 0.018;
      builtinRig.root.scale.set(1.0 + breath * 0.004, 1.0 + breath * 0.012, 1.0);

      // Seamless GLSL texture crossfade for expressions & natural randomized blinking!
      const baseTex = builtinRig.textures[exprId] || builtinRig.textures.smirk;
      builtinRig.uniforms.uTexA.value = baseTex;
      builtinRig.uniforms.uTexB.value = builtinRig.textures.smile;
      builtinRig.uniforms.uMix.value = (exprId === "smile") ? 0.0 : blinkVal;
      const targetShy = exprId === "shy" ? 1.0 : 0.0;
      builtinRig.curShy += (targetShy - builtinRig.curShy) * Math.min(1, dt * 8);
      builtinRig.uniforms.uShy.value = builtinRig.curShy;
      builtinRig.uniforms.uLight.value.set(smoothGaze.x, smoothGaze.y);
    } else if (activeMode === "vrm" && currentVrm) {
      const hum = currentVrm.humanoid;
      if (lookTargetObj) {
        const baseY = camera.position.y + 0.04;
        lookTargetObj.position.set(smoothGaze.x * 0.95, baseY + smoothGaze.y * 0.55, 1.6);
      }
      if (hum) {
        const head = hum.getNormalizedBoneNode("head");
        const spine = hum.getNormalizedBoneNode("spine");
        if (head) {
          head.rotation.y = smoothGaze.x * 0.24;
          head.rotation.x = -smoothGaze.y * 0.14;
          head.rotation.z = Math.sin(t * 0.85) * 0.03;
        }
        if (spine) spine.rotation.x = Math.sin(t * 1.8) * 0.015;
      }
      const em = currentVrm.expressionManager;
      if (em) {
        em.setValue("blink", blinkVal);
        const targetVrmExpr = (EXPR_LIST.find((e) => e.id === exprId) || EXPR_LIST[0]).vrm;
        for (const k of ["happy", "relaxed", "surprised"]) {
          em.setValue(k, k === targetVrmExpr ? (exprTimer > 0 ? 0.72 : 0.25) : 0);
        }
      }
      currentVrm.update(dt);
    } else if (activeMode === "glb" && currentGlb) {
      currentGlb.rotation.y = smoothGaze.x * 0.35 + Math.sin(t * 0.7) * 0.06;
      currentGlb.rotation.x = -smoothGaze.y * 0.16;
      currentGlb.position.y = Math.sin(t * 1.8) * 0.025;
    }

    renderer.render(scene, camera);
  };
  rafId = requestAnimationFrame(tick);
}

/* ============================================================================
   6. UI Shell, Dragging, Expressions & Local BYO-VRM/GLB Model Manager
   ============================================================================ */
function updateHeaderMeta(name, badge) {
  const tEl = document.getElementById("s3dTitle");
  const bEl = document.getElementById("s3dBadge");
  if (tEl) tEl.textContent = name;
  if (bEl) bEl.textContent = badge;
}

function say(text) {
  if (!speechEl) return;
  speechEl.textContent = text;
  speechEl.classList.add("show");
  clearTimeout(speechTimer);
  speechTimer = setTimeout(() => {
    if (speechEl) speechEl.classList.remove("show");
  }, 4200);
}

function setExpression(id, speak = true) {
  const item = EXPR_LIST.find((e) => e.id === id) || EXPR_LIST[0];
  exprId = item.id;
  exprTimer = 8.0;
  waveEnergy = 1.0;
  if (dockEl) {
    dockEl.querySelectorAll(".s3d-pill[data-expr]").forEach((b) => b.classList.toggle("active", b.dataset.expr === exprId));
  }
  if (speak) {
    const line = item.lines[Math.floor(Math.random() * item.lines.length)];
    say(line);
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
        <span class="s3d-model-name">✨ 雪窗少女 · 凛音（内置 100% 原创三渲二）</span>
        <button type="button" class="s3d-ico s3d-sel-btn" data-m="builtin">${activeVal === "builtin" ? "使用中" : "启用"}</button>
      </div>
    `,
    ...modelsCache.map((m) => `
      <div class="s3d-model-item ${activeVal === m.filename ? "active" : ""}">
        <span class="s3d-model-name" title="${_esc(m.filename)}">📦 ${_esc(m.filename)} (${m.size_mb} MB)</span>
        <button type="button" class="s3d-ico s3d-sel-btn" data-m="${_esc(m.filename)}">${activeVal === m.filename ? "使用中" : "启用"}</button>
        <button type="button" class="s3d-ico s3d-del-btn" data-m="${_esc(m.filename)}" title="删除本地模型">🗑</button>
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
          say("欢迎回到雪窗边～");
        } else {
          const hit = modelsCache.find((x) => x.filename === m);
          if (hit) await loadLocalCustomModel(hit.filename, hit.url);
        }
        renderModelsDrawer(m);
      } catch (e) {
        if (typeof window.toast === "function") window.toast("切换模型失败：" + e.message, true);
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
        if (typeof window.toast === "function") window.toast(`已移除本地模型：${m}`);
      } catch (e) {
        if (typeof window.toast === "function") window.toast("删除失败：" + e.message, true);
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
    if (typeof window.toast === "function") {
      window.toast(`✨ 已导入本地 3D 模型《${data.filename}》（仅保存于本地 data/models/，不会上传开源仓库）`);
    }
  } catch (e) {
    setLoading(false);
    if (typeof window.toast === "function") window.toast("导入 3D 模型失败：" + e.message, true);
  }
}

function resizeRenderer() {
  if (!renderer || !camera || !stageEl) return;
  const w = Math.max(220, stageEl.clientWidth || 316);
  const h = Math.max(220, stageEl.clientHeight || 318);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h, false);
}

function ensureDockDom() {
  if (dockEl) return;
  dockEl = document.createElement("aside");
  dockEl.id = "gcSecret3DDock";
  dockEl.className = "s3d-dock";
  dockEl.setAttribute("aria-label", "隐藏 3D 互动伙伴");
  dockEl.innerHTML = `
    <div class="s3d-head" id="s3dDragHead" title="按住顶部可自由拖动位置">
      <div class="s3d-title-wrap">
        <span class="s3d-dot"></span>
        <span class="s3d-title" id="s3dTitle">凛音</span>
        <span class="s3d-tag" id="s3dBadge">原创三渲二</span>
      </div>
      <div class="s3d-head-ops">
        <button type="button" class="s3d-ico" id="s3dBtnSize" title="切换大/小展示尺寸">⤢</button>
        <button type="button" class="s3d-ico" id="s3dBtnWidget" title="切换透明无框挂件模式">🪟</button>
        <button type="button" class="s3d-ico" id="s3dBtnModels" title="本地导入 .vrm / .glb 模型槽位（方案 A）">📁 模型</button>
        <button type="button" class="s3d-ico" id="s3dBtnClose" title="收起隐藏 3D 伙伴">✕</button>
      </div>
    </div>
    <div class="s3d-stage" id="s3dStage" title="点击互动切换微表情 · 移动鼠标跟随眼神">
      <div class="s3d-speech" id="s3dSpeech"></div>
      <div class="s3d-loading" id="s3dLoading">正在加载 3D 模型...</div>
    </div>
    <div class="s3d-foot">
      <div class="s3d-expr-row">
        <div class="s3d-expr-pills">
          ${EXPR_LIST.map((e) => `<button type="button" class="s3d-pill ${e.id === "smirk" ? "active" : ""}" data-expr="${e.id}">${e.label}</button>`).join("")}
        </div>
      </div>
      <div class="s3d-models-drawer" id="s3dModelsDrawer">
        <div class="row-inline" style="justify-content:space-between;gap:6px">
          <span style="font-size:11.5px;font-weight:800;color:#ddd6fe">📦 本地正版模型槽位 (BYO-VRM / GLB)</span>
          <button type="button" class="s3d-ico active" id="s3dUploadBtn">+ 导入 .vrm / .glb</button>
        </div>
        <input type="file" id="s3dFileInput" accept=".vrm,.glb" style="display:none" />
        <div id="s3dModelsList" style="display:flex;flex-direction:column;gap:5px;max-height:110px;overflow-y:auto"></div>
        <div class="s3d-model-note">
          模型仅保存在本地 <code>data/models/</code>（已被 <code>.gitignore</code> 忽略，绝不上传开源仓库）。导入正版 VRM 后自动启用眼神跟随、眨眼、呼吸与微表情！
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(dockEl);

  stageEl = document.getElementById("s3dStage");
  speechEl = document.getElementById("s3dSpeech");
  loadingEl = document.getElementById("s3dLoading");

  // Restore saved position cleanly inside viewport
  try {
    const p = JSON.parse(localStorage.getItem(S3D_POS_KEY) || "null");
    if (p && typeof p.left === "number" && typeof p.top === "number") {
      dockEl.style.right = "auto";
      dockEl.style.bottom = "auto";
      dockEl.style.left = `${Math.max(12, Math.min(window.innerWidth - 330, p.left))}px`;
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

  // Global smooth mouse gaze tracking
  window.addEventListener("pointermove", (e) => {
    if (!dockEl || !dockEl.classList.contains("open")) return;
    const r = stageEl.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height * 0.42;
    pointerNdc.x = Math.max(-1, Math.min(1, (e.clientX - cx) / Math.max(240, window.innerWidth * 0.36)));
    pointerNdc.y = Math.max(-1, Math.min(1, -(e.clientY - cy) / Math.max(220, window.innerHeight * 0.36)));
  });

  // Click stage cycles playful micro-expressions!
  stageEl.addEventListener("click", () => {
    const idx = EXPR_LIST.findIndex((e) => e.id === exprId);
    const next = EXPR_LIST[(idx + 1) % EXPR_LIST.length];
    setExpression(next.id, true);
  });

  dockEl.querySelectorAll(".s3d-pill[data-expr]").forEach((btn) => {
    btn.addEventListener("click", () => setExpression(btn.dataset.expr, true));
  });

  document.getElementById("s3dBtnSize").addEventListener("click", (e) => {
    isLarge = !isLarge;
    dockEl.classList.toggle("large", isLarge);
    e.currentTarget.classList.toggle("active", isLarge);
    setTimeout(resizeRenderer, 230);
  });

  document.getElementById("s3dBtnWidget").addEventListener("click", (e) => {
    isWidgetMode = !isWidgetMode;
    dockEl.classList.toggle("widget-mode", isWidgetMode);
    e.currentTarget.classList.toggle("active", isWidgetMode);
  });

  document.getElementById("s3dBtnModels").addEventListener("click", (e) => {
    isDrawerOpen = !isDrawerOpen;
    document.getElementById("s3dModelsDrawer").classList.toggle("open", isDrawerOpen);
    e.currentTarget.classList.toggle("active", isDrawerOpen);
    if (isDrawerOpen) refreshModelsList(false);
  });

  document.getElementById("s3dBtnClose").addEventListener("click", () => {
    dockEl.classList.remove("open");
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
  });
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
    await refreshModelsList(true);
  } else {
    resizeRenderer();
  }
  if (!wasOpen) {
    say(greeting || "哼哼，欢迎推开雪窗后的隐藏空间～ 移鼠看我，点我换表情哦 ✨");
  }
};

window.closeSecret3DCompanion = () => {
  if (dockEl) dockEl.classList.remove("open");
};

window.toggleSecret3DCompanion = () => {
  if (dockEl && dockEl.classList.contains("open")) window.closeSecret3DCompanion();
  else window.openSecret3DCompanion();
};

// Discreet hidden triggers (stays hidden by default until triggered!)
document.addEventListener("DOMContentLoaded", () => {
  // Show subtle mascot entry once unlocked (or if user already unlocked Secret Arcade)
  if (localStorage.getItem(S3D_UNLOCK_KEY) === "1" || localStorage.getItem("gc_secret_arcade_unlocked_v1") === "1") {
    const btn = document.getElementById("btnMascotSecret3D");
    if (btn) btn.style.display = "inline-flex";
  }

  // Hidden keyboard shortcut: Alt + Shift + 3 summons / toggles the hidden 3D character!
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.shiftKey && (e.code === "Digit3" || e.key === "3" || e.key === "#")) {
      e.preventDefault();
      window.toggleSecret3DCompanion();
    }
  });
});
