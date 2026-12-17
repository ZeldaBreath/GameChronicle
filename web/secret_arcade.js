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
  }

  function isTypingInField() {
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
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
      <div id="saStage"></div>
    `;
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
    let food = null, score = 0, running = false, paused = false, gameOver = false;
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
          best = saveBestScore("snake", score);
          updateHud();
          playTone(170, 0.25, "sawtooth", 0.14);
        } else {
          snake.unshift(head);
          if (food && head.x === food.x && head.y === food.y) {
            const pts = food.kind === "trophy" ? 300 : (food.kind === "star" ? 150 : 50);
            score += pts;
            best = saveBestScore("snake", score);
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
      const k = e.key.toLowerCase();
      if (["arrowup", "arrowdown", "arrowleft", "arrowright", "w", "a", "s", "d", " "].includes(k)) e.preventDefault();
      if (k === " ") {
        if (!running && !gameOver) resetGame();
        else if (gameOver) resetGame();
        else paused = !paused;
        return;
      }
      if (!running && !gameOver) resetGame();
      if (k === "arrowup" || k === "w") queueDir(0, -1);
      else if (k === "arrowdown" || k === "s") queueDir(0, 1);
      else if (k === "arrowleft" || k === "a") queueDir(-1, 0);
      else if (k === "arrowright" || k === "d") queueDir(1, 0);
    };
    window.addEventListener("keydown", onKey);
    addCleanup(() => { window.removeEventListener("keydown", onKey); cancelAnimationFrame(rafId); });

    document.getElementById("saSnStart").addEventListener("click", resetGame);
    document.getElementById("saSnPause").addEventListener("click", () => { if (running) paused = !paused; });
    stage.querySelectorAll(".sa-dpad button").forEach((b) => {
      b.addEventListener("click", () => {
        if (!running) resetGame();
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
    let score = 0, lives = 3, level = 1, running = false, cleared = false, gameOver = false;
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
      cleared = false; gameOver = false; running = true;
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
    const W = 460, H = 390, JUDGE_Y = 330, LANES = 4;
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

    let trackIdx = 0;
    let sourceMode = "synth"; // "synth" | "search" | "local"
    let synthStyle = localStorage.getItem("gc_sa_rhythm_vstyle") || "rhythm"; // "rhythm" | "vocal"
    let voiceId = localStorage.getItem("gc_sa_rhythm_voice") || "miku_classic";
    let difficulty = localStorage.getItem("gc_sa_rhythm_diff") || "normal"; // "easy" | "normal" | "hard"
    let customSong = null; // { title, artist, cover, coverImg, buffer, duration, bpm, noteCount }
    let searchResults = [];
    let searching = false;
    let decodingMsg = "";
    let best = loadBestScores().rhythm || 0;
    let notes = [], score = 0, combo = 0, maxCombo = 0, fever = 0;
    let hits = { perfect: 0, great: 0, miss: 0 };
    let popups = [], laneFlash = [0, 0, 0, 0];
    let started = false, finished = false, rafId = 0;
    let songStartAudioTime = 0, countInSec = 0, beatPulse = 0;
    let activeDuration = 40, activeBpm = 116, activeSpeed = 270;
    let schedTimer = 0, nextStepIdx = 0, nextCountInBeat = 0;
    let masterGain = null, bgmGain = null, sfxGain = null, vocalBus = null, analyser = null, freqData = null, noiseBuf = null;
    let activeAudioSrc = null;
    let prevVocalMidi = 0;
    let genSongSeq = 0;
    let muted = false;
    let volume = Math.max(0, Math.min(1, Number(localStorage.getItem("gc_sa_rhythm_vol") || "0.75") || 0.75));

    const QUICK_SONG_QUERIES = ["初音ミク", "千本桜", "重音テト", "YOASOBI", "周杰伦", "Persona 5", "米津玄师", "Bad Apple", "原神"];
    const DIFF_PRESETS = {
      easy:   { label: "🌱 简单", threshMul: 1.48, minGap: 0.28, laneGap: 0.34, speed: 270, chordMul: 99, maxNotesPerSec: 2.3 },
      normal: { label: "⚡ 标准", threshMul: 0.94, minGap: 0.155, laneGap: 0.22, speed: 340, chordMul: 2.35, maxNotesPerSec: 4.2 },
      hard:   { label: "🔥 困难", threshMul: 0.56, minGap: 0.095, laneGap: 0.15, speed: 410, chordMul: 1.75, maxNotesPerSec: 6.5 },
    };

    const VOCAL_PROFILES = {
      miku_classic: { name: "初音 · Classic (V2/V3)", short: "初音 Classic", formant: 1.24, oct: 0, vibRate: 5.8, vibDepth: 11, breath: 0.045, bright: 1.18, color: "#39c5bb" },
      miku_sweet:   { name: "初音 · Sweet (甜美气声)", short: "初音 Sweet",   formant: 1.32, oct: 0, vibRate: 5.1, vibDepth: 8,  breath: 0.115, bright: 0.92, color: "#f9a8d4" },
      miku_dark:    { name: "初音 · Dark (深邃空灵)",  short: "初音 Dark",    formant: 1.07, oct: -12, vibRate: 4.6, vibDepth: 14, breath: 0.095, bright: 0.74, color: "#818cf8" },
      miku_solid:   { name: "初音 · Solid / NT (力量电子)", short: "初音 Solid", formant: 1.18, oct: 0, vibRate: 6.2, vibDepth: 14, breath: 0.025, bright: 1.42, color: "#22d3ee" },
      miku_vivid:   { name: "初音 · Vivid (元气高音)", short: "初音 Vivid",   formant: 1.35, oct: 0, vibRate: 6.0, vibDepth: 10, breath: 0.040, bright: 1.30, color: "#34d399" },
      miku_soft:    { name: "初音 · Soft (温柔治愈)",  short: "初音 Soft",    formant: 1.22, oct: 0, vibRate: 4.9, vibDepth: 9,  breath: 0.120, bright: 0.80, color: "#93c5fd" },
      teto_utau:    { name: "重音 Teto 风 (UTAU 开源)", short: "重音 Teto",    formant: 1.15, oct: 0, vibRate: 6.6, vibDepth: 18, breath: 0.050, bright: 1.28, color: "#fb7185" },
      luotianyi:    { name: "洛天依风 (国风甜嗓)",     short: "洛天依风",     formant: 1.27, oct: 0, vibRate: 5.3, vibDepth: 12, breath: 0.080, bright: 0.98, color: "#66ccff" },
    };
    if (!VOCAL_PROFILES[voiceId]) voiceId = "miku_classic";

    const VOWEL_FORMANTS = {
      a: [[780, 7.5, 1.0], [1280, 9.5, 0.72], [2750, 12, 0.32]],
      i: [[310, 8.0, 0.95], [2350, 11.5, 0.78], [3150, 13, 0.36]],
      u: [[360, 8.0, 0.95], [960, 9.5, 0.58], [2450, 12, 0.25]],
      e: [[530, 8.0, 0.95], [1960, 10.5, 0.75], [2800, 12, 0.34]],
      o: [[490, 8.0, 0.95], [920, 9.5, 0.65], [2600, 12, 0.28]],
    };
    const SING_SYLLABLES = [
      { v: "i", txt: "ミ" }, { v: "u", txt: "ク" }, { v: "a", txt: "ラ" }, { v: "o", txt: "ノ" },
      { v: "i", txt: "ヒ" }, { v: "a", txt: "カ" }, { v: "i", txt: "リ" }, { v: "e", txt: "セ" },
      { v: "a", txt: "カ" }, { v: "i", txt: "イ" }, { v: "o", txt: "ソ" }, { v: "a", txt: "ラ" },
      { v: "u", txt: "ユ" }, { v: "e", txt: "メ" }, { v: "a", txt: "ハ" }, { v: "e", txt: "ネ" },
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
          <div class="sa-stat"><span>FEVER</span><strong id="saRhFever" style="color:#fbbf24">0%</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saRhBest" style="color:#4ade80">${best}</strong></div>
        </div>
        <div class="row-inline" style="gap:8px;flex-wrap:wrap">
          <select id="saRhDiff" class="input input-sm" style="background:#0f172a;color:#f8fafc;border-color:rgba(148,163,184,0.35)" title="谱面难度（搜歌/本地音频切换立即重新生谱）">
            <option value="easy" ${difficulty === "easy" ? "selected" : ""}>🌱 简单</option>
            <option value="normal" ${difficulty === "normal" ? "selected" : ""}>⚡ 标准</option>
            <option value="hard" ${difficulty === "hard" ? "selected" : ""}>🔥 困难</option>
          </select>
          <div class="sa-rh-audio-box" title="背景音乐音量">
            <span class="sa-rh-eq" id="saRhEq"><span></span><span></span><span></span></span>
            <button type="button" class="sa-rh-mute" id="saRhMute" title="静音 / 取消静音">🔊</button>
            <input type="range" class="sa-rh-vol" id="saRhVol" min="0" max="100" value="${Math.round(volume * 100)}" />
          </div>
          <button type="button" class="sa-btn primary" id="saRhStart">▶ 开始演奏</button>
          <button type="button" class="sa-btn" id="saRhStop" style="display:none">⏹ 停止</button>
        </div>
      </div>

      <div class="sa-rh-mode-row">
        <div class="sa-mode-switch" id="saRhModeSwitch">
          <button type="button" class="active" data-mode="synth">🎹 生成 / 内置曲</button>
          <button type="button" data-mode="search">🔍 搜歌自动生谱</button>
          <button type="button" data-mode="local">📂 本地完整音频</button>
        </div>
        <div id="saRhSynthPicker" class="row-inline" style="gap:6px;flex-wrap:wrap">
          <select id="saRhTrack" class="input input-sm" style="background:#0f172a;color:#f8fafc;border-color:rgba(148,163,184,0.35)">
            ${TRACKS.map((t, i) => `<option value="${i}">${t.name}</option>`).join("")}
          </select>
          <button type="button" class="sa-btn" id="saRhGenTrack" title="随机创作一首全新二次元曲目并生成谱面">🎲 生成新曲</button>
          <button type="button" class="sa-btn" id="saRhDelTrack" style="display:none;border-color:rgba(248,113,113,0.45);color:#fca5a5" title="删除当前选中的随机生成曲目">🗑 删除此曲</button>
        </div>
        <input type="file" id="saRhLocalFile" accept="audio/*,.mp3,.wav,.ogg,.m4a,.flac" style="display:none" />
      </div>

      <div class="sa-rh-vocal-bar" id="saRhVocalBar">
        <div class="row-inline" style="gap:8px;flex-wrap:wrap">
          <div class="sa-mode-switch" id="saRhSynthStyleSwitch">
            <button type="button" class="${synthStyle === "rhythm" ? "active" : ""}" data-vstyle="rhythm" id="saRhStyleBtnRhythm">🥁 节奏器乐</button>
            <button type="button" class="${synthStyle === "vocal" ? "active" : ""}" data-vstyle="vocal" id="saRhStyleBtnVocal">🎤 虚拟歌姬人声</button>
          </div>
          <div id="saRhVoiceControls" class="row-inline" style="gap:6px;flex-wrap:wrap;${synthStyle === "vocal" ? "" : "display:none"}">
            <select id="saRhVoice" class="input input-sm" style="background:#0f172a;color:#f8fafc;border-color:rgba(57,197,187,0.45)" title="选择虚拟歌姬声线（默认初音 Classic，含初音多版本声线与开源 UTAU 风格）">
              ${Object.entries(VOCAL_PROFILES).map(([k, v]) => `<option value="${k}" ${voiceId === k ? "selected" : ""}>${v.name}</option>`).join("")}
            </select>
            <button type="button" class="sa-btn" id="saRhPreviewVoice" style="padding:4px 10px;font-size:12px" title="试听当前虚拟歌姬声线">♪ 试听声线</button>
          </div>
        </div>
        <span class="sa-rh-vocal-tip" id="saRhVocalTip">
          ${synthStyle === "vocal" ? "✨ 共振峰实时人声合成（初音 V2/Sweet/Dark/Solid/Vivid/Soft + UTAU 开源风）" : "切换「🎤 虚拟歌姬人声」可开启初音多版本声线演唱（支持内置/搜歌/本地完整音频翻唱）"}
        </span>
      </div>

      <div class="sa-rh-search-box" id="saRhSearchPanel" style="display:none">
        <div class="sa-rh-search-row">
          <input type="text" id="saRhSongQuery" class="input input-sm" style="flex:1;min-width:200px;background:#0f172a;color:#f8fafc;border-color:rgba(148,163,184,0.35)" placeholder="搜歌名、V家/初音ミク、动漫 OP 或游戏 OST..." />
          <button type="button" class="sa-btn primary" id="saRhSearchBtn">🔍 搜索</button>
        </div>
        <div class="sa-rh-chips">
          ${QUICK_SONG_QUERIES.map((q) => `<button type="button" class="sa-rh-chip" data-sq="${_esc(q)}">${_esc(q)}</button>`).join("")}
        </div>
        <div id="saRhSearchStatus" style="font-size:12px;color:#94a3b8">输入任意中/日/英歌名（含初音未来/V家原曲）搜索，点击歌曲自动分析节拍生谱！</div>
        <div class="sa-rh-results" id="saRhResults"></div>
      </div>

      <div class="sa-canvas-wrap">
        <div class="sa-rh-nowbar" id="saRhNowBar">
          <span>🎵 当前曲目：<strong>${_esc(TRACKS[0].name)}</strong></span>
          <span style="color:#94a3b8">内置合成器原声</span>
        </div>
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
      const sixteenthSec = (60 / bpm) / 4;

      // Adaptive local mean + std peak picking
      const win = Math.max(12, Math.round(fps * 0.34));
      const rawPeaks = [];
      let globalMean = 0;
      for (let f = 0; f < numFrames; f++) globalMean += flux[f];
      globalMean /= numFrames;
      const minAbs = globalMean * 0.45;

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
        const thresh = mean + std * preset.threshMul;
        if (cur >= thresh) {
          const t = f / fps;
          if (t < 0.35 || t > dur - 0.55) continue;
          const strength = (cur - mean) / Math.max(1e-5, std);
          rawPeaks.push({ t, strength, lo: fluxL[f], mi: fluxM[f], hi: fluxH[f] });
        }
      }

      // Softly snap closely aligned peaks to 16th-note grid & enforce human-playable density
      const out = [];
      let lastT = -9;
      let prevLane = 1;
      let laneLastT = [-9, -9, -9, -9];
      let dir = 1;

      for (const pk of rawPeaks) {
        let t = pk.t;
        const nearestGrid = Math.round(t / sixteenthSec) * sixteenthSec;
        if (Math.abs(nearestGrid - t) <= 0.024) t = nearestGrid;
        if (t - lastT < preset.minGap) continue;

        // Band-aware musical lane selection
        const totalB = pk.lo + pk.mi + pk.hi + 1e-6;
        const rLo = pk.lo / totalB;
        const rHi = pk.hi / totalB;
        let lane = prevLane;
        if (rLo > 0.48) {
          lane = prevLane === 0 ? 1 : 0;
        } else if (rHi > 0.45) {
          lane = prevLane === 3 ? 2 : 3;
        } else {
          // Flowing stair/wave motion across 4 lanes
          let nextL = prevLane + dir;
          if (nextL > 3) { dir = -1; nextL = 2; }
          else if (nextL < 0) { dir = 1; nextL = 1; }
          lane = nextL;
        }
        // Prevent single-lane rapid jackhammering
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
        lastT = t;

        // Add satisfying 2-note chord hit on strong chorus/drop peaks
        if (pk.strength >= preset.chordMul && dur > 8) {
          const pairLane = (lane + 2) % LANES;
          if (t - laneLastT[pairLane] >= preset.laneGap) {
            out.push({ lane: pairLane, time: t, judged: false });
            laneLastT[pairLane] = t;
          }
        }
      }

      // Safety fallback if a super-ambient track yielded too few notes: fill steady beat pulse
      if (out.length < Math.max(8, Math.floor(dur * 0.6))) {
        const beatSec = 60 / bpm;
        let t = 0.8, l = 0;
        while (t < dur - 0.8) {
          out.push({ lane: l % LANES, time: t, judged: false });
          l = (l + 1) % LANES;
          t += beatSec;
        }
        out.sort((a, b) => a.time - b.time);
      }

      return { notes: out, bpm, speed: preset.speed };
    }

    /* ---------- Real-Time DSP Melody Pitch Extraction (YIN) + Karaoke Vocal-Suppressor for Vocaloid Covers ---------- */
    function extractVocalMelodyFromAudio(audioBuffer, bpm) {
      const sr = audioBuffer.sampleRate;
      const len = audioBuffer.length;
      const nCh = audioBuffer.numberOfChannels;
      const dec = Math.max(1, Math.round(sr / 11025));
      const dsr = sr / dec;
      const dLen = Math.floor(len / dec);
      if (dLen < 512) return [];

      // Downsample & center-focus vocal band (170Hz - 2200Hz)
      const sig = new Float32Array(dLen);
      if (nCh >= 2) {
        const c0 = audioBuffer.getChannelData(0);
        const c1 = audioBuffer.getChannelData(1);
        for (let i = 0; i < dLen; i++) sig[i] = (c0[i * dec] + c1[i * dec]) * 0.5;
      } else {
        const c0 = audioBuffer.getChannelData(0);
        for (let i = 0; i < dLen; i++) sig[i] = c0[i * dec];
      }
      // Simple 1-pole highpass (~170Hz) & lowpass (~2200Hz) to isolate vocal melody over kick/hats
      const aHp = Math.exp(-2 * Math.PI * 170 / dsr);
      const aLp = Math.exp(-2 * Math.PI * 2200 / dsr);
      let prevX = 0, hpY = 0, lpY = 0;
      let rmsSum = 0;
      for (let i = 0; i < dLen; i++) {
        const x = sig[i];
        hpY = aHp * (hpY + x - prevX);
        prevX = x;
        lpY = aLp * lpY + (1 - aLp) * hpY;
        sig[i] = lpY;
        rmsSum += lpY * lpY;
      }
      const globalRms = Math.sqrt(rmsSum / dLen);
      if (globalRms < 1e-4) return [];

      const stepSec = Math.max(0.11, Math.min(0.24, (60 / Math.max(70, bpm || 120)) / 2));
      const hop = Math.max(256, Math.round(dsr * stepSec));
      const win = 256;
      const minTau = Math.max(8, Math.floor(dsr / 980));   // ~B5
      const maxTau = Math.min(win - 2, Math.ceil(dsr / 170)); // ~F3
      const diff = new Float32Array(maxTau + 1);
      const frames = [];

      for (let pos = 0; pos + win + maxTau < dLen; pos += hop) {
        let e = 0, zcr = 0;
        for (let j = 0; j < win; j++) {
          const v = sig[pos + j];
          e += v * v;
          if (j > 0 && ((v >= 0) !== (sig[pos + j - 1] >= 0))) zcr += 1;
        }
        const rms = Math.sqrt(e / win);
        if (rms < globalRms * 0.42) {
          frames.push({ t: pos / dsr, midi: 0, bright: 0 });
          continue;
        }

        // YIN cumulative mean normalized difference
        diff[0] = 0;
        let runSum = 0;
        let bestTau = 0, bestVal = 1.0;
        for (let tau = 1; tau <= maxTau; tau++) {
          let sum = 0;
          for (let j = 0; j < win; j++) {
            const delta = sig[pos + j] - sig[pos + j + tau];
            sum += delta * delta;
          }
          runSum += sum;
          const cmnd = runSum > 1e-9 ? (sum * tau) / runSum : 1.0;
          diff[tau] = cmnd;
          if (tau >= minTau) {
            if (cmnd < 0.28 && cmnd < bestVal) {
              bestVal = cmnd;
              bestTau = tau;
              // Local valley check
              if (tau > minTau && diff[tau] > diff[tau - 1]) { bestTau = tau - 1; break; }
            } else if (!bestTau && cmnd < bestVal) {
              bestVal = cmnd;
              bestTau = tau;
            }
          }
        }
        if (bestTau >= minTau && bestVal < 0.42) {
          // Parabolic refinement around valley
          let rTau = bestTau;
          if (bestTau > minTau && bestTau < maxTau) {
            const s0 = diff[bestTau - 1], s1 = diff[bestTau], s2 = diff[bestTau + 1];
            const denom = 2 * (2 * s1 - s2 - s0);
            if (Math.abs(denom) > 1e-6) rTau += (s2 - s0) / denom;
          }
          const hz = dsr / Math.max(minTau, rTau);
          let midi = Math.round(69 + 12 * Math.log2(hz / 440));
          while (midi < 60) midi += 12;
          while (midi > 84) midi -= 12;
          frames.push({ t: pos / dsr, midi, bright: zcr / win });
        } else {
          frames.push({ t: pos / dsr, midi: 0, bright: 0 });
        }
      }

      // 3-frame median filter to eliminate isolated pitch spikes
      const smooth = frames.map((f, idx) => {
        if (!f.midi) return 0;
        const a = idx > 0 ? frames[idx - 1].midi : f.midi;
        const b = f.midi;
        const c = idx + 1 < frames.length ? frames[idx + 1].midi : f.midi;
        if (a && c) return [a, b, c].sort((x, y) => x - y)[1];
        return b;
      });

      // Merge adjacent matching notes into singable phrases with vowel mapping
      const vocalNotes = [];
      const VOWELS = ["u", "o", "a", "e", "i"];
      let sylIdx = 0;
      let cur = null;
      for (let i = 0; i < frames.length; i++) {
        const m = smooth[i];
        const t = frames[i].t;
        if (!m) {
          if (cur) { vocalNotes.push(cur); cur = null; }
          continue;
        }
        if (cur && Math.abs(cur.midi - m) <= 1 && (t - cur.time) < 1.35) {
          cur.dur = Math.min(1.5, (t - cur.time) + stepSec * 0.95);
        } else {
          if (cur) vocalNotes.push(cur);
          const vIdx = Math.max(0, Math.min(4, Math.floor((frames[i].bright || 0.12) * 14)));
          const syl = SING_SYLLABLES[sylIdx % SING_SYLLABLES.length];
          sylIdx += 1;
          cur = { time: t, dur: stepSec * 0.95, midi: m, v: VOWELS[vIdx] || syl.v, txt: syl.txt };
        }
      }
      if (cur) vocalNotes.push(cur);
      return vocalNotes;
    }

    function createKaraokeBackingBuffer(ac, audioBuffer) {
      const sr = audioBuffer.sampleRate;
      const len = audioBuffer.length;
      const nCh = audioBuffer.numberOfChannels;
      const out = ac.createBuffer(Math.min(2, nCh), len, sr);
      if (nCh >= 2) {
        const L = audioBuffer.getChannelData(0);
        const R = audioBuffer.getChannelData(1);
        // Check whether track actually has stereo width before subtracting center vocals
        let sideE = 0, midE = 0;
        const step = Math.max(1, Math.floor(len / 8000));
        for (let i = 0; i < len; i += step) {
          const s = L[i] - R[i];
          const m = L[i] + R[i];
          sideE += s * s;
          midE += m * m;
        }
        const stereoRatio = Math.sqrt(sideE / Math.max(1e-9, midE));
        const oL = out.getChannelData(0);
        const oR = out.getChannelData(1);
        const aBass = Math.exp(-2 * Math.PI * 240 / sr);
        let bassLp = 0;
        if (stereoRatio > 0.20) {
          // True Karaoke DSP: preserve center bass (<240Hz) + stereo side instruments while attenuating center lead vocal!
          for (let i = 0; i < len; i++) {
            const mid = (L[i] + R[i]) * 0.5;
            const side = (L[i] - R[i]) * 0.5;
            bassLp = aBass * bassLp + (1 - aBass) * mid;
            const midHi = mid - bassLp;
            const bL = (bassLp * 0.85 + side * 0.92 + midHi * 0.16) * 0.72;
            const bR = (bassLp * 0.85 - side * 0.92 + midHi * 0.16) * 0.72;
            oL[i] = Math.max(-0.98, Math.min(0.98, bL));
            oR[i] = Math.max(-0.98, Math.min(0.98, bR));
          }
        } else {
          // Near-mono source: gently soften overall backing so virtual singer sits clearly on top
          for (let i = 0; i < len; i++) {
            oL[i] = L[i] * 0.42;
            oR[i] = R[i] * 0.42;
          }
        }
      } else {
        const src = audioBuffer.getChannelData(0);
        const dst = out.getChannelData(0);
        for (let i = 0; i < len; i++) dst[i] = src[i] * 0.42;
      }
      return out;
    }

    function ensureCustomVocalPrepared(ac) {
      if (!customSong || !customSong.buffer) return;
      if (!customSong.vocalTrack) {
        customSong.vocalTrack = extractVocalMelodyFromAudio(customSong.buffer, customSong.bpm);
      }
      if (!customSong.backingBuffer && ac) {
        customSong.backingBuffer = createKaraokeBackingBuffer(ac, customSong.buffer);
      }
    }

    function refreshVocalBarLabels() {
      const btnR = document.getElementById("saRhStyleBtnRhythm");
      const btnV = document.getElementById("saRhStyleBtnVocal");
      const tip = document.getElementById("saRhVocalTip");
      const isCustom = sourceMode === "search" || sourceMode === "local";
      if (btnR) btnR.textContent = isCustom ? "🎧 原唱原曲" : "🥁 节奏器乐";
      if (btnV) btnV.textContent = isCustom ? "🎤 虚拟歌姬翻唱" : "🎤 虚拟歌姬人声";
      if (tip) {
        if (isCustom) {
          tip.textContent = synthStyle === "vocal"
            ? "✨ 实时提取主旋律 + 原曲消音伴奏，由所选初音/UTAU声线翻唱（本地完整音频支持全曲翻唱！）"
            : "切换「🎤 虚拟歌姬翻唱」可将搜到的曲目或本地完整歌曲转为初音多声线翻唱版";
        } else {
          tip.textContent = synthStyle === "vocal"
            ? "✨ 共振峰实时人声合成（初音 V2/Sweet/Dark/Solid/Vivid/Soft + UTAU 开源风）"
            : "切换「🎤 虚拟歌姬人声」可开启初音多版本声线演唱（支持内置/搜歌/本地完整音频翻唱）";
        }
      }
    }

    function syncTrackSelect() {
      const sel = document.getElementById("saRhTrack");
      const delBtn = document.getElementById("saRhDelTrack");
      trackIdx = Math.max(0, Math.min(TRACKS.length - 1, trackIdx));
      if (sel) {
        sel.innerHTML = TRACKS.map((t, i) => `<option value="${i}" ${i === trackIdx ? "selected" : ""}>${_esc(t.name)}</option>`).join("");
        sel.value = String(trackIdx);
      }
      if (delBtn) {
        delBtn.style.display = (TRACKS[trackIdx] && TRACKS[trackIdx].removable) ? "inline-flex" : "none";
      }
    }

    function updateNowBar() {
      const bar = document.getElementById("saRhNowBar");
      if (!bar) return;
      if (decodingMsg) {
        bar.innerHTML = `<span>⏳ <strong>${_esc(decodingMsg)}</strong></span><span style="color:#38bdf8">AI 节拍分析中</span>`;
        return;
      }
      if (sourceMode === "synth" || !customSong) {
        const tr = TRACKS[trackIdx];
        const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
        const modeBadge = synthStyle === "vocal"
          ? `<span style="color:${vp.color};font-weight:700">🎤 ${_esc(vp.short)} 演唱</span>`
          : `<span style="color:#94a3b8">🥁 节奏器乐原声</span>`;
        bar.innerHTML = `<span>🎵 当前曲目：<strong>${_esc(tr.name)}</strong></span><span>${modeBadge} · ${DIFF_PRESETS[difficulty]?.label || "标准"}</span>`;
      } else {
        const durTxt = `${Math.round(customSong.duration)}s`;
        const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
        const coverTag = synthStyle === "vocal"
          ? `<span style="color:${vp.color};font-weight:700">🎤 ${_esc(vp.short)} 翻唱</span>`
          : `<span style="color:#94a3b8">🎧 原唱</span>`;
        const swapBtn = sourceMode === "search"
          ? `<button type="button" class="sa-rh-chip" id="saRhToggleSearch" style="padding:2px 8px;font-size:11px">🔍 换歌</button>`
          : "";
        bar.innerHTML = `
          <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
            🎵 <strong>${_esc(customSong.title)}</strong>${customSong.artist ? ` · ${_esc(customSong.artist)}` : ""}
          </span>
          <span class="row-inline" style="gap:8px;white-space:nowrap">
            ${coverTag}
            <span style="color:#38bdf8">${customSong.bpm} BPM · ${customSong.noteCount} 音符 · ${durTxt}</span>
            ${swapBtn}
          </span>
        `;
        const tog = document.getElementById("saRhToggleSearch");
        if (tog) {
          tog.addEventListener("click", () => {
            const sp = document.getElementById("saRhSearchPanel");
            if (sp) sp.style.display = sp.style.display === "none" ? "flex" : "none";
          });
        }
      }
    }

    function renderSearchResults() {
      const box = document.getElementById("saRhResults");
      if (!box) return;
      if (!searchResults.length) { box.innerHTML = ""; return; }
      box.innerHTML = searchResults.map((s, idx) => {
        const isAct = customSong && customSong.previewUrl && customSong.previewUrl === s.preview_url;
        return `
          <button type="button" class="sa-rh-song-card ${isAct ? "active" : ""}" data-sidx="${idx}">
            ${s.cover ? `<img class="sa-rh-song-cov" src="${_esc(s.cover)}" referrerpolicy="no-referrer" alt="" />` : `<div class="sa-rh-song-cov" style="display:grid;place-items:center">🎵</div>`}
            <div class="sa-rh-song-meta">
              <div class="sa-rh-song-title">${_esc(s.title)}</div>
              <div class="sa-rh-song-sub">${_esc(s.artist || "未知歌手")} · ${_esc(s.source || "试听 30s")}</div>
            </div>
          </button>
        `;
      }).join("");
      box.querySelectorAll(".sa-rh-song-card").forEach((btn) => {
        btn.addEventListener("click", () => {
          const item = searchResults[Number(btn.dataset.sidx)];
          if (item) loadAndPlayOnlineSong(item);
        });
      });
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
            ? `找到 ${searchResults.length} 首可玩曲目（30s 高潮片段），点击任意一首自动分析节拍生谱！完整版可点上方「本地完整音频」。`
            : `未找到「${q}」的可播放曲目，试试换原名或歌手名（如 YOASOBI / 周杰伦 / Persona 5）。`;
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
          duration: audioBuf.duration,
          bpm: chart.bpm,
          noteCount: chart.notes.length,
        };
        sourceMode = "search";
        decodingMsg = "";
        // Auto-collapse search results panel when playback begins so the full 4-lane highway stays 100% visible!
        const sp = document.getElementById("saRhSearchPanel");
        if (sp) sp.style.display = "none";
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
      decodingMsg = `正在解码本地音频《${baseTitle}》并自动生成完整谱面...`;
      updateNowBar();
      try {
        const ac = await ensureRhythmAudio();
        const arrBuf = await file.arrayBuffer();
        const audioBuf = await ac.decodeAudioData(arrBuf.slice(0));
        const chart = analyzeAudioAndBuildChart(audioBuf, difficulty);
        customSong = {
          title: baseTitle,
          artist: "本地完整曲目",
          cover: "",
          coverImg: null,
          previewUrl: "",
          buffer: audioBuf,
          duration: audioBuf.duration,
          bpm: chart.bpm,
          noteCount: chart.notes.length,
        };
        sourceMode = "local";
        decodingMsg = "";
        refreshVocalBarLabels();
        updateNowBar();
        startTrack();
      } catch (e) {
        decodingMsg = "";
        updateNowBar();
        if (typeof toast === "function") toast("解析本地音频失败：" + e.message, true);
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

    /* ---------- Real-time 3-Formant Virtual Singer (Vocaloid / Miku Style) Synthesizer ---------- */
    function schedVocalNote(ac, at, midi, dur, profileKey, vowelKey = "a", glideFromMidi = 0) {
      if (!vocalBus || !midi) return;
      const vp = VOCAL_PROFILES[profileKey] || VOCAL_PROFILES.miku_classic;
      let targetMidi = midi + (vp.oct || 0);
      if (targetMidi > 88) targetMidi -= 12;
      if (targetMidi < 55) targetMidi += 12;
      const freq = midiToHz(targetMidi);
      const startFreq = (glideFromMidi && Math.abs(glideFromMidi - targetMidi) <= 9)
        ? midiToHz(glideFromMidi)
        : freq * 0.985;

      // Glottal source: double-tracked detuned sawtooth + warm fundamental sine
      const osc1 = ac.createOscillator();
      const osc2 = ac.createOscillator();
      const sub = ac.createOscillator();
      osc1.type = "sawtooth";
      osc2.type = "sawtooth";
      sub.type = "sine";
      osc1.frequency.setValueAtTime(startFreq, at);
      osc1.frequency.exponentialRampToValueAtTime(freq, at + 0.032);
      osc2.frequency.setValueAtTime(startFreq * 1.0035, at);
      osc2.frequency.exponentialRampToValueAtTime(freq * 1.0035, at + 0.032);
      sub.frequency.setValueAtTime(freq, at);

      // Delayed vibrato LFO for natural singing expression
      const lfo = ac.createOscillator();
      const lfoG = ac.createGain();
      lfo.type = "sine";
      lfo.frequency.setValueAtTime(vp.vibRate, at);
      lfoG.gain.setValueAtTime(0.0001, at);
      lfoG.gain.linearRampToValueAtTime(vp.vibDepth, at + Math.min(0.14, dur * 0.55));
      lfo.connect(lfoG);
      lfoG.connect(osc1.detune);
      lfoG.connect(osc2.detune);

      const srcMix = ac.createGain();
      const g1 = ac.createGain(); g1.gain.value = 0.52;
      const g2 = ac.createGain(); g2.gain.value = 0.34;
      const gSub = ac.createGain(); gSub.gain.value = 0.28;
      osc1.connect(g1); g1.connect(srcMix);
      osc2.connect(g2); g2.connect(srcMix);
      sub.connect(gSub); gSub.connect(srcMix);

      // Soft syllable breath / consonant burst for vocal clarity
      if (noiseBuf) {
        const br = ac.createBufferSource();
        br.buffer = noiseBuf;
        br.loop = true;
        const brFlt = ac.createBiquadFilter();
        brFlt.type = "bandpass";
        brFlt.frequency.setValueAtTime(3400 * vp.bright, at);
        brFlt.Q.value = 1.6;
        const brG = ac.createGain();
        brG.gain.setValueAtTime(0.0001, at);
        brG.gain.linearRampToValueAtTime(vp.breath * 1.5, at + 0.012);
        brG.gain.exponentialRampToValueAtTime(Math.max(0.001, vp.breath * 0.45), at + 0.045);
        brG.gain.exponentialRampToValueAtTime(0.0001, at + dur);
        br.connect(brFlt); brFlt.connect(brG); brG.connect(srcMix);
        br.start(at); br.stop(at + dur + 0.04);
      }

      // 3-Band Parallel Vowel Formant Resonator Bank
      const formants = VOWEL_FORMANTS[vowelKey] || VOWEL_FORMANTS.a;
      const formantOut = ac.createGain();
      for (const [fHz, q, amp] of formants) {
        const bp = ac.createBiquadFilter();
        bp.type = "bandpass";
        bp.frequency.setValueAtTime(Math.min(7200, fHz * vp.formant), at);
        bp.Q.value = q;
        const fg = ac.createGain();
        fg.gain.value = amp;
        srcMix.connect(bp); bp.connect(fg); fg.connect(formantOut);
      }

      // Presence air shelf for bright Miku/NT sheen
      const shelf = ac.createBiquadFilter();
      shelf.type = "highshelf";
      shelf.frequency.setValueAtTime(2800, at);
      shelf.gain.setValueAtTime((vp.bright - 1.0) * 9, at);

      // Expressive vocal ADSR envelope
      const env = ac.createGain();
      const atk = Math.min(0.032, dur * 0.22);
      const rel = Math.min(0.08, dur * 0.28);
      env.gain.setValueAtTime(0.0001, at);
      env.gain.linearRampToValueAtTime(0.46, at + atk);
      env.gain.setValueAtTime(0.40, Math.max(at + atk, at + dur - rel));
      env.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.035);

      formantOut.connect(shelf);
      shelf.connect(env);
      env.connect(vocalBus);

      osc1.start(at); osc2.start(at); sub.start(at); lfo.start(at);
      const stopT = at + dur + 0.05;
      osc1.stop(stopT); osc2.stop(stopT); sub.stop(stopT); lfo.stop(stopT);
    }

    async function previewSelectedVoice() {
      const ac = await ensureRhythmAudio();
      if (!ac) return;
      const now = ac.currentTime + 0.03;
      const phrase = [
        [76, "i", 0.21],
        [79, "u", 0.21],
        [81, "a", 0.22],
        [84, "a", 0.44],
      ];
      let t = now, prev = 0;
      for (const [m, v, d] of phrase) {
        schedVocalNote(ac, t, m, d, voiceId, v, prev);
        prev = m;
        t += d * 0.92;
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

      // 1. Melody lead (Instrumental Synth OR Virtual Singer Vocaloid Formant Mode!)
      const leadMidi = tr.lead[mod64];
      if (leadMidi) {
        // Extend duration when followed by a rest for lyrical phrasing
        const nextRest = tr.lead[(mod64 + 1) % 64] === 0;
        const noteDur = nextRest ? stepSec * 1.88 : stepSec * 0.94;
        if (synthStyle === "vocal") {
          const syl = getStepSyllable(tr, mod64);
          schedVocalNote(ac, at, leadMidi, noteDur, voiceId, syl.v, prevVocalMidi);
          prevVocalMidi = leadMidi;
        } else {
          schedLead(ac, at, leadMidi, noteDur, tr);
        }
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

    function updateHud() {
      const s = document.getElementById("saRhScore");
      const c = document.getElementById("saRhCombo");
      const f = document.getElementById("saRhFever");
      const b = document.getElementById("saRhBest");
      if (s) s.textContent = String(score);
      if (c) c.textContent = String(combo);
      if (f) f.textContent = fever >= 100 ? "MAX ×2!" : `${Math.round(fever)}%`;
      if (b) b.textContent = String(best);
    }

    function generateChart(tr) {
      // Build note chart directly from the track's composed lead melody & rhythmic accents!
      const stepSec = 60 / tr.bpm / 2;
      const out = [];
      const totalSteps = Math.floor((tr.duration - 1.2) / stepSec);
      let prevLane = 1;
      let prevMidi = 78;
      for (let i = 0; i < totalSteps; i++) {
        const mod64 = i % 64;
        const midi = tr.lead[mod64];
        const onBeat = i % 2 === 0;
        // Waltz: play on melody hits on beats + lyrical 8th fills; Cyber/Boss: play melody notes closely!
        if (!midi) continue;
        if (tr.id === "waltz" && !onBeat && (mod64 % 8 !== 7 && mod64 % 8 !== 3)) continue;
        if (tr.id === "cyber" && !onBeat && (mod64 % 16 === 11)) continue;

        let lane = prevLane;
        if (midi > prevMidi + 2) lane = Math.min(3, prevLane + 1);
        else if (midi < prevMidi - 2) lane = Math.max(0, prevLane - 1);
        else if (midi !== prevMidi) lane = (prevLane + (midi > prevMidi ? 1 : 3)) % LANES;
        else lane = (prevLane + (i % 4 === 0 ? 1 : 2)) % LANES;

        prevLane = lane;
        prevMidi = midi;
        const t = i * stepSec; // exact offset from songStartAudioTime!
        out.push({ lane, time: t, judged: false });

        // Double chord hit on dramatic bar downbeats for higher difficulty tracks
        if (mod64 % 16 === 0 && tr.id !== "waltz") {
          out.push({ lane: (lane + 2) % LANES, time: t, judged: false });
        }
      }
      return out;
    }

    function getSongElapsed() {
      if (!_saAudioCtx) return 0;
      return _saAudioCtx.currentTime - songStartAudioTime;
    }

    async function startTrack() {
      stopScheduler();
      const ac = await ensureRhythmAudio();
      score = 0; combo = 0; maxCombo = 0; fever = 0;
      prevVocalMidi = 0;
      hits = { perfect: 0, great: 0, miss: 0 };
      popups = [];
      started = true; finished = false;

      const useCustom = (sourceMode === "search" || sourceMode === "local") && customSong && customSong.buffer;
      if (useCustom && ac) {
        const chart = analyzeAudioAndBuildChart(customSong.buffer, difficulty);
        customSong.bpm = chart.bpm;
        customSong.noteCount = chart.notes.length;
        notes = chart.notes;
        activeBpm = chart.bpm;
        activeSpeed = chart.speed;
        activeDuration = customSong.duration;
        const leadIn = 1.5;
        countInSec = leadIn;
        const useVocalCover = synthStyle === "vocal";
        if (useVocalCover) ensureCustomVocalPrepared(ac);
        songStartAudioTime = ac.currentTime + leadIn;
        const src = ac.createBufferSource();
        src.buffer = (useVocalCover && customSong.backingBuffer) ? customSong.backingBuffer : customSong.buffer;
        src.connect(bgmGain);
        src.start(songStartAudioTime);
        activeAudioSrc = src;
        if (useVocalCover && customSong.vocalTrack && customSong.vocalTrack.length) {
          let nextVIdx = 0;
          const vNotes = customSong.vocalTrack;
          const runCoverVocal = () => {
            if (!started || finished || !_saAudioCtx) return;
            const now = _saAudioCtx.currentTime;
            const lookahead = 0.22;
            while (nextVIdx < vNotes.length) {
              const vn = vNotes[nextVIdx];
              const at = songStartAudioTime + vn.time;
              if (at > now + lookahead) break;
              if (at >= now - 0.05) {
                schedVocalNote(_saAudioCtx, Math.max(now, at), vn.midi, Math.max(0.11, vn.dur), voiceId, vn.v, prevVocalMidi);
                prevVocalMidi = vn.midi;
              }
              nextVIdx += 1;
            }
          };
          runCoverVocal();
          schedTimer = setInterval(runCoverVocal, 30);
        }
        updateNowBar();
      } else {
        sourceMode = "synth";
        const tr = TRACKS[trackIdx];
        const diffMul = difficulty === "easy" ? 0.85 : (difficulty === "hard" ? 1.18 : 1.0);
        notes = generateChart(tr);
        if (difficulty === "easy") notes = notes.filter((_, i) => i % 2 === 0 || i % 3 === 0);
        activeBpm = tr.bpm;
        activeSpeed = Math.round(tr.speed * diffMul);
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

    function hitLane(lane) {
      laneFlash[lane] = 1.0;
      const btn = stage.querySelector(`.sa-rhythm-key[data-lane="${lane}"]`);
      if (btn) { btn.classList.add("hit"); setTimeout(() => btn.classList.remove("hit"), 90); }
      if (!started || finished) { playTone(LANE_FREQS[lane], 0.08, "sine", 0.12); return; }
      const elapsed = getSongElapsed();
      let bestNote = null, bestDiff = 999;
      for (const n of notes) {
        if (n.judged || n.lane !== lane) continue;
        const diff = Math.abs(n.time - elapsed);
        if (diff < bestDiff) { bestDiff = diff; bestNote = n; }
      }
      const mult = fever >= 100 ? 2 : 1;
      if (bestNote && bestDiff <= 0.10) {
        bestNote.judged = true;
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.perfect += 1;
        fever = Math.min(100, fever + 8);
        score += (120 + Math.min(80, combo * 2)) * mult;
        best = saveBestScore("rhythm", score);
        popups.push({ text: fever >= 100 ? "PERFECT ×2!" : "PERFECT", color: "#fde047", lane, life: 1 });
        playHitSfx("perfect", lane);
      } else if (bestNote && bestDiff <= 0.19) {
        bestNote.judged = true;
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.great += 1;
        fever = Math.min(100, fever + 4);
        score += 70 * mult;
        best = saveBestScore("rhythm", score);
        popups.push({ text: "GREAT", color: "#38bdf8", lane, life: 1 });
        playHitSfx("great", lane);
      } else {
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
      if (started && !finished) {
        const beatPhase = (((elapsed % beatSec) + beatSec) % beatSec) / beatSec;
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

      // Beat-synced glowing judgment line
      const glowAlpha = (fever >= 100 ? 0.34 : 0.22) + beatPulse * 0.24;
      ctx.fillStyle = fever >= 100 ? `rgba(250,204,21,${glowAlpha})` : `rgba(56,189,248,${glowAlpha})`;
      ctx.fillRect(0, JUDGE_Y - 6 - beatPulse * 2, W, 12 + beatPulse * 4);
      ctx.strokeStyle = fever >= 100 ? "#fde047" : "#38bdf8";
      ctx.lineWidth = 2 + beatPulse * 1.2;
      ctx.beginPath(); ctx.moveTo(0, JUDGE_Y); ctx.lineTo(W, JUDGE_Y); ctx.stroke();
      ctx.lineWidth = 1;

      if (started && !finished) {
        // Time progress bar
        ctx.fillStyle = synthStyle === "vocal"
          ? ((VOCAL_PROFILES[voiceId] && VOCAL_PROFILES[voiceId].color) || "#39c5bb")
          : "#f472b6";
        ctx.fillRect(0, 0, W * Math.max(0, Math.min(1, elapsed / Math.max(1, activeDuration))), 4);

        // Live Vocaloid Karaoke Syllable Banner when singing in Vocal Mode (synth OR searched/local cover!)
        if (synthStyle === "vocal" && elapsed >= 0) {
          const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
          let activeSyl = "♪";
          if (sourceMode === "synth") {
            const tr = TRACKS[trackIdx];
            const stepSec = 60 / tr.bpm / 2;
            const curStep = Math.floor(elapsed / stepSec);
            const mod64 = ((curStep % 64) + 64) % 64;
            activeSyl = tr.lead[mod64] ? getStepSyllable(tr, mod64).txt : "♪";
          } else if (customSong && customSong.vocalTrack && customSong.vocalTrack.length) {
            for (let vi = 0; vi < customSong.vocalTrack.length; vi++) {
              const vn = customSong.vocalTrack[vi];
              if (elapsed >= vn.time && elapsed <= vn.time + vn.dur) { activeSyl = vn.txt; break; }
              if (vn.time > elapsed) break;
            }
          }
          ctx.save();
          ctx.fillStyle = "rgba(6, 13, 28, 0.72)";
          ctx.strokeStyle = vp.color || "#39c5bb";
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          ctx.roundRect ? ctx.roundRect(W / 2 - 122, 14, 244, 30, 15) : ctx.fillRect(W / 2 - 122, 14, 244, 30);
          ctx.fill(); ctx.stroke();
          ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillStyle = vp.color || "#39c5bb";
          ctx.font = "800 13px 'Microsoft YaHei', sans-serif";
          ctx.fillText(`🎤 ${vp.short}${sourceMode !== "synth" ? " 翻唱" : ""}  「 ${activeSyl} 」`, W / 2, 29);
          ctx.restore();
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
          if (dt < -0.22) {
            n.judged = true;
            combo = 0;
            fever = Math.max(0, fever - 18);
            hits.miss += 1;
            popups.push({ text: "MISS", color: "#ef4444", lane: n.lane, life: 1 });
            updateHud();
            continue;
          }
          const ny = JUDGE_Y - dt * activeSpeed;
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
          updateHud();
          playTone(784, 0.12, "triangle", 0.16);
          setTimeout(() => playTone(1046.5, 0.24, "triangle", 0.16), 130);
        }
      }

      // Popups
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      for (let i = popups.length - 1; i >= 0; i--) {
        const p = popups[i];
        ctx.globalAlpha = p.life;
        ctx.fillStyle = p.color;
        ctx.font = "900 16px 'Microsoft YaHei', sans-serif";
        ctx.fillText(p.text, p.lane * laneW + laneW / 2, JUDGE_Y - 34 - (1 - p.life) * 28);
        ctx.globalAlpha = 1;
        p.life -= 0.04;
        if (p.life <= 0) popups.splice(i, 1);
      }

      if (!started || finished) {
        ctx.fillStyle = "rgba(6,9,22,0.74)";
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = "#ffffff";
        ctx.font = "900 24px 'Microsoft YaHei', sans-serif";
        if (decodingMsg) {
          ctx.fillText("🎵 正在分析歌曲节拍...", W / 2, H / 2 - 14);
          ctx.fillStyle = "#38bdf8";
          ctx.font = "600 13px 'Microsoft YaHei', sans-serif";
          ctx.fillText(decodingMsg, W / 2, H / 2 + 20);
        } else if (finished) {
          const total = Math.max(1, hits.perfect + hits.great + hits.miss);
          const acc = Math.round(((hits.perfect + hits.great * 0.7) / total) * 100);
          const rank = acc >= 92 ? "S ★" : (acc >= 80 ? "A" : (acc >= 65 ? "B" : "C"));
          ctx.fillText(`演奏完成！评级 ${rank}`, W / 2, H / 2 - 36);
          ctx.fillStyle = "#fde047";
          ctx.font = "900 28px 'Microsoft YaHei', sans-serif";
          ctx.fillText(`${score.toLocaleString()} 分 · MAX COMBO ${maxCombo}`, W / 2, H / 2 + 4);
          ctx.fillStyle = "#cbd5e1";
          ctx.font = "600 13.5px 'Microsoft YaHei', sans-serif";
          ctx.fillText(`PERFECT ${hits.perfect} · GREAT ${hits.great} · MISS ${hits.miss} · 准确度 ${acc}%`, W / 2, H / 2 + 42);
        } else {
          ctx.fillText("⚡ 音游节拍抓拍手", W / 2, H / 2 - 28);
          ctx.fillStyle = "#cbd5e1";
          ctx.font = "600 13.5px 'Microsoft YaHei', sans-serif";
          ctx.fillText("支持内置原声 / 搜全网歌曲 / 导入本地完整音频自动生成谱面！", W / 2, H / 2 + 8);
          ctx.fillStyle = "#94a3b8";
          ctx.font = "600 13px 'Microsoft YaHei', sans-serif";
          ctx.fillText("音符落到发光判定线时按下 D / F / J / K（或点击下方按键）", W / 2, H / 2 + 34);
        }
      }
    }

    const onKeyDown = (e) => {
      if (!isArcadeOpen() || rt.activeTab !== "rhythm" || isTypingInField()) return;
      if (e.repeat) return;
      const idx = LANE_KEYS.indexOf(e.key.toLowerCase());
      if (idx >= 0) { e.preventDefault(); hitLane(idx); }
    };
    window.addEventListener("keydown", onKeyDown);
    addCleanup(() => {
      stopScheduler();
      window.removeEventListener("keydown", onKeyDown);
      cancelAnimationFrame(rafId);
    });

    const trSel = document.getElementById("saRhTrack");
    if (trSel) trSel.addEventListener("change", (e) => {
      trackIdx = Number(e.target.value || 0);
      sourceMode = "synth";
      prevVocalMidi = 0;
      trSel.blur();
      syncTrackSelect();
      refreshVocalBarLabels();
      updateNowBar();
      if (started && !finished) startTrack();
    });
    const genBtn = document.getElementById("saRhGenTrack");
    if (genBtn) genBtn.addEventListener("click", () => {
      const fresh = generateRandomAnimeTrack();
      TRACKS.push(fresh);
      trackIdx = TRACKS.length - 1;
      sourceMode = "synth";
      prevVocalMidi = 0;
      syncTrackSelect();
      refreshVocalBarLabels();
      updateNowBar();
      startTrack();
      if (typeof toast === "function") {
        const vp = VOCAL_PROFILES[voiceId] || VOCAL_PROFILES.miku_classic;
        toast(`已生成全新曲目：${fresh.name}${synthStyle === "vocal" ? `（${vp.short} 演唱）` : ""}`);
      }
    });
    const delBtn = document.getElementById("saRhDelTrack");
    if (delBtn) delBtn.addEventListener("click", () => {
      const cur = TRACKS[trackIdx];
      if (!cur || !cur.removable) return;
      stopTrack();
      TRACKS.splice(trackIdx, 1);
      trackIdx = Math.max(0, trackIdx - 1);
      syncTrackSelect();
      updateNowBar();
      if (typeof toast === "function") toast(`已删除生成曲目：${cur.name}`);
    });
    const vStyleSw = document.getElementById("saRhSynthStyleSwitch");
    const vCtrlBox = document.getElementById("saRhVoiceControls");
    if (vStyleSw) {
      vStyleSw.querySelectorAll("button[data-vstyle]").forEach((btn) => {
        btn.addEventListener("click", () => {
          synthStyle = btn.dataset.vstyle === "vocal" ? "vocal" : "rhythm";
          try { localStorage.setItem("gc_sa_rhythm_vstyle", synthStyle); } catch { }
          vStyleSw.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.vstyle === synthStyle));
          if (vCtrlBox) vCtrlBox.style.display = synthStyle === "vocal" ? "inline-flex" : "none";
          refreshVocalBarLabels();
          updateNowBar();
          if (started && !finished && (sourceMode === "search" || sourceMode === "local") && customSong) {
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
    const vPrevBtn = document.getElementById("saRhPreviewVoice");
    if (vPrevBtn) vPrevBtn.addEventListener("click", () => previewSelectedVoice());
    const diffSel = document.getElementById("saRhDiff");
    if (diffSel) diffSel.addEventListener("change", (e) => {
      difficulty = e.target.value || "normal";
      try { localStorage.setItem("gc_sa_rhythm_diff", difficulty); } catch { }
      diffSel.blur();
      if (customSong && customSong.buffer && sourceMode !== "synth") {
        const ch = analyzeAudioAndBuildChart(customSong.buffer, difficulty);
        customSong.noteCount = ch.notes.length;
        updateNowBar();
      }
      if (started && !finished) startTrack();
    });
    const modeSwitch = document.getElementById("saRhModeSwitch");
    const searchPanel = document.getElementById("saRhSearchPanel");
    const synthPicker = document.getElementById("saRhSynthPicker");
    const localFileInp = document.getElementById("saRhLocalFile");
    if (modeSwitch) {
      modeSwitch.querySelectorAll("button[data-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const m = btn.dataset.mode;
          if (m === "local") {
            if (localFileInp) { localFileInp.value = ""; localFileInp.click(); }
            return;
          }
          sourceMode = m;
          modeSwitch.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.mode === m));
          if (searchPanel) searchPanel.style.display = m === "search" ? "flex" : "none";
          if (synthPicker) synthPicker.style.display = m === "synth" ? "inline-flex" : "none";
          refreshVocalBarLabels();
          updateNowBar();
          if (m === "search") {
            const qi = document.getElementById("saRhSongQuery");
            if (qi) qi.focus();
          }
        });
      });
    }
    if (localFileInp) {
      localFileInp.addEventListener("change", () => {
        const f = localFileInp.files && localFileInp.files[0];
        if (!f) return;
        if (modeSwitch) modeSwitch.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.mode === "local"));
        if (searchPanel) searchPanel.style.display = "none";
        if (synthPicker) synthPicker.style.display = "none";
        sourceMode = "local";
        refreshVocalBarLabels();
        loadLocalAudioFile(f);
      });
    }
    const qInp = document.getElementById("saRhSongQuery");
    const qBtn = document.getElementById("saRhSearchBtn");
    if (qBtn) qBtn.addEventListener("click", () => runSongSearch());
    if (qInp) qInp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runSongSearch(); } });
    stage.querySelectorAll(".sa-rh-chip").forEach((c) => {
      c.addEventListener("click", () => runSongSearch(c.dataset.sq || ""));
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
    document.getElementById("saRhStart").addEventListener("click", () => { if (trSel) trSel.blur(); startTrack(); });
    document.getElementById("saRhStop").addEventListener("click", () => stopTrack());
    stage.querySelectorAll(".sa-rhythm-key").forEach((b) => {
      b.addEventListener("pointerdown", () => hitLane(Number(b.dataset.lane)));
    });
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
