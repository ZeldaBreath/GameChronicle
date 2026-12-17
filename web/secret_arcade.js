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
    let paddle = { x: W / 2 - 52, w: 104, h: 12 };
    let balls = [];
    let bricks = [];
    let drops = [];
    let mysteryGame = null, mysteryImg = null, stageToken = 0;
    let keys = { left: false, right: false };
    let rafId = 0;

    stage.innerHTML = `
      <div class="sa-hud">
        <div class="sa-hud-stats">
          <div class="sa-stat"><span>SCORE</span><strong id="saBrScore">0</strong></div>
          <div class="sa-stat"><span>STAGE</span><strong id="saBrStage" style="color:#f472b6">1</strong></div>
          <div class="sa-stat"><span>LIVES</span><strong id="saBrLives" style="color:#4ade80">❤❤❤</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saBrBest" style="color:#fbbf24">${best}</strong></div>
        </div>
        <div class="row-inline" style="gap:8px">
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

    function initStage(newGame = false) {
      if (newGame) { score = 0; lives = 3; level = 1; }
      cleared = false; gameOver = false; running = true;
      paddle = { x: W / 2 - 52, w: 104, h: 12 };
      const spd = Math.min(6.2, 4.1 + (level - 1) * 0.45);
      balls = [{ x: W / 2, y: H - 56, vx: spd * (Math.random() < 0.5 ? -0.7 : 0.7), vy: -spd, r: 7 }];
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

    function step() {
      if (!isArcadeOpen() || rt.activeTab !== "breakout") return;
      rafId = requestAnimationFrame(step);

      if (running && !cleared && !gameOver) {
        if (keys.left) paddle.x = Math.max(8, paddle.x - 7.5);
        if (keys.right) paddle.x = Math.min(W - paddle.w - 8, paddle.x + 7.5);

        for (let i = balls.length - 1; i >= 0; i--) {
          const b = balls[i];
          b.x += b.vx; b.y += b.vy;
          if (b.x - b.r < 0) { b.x = b.r; b.vx = Math.abs(b.vx); }
          if (b.x + b.r > W) { b.x = W - b.r; b.vx = -Math.abs(b.vx); }
          if (b.y - b.r < 0) { b.y = b.r; b.vy = Math.abs(b.vy); }
          // Paddle collision
          const py = H - 30;
          if (b.vy > 0 && b.y + b.r >= py && b.y - b.r <= py + paddle.h && b.x >= paddle.x - 4 && b.x <= paddle.x + paddle.w + 4) {
            const rel = (b.x - (paddle.x + paddle.w / 2)) / (paddle.w / 2);
            const speed = Math.hypot(b.vx, b.vy);
            const angle = rel * 1.12;
            b.vx = Math.sin(angle) * speed;
            b.vy = -Math.abs(Math.cos(angle) * speed);
            playTone(440, 0.05, "triangle", 0.12);
          }
          // Brick collision
          for (const br of bricks) {
            if (!br.alive) continue;
            if (b.x + b.r > br.x && b.x - b.r < br.x + br.w && b.y + b.r > br.y && b.y - b.r < br.y + br.h) {
              br.alive = false;
              b.vy = -b.vy;
              score += 40;
              best = saveBestScore("breakout", score);
              playTone(620 + Math.random() * 240, 0.06, "sine", 0.12);
              if (Math.random() < 0.18) {
                const kinds = ["wide", "multi", "life"];
                drops.push({ x: br.x + br.w / 2, y: br.y + br.h / 2, vy: 2.3, kind: kinds[Math.floor(Math.random() * kinds.length)] });
              }
              updateHud();
              break;
            }
          }
          if (b.y - b.r > H) balls.splice(i, 1);
        }

        // Power-up drops
        for (let i = drops.length - 1; i >= 0; i--) {
          const d = drops[i];
          d.y += d.vy;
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
            balls = [{ x: paddle.x + paddle.w / 2, y: H - 56, vx: 3.4, vy: -4.2, r: 7 }];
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
     GAME 4: ⚡ 音游节拍抓拍手 (4-Lane Anime Rhythm Catcher D / F / J / K)
     ============================================================================ */
  function mountRhythmGame() {
    const stage = document.getElementById("saStage");
    if (!stage) return;
    const W = 460, H = 390, JUDGE_Y = 330, LANES = 4;
    const LANE_KEYS = ["d", "f", "j", "k"];
    const LANE_COLS = ["#38bdf8", "#f472b6", "#c084fc", "#4ade80"];
    const LANE_FREQS = [523.25, 659.25, 783.99, 1046.5];
    const TRACKS = [
      { id: "waltz", name: "🌸 星璃圆舞曲 (116 BPM)", bpm: 116, speed: 270, duration: 38 },
      { id: "cyber", name: "⚡ 赛博霓虹冲刺 (136 BPM)", bpm: 136, speed: 330, duration: 40 },
      { id: "boss", name: "👑 魔王城狂想曲 (156 BPM)", bpm: 156, speed: 385, duration: 42 },
    ];

    let trackIdx = 0;
    let best = loadBestScores().rhythm || 0;
    let notes = [], score = 0, combo = 0, maxCombo = 0, fever = 0;
    let hits = { perfect: 0, great: 0, miss: 0 };
    let popups = [], laneFlash = [0, 0, 0, 0];
    let started = false, finished = false, startAt = 0, rafId = 0;

    stage.innerHTML = `
      <div class="sa-hud">
        <div class="sa-hud-stats">
          <div class="sa-stat"><span>SCORE</span><strong id="saRhScore">0</strong></div>
          <div class="sa-stat"><span>COMBO</span><strong id="saRhCombo" style="color:#f472b6">0</strong></div>
          <div class="sa-stat"><span>FEVER</span><strong id="saRhFever" style="color:#fbbf24">0%</strong></div>
          <div class="sa-stat"><span>BEST</span><strong id="saRhBest" style="color:#4ade80">${best}</strong></div>
        </div>
        <div class="row-inline" style="gap:8px">
          <select id="saRhTrack" class="input input-sm" style="background:#0f172a;color:#f8fafc;border-color:rgba(148,163,184,0.35)">
            ${TRACKS.map((t, i) => `<option value="${i}">${t.name}</option>`).join("")}
          </select>
          <button type="button" class="sa-btn primary" id="saRhStart">▶ 开始演奏</button>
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
      const beatSec = 60 / tr.bpm;
      const out = [];
      let t = 1.4;
      let prevLane = 0;
      const totalBeats = Math.floor((tr.duration - 2.2) / (beatSec * 0.5));
      for (let i = 0; i < totalBeats; i++) {
        // Musical pattern: quarter notes + occasional eighth runs + rare double chord
        const onBeat = i % 2 === 0;
        if (!onBeat && Math.random() > (trackIdx === 0 ? 0.22 : (trackIdx === 1 ? 0.42 : 0.6))) {
          t += beatSec * 0.5;
          continue;
        }
        const lane = (prevLane + (Math.random() < 0.5 ? 1 : 3)) % LANES;
        prevLane = lane;
        out.push({ lane, time: t, judged: false });
        if (onBeat && i % 8 === 0 && trackIdx >= 1) {
          out.push({ lane: (lane + 2) % LANES, time: t, judged: false });
        }
        t += beatSec * 0.5;
      }
      return out;
    }

    function startTrack() {
      const tr = TRACKS[trackIdx];
      notes = generateChart(tr);
      score = 0; combo = 0; maxCombo = 0; fever = 0;
      hits = { perfect: 0, great: 0, miss: 0 };
      popups = [];
      started = true; finished = false;
      startAt = performance.now();
      updateHud();
    }

    function hitLane(lane) {
      laneFlash[lane] = 1.0;
      const btn = stage.querySelector(`.sa-rhythm-key[data-lane="${lane}"]`);
      if (btn) { btn.classList.add("hit"); setTimeout(() => btn.classList.remove("hit"), 90); }
      if (!started || finished) { playTone(LANE_FREQS[lane], 0.08, "sine", 0.12); return; }
      const elapsed = (performance.now() - startAt) / 1000;
      let bestNote = null, bestDiff = 999;
      for (const n of notes) {
        if (n.judged || n.lane !== lane) continue;
        const diff = Math.abs(n.time - elapsed);
        if (diff < bestDiff) { bestDiff = diff; bestNote = n; }
      }
      const mult = fever >= 100 ? 2 : 1;
      if (bestNote && bestDiff <= 0.095) {
        bestNote.judged = true;
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.perfect += 1;
        fever = Math.min(100, fever + 8);
        score += (120 + Math.min(80, combo * 2)) * mult;
        best = saveBestScore("rhythm", score);
        popups.push({ text: fever >= 100 ? "PERFECT ×2!" : "PERFECT", color: "#fde047", lane, life: 1 });
        playTone(LANE_FREQS[lane], 0.09, "triangle", 0.16);
      } else if (bestNote && bestDiff <= 0.185) {
        bestNote.judged = true;
        combo += 1; maxCombo = Math.max(maxCombo, combo);
        hits.great += 1;
        fever = Math.min(100, fever + 4);
        score += 70 * mult;
        best = saveBestScore("rhythm", score);
        popups.push({ text: "GREAT", color: "#38bdf8", lane, life: 1 });
        playTone(LANE_FREQS[lane] * 0.96, 0.07, "sine", 0.13);
      } else {
        playTone(LANE_FREQS[lane] * 0.5, 0.04, "sine", 0.06);
      }
      updateHud();
    }

    function frame() {
      if (!isArcadeOpen() || rt.activeTab !== "rhythm") return;
      rafId = requestAnimationFrame(frame);
      const tr = TRACKS[trackIdx];
      const laneW = W / LANES;

      ctx.fillStyle = "#060916";
      ctx.fillRect(0, 0, W, H);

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

      // Judgment line
      ctx.fillStyle = fever >= 100 ? "rgba(250,204,21,0.38)" : "rgba(56,189,248,0.28)";
      ctx.fillRect(0, JUDGE_Y - 6, W, 12);
      ctx.strokeStyle = fever >= 100 ? "#fde047" : "#38bdf8";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(0, JUDGE_Y); ctx.lineTo(W, JUDGE_Y); ctx.stroke();

      if (started && !finished) {
        const elapsed = (performance.now() - startAt) / 1000;
        // Time progress bar
        ctx.fillStyle = "#f472b6";
        ctx.fillRect(0, 0, W * Math.min(1, elapsed / tr.duration), 4);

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
          const ny = JUDGE_Y - dt * tr.speed;
          if (ny < -24 || ny > H + 20) continue;
          ctx.fillStyle = LANE_COLS[n.lane];
          ctx.beginPath();
          ctx.roundRect ? ctx.roundRect(n.lane * laneW + 10, ny - 9, laneW - 20, 18, 7) : ctx.fillRect(n.lane * laneW + 10, ny - 9, laneW - 20, 18);
          ctx.fill();
          ctx.fillStyle = "rgba(255,255,255,0.6)";
          ctx.fillRect(n.lane * laneW + 16, ny - 5, laneW - 32, 4);
        }

        if (elapsed >= tr.duration) {
          finished = true;
          best = saveBestScore("rhythm", score);
          updateHud();
          playTone(784, 0.12, "triangle", 0.16);
          setTimeout(() => playTone(1046.5, 0.22, "triangle", 0.16), 120);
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
        if (finished) {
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
          ctx.fillText("⚡ 音游节拍抓拍手", W / 2, H / 2 - 22);
          ctx.fillStyle = "#94a3b8";
          ctx.font = "600 14px 'Microsoft YaHei', sans-serif";
          ctx.fillText("音符落到发光判定线时按下 D / F / J / K（或点击下方按键）", W / 2, H / 2 + 16);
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
    addCleanup(() => { window.removeEventListener("keydown", onKeyDown); cancelAnimationFrame(rafId); });

    const trSel = document.getElementById("saRhTrack");
    if (trSel) trSel.addEventListener("change", (e) => { trackIdx = Number(e.target.value || 0); trSel.blur(); });
    document.getElementById("saRhStart").addEventListener("click", () => { if (trSel) trSel.blur(); startTrack(); });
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
