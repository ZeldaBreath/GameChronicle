/* ============================================================================
   GameChronicle Secret Arcade Hall — 4 Hidden Built-In Mini-Games + 4 Easter Eggs
   1. 🎮 封面大猜想 & 时长大比拼 (Library Mosaic Quiz + Higher/Lower Playtime Duel)
   2. 🐍 热力图贪吃蛇 (Heatmap Neon Snake)
   3. 🧱 像素弹珠打砖块 (Cover-Reveal Breakout with Power-Ups)
   4. ⚡ 音游节拍抓拍手 (4-Lane Anime Rhythm Catcher D/F/J/K)
   ============================================================================ */
(() => {
  const UNLOCK_KEY = "gc_secret_arcade_unlocked_v1";
  const SCORES_KEY = "gc_secret_arcade_scores_v1";

  const GAMES_META = [
    { id: "quiz", icon: "🎮", title: "封面 & 时长猜想", sub: "马赛克识图 + 时长对决" },
    { id: "snake", icon: "🐍", title: "热力图贪吃蛇", sub: "吞噬高光星与白金杯" },
    { id: "breakout", icon: "🧱", title: "封面打砖块", sub: "击碎砖块揭晓隐藏封面" },
    { id: "rhythm", icon: "⚡", title: "音游节拍抓拍", sub: "D·F·J·K 四轨连击" },
  ];

  function loadBestScores() {
    try {
      const o = JSON.parse(localStorage.getItem(SCORES_KEY) || "{}");
      return (o && typeof o === "object") ? o : {};
    } catch { return {}; }
  }

  function saveBestScore(gameId, score) {
    const s = Math.max(0, Math.floor(Number(score) || 0));
    const map = loadBestScores();
    if (s > (map[gameId] || 0)) {
      map[gameId] = s;
      try { localStorage.setItem(SCORES_KEY, JSON.stringify(map)); } catch { }
    }
    if (s > 0 && window.gcRecordEvent) {
      window.gcRecordEvent("arcade_best_score", s);
    }
    return map[gameId] || s;
  }

  function isArcadeOpen() {
    const m = document.getElementById("secretArcadeModal");
    return Boolean(m && m.classList.contains("open"));
  }

  function _esc(s) {
    if (typeof esc === "function") return esc(s);
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function _gameCover(g) {
    if (!g) return "";
    if (typeof window.resolveGameCoverUrl === "function") return window.resolveGameCoverUrl(g);
    if (g.cover_path) {
      if (typeof coverUrl === "function") return coverUrl(g.cover_path);
      return `/media/covers/${encodeURIComponent(g.cover_path)}`;
    }
    if (g.online_cover_path) {
      return typeof coverUrl === "function" ? coverUrl(g.online_cover_path) : `/media/covers/${encodeURIComponent(g.online_cover_path)}`;
    }
    return "";
  }

  /* ---------- Lightweight Synth Audio for Mini-Games (100% WebAudio, zero files) ---------- */
  let _saAudioCtx = null;
  async function playTone(freq, dur = 0.09, type = "triangle", gainPeak = 0.14) {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      if (!_saAudioCtx) _saAudioCtx = new AC();
      if (_saAudioCtx.state === "suspended") await _saAudioCtx.resume();
      const now = _saAudioCtx.currentTime;
      const osc = _saAudioCtx.createOscillator();
      const g = _saAudioCtx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now);
      g.gain.setValueAtTime(0.0001, now);
      g.gain.linearRampToValueAtTime(gainPeak, now + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, now + dur);
      osc.connect(g);
      g.connect(_saAudioCtx.destination);
      osc.start(now);
      osc.stop(now + dur + 0.02);
    } catch { }
  }

  /* ---------- Central Lifecycle Cleanup (Zero Leaked Timers / RAF / Listeners!) ---------- */
  const rt = {
    activeTab: "quiz",
    gamesPool: [],
    cleanups: [],
  };

  function addCleanup(fn) { rt.cleanups.push(fn); }
  function stopActiveGame() {
    while (rt.cleanups.length) {
      const fn = rt.cleanups.pop();
      try { fn(); } catch { }
    }
  }

  async function ensureGamesPool() {
    let list = (window.state && Array.isArray(window.state.games) && window.state.games.length)
      ? window.state.games
      : rt.gamesPool;
    if (!list.length && typeof api === "function") {
      try {
        list = await api("/api/games");
        if (window.state) window.state.games = list;
      } catch { list = []; }
    }
    if (typeof window.shouldHideDemoGames === "function" && window.shouldHideDemoGames()) {
      list = list.filter((g) => !/demo|trial|体验版|试玩/i.test(String(g.name || "")));
    }
    rt.gamesPool = list || [];
    return rt.gamesPool;
  }

  function revealMascotShortcut() {
    try { localStorage.setItem(UNLOCK_KEY, "1"); } catch { }
    const btn = document.getElementById("btnMascotSecretArcade");
    if (btn) btn.style.display = "inline-flex";
    const gbtn = document.getElementById("btnGuildSecretArcade");
    if (gbtn) gbtn.style.display = "inline-flex";
    const sbBtn = document.getElementById("btnSidebarSecretArcade");
    if (sbBtn) sbBtn.style.display = "inline-flex";
    const row = document.getElementById("sidebarSecretRow");
    if (row) row.style.display = "flex";
  }
  window.revealSecretArcadeEntry = revealMascotShortcut;

  function isTypingInField() {
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
  }

  let _saAchOpen = false;
  async function refreshArcadeAchPanel() {
    const btn = document.getElementById("saAchToggleBtn");
    const box = document.getElementById("saAchDrawer");
    try {
      const data = await api("/api/guild/state");
      const list = ((data && data.achievements) || []).filter((a) => a.category === "秘密街机厅");
      const unlocked = list.filter((a) => a.unlocked).length;
      if (btn) btn.textContent = `🏆 街机成就 (${unlocked}/${list.length})`;
      if (!box) return;
      if (!_saAchOpen) { box.style.display = "none"; return; }
      box.style.display = "grid";
      box.innerHTML = list.map((a) => `
        <div style="padding:8px 10px;border-radius:10px;border:1px solid ${a.unlocked ? "rgba(250,204,21,0.45)" : "rgba(148,163,184,0.18)"};background:${a.unlocked ? "rgba(250,204,21,0.08)" : "rgba(15,23,42,0.55)"};opacity:${a.unlocked ? "1" : "0.72"};display:flex;align-items:flex-start;gap:8px">
          <span style="font-size:18px;line-height:1.1">${a.icon || "🏆"}</span>
          <div style="min-width:0;flex:1">
            <div style="font-size:12px;font-weight:800;color:${a.unlocked ? "#fde047" : "#e2e8f0"};display:flex;align-items:center;gap:5px;flex-wrap:wrap">
              <span>${_esc(a.name)}</span>
              <span style="font-size:10px;padding:1px 5px;border-radius:99px;background:rgba(148,163,184,0.18);color:${a.rarity === "UR" ? "#f472b6" : (a.rarity === "SSR" ? "#fbbf24" : "#38bdf8")}">${_esc(a.rarity || "R")}</span>
              ${a.unlocked ? `<span style="font-size:10px;color:#4ade80">✓ 已解锁</span>` : ""}
            </div>
            <div style="font-size:11px;color:#94a3b8;margin-top:2px;line-height:1.4">${_esc(a.desc)}</div>
          </div>
        </div>
      `).join("");
    } catch { }
  }

  function renderShell(activeTab) {
    const body = document.getElementById("secretArcadeBody");
    if (!body) return;
    rt.activeTab = activeTab;
    body.innerHTML = `
      <div class="sa-tabs">
        ${GAMES_META.map((g) => `
          <button type="button" class="sa-tab ${g.id === activeTab ? "active" : ""}" onclick="saSwitchGame('${g.id}')">
            <span class="sa-tab-title">${g.icon} ${g.title}</span>
            <span class="sa-tab-sub">${g.sub}</span>
          </button>
        `).join("")}
      </div>
      <div style="display:flex;justify-content:flex-end;margin:-4px 0 8px">
        <button type="button" class="sa-rh-chip" id="saAchToggleBtn" style="border-color:rgba(250,204,21,0.45);color:#fde047;font-weight:700">🏆 街机成就</button>
      </div>
      <div id="saAchDrawer" style="display:none;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px;margin-bottom:12px;max-height:230px;overflow-y:auto;padding:4px"></div>
      <div id="saStage"></div>
    `;
    const tbtn = document.getElementById("saAchToggleBtn");
    if (tbtn) {
      tbtn.addEventListener("click", () => {
        _saAchOpen = !_saAchOpen;
        refreshArcadeAchPanel();
      });
    }
    refreshArcadeAchPanel();
  }

  /* ============================================================================
     GAME 1: 封面大猜想 & 时长大比拼 (Quiz + Higher/Lower Duel)
     ============================================================================ */
  async function mountQuizGame() {
    const stage = document.getElementById("saStage");
    if (!stage) return;
    const pool = await ensureGamesPool();
    const withCover = pool.filter((g) => Boolean(_gameCover(g)) && g.name);
    const withHours = pool.filter((g) => Number(g.total_seconds || 0) >= 600 && g.name);

    let subMode = withCover.length >= 4 ? "mosaic" : "duel";
    let score = 0;
    let streak = 0;
    let best = loadBestScores().quiz || 0;
    let mosaicTimer = null;
    let duelToken = 0;
    let activeAnswer = null;
    let duelLeft = null;
    let duelRight = null;
    let duelLocked = false;

    const clearQuizTimer = () => { if (mosaicTimer) { clearInterval(mosaicTimer); mosaicTimer = null; } };
    addCleanup(clearQuizTimer);

    const recordQuizProgress = () => {
      best = saveBestScore("quiz", score);
      if (streak > 0 && window.gcRecordEvent) window.gcRecordEvent("quiz_best_streak", streak);
    };

    const renderHud = () => `
      <div class="sa-hud">
        <div class="sa-mode-switch">
          <button type="button" class="${subMode === "mosaic" ? "active" : ""}" id="saQModeMosaic">🖼 马赛克猜封面</button>
          <button type="button" class="${subMode === "duel" ? "active" : ""}" id="saQModeDuel">⚔️ 时长大比拼</button>
        </div>
        <div class="sa-hud-stats">
          <div class="sa-stat"><span>SCORE</span><strong id="saQScore">${score}</strong></div>
          <div class="sa-stat"><span>STREAK</span><strong id="saQStreak" style="color:#f472b6">${streak} 🔥</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saQBest" style="color:#fbbf24">${best}</strong></div>
        </div>
      </div>
      <div id="saQuizInner"></div>
    `;

    function drawPixelated(canvas, img, blockSize) {
      const ctx = canvas.getContext("2d");
      const W = canvas.width, H = canvas.height;
      ctx.clearRect(0, 0, W, H);
      if (!img || !img.naturalWidth) {
        ctx.fillStyle = "#162038";
        ctx.fillRect(0, 0, W, H);
        return;
      }
      if (blockSize <= 1) {
        ctx.imageSmoothingEnabled = true;
        ctx.drawImage(img, 0, 0, W, H);
        return;
      }
      const sw = Math.max(4, Math.floor(W / blockSize));
      const sh = Math.max(4, Math.floor(H / blockSize));
      const tmp = document.createElement("canvas");
      tmp.width = sw;
      tmp.height = sh;
      tmp.getContext("2d").drawImage(img, 0, 0, sw, sh);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(tmp, 0, 0, sw, sh, 0, 0, W, H);
    }

    function nextMosaicRound(retryCount = 0) {
      clearQuizTimer();
      const box = document.getElementById("saQuizInner");
      if (!box) return;
      if (withCover.length < 4 || retryCount >= 6) {
        box.innerHTML = `<div style="padding:28px;text-align:center;color:#94a3b8">${retryCount >= 6 ? "连续几张封面加载失败，建议先切换「时长大比拼」或联网补全封面！" : "需要游戏库中至少 4 款有封面的游戏才能开启猜封面挑战！"}</div>`;
        return;
      }
      // Prefer games user has played or popular titles first, mixed with full library
      const playedCov = withCover.filter((g) => Number(g.total_seconds || 0) >= 1800);
      const srcPool = (playedCov.length >= 10 && Math.random() < 0.72) ? playedCov : withCover;
      const target = srcPool[Math.floor(Math.random() * srcPool.length)];
      const distractors = [];
      const usedIds = new Set([target.id]);
      let guard = 0;
      while (distractors.length < 3 && guard < 120) {
        guard++;
        const cand = withCover[Math.floor(Math.random() * withCover.length)];
        if (!usedIds.has(cand.id)) { usedIds.add(cand.id); distractors.push(cand); }
      }
      const opts = [target, ...distractors].sort(() => Math.random() - 0.5);
      activeAnswer = target;

      const steps = [26, 18, 12, 8, 5, 2, 1];
      let stepIdx = 0;
      let answered = false;

      box.innerHTML = `
        <div class="sa-quiz-grid">
          <div class="sa-quiz-cover-box">
            <canvas id="saMosaicCanvas" width="270" height="360"></canvas>
          </div>
          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
              <span class="sa-unlock-chip" id="saMosaicHint">模糊度：像素级 · 越快答对分越高！</span>
              <span style="font-size:12px;color:#94a3b8" id="saMosaicBonus">当前分值：+300</span>
            </div>
            <div class="sa-quiz-opts" id="saMosaicOpts">
              ${opts.map((o) => `
                <button type="button" class="sa-quiz-opt" data-gid="${o.id}">
                  <span>${_esc(o.name)}</span>
                  <span style="font-size:11px;color:#94a3b8">${_esc(o.sub_platform || o.platform || "")}</span>
                </button>
              `).join("")}
            </div>
            <div id="saMosaicFeedback" style="margin-top:12px;min-height:36px;display:flex;align-items:center;justify-content:space-between;gap:8px"></div>
          </div>
        </div>
      `;

      const canvas = document.getElementById("saMosaicCanvas");
      const img = new Image();
      img.onload = () => {
        if (!isArcadeOpen() || rt.activeTab !== "quiz") return;
        drawPixelated(canvas, img, steps[0]);
        mosaicTimer = setInterval(() => {
          if (answered || !isArcadeOpen()) { clearQuizTimer(); return; }
          stepIdx = Math.min(steps.length - 1, stepIdx + 1);
          drawPixelated(canvas, img, steps[stepIdx]);
          const bonusEl = document.getElementById("saMosaicBonus");
          const hintEl = document.getElementById("saMosaicHint");
          const pts = Math.max(100, 300 - stepIdx * 35);
          if (bonusEl) bonusEl.textContent = `当前分值：+${pts}`;
          if (hintEl) hintEl.textContent = stepIdx >= steps.length - 1 ? "已完全清晰 · 快来作答！" : `画面清晰化中 (${stepIdx + 1}/${steps.length})`;
          if (stepIdx >= steps.length - 1) clearQuizTimer();
        }, 1400);
      };
      img.onerror = () => {
        if (!isArcadeOpen() || rt.activeTab !== "quiz" || subMode !== "mosaic") return;
        nextMosaicRound(retryCount + 1);
      };
      img.src = _gameCover(target);

      box.querySelectorAll(".sa-quiz-opt").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (answered) return;
          answered = true;
          clearQuizTimer();
          drawPixelated(canvas, img, 1);
          const picked = Number(btn.dataset.gid);
          const ok = picked === activeAnswer.id;
          box.querySelectorAll(".sa-quiz-opt").forEach((b) => {
            b.disabled = true;
            if (Number(b.dataset.gid) === activeAnswer.id) b.classList.add("correct");
            else if (Number(b.dataset.gid) === picked && !ok) b.classList.add("wrong");
          });
          const fb = document.getElementById("saMosaicFeedback");
          if (ok) {
            streak += 1;
            const gained = Math.max(100, 300 - stepIdx * 35) + Math.min(200, (streak - 1) * 40);
            score += gained;
            playTone(587.3, 0.08, "triangle", 0.16);
            setTimeout(() => playTone(880, 0.14, "triangle", 0.16), 80);
            recordQuizProgress();
            if (fb) fb.innerHTML = `<span style="color:#4ade80;font-weight:800">✨ 答对了！+${gained} 分（连击 ×${streak}）</span><button type="button" class="sa-btn primary" id="saQNextBtn">下一题 →</button>`;
          } else {
            streak = 0;
            playTone(196, 0.22, "sawtooth", 0.12);
            if (fb) fb.innerHTML = `<span style="color:#f87171;font-weight:800">💥 差一点！正确答案是《${_esc(activeAnswer.name)}》</span><button type="button" class="sa-btn primary" id="saQNextBtn">再战一题 →</button>`;
          }
          const sEl = document.getElementById("saQScore");
          const stEl = document.getElementById("saQStreak");
          const bEl = document.getElementById("saQBest");
          if (sEl) sEl.textContent = String(score);
          if (stEl) stEl.textContent = `${streak} 🔥`;
          if (bEl) bEl.textContent = String(best);
          const nb = document.getElementById("saQNextBtn");
          if (nb) nb.addEventListener("click", () => nextMosaicRound(0));
        });
      });
    }

    function pickDistinctHoursGame(excludeId) {
      for (let i = 0; i < 60; i++) {
        const c = withHours[Math.floor(Math.random() * withHours.length)];
        if (c && c.id !== excludeId) return c;
      }
      return withHours[0] || null;
    }

    function renderDuelRound() {
      clearQuizTimer();
      duelLocked = false;
      const myToken = ++duelToken;
      const box = document.getElementById("saQuizInner");
      if (!box) return;
      if (withHours.length < 2) {
        box.innerHTML = `<div style="padding:28px;text-align:center;color:#94a3b8">需要至少 2 款有游玩时长的游戏才能开启时长大比拼！</div>`;
        return;
      }
      if (!duelLeft) duelLeft = pickDistinctHoursGame(null);
      duelRight = pickDistinctHoursGame(duelLeft.id);
      const lH = Number((duelLeft.total_seconds || 0) / 3600).toFixed(1);
      const rH = Number((duelRight.total_seconds || 0) / 3600).toFixed(1);

      box.innerHTML = `
        <div class="sa-duel-grid">
          <div class="sa-duel-card">
            ${_gameCover(duelLeft) ? `<img src="${_gameCover(duelLeft)}" alt=""/>` : `<div style="width:148px;height:196px;border-radius:10px;background:#1e293b;display:grid;place-items:center;font-weight:900">${_esc(duelLeft.name.slice(0, 2))}</div>`}
            <div style="font-weight:800;font-size:14.5px">${_esc(duelLeft.name)}</div>
            <div style="font-size:11.5px;color:#94a3b8">${_esc(duelLeft.sub_platform || duelLeft.platform)}</div>
            <div style="font-size:26px;font-weight:900;color:#38bdf8">${lH} h</div>
          </div>
          <div class="sa-duel-vs">VS</div>
          <div class="sa-duel-card">
            ${_gameCover(duelRight) ? `<img src="${_gameCover(duelRight)}" alt=""/>` : `<div style="width:148px;height:196px;border-radius:10px;background:#1e293b;display:grid;place-items:center;font-weight:900">${_esc(duelRight.name.slice(0, 2))}</div>`}
            <div style="font-weight:800;font-size:14.5px">${_esc(duelRight.name)}</div>
            <div style="font-size:11.5px;color:#94a3b8">${_esc(duelRight.sub_platform || duelRight.platform)}</div>
            <div id="saDuelRightVal" style="font-size:26px;font-weight:900;color:#fbbf24">??? h</div>
            <div class="row-inline" style="gap:8px;margin-top:4px" id="saDuelBtns">
              <button type="button" class="sa-btn primary" id="saDuelHigher">▲ 比左高</button>
              <button type="button" class="sa-btn" id="saDuelLower">▼ 比左低</button>
            </div>
          </div>
        </div>
        <div id="saDuelFb" style="text-align:center;margin-top:12px;min-height:26px;font-weight:800"></div>
      `;

      const guess = (pickHigher) => {
        if (duelLocked) return;
        duelLocked = true;
        const lSec = Number(duelLeft.total_seconds || 0);
        const rSec = Number(duelRight.total_seconds || 0);
        const ok = pickHigher ? (rSec >= lSec) : (rSec <= lSec);
        const rv = document.getElementById("saDuelRightVal");
        const fb = document.getElementById("saDuelFb");
        if (rv) rv.textContent = `${rH} h`;
        if (ok) {
          streak += 1;
          const gained = 180 + Math.min(240, (streak - 1) * 40);
          score += gained;
          playTone(659.3, 0.08, "triangle", 0.16);
          setTimeout(() => playTone(987.8, 0.14, "triangle", 0.16), 80);
          recordQuizProgress();
          if (fb) fb.innerHTML = `<span style="color:#4ade80">✨ 眼光太准了！+${gained} 分（连击 ×${streak}）</span>`;
        } else {
          streak = 0;
          score = 0;
          playTone(185, 0.24, "sawtooth", 0.12);
          if (fb) fb.innerHTML = `<span style="color:#f87171">💥 猜错啦！它实际是 ${rH}h，连击清零重来～</span>`;
        }
        const sEl = document.getElementById("saQScore");
        const stEl = document.getElementById("saQStreak");
        const bEl = document.getElementById("saQBest");
        if (sEl) sEl.textContent = String(score);
        if (stEl) stEl.textContent = `${streak} 🔥`;
        if (bEl) bEl.textContent = String(best);
        const tm = setTimeout(() => {
          if (!isArcadeOpen() || rt.activeTab !== "quiz" || subMode !== "duel" || myToken !== duelToken) return;
          duelLeft = duelRight;
          renderDuelRound();
        }, 1250);
        addCleanup(() => clearTimeout(tm));
      };

      const bh = document.getElementById("saDuelHigher");
      const bl = document.getElementById("saDuelLower");
      if (bh) bh.addEventListener("click", () => guess(true));
      if (bl) bl.addEventListener("click", () => guess(false));
    }

    function bootSubMode() {
      stage.innerHTML = renderHud();
      const bm = document.getElementById("saQModeMosaic");
      const bd = document.getElementById("saQModeDuel");
      if (bm) bm.addEventListener("click", () => { subMode = "mosaic"; bootSubMode(); });
      if (bd) bd.addEventListener("click", () => { subMode = "duel"; duelLeft = null; bootSubMode(); });
      if (subMode === "mosaic") nextMosaicRound();
      else renderDuelRound();
    }

    bootSubMode();
  }

  /* ============================================================================
     GAME 2: 🐍 热力图贪吃蛇 (Heatmap Neon Snake)
     ============================================================================ */
  function mountSnakeGame() {
    const stage = document.getElementById("saStage");
    if (!stage) return;
    const COLS = 22, ROWS = 16, CELL = 25;
    let best = loadBestScores().snake || 0;
    let snake = [], dir = { x: 1, y: 0 }, dirQueue = [];
    let food = null, score = 0, running = false, paused = false, gameOver = false, deadAt = 0;
    let stepMs = 125, lastTick = 0, rafId = 0;

    stage.innerHTML = `
      <div class="sa-hud">
        <div class="sa-hud-stats">
          <div class="sa-stat"><span>SCORE</span><strong id="saSnScore">0</strong></div>
          <div class="sa-stat"><span>LENGTH</span><strong id="saSnLen" style="color:#4ade80">4</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saSnBest" style="color:#fbbf24">${best}</strong></div>
        </div>
        <div class="row-inline" style="gap:8px">
          <button type="button" class="sa-btn primary" id="saSnStart">▶ 开始 / 重开</button>
          <button type="button" class="sa-btn" id="saSnPause">⏸ 暂停</button>
        </div>
      </div>
      <div class="sa-canvas-wrap">
        <canvas class="sa-canvas" id="saSnakeCanvas" width="${COLS * CELL}" height="${ROWS * CELL}"></canvas>
        <div class="sa-dpad">
          <div></div><button type="button" data-d="up">▲</button><div></div>
          <button type="button" data-d="left">◀</button><button type="button" data-d="down">▼</button><button type="button" data-d="right">▶</button>
        </div>
      </div>
    `;

    const canvas = document.getElementById("saSnakeCanvas");
    const ctx = canvas.getContext("2d");

    function spawnFood() {
      const occ = new Set(snake.map((p) => `${p.x},${p.y}`));
      const free = [];
      for (let x = 0; x < COLS; x++) for (let y = 0; y < ROWS; y++) if (!occ.has(`${x},${y}`)) free.push({ x, y });
      if (!free.length) return null;
      const pos = free[Math.floor(Math.random() * free.length)];
      const r = Math.random();
      const kind = r < 0.12 ? "trophy" : (r < 0.34 ? "star" : "normal");
      return { ...pos, kind };
    }

    function resetGame() {
      snake = [{ x: 8, y: 8 }, { x: 7, y: 8 }, { x: 6, y: 8 }, { x: 5, y: 8 }];
      dir = { x: 1, y: 0 };
      dirQueue = [];
      score = 0;
      stepMs = 125;
      paused = false;
      gameOver = false;
      running = true;
      food = spawnFood();
      lastTick = performance.now();
      updateHud();
    }

    function updateHud() {
      const s = document.getElementById("saSnScore");
      const l = document.getElementById("saSnLen");
      const b = document.getElementById("saSnBest");
      if (s) s.textContent = String(score);
      if (l) l.textContent = String(snake.length);
      if (b) b.textContent = String(best);
    }

    function queueDir(nx, ny) {
      const ref = dirQueue.length ? dirQueue[dirQueue.length - 1] : dir;
      if (ref.x + nx === 0 && ref.y + ny === 0) return;
      if (ref.x === nx && ref.y === ny) return;
      if (dirQueue.length < 2) dirQueue.push({ x: nx, y: ny });
    }

    function drawTile(x, y, color, rad = 6) {
      const px = x * CELL + 2, py = y * CELL + 2, sz = CELL - 4;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.roundRect ? ctx.roundRect(px, py, sz, sz, rad) : ctx.fillRect(px, py, sz, sz);
      ctx.fill();
    }

    function draw() {
      ctx.fillStyle = "#060b14";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      // Heatmap empty grid squares
      for (let x = 0; x < COLS; x++) {
        for (let y = 0; y < ROWS; y++) {
          drawTile(x, y, "rgba(148,163,184,0.08)", 5);
        }
      }
      // Food
      if (food) {
        if (food.kind === "trophy") {
          drawTile(food.x, food.y, "rgba(250,204,21,0.28)", 6);
          ctx.font = "16px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillText("🏆", food.x * CELL + CELL / 2, food.y * CELL + CELL / 2 + 1);
        } else if (food.kind === "star") {
          drawTile(food.x, food.y, "rgba(244,114,182,0.32)", 6);
          ctx.font = "16px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillText("★", food.x * CELL + CELL / 2, food.y * CELL + CELL / 2 + 1);
        } else {
          drawTile(food.x, food.y, "#4ade80", 6);
        }
      }
      // Snake
      snake.forEach((seg, i) => {
        const t = 1 - i / Math.max(1, snake.length);
        const col = i === 0 ? "#38bdf8" : (t > 0.6 ? "#22c55e" : (t > 0.3 ? "#16a34a" : "#15803d"));
        drawTile(seg.x, seg.y, col, i === 0 ? 8 : 5);
      });

      if (!running || paused || gameOver) {
        ctx.fillStyle = "rgba(6,11,20,0.68)";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#f8fafc";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.font = "900 24px 'Microsoft YaHei', sans-serif";
        ctx.fillText(gameOver ? `GAME OVER · ${score} 分` : (paused ? "已暂停" : "热力图贪吃蛇"), canvas.width / 2, canvas.height / 2 - 14);
        ctx.fillStyle = "#94a3b8";
        ctx.font = "600 14px 'Microsoft YaHei', sans-serif";
        ctx.fillText("按 方向键 / WASD 或点击「开始」启程 · 吃掉 ★(+150) & 🏆(+300)", canvas.width / 2, canvas.height / 2 + 20);
      }
    }

    function tick(now) {
      if (!isArcadeOpen() || rt.activeTab !== "snake") return;
      rafId = requestAnimationFrame(tick);
      if (running && !paused && !gameOver && now - lastTick >= stepMs) {
        lastTick = now;
        if (dirQueue.length) dir = dirQueue.shift();
        const head = { x: snake[0].x + dir.x, y: snake[0].y + dir.y };
        if (head.x < 0 || head.x >= COLS || head.y < 0 || head.y >= ROWS || snake.some((p) => p.x === head.x && p.y === head.y)) {
          gameOver = true;
          running = false;
          deadAt = performance.now();
          best = saveBestScore("snake", score);
          if (window.gcRecordEvent) {
            if (score > 0) window.gcRecordEvent("snake_best_score", score);
            if (snake.length >= 4) window.gcRecordEvent("snake_best_len", snake.length);
          }
          setTimeout(refreshArcadeAchPanel, 450);
          updateHud();
          playTone(170, 0.25, "sawtooth", 0.14);
        } else {
          snake.unshift(head);
          if (food && head.x === food.x && head.y === food.y) {
            const pts = food.kind === "trophy" ? 300 : (food.kind === "star" ? 150 : 50);
            score += pts;
            best = saveBestScore("snake", score);
            if (window.gcRecordEvent) {
              if (score >= 500) window.gcRecordEvent("snake_best_score", score);
              if (snake.length >= 28) window.gcRecordEvent("snake_best_len", snake.length);
            }
            stepMs = Math.max(76, 125 - Math.floor(snake.length * 1.4));
            playTone(food.kind === "trophy" ? 988 : (food.kind === "star" ? 784 : 523), 0.09, "triangle", 0.15);
            food = spawnFood();
            updateHud();
          } else {
            snake.pop();
          }
        }
      }
      draw();
    }

    const onKey = (e) => {
      if (!isArcadeOpen() || rt.activeTab !== "snake" || isTypingInField()) return;
      const k = (e.key || "").toLowerCase();
      const c = e.code || "";
      const isUp = k === "arrowup" || k === "w" || c === "ArrowUp" || c === "KeyW";
      const isDown = k === "arrowdown" || k === "s" || c === "ArrowDown" || c === "KeyS";
      const isLeft = k === "arrowleft" || k === "a" || c === "ArrowLeft" || c === "KeyA";
      const isRight = k === "arrowright" || k === "d" || c === "ArrowRight" || c === "KeyD";
      const isStartKey = k === " " || c === "Space" || k === "enter" || c === "Enter";
      if (isUp || isDown || isLeft || isRight || isStartKey) e.preventDefault();
      if (isStartKey) {
        if (!running || gameOver) resetGame();
        else paused = !paused;
        return;
      }
      if (!(isUp || isDown || isLeft || isRight)) return;
      if (!running) {
        if (gameOver && performance.now() - deadAt < 280) return;
        resetGame();
      }
      if (paused) paused = false;
      if (isUp) queueDir(0, -1);
      else if (isDown) queueDir(0, 1);
      else if (isLeft) queueDir(-1, 0);
      else if (isRight) queueDir(1, 0);
    };
    window.addEventListener("keydown", onKey);
    addCleanup(() => { window.removeEventListener("keydown", onKey); cancelAnimationFrame(rafId); });

    document.getElementById("saSnStart").addEventListener("click", (ev) => { ev.currentTarget.blur(); resetGame(); });
    document.getElementById("saSnPause").addEventListener("click", (ev) => { ev.currentTarget.blur(); if (running) paused = !paused; });
    stage.querySelectorAll(".sa-dpad button").forEach((b) => {
      b.addEventListener("click", () => {
        b.blur();
        if (!running) resetGame();
        if (paused) paused = false;
        const d = b.dataset.d;
        if (d === "up") queueDir(0, -1);
        else if (d === "down") queueDir(0, 1);
        else if (d === "left") queueDir(-1, 0);
        else if (d === "right") queueDir(1, 0);
      });
    });

    resetGame();
    rafId = requestAnimationFrame(tick);
  }

  /* ============================================================================
     GAME 3: 🧱 像素弹珠打砖块 (Cover-Reveal Breakout!)
     ============================================================================ */
  async function mountBreakoutGame() {
    const stage = document.getElementById("saStage");
    if (!stage) return;
    const pool = await ensureGamesPool();
    const covPool = pool.filter((g) => Boolean(_gameCover(g)) && g.name);

    const W = 560, H = 410;
    let best = loadBestScores().breakout || 0;
    let score = 0, lives = 3, level = 1, running = false, cleared = false, gameOver = false, stageLostLife = false;
    let speedFactor = Math.max(0.8, Math.min(3.2, Number(localStorage.getItem("gc_sa_br_spd_v2") || "1.6") || 1.6));
    const speedMeta = (v) => {
      if (v <= 1.15) return { icon: "🐢", label: "悠闲", color: "#4ade80" };
      if (v <= 1.65) return { icon: "🎯", label: "标准", color: "#38bdf8" };
      if (v <= 2.25) return { icon: "🔥", label: "疾风", color: "#fb923c" };
      if (v <= 2.75) return { icon: "⚡", label: "狂暴", color: "#f472b6" };
      return { icon: "💀", label: "极速", color: "#ef4444" };
    };
    const initMeta = speedMeta(speedFactor);
    let paddle = { x: W / 2 - 56, w: 112, h: 12 };
    let balls = [];
    let bricks = [];
    let drops = [];
    let mysteryGame = null, mysteryImg = null, stageToken = 0;
    let keys = { left: false, right: false };
    let rafId = 0, lastFrameTs = 0;

    stage.innerHTML = `
      <div class="sa-hud">
        <div class="sa-hud-stats">
          <div class="sa-stat"><span>SCORE</span><strong id="saBrScore">0</strong></div>
          <div class="sa-stat"><span>STAGE</span><strong id="saBrStage" style="color:#f472b6">1</strong></div>
          <div class="sa-stat"><span>LIVES</span><strong id="saBrLives" style="color:#4ade80">❤❤❤</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saBrBest" style="color:#fbbf24">${best}</strong></div>
        </div>
        <div class="row-inline" style="gap:8px;flex-wrap:wrap">
          <div class="sa-br-speed-box" title="自由拖动调整球速：0.8x 悠闲慢速 → 3.2x 极速挑战（支持局中实时生效）">
            <span style="font-size:11.5px;color:#94a3b8;font-weight:700">球速</span>
            <input type="range" class="sa-br-speed-slider" id="saBrSpeed" min="0.8" max="3.2" step="0.1" value="${speedFactor.toFixed(1)}" />
            <span class="sa-br-speed-tag" id="saBrSpeedTag" style="color:${initMeta.color}">${initMeta.icon} ${initMeta.label} ${speedFactor.toFixed(1)}x</span>
          </div>
          <button type="button" class="sa-btn primary" id="saBrRestart">↻ 换新封面重开</button>
        </div>
      </div>
      <div class="sa-canvas-wrap">
        <canvas class="sa-canvas" id="saBreakoutCanvas" width="${W}" height="${H}" style="cursor:ew-resize"></canvas>
        <div style="font-size:12px;color:#94a3b8" id="saBrHint">移动鼠标或按 ← / → 控制挡板，击碎所有砖块揭晓藏在背后的游戏库封面！（道具：↔宽板 / ⚡分裂球 / ❤生命）</div>
      </div>
    `;

    const canvas = document.getElementById("saBreakoutCanvas");
    const ctx = canvas.getContext("2d");

    function updateHud() {
      const s = document.getElementById("saBrScore");
      const st = document.getElementById("saBrStage");
      const l = document.getElementById("saBrLives");
      const b = document.getElementById("saBrBest");
      if (s) s.textContent = String(score);
      if (st) st.textContent = String(level);
      if (l) l.textContent = "❤".repeat(Math.max(0, lives)) || "0";
      if (b) b.textContent = String(best);
    }

    function _baseBallSpeed() {
      return Math.min(13.8, (3.85 + (level - 1) * 0.42) * speedFactor);
    }

    function initStage(newGame = false) {
      if (newGame) { score = 0; lives = 3; level = 1; }
      cleared = false; gameOver = false; running = true; stageLostLife = false;
      lastFrameTs = performance.now();
      paddle = { x: W / 2 - 56, w: 112, h: 12 };
      const spd = _baseBallSpeed();
      balls = [{ x: W / 2, y: H - 56, vx: spd * (Math.random() < 0.5 ? -0.62 : 0.62), vy: -spd, r: 7 }];
      drops = [];
      bricks = [];
      const rows = 5, cols = 8, bw = 60, bh = 24, gap = 6, ox = (W - (cols * bw + (cols - 1) * gap)) / 2, oy = 42;
      const rowCols = ["#f472b6", "#c084fc", "#38bdf8", "#34d399", "#fbbf24"];
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          bricks.push({ x: ox + c * (bw + gap), y: oy + r * (bh + gap), w: bw, h: bh, alive: true, color: rowCols[r % rowCols.length] });
        }
      }
      mysteryImg = null;
      const myStageTok = ++stageToken;
      if (covPool.length) {
        mysteryGame = covPool[Math.floor(Math.random() * covPool.length)];
        const im = new Image();
        im.onload = () => { if (myStageTok === stageToken) mysteryImg = im; };
        im.src = _gameCover(mysteryGame);
      } else {
        mysteryGame = null;
      }
      updateHud();
    }

    function step(now) {
      if (!isArcadeOpen() || rt.activeTab !== "breakout") return;
      rafId = requestAnimationFrame(step);
      const ts = typeof now === "number" ? now : performance.now();
      if (!lastFrameTs) lastFrameTs = ts;
      // Delta-time normalization anchored to 60Hz so 120Hz/144Hz/165Hz/240Hz monitors play at identical smooth speed!
      const dtScale = Math.max(0.2, Math.min(2.2, (ts - lastFrameTs) / (1000 / 60)));
      lastFrameTs = ts;

      if (running && !cleared && !gameOver) {
        const curBallSpd = _baseBallSpeed();
        const padSpd = Math.max(8.0, curBallSpd * (speedFactor >= 1.8 ? 1.85 : 1.45));
        if (keys.left) paddle.x = Math.max(8, paddle.x - padSpd * dtScale);
        if (keys.right) paddle.x = Math.min(W - paddle.w - 8, paddle.x + padSpd * dtScale);

        // Sub-stepping prevents high-speed balls (up to 3.2x) from ever tunneling through paddles or bricks
        let maxBallStep = 0;
        for (const b of balls) maxBallStep = Math.max(maxBallStep, Math.hypot(b.vx, b.vy) * dtScale);
        const subSteps = Math.max(1, Math.min(6, Math.ceil(maxBallStep / 4.2)));
        const subDt = dtScale / subSteps;

        for (let sIdx = 0; sIdx < subSteps; sIdx++) {
          for (let i = balls.length - 1; i >= 0; i--) {
            const b = balls[i];
            b.x += b.vx * subDt; b.y += b.vy * subDt;
            if (b.x - b.r < 0) { b.x = b.r; b.vx = Math.abs(b.vx); }
            if (b.x + b.r > W) { b.x = W - b.r; b.vx = -Math.abs(b.vx); }
            if (b.y - b.r < 0) { b.y = b.r; b.vy = Math.abs(b.vy); }
            // Paddle collision
            const py = H - 30;
            if (b.vy > 0 && b.y + b.r >= py && b.y - b.r <= py + paddle.h && b.x >= paddle.x - 4 && b.x <= paddle.x + paddle.w + 4) {
              const rel = (b.x - (paddle.x + paddle.w / 2)) / (paddle.w / 2);
              const speed = Math.hypot(b.vx, b.vy);
              const angle = Math.max(-1.18, Math.min(1.18, rel * 1.12));
              b.vx = Math.sin(angle) * speed;
              b.vy = -Math.abs(Math.cos(angle) * speed);
              b.y = py - b.r - 0.5;
              playTone(440, 0.05, "triangle", 0.12);
            }
            // Brick collision
            for (const br of bricks) {
              if (!br.alive) continue;
              if (b.x + b.r > br.x && b.x - b.r < br.x + br.w && b.y + b.r > br.y && b.y - b.r < br.y + br.h) {
                br.alive = false;
                const overlapL = (b.x + b.r) - br.x;
                const overlapR = (br.x + br.w) - (b.x - b.r);
                const overlapT = (b.y + b.r) - br.y;
                const overlapB = (br.y + br.h) - (b.y - b.r);
                if (Math.min(overlapL, overlapR) < Math.min(overlapT, overlapB)) b.vx = -b.vx;
                else b.vy = -b.vy;
                score += 40;
                best = saveBestScore("breakout", score);
                playTone(620 + Math.random() * 240, 0.06, "sine", 0.12);
                if (Math.random() < 0.18) {
                  const kinds = ["wide", "multi", "life"];
                  drops.push({ x: br.x + br.w / 2, y: br.y + br.h / 2, vy: 2.3 + Math.min(1.6, speedFactor * 0.45), kind: kinds[Math.floor(Math.random() * kinds.length)] });
                }
                updateHud();
                break;
              }
            }
            if (b.y - b.r > H) balls.splice(i, 1);
          }
        }

        // Power-up drops
        for (let i = drops.length - 1; i >= 0; i--) {
          const d = drops[i];
          d.y += d.vy * dtScale;
          const py = H - 30;
          if (d.y + 10 >= py && d.y - 10 <= py + paddle.h && d.x >= paddle.x && d.x <= paddle.x + paddle.w) {
            if (d.kind === "wide") paddle.w = Math.min(168, paddle.w + 26);
            else if (d.kind === "life") lives = Math.min(5, lives + 1);
            else if (d.kind === "multi" && balls.length) {
              const ref = balls[0];
              balls.push({ ...ref, vx: -ref.vx || 3.4, vy: -Math.abs(ref.vy) });
              balls.push({ ...ref, vx: (ref.vx || 3.4) * 0.7, vy: -Math.abs(ref.vy) * 1.05 });
            }
            score += 80;
            best = saveBestScore("breakout", score);
            playTone(880, 0.1, "triangle", 0.15);
            updateHud();
            drops.splice(i, 1);
          } else if (d.y > H + 16) {
            drops.splice(i, 1);
          }
        }

        if (!balls.length) {
          lives -= 1;
          stageLostLife = true;
          updateHud();
          if (lives <= 0) {
            gameOver = true; running = false;
            playTone(165, 0.28, "sawtooth", 0.14);
          } else {
            const spd = _baseBallSpeed();
            balls = [{ x: paddle.x + paddle.w / 2, y: H - 56, vx: spd * 0.62, vy: -spd, r: 7 }];
          }
        }
        if (bricks.every((br) => !br.alive)) {
          cleared = true;
          score += 500;
          best = saveBestScore("breakout", score);
          if (window.gcRecordEvent) {
            window.gcRecordEvent("breakout_clears", 1);
            if (speedFactor >= 2.8) window.gcRecordEvent("breakout_max_clears", 1);
            if (speedFactor >= 3.0 && !stageLostLife) window.gcRecordEvent("breakout_max_flawless", 1);
          }
          setTimeout(refreshArcadeAchPanel, 450);
          updateHud();
          playTone(784, 0.1, "triangle", 0.16);
          setTimeout(() => playTone(1046.5, 0.2, "triangle", 0.16), 110);
        }
      }

      // Render stage
      ctx.fillStyle = "#060b16";
      ctx.fillRect(0, 0, W, H);

      // Draw revealed mystery cover behind brick zone!
      const rx = 20, ry = 42, rw = W - 40, rh = 5 * 30 - 6;
      if (mysteryImg) {
        ctx.save();
        ctx.globalAlpha = cleared ? 0.96 : 0.78;
        ctx.drawImage(mysteryImg, rx, ry, rw, rh);
        ctx.restore();
      }
      // Draw remaining bricks covering it
      for (const br of bricks) {
        if (!br.alive) continue;
        ctx.fillStyle = br.color;
        ctx.beginPath();
        ctx.roundRect ? ctx.roundRect(br.x, br.y, br.w, br.h, 5) : ctx.fillRect(br.x, br.y, br.w, br.h);
        ctx.fill();
        ctx.fillStyle = "rgba(255,255,255,0.22)";
        ctx.fillRect(br.x + 3, br.y + 2, br.w - 6, 4);
      }
      // Power-ups
      ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.font = "14px sans-serif";
      for (const d of drops) {
        ctx.fillStyle = d.kind === "life" ? "#ef4444" : (d.kind === "multi" ? "#f59e0b" : "#38bdf8");
        ctx.beginPath(); ctx.arc(d.x, d.y, 11, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = "#fff";
        ctx.fillText(d.kind === "life" ? "❤" : (d.kind === "multi" ? "⚡" : "↔"), d.x, d.y + 1);
      }
      // Paddle
      const pg = ctx.createLinearGradient(paddle.x, 0, paddle.x + paddle.w, 0);
      pg.addColorStop(0, "#38bdf8"); pg.addColorStop(1, "#f472b6");
      ctx.fillStyle = pg;
      ctx.beginPath();
      ctx.roundRect ? ctx.roundRect(paddle.x, H - 30, paddle.w, paddle.h, 6) : ctx.fillRect(paddle.x, H - 30, paddle.w, paddle.h);
      ctx.fill();
      // Balls
      for (const b of balls) {
        ctx.fillStyle = "#ffffff";
        ctx.beginPath(); ctx.arc(b.x, b.y, b.r, 0, Math.PI * 2); ctx.fill();
      }

      if (cleared || gameOver) {
        ctx.fillStyle = "rgba(6,11,22,0.72)";
        ctx.fillRect(0, H * 0.52, W, H * 0.48);
        ctx.fillStyle = cleared ? "#4ade80" : "#f87171";
        ctx.font = "900 22px 'Microsoft YaHei', sans-serif";
        ctx.fillText(cleared ? `🎉 揭晓封面：《${(mysteryGame && mysteryGame.name) || "神秘神作"}》` : `GAME OVER · ${score} 分`, W / 2, H * 0.67);
        ctx.fillStyle = "#e2e8f0";
        ctx.font = "600 14px 'Microsoft YaHei', sans-serif";
        ctx.fillText(cleared ? "点击画布或按 空格 进入下一关 (+500 通关分！)" : "点击画布或按 空格 再来一局", W / 2, H * 0.78);
      }
    }

    const onMove = (e) => {
      const rect = canvas.getBoundingClientRect();
      const cx = ((e.clientX - rect.left) / rect.width) * W;
      paddle.x = Math.max(8, Math.min(W - paddle.w - 8, cx - paddle.w / 2));
    };
    const onClick = () => {
      if (cleared) { level += 1; initStage(false); }
      else if (gameOver) { initStage(true); }
    };
    const onKeyDown = (e) => {
      if (!isArcadeOpen() || rt.activeTab !== "breakout" || isTypingInField()) return;
      const k = e.key.toLowerCase();
      if (k === "arrowleft" || k === "a") { e.preventDefault(); keys.left = true; }
      if (k === "arrowright" || k === "d") { e.preventDefault(); keys.right = true; }
      if (k === " ") {
        e.preventDefault();
        if (cleared) { level += 1; initStage(false); }
        else if (gameOver) initStage(true);
      }
    };
    const onKeyUp = (e) => {
      const k = e.key.toLowerCase();
      if (k === "arrowleft" || k === "a") keys.left = false;
      if (k === "arrowright" || k === "d") keys.right = false;
    };

    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("click", onClick);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    document.getElementById("saBrRestart").addEventListener("click", () => initStage(true));
    const spdInp = document.getElementById("saBrSpeed");
    const spdTag = document.getElementById("saBrSpeedTag");
    if (spdInp) {
      spdInp.addEventListener("input", () => {
        speedFactor = Math.max(0.8, Math.min(3.2, Number(spdInp.value || 1.6) || 1.6));
        try { localStorage.setItem("gc_sa_br_spd_v2", speedFactor.toFixed(1)); } catch { }
        const m = speedMeta(speedFactor);
        if (spdTag) {
          spdTag.textContent = `${m.icon} ${m.label} ${speedFactor.toFixed(1)}x`;
          spdTag.style.color = m.color;
        }
        const targetSpd = _baseBallSpeed();
        for (const b of balls) {
          const cur = Math.hypot(b.vx, b.vy) || 1;
          b.vx = (b.vx / cur) * targetSpd;
          b.vy = (b.vy / cur) * targetSpd;
        }
      });
    }
    addCleanup(() => {
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("click", onClick);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      cancelAnimationFrame(rafId);
    });

    initStage(true);
    rafId = requestAnimationFrame(step);
  }

  /* ============================================================================
     GAME 4: ⚡ 音游节拍抓拍手 (4-Lane Anime Rhythm Catcher D / F / J / K + WebAudio Synth BGM)
     ============================================================================ */
  function mountRhythmGame() {
    const stage = document.getElementById("saStage");
    if (!stage) return;
    const W = 460, H = 368, JUDGE_Y = 310, LANES = 4;
    const LANE_KEYS = ["d", "f", "j", "k"];
    const LANE_COLS = ["#38bdf8", "#f472b6", "#c084fc", "#4ade80"];
    const LANE_FREQS = [523.25, 659.25, 783.99, 1046.5];

    const midiToHz = (m) => 440 * Math.pow(2, (m - 69) / 12);

    // 3 Composed 8-bar (64 eighth-note steps) multi-instrument Web Audio tracks
    // Each step = 0.5 beat; 0 = rest. Lead + Bass + Chord Arp + Drum groove!
    const TRACKS = [
      {
        id: "waltz",
        name: "🌸 星璃圆舞曲 (116 BPM)",
        bpm: 116,
        speed: 270,
        duration: 40,
        leadType: "triangle",
        shimmer: true,
        // F Major dreamy anime box-music melody (64 eighth-note steps = 8 bars of 4/4)
        lead: [
          77, 0, 81, 0, 84, 0, 81, 79,   76, 0, 79, 0, 84, 0, 79, 0,
          74, 0, 77, 0, 81, 0, 79, 77,   76, 0, 72, 0, 76, 79, 81, 0,
          82, 0, 81, 0, 79, 0, 77, 0,    81, 0, 84, 0, 86, 0, 84, 81,
          79, 0, 81, 82, 81, 0, 79, 0,   77, 0, 76, 0, 79, 0, 77, 0,
        ],
        chords: [
          [65, 69, 72], [60, 64, 67], [62, 65, 69], [57, 60, 64],
          [58, 62, 65], [65, 69, 72], [55, 58, 62], [60, 64, 67],
        ],
        bass: [53, 48, 50, 45, 46, 53, 43, 48],
        drumStyle: "soft",
      },
      {
        id: "cyber",
        name: "⚡ 赛博霓虹冲刺 (136 BPM)",
        bpm: 136,
        speed: 335,
        duration: 42,
        leadType: "sawtooth",
        shimmer: false,
        // A Minor energetic arcade synthwave lead (64 eighth-note steps)
        lead: [
          81, 0, 84, 0, 88, 0, 86, 84,   81, 0, 79, 81, 84, 0, 79, 0,
          77, 0, 81, 0, 84, 86, 84, 81,  79, 0, 83, 0, 86, 0, 83, 0,
          81, 84, 88, 0, 91, 0, 88, 86,  84, 0, 81, 84, 86, 0, 84, 81,
          77, 0, 81, 84, 83, 0, 79, 83,  81, 0, 76, 79, 81, 0, 0, 0,
        ],
        chords: [
          [57, 60, 64], [53, 57, 60], [60, 64, 67], [55, 59, 62],
          [57, 60, 64], [53, 57, 60], [50, 53, 57], [52, 56, 59],
        ],
        bass: [45, 41, 48, 43, 45, 41, 50, 40],
        drumStyle: "cyber",
      },
      {
        id: "boss",
        name: "👑 魔王城狂想曲 (156 BPM)",
        bpm: 156,
        speed: 390,
        duration: 44,
        leadType: "square",
        shimmer: false,
        // D Minor Baroque Castlevania / JRPG Boss chiptune (64 eighth-note steps)
        lead: [
          74, 77, 81, 77, 86, 0, 85, 86,   82, 79, 77, 79, 81, 0, 79, 77,
          79, 82, 86, 82, 85, 0, 81, 85,   86, 81, 77, 74, 81, 0, 0, 0,
          86, 0, 84, 82, 81, 79, 77, 79,   84, 0, 82, 81, 79, 77, 76, 79,
          82, 81, 79, 77, 76, 77, 79, 81,  85, 0, 81, 85, 86, 0, 86, 0,
        ],
        chords: [
          [62, 65, 69], [58, 62, 65], [55, 58, 62], [57, 61, 64],
          [62, 65, 69], [60, 64, 67], [58, 62, 65], [57, 61, 64],
        ],
        bass: [50, 46, 43, 45, 50, 48, 46, 45],
        drumStyle: "boss",
      },
    ];

    const GCV = window.GCVocaloid || {};
    let trackIdx = 0;
    let sourceMode = "synth"; // "synth" | "library" | "search" | "midi" | "local"
    let synthStyle = localStorage.getItem("gc_sa_rhythm_vstyle") || "vocal"; // "rhythm" | "vocal"
    let voiceId = localStorage.getItem("gc_sa_rhythm_voice") || "miku_classic";
    let producerId = localStorage.getItem("gc_sa_rhythm_producer") || "mitchie_m";
    let leadInstId = localStorage.getItem("gc_sa_rhythm_lead_inst") || "piano";
    let arrangeMode = "auto"; // "auto" | "vocal" | "instrumental"
    let difficulty = localStorage.getItem("gc_sa_rhythm_diff") || "normal"; // "easy" | "normal" | "hard"
    let customSong = null; // { title, artist, cover, coverImg, buffer, pureScore, duration, bpm, noteCount, isPureOnly, libraryId }
    let libraryItems = [];
    let libFilter = "";
    let libFavOnly = false;
    let editingLibId = null;
    let rearrangeLibId = null;
    let activeLibraryTrackId = null;
    let openDrawer = ""; // "" | "library" | "vocal"
    let activeLibTab = "library"; // "library" | "search" | "midi" | "builtin"
    let searchResults = [];
    let midiResults = [];
    let searching = false;
    let midiSearching = false;
    let decodingMsg = "";
    let best = loadBestScores().rhythm || 0;
    let notes = [], score = 0, combo = 0, maxCombo = 0, fever = 0;
    // 6-tier precision rhythm judgment counters + live hit-error tracker
    let hits = { max: 0, perfect: 0, great: 0, good: 0, bad: 0, miss: 0 };
    let hitErrors = []; // { ms, color, t }
    let errSumMs = 0, errCount = 0;
    let popups = [], laneFlash = [0, 0, 0, 0];
    let started = false, finished = false, rafId = 0;
    let songStartAudioTime = 0, countInSec = 0, beatPulse = 0;
    let activeDuration = 40, activeBpm = 116, activeSpeed = 300, activePhaseOffset = 0;
    let audioOffsetMs = Math.max(-150, Math.min(150, Number(localStorage.getItem("gc_sa_rhythm_offset_ms") || 0)));
    let scrollMul = Math.max(0.7, Math.min(2.2, Number(localStorage.getItem("gc_sa_rhythm_hispeed") || 1.0)));
    let schedTimer = 0, nextStepIdx = 0, nextCountInBeat = 0;
    let masterGain = null, bgmGain = null, sfxGain = null, vocalBus = null, analyser = null, freqData = null, noiseBuf = null;
    let activeAudioSrc = null;
    let activePureScore = null;
    let prevVocalMidi = 0;
    let genSongSeq = 0;
    let muted = false;
    let volume = Math.max(0, Math.min(1, Number(localStorage.getItem("gc_sa_rhythm_vol") || "0.75") || 0.75));

    const QUICK_SONG_QUERIES = ["晴天", "七里香", "灰色と青", "千本桜", "卡农 Canon in D", "天空之城", "YOASOBI", "Persona 5", "Bad Apple", "原神"];
    const QUICK_MIDI_QUERIES = ["Zelda", "Final Fantasy", "Persona", "Castlevania", "Pokemon", "Chrono Trigger", "Mario", "Sonic", "Metal Gear"];
    const LEAD_INST_PROFILES = {
      piano: { name: "🎹 钢琴主奏", short: "钢琴" },
      guitar: { name: "🎸 吉他主奏", short: "吉他" },
      violin: { name: "🎻 小提琴主奏", short: "小提琴" },
      musicbox: { name: "🎵 八音盒", short: "八音盒" },
      synth: { name: "✨ 动漫合成器", short: "合成器" },
    };
    if (!LEAD_INST_PROFILES[leadInstId]) leadInstId = "piano";
    const DIFF_PRESETS = {
      easy:   { label: "🌱 简单", threshMul: 1.48, minGap: 0.28, laneGap: 0.34, speed: 270, chordMul: 99, maxNotesPerSec: 2.3 },
      normal: { label: "⚡ 标准", threshMul: 0.94, minGap: 0.155, laneGap: 0.22, speed: 340, chordMul: 2.35, maxNotesPerSec: 4.2 },
      hard:   { label: "🔥 困难", threshMul: 0.56, minGap: 0.095, laneGap: 0.15, speed: 410, chordMul: 1.75, maxNotesPerSec: 6.5 },
    };

    const VOCAL_PROFILES = GCV.VOICES || {
      miku_classic: { name: "初音 · Classic (V2/V3)", short: "初音 Classic", formant: 1.24, oct: 0, vibRate: 5.8, vibDepth: 11, breath: 0.045, bright: 1.18, color: "#39c5bb" },
    };
    const PRODUCER_PROFILES = GCV.PRODUCERS || {
      mitchie_m: { name: "🌟 Mitchie M · 拟真神调教", short: "Mitchie M 调教", desc: "自然起音滑音 + 真实换气动态 + 流行钢琴电音" },
    };
    if (!VOCAL_PROFILES[voiceId]) voiceId = "miku_classic";
    if (!PRODUCER_PROFILES[producerId]) producerId = "mitchie_m";

    const SING_SYLLABLES = GCV.SING_SYLLABLES || [
      { v: "i", txt: "ミ" }, { v: "u", txt: "ク" }, { v: "a", txt: "ラ" }, { v: "o", txt: "ノ" },
    ];
    function getStepSyllable(tr, mod64) {
      if (tr.lyrics && tr.lyrics[mod64]) return tr.lyrics[mod64];
      return SING_SYLLABLES[mod64 % SING_SYLLABLES.length];
    }

    function generateRandomAnimeTrack() {
      genSongSeq += 1;
      const themes = [
        { tag: "🌸 星光物语", bpmMin: 122, bpmMax: 134, drum: "soft",  leadType: "triangle", shimmer: true,  progs: [[60,64,67],[62,65,69],[64,67,71],[57,60,64],[65,69,72],[67,71,74],[64,67,71],[60,64,67]], scale: [72,74,76,79,81,84,86,88], bass: [48,50,52,45,53,55,52,48] },
        { tag: "💚 电子歌姬电波", bpmMin: 136, bpmMax: 152, drum: "cyber", leadType: "sawtooth", shimmer: true,  progs: [[65,69,72],[67,71,74],[64,67,71],[57,60,64],[62,65,69],[67,71,74],[60,64,67],[60,64,67]], scale: [72,74,76,79,81,84,86,88], bass: [53,55,52,45,50,55,48,48] },
        { tag: "⚡ 疾走夜空巡礼", bpmMin: 144, bpmMax: 162, drum: "boss",  leadType: "sawtooth", shimmer: false, progs: [[57,60,64],[53,57,60],[60,64,67],[55,59,62],[57,60,64],[53,57,60],[50,53,57],[52,56,59]], scale: [69,72,74,76,79,81,84,88], bass: [45,41,48,43,45,41,50,40] },
        { tag: "☁ 樱色微风幻想", bpmMin: 114, bpmMax: 128, drum: "soft",  leadType: "triangle", shimmer: true,  progs: [[65,69,72],[64,67,71],[62,65,69],[60,64,67],[65,69,72],[67,71,74],[57,60,64],[67,71,74]], scale: [72,74,76,77,79,81,84,86], bass: [53,52,50,48,53,55,45,55] },
      ];
      const tpl = themes[Math.floor(Math.random() * themes.length)];
      const bpm = tpl.bpmMin + Math.floor(Math.random() * (tpl.bpmMax - tpl.bpmMin + 1));
      const transpose = [-2, 0, 2, 3][Math.floor(Math.random() * 4)];
      const chords = tpl.progs.map((c) => c.map((n) => n + transpose));
      const bass = tpl.bass.map((n) => n + transpose);
      const scale = tpl.scale.map((n) => n + transpose);
      // Compose a structured 8-bar melody (A - A' - B - Resolve) so it actually sounds catchy!
      const lead = new Array(64).fill(0);
      const lyrics = new Array(64).fill(null);
      const makeMotif = (bars) => {
        const arr = new Array(bars * 8).fill(0);
        let idx = 2 + Math.floor(Math.random() * 3);
        for (let i = 0; i < arr.length; i++) {
          const onBeat = i % 2 === 0;
          const density = onBeat ? 0.84 : 0.44;
          if (Math.random() < density) {
            const step = [-2, -1, -1, 0, 1, 1, 2][Math.floor(Math.random() * 7)];
            idx = Math.max(0, Math.min(scale.length - 1, idx + step));
            arr[i] = scale[idx];
          }
        }
        arr[0] = scale[2];
        return arr;
      };
      const motifA = makeMotif(2);
      const motifB = makeMotif(2);
      for (let i = 0; i < 16; i++) {
        lead[i] = motifA[i];
        lead[16 + i] = (i >= 12 && motifA[i]) ? scale[Math.min(scale.length - 1, 4 + (i % 3))] : motifA[i];
        lead[32 + i] = motifB[i];
        lead[48 + i] = i < 12 ? motifA[i] : (i === 12 ? scale[5] : (i === 14 ? scale[0] + 12 : 0));
      }
      const phrases = [
        [{ v:"i",txt:"ミ" },{ v:"u",txt:"ク" },{ v:"o",txt:"ノ" },{ v:"e",txt:"セ" },{ v:"a",txt:"カ" },{ v:"i",txt:"イ" },{ v:"a",txt:"ラ" },{ v:"a",txt:"〜" }],
        [{ v:"i",txt:"ヒ" },{ v:"a",txt:"カ" },{ v:"i",txt:"リ" },{ v:"o",txt:"ソ" },{ v:"a",txt:"ラ" },{ v:"e",txt:"ヘ" },{ v:"u",txt:"ユ" },{ v:"e",txt:"メ" }],
        [{ v:"a",txt:"ラ" },{ v:"a",txt:"ラ" },{ v:"i",txt:"キ" },{ v:"i",txt:"ミ" },{ v:"o",txt:"ト" },{ v:"u",txt:"ウ" },{ v:"a",txt:"タ" },{ v:"o",txt:"オ" }],
      ];
      const ph = phrases[Math.floor(Math.random() * phrases.length)];
      let sylPtr = 0;
      for (let i = 0; i < 64; i++) {
        if (lead[i]) { lyrics[i] = ph[sylPtr % ph.length]; sylPtr += 1; }
      }
      return {
        id: `gen_${genSongSeq}`,
        name: `🎲 ${tpl.tag} #${genSongSeq} (${bpm} BPM)`,
        removable: true,
        bpm,
        speed: Math.round(250 + (bpm - 110) * 2.6),
        duration: 42,
        leadType: tpl.leadType,
        shimmer: tpl.shimmer,
        lead,
        lyrics,
        chords,
        bass,
        drumStyle: tpl.drum,
      };
    }

    stage.innerHTML = `
      <div class="sa-hud">
        <div class="sa-hud-stats">
          <div class="sa-stat"><span>SCORE</span><strong id="saRhScore">0</strong></div>
          <div class="sa-stat"><span>COMBO</span><strong id="saRhCombo" style="color:#f472b6">0</strong></div>
          <div class="sa-stat"><span>ACC</span><strong id="saRhAcc" style="color:#38bdf8">100.0%</strong></div>
          <div class="sa-stat"><span>FEVER</span><strong id="saRhFever" style="color:#fbbf24">0%</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saRhBest" style="color:#4ade80">${best}</strong></div>
        </div>
        <div class="row-inline" style="gap:6px;flex-wrap:wrap">
          <select id="saRhDiff" class="input input-sm" title="谱面难度（切换立即按节拍重新生谱）">
            <option value="easy" ${difficulty === "easy" ? "selected" : ""}>🌱 简单</option>
            <option value="normal" ${difficulty === "normal" ? "selected" : ""}>⚡ 标准</option>
            <option value="hard" ${difficulty === "hard" ? "selected" : ""}>🔥 困难</option>
          </select>
          <select id="saRhHiSpeed" class="input input-sm" title="音符下落流速倍率（独立调节下落速度，不影响节拍密度）">
            <option value="0.8" ${Math.abs(scrollMul - 0.8) < 0.05 ? "selected" : ""}>流速 0.8x</option>
            <option value="1" ${Math.abs(scrollMul - 1.0) < 0.05 ? "selected" : ""}>流速 1.0x</option>
            <option value="1.25" ${Math.abs(scrollMul - 1.25) < 0.05 ? "selected" : ""}>流速 1.25x</option>
            <option value="1.5" ${Math.abs(scrollMul - 1.5) < 0.05 ? "selected" : ""}>流速 1.5x</option>
            <option value="1.8" ${Math.abs(scrollMul - 1.8) < 0.05 ? "selected" : ""}>流速 1.8x</option>
            <option value="2.2" ${Math.abs(scrollMul - 2.2) < 0.05 ? "selected" : ""}>流速 2.2x</option>
          </select>
          <div class="sa-rh-audio-box" style="gap:4px;padding:3px 7px" title="音频延迟校准：若下方误差条总是偏晚 SLOW，点 +；若总是偏早 FAST，点 −；点中间归零">
            <span style="font-size:11px;color:#94a3b8">⏱</span>
            <button type="button" class="sa-rh-mute" id="saRhOffDec" style="font-size:12px;padding:0 4px" title="提前 5ms">−</button>
            <button type="button" class="sa-rh-mute" id="saRhOffVal" style="font-size:11px;min-width:44px;color:#e2e8f0;font-weight:700" title="点击归零">${audioOffsetMs >= 0 ? "+" : ""}${audioOffsetMs}ms</button>
            <button type="button" class="sa-rh-mute" id="saRhOffInc" style="font-size:12px;padding:0 4px" title="延后 5ms">+</button>
          </div>
          <div class="sa-rh-audio-box" title="背景音乐音量">
            <span class="sa-rh-eq" id="saRhEq"><span></span><span></span><span></span></span>
            <button type="button" class="sa-rh-mute" id="saRhMute" title="静音 / 取消静音">🔊</button>
            <input type="range" class="sa-rh-vol" id="saRhVol" min="0" max="100" value="${Math.round(volume * 100)}" />
          </div>
          <button type="button" class="sa-btn primary" id="saRhStart">▶ 开始演奏</button>
          <button type="button" class="sa-btn" id="saRhStop" style="display:none">⏹ 停止</button>
        </div>
      </div>

      <!-- Compact Row 2: Active Track Pill + Collapsible Drawers Trigger -->
      <div class="sa-rh-deckbar">
        <div class="sa-rh-deck-now" id="saRhDeckNow">
          <span class="sa-rh-deck-title">🎵 ${_esc(TRACKS[0].name)}</span>
          <span class="sa-rh-deck-meta">内置合成器</span>
        </div>
        <div class="sa-rh-deck-actions">
          <button type="button" class="sa-rh-toggle-btn" id="saRhSaveCurrentBtn" style="display:none;border-color:rgba(74,222,128,0.5);color:#86efac" title="将当前曲谱永久保存到「我的生成曲库」">💾 存曲库</button>
          <button type="button" class="sa-rh-toggle-btn" id="saRhToggleLib" title="展开/收起我的生成曲库、搜歌与 AI 精准扒谱、MIDI 曲库">📚 选歌 / 曲库 (<span id="saRhLibCount">0</span>)</button>
          <button type="button" class="sa-rh-toggle-btn" id="saRhToggleVocal" title="展开/收起初音声线、P主调教与纯器乐主奏设置">🎛 声线 & 调音</button>
        </div>
      </div>
      <input type="file" id="saRhLocalFile" accept="audio/*,.mp3,.wav,.ogg,.m4a,.flac,.mid,.midi" style="display:none" />

      <!-- Collapsible Drawer A: Voicebank / P-Producer / Pure Instrumental Lead -->
      <div class="sa-rh-drawer" id="saRhVocalDrawer" style="display:none">
        <div class="sa-rh-vocal-bar">
          <div class="sa-rh-drawer-head">
            <div class="row-inline" style="gap:8px;flex-wrap:wrap">
              <div class="sa-mode-switch" id="saRhSynthStyleSwitch">
                <button type="button" class="${synthStyle === "rhythm" ? "active" : ""}" data-vstyle="rhythm" id="saRhStyleBtnRhythm">🎹 纯器乐演奏</button>
                <button type="button" class="${synthStyle === "vocal" ? "active" : ""}" data-vstyle="vocal" id="saRhStyleBtnVocal">🎤 纯初音原词演唱</button>
              </div>
              <div id="saRhVoiceControls" class="row-inline" style="gap:6px;flex-wrap:wrap;${synthStyle === "vocal" ? "" : "display:none"}">
                <select id="saRhVoice" class="input input-sm" title="选择虚拟歌姬声线（默认初音 Classic，含初音多版本声线与开源 UTAU 风格）">
                  ${Object.entries(VOCAL_PROFILES).map(([k, v]) => `<option value="${k}" ${voiceId === k ? "selected" : ""}>${v.name}</option>`).join("")}
                </select>
                <select id="saRhProducer" class="input input-sm" title="选择传奇 P 主调教与编曲风格">
                  ${Object.entries(PRODUCER_PROFILES).map(([k, v]) => `<option value="${k}" ${producerId === k ? "selected" : ""}>${v.name}</option>`).join("")}
                </select>
                <button type="button" class="sa-btn" id="saRhPreviewVoice" style="padding:4px 10px;font-size:12px" title="试听当前歌姬声线 + P 主调教效果">♪ 试听调教</button>
              </div>
              <div id="saRhInstControls" class="row-inline" style="gap:6px;flex-wrap:wrap">
                <span style="font-size:11.5px;color:#94a3b8">纯器乐/前奏主奏:</span>
                <select id="saRhLeadInst" class="input input-sm" title="纯音乐曲目或人声曲前奏/间奏使用的主奏乐器">
                  ${Object.entries(LEAD_INST_PROFILES).map(([k, v]) => `<option value="${k}" ${leadInstId === k ? "selected" : ""}>${v.name}</option>`).join("")}
                </select>
              </div>
            </div>
            <button type="button" class="sa-rh-ico-btn" id="saRhCloseVocal" title="收起抽屉">✕</button>
          </div>
          <span class="sa-rh-vocal-tip" id="saRhVocalTip">
            ✨ 有人声的曲目默认由初音按原版歌词与唱法演绎（前奏/间奏自动切纯器乐）；纯音乐曲目自动用主奏乐器演奏，不强加人声。
          </span>
        </div>
      </div>

      <!-- Collapsible Drawer B: Unified Song Library / AI Transcription / MIDI / Built-in -->
      <div class="sa-rh-drawer" id="saRhLibraryDrawer" style="display:none">
        <div class="sa-rh-drawer-head">
          <div class="sa-mode-switch" id="saRhLibTabs">
            <button type="button" class="active" data-ltab="library">🗂 我的生成曲库 (<span id="saRhLibTabCount">0</span>)</button>
            <button type="button" data-ltab="search">🔍 搜歌 / AI精准扒谱</button>
            <button type="button" data-ltab="midi">🎼 免费完整MIDI库</button>
            <button type="button" data-ltab="builtin">🎹 内置 & 创作</button>
            <button type="button" data-ltab="local">📂 本地音频/MIDI</button>
          </div>
          <button type="button" class="sa-rh-ico-btn" id="saRhCloseLib" title="收起曲库抽屉">✕ 收起</button>
        </div>

        <!-- Tab 1: Persisted My Generated Music Library -->
        <div id="saRhPanelLibrary" class="sa-rh-search-box">
          <div class="sa-rh-lib-toolbar">
            <input type="text" id="saRhLibSearch" class="input input-sm" style="flex:1;min-width:170px" placeholder="筛选我的曲库（歌名 / 歌手 / 调性）..." />
            <button type="button" class="sa-rh-ico-btn" id="saRhLibFavOnly" title="仅显示收藏曲目">☆ 仅看收藏</button>
            <button type="button" class="sa-rh-ico-btn" id="saRhLibRefresh" title="刷新曲库列表">↻ 刷新</button>
            <button type="button" class="sa-btn" id="saRhLibGoAi" style="padding:4px 10px;font-size:12px;border-color:rgba(57,197,187,0.55);color:#5eead4">+ ✨ AI 精准扒一首</button>
          </div>
          <div class="sa-rh-lib-list" id="saRhLibList">
            <div class="sa-rh-empty">正在加载我的生成曲库...</div>
          </div>
        </div>

        <!-- Tab 2: Online Search + Grounded Accurate AI Transcription -->
        <div id="saRhPanelSearch" class="sa-rh-search-box" style="display:none">
          <div class="sa-rh-search-row">
            <input type="text" id="saRhSongQuery" class="input input-sm" style="flex:1;min-width:170px" placeholder="输入歌名（如：晴天、七里香、灰色と青、卡农 Canon in D）..." />
            <select id="saRhArrangeMode" class="input input-sm" title="AI 扒谱演绎模式（默认自动判断：纯音乐不加人声，人声曲初音原词翻唱）">
              <option value="auto" selected>🎯 自动识别(推荐)</option>
              <option value="vocal">🎤 强制初音原词</option>
              <option value="instrumental">🎹 强制纯器乐</option>
            </select>
            <button type="button" class="sa-btn" id="saRhSearchBtn">🔍 搜试听</button>
            <button type="button" class="sa-btn primary" id="saRhAiArrangeBtn" title="走后台任务（右下角浮窗显示进度+支持撤销），联网核对原曲调性/和弦/主旋律/原版歌词并自动存入「我的生成曲库」！">✨ AI 精准扒谱完整版</button>
          </div>
          <div class="sa-rh-chips">
            ${QUICK_SONG_QUERIES.map((q) => `<button type="button" class="sa-rh-chip" data-sq="${_esc(q)}">${_esc(q)}</button>`).join("")}
          </div>
          <div id="saRhSearchStatus" style="font-size:12px;color:#94a3b8">「✨ AI 精准扒谱完整版」将在后台任务浮窗执行，自动联网核对原曲真实调性/和弦/旋律/歌词，纯音乐自动切主奏乐器，完成后自动收入「🗂 我的生成曲库」！</div>
          <div class="sa-rh-results" id="saRhResults"></div>
        </div>

        <!-- Tab 3: Free Full-Length MIDI Library -->
        <div id="saRhPanelMidi" class="sa-rh-search-box" style="display:none">
          <div class="sa-rh-search-row">
            <input type="text" id="saRhMidiQuery" class="input input-sm" style="flex:1;min-width:190px" placeholder="搜免费完整版 MIDI 曲谱（VGMusic 游戏 OST + FreeMidi 流行/摇滚，如 Zelda / Final Fantasy / Persona）..." />
            <button type="button" class="sa-btn primary" id="saRhMidiSearchBtn">🎼 搜完整曲谱</button>
          </div>
          <div class="sa-rh-chips">
            ${QUICK_MIDI_QUERIES.map((q) => `<button type="button" class="sa-rh-chip sa-rh-midi-chip" data-mq="${_esc(q)}">${_esc(q)}</button>`).join("")}
          </div>
          <div id="saRhMidiStatus" style="font-size:12px;color:#94a3b8">免费公开全曲 MIDI 曲谱库（完整 2~5 分钟多音轨，加载后可点「💾 存曲库」永久收藏；游戏 BGM 自动识别为纯器乐模式，也可随时切初音）。</div>
          <div class="sa-rh-results" id="saRhMidiResults"></div>
        </div>

        <!-- Tab 4: Built-in & Random Anime Composer -->
        <div id="saRhPanelBuiltin" class="sa-rh-search-box" style="display:none">
          <div class="sa-rh-lib-toolbar" style="justify-content:space-between">
            <span style="font-size:12px;color:#94a3b8">内置原创节拍曲 & 随机动漫旋律生成器（支持切换初音演唱或纯器乐，也可存入「我的生成曲库」）</span>
            <button type="button" class="sa-btn primary" id="saRhGenTrack">🎲 随机创作新曲</button>
          </div>
          <div class="sa-rh-results" id="saRhBuiltinList"></div>
        </div>
      </div>

      <div class="sa-canvas-wrap">
        <canvas class="sa-canvas" id="saRhythmCanvas" width="${W}" height="${H}"></canvas>
        <div class="sa-rhythm-keys">
          ${LANE_KEYS.map((k, i) => `<button type="button" class="sa-rhythm-key" data-lane="${i}" style="border-color:${LANE_COLS[i]}">${k.toUpperCase()}</button>`).join("")}
        </div>
      </div>
    `;

    const canvas = document.getElementById("saRhythmCanvas");
    const ctx = canvas.getContext("2d");

    async function ensureRhythmAudio() {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      if (!_saAudioCtx) _saAudioCtx = new AC();
      if (_saAudioCtx.state === "suspended") {
        try { await _saAudioCtx.resume(); } catch { }
      }
      if (!masterGain || masterGain.context !== _saAudioCtx) {
        const comp = _saAudioCtx.createDynamicsCompressor();
        comp.threshold.value = -14;
        comp.knee.value = 18;
        comp.ratio.value = 4;
        masterGain = _saAudioCtx.createGain();
        bgmGain = _saAudioCtx.createGain();
        sfxGain = _saAudioCtx.createGain();
        analyser = _saAudioCtx.createAnalyser();
        analyser.fftSize = 64;
        analyser.smoothingTimeConstant = 0.78;
        freqData = new Uint8Array(analyser.frequencyBinCount);
        bgmGain.gain.value = 0.85;
        sfxGain.gain.value = 0.95;
        bgmGain.connect(analyser);
        analyser.connect(comp);
        sfxGain.connect(comp);
        comp.connect(masterGain);
        masterGain.connect(_saAudioCtx.destination);

        // Vocal hall sheen bus (dry + gentle stereo-like slapback echo into bgmGain)
        vocalBus = _saAudioCtx.createGain();
        vocalBus.gain.value = 1.0;
        const vDelay = _saAudioCtx.createDelay(0.4);
        vDelay.delayTime.value = 0.145;
        const vFb = _saAudioCtx.createGain();
        vFb.gain.value = 0.24;
        const vLp = _saAudioCtx.createBiquadFilter();
        vLp.type = "lowpass";
        vLp.frequency.value = 3400;
        const vWet = _saAudioCtx.createGain();
        vWet.gain.value = 0.30;
        vocalBus.connect(bgmGain);
        vocalBus.connect(vDelay);
        vDelay.connect(vLp);
        vLp.connect(vWet);
        vWet.connect(bgmGain);
        vLp.connect(vFb);
        vFb.connect(vDelay);

        // Pre-build 0.25s filtered white noise buffer for snare & hi-hat percussion
        const sr = _saAudioCtx.sampleRate;
        noiseBuf = _saAudioCtx.createBuffer(1, Math.floor(sr * 0.25), sr);
        const ch = noiseBuf.getChannelData(0);
        for (let i = 0; i < ch.length; i++) ch[i] = Math.random() * 2 - 1;
      }
      applyVolume();
      return _saAudioCtx;
    }

    /* ---------- Real-Time Audio DSP Onset, BPM & 4-Lane Beatmap Generator ---------- */
    function analyzeAudioAndBuildChart(audioBuffer, diffKey) {
      const preset = DIFF_PRESETS[diffKey] || DIFF_PRESETS.normal;
      const sr = audioBuffer.sampleRate;
      const len = audioBuffer.length;
      const dur = audioBuffer.duration;
      // Mix down to mono Float32Array
      const mono = new Float32Array(len);
      const nCh = audioBuffer.numberOfChannels;
      for (let c = 0; c < nCh; c++) {
        const ch = audioBuffer.getChannelData(c);
        const inv = 1 / nCh;
        for (let i = 0; i < len; i++) mono[i] += ch[i] * inv;
      }

      // 3-band 1st-order crossover energy per hop (Low <220Hz Kick/Bass, Mid 220-2600Hz Melody/Vocal, High >2600Hz Snare/Hat)
      const hop = Math.max(256, Math.round(sr / 86)); // ~11.6ms per frame
      const numFrames = Math.floor(len / hop);
      if (numFrames < 16) return { notes: [], bpm: 120, speed: preset.speed };

      const aLow = Math.exp(-2 * Math.PI * 220 / sr);
      const aHigh = Math.exp(-2 * Math.PI * 2600 / sr);
      let lp1 = 0, lp2 = 0;
      const eLow = new Float32Array(numFrames);
      const eMid = new Float32Array(numFrames);
      const eHigh = new Float32Array(numFrames);

      for (let f = 0; f < numFrames; f++) {
        const base = f * hop;
        let sL = 0, sM = 0, sH = 0;
        for (let j = 0; j < hop; j++) {
          const x = mono[base + j];
          lp1 = aLow * lp1 + (1 - aLow) * x;
          lp2 = aHigh * lp2 + (1 - aHigh) * x;
          const lo = lp1;
          const mi = lp2 - lp1;
          const hi = x - lp2;
          sL += lo * lo;
          sM += mi * mi;
          sH += hi * hi;
        }
        eLow[f] = Math.sqrt(sL / hop);
        eMid[f] = Math.sqrt(sM / hop);
        eHigh[f] = Math.sqrt(sH / hop);
      }

      // Half-wave rectified spectral flux onset envelope
      const flux = new Float32Array(numFrames);
      const fluxL = new Float32Array(numFrames);
      const fluxM = new Float32Array(numFrames);
      const fluxH = new Float32Array(numFrames);
      for (let f = 1; f < numFrames; f++) {
        const dL = Math.max(0, eLow[f] - eLow[f - 1]);
        const dM = Math.max(0, eMid[f] - eMid[f - 1]);
        const dH = Math.max(0, eHigh[f] - eHigh[f - 1]);
        fluxL[f] = dL; fluxM[f] = dM; fluxH[f] = dH;
        flux[f] = dL * 1.35 + dM * 1.0 + dH * 0.9;
      }

      // Estimate BPM via onset autocorrelation over [78, 178] BPM
      const fps = sr / hop;
      const minLag = Math.max(8, Math.round(fps * 60 / 178));
      const maxLag = Math.min(Math.floor(numFrames / 3), Math.round(fps * 60 / 78));
      let bestLag = Math.round(fps * 60 / 128);
      let bestCorr = -1;
      const scanEnd = Math.min(numFrames, Math.round(fps * 45)); // analyze up to 45s for fast BPM estimate
      for (let lag = minLag; lag <= maxLag; lag++) {
        let sum = 0;
        for (let f = 0; f < scanEnd - lag; f++) sum += flux[f] * flux[f + lag];
        // Slight musical prior favoring 105-155 BPM to avoid octave-halving
        const candBpm = (60 * fps) / lag;
        const prior = (candBpm >= 102 && candBpm <= 162) ? 1.12 : 1.0;
        const val = sum * prior;
        if (val > bestCorr) { bestCorr = val; bestLag = lag; }
      }
      const bpm = Math.round(Math.max(78, Math.min(180, (60 * fps) / bestLag)));
      const beatSec = 60 / bpm;
      const eighthSec = beatSec / 2;
      const sixteenthSec = beatSec / 4;

      // Estimate true Beat-Phase Offset (phi in [0, beatSec)) by aligning low-end kick + flux to beat grid!
      let phaseOffset = 0;
      let bestPhaseScore = -1;
      const phaseSteps = 48;
      const phaseScanFrames = Math.min(numFrames - 2, Math.round(fps * 40));
      for (let p = 0; p < phaseSteps; p++) {
        const phi = (p / phaseSteps) * beatSec;
        let sc = 0;
        for (let b = 0; ; b++) {
          const tB = phi + b * beatSec;
          const fi = Math.round(tB * fps);
          if (fi >= phaseScanFrames) break;
          // Sum narrow +/-1 frame window around candidate beat (heavily weighting kick/low-band!)
          const e0 = Math.max(
            flux[Math.max(0, fi - 1)] + fluxL[Math.max(0, fi - 1)] * 1.4,
            flux[fi] + fluxL[fi] * 1.4,
            flux[Math.min(numFrames - 1, fi + 1)] + fluxL[Math.min(numFrames - 1, fi + 1)] * 1.4
          );
          sc += e0 * (b % 4 === 0 ? 1.25 : 1.0);
        }
        if (sc > bestPhaseScore) { bestPhaseScore = sc; phaseOffset = phi; }
      }

      // Adaptive local mean + std peak picking
      const win = Math.max(12, Math.round(fps * 0.34));
      const rawPeaks = [];
      let globalMean = 0;
      for (let f = 0; f < numFrames; f++) globalMean += flux[f];
      globalMean /= numFrames;
      const minAbs = globalMean * 0.42;

      for (let f = 2; f < numFrames - 2; f++) {
        const cur = flux[f];
        if (cur < minAbs) continue;
        if (cur < flux[f - 1] || cur <= flux[f + 1]) continue;
        const s0 = Math.max(0, f - win);
        const s1 = Math.min(numFrames, f + win + 1);
        const cnt = s1 - s0;
        let sum = 0, sum2 = 0;
        for (let k = s0; k < s1; k++) { const v = flux[k]; sum += v; sum2 += v * v; }
        const mean = sum / cnt;
        const std = Math.sqrt(Math.max(0, sum2 / cnt - mean * mean));
        const thresh = mean + std * (preset.threshMul * 0.88);
        if (cur >= thresh) {
          const t = f / fps;
          if (t < 0.25 || t > dur - 0.50) continue;
          const strength = (cur - mean) / Math.max(1e-5, std);
          rawPeaks.push({ t, strength, lo: fluxL[f], mi: fluxM[f], hi: fluxH[f] });
        }
      }

      // Phase-Locked Beat-Grid Bucketing: assign each peak to its nearest musical subdivision
      // Easy: 1/8 grid (strongly favors 1/4 beats); Normal: 1/16 grid (favors 1/4 & 1/8); Hard: full 1/16 grid
      const gridStep = diffKey === "easy" ? eighthSec : sixteenthSec;
      const slotMap = new Map();
      for (const pk of rawPeaks) {
        const slot = Math.round((pk.t - phaseOffset) / gridStep);
        const gridT = phaseOffset + slot * gridStep;
        const dist = Math.abs(gridT - pk.t);
        // Only accept hits genuinely aligned with the song's rhythmic grid!
        if (dist > Math.min(0.055, gridStep * 0.46)) continue;
        const modSub = diffKey === "easy" ? ((slot % 8) + 8) % 8 : ((slot % 16) + 16) % 16;
        const isDownbeat = modSub === 0 || (diffKey === "easy" ? modSub === 4 : modSub === 8);
        const isQuarter = diffKey === "easy" ? (modSub % 2 === 0) : (modSub % 4 === 0);
        const isEighth = diffKey === "easy" ? true : (modSub % 2 === 0);
        // Weight on-beat peaks higher so real kicks/snares ALWAYS win over weak grace transients
        const beatBonus = isDownbeat ? 1.45 : (isQuarter ? 1.25 : (isEighth ? 1.0 : 0.72));
        const effStrength = pk.strength * beatBonus;
        // On Normal/Easy, filter weak 16th-note offbeats unless clearly accented
        if (diffKey === "easy" && !isQuarter && pk.strength < preset.threshMul * 1.45) continue;
        if (diffKey === "normal" && !isEighth && pk.strength < preset.threshMul * 1.55) continue;
        const prev = slotMap.get(slot);
        if (!prev || effStrength > prev.effStrength) {
          // Softly blend toward exact phase grid so notes land dead-on the perceived beat
          const snappedT = dist <= 0.032 ? gridT : (pk.t * 0.35 + gridT * 0.65);
          slotMap.set(slot, { ...pk, t: snappedT, effStrength, isDownbeat, isQuarter });
        }
      }

      const ordered = Array.from(slotMap.values()).sort((a, b) => a.t - b.t);
      // Beat-priority gap filtering: if a strong quarter/downbeat arrives within minGap of a weaker note, replace the weaker one!
      const kept = [];
      for (const pk of ordered) {
        if (!kept.length) { kept.push(pk); continue; }
        const prev = kept[kept.length - 1];
        if (pk.t - prev.t < preset.minGap) {
          if (pk.effStrength > prev.effStrength * 1.12) kept[kept.length - 1] = pk;
          continue;
        }
        kept.push(pk);
      }

      const out = [];
      let prevLane = 1;
      let laneLastT = [-9, -9, -9, -9];
      let dir = 1;

      for (const pk of kept) {
        const t = pk.t;
        const totalB = pk.lo + pk.mi + pk.hi + 1e-6;
        const rLo = pk.lo / totalB;
        const rHi = pk.hi / totalB;
        let lane = prevLane;
        if (rLo > 0.48) {
          lane = prevLane === 0 ? 1 : 0;
        } else if (rHi > 0.45) {
          lane = prevLane === 3 ? 2 : 3;
        } else {
          let nextL = prevLane + dir;
          if (nextL > 3) { dir = -1; nextL = 2; }
          else if (nextL < 0) { dir = 1; nextL = 1; }
          lane = nextL;
        }
        if (t - laneLastT[lane] < preset.laneGap) {
          let alt = (lane + 1) % LANES;
          for (let tries = 0; tries < 4; tries++) {
            const cand = (lane + tries + 1) % LANES;
            if (t - laneLastT[cand] >= preset.laneGap) { alt = cand; break; }
          }
          lane = alt;
        }

        out.push({ lane, time: t, judged: false });
        laneLastT[lane] = t;
        prevLane = lane;

        // Add satisfying 2-note chord hit strictly on strong on-beat chorus/drop peaks
        if (pk.isQuarter && pk.strength >= preset.chordMul && dur > 8) {
          const pairLane = (lane + 2) % LANES;
          if (t - laneLastT[pairLane] >= preset.laneGap) {
            out.push({ lane: pairLane, time: t, judged: false });
            laneLastT[pairLane] = t;
          }
        }
      }

      // Safety fallback if a super-ambient track yielded too few notes: fill phase-locked steady beat pulse
      if (out.length < Math.max(8, Math.floor(dur * 0.6))) {
        let t = phaseOffset + beatSec, l = 0;
        while (t < dur - 0.6) {
          out.push({ lane: l % LANES, time: t, judged: false });
          l = (l + 1) % LANES;
          t += beatSec;
        }
        out.sort((a, b) => a.time - b.time);
      }

      return { notes: out, bpm, speed: preset.speed, phaseOffset };
    }

    function ensureCustomPureScorePrepared() {
      if (!customSong) return null;
      if (customSong.pureScore) return customSong.pureScore;
      if (customSong.buffer && GCV.transcribeAudioToPureScore) {
        customSong.pureScore = GCV.transcribeAudioToPureScore(
          customSong.buffer,
          customSong.bpm || 120,
          customSong.title || "",
          customSong.artist || ""
        );
        return customSong.pureScore;
      }
      return null;
    }

    function setDrawer(which) {
      openDrawer = openDrawer === which ? "" : which;
      const libD = document.getElementById("saRhLibraryDrawer");
      const vocD = document.getElementById("saRhVocalDrawer");
      const libB = document.getElementById("saRhToggleLib");
      const vocB = document.getElementById("saRhToggleVocal");
      if (libD) libD.style.display = openDrawer === "library" ? "flex" : "none";
      if (vocD) vocD.style.display = openDrawer === "vocal" ? "flex" : "none";
      if (libB) libB.classList.toggle("open", openDrawer === "library");
      if (vocB) vocB.classList.toggle("open", openDrawer === "vocal");
      if (openDrawer === "library") {
        if (activeLibTab === "library") refreshMusicLibrary();
        else if (activeLibTab === "builtin") renderBuiltinList();
      }
    }

    function switchLibTab(tab) {
      if (tab === "local") {
        const lf = document.getElementById("saRhLocalFile");
        if (lf) { lf.value = ""; lf.click(); }
        return;
      }
      activeLibTab = tab || "library";
      const tabs = document.getElementById("saRhLibTabs");
      if (tabs) tabs.querySelectorAll("button[data-ltab]").forEach((b) => b.classList.toggle("active", b.dataset.ltab === activeLibTab));
      const panels = {
        library: document.getElementById("saRhPanelLibrary"),
        search: document.getElementById("saRhPanelSearch"),
        midi: document.getElementById("saRhPanelMidi"),
        builtin: document.getElementById("saRhPanelBuiltin"),
      };
      for (const [k, el] of Object.entries(panels)) {
        if (el) el.style.display = k === activeLibTab ? "flex" : "none";
      }
      if (activeLibTab === "library") renderLibraryList();
      else if (activeLibTab === "builtin") renderBuiltinList();
      else if (activeLibTab === "search") {
        const qi = document.getElementById("saRhSongQuery");
        if (qi) setTimeout(() => qi.focus(), 20);
      } else if (activeLibTab === "midi") {
        const mi = document.getElementById("saRhMidiQuery");
        if (mi) setTimeout(() => mi.focus(), 20);
      }
    }

    function syncSynthStyleUi(nextStyle, persist = true) {
      synthStyle = nextStyle === "vocal" ? "vocal" : "rhythm";
      if (persist) {
        try { localStorage.setItem("gc_sa_rhythm_vstyle", synthStyle); } catch { }
      }
      const sw = document.getElementById("saRhSynthStyleSwitch");
      if (sw) sw.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.vstyle === synthStyle));
      const vc = document.getElementById("saRhVoiceControls");
      if (vc) vc.style.display = synthStyle === "vocal" ? "inline-flex" : "none";
      refreshVocalBarLabels();
    }

    function refreshVocalBarLabels() {
      const btnR = document.getElementById("saRhStyleBtnRhythm");
      const btnV = document.getElementById("saRhStyleBtnVocal");
      const tip = document.getElementById("saRhVocalTip");
      const pp = PRODUCER_PROFILES[producerId] || PRODUCER_PROFILES.mitchie_m;
      const instInfo = LEAD_INST_PROFILES[leadInstId] || LEAD_INST_PROFILES.piano;
      const hasRawAudio = Boolean(customSong && customSong.buffer && !customSong.isPureOnly && (sourceMode === "search" || sourceMode === "local"));
      if (btnR) {
        btnR.style.display = "";
        btnR.textContent = hasRawAudio ? "🎧 原唱原曲" : "🎹 纯器乐演奏";
      }
      if (btnV) btnV.textContent = "🎤 纯初音原词演唱";
      if (tip) {
        if (synthStyle === "vocal") {
          tip.textContent = `✨ 初音按原版歌词与唱法演绎（前奏/间奏自动用${instInfo.short}主奏）· ${pp.desc || ""}`;
        } else if (hasRawAudio) {
          tip.textContent = "当前为原唱原曲模式；切「🎤 纯初音原词演唱」可提取主旋律并由初音零原唱翻唱";
        } else {
          tip.textContent = `✨ 纯器乐模式：全程由「${instInfo.name}」演奏主旋律，零人声干扰（纯音乐/游戏 BGM 推荐）`;
        }
      }
    }

    function fmtDurSec(sec) {
      const s = Math.max(0, Math.round(Number(sec) || 0));
      const m = Math.floor(s / 60);
      const r = s % 60;
      return m > 0 ? `${m}:${String(r).padStart(2, "0")}` : `${r}s`;
    }

    function updateNowBar() {
      const bar = document.getElementById("saRhDeckNow");
      const saveBtn = document.getElementById("saRhSaveCurrentBtn");
      if (!bar) return;
      if (decodingMsg) {
        bar.innerHTML = `<span class="sa-rh-deck-title">⏳ ${_esc(decodingMsg)}</span><span class="sa-rh-deck-badge">处理中</span>`;
        if (saveBtn) saveBtn.style.display = "none";
        return;
      }
      const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
      const instInfo = LEAD_INST_PROFILES[leadInstId] || LEAD_INST_PROFILES.piano;

      if (sourceMode === "synth" || !customSong) {
        const tr = TRACKS[trackIdx] || TRACKS[0];
        const isVocal = synthStyle === "vocal";
        const badge = isVocal
          ? `<span class="sa-rh-deck-badge">🎤 ${_esc(vp.short)}</span>`
          : `<span class="sa-rh-deck-badge inst">🎹 纯器乐</span>`;
        bar.innerHTML = `
          <span class="sa-rh-deck-title" title="${_esc(tr.name)}">🎵 ${_esc(tr.name)}</span>
          ${badge}
          <span class="sa-rh-deck-meta">${tr.bpm} BPM · ${fmtDurSec(tr.duration)}</span>
        `;
        if (saveBtn) saveBtn.style.display = tr.removable ? "inline-flex" : "none";
      } else {
        const pScore = customSong.pureScore || null;
        const hasRawAudio = Boolean(customSong.buffer && !customSong.isPureOnly);
        let badge = "";
        if (synthStyle === "vocal") {
          badge = `<span class="sa-rh-deck-badge">🎤 ${_esc(vp.short)}原词</span>`;
        } else if (hasRawAudio) {
          badge = `<span class="sa-rh-deck-badge orig">🎧 原唱试听</span>`;
        } else {
          badge = `<span class="sa-rh-deck-badge inst">${_esc(instInfo.name)}</span>`;
        }
        const keyTxt = (pScore && pScore.key) ? ` · ${pScore.key}` : "";
        const metaTxt = `${customSong.bpm} BPM${keyTxt} · ${customSong.noteCount} 音符 · ${fmtDurSec(customSong.duration)}`;
        const aiQuick = (hasRawAudio && customSong.duration <= 35)
          ? `<button type="button" class="sa-rh-chip" id="saRhNowAiFull" style="padding:1px 8px;font-size:11px;border-color:rgba(57,197,187,0.55);color:#5eead4" title="提交后台 AI 精准扒谱完整版（右下角浮窗显示进度）">✨ AI 精准扒完整版</button>`
          : "";
        bar.innerHTML = `
          <span class="sa-rh-deck-title" title="${_esc(customSong.title)}${customSong.artist ? ` · ${_esc(customSong.artist)}` : ""}">
            🎵 ${_esc(customSong.title)}${customSong.artist ? ` · ${_esc(customSong.artist)}` : ""}
          </span>
          ${badge}
          <span class="sa-rh-deck-meta">${_esc(metaTxt)}</span>
          ${aiQuick}
        `;
        if (saveBtn) {
          const canSave = !activeLibraryTrackId && Boolean(customSong.pureScore || customSong.buffer);
          saveBtn.style.display = canSave ? "inline-flex" : "none";
        }
        const aif = document.getElementById("saRhNowAiFull");
        if (aif) aif.addEventListener("click", () => runAiFullArrange(customSong.title, customSong.artist || ""));
      }
    }

    function updateLibCountBadges() {
      const n = libraryItems.length;
      const c1 = document.getElementById("saRhLibCount");
      const c2 = document.getElementById("saRhLibTabCount");
      if (c1) c1.textContent = String(n);
      if (c2) c2.textContent = String(n);
    }

    function renderBuiltinList() {
      const box = document.getElementById("saRhBuiltinList");
      if (!box) return;
      box.innerHTML = TRACKS.map((t, i) => {
        const isAct = sourceMode === "synth" && trackIdx === i;
        return `
          <div class="sa-rh-song-card ${isAct ? "active" : ""}" data-bidx="${i}">
            <div class="sa-rh-song-cov" style="display:grid;place-items:center;font-size:18px;color:#38bdf8">${t.removable ? "🎲" : "🎹"}</div>
            <div class="sa-rh-song-meta">
              <div class="sa-rh-song-title">${_esc(t.name)}</div>
              <div class="sa-rh-song-sub">${t.bpm} BPM · ${fmtDurSec(t.duration)}${t.removable ? " · 随机创作" : " · 内置原创"}</div>
            </div>
            ${t.removable ? `<button type="button" class="sa-rh-ico-btn danger sa-rh-bdel" data-bdel="${i}" title="移除此临时曲目">🗑</button>` : ""}
          </div>
        `;
      }).join("");
      box.querySelectorAll(".sa-rh-bdel").forEach((btn) => {
        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const idx = Number(btn.dataset.bdel);
          if (idx >= 3 && idx < TRACKS.length) {
            if (sourceMode === "synth" && trackIdx === idx) stopTrack();
            TRACKS.splice(idx, 1);
            trackIdx = Math.max(0, Math.min(TRACKS.length - 1, trackIdx));
            renderBuiltinList();
            updateNowBar();
          }
        });
      });
      box.querySelectorAll(".sa-rh-song-card").forEach((card) => {
        card.addEventListener("click", () => {
          trackIdx = Number(card.dataset.bidx || 0);
          sourceMode = "synth";
          activeLibraryTrackId = null;
          prevVocalMidi = 0;
          setDrawer("");
          refreshVocalBarLabels();
          updateNowBar();
          startTrack();
        });
      });
    }

    function renderLibraryList() {
      const box = document.getElementById("saRhLibList");
      if (!box) return;
      const q = libFilter.trim().toLowerCase();
      const filtered = libraryItems.filter((it) => {
        if (libFavOnly && !it.is_favorite) return false;
        if (!q) return true;
        const hay = `${it.title || ""} ${it.artist || ""} ${it.musical_key || ""} ${it.kind || ""}`.toLowerCase();
        return hay.includes(q);
      });
      if (!filtered.length) {
        box.innerHTML = libraryItems.length
          ? `<div class="sa-rh-empty">没有匹配「${_esc(libFilter || "收藏")}」的曲目</div>`
          : `<div class="sa-rh-empty">
              <div>我的生成曲库还是空的 ✨</div>
              <div style="margin-top:8px">
                <button type="button" class="sa-btn primary" id="saRhEmptyGoAi" style="padding:5px 12px;font-size:12px">🔍 去 AI 精准扒谱第一首歌</button>
              </div>
            </div>`;
        const go = document.getElementById("saRhEmptyGoAi");
        if (go) go.addEventListener("click", () => switchLibTab("search"));
        return;
      }

      const KIND_LABEL = { ai_arrange: "✨ AI扒谱", midi: "🎼 MIDI", generated: "🎲 创作", audio_pure: "🎵 音频扒谱" };
      box.innerHTML = filtered.map((it) => {
        const isAct = activeLibraryTrackId === it.id && sourceMode === "library";
        const isEditing = editingLibId === it.id;
        const isRearranging = rearrangeLibId === it.id;
        const instLabel = (LEAD_INST_PROFILES[it.lead_instrument] && LEAD_INST_PROFILES[it.lead_instrument].short) || "钢琴";
        const modeTag = it.is_instrumental
          ? `<span class="sa-rh-lib-tag inst">🎹 纯器乐·${_esc(instLabel)}</span>`
          : `<span class="sa-rh-lib-tag vocal">🎤 初音原词</span>`;
        const kindTag = `<span class="sa-rh-lib-tag">${_esc(KIND_LABEL[it.kind] || it.kind)}</span>`;
        const subParts = [
          it.artist || "",
          `${it.bpm || 120} BPM`,
          it.musical_key || "",
          fmtDurSec(it.duration),
          it.best_score ? `最高 ${it.best_score}` : "",
          it.play_count ? `玩过 ${it.play_count} 次` : "",
        ].filter(Boolean);

        const titleHtml = isEditing
          ? `<div class="row-inline" style="gap:5px">
               <input type="text" class="input input-sm sa-rh-rename-inp" data-rid="${it.id}" value="${_esc(it.title)}" style="width:200px;padding:3px 7px;font-size:12px" />
               <button type="button" class="sa-rh-ico-btn play sa-rh-rename-save" data-rid="${it.id}">保存</button>
               <button type="button" class="sa-rh-ico-btn sa-rh-rename-cancel">取消</button>
             </div>`
          : `<div class="sa-rh-lib-title"><span>${_esc(it.title)}</span>${kindTag}${modeTag}</div>`;

        const rearrangeHtml = isRearranging
          ? `<div class="sa-rh-rearrange-bar">
               <span class="sa-rh-rearrange-lbl">✨ 重新扒曲（原地替换乐谱，保留收藏与战绩）：</span>
               <button type="button" class="sa-rh-ico-btn sa-rh-re-go" data-lid="${it.id}" data-mode="auto" title="AI 重新联网核对并自动判断人声/纯器乐">✨ 自动识别</button>
               <button type="button" class="sa-rh-ico-btn ${it.is_instrumental ? "re-rec" : ""} sa-rh-re-go" data-lid="${it.id}" data-mode="vocal" title="强制按初音原词人声重新扒曲">🎤 初音原词</button>
               <button type="button" class="sa-rh-ico-btn ${!it.is_instrumental ? "re-rec" : ""} sa-rh-re-go" data-lid="${it.id}" data-mode="instrumental" title="强制按纯器乐版重新扒曲">🎹 纯器乐</button>
               <button type="button" class="sa-rh-ico-btn sa-rh-re-cancel">取消</button>
             </div>`
          : "";

        return `
          <div class="sa-rh-lib-row ${isAct ? "active" : ""} ${isRearranging ? "rearranging" : ""}" data-lid="${it.id}">
            <div class="sa-rh-lib-top">
              <div class="sa-rh-lib-main">
                <button type="button" class="sa-rh-ico-btn ${it.is_favorite ? "fav" : ""} sa-rh-lib-fav" data-lid="${it.id}" title="${it.is_favorite ? "取消收藏" : "收藏此曲"}">${it.is_favorite ? "★" : "☆"}</button>
                <div class="sa-rh-lib-info">
                  ${titleHtml}
                  <div class="sa-rh-lib-sub">${_esc(subParts.join(" · "))}</div>
                </div>
              </div>
              <div class="sa-rh-lib-ops">
                <button type="button" class="sa-rh-ico-btn play sa-rh-lib-play" data-lid="${it.id}" title="加载并开始演奏">▶ 演奏</button>
                <button type="button" class="sa-rh-ico-btn ${isRearranging ? "active" : ""} sa-rh-lib-rearrange" data-lid="${it.id}" title="AI 重新精准扒曲（可指定初音原词 / 纯器乐并原地更新）">↻ 重扒</button>
                <button type="button" class="sa-rh-ico-btn sa-rh-lib-mode" data-lid="${it.id}" title="切换「🎤 初音原词 / 🎹 纯器乐」模式">${it.is_instrumental ? "🎹→🎤" : "🎤→🎹"}</button>
                <button type="button" class="sa-rh-ico-btn sa-rh-lib-edit" data-lid="${it.id}" title="重命名">✎</button>
                <button type="button" class="sa-rh-ico-btn danger sa-rh-lib-del" data-lid="${it.id}" title="从我的生成曲库删除">🗑</button>
              </div>
            </div>
            ${rearrangeHtml}
          </div>
        `;
      }).join("");

      box.querySelectorAll(".sa-rh-lib-play").forEach((b) => {
        b.addEventListener("click", () => loadLibraryTrack(Number(b.dataset.lid), true));
      });
      box.querySelectorAll(".sa-rh-lib-rearrange").forEach((b) => {
        b.addEventListener("click", () => {
          const id = Number(b.dataset.lid);
          rearrangeLibId = (rearrangeLibId === id) ? null : id;
          editingLibId = null;
          renderLibraryList();
        });
      });
      box.querySelectorAll(".sa-rh-re-cancel").forEach((b) => {
        b.addEventListener("click", () => { rearrangeLibId = null; renderLibraryList(); });
      });
      box.querySelectorAll(".sa-rh-re-go").forEach((b) => {
        b.addEventListener("click", () => {
          const id = Number(b.dataset.lid);
          const mode = b.dataset.mode || "auto";
          const cur = libraryItems.find((x) => x.id === id);
          rearrangeLibId = null;
          renderLibraryList();
          if (cur) {
            runAiFullArrange(cur.title, cur.artist || "", { forceMode: mode, replaceTrackId: cur.id });
          }
        });
      });
      box.querySelectorAll(".sa-rh-lib-fav").forEach((b) => {
        b.addEventListener("click", async () => {
          const id = Number(b.dataset.lid);
          const cur = libraryItems.find((x) => x.id === id);
          if (!cur) return;
          try {
            await api(`/api/arcade/music/library/${id}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ is_favorite: !cur.is_favorite }),
            });
            await refreshMusicLibrary();
          } catch (e) { if (typeof toast === "function") toast("更新收藏失败：" + e.message, true); }
        });
      });
      box.querySelectorAll(".sa-rh-lib-mode").forEach((b) => {
        b.addEventListener("click", async () => {
          const id = Number(b.dataset.lid);
          const cur = libraryItems.find((x) => x.id === id);
          if (!cur) return;
          const nextInst = !cur.is_instrumental;
          try {
            await api(`/api/arcade/music/library/${id}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ is_instrumental: nextInst }),
            });
            if (activeLibraryTrackId === id && customSong && customSong.pureScore) {
              customSong.pureScore.is_instrumental = nextInst;
              syncSynthStyleUi(nextInst ? "rhythm" : "vocal", false);
              updateNowBar();
              if (started && !finished) startTrack();
            }
            await refreshMusicLibrary();
            if (typeof toast === "function") toast(`《${cur.title}》已切换为${nextInst ? "🎹 纯器乐演奏" : "🎤 初音原词演唱"}`);
          } catch (e) { if (typeof toast === "function") toast("切换模式失败：" + e.message, true); }
        });
      });
      box.querySelectorAll(".sa-rh-lib-edit").forEach((b) => {
        b.addEventListener("click", () => {
          editingLibId = Number(b.dataset.lid);
          renderLibraryList();
          const inp = box.querySelector(`.sa-rh-rename-inp[data-rid="${editingLibId}"]`);
          if (inp) { inp.focus(); inp.select(); }
        });
      });
      box.querySelectorAll(".sa-rh-rename-cancel").forEach((b) => {
        b.addEventListener("click", () => { editingLibId = null; renderLibraryList(); });
      });
      const commitRename = async (id) => {
        const inp = box.querySelector(`.sa-rh-rename-inp[data-rid="${id}"]`);
        const nextTitle = (inp ? inp.value : "").trim();
        editingLibId = null;
        if (!nextTitle) { renderLibraryList(); return; }
        try {
          await api(`/api/arcade/music/library/${id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title: nextTitle }),
          });
          if (activeLibraryTrackId === id && customSong) {
            customSong.title = nextTitle;
            if (customSong.pureScore) customSong.pureScore.title = nextTitle;
            updateNowBar();
          }
          await refreshMusicLibrary();
        } catch (e) { if (typeof toast === "function") toast("重命名失败：" + e.message, true); }
      };
      box.querySelectorAll(".sa-rh-rename-save").forEach((b) => {
        b.addEventListener("click", () => commitRename(Number(b.dataset.rid)));
      });
      box.querySelectorAll(".sa-rh-rename-inp").forEach((inp) => {
        inp.addEventListener("keydown", (e) => {
          if (e.key === "Enter") { e.preventDefault(); commitRename(Number(inp.dataset.rid)); }
          else if (e.key === "Escape") { editingLibId = null; renderLibraryList(); }
        });
      });
      box.querySelectorAll(".sa-rh-lib-del").forEach((b) => {
        b.addEventListener("click", async () => {
          const id = Number(b.dataset.lid);
          const cur = libraryItems.find((x) => x.id === id);
          try {
            await api(`/api/arcade/music/library/${id}`, { method: "DELETE" });
            if (activeLibraryTrackId === id) {
              stopTrack();
              activeLibraryTrackId = null;
              customSong = null;
              sourceMode = "synth";
              updateNowBar();
            }
            await refreshMusicLibrary();
            if (typeof toast === "function") toast(`已删除曲目：${(cur && cur.title) || id}`);
          } catch (e) { if (typeof toast === "function") toast("删除失败：" + e.message, true); }
        });
      });
    }

    async function refreshMusicLibrary(autoSelectTrackId = null) {
      try {
        const res = await api("/api/arcade/music/library");
        libraryItems = (res && res.items) || [];
        updateLibCountBadges();
        renderLibraryList();
        if (autoSelectTrackId) {
          const found = libraryItems.find((x) => x.id === Number(autoSelectTrackId));
          if (found && (!started || finished)) {
            await loadLibraryTrack(found.id, false);
            if (typeof toast === "function") {
              const modeStr = found.is_instrumental ? "🎹 纯器乐版" : "🎤 初音原词版";
              toast(`🎵 《${found.title}》（${modeStr}）已自动装填，点击「▶ 开始演奏」即可开玩！`);
            }
          }
        }
      } catch {
        updateLibCountBadges();
      }
    }

    async function loadLibraryTrack(trackId, autoStart = true) {
      stopTrack();
      decodingMsg = "正在从「我的生成曲库」加载曲谱...";
      updateNowBar();
      try {
        const res = await api(`/api/arcade/music/library/${trackId}`);
        const tr = res && res.track;
        if (!tr || !tr.score) throw new Error("曲谱数据为空");
        const pScore = {
          ...(tr.score || {}),
          title: tr.title || (tr.score && tr.score.title) || "未命名曲目",
          artist: tr.artist || (tr.score && tr.score.artist) || "",
          bpm: Number(tr.bpm || (tr.score && tr.score.bpm) || 120),
          key: tr.musical_key || (tr.score && tr.score.key) || "",
          duration: Number(tr.duration || (tr.score && tr.score.duration) || 60),
          is_instrumental: Boolean(tr.is_instrumental),
          lead_instrument: tr.lead_instrument || (tr.score && tr.score.lead_instrument) || "piano",
          source_kind: tr.kind || "ai_arrange",
        };
        if (pScore.lead_instrument && LEAD_INST_PROFILES[pScore.lead_instrument]) {
          leadInstId = pScore.lead_instrument;
          const liSel = document.getElementById("saRhLeadInst");
          if (liSel) liSel.value = leadInstId;
        }
        const chart = GCV.buildChartFromScore(pScore, difficulty);
        customSong = {
          title: pScore.title,
          artist: pScore.artist,
          cover: "", coverImg: null, previewUrl: "",
          buffer: null,
          pureScore: pScore,
          isPureOnly: true,
          duration: pScore.duration,
          bpm: pScore.bpm,
          noteCount: chart.notes.length,
          libraryId: tr.id,
        };
        activeLibraryTrackId = tr.id;
        sourceMode = "library";
        decodingMsg = "";
        // Respect the track's own vocal vs pure-instrumental flag!
        syncSynthStyleUi(pScore.is_instrumental ? "rhythm" : "vocal", false);
        setDrawer("");
        updateNowBar();
        renderLibraryList();
        if (autoStart) startTrack();
      } catch (e) {
        decodingMsg = "";
        updateNowBar();
        if (typeof toast === "function") toast("加载曲库曲目失败：" + e.message, true);
      }
    }

    async function saveCurrentTrackToLibrary() {
      try {
        let payload = null;
        if (sourceMode === "synth" && TRACKS[trackIdx] && TRACKS[trackIdx].removable) {
          const tr = TRACKS[trackIdx];
          const stepSec = 60 / tr.bpm / 2;
          const vNotes = [];
          const cBars = [];
          for (let b = 0; b < 8; b++) {
            cBars.push({ time: b * 8 * stepSec, dur: 8 * stepSec, chord: tr.chords[b], bass: tr.bass[b], section: b < 4 ? "主歌" : "副歌" });
          }
          for (let i = 0; i < 64; i++) {
            const m = tr.lead[i];
            if (!m) continue;
            const syl = getStepSyllable(tr, i);
            vNotes.push({ time: Number((i * stepSec).toFixed(3)), dur: Number((stepSec * 0.94).toFixed(3)), midi: m, v: syl.v || "a", txt: syl.txt || "♪", section: i < 32 ? "主歌" : "副歌", art: "legato" });
          }
          const scoreObj = { title: tr.name, artist: "随机创作", bpm: tr.bpm, duration: tr.duration, bar_count: 8, is_instrumental: synthStyle !== "vocal", lead_instrument: leadInstId, vocal_notes: vNotes, chord_bars: cBars, source_kind: "generated" };
          payload = { title: tr.name, artist: "随机创作", kind: "generated", is_instrumental: synthStyle !== "vocal", lead_instrument: leadInstId, bpm: tr.bpm, musical_key: "", duration: tr.duration, producer_style: producerId, voice_id: voiceId, notes_count: vNotes.length, score: scoreObj };
        } else if (customSong) {
          const pScore = customSong.pureScore || ensureCustomPureScorePrepared();
          if (!pScore) {
            if (typeof toast === "function") toast("当前曲目无可保存的乐谱数据", true);
            return;
          }
          const isInst = Boolean(synthStyle !== "vocal");
          pScore.is_instrumental = isInst;
          pScore.lead_instrument = leadInstId;
          payload = {
            title: customSong.title || pScore.title || "未命名曲目",
            artist: customSong.artist || pScore.artist || "",
            kind: pScore.source_kind || (sourceMode === "midi" ? "midi" : "audio_pure"),
            is_instrumental: isInst,
            lead_instrument: leadInstId,
            bpm: Math.round(pScore.bpm || customSong.bpm || 120),
            musical_key: pScore.key || "",
            duration: Number(pScore.duration || customSong.duration || 60),
            producer_style: producerId,
            voice_id: voiceId,
            notes_count: (pScore.vocal_notes || []).length,
            score: pScore,
          };
        }
        if (!payload) return;
        const res = await api("/api/arcade/music/library", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (res && res.track) {
          activeLibraryTrackId = res.track.id;
          if (customSong) customSong.libraryId = res.track.id;
          await refreshMusicLibrary();
          updateNowBar();
          if (typeof toast === "function") toast(`💾 《${res.track.title}》已存入「我的生成曲库」！`);
        }
      } catch (e) {
        if (typeof toast === "function") toast("保存到曲库失败：" + e.message, true);
      }
    }

    function renderSearchResults() {
      const box = document.getElementById("saRhResults");
      if (!box) return;
      if (!searchResults.length) { box.innerHTML = ""; return; }
      box.innerHTML = searchResults.map((s, idx) => {
        const isAct = customSong && customSong.previewUrl && customSong.previewUrl === s.preview_url;
        return `
          <div class="sa-rh-song-card ${isAct ? "active" : ""}" data-sidx="${idx}" style="cursor:pointer">
            ${s.cover ? `<img class="sa-rh-song-cov" src="${_esc(s.cover)}" referrerpolicy="no-referrer" alt="" />` : `<div class="sa-rh-song-cov" style="display:grid;place-items:center">🎵</div>`}
            <div class="sa-rh-song-meta">
              <div class="sa-rh-song-title">${_esc(s.title)}</div>
              <div class="sa-rh-song-sub">${_esc(s.artist || "未知歌手")} · 30s 试听</div>
              <button type="button" class="sa-rh-chip sa-rh-card-ai" data-ai-idx="${idx}" style="margin-top:4px;padding:1px 7px;font-size:10.5px;border-color:rgba(57,197,187,0.5);color:#5eead4">✨ AI 精准扒完整版</button>
            </div>
          </div>
        `;
      }).join("");
      box.querySelectorAll(".sa-rh-card-ai").forEach((b) => {
        b.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const item = searchResults[Number(b.dataset.aiIdx)];
          if (item) runAiFullArrange(item.title, item.artist || "");
        });
      });
      box.querySelectorAll(".sa-rh-song-card").forEach((card) => {
        card.addEventListener("click", () => {
          const item = searchResults[Number(card.dataset.sidx)];
          if (item) loadAndPlayOnlineSong(item);
        });
      });
    }

    function renderMidiResults() {
      const box = document.getElementById("saRhMidiResults");
      if (!box) return;
      if (!midiResults.length) { box.innerHTML = ""; return; }
      box.innerHTML = midiResults.map((s, idx) => `
        <button type="button" class="sa-rh-song-card" data-midx="${idx}">
          <div class="sa-rh-song-cov" style="display:grid;place-items:center;font-size:18px;color:#39c5bb">🎼</div>
          <div class="sa-rh-song-meta">
            <div class="sa-rh-song-title">${_esc(s.title)}</div>
            <div class="sa-rh-song-sub">${_esc(s.artist || "")} · ${_esc(s.source || "完整 MIDI")}</div>
          </div>
        </button>
      `).join("");
      box.querySelectorAll(".sa-rh-song-card").forEach((btn) => {
        btn.addEventListener("click", () => {
          const item = midiResults[Number(btn.dataset.midx)];
          if (item) loadAndPlayMidiUrl(item);
        });
      });
    }

    async function runMidiSearch(qOverride) {
      const inp = document.getElementById("saRhMidiQuery");
      const st = document.getElementById("saRhMidiStatus");
      const q = (qOverride != null ? qOverride : (inp ? inp.value : "")).trim();
      if (!q) return;
      if (inp && qOverride != null) inp.value = q;
      if (midiSearching) return;
      midiSearching = true;
      if (st) st.textContent = `🎼 正在检索免费完整版 MIDI 曲谱「${q}」（首次加载游戏曲谱库需数秒）...`;
      try {
        const res = await api(`/api/arcade/music/midi-search?q=${encodeURIComponent(q)}&limit=18`);
        midiResults = (res && res.items) || [];
        if (st) {
          st.textContent = midiResults.length
            ? `找到 ${midiResults.length} 首完整版免费 MIDI 曲谱，点击即可加载演奏（点顶部「💾 存曲库」可永久收藏）！`
            : `免费 MIDI 库未收录「${q}」—— 可切到「🔍 搜歌 / AI精准扒谱」使用后台 AI 精准扒谱，或导入本地 .mid 文件。`;
        }
        renderMidiResults();
      } catch (e) {
        if (st) st.textContent = "检索曲谱失败：" + e.message;
      } finally {
        midiSearching = false;
      }
    }

    async function loadAndPlayMidiUrl(item) {
      stopTrack();
      decodingMsg = `正在下载完整版 MIDI《${item.title}》...`;
      updateNowBar();
      try {
        const resp = await fetch(`/api/arcade/music/midi-file?url=${encodeURIComponent(item.url)}`);
        if (!resp.ok) {
          let errTxt = `MIDI 下载失败 (${resp.status})`;
          try { const j = await resp.json(); if (j.detail) errTxt = j.detail; } catch { }
          throw new Error(errTxt);
        }
        const buf = await resp.arrayBuffer();
        const pScore = GCV.parseMidiToScore(buf, item.title, item.artist || "");
        const chart = GCV.buildChartFromScore(pScore, difficulty);
        customSong = {
          title: pScore.title,
          artist: pScore.artist || "完整 MIDI 曲谱",
          cover: "", coverImg: null, previewUrl: "",
          buffer: null,
          pureScore: pScore,
          isPureOnly: true,
          duration: pScore.duration,
          bpm: pScore.bpm,
          noteCount: chart.notes.length,
        };
        activeLibraryTrackId = null;
        sourceMode = "midi";
        decodingMsg = "";
        syncSynthStyleUi(pScore.is_instrumental ? "rhythm" : "vocal", false);
        setDrawer("");
        updateNowBar();
        startTrack();
      } catch (e) {
        decodingMsg = "";
        updateNowBar();
        if (typeof toast === "function") toast("加载 MIDI 失败：" + e.message, true);
      }
    }

    async function runAiFullArrange(titleOverride, artistOverride = "", opts = {}) {
      const inp = document.getElementById("saRhSongQuery");
      const modeSel = document.getElementById("saRhArrangeMode");
      const st = document.getElementById("saRhSearchStatus");
      const title = (titleOverride != null ? titleOverride : (inp ? inp.value : "")).trim();
      if (!title) {
        if (typeof toast === "function") toast("请先输入想扒谱的歌名（如：晴天、灰色と青、卡农 Canon in D）", true);
        return;
      }
      const fMode = opts.forceMode || (modeSel && modeSel.value) || arrangeMode || "auto";
      const replaceTrackId = opts.replaceTrackId ? Number(opts.replaceTrackId) : null;
      const cleanArtist = (artistOverride && artistOverride !== "AI 精准扒谱") ? artistOverride : "";
      try {
        const res = await api("/api/arcade/music/ai-arrange", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title,
            artist: cleanArtist,
            producer_style: producerId,
            voice_id: voiceId,
            force_mode: fMode,
            replace_track_id: replaceTrackId,
            async_mode: true,
          }),
        });
        if (res && res.task) {
          if (typeof window.attachSubmittedTask === "function") {
            window.attachSubmittedTask(res.task, true);
          }
          const actionTxt = replaceTrackId ? "重新扒曲" : "AI 精准扒谱";
          if (st) {
            st.textContent = `🚀 已提交后台任务《${res.task.title}》！可在右下角任务浮窗查看实时进度或随时撤销，完成后将自动更新到「🗂 我的生成曲库」。`;
          }
          if (!res.deduplicated && typeof toast === "function") {
            toast(`🚀 已在后台启动《${title}》${actionTxt}，右下角可看进度与撤销`);
          }
          return;
        }
      } catch (e) {
        if (st) st.textContent = "提交 AI 精准扒谱失败：" + e.message;
        if (typeof toast === "function") toast("AI 精准扒谱失败：" + e.message, true);
      }
    }

    async function runSongSearch(qOverride) {
      const inp = document.getElementById("saRhSongQuery");
      const st = document.getElementById("saRhSearchStatus");
      const q = (qOverride != null ? qOverride : (inp ? inp.value : "")).trim();
      if (!q) return;
      if (inp && qOverride != null) inp.value = q;
      if (searching) return;
      searching = true;
      if (st) st.textContent = `🔍 正在全网搜索「${q}」...`;
      try {
        const res = await api(`/api/arcade/music/search?q=${encodeURIComponent(q)}&limit=12`);
        searchResults = (res && res.items) || [];
        if (st) {
          st.textContent = searchResults.length
            ? `找到 ${searchResults.length} 首（点卡片试听 30s；点「✨ AI 精准扒完整版」提交后台精准扒谱并入库！）`
            : `未找到「${q}」的试听片段 —— 可直接点右侧「✨ AI 精准扒谱完整版」或切到「🎼 免费完整MIDI库」。`;
        }
        renderSearchResults();
      } catch (e) {
        if (st) st.textContent = "搜索失败：" + e.message;
      } finally {
        searching = false;
      }
    }

    async function loadAndPlayOnlineSong(item) {
      stopTrack();
      decodingMsg = `正在下载并分析《${item.title}》节拍生成谱面...`;
      updateNowBar();
      try {
        const ac = await ensureRhythmAudio();
        const resp = await fetch(`/api/arcade/music/audio?url=${encodeURIComponent(item.preview_url)}`);
        if (!resp.ok) throw new Error(`音频拉取失败 (${resp.status})`);
        const arrBuf = await resp.arrayBuffer();
        const audioBuf = await ac.decodeAudioData(arrBuf.slice(0));
        const chart = analyzeAudioAndBuildChart(audioBuf, difficulty);
        let coverImg = null;
        if (item.cover) {
          const im = new Image();
          im.crossOrigin = "anonymous";
          im.onload = () => { if (customSong && customSong.previewUrl === item.preview_url) customSong.coverImg = im; };
          im.src = item.cover;
          coverImg = im;
        }
        customSong = {
          title: item.title,
          artist: item.artist || "",
          cover: item.cover || "",
          coverImg,
          previewUrl: item.preview_url,
          buffer: audioBuf,
          pureScore: null,
          isPureOnly: false,
          duration: audioBuf.duration,
          bpm: chart.bpm,
          noteCount: chart.notes.length,
        };
        activeLibraryTrackId = null;
        sourceMode = "search";
        decodingMsg = "";
        setDrawer("");
        renderSearchResults();
        refreshVocalBarLabels();
        updateNowBar();
        startTrack();
      } catch (e) {
        decodingMsg = "";
        updateNowBar();
        if (typeof toast === "function") toast("加载歌曲失败：" + e.message, true);
      }
    }

    async function loadLocalAudioFile(file) {
      if (!file) return;
      stopTrack();
      const baseTitle = file.name.replace(/\.[^.]+$/, "");
      const isMidiFile = /\.midi?$/i.test(file.name);
      decodingMsg = isMidiFile
        ? `正在解析完整版 MIDI《${baseTitle}》...`
        : `正在解码本地音频《${baseTitle}》并自动生成完整谱面...`;
      updateNowBar();
      try {
        const arrBuf = await file.arrayBuffer();
        if (isMidiFile) {
          const pScore = GCV.parseMidiToScore(arrBuf, baseTitle, "本地完整 MIDI");
          const chart = GCV.buildChartFromScore(pScore, difficulty);
          customSong = {
            title: baseTitle,
            artist: "本地完整 MIDI",
            cover: "", coverImg: null, previewUrl: "",
            buffer: null,
            pureScore: pScore,
            isPureOnly: true,
            duration: pScore.duration,
            bpm: pScore.bpm,
            noteCount: chart.notes.length,
          };
          activeLibraryTrackId = null;
          sourceMode = "local";
          decodingMsg = "";
          syncSynthStyleUi(pScore.is_instrumental ? "rhythm" : "vocal", false);
          setDrawer("");
          updateNowBar();
          startTrack();
          return;
        }
        const ac = await ensureRhythmAudio();
        const audioBuf = await ac.decodeAudioData(arrBuf.slice(0));
        const chart = analyzeAudioAndBuildChart(audioBuf, difficulty);
        customSong = {
          title: baseTitle,
          artist: "本地完整曲目",
          cover: "",
          coverImg: null,
          previewUrl: "",
          buffer: audioBuf,
          pureScore: null,
          isPureOnly: false,
          duration: audioBuf.duration,
          bpm: chart.bpm,
          noteCount: chart.notes.length,
        };
        activeLibraryTrackId = null;
        sourceMode = "local";
        decodingMsg = "";
        setDrawer("");
        refreshVocalBarLabels();
        updateNowBar();
        startTrack();
      } catch (e) {
        decodingMsg = "";
        updateNowBar();
        if (typeof toast === "function") toast("解析本地文件失败：" + e.message, true);
      }
    }

    function applyVolume() {
      if (!masterGain || !_saAudioCtx) return;
      const v = muted ? 0.0001 : Math.max(0.0001, volume);
      try {
        masterGain.gain.setTargetAtTime(v, _saAudioCtx.currentTime, 0.015);
      } catch {
        masterGain.gain.value = v;
      }
      const mb = document.getElementById("saRhMute");
      if (mb) mb.textContent = (muted || volume <= 0.01) ? "🔇" : (volume < 0.45 ? "🔉" : "🔊");
    }

    function setEqPlaying(on) {
      const eq = document.getElementById("saRhEq");
      if (eq) eq.classList.toggle("playing", Boolean(on && !muted && volume > 0.01));
    }

    /* ---------- P-Producer Tuned Vocal Synthesizer (Delegated to GCVocaloid) ---------- */
    function schedVocalNote(ac, at, midi, dur, profileKey, vowelKey = "a", glideFromMidi = 0, opts = {}) {
      if (!vocalBus || !midi || !GCV.schedVocalNote) return;
      GCV.schedVocalNote(ac, vocalBus, noiseBuf, at, midi, dur, profileKey, producerId, vowelKey, glideFromMidi, opts);
    }

    async function previewSelectedVoice() {
      const ac = await ensureRhythmAudio();
      if (!ac) return;
      const now = ac.currentTime + 0.04;
      // Play a musical 1-bar vocal + P-Producer backing phrase so the tuning style difference is unmistakable!
      const phrase = [
        [74, "i", 0.24, true, false, 2600],
        [76, "u", 0.24, false, false, 3400],
        [79, "a", 0.26, false, false, 2200],
        [81, "e", 0.24, false, false, 5000],
        [86, "a", 0.56, false, true, 2200],
      ];
      if (GCV.schedProducerBackingStep) {
        const st = 0.22;
        for (let i = 0; i < 8; i++) {
          GCV.schedProducerBackingStep(ac, bgmGain, noiseBuf, now + i * st, st, i, [62, 66, 69], 50, producerId);
        }
      }
      let t = now, prev = 0;
      for (const [m, v, d, ps, pe, chz] of phrase) {
        schedVocalNote(ac, t, m, d, voiceId, v, prev, { phraseStart: ps, phraseEnd: pe, consHz: chz });
        prev = m;
        t += d * 0.94;
      }
    }

    /* ---------- Real-time Multi-Instrument Web Audio Synthesizers ---------- */
    function schedLead(ac, at, midi, dur, tr) {
      if (!bgmGain || !midi) return;
      const freq = midiToHz(midi);
      const osc = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      osc.type = tr.leadType || "triangle";
      osc.frequency.setValueAtTime(freq, at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(tr.id === "cyber" ? 3200 : (tr.id === "boss" ? 3800 : 4200), at);
      flt.frequency.exponentialRampToValueAtTime(tr.id === "cyber" ? 1100 : 1600, at + dur);
      const peak = tr.leadType === "sawtooth" ? 0.14 : (tr.leadType === "square" ? 0.11 : 0.20);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      osc.connect(flt); flt.connect(g); g.connect(bgmGain);
      osc.start(at); osc.stop(at + dur + 0.03);

      if (tr.shimmer) {
        const sh = ac.createOscillator();
        const sg = ac.createGain();
        sh.type = "sine";
        sh.frequency.setValueAtTime(freq * 2, at);
        sg.gain.setValueAtTime(0.0001, at);
        sg.gain.linearRampToValueAtTime(0.055, at + 0.008);
        sg.gain.exponentialRampToValueAtTime(0.0001, at + dur * 0.72);
        sh.connect(sg); sg.connect(bgmGain);
        sh.start(at); sh.stop(at + dur * 0.75 + 0.02);
      }
    }

    function schedArp(ac, at, midi, dur, tr) {
      if (!bgmGain || !midi) return;
      const osc = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      osc.type = tr.id === "waltz" ? "sine" : "triangle";
      osc.frequency.setValueAtTime(midiToHz(midi), at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(2200, at);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(tr.id === "waltz" ? 0.085 : 0.095, at + 0.008);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      osc.connect(flt); flt.connect(g); g.connect(bgmGain);
      osc.start(at); osc.stop(at + dur + 0.02);
    }

    function schedBass(ac, at, midi, dur, punchy) {
      if (!bgmGain || !midi) return;
      const osc = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      osc.type = punchy ? "sawtooth" : "triangle";
      osc.frequency.setValueAtTime(midiToHz(midi), at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(punchy ? 420 : 320, at);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(punchy ? 0.19 : 0.22, at + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      osc.connect(flt); flt.connect(g); g.connect(bgmGain);
      osc.start(at); osc.stop(at + dur + 0.02);
    }

    function schedKick(ac, at, gainPeak = 0.34) {
      if (!bgmGain) return;
      const osc = ac.createOscillator();
      const g = ac.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(148, at);
      osc.frequency.exponentialRampToValueAtTime(42, at + 0.11);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(gainPeak, at + 0.005);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.16);
      osc.connect(g); g.connect(bgmGain);
      osc.start(at); osc.stop(at + 0.18);
    }

    function schedSnare(ac, at, gainPeak = 0.16) {
      if (!bgmGain || !noiseBuf) return;
      const src = ac.createBufferSource();
      src.buffer = noiseBuf;
      const hp = ac.createBiquadFilter();
      hp.type = "bandpass";
      hp.frequency.setValueAtTime(1750, at);
      const g = ac.createGain();
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(gainPeak, at + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.11);
      src.connect(hp); hp.connect(g); g.connect(bgmGain);
      src.start(at); src.stop(at + 0.13);
    }

    function schedHat(ac, at, open = false, gainPeak = 0.07) {
      if (!bgmGain || !noiseBuf) return;
      const src = ac.createBufferSource();
      src.buffer = noiseBuf;
      const hp = ac.createBiquadFilter();
      hp.type = "highpass";
      hp.frequency.setValueAtTime(6800, at);
      const g = ac.createGain();
      const dur = open ? 0.12 : 0.04;
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(gainPeak, at + 0.002);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      src.connect(hp); hp.connect(g); g.connect(bgmGain);
      src.start(at); src.stop(at + dur + 0.02);
    }

    function playHitSfx(kind, lane) {
      if (!_saAudioCtx || !sfxGain) return;
      const now = _saAudioCtx.currentTime;
      const osc = _saAudioCtx.createOscillator();
      const g = _saAudioCtx.createGain();
      if (kind === "perfect") {
        osc.type = "sine";
        osc.frequency.setValueAtTime(LANE_FREQS[lane] * 1.5, now);
        g.gain.setValueAtTime(0.0001, now);
        g.gain.linearRampToValueAtTime(0.14, now + 0.004);
        g.gain.exponentialRampToValueAtTime(0.0001, now + 0.075);
      } else if (kind === "great") {
        osc.type = "triangle";
        osc.frequency.setValueAtTime(LANE_FREQS[lane], now);
        g.gain.setValueAtTime(0.0001, now);
        g.gain.linearRampToValueAtTime(0.11, now + 0.005);
        g.gain.exponentialRampToValueAtTime(0.0001, now + 0.06);
      } else {
        osc.type = "sine";
        osc.frequency.setValueAtTime(185, now);
        g.gain.setValueAtTime(0.0001, now);
        g.gain.linearRampToValueAtTime(0.06, now + 0.004);
        g.gain.exponentialRampToValueAtTime(0.0001, now + 0.045);
      }
      osc.connect(g); g.connect(sfxGain);
      osc.start(now); osc.stop(now + 0.09);
    }

    function scheduleMusicStep(ac, tr, stepIdx, at) {
      const stepSec = 60 / tr.bpm / 2; // 1 eighth note
      const mod64 = stepIdx % 64;
      const bar = Math.floor(mod64 / 8); // 0..7
      const inBar = mod64 % 8; // 0..7
      const chord = tr.chords[bar];
      const bassMidi = tr.bass[bar];

      // 1. Melody lead (Instrumental Synth OR Pure P-Producer Virtual Singer Mode!)
      const leadMidi = tr.lead[mod64];
      if (leadMidi) {
        const nextRest = tr.lead[(mod64 + 1) % 64] === 0;
        const prevRest = tr.lead[(mod64 + 63) % 64] === 0;
        const noteDur = nextRest ? stepSec * 1.88 : stepSec * 0.94;
        if (synthStyle === "vocal") {
          const syl = getStepSyllable(tr, mod64);
          schedVocalNote(ac, at, leadMidi, noteDur, voiceId, syl.v, prevVocalMidi, {
            phraseStart: prevRest,
            phraseEnd: nextRest,
            consHz: syl.cons || 3100,
          });
          prevVocalMidi = leadMidi;
        } else {
          schedLead(ac, at, leadMidi, noteDur, tr);
        }
      }

      // When singing in Vocal Mode, use the chosen P-Producer's signature multi-instrument backing!
      if (synthStyle === "vocal" && GCV.schedProducerBackingStep) {
        GCV.schedProducerBackingStep(ac, bgmGain, noiseBuf, at, stepSec, inBar, chord, bassMidi, producerId);
        return;
      }

      // 2. Chord arpeggio
      const arpNote = chord[inBar % chord.length] + (inBar >= 4 ? 12 : 0);
      if (tr.id === "waltz") {
        if (inBar % 2 === 0 || inBar === 5) schedArp(ac, at, arpNote, stepSec * 1.4, tr);
      } else {
        schedArp(ac, at, arpNote, stepSec * 0.78, tr);
      }

      // 3. Bassline
      if (tr.id === "waltz") {
        if (inBar === 0 || inBar === 4) schedBass(ac, at, bassMidi, stepSec * 3.2, false);
      } else if (tr.id === "cyber") {
        // Driving 8th octave synth bass
        schedBass(ac, at, inBar % 2 === 0 ? bassMidi : bassMidi + 12, stepSec * 0.85, true);
      } else {
        // Galloping boss bass
        if (inBar % 2 === 0 || inBar === 3 || inBar === 7) {
          schedBass(ac, at, inBar === 3 || inBar === 7 ? bassMidi + 7 : bassMidi, stepSec * 0.82, true);
        }
      }

      // 4. Drum groove
      if (tr.drumStyle === "soft") {
        if (inBar === 0 || inBar === 4) schedKick(ac, at, 0.22);
        if (inBar === 2 || inBar === 6) schedSnare(ac, at, 0.085);
        if (inBar % 2 === 0) schedHat(ac, at, false, 0.04);
      } else if (tr.drumStyle === "cyber") {
        if (inBar % 2 === 0) schedKick(ac, at, 0.36); // 4-on-the-floor
        if (inBar === 2 || inBar === 6) schedSnare(ac, at, 0.18);
        schedHat(ac, at, inBar === 7, inBar % 2 === 1 ? 0.085 : 0.045);
      } else {
        if (inBar === 0 || inBar === 3 || inBar === 4 || inBar === 6) schedKick(ac, at, 0.36);
        if (inBar === 2 || inBar === 6) schedSnare(ac, at, 0.20);
        schedHat(ac, at, inBar === 0, 0.075);
      }
    }

    function stopScheduler() {
      if (schedTimer) { clearInterval(schedTimer); schedTimer = 0; }
      if (activeAudioSrc) {
        try { activeAudioSrc.stop(); activeAudioSrc.disconnect(); } catch { }
        activeAudioSrc = null;
      }
      setEqPlaying(false);
    }

    function runAudioScheduler() {
      if (!started || finished || !_saAudioCtx) return;
      const tr = TRACKS[trackIdx];
      const beatSec = 60 / tr.bpm;
      const stepSec = beatSec / 2;
      const lookahead = 0.14;
      const now = _saAudioCtx.currentTime;

      // Schedule 4-beat count-in clicks before bar 0
      while (nextCountInBeat < 4) {
        const at = songStartAudioTime - (4 - nextCountInBeat) * beatSec;
        if (at > now + lookahead) break;
        if (at >= now - 0.04) {
          schedHat(_saAudioCtx, Math.max(now, at), nextCountInBeat === 3, 0.11);
          const osc = _saAudioCtx.createOscillator();
          const g = _saAudioCtx.createGain();
          osc.type = "triangle";
          osc.frequency.setValueAtTime(nextCountInBeat === 3 ? 1046.5 : 698.46, Math.max(now, at));
          g.gain.setValueAtTime(0.0001, Math.max(now, at));
          g.gain.linearRampToValueAtTime(0.10, Math.max(now, at) + 0.005);
          g.gain.exponentialRampToValueAtTime(0.0001, Math.max(now, at) + 0.06);
          osc.connect(g); g.connect(bgmGain);
          osc.start(Math.max(now, at)); osc.stop(Math.max(now, at) + 0.08);
        }
        nextCountInBeat += 1;
      }

      // Schedule musical 8th-note steps locked to AudioContext clock
      const maxSteps = Math.floor((tr.duration - 0.6) / stepSec);
      while (nextStepIdx < maxSteps) {
        const at = songStartAudioTime + nextStepIdx * stepSec;
        if (at > now + lookahead) break;
        if (at >= now - 0.05) {
          scheduleMusicStep(_saAudioCtx, tr, nextStepIdx, Math.max(now, at));
        }
        nextStepIdx += 1;
      }
    }

    function computeOsuAccuracy() {
      const total = hits.max + hits.perfect + hits.great + hits.good + hits.bad + hits.miss;
      if (!total) return 100.0;
      const weighted = hits.max * 300 + hits.perfect * 300 + hits.great * 200 + hits.good * 100 + hits.bad * 50;
      return (weighted / (total * 300)) * 100;
    }

    function updateHud() {
      const s = document.getElementById("saRhScore");
      const c = document.getElementById("saRhCombo");
      const a = document.getElementById("saRhAcc");
      const f = document.getElementById("saRhFever");
      const b = document.getElementById("saRhBest");
      if (s) s.textContent = String(score);
      if (c) c.textContent = String(combo);
      if (a) a.textContent = `${computeOsuAccuracy().toFixed(1)}%`;
      if (f) f.textContent = fever >= 100 ? "MAX ×2!" : `${Math.round(fever)}%`;
      if (b) b.textContent = String(best);
    }

    function generateChart(tr, diffKey = "normal") {
      // Build strictly beat-locked note chart from composed lead melody & bar downbeats!
      const stepSec = 60 / tr.bpm / 2;
      const out = [];
      const totalSteps = Math.floor((tr.duration - 1.2) / stepSec);
      let prevLane = 1;
      let prevMidi = 78;
      const laneLastT = [-9, -9, -9, -9];
      const laneGap = diffKey === "easy" ? 0.34 : (diffKey === "hard" ? 0.14 : 0.22);

      for (let i = 0; i < totalSteps; i++) {
        const mod64 = i % 64;
        const midi = tr.lead[mod64];
        const onBeat = i % 2 === 0;
        const onBarDown = mod64 % 8 === 0;
        if (!midi) continue;
        // Easy: strict quarter beats only (zero awkward offbeat skips!)
        if (diffKey === "easy" && !onBeat) continue;
        // Normal: quarter beats + lyrical phrase-turn 8ths
        if (diffKey === "normal" && !onBeat && tr.id === "waltz" && mod64 % 8 !== 7 && mod64 % 8 !== 3) continue;

        const t = i * stepSec;
        let lane = prevLane;
        if (midi > prevMidi + 2) lane = Math.min(3, prevLane + 1);
        else if (midi < prevMidi - 2) lane = Math.max(0, prevLane - 1);
        else if (midi !== prevMidi) lane = (prevLane + (midi > prevMidi ? 1 : 3)) % LANES;
        else lane = (prevLane + (i % 4 === 0 ? 1 : 2)) % LANES;

        if (t - laneLastT[lane] < laneGap) {
          for (let tries = 1; tries <= 4; tries++) {
            const alt = (lane + tries) % LANES;
            if (t - laneLastT[alt] >= laneGap) { lane = alt; break; }
          }
        }

        prevLane = lane;
        prevMidi = midi;
        laneLastT[lane] = t;
        out.push({ lane, time: t, judged: false });

        // Clean 2-note chord hit on strong bar downbeats
        if ((diffKey === "hard" && onBarDown) || (diffKey === "normal" && mod64 % 16 === 0 && tr.id !== "waltz")) {
          const pair = (lane + 2) % LANES;
          if (t - laneLastT[pair] >= laneGap) {
            out.push({ lane: pair, time: t, judged: false });
            laneLastT[pair] = t;
          }
        }
      }
      return out;
    }

    function getSongElapsed() {
      if (!_saAudioCtx) return 0;
      const hwLat = Math.max(0, Math.min(0.12, Number(_saAudioCtx.outputLatency || _saAudioCtx.baseLatency || 0)));
      return _saAudioCtx.currentTime - songStartAudioTime - hwLat - (audioOffsetMs / 1000);
    }

    function startPureScoreScheduler(ac, pScore) {
      activePureScore = pScore;
      const vNotes = pScore.vocal_notes || [];
      const cBars = pScore.chord_bars || [];
      const bpm = Math.max(58, Math.min(204, pScore.bpm || 120));
      const beatSec = 60 / bpm;
      const stepSec = beatSec / 2;
      const trackIsInst = Boolean(synthStyle !== "vocal");
      const instKind = leadInstId || pScore.lead_instrument || "piano";
      let nextVIdx = 0;
      let nextBackStep = 0;
      let countInBeat = 0;

      const totalBackSteps = Math.max(8, Math.floor((pScore.duration || 40) / stepSec));
      const tick = () => {
        if (!started || finished || !_saAudioCtx) return;
        const now = _saAudioCtx.currentTime;
        const lookahead = 0.20;

        // 4-beat count-in clicks
        while (countInBeat < 4) {
          const at = songStartAudioTime - (4 - countInBeat) * beatSec;
          if (at > now + lookahead) break;
          if (at >= now - 0.04) {
            schedHat(_saAudioCtx, Math.max(now, at), countInBeat === 3, 0.10);
          }
          countInBeat += 1;
        }

        // Schedule P-Producer re-arranged multi-instrument backing (ZERO original audio!)
        if (GCV.schedProducerBackingStep && cBars.length) {
          while (nextBackStep < totalBackSteps) {
            const tRel = nextBackStep * stepSec;
            const at = songStartAudioTime + tRel;
            if (at > now + lookahead) break;
            if (at >= now - 0.05) {
              const barIdx = Math.min(cBars.length - 1, Math.floor(nextBackStep / 8));
              const cb = cBars[barIdx] || cBars[0];
              GCV.schedProducerBackingStep(
                _saAudioCtx, bgmGain, noiseBuf, Math.max(now, at),
                stepSec, nextBackStep % 8, cb.chord, cb.bass, producerId
              );
            }
            nextBackStep += 1;
          }
        }

        // Schedule Pure Lead Instrument (for pure instrumental tracks or guitar/piano intros) OR Hatsune Miku Original-Lyrics Vocal!
        while (nextVIdx < vNotes.length) {
          const vn = vNotes[nextVIdx];
          const at = songStartAudioTime + vn.time;
          if (at > now + lookahead) break;
          if (at >= now - 0.05) {
            const isInstNote = trackIsInst || vn.art === "inst";
            if (isInstNote && GCV.schedLeadInstrumentNote) {
              GCV.schedLeadInstrumentNote(
                _saAudioCtx, bgmGain, Math.max(now, at),
                vn.midi, Math.max(0.11, vn.dur), instKind
              );
              prevVocalMidi = 0;
            } else {
              const prevN = nextVIdx > 0 ? vNotes[nextVIdx - 1] : null;
              const nextN = nextVIdx + 1 < vNotes.length ? vNotes[nextVIdx + 1] : null;
              const prevWasInst = Boolean(prevN && (trackIsInst || prevN.art === "inst"));
              const nextIsInst = Boolean(nextN && (trackIsInst || nextN.art === "inst"));
              const pStart = !prevN || prevWasInst || (vn.time - (prevN.time + prevN.dur)) > 0.28;
              const pEnd = !nextN || nextIsInst || (nextN.time - (vn.time + vn.dur)) > 0.28;
              schedVocalNote(
                _saAudioCtx, Math.max(now, at), vn.midi, Math.max(0.09, vn.dur),
                voiceId, vn.v || "a", pStart ? 0 : prevVocalMidi,
                {
                  phraseStart: pStart,
                  phraseEnd: pEnd,
                  consHz: vn.consHz || 3100,
                  consMs: vn.consMs || 0.024,
                  v2: vn.v2 || "",
                  art: vn.art || "legato",
                }
              );
              prevVocalMidi = vn.midi;
            }
          }
          nextVIdx += 1;
        }
      };
      tick();
      schedTimer = setInterval(tick, 28);
    }

    async function startTrack() {
      stopScheduler();
      activePureScore = null;
      const ac = await ensureRhythmAudio();
      score = 0; combo = 0; maxCombo = 0; fever = 0;
      prevVocalMidi = 0;
      hits = { max: 0, perfect: 0, great: 0, good: 0, bad: 0, miss: 0 };
      hitErrors = [];
      errSumMs = 0; errCount = 0;
      popups = [];
      activePhaseOffset = 0;
      started = true; finished = false;

      const activeSynthTr = sourceMode === "synth" ? TRACKS[trackIdx] : null;
      if (activeSynthTr && activeSynthTr.pureScore && ac) {
        const pScore = activeSynthTr.pureScore;
        const chart = GCV.buildChartFromScore(pScore, difficulty);
        notes = chart.notes;
        activeBpm = pScore.bpm;
        activeSpeed = chart.speed;
        activePhaseOffset = chart.phaseOffset || 0;
        activeDuration = pScore.duration;
        const beatSec = 60 / pScore.bpm;
        countInSec = beatSec * 4;
        songStartAudioTime = ac.currentTime + countInSec + 0.06;
        updateNowBar();
        startPureScoreScheduler(ac, pScore);
      } else if ((sourceMode === "library" || sourceMode === "midi" || sourceMode === "search" || sourceMode === "local") && customSong && ac) {
        const usePureEngine = Boolean(customSong.isPureOnly || synthStyle === "vocal");
        if (usePureEngine) {
          // Pure Score Engine: either Pure Instrumental Lead OR Pure Hatsune Miku Original-Lyrics Vocal (ZERO original audio!)
          const pScore = ensureCustomPureScorePrepared();
          if (pScore && pScore.vocal_notes && pScore.vocal_notes.length) {
            const chart = GCV.buildChartFromScore(pScore, difficulty);
            customSong.bpm = pScore.bpm || chart.bpm;
            customSong.noteCount = chart.notes.length;
            notes = chart.notes;
            activeBpm = pScore.bpm || chart.bpm;
            activeSpeed = chart.speed;
            activePhaseOffset = chart.phaseOffset || 0;
            activeDuration = pScore.duration || customSong.duration;
            const beatSec = 60 / activeBpm;
            countInSec = beatSec * 4;
            songStartAudioTime = ac.currentTime + countInSec + 0.06;
            updateNowBar();
            startPureScoreScheduler(ac, pScore);
          } else if (customSong.buffer) {
            const chart = analyzeAudioAndBuildChart(customSong.buffer, difficulty);
            notes = chart.notes; activeBpm = chart.bpm; activeSpeed = chart.speed; activePhaseOffset = chart.phaseOffset || 0; activeDuration = customSong.duration;
            countInSec = 1.5; songStartAudioTime = ac.currentTime + 1.5;
            const src = ac.createBufferSource(); src.buffer = customSong.buffer; src.connect(bgmGain); src.start(songStartAudioTime);
            activeAudioSrc = src; updateNowBar();
          }
        } else if (customSong.buffer) {
          // Original Master Audio Mode (🎧 原唱原曲) with phase-locked beatmap
          const chart = analyzeAudioAndBuildChart(customSong.buffer, difficulty);
          customSong.bpm = chart.bpm;
          customSong.noteCount = chart.notes.length;
          notes = chart.notes;
          activeBpm = chart.bpm;
          activeSpeed = chart.speed;
          activePhaseOffset = chart.phaseOffset || 0;
          activeDuration = customSong.duration;
          const leadIn = 1.5;
          countInSec = leadIn;
          songStartAudioTime = ac.currentTime + leadIn;
          const src = ac.createBufferSource();
          src.buffer = customSong.buffer;
          src.connect(bgmGain);
          src.start(songStartAudioTime);
          activeAudioSrc = src;
          updateNowBar();
        }
      } else {
        sourceMode = "synth";
        const tr = TRACKS[trackIdx];
        const diffMul = difficulty === "easy" ? 0.88 : (difficulty === "hard" ? 1.18 : 1.0);
        notes = generateChart(tr, difficulty);
        activeBpm = tr.bpm;
        activeSpeed = Math.round(tr.speed * diffMul);
        activePhaseOffset = 0;
        activeDuration = tr.duration;
        const beatSec = 60 / tr.bpm;
        countInSec = beatSec * 4;
        songStartAudioTime = (ac ? ac.currentTime : 0) + countInSec + 0.06;
        nextStepIdx = 0;
        nextCountInBeat = 0;
        updateNowBar();
        runAudioScheduler();
        schedTimer = setInterval(runAudioScheduler, 25);
      }

      updateHud();
      setEqPlaying(true);
      const startBtn = document.getElementById("saRhStart");
      const stopBtn = document.getElementById("saRhStop");
      if (startBtn) startBtn.textContent = "↻ 重新演奏";
      if (stopBtn) stopBtn.style.display = "inline-flex";
    }

    function stopTrack() {
      stopScheduler();
      started = false;
      finished = false;
      const startBtn = document.getElementById("saRhStart");
      const stopBtn = document.getElementById("saRhStop");
      if (startBtn) startBtn.textContent = "▶ 开始演奏";
      if (stopBtn) stopBtn.style.display = "none";
    }

    /* ---------- Precision 6-Tier Judgment Engine (Earliest-Note Rule) ---------- */
    const OSU_WIN = { max: 22, perfect: 48, great: 82, good: 115, bad: 148, earlyMiss: 188 };

    function hitLane(lane) {
      laneFlash[lane] = 1.0;
      const btn = stage.querySelector(`.sa-rhythm-key[data-lane="${lane}"]`);
      if (btn) { btn.classList.add("hit"); setTimeout(() => btn.classList.remove("hit"), 85); }
      if (!started || finished) { playTone(LANE_FREQS[lane], 0.08, "sine", 0.12); return; }
      const elapsed = getSongElapsed();

      // Strict earliest-note rule: ALWAYS judge the EARLIEST unjudged note in this column within [-188ms, +148ms]
      let target = null;
      for (const n of notes) {
        if (n.judged || n.lane !== lane) continue;
        const errMs = (elapsed - n.time) * 1000; // <0 = EARLY/FAST, >0 = LATE/SLOW
        if (errMs < -OSU_WIN.earlyMiss) break; // notes are sorted by time; no earlier candidate
        if (errMs <= OSU_WIN.bad) {
          target = { note: n, errMs, absMs: Math.abs(errMs) };
          break;
        }
      }
      if (!target) {
        playHitSfx("empty", lane);
        return;
      }

      const { note, errMs, absMs } = target;
      note.judged = true;
      const mult = fever >= 100 ? 2 : 1;
      const dirTag = errMs < -12 ? `FAST ${Math.round(errMs)}ms` : (errMs > 12 ? `SLOW +${Math.round(errMs)}ms` : "");

      const recordErr = (col) => {
        hitErrors.push({ ms: errMs, color: col, life: 1.0 });
        if (hitErrors.length > 28) hitErrors.shift();
        errSumMs += errMs;
        errCount += 1;
      };

      if (absMs <= OSU_WIN.max) {
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.max += 1;
        fever = Math.min(100, fever + 10);
        score += (320 + Math.min(80, combo * 2)) * mult;
        best = saveBestScore("rhythm", score);
        recordErr("#38f9ff");
        popups.push({ text: fever >= 100 ? "MAX ×2!" : "MAX 300g", sub: "", color: "#38f9ff", lane, life: 1 });
        playHitSfx("perfect", lane);
      } else if (absMs <= OSU_WIN.perfect) {
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.perfect += 1;
        fever = Math.min(100, fever + 7);
        score += (300 + Math.min(60, combo * 2)) * mult;
        best = saveBestScore("rhythm", score);
        recordErr("#fde047");
        popups.push({ text: "PERFECT", sub: dirTag, color: "#fde047", lane, life: 1 });
        playHitSfx("perfect", lane);
      } else if (absMs <= OSU_WIN.great) {
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.great += 1;
        fever = Math.min(100, fever + 3);
        score += 200 * mult;
        best = saveBestScore("rhythm", score);
        recordErr("#60a5fa");
        popups.push({ text: "GREAT", sub: dirTag, color: "#60a5fa", lane, life: 1 });
        playHitSfx("great", lane);
      } else if (absMs <= OSU_WIN.good) {
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.good += 1;
        fever = Math.min(100, fever + 1);
        score += 100 * mult;
        best = saveBestScore("rhythm", score);
        recordErr("#4ade80");
        popups.push({ text: "GOOD", sub: dirTag, color: "#4ade80", lane, life: 1 });
        playHitSfx("great", lane);
      } else if (absMs <= OSU_WIN.bad) {
        // 50/BAD preserves combo while reducing accuracy & fever
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.bad += 1;
        fever = Math.max(0, fever - 5);
        score += 50 * mult;
        best = saveBestScore("rhythm", score);
        recordErr("#fb923c");
        popups.push({ text: "BAD 50", sub: dirTag, color: "#fb923c", lane, life: 1 });
        playHitSfx("empty", lane);
      } else {
        // Early anti-mash zone (-188ms .. -148ms)
        combo = 0;
        hits.miss += 1;
        fever = Math.max(0, fever - 15);
        recordErr("#ef4444");
        popups.push({ text: "MISS", sub: dirTag, color: "#ef4444", lane, life: 1 });
        playHitSfx("empty", lane);
      }
      updateHud();
    }

    function frame() {
      if (!isArcadeOpen() || rt.activeTab !== "rhythm") return;
      rafId = requestAnimationFrame(frame);
      const beatSec = 60 / Math.max(60, activeBpm || 120);
      const laneW = W / LANES;

      ctx.fillStyle = "#060916";
      ctx.fillRect(0, 0, W, H);

      // Subtle dimmed album cover backdrop when playing a searched song
      if ((sourceMode === "search" || sourceMode === "local") && customSong && customSong.coverImg && customSong.coverImg.complete && customSong.coverImg.naturalWidth > 0) {
        ctx.save();
        ctx.globalAlpha = 0.18;
        const iw = customSong.coverImg.naturalWidth, ih = customSong.coverImg.naturalHeight;
        const scale = Math.max(W / iw, H / ih);
        const dw = iw * scale, dh = ih * scale;
        ctx.drawImage(customSong.coverImg, (W - dw) / 2, (H - dh) / 2, dw, dh);
        ctx.restore();
      }

      // Live real-time 16-bar frequency spectrum visualizer behind the 4 lanes!
      if (started && !finished && analyser && freqData) {
        analyser.getByteFrequencyData(freqData);
        const bars = 16;
        const bw = W / bars;
        ctx.save();
        for (let b = 0; b < bars; b++) {
          const val = (freqData[b] || 0) / 255;
          const bh = val * 105;
          ctx.fillStyle = LANE_COLS[b % LANES];
          ctx.globalAlpha = 0.14 + val * 0.22;
          ctx.fillRect(b * bw + 3, JUDGE_Y - bh, bw - 6, bh);
        }
        ctx.restore();
      }

      const elapsed = started ? getSongElapsed() : 0;
      const effSpeed = activeSpeed * scrollMul;
      if (started && !finished) {
        const beatPhase = ((((elapsed - activePhaseOffset) % beatSec) + beatSec) % beatSec) / beatSec;
        beatPulse = Math.max(0, 1 - beatPhase * 4.5);
      } else {
        beatPulse = 0;
      }

      // Lanes & flashes
      for (let i = 0; i < LANES; i++) {
        ctx.fillStyle = i % 2 === 0 ? "rgba(255,255,255,0.025)" : "rgba(255,255,255,0.045)";
        ctx.fillRect(i * laneW, 0, laneW, H);
        if (laneFlash[i] > 0) {
          ctx.fillStyle = LANE_COLS[i];
          ctx.globalAlpha = laneFlash[i] * 0.28;
          ctx.fillRect(i * laneW, 0, laneW, H);
          ctx.globalAlpha = 1;
          laneFlash[i] = Math.max(0, laneFlash[i] - 0.08);
        }
        ctx.strokeStyle = "rgba(148,163,184,0.14)";
        ctx.beginPath(); ctx.moveTo(i * laneW, 0); ctx.lineTo(i * laneW, H); ctx.stroke();
      }

      // Scrolling Measure Barlines & Beat Grid Lines locked to exact beat phase!
      if (started && !finished && beatSec > 0.15) {
        const lookAheadSec = (JUDGE_Y + 30) / Math.max(120, effSpeed);
        const firstBeat = Math.floor((elapsed - activePhaseOffset - 0.1) / beatSec);
        const lastBeat = Math.ceil((elapsed - activePhaseOffset + lookAheadSec) / beatSec);
        ctx.save();
        for (let b = firstBeat; b <= lastBeat; b++) {
          const bt = activePhaseOffset + b * beatSec;
          const by = JUDGE_Y - (bt - elapsed) * effSpeed;
          if (by < 4 || by > JUDGE_Y + 2) continue;
          const isBar = ((b % 4) + 4) % 4 === 0;
          ctx.strokeStyle = isBar ? "rgba(226,232,240,0.28)" : "rgba(148,163,184,0.09)";
          ctx.lineWidth = isBar ? 1.5 : 1;
          ctx.beginPath();
          ctx.moveTo(0, by);
          ctx.lineTo(W, by);
          ctx.stroke();
        }
        ctx.restore();
      }

      // Beat-synced glowing judgment line
      const glowAlpha = (fever >= 100 ? 0.34 : 0.22) + beatPulse * 0.24;
      ctx.fillStyle = fever >= 100 ? `rgba(250,204,21,${glowAlpha})` : `rgba(56,189,248,${glowAlpha})`;
      ctx.fillRect(0, JUDGE_Y - 6 - beatPulse * 2, W, 12 + beatPulse * 4);
      ctx.strokeStyle = fever >= 100 ? "#fde047" : "#38bdf8";
      ctx.lineWidth = 2 + beatPulse * 1.2;
      ctx.beginPath(); ctx.moveTo(0, JUDGE_Y); ctx.lineTo(W, JUDGE_Y); ctx.stroke();
      ctx.lineWidth = 1;

      // Live Hit-Error Bar directly beneath the judgment line (FAST ◄──|──► SLOW)
      if (started && !finished) {
        const barW = 240, barH = 7, barX = (W - barW) / 2, barY = JUDGE_Y + 20;
        const maxSpan = OSU_WIN.bad; // +/-148ms
        const drawZone = (ms, col) => {
          const w = (ms / maxSpan) * barW;
          ctx.fillStyle = col;
          ctx.fillRect(W / 2 - w / 2, barY, w, barH);
        };
        ctx.save();
        ctx.globalAlpha = 0.42;
        drawZone(OSU_WIN.bad, "#fb923c");
        drawZone(OSU_WIN.good, "#4ade80");
        drawZone(OSU_WIN.great, "#60a5fa");
        drawZone(OSU_WIN.perfect, "#fde047");
        drawZone(OSU_WIN.max, "#38f9ff");
        ctx.globalAlpha = 0.9;
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(W / 2 - 1, barY - 4, 2, barH + 8);
        // Individual hit ticks
        for (const he of hitErrors) {
          const clamped = Math.max(-maxSpan, Math.min(maxSpan, he.ms));
          const tx = W / 2 + (clamped / maxSpan) * (barW / 2);
          ctx.globalAlpha = Math.max(0.18, he.life);
          ctx.fillStyle = he.color;
          ctx.fillRect(tx - 1, barY - 5, 2.2, barH + 10);
          he.life = Math.max(0.18, he.life - 0.005);
        }
        // Moving average error marker + labels
        if (errCount > 0) {
          const avg = Math.max(-maxSpan, Math.min(maxSpan, errSumMs / errCount));
          const ax = W / 2 + (avg / maxSpan) * (barW / 2);
          ctx.globalAlpha = 0.95;
          ctx.fillStyle = "#ffffff";
          ctx.beginPath();
          ctx.moveTo(ax, barY - 4);
          ctx.lineTo(ax - 4, barY - 9);
          ctx.lineTo(ax + 4, barY - 9);
          ctx.closePath();
          ctx.fill();
        }
        ctx.globalAlpha = 0.65;
        ctx.fillStyle = "#94a3b8";
        ctx.font = "700 9.5px 'Microsoft YaHei', sans-serif";
        ctx.textAlign = "right";
        ctx.fillText("FAST", barX - 6, barY + 6);
        ctx.textAlign = "left";
        ctx.fillText("SLOW", barX + barW + 6, barY + 6);
        ctx.restore();
      }

      if (started && !finished) {
        // Time progress bar
        ctx.fillStyle = synthStyle === "vocal"
          ? ((VOCAL_PROFILES[voiceId] && VOCAL_PROFILES[voiceId].color) || "#39c5bb")
          : "#f472b6";
        ctx.fillRect(0, 0, W * Math.max(0, Math.min(1, elapsed / Math.max(1, activeDuration))), 4);

        // Live Synced Lyric / Pure-Instrumental Section Banner
        if ((synthStyle === "vocal" || activePureScore) && elapsed >= 0) {
          const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
          const pp = PRODUCER_PROFILES[producerId] || PRODUCER_PROFILES.mitchie_m;
          const instInfo = LEAD_INST_PROFILES[leadInstId] || LEAD_INST_PROFILES.piano;
          let isInstMoment = synthStyle !== "vocal";
          let activeSec = "";
          let bannerText = "";

          if (activePureScore && activePureScore.vocal_notes && activePureScore.vocal_notes.length) {
            const vlist = activePureScore.vocal_notes;
            let curIdx = -1;
            for (let vi = 0; vi < vlist.length; vi++) {
              const vn = vlist[vi];
              if (elapsed >= vn.time && elapsed <= vn.time + vn.dur + 0.08) { curIdx = vi; break; }
              if (vn.time > elapsed) { curIdx = Math.max(0, vi - 1); break; }
            }
            const curVn = curIdx >= 0 ? vlist[curIdx] : null;
            if (curVn) {
              activeSec = curVn.section || "";
              if (curVn.art === "inst") isInstMoment = true;
            }
            const secPrefix = activeSec ? `[${activeSec}] ` : "";
            if (isInstMoment) {
              bannerText = `${instInfo.name} · ${secPrefix}纯器乐演奏 ♪`;
            } else if (curVn && curVn.txt && curVn.txt !== "♪") {
              // Build rolling original-lyric phrase around the currently sung character!
              let line = "";
              const startI = Math.max(0, curIdx - 3);
              const endI = Math.min(vlist.length - 1, curIdx + 5);
              for (let k = startI; k <= endI; k++) {
                const kn = vlist[k];
                if (!kn || kn.art === "inst" || !kn.txt || kn.txt === "♪") continue;
                if (activeSec && kn.section && kn.section !== activeSec) continue;
                line += (k === curIdx) ? `「${kn.txt}」` : kn.txt;
              }
              bannerText = `🎤 ${secPrefix}${vp.short} · ${line || `「${curVn.txt}」`}`;
            } else {
              bannerText = `🎤 ${secPrefix}${vp.short} · ${pp.short} ♪`;
            }
          } else if (sourceMode === "synth" && TRACKS[trackIdx] && TRACKS[trackIdx].lead) {
            const tr = TRACKS[trackIdx];
            const stepSec = 60 / tr.bpm / 2;
            const curStep = Math.floor(elapsed / stepSec);
            const mod64 = ((curStep % 64) + 64) % 64;
            const sylTxt = tr.lead[mod64] ? getStepSyllable(tr, mod64).txt : "♪";
            bannerText = isInstMoment ? `${instInfo.name} · 纯器乐演奏 ♪` : `🎤 ${vp.short} · ${pp.short} 「 ${sylTxt} 」`;
          }
          if (bannerText) {
            ctx.save();
            ctx.fillStyle = "rgba(6, 13, 28, 0.82)";
            const accentCol = isInstMoment ? "#c084fc" : (vp.color || "#39c5bb");
            ctx.strokeStyle = accentCol;
            ctx.lineWidth = 1.4;
            const bwPill = Math.min(W - 20, Math.max(250, bannerText.length * 10.5 + 36));
            ctx.beginPath();
            ctx.roundRect ? ctx.roundRect(W / 2 - bwPill / 2, 10, bwPill, 28, 14) : ctx.fillRect(W / 2 - bwPill / 2, 10, bwPill, 28);
            ctx.fill(); ctx.stroke();
            ctx.textAlign = "center"; ctx.textBaseline = "middle";
            ctx.fillStyle = accentCol;
            ctx.font = "800 12.5px 'Microsoft YaHei', sans-serif";
            ctx.fillText(bannerText, W / 2, 24);
            ctx.restore();
          }
        }

        // Count-in indicator ("READY · 3 · 2 · 1")
        if (elapsed < 0) {
          const beatsLeft = Math.ceil(-elapsed / beatSec);
          const lbl = beatsLeft >= 4 ? "READY" : String(Math.max(1, beatsLeft));
          ctx.save();
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillStyle = "#fde047";
          ctx.font = "900 44px 'Microsoft YaHei', sans-serif";
          ctx.globalAlpha = 0.85;
          ctx.fillText(lbl, W / 2, H / 2 - 20);
          ctx.restore();
        }

        for (const n of notes) {
          if (n.judged) continue;
          const dt = n.time - elapsed;
          if (dt < -(OSU_WIN.bad / 1000)) {
            n.judged = true;
            combo = 0;
            fever = Math.max(0, fever - 18);
            hits.miss += 1;
            popups.push({ text: "MISS", sub: "", color: "#ef4444", lane: n.lane, life: 1 });
            updateHud();
            continue;
          }
          const ny = JUDGE_Y - dt * effSpeed;
          if (ny < -24 || ny > H + 20) continue;
          ctx.fillStyle = LANE_COLS[n.lane];
          ctx.beginPath();
          ctx.roundRect ? ctx.roundRect(n.lane * laneW + 10, ny - 9, laneW - 20, 18, 7) : ctx.fillRect(n.lane * laneW + 10, ny - 9, laneW - 20, 18);
          ctx.fill();
          ctx.fillStyle = "rgba(255,255,255,0.65)";
          ctx.fillRect(n.lane * laneW + 16, ny - 5, laneW - 32, 4);
        }

        if (elapsed >= activeDuration) {
          finished = true;
          stopScheduler();
          const stopBtn = document.getElementById("saRhStop");
          if (stopBtn) stopBtn.style.display = "none";
          best = saveBestScore("rhythm", score);
          // Evaluate & persist all Rhythm Game achievements (normal, pure-vocal, full-length & max-difficulty!)
          const finAcc = computeOsuAccuracy();
          const isVocalRun = Boolean(synthStyle === "vocal");
          const isFullScoreRun = Boolean(
            activePureScore && (activePureScore.source_kind === "midi" || activePureScore.source_kind === "ai_arrange")
          );
          if (activeLibraryTrackId) {
            api(`/api/arcade/music/library/${activeLibraryTrackId}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ play_inc: 1, best_score: score }),
            }).then(() => refreshMusicLibrary()).catch(() => { });
          }
          if (window.gcRecordEvent) {
            window.gcRecordEvent("rhythm_clears", 1);
            if (maxCombo > 0) window.gcRecordEvent("rhythm_best_combo", maxCombo);
            if (isVocalRun) {
              window.gcRecordEvent("rhythm_vocal_clears", 1);
              try {
                const used = new Set(JSON.parse(localStorage.getItem("gc_sa_rh_producers") || "[]"));
                used.add(producerId);
                localStorage.setItem("gc_sa_rh_producers", JSON.stringify([...used]));
                window.gcRecordEvent("rhythm_producers_count", used.size);
              } catch { }
            }
            if (isFullScoreRun) window.gcRecordEvent("rhythm_full_clears", 1);
            if (hits.miss === 0 && notes.length >= 40) window.gcRecordEvent("rhythm_fc_clears", 1);
            if (difficulty === "hard" && finAcc >= 85) window.gcRecordEvent("rhythm_hard_clears", 1);
            if (difficulty === "hard" && scrollMul >= 1.8 && finAcc >= 80) window.gcRecordEvent("rhythm_hard_hispeed", 1);
            if (difficulty === "hard" && finAcc >= 95 && hits.miss === 0) window.gcRecordEvent("rhythm_hard_s", 1);
            if (difficulty === "hard" && finAcc >= 99 && hits.miss === 0) window.gcRecordEvent("rhythm_hard_ss", 1);
          }
          setTimeout(refreshArcadeAchPanel, 450);
          updateHud();
          playTone(784, 0.12, "triangle", 0.16);
          setTimeout(() => playTone(1046.5, 0.24, "triangle", 0.16), 130);
        }
      }

      // Popups (with FAST / SLOW ms micro-readout)
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      for (let i = popups.length - 1; i >= 0; i--) {
        const p = popups[i];
        const px = p.lane * laneW + laneW / 2;
        const py = JUDGE_Y - 38 - (1 - p.life) * 28;
        ctx.globalAlpha = p.life;
        ctx.fillStyle = p.color;
        ctx.font = "900 15.5px 'Microsoft YaHei', sans-serif";
        ctx.fillText(p.text, px, py);
        if (p.sub) {
          ctx.font = "700 10.5px 'Microsoft YaHei', sans-serif";
          ctx.fillStyle = p.sub.startsWith("FAST") ? "#67e8f9" : "#fda4af";
          ctx.fillText(p.sub, px, py + 14);
        }
        ctx.globalAlpha = 1;
        p.life -= 0.04;
        if (p.life <= 0) popups.splice(i, 1);
      }

      if (!started || finished) {
        ctx.fillStyle = "rgba(6,9,22,0.78)";
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = "#ffffff";
        ctx.font = "900 24px 'Microsoft YaHei', sans-serif";
        if (decodingMsg) {
          ctx.fillText("🎵 正在分析歌曲节拍...", W / 2, H / 2 - 14);
          ctx.fillStyle = "#38bdf8";
          ctx.font = "600 13px 'Microsoft YaHei', sans-serif";
          ctx.fillText(decodingMsg, W / 2, H / 2 + 20);
        } else if (finished) {
          const acc = computeOsuAccuracy();
          const rank = acc >= 99.9 && hits.miss === 0 ? "SS ✦"
            : (acc >= 95 && hits.miss === 0 ? "S ★"
              : (acc >= 90 ? "A" : (acc >= 80 ? "B" : (acc >= 70 ? "C" : "D"))));
          const avgErr = errCount > 0 ? Math.round(errSumMs / errCount) : 0;
          ctx.fillText(`演奏完成！评级 ${rank} · 准确率 ${acc.toFixed(2)}%`, W / 2, H / 2 - 44);
          ctx.fillStyle = "#fde047";
          ctx.font = "900 28px 'Microsoft YaHei', sans-serif";
          ctx.fillText(`${score.toLocaleString()} 分 · MAX COMBO ${maxCombo}`, W / 2, H / 2 - 4);
          ctx.fillStyle = "#cbd5e1";
          ctx.font = "700 12.5px 'Microsoft YaHei', sans-serif";
          ctx.fillText(`MAX ${hits.max} · 300 ${hits.perfect} · 200 ${hits.great} · 100 ${hits.good} · 50 ${hits.bad} · MISS ${hits.miss}`, W / 2, H / 2 + 32);
          ctx.fillStyle = "#94a3b8";
          ctx.font = "600 12px 'Microsoft YaHei', sans-serif";
          ctx.fillText(`手速体检：${avgErr >= 0 ? "+" : ""}${avgErr}ms（${Math.abs(avgErr) <= 10 ? "人形节拍器本器！" : (avgErr > 0 ? "慢了半拍，上方微调 + 延迟校准追上节奏" : "激动抢拍啦，上方微调 − 延迟校准稳一稳")}）`, W / 2, H / 2 + 56);
        } else {
          ctx.fillText("🎵 深夜四轨打歌房 · 准备开演！", W / 2, H / 2 - 30);
          ctx.fillStyle = "#cbd5e1";
          ctx.font = "600 13px 'Microsoft YaHei', sans-serif";
          ctx.fillText("挑一首心头好，和虚拟歌姬一起踩着鼓点狂飙连击吧 ✨", W / 2, H / 2 + 6);
          ctx.fillStyle = "#94a3b8";
          ctx.font = "600 12.5px 'Microsoft YaHei', sans-serif";
          ctx.fillText("左手 D · F，右手 J · K — 开着中文输入法也能丝滑起飞", W / 2, H / 2 + 32);
        }
      }
    }

    const LANE_CODES = ["KeyD", "KeyF", "KeyJ", "KeyK"];
    const onKeyDown = (e) => {
      if (!isArcadeOpen() || rt.activeTab !== "rhythm" || isTypingInField()) return;
      if (e.repeat) return;
      let idx = LANE_CODES.indexOf(e.code);
      if (idx < 0) idx = LANE_KEYS.indexOf((e.key || "").toLowerCase());
      if (idx >= 0) { e.preventDefault(); hitLane(idx); }
    };
    window.addEventListener("keydown", onKeyDown);
    window.saRefreshMusicLibrary = (autoSelectTrackId) => {
      refreshMusicLibrary(autoSelectTrackId);
    };
    addCleanup(() => {
      stopScheduler();
      window.removeEventListener("keydown", onKeyDown);
      cancelAnimationFrame(rafId);
      window.saRefreshMusicLibrary = null;
    });

    const togLibBtn = document.getElementById("saRhToggleLib");
    const togVocBtn = document.getElementById("saRhToggleVocal");
    const clsLibBtn = document.getElementById("saRhCloseLib");
    const clsVocBtn = document.getElementById("saRhCloseVocal");
    const saveCurBtn = document.getElementById("saRhSaveCurrentBtn");
    if (togLibBtn) togLibBtn.addEventListener("click", () => setDrawer("library"));
    if (togVocBtn) togVocBtn.addEventListener("click", () => setDrawer("vocal"));
    if (clsLibBtn) clsLibBtn.addEventListener("click", () => setDrawer(""));
    if (clsVocBtn) clsVocBtn.addEventListener("click", () => setDrawer(""));
    if (saveCurBtn) saveCurBtn.addEventListener("click", () => saveCurrentTrackToLibrary());

    const libTabsEl = document.getElementById("saRhLibTabs");
    if (libTabsEl) {
      libTabsEl.querySelectorAll("button[data-ltab]").forEach((b) => {
        b.addEventListener("click", () => switchLibTab(b.dataset.ltab));
      });
    }
    const libSearchInp = document.getElementById("saRhLibSearch");
    if (libSearchInp) libSearchInp.addEventListener("input", (e) => { libFilter = e.target.value || ""; renderLibraryList(); });
    const libFavBtn = document.getElementById("saRhLibFavOnly");
    if (libFavBtn) {
      libFavBtn.addEventListener("click", () => {
        libFavOnly = !libFavOnly;
        libFavBtn.classList.toggle("fav", libFavOnly);
        libFavBtn.textContent = libFavOnly ? "★ 仅看收藏" : "☆ 仅看收藏";
        renderLibraryList();
      });
    }
    const libRefBtn = document.getElementById("saRhLibRefresh");
    if (libRefBtn) libRefBtn.addEventListener("click", () => refreshMusicLibrary());
    const libGoAiBtn = document.getElementById("saRhLibGoAi");
    if (libGoAiBtn) libGoAiBtn.addEventListener("click", () => switchLibTab("search"));

    const arrModeSel = document.getElementById("saRhArrangeMode");
    if (arrModeSel) arrModeSel.addEventListener("change", (e) => { arrangeMode = e.target.value || "auto"; arrModeSel.blur(); });

    const genBtn = document.getElementById("saRhGenTrack");
    if (genBtn) genBtn.addEventListener("click", () => {
      const fresh = generateRandomAnimeTrack();
      TRACKS.push(fresh);
      trackIdx = TRACKS.length - 1;
      sourceMode = "synth";
      activeLibraryTrackId = null;
      prevVocalMidi = 0;
      renderBuiltinList();
      setDrawer("");
      refreshVocalBarLabels();
      updateNowBar();
      startTrack();
      if (typeof toast === "function") {
        const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
        toast(`已随机创作新曲：${fresh.name}${synthStyle === "vocal" ? `（${vp.short} 演唱）` : ""}，可点「💾 存曲库」永久保存`);
      }
    });

    const vStyleSw = document.getElementById("saRhSynthStyleSwitch");
    if (vStyleSw) {
      vStyleSw.querySelectorAll("button[data-vstyle]").forEach((btn) => {
        btn.addEventListener("click", () => {
          syncSynthStyleUi(btn.dataset.vstyle, true);
          if (activeLibraryTrackId && customSong && customSong.pureScore) {
            customSong.pureScore.is_instrumental = (synthStyle !== "vocal");
          }
          updateNowBar();
          if (started && !finished && customSong) {
            startTrack();
          } else if (synthStyle === "vocal" && !started) {
            previewSelectedVoice();
          }
        });
      });
    }
    const vSel = document.getElementById("saRhVoice");
    if (vSel) vSel.addEventListener("change", (e) => {
      voiceId = VOCAL_PROFILES[e.target.value] ? e.target.value : "miku_classic";
      try { localStorage.setItem("gc_sa_rhythm_voice", voiceId); } catch { }
      vSel.blur();
      updateNowBar();
      if (!started) previewSelectedVoice();
    });
    const pSel = document.getElementById("saRhProducer");
    if (pSel) pSel.addEventListener("change", (e) => {
      producerId = PRODUCER_PROFILES[e.target.value] ? e.target.value : "mitchie_m";
      try { localStorage.setItem("gc_sa_rhythm_producer", producerId); } catch { }
      pSel.blur();
      refreshVocalBarLabels();
      updateNowBar();
      if (!started) previewSelectedVoice();
    });
    const liSel = document.getElementById("saRhLeadInst");
    if (liSel) liSel.addEventListener("change", (e) => {
      leadInstId = LEAD_INST_PROFILES[e.target.value] ? e.target.value : "piano";
      try { localStorage.setItem("gc_sa_rhythm_lead_inst", leadInstId); } catch { }
      liSel.blur();
      refreshVocalBarLabels();
      updateNowBar();
      if (started && !finished && activePureScore) startTrack();
    });
    const vPrevBtn = document.getElementById("saRhPreviewVoice");
    if (vPrevBtn) vPrevBtn.addEventListener("click", () => previewSelectedVoice());
    const diffSel = document.getElementById("saRhDiff");
    if (diffSel) diffSel.addEventListener("change", (e) => {
      difficulty = e.target.value || "normal";
      try { localStorage.setItem("gc_sa_rhythm_diff", difficulty); } catch { }
      diffSel.blur();
      if (customSong && sourceMode !== "synth") {
        const usePure = Boolean(customSong.isPureOnly || synthStyle === "vocal");
        if (usePure && customSong.pureScore && GCV.buildChartFromScore) {
          const ch = GCV.buildChartFromScore(customSong.pureScore, difficulty);
          customSong.noteCount = ch.notes.length;
        } else if (customSong.buffer) {
          const ch = analyzeAudioAndBuildChart(customSong.buffer, difficulty);
          customSong.noteCount = ch.notes.length;
        }
        updateNowBar();
      }
      if (started && !finished) startTrack();
    });
    const hiSpdSel = document.getElementById("saRhHiSpeed");
    if (hiSpdSel) hiSpdSel.addEventListener("change", (e) => {
      scrollMul = Math.max(0.7, Math.min(2.2, Number(e.target.value || 1.0)));
      try { localStorage.setItem("gc_sa_rhythm_hispeed", String(scrollMul)); } catch { }
      hiSpdSel.blur();
    });
    const updateOffsetUi = () => {
      const el = document.getElementById("saRhOffVal");
      if (el) el.textContent = `${audioOffsetMs >= 0 ? "+" : ""}${audioOffsetMs}ms`;
      try { localStorage.setItem("gc_sa_rhythm_offset_ms", String(audioOffsetMs)); } catch { }
    };
    const offDec = document.getElementById("saRhOffDec");
    const offInc = document.getElementById("saRhOffInc");
    const offVal = document.getElementById("saRhOffVal");
    if (offDec) offDec.addEventListener("click", () => { audioOffsetMs = Math.max(-150, audioOffsetMs - 5); updateOffsetUi(); });
    if (offInc) offInc.addEventListener("click", () => { audioOffsetMs = Math.min(150, audioOffsetMs + 5); updateOffsetUi(); });
    if (offVal) offVal.addEventListener("click", () => { audioOffsetMs = 0; updateOffsetUi(); });

    const localFileInp = document.getElementById("saRhLocalFile");
    if (localFileInp) {
      localFileInp.addEventListener("change", () => {
        const f = localFileInp.files && localFileInp.files[0];
        if (!f) return;
        sourceMode = "local";
        refreshVocalBarLabels();
        loadLocalAudioFile(f);
      });
    }
    const qInp = document.getElementById("saRhSongQuery");
    const qBtn = document.getElementById("saRhSearchBtn");
    const aiArrBtn = document.getElementById("saRhAiArrangeBtn");
    if (qBtn) qBtn.addEventListener("click", () => runSongSearch());
    if (aiArrBtn) aiArrBtn.addEventListener("click", () => runAiFullArrange());
    if (qInp) qInp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runSongSearch(); } });
    stage.querySelectorAll(".sa-rh-chip:not(.sa-rh-midi-chip)").forEach((c) => {
      c.addEventListener("click", () => runSongSearch(c.dataset.sq || ""));
    });
    const mInp = document.getElementById("saRhMidiQuery");
    const mBtn = document.getElementById("saRhMidiSearchBtn");
    if (mBtn) mBtn.addEventListener("click", () => runMidiSearch());
    if (mInp) mInp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runMidiSearch(); } });
    stage.querySelectorAll(".sa-rh-midi-chip").forEach((c) => {
      c.addEventListener("click", () => runMidiSearch(c.dataset.mq || ""));
    });

    const volInp = document.getElementById("saRhVol");
    if (volInp) volInp.addEventListener("input", (e) => {
      volume = Math.max(0, Math.min(1, Number(e.target.value || 0) / 100));
      if (volume > 0.01) muted = false;
      try { localStorage.setItem("gc_sa_rhythm_vol", String(volume)); } catch { }
      applyVolume();
      setEqPlaying(started && !finished);
    });
    const muteBtn = document.getElementById("saRhMute");
    if (muteBtn) muteBtn.addEventListener("click", () => {
      muted = !muted;
      applyVolume();
      setEqPlaying(started && !finished);
    });
    document.getElementById("saRhStart").addEventListener("click", () => startTrack());
    document.getElementById("saRhStop").addEventListener("click", () => stopTrack());
    stage.querySelectorAll(".sa-rhythm-key").forEach((b) => {
      b.addEventListener("pointerdown", () => hitLane(Number(b.dataset.lane)));
    });
    refreshVocalBarLabels();
    updateNowBar();
    renderBuiltinList();
    refreshMusicLibrary();
    rafId = requestAnimationFrame(frame);
  }

  /* ---------- Public Arcade Opener & Switcher ---------- */
  window.saSwitchGame = (tabId) => {
    stopActiveGame();
    renderShell(tabId);
    if (tabId === "quiz") mountQuizGame();
    else if (tabId === "snake") mountSnakeGame();
    else if (tabId === "breakout") mountBreakoutGame();
    else if (tabId === "rhythm") mountRhythmGame();
  };

  window.openSecretArcade = (initialTab = "quiz", discoveryMsg = "") => {
    const firstTime = localStorage.getItem(UNLOCK_KEY) !== "1";
    revealMascotShortcut();
    if (window.gcRecordEvent) window.gcRecordEvent("arcade_plays", 1);
    if (typeof window.openModal === "function") window.openModal("secretArcadeModal");
    const sub = document.getElementById("saHeaderSub");
    if (sub && discoveryMsg) sub.textContent = discoveryMsg;
    if (firstTime && window.triggerAchievementUnlock) {
      window.triggerAchievementUnlock("发现秘密街机厅！", discoveryMsg || "已永久解锁看板娘快捷入口 🕹", "🕹", "SECRET EASTER EGG");
    } else if (window.playAnimeSfx) {
      window.playAnimeSfx("gacha_tick");
    }
    window.saSwitchGame(initialTab);
  };

  /* ---------- 4 Discreet Hidden Easter-Egg Triggers ---------- */
  function bindEasterEggTriggers() {
    if (localStorage.getItem(UNLOCK_KEY) === "1") revealMascotShortcut();

    // Observe modal close so RAF/listeners ALWAYS stop cleanly (Esc / ✕ / backdrop click)
    const modalEl = document.getElementById("secretArcadeModal");
    if (modalEl && typeof MutationObserver !== "undefined") {
      const obs = new MutationObserver(() => {
        if (!modalEl.classList.contains("open")) stopActiveGame();
      });
      obs.observe(modalEl, { attributes: true, attributeFilter: ["class"] });
    }

    // Trigger 1: Konami Code (↑ ↑ ↓ ↓ ← → ← → B A) — ignored inside inputs/modals
    const KONAMI = ["arrowup", "arrowup", "arrowdown", "arrowdown", "arrowleft", "arrowright", "arrowleft", "arrowright", "b", "a"];
    let kPos = 0;
    document.addEventListener("keydown", (e) => {
      if (isArcadeOpen()) return;
      const tag = (document.activeElement && document.activeElement.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const k = e.key.toLowerCase();
      if (k === KONAMI[kPos]) {
        kPos += 1;
        if (kPos === KONAMI.length) {
          kPos = 0;
          window.openSecretArcade("quiz", "经典科乐美秘籍 ↑↑↓↓←→←→BA 生效！");
        }
      } else {
        kPos = (k === KONAMI[0]) ? 1 : 0;
      }
    });

    // Trigger 2: Click top-left GC brand logo 5x rapidly
    const logo = document.querySelector(".brand-logo");
    if (logo) {
      let logoClicks = 0, logoTimer = null;
      logo.style.cursor = "pointer";
      logo.addEventListener("click", () => {
        logoClicks += 1;
        clearTimeout(logoTimer);
        if (logoClicks >= 3 && logoClicks < 5) {
          logo.style.transform = `scale(${1 + logoClicks * 0.04}) rotate(${(logoClicks % 2 ? 1 : -1) * 6}deg)`;
          setTimeout(() => { logo.style.transform = ""; }, 180);
        }
        if (logoClicks >= 5) {
          logoClicks = 0;
          window.openSecretArcade("quiz", "连点 Logo 5 次触发隐藏密室！");
          return;
        }
        logoTimer = setTimeout(() => { logoClicks = 0; }, 2200);
      });
    }

    // Trigger 3: Double-click Dashboard Heatmap heading → opens Heatmap Snake directly!
    document.addEventListener("dblclick", (e) => {
      const h3 = e.target && e.target.closest ? e.target.closest("#view-dashboard h3") : null;
      if (h3 && /热力图/.test(h3.textContent || "")) {
        window.openSecretArcade("snake", "双击年度热力图唤醒了隐藏的「热力图贪吃蛇」！");
      }
    });

    // Trigger 4: Rapidly poke Mascot 8 times → she reveals the secret arcade!
    let mascotPokes = 0, mascotResetTm = null;
    document.addEventListener("click", (e) => {
      const hit = e.target && e.target.closest ? e.target.closest("#gcMascotAvatarBtn, .gc-mascot-bubble-actions button") : null;
      if (!hit) return;
      if (hit.id === "btnMascotSecretArcade") return;
      if (hit.matches("#gcMascotAvatarBtn") || /换一句/.test(hit.textContent || "")) {
        mascotPokes += 1;
        clearTimeout(mascotResetTm);
        if (mascotPokes === 6 && typeof toast === "function") {
          toast("星璃：唔…再戳下去我就要带你去秘密房间了哦 👀");
        }
        if (mascotPokes >= 8) {
          mascotPokes = 0;
          window.openSecretArcade("rhythm", "被你连戳 8 次，星璃悄悄打开了她的秘密街机厅！");
          return;
        }
        mascotResetTm = setTimeout(() => { mascotPokes = 0; }, 5500);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", bindEasterEggTriggers);
})();
