/* ============================================================================
   GameChronicle Recap Studio — 4 Layouts × 5 Visual Styles × 9 Rich Modules
   + Interactive Story Deck + Multi-Style HD Canvas PNG Exporter
   ============================================================================ */
(() => {
  const LS_KEY = "gc_recap_studio_prefs_v1";

  const LAYOUTS = [
    { id: "bento", label: "🍱 Bento 看板" },
    { id: "story", label: "🎬 年度短片" },
    { id: "magazine", label: "📰 杂志特刊" },
    { id: "strip", label: "📱 经典长图" },
  ];

  const STYLES = [
    { id: "theme", label: "🎨 跟随主题" },
    { id: "journal", label: "🌸 二次元手账" },
    { id: "receipt", label: "🧾 时光小票" },
    { id: "cyber", label: "⚡ 赛博街机" },
    { id: "magazine", label: "📖 杂志特刊" },
  ];

  const TONES = [
    { id: "warm", label: "🌸 温暖手账" },
    { id: "roast", label: "🔥 毒舌锐评" },
    { id: "chuuni", label: "⚔️ 中二旁白" },
    { id: "magazine", label: "📰 编辑部总评" },
  ];

  const EXPORT_MODULE_DEFS = [
    { key: "champion", label: "👑 年度绝对主角 Spotlight" },
    { key: "awards", label: "🏆 本阶段之最颁奖典礼" },
    { key: "calendar", label: "📅 时段本命封面墙" },
    { key: "top_games", label: "🎮 最爱游戏 TOP 榜" },
    { key: "camps", label: "⚔️ 跨平台阵营占比" },
    { key: "chronotype", label: "⏰ 24h 玩家生物钟" },
    { key: "photos", label: "🎞 高光精选照片墙" },
    { key: "yoy", label: "📊 与上期深度对比" },
    { key: "ai_summary", label: "🎭 AI 阶段锐评总结" },
  ];

  const DEFAULT_PREFS = {
    layout: "bento",
    style: "theme",
    tone: "warm",
    exportModules: {
      champion: true,
      awards: true,
      calendar: true,
      top_games: true,
      camps: true,
      chronotype: true,
      photos: true,
      yoy: true,
      ai_summary: true,
    },
  };

  function loadPrefs() {
    try {
      const raw = JSON.parse(localStorage.getItem(LS_KEY) || "null");
      if (!raw || typeof raw !== "object") return structuredClone(DEFAULT_PREFS);
      return {
        layout: LAYOUTS.some((x) => x.id === raw.layout) ? raw.layout : "bento",
        style: STYLES.some((x) => x.id === raw.style) ? raw.style : "theme",
        tone: TONES.some((x) => x.id === raw.tone) ? raw.tone : "warm",
        exportModules: { ...DEFAULT_PREFS.exportModules, ...(raw.exportModules || {}) },
      };
    } catch {
      return structuredClone(DEFAULT_PREFS);
    }
  }

  function savePrefs(p) {
    try { localStorage.setItem(LS_KEY, JSON.stringify(p)); } catch { }
  }

  const rsState = {
    prefs: loadPrefs(),
    storyIdx: 0,
    pickedShotIds: new Set(),
    exportsOpen: false,
    lastData: null,
  };

  function _esc(s) {
    if (typeof esc === "function") return esc(s);
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function _coverUrl(p) {
    if (!p) return "";
    if (typeof coverUrl === "function") return coverUrl(p);
    if (/^https?:\/\//i.test(p) || p.startsWith("/")) return p;
    return `/media/covers/${encodeURIComponent(p)}`;
  }

  function _gameImg(g) {
    if (!g) return "";
    if (typeof topGameCoverUrl === "function" && (g.cover_path !== undefined || g.cover_shot_id !== undefined)) {
      return topGameCoverUrl(g);
    }
    if (g.cover_shot_id) return `/api/media/shot/${g.cover_shot_id}?w=640`;
    if (g.cover_path) return _coverUrl(g.cover_path);
    return "";
  }

  function _bucketImg(b) {
    if (!b) return "";
    if (b.top_game_cover_shot_id) return `/api/media/shot/${b.top_game_cover_shot_id}?w=480`;
    if (b.top_game_cover_path) return _coverUrl(b.top_game_cover_path);
    return "";
  }

  function _shotThumb(sh) {
    if (!sh) return "";
    return `/api/media/shot/${sh.id}?w=640`;
  }

  function _lookupGameRarity(g) {
    if (!g) return null;
    if (g.gc_rarity) return { rarity: String(g.gc_rarity).toUpperCase(), score: g.gc_score };
    const list = (window.state && Array.isArray(window.state.games)) ? window.state.games : [];
    const hit = list.find((x) => Number(x.id) === Number(g.id));
    if (hit && hit.gc_rarity) return { rarity: String(hit.gc_rarity).toUpperCase(), score: hit.gc_score };
    return null;
  }

  function _renderRarityBadge(g, opts = {}) {
    const r = _lookupGameRarity(g);
    if (!r || !r.rarity) return "";
    if (typeof window.gcRarityChip === "function") {
      return window.gcRarityChip(r.rarity, r.score, opts);
    }
    const sc = !opts.noScore && r.score != null && Number.isFinite(Number(r.score)) ? `<i>${Math.round(Number(r.score))}</i>` : "";
    return `<span class="rt-chip rar-${_esc(r.rarity)}">${_esc(r.rarity)}${sc}</span>`;
  }

  function _formatRecapPlat(platform, subPlatform) {
    const p = String(platform || "").trim();
    const s = String(subPlatform || "").trim();
    if (!s) return p || "PC";
    if (p === "模拟器" || p === "掌机实机") return `${p} · ${s}`;
    return s;
  }

  const _CANVAS_RARITY_COLORS = {
    UR: ["#ff5f9e", "#ffb347", "#6ee7b7", "#7aa8ff"],
    SSR: ["#f5b731", "#e0861a"],
    SR: ["#a66bff", "#7442d8"],
    R: ["#47a8f5", "#2a73d6"],
    N: ["#9aa5b1", "#6c7784"],
    C: ["#ea7835", "#c2410c"],
    D: ["#ef4444", "#991b1b"],
  };

  function _drawCanvasRarityPill(ctx, g, x, y, sans, showScore = true) {
    const r = _lookupGameRarity(g);
    if (!r || !r.rarity) return 0;
    const cols = _CANVAS_RARITY_COLORS[r.rarity] || _CANVAS_RARITY_COLORS.N;
    const hasScore = showScore && r.score != null && Number.isFinite(Number(r.score));
    const txt = hasScore ? `${r.rarity} ${Math.round(Number(r.score))}` : r.rarity;
    ctx.save();
    ctx.font = `900 13px ${sans}`;
    const w = Math.max(40, Math.ceil(ctx.measureText(txt).width) + 16);
    const h = 24;
    roundRectPath(ctx, x, y, w, h, 7);
    const grd = ctx.createLinearGradient(x, y, x + w, y + h);
    cols.forEach((c, i) => grd.addColorStop(cols.length > 1 ? i / (cols.length - 1) : 0, c));
    ctx.fillStyle = grd;
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(txt, x + w / 2, y + h / 2 + 0.5);
    ctx.restore();
    return w;
  }

  function getActiveAiBlock(data) {
    const tone = rsState.prefs.tone || "warm";
    const byTone = (data && data.cached_ai_by_tone) || {};
    const hit = byTone[tone] || null;
    if (hit) return hit;
    if (tone === "warm" && data && data.cached_ai) return data.cached_ai;
    return null;
  }

  function syncToolbarActiveStates() {
    document.querySelectorAll("#rsLayoutBar .rs-seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.layout === rsState.prefs.layout);
    });
    document.querySelectorAll("#rsStyleBar .rs-seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.style === rsState.prefs.style);
    });
    const byTone = (rsState.lastData && rsState.lastData.cached_ai_by_tone) || {};
    document.querySelectorAll("#rsToneBar .rs-tone-pill").forEach((b) => {
      const tid = b.dataset.tone;
      b.classList.toggle("active", tid === rsState.prefs.tone);
      const hasCached = Boolean(byTone[tid]);
      let dot = b.querySelector(".rs-tone-dot");
      if (hasCached && !dot) {
        dot = document.createElement("span");
        dot.className = "rs-tone-dot";
        dot.title = "此风格已有缓存";
        b.appendChild(dot);
      } else if (!hasCached && dot) {
        dot.remove();
      }
    });
    const drawer = document.getElementById("rsExportsDrawer");
    const btnDr = document.getElementById("btnToggleRecapExports");
    if (drawer) drawer.classList.toggle("hidden", !rsState.exportsOpen);
    if (btnDr) btnDr.classList.toggle("active", rsState.exportsOpen);
  }

  function syncQuoteAndAiInputs(data) {
    const aiBlock = getActiveAiBlock(data);
    const qIn = document.getElementById("recapQuoteInput");
    const genBtn = document.getElementById("btnGenRecapAI");
    if (qIn) {
      qIn.placeholder = (data && data.default_quote) || "顶部个性金句（可手动改写，或点右侧 AI 生成）";
      if (!qIn.dataset.userEdited) {
        qIn.value = (aiBlock && aiBlock.ai_quote) ? aiBlock.ai_quote : "";
      }
    }
    if (window.state) {
      window.state.recapAiSummary = (aiBlock && aiBlock.ai_summary) ? aiBlock.ai_summary : "";
    }
    if (genBtn) {
      const tObj = TONES.find((t) => t.id === rsState.prefs.tone) || TONES[0];
      genBtn.textContent = aiBlock ? `↻ 重新生成 (${tObj.label.slice(2).trim()})` : `✦ AI 生成 (${tObj.label.slice(2).trim()})`;
    }
  }

  /* ---------- Adaptive SVG Charts (work cleanly on BOTH dark & light styles!) ---------- */
  function buildAdaptiveRadarSvg(radar) {
    const w = 310, h = 232, cx = 155, cy = 120, r = 72;
    const items = (radar || []).slice(0, 6);
    const n = items.length || 6;
    const angles = Array.from({ length: n }, (_, i) => -Math.PI / 2 + (i * 2 * Math.PI) / n);
    const poly = (frac) => angles.map((a) => `${(cx + Math.cos(a) * r * frac).toFixed(1)},${(cy + Math.sin(a) * r * frac).toFixed(1)}`).join(" ");
    const valPts = items.map((it, i) => {
      const sc = it.score > 0 ? Math.max(0.14, Math.min(1, it.score / 100)) : 0.08;
      const a = angles[i];
      return `${(cx + Math.cos(a) * r * sc).toFixed(1)},${(cy + Math.sin(a) * r * sc).toFixed(1)}`;
    }).join(" ");
    const spokes = angles.map((a) =>
      `<line x1="${cx}" y1="${cy}" x2="${(cx + Math.cos(a) * r).toFixed(1)}" y2="${(cy + Math.sin(a) * r).toFixed(1)}" stroke="currentColor" stroke-opacity="0.18" stroke-width="1"/>`
    ).join("");
    const labels = items.map((it, i) => {
      const a = angles[i];
      const lx = cx + Math.cos(a) * (r + 22);
      const ly = cy + Math.sin(a) * (r + 17) + 4;
      const anchor = Math.cos(a) < -0.25 ? "end" : Math.cos(a) > 0.25 ? "start" : "middle";
      return `<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${anchor}" class="rs-svg-label" font-size="11.5" font-weight="700">${_esc(it.genre)}</text>`;
    }).join("");
    return `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;max-width:320px;margin:0 auto;display:block">
        <polygon points="${poly(0.33)}" fill="none" stroke="currentColor" stroke-opacity="0.16"/>
        <polygon points="${poly(0.66)}" fill="none" stroke="currentColor" stroke-opacity="0.18"/>
        <polygon points="${poly(1.0)}" fill="none" stroke="currentColor" stroke-opacity="0.24"/>
        ${spokes}
        <polygon points="${valPts}" fill="var(--rs-accent)" fill-opacity="0.34" stroke="var(--rs-accent)" stroke-width="2.2"/>
        ${labels}
      </svg>
    `;
  }

  function buildAdaptiveDonutSvg(era) {
    const segs = [
      { label: "新品", pct: era.new_pct || 0, color: "#06b6d4" },
      { label: "近年作品", pct: era.recent_pct || 0, color: "#ec4899" },
      { label: "经典之作", pct: era.classic_pct || 0, color: "#f59e0b" },
    ];
    const tot = segs.reduce((a, s) => a + s.pct, 0);
    const lead = segs.reduce((a, b) => (b.pct > a.pct ? b : a), segs[0]);
    const r = 54, cx = 110, cy = 80, circ = 2 * Math.PI * r;
    let offset = 0;
    const arcs = tot > 0
      ? segs.map((s) => {
        const len = (s.pct / tot) * circ;
        const el = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="22" stroke-dasharray="${len.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"/>`;
        offset += len;
        return el;
      }).join("")
      : `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="currentColor" stroke-opacity="0.18" stroke-width="22"/>`;
    return `
      <svg viewBox="0 0 220 160" style="width:100%;max-width:210px;margin:0 auto;display:block">
        ${arcs}
        <text x="${cx}" y="${cy - 4}" text-anchor="middle" class="rs-svg-label" font-size="12" font-weight="700">${tot > 0 ? lead.label : "暂无"}</text>
        <text x="${cx}" y="${cy + 18}" text-anchor="middle" fill="${tot > 0 ? lead.color : "currentColor"}" font-size="19" font-weight="900">${tot > 0 ? lead.pct + "%" : "--"}</text>
      </svg>
      <div style="display:grid;grid-template-columns:repeat(3,1fr);text-align:center;margin-top:6px;gap:4px">
        ${segs.map((s) => `
          <div>
            <div style="font-size:17px;font-weight:900;color:${s.color}">${s.pct}%</div>
            <div style="font-size:11px;color:var(--rs-muted)">${s.label}</div>
          </div>
        `).join("")}
      </div>
    `;
  }

  /* ---------- Reusable Module Builders ---------- */
  function renderHeroModule(data) {
    const aiBlock = getActiveAiBlock(data);
    const qIn = document.getElementById("recapQuoteInput");
    const quote = (qIn && qIn.value.trim()) || (aiBlock && aiBlock.ai_quote) || data.default_quote || "";
    const keywords = (aiBlock && aiBlock.keywords && aiBlock.keywords.length) ? aiBlock.keywords : (data.default_keywords || []);
    const persona = (aiBlock && aiBlock.persona_title) || data.default_persona || "";
    const top = data.top_games || [];
    const mosaicSrc = top.slice(0, 6);
    const mosaicHtml = mosaicSrc.length
      ? Array.from({ length: 6 }, (_, i) => {
        const u = _gameImg(mosaicSrc[i % mosaicSrc.length]);
        return u ? `<img src="${_esc(u)}" alt=""/>` : `<div style="background:#182436"></div>`;
      }).join("")
      : "";
    const avHtml = data.user_avatar
      ? `<img class="rs-hero-avatar" src="${_esc(_coverUrl(data.user_avatar))}" alt=""/>`
      : `<div class="rs-hero-avatar-fb">${_esc((data.user_nickname || "P").slice(0, 1))}</div>`;
    const ach = data.achievements_unlocked || 0;
    return `
      <div class="rs-hero">
        <div class="rs-hero-mosaic">${mosaicHtml}</div>
        <div class="rs-hero-scrim"></div>
        <div class="rs-hero-inner">
          <div style="min-width:0;flex:1">
            <div class="rs-hero-user">${avHtml}<span>${_esc(data.user_nickname || "玩家")}</span><span style="opacity:0.75">的游戏编年史</span></div>
            <h2 class="rs-hero-title">${_esc(data.label)}</h2>
            <div class="rs-hero-range">${_esc(data.range_text)} · ${data.total_sessions.toLocaleString()} 次游玩记录 · ${data.screenshots_count.toLocaleString()} 帧游戏瞬间</div>
            <div class="rs-hero-keywords">
              ${persona ? `<span class="rs-kw-chip persona">✦ ${_esc(persona)}</span>` : ""}
              ${keywords.map((k) => `<span class="rs-kw-chip">#${_esc(k)}</span>`).join("")}
            </div>
          </div>
          <div class="rs-hero-kpis">
            <div class="rs-hero-kpi"><strong>${Number(data.total_hours || 0).toLocaleString()}h</strong><span>累计时长</span></div>
            <div class="rs-hero-kpi"><strong>${Number(data.games_played || 0).toLocaleString()}</strong><span>玩过游戏</span></div>
            <div class="rs-hero-kpi"><strong>${ach > 0 ? ach.toLocaleString() : data.highlights_count.toLocaleString()}</strong><span>${ach > 0 ? "解锁成就" : "高光抓拍"}</span></div>
            <div class="rs-hero-kpi"><strong>${data.first_time_games}</strong><span>首次入坑</span></div>
          </div>
        </div>
        ${quote ? `<div class="rs-quote-banner">“${_esc(quote)}”</div>` : ""}
      </div>
    `;
  }

  function renderChampionModule(data) {
    const ch = data.champion;
    if (!ch) {
      return `
        <div class="rs-card">
          <div class="rs-card-head"><h4 class="rs-card-title">👑 本阶段绝对主角</h4></div>
          <div style="color:var(--rs-muted);font-size:13px;padding:12px 0">该时间段内暂无游玩时长记录，可切换至「今年」或「全部历程」查看完整回顾。</div>
        </div>
      `;
    }
    const u = _gameImg(ch);
    const platBadgeHtml = typeof window.renderPlatformBadgeHtml === "function"
      ? window.renderPlatformBadgeHtml({ platform: ch.platform, sub_platform: ch.sub_platform || "", seconds: ch.seconds || 0 }, { showName: true, useFullLabel: true, compact: true })
      : `<span class="rs-tag">${_esc(_formatRecapPlat(ch.platform, ch.sub_platform))}</span>`;
    const rarHtml = _renderRarityBadge(ch);
    const spanTxt = (ch.first_played && ch.last_played && ch.first_played !== ch.last_played)
      ? `${ch.first_played} → ${ch.last_played}`
      : (ch.last_played || data.range_text);
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <h4 class="rs-card-title">👑 本阶段绝对主角</h4>
          <div class="row-inline" style="gap:6px;flex-wrap:wrap">
            ${rarHtml}
            ${platBadgeHtml}
          </div>
        </div>
        <div class="rs-champ">
          <div class="rs-champ-cover" onclick="openGameDetail(${ch.id})">
            ${u ? `<img src="${_esc(u)}" alt="${_esc(ch.name)}"/>` : `<div class="game-cover-fallback">${_esc((ch.name || "?").slice(0, 2))}</div>`}
            <span class="rs-champ-crown">TOP #1</span>
          </div>
          <div style="min-width:0">
            <div class="rs-champ-name" onclick="openGameDetail(${ch.id})">${_esc(ch.name)}</div>
            <div style="font-size:12px;color:var(--rs-muted);margin-top:4px">
              陪伴轨迹：${_esc(spanTxt)}${ch.is_first_time ? " · 🌱 本期新入坑" : ""}
            </div>
            <div class="rs-champ-stats">
              <div class="rs-stat-pill"><strong>${ch.hours}h</strong><span>投入时长</span></div>
              <div class="rs-stat-pill"><strong>${ch.share_pct}%</strong><span>阶段占比</span></div>
              <div class="rs-stat-pill"><strong>${ch.screenshots || ch.sessions || 0}</strong><span>${ch.screenshots ? "珍藏截图" : "游玩次数"}</span></div>
            </div>
            ${ch.achievements_total > 0 ? `<div style="font-size:12px;color:var(--rs-muted);margin-top:8px">🏆 成就进度：${ch.achievements_unlocked} / ${ch.achievements_total}</div>` : ""}
          </div>
        </div>
      </div>
    `;
  }

  function renderYoyModule(data) {
    const y = data.yoy_comparison || {};
    const fmtDelta = (val, unit = "") => {
      if (!y.available) return `<span class="rs-delta flat">全历程总计</span>`;
      if (val > 0) return `<span class="rs-delta up">▲ +${val}${unit}</span>`;
      if (val < 0) return `<span class="rs-delta down">▼ ${val}${unit}</span>`;
      return `<span class="rs-delta flat">持平</span>`;
    };
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <h4 class="rs-card-title">📊 ${y.available ? "与上期深度对比" : "全历程数据档案"}</h4>
          ${y.available ? `<span class="rs-card-sub">对比 ${_esc(y.prev_range)}</span>` : ""}
        </div>
        <div class="rs-yoy-grid">
          <div class="rs-yoy-tile">
            <div class="rs-yoy-lbl">游玩时长</div>
            <div class="rs-yoy-val">${data.total_hours}h</div>
            ${fmtDelta(y.hours_delta || 0, "h")}
          </div>
          <div class="rs-yoy-tile">
            <div class="rs-yoy-lbl">玩过游戏</div>
            <div class="rs-yoy-val">${data.games_played} 款</div>
            ${fmtDelta(y.games_delta || 0, " 款")}
          </div>
          <div class="rs-yoy-tile">
            <div class="rs-yoy-lbl">珍藏画面</div>
            <div class="rs-yoy-val">${data.screenshots_count.toLocaleString()}</div>
            ${fmtDelta(y.shots_delta || 0, " 张")}
          </div>
          <div class="rs-yoy-tile">
            <div class="rs-yoy-lbl">通关 / 全成就</div>
            <div class="rs-yoy-val">${data.completed_count} / ${data.perfect_count}</div>
            <span class="rs-delta flat">评测 ${data.reviews_count} · 日志 ${data.ai_logs_count}</span>
          </div>
        </div>
        ${y.available && y.prev_top_game ? `<div style="margin-top:10px;font-size:12px;color:var(--rs-muted)">上期时长榜首：《<strong>${_esc(y.prev_top_game)}</strong>》</div>` : ""}
      </div>
    `;
  }

  function renderCalendarWallModule(data) {
    const buckets = data.buckets || [];
    if (!buckets.length) return "";
    const maxSec = Math.max(...buckets.map((b) => b.seconds || 0), 1);
    const unattrH = Number(data.buckets_unattributed_hours || 0);
    const placedH = Number(data.buckets_placed_hours || 0);
    const calSub = unattrH > 0
      ? `已精确归年 ${placedH}h（另有 ${unattrH}h 为跨多年或 Steam 等未提供分年明细的历史累计时长，计入总时长但不强行分摊）`
      : "每个时段投入时间最多的主打作品 · 点击封面直达游戏详情";
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <div>
            <h4 class="rs-card-title">📅 ${_esc(data.bucket_title || "每月本命封面墙")}</h4>
            <div class="rs-card-sub">${_esc(calSub)}</div>
          </div>
          ${data.peak_bucket && data.peak_bucket.seconds > 0 ? `<span class="rs-tag">🔥 ${_esc(data.peak_bucket.label)} 最燃 (${data.peak_bucket.hours}h)</span>` : ""}
        </div>
        <div class="rs-cal-grid">
          ${buckets.map((b) => {
            const u = _bucketImg(b);
            const hasGame = Boolean(b.top_game_name && b.seconds > 0);
            const tip = `${b.label}: ${b.hours}h${hasGame ? ` · 主打《${b.top_game_name}》${b.top_game_hours ? ` (${b.top_game_hours}h)` : ""}` : ""}`;
            return `
              <div class="rs-cal-cell ${b.is_peak ? "is-peak" : ""}" ${b.top_game_id ? `onclick="openGameDetail(${b.top_game_id})"` : ""} title="${_esc(tip)}">
                ${hasGame && u ? `<img src="${_esc(u)}" loading="lazy" alt="${_esc(b.top_game_name)}"/>` : ""}
                ${hasGame ? `<div class="rs-cal-scrim"></div>` : ""}
                <div class="rs-cal-top">
                  <span class="rs-cal-month">${_esc(b.label)}</span>
                  ${b.hours > 0 ? `<span class="rs-cal-hrs">${b.hours}h</span>` : ""}
                </div>
                ${hasGame
                  ? `<div class="rs-cal-bot"><div class="rs-cal-gname">${_esc(b.top_game_name)}</div></div>`
                  : `<div class="rs-cal-empty">休养生息</div>`}
              </div>
            `;
          }).join("")}
        </div>
        <div class="bar-chart" style="margin-top:14px;padding-top:10px;border-top:1px solid var(--rs-border)">
          ${buckets.map((b) => {
            const hPx = b.seconds > 0 ? Math.max(6, Math.round((b.seconds / maxSec) * 76)) : 4;
            return `
              <div class="bar-col">
                <span class="bar-pct" style="color:${b.is_peak ? "var(--rs-accent)" : "var(--rs-muted)"}">${b.share_pct}%</span>
                <div class="bar-rect ${b.is_peak ? "peak" : ""}" style="height:${hPx}px;background:${b.is_peak ? "var(--rs-accent)" : ""}" title="${_esc(b.label)}: ${b.hours}小时"></div>
                <span class="bar-lbl" style="color:${b.is_peak ? "var(--rs-accent)" : "var(--rs-muted)"};${b.is_peak ? "font-weight:800" : ""}">${_esc(b.label)}</span>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderAwardsModule(data) {
    const awards = data.awards || [];
    if (!awards.length) return "";
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <div>
            <h4 class="rs-card-title">🏆 本阶段之最 · 趣味颁奖典礼</h4>
            <div class="rs-card-sub">根据真实游玩时长、深夜会话、发行年代与截图密度自动评选</div>
          </div>
          <span class="rs-tag">共 ${awards.length} 项大奖</span>
        </div>
        <div class="rs-awards-grid">
          ${awards.map((a) => {
            const u = _gameImg(a);
            return `
              <div class="rs-award-card" style="--aw-color:${_esc(a.accent || "var(--rs-accent)")}" ${a.game_id ? `onclick="openGameDetail(${a.game_id})"` : ""}>
                ${u ? `<img class="rs-award-thumb" src="${_esc(u)}" loading="lazy" alt=""/>` : `<div class="rs-award-thumb" style="display:grid;place-items:center;font-weight:900;color:var(--rs-muted)">🏆</div>`}
                <div style="min-width:0">
                  <div class="rs-award-badge">${_esc(a.badge)}</div>
                  <div class="rs-award-gname" title="${_esc(a.game_name)}">${_esc(a.game_name || a.title)}</div>
                  <div class="rs-award-metric">${_esc(a.metric)}</div>
                  <div class="rs-award-sub" title="${_esc(a.subtitle)}">${_esc(a.subtitle)}</div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderTopGamesModule(data) {
    const top = data.top_games || [];
    if (!top.length) return "";
    const top3 = top.slice(0, 3);
    const rest = top.slice(3, 12);
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <h4 class="rs-card-title">🎮 最爱游戏 TOP 榜</h4>
          <span class="rs-card-sub">共 ${data.games_played} 款参与统计</span>
        </div>
        <div class="rs-top3-grid">
          ${top3.map((g, i) => {
            const u = _gameImg(g);
            const rarChip = _renderRarityBadge(g, { noScore: true });
            return `
              <div class="rs-t3-card" onclick="openGameDetail(${g.id})">
                ${u ? `<img src="${_esc(u)}" loading="lazy" alt="${_esc(g.name)}"/>` : `<div class="game-cover-fallback">${_esc(g.name.slice(0, 2))}</div>`}
                <div class="rs-t3-badges-tl">
                  <span class="badge badge-green">#${i + 1}</span>
                  ${rarChip}
                </div>
                <span class="badge" style="position:absolute;top:8px;right:8px;z-index:2;background:rgba(8,14,24,0.82);color:#fff">${g.hours}h</span>
                <div class="rs-t3-scrim">
                  <div style="font-size:13.5px;font-weight:800;line-height:1.25;margin-bottom:4px">${_esc(g.name)}</div>
                  <div style="display:flex;justify-content:space-between;font-size:11.5px;opacity:0.9">
                    <span>占比 <strong>${g.share_pct}%</strong></span>
                    <span>${_esc(_formatRecapPlat(g.platform, g.sub_platform))}</span>
                  </div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
        ${rest.length ? `
          <div class="rs-rank-list">
            ${rest.map((g, idx) => {
              const u = _gameImg(g);
              const rarChip = _renderRarityBadge(g, { noScore: true });
              return `
                <div class="rs-rank-row" onclick="openGameDetail(${g.id})">
                  <span class="rs-rank-num">${String(idx + 4).padStart(2, "0")}</span>
                  ${u ? `<img class="rs-rank-thumb" src="${_esc(u)}" loading="lazy" alt=""/>` : `<div class="rs-rank-thumb"></div>`}
                  <div style="min-width:0">
                    <div class="rs-rank-title-row">
                      <span class="rs-rank-name">${_esc(g.name)}</span>
                      ${rarChip}
                    </div>
                    <div style="font-size:11px;color:var(--rs-muted)">${_esc(_formatRecapPlat(g.platform, g.sub_platform))}${g.is_first_time ? " · 新入坑" : ""}</div>
                  </div>
                  <strong style="font-size:13px;color:var(--rs-accent)">${g.hours}h</strong>
                  <span style="font-size:11.5px;color:var(--rs-muted);min-width:44px;text-align:right">${g.share_pct}%</span>
                </div>
              `;
            }).join("")}
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderCampModule(data) {
    const camps = data.camp_breakdown || [];
    const plats = data.platforms || [];
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <h4 class="rs-card-title">⚔️ 跨平台阵营版图</h4>
          <span class="rs-card-sub">横跨 ${plats.length} 个平台</span>
        </div>
        ${camps.length ? (() => {
          const rawW = camps.map((c) => Math.max(3, Number(c.share_pct) || 0));
          const sumW = rawW.reduce((a, b) => a + b, 0) || 100;
          return `
          <div class="rs-camp-bar">
            ${camps.map((c, ci) => `<div class="rs-camp-seg" style="width:${((rawW[ci] / sumW) * 100).toFixed(2)}%;background:${c.color}" title="${_esc(c.name)}: ${c.hours}h (${c.share_pct}%)"></div>`).join("")}
          </div>`;
        })() + `
          <div class="rs-camp-legend">
            ${camps.map((c) => `
              <div class="rs-camp-item">
                <span class="rs-camp-dot" style="background:${c.color}"></span>
                <div style="min-width:0;flex:1">
                  <div style="font-size:12.5px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${_esc(c.name)}</div>
                  <div style="font-size:11px;color:var(--rs-muted)">${c.hours}h · ${c.games}款 · ${c.share_pct}%</div>
                </div>
              </div>
            `).join("")}
          </div>
        ` : `<div style="color:var(--rs-muted);font-size:13px">暂无平台分布数据</div>`}
      </div>
    `;
  }

  function renderChronotypeModule(data) {
    const ch = data.chronotype || {};
    const bands = ch.bands || [];
    const wds = ch.weekdays || [];
    const maxWd = Math.max(...wds.map((w) => w.hours || 0), 0.1);
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <h4 class="rs-card-title">⏰ 24h 玩家生物钟</h4>
          ${ch.weekend_pct > 0 ? `<span class="rs-tag">周末占比 ${ch.weekend_pct}%</span>` : ""}
        </div>
        <div class="rs-chrono-banner">
          <div class="rs-chrono-icon">${_esc(ch.icon || "🎮")}</div>
          <div style="min-width:0">
            <div style="font-size:15px;font-weight:900;color:var(--rs-text)">${_esc(ch.label || "全天候玩家")}</div>
            <div style="font-size:12px;color:var(--rs-muted);margin-top:2px">${_esc(ch.summary || "")}</div>
          </div>
        </div>
        <div class="rs-bands-grid">
          ${bands.map((b) => `
            <div class="rs-band-box">
              <div style="font-size:12px;font-weight:700">${_esc(b.icon)} ${_esc(b.label)}</div>
              <strong>${b.pct}%</strong>
              <div style="font-size:10.5px;color:var(--rs-muted)">${b.hours}h</div>
            </div>
          `).join("")}
        </div>
        <div style="font-size:11.5px;font-weight:700;color:var(--rs-muted);margin-bottom:4px">周一至周日活跃曲线</div>
        <div class="rs-wd-bars">
          ${wds.map((w) => {
            const hPx = w.hours > 0 ? Math.max(8, Math.round((w.hours / maxWd) * 56)) : 4;
            return `
              <div class="rs-wd-col" title="${_esc(w.label)}: ${w.hours}h (${w.pct}%)">
                <div class="rs-wd-bar ${w.is_peak ? "peak" : ""}" style="height:${hPx}px"></div>
                <span class="rs-wd-lbl" style="${w.is_peak ? "color:var(--rs-accent);font-weight:800" : ""}">${_esc(w.label)}</span>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderRadarAndEraModule(data) {
    return `
      <div class="rs-card">
        <div class="rs-card-head"><h4 class="rs-card-title">🎯 玩出真我 & 发行年代纵深</h4></div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;align-items:center">
          <div>
            <div style="text-align:center;font-size:12px;font-weight:700;color:var(--rs-muted);margin-bottom:4px">六维类型雷达</div>
            ${buildAdaptiveRadarSvg(data.genre_radar)}
          </div>
          <div>
            <div style="text-align:center;font-size:12px;font-weight:700;color:var(--rs-muted);margin-bottom:4px">作品发行年代</div>
            ${buildAdaptiveDonutSvg(data.release_eras || {})}
          </div>
        </div>
      </div>
    `;
  }

  function renderPhotoWallModule(data) {
    const shots = data.highlight_shots || [];
    if (!shots.length) return "";
    // Register in global shotMap so Lightbox Prev/Next works seamlessly!
    if (window.state) {
      window.state.sessionShotsMap = window.state.sessionShotsMap || {};
      window.state.shotMap = window.state.shotMap || {};
      window.state.sessionShotsMap["recap_hl"] = shots;
      for (const s of shots) window.state.shotMap[s.id] = s;
    }
    const pickedCnt = rsState.pickedShotIds.size;
    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <div>
            <h4 class="rs-card-title">🎞 高光精选照片墙</h4>
            <div class="rs-card-sub">点击图片放大欣赏 · 点击右上角圆圈自由勾选导出到海报（最多 6 张，未选则自动取前 6 张）</div>
          </div>
          <span class="rs-tag">${pickedCnt > 0 ? `已自选 ${pickedCnt} / 6 张导出` : `共 ${shots.length} 帧高光`}</span>
        </div>
        <div class="rs-photo-grid">
          ${shots.map((sh) => {
            const isPicked = rsState.pickedShotIds.has(sh.id);
            return `
              <div class="rs-photo-card ${isPicked ? "picked" : ""}" onclick="openLightboxById(${sh.id}, 'recap_hl')">
                <button type="button" class="rs-photo-pick" onclick="event.stopPropagation(); rsTogglePickShot(${sh.id})" title="${isPicked ? "取消导出选中" : "勾选此图进入导出海报"}">${isPicked ? "✓" : "+"}</button>
                <img src="${_esc(_shotThumb(sh))}" loading="lazy" decoding="async" alt="${_esc(sh.game_name || "")}"/>
                <div class="rs-photo-meta">
                  <span style="font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${_esc(sh.game_name || "游戏瞬间")}</span>
                  <span style="color:var(--rs-muted);flex-shrink:0">${_esc((sh.captured_at || "").slice(5, 10))}</span>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderEditorialAndAiModule(data) {
    const aiBlock = getActiveAiBlock(data);
    const revs = data.period_reviews || [];
    const logs = data.period_ai_logs || [];
    const tObj = TONES.find((t) => t.id === rsState.prefs.tone) || TONES[0];
    const hasAi = Boolean(aiBlock && aiBlock.ai_summary);
    const aiHtml = hasAi
      ? (typeof renderMarkdown === "function" ? renderMarkdown(aiBlock.ai_summary) : `<p>${_esc(aiBlock.ai_summary).replace(/\n+/g, "</p><p>")}</p>`)
      : `<div style="color:var(--rs-muted);font-size:13px;line-height:1.7">点击上方「AI 生成」按钮，即可用「<strong>${_esc(tObj.label)}</strong>」口吻结合本阶段真实数据与高光截图，为你提炼专属金句、3 个阶段关键词、人设称号与深度总结。</div>`;

    return `
      <div class="rs-card">
        <div class="rs-card-head">
          <div>
            <h4 class="rs-card-title">🎭 AI 阶段锐评 · ${_esc(tObj.label)}</h4>
            <div class="rs-card-sub">${hasAi ? `已缓存 · ${_esc((aiBlock.updated_at || "").slice(0, 16))}${aiBlock.model_used ? ` · ${_esc(aiBlock.model_used)}` : ""}` : "支持 4 种风格独立缓存，随时切换"}</div>
          </div>
          <div class="row-inline" style="gap:6px">
            ${hasAi ? `<button type="button" class="btn btn-sm btn-ghost" onclick="rsCopyAiSummary()">复制文案</button>` : ""}
            ${hasAi ? `<button type="button" class="btn btn-sm btn-ghost" onclick="rsClearCurrentAi()">清空此风格</button>` : ""}
          </div>
        </div>
        <div class="rs-ai-prose">${aiHtml}</div>
        ${(revs.length || logs.length) ? `
          <div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--rs-border)">
            <div style="font-size:13px;font-weight:800;margin-bottom:9px">📝 同期评测与冒险日志精选</div>
            <div class="rs-editorial-list">
              ${revs.slice(0, 3).map((r) => `
                <div class="rs-editorial-card" onclick="openGameDetail(${r.game_id})">
                  <div style="display:flex;justify-content:space-between;gap:6px;margin-bottom:4px">
                    <span class="rs-tag">✍️ 评测</span>
                    <span style="font-size:11px;color:var(--rs-muted)">${_esc(r.created_at)}</span>
                  </div>
                  <div class="rs-editorial-title">${_esc(r.title)}</div>
                  <div class="rs-editorial-excerpt">${_esc(r.excerpt)}</div>
                </div>
              `).join("")}
              ${logs.slice(0, 3).map((l) => `
                <div class="rs-editorial-card" onclick="openGameDetail(${l.game_id})">
                  <div style="display:flex;justify-content:space-between;gap:6px;margin-bottom:4px">
                    <span class="rs-tag">📜 日志 · ${l.hours}h</span>
                    <span style="font-size:11px;color:var(--rs-muted)">${_esc(l.started_at.slice(0, 10))}</span>
                  </div>
                  <div class="rs-editorial-title">${_esc(l.ai_title)}</div>
                  <div class="rs-editorial-excerpt">${_esc(l.excerpt)}</div>
                </div>
              `).join("")}
            </div>
          </div>
        ` : ""}
      </div>
    `;
  }

  /* ---------- Dedicated Receiptify Thermal Receipt View ---------- */
  function renderReceiptView(data) {
    const aiBlock = getActiveAiBlock(data);
    const qIn = document.getElementById("recapQuoteInput");
    const quote = (qIn && qIn.value.trim()) || (aiBlock && aiBlock.ai_quote) || data.default_quote || "";
    const top = (data.top_games || []).slice(0, 10);
    const ch = data.chronotype || {};
    const camps = data.camp_breakdown || [];
    const keywords = (aiBlock && aiBlock.keywords && aiBlock.keywords.length) ? aiBlock.keywords : (data.default_keywords || []);
    const orderNo = String((data.total_seconds || 2026) % 999999).padStart(6, "0");
    return `
      <div class="rs-receipt-paper">
        <div class="rs-rec-head">
          <div class="rs-rec-brand">GAMECHRONICLE</div>
          <div class="rs-rec-sub">*** ${_esc(data.label)} ***</div>
          <div class="rs-rec-sub">ORDER #${orderNo} · ${_esc(data.range_text)}</div>
          <div class="rs-rec-sub">PLAYER: ${_esc(data.user_nickname || "PLAYER")} · ${_esc((aiBlock && aiBlock.persona_title) || data.default_persona || "GAMER")}</div>
        </div>

        <div class="rs-rec-row head"><span>NO</span><span>GAME TITLE</span><span>HOURS</span></div>
        ${top.length ? top.map((g, i) => `
          <div class="rs-rec-row" style="cursor:pointer" onclick="openGameDetail(${g.id})">
            <span>${String(i + 1).padStart(2, "0")}</span>
            <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${_esc(g.name)}</span>
            <strong>${g.hours.toFixed(1)}h</strong>
          </div>
        `).join("") : `<div style="text-align:center;padding:14px 0;color:var(--rs-muted)">--- NO PLAYTIME ITEMS ---</div>`}

        <div class="rs-rec-div"></div>
        <div class="rs-rec-total"><span>ITEM COUNT</span><span>${data.games_played} GAMES</span></div>
        <div class="rs-rec-total"><span>TOTAL PLAYTIME</span><span>${data.total_hours} HRS</span></div>
        <div class="rs-rec-row"><span></span><span>SESSIONS / SHOTS</span><span>${data.total_sessions} / ${data.screenshots_count}</span></div>
        <div class="rs-rec-row"><span></span><span>ACHIEVEMENTS</span><span>${data.achievements_unlocked} (${data.rare_achievements} RARE)</span></div>
        <div class="rs-rec-row"><span></span><span>COMPLETED / 100%</span><span>${data.completed_count} / ${data.perfect_count}</span></div>

        ${camps.length ? `
          <div class="rs-rec-div"></div>
          <div style="font-size:11px;font-weight:700;color:var(--rs-muted);margin-bottom:4px">PLATFORM SHARE</div>
          ${camps.map((c) => `<div class="rs-rec-row"><span>•</span><span>${_esc(c.name)}</span><span>${c.share_pct}%</span></div>`).join("")}
        ` : ""}

        <div class="rs-rec-div"></div>
        <div style="font-size:12px;line-height:1.6">
          <div><strong>CHRONOTYPE:</strong> ${_esc(ch.label || "GAMER")}</div>
          ${keywords.length ? `<div><strong>TAGS:</strong> ${keywords.map((k) => `#${_esc(k)}`).join(" ")}</div>` : ""}
          ${quote ? `<div style="margin-top:8px;padding:8px;border:1px dashed rgba(25,25,25,0.3);font-style:italic">“${_esc(quote)}”</div>` : ""}
        </div>

        <div class="rs-rec-barcode"></div>
        <div style="text-align:center;font-size:11px;letter-spacing:0.16em;color:var(--rs-muted)">GC-${_esc((data.start_date || "").replace(/-/g, ""))}-${orderNo}</div>
        <div style="text-align:center;font-size:11px;margin-top:6px">THANK YOU FOR PLAYING! SAVE OFTEN ★</div>
      </div>
    `;
  }

  /* ---------- Interactive 7-Slide Story Deck (Spotify Wrapped Style) ---------- */
  function buildStorySlides(data) {
    const aiBlock = getActiveAiBlock(data);
    const qIn = document.getElementById("recapQuoteInput");
    const quote = (qIn && qIn.value.trim()) || (aiBlock && aiBlock.ai_quote) || data.default_quote || "";
    const keywords = (aiBlock && aiBlock.keywords && aiBlock.keywords.length) ? aiBlock.keywords : (data.default_keywords || []);
    const persona = (aiBlock && aiBlock.persona_title) || data.default_persona || "次元旅人";
    const ch = data.champion;
    const awards = data.awards || [];
    const camps = data.camp_breakdown || [];
    const chrono = data.chronotype || {};
    const shots = (data.highlight_shots || []).slice(0, 6);
    const activeMonths = (data.buckets || []).filter((b) => b.seconds > 0 && b.top_game_name);

    return [
      {
        title: "序幕",
        bg: "linear-gradient(155deg, #0f172a 0%, #312e81 52%, #0e7490 100%)",
        html: `
          <div class="rs-story-kicker">GAMECHRONICLE STORY · ${_esc(data.range_text)}</div>
          <h2 class="rs-story-big">${_esc(data.user_nickname || "玩家")} 的<br/>${_esc(data.label)}</h2>
          <div class="rs-story-desc">在这段时间里，你一共跨越了 <strong>${data.games_played}</strong> 个世界，写下 <strong>${data.total_hours}</strong> 小时的专属冒险，定格了 <strong>${data.screenshots_count.toLocaleString()}</strong> 帧珍贵瞬间。</div>
          <div class="rs-hero-keywords">
            <span class="rs-kw-chip persona">✦ ${_esc(persona)}</span>
            ${keywords.map((k) => `<span class="rs-kw-chip">#${_esc(k)}</span>`).join("")}
          </div>
          ${quote ? `<div class="rs-quote-banner" style="margin-top:6px">“${_esc(quote)}”</div>` : ""}
        `,
      },
      {
        title: "绝对主角",
        bg: "linear-gradient(155deg, #1f1235 0%, #4c1d95 48%, #9d174d 100%)",
        html: ch ? `
          <div class="rs-story-kicker">CHAPTER 01 · YOUR #1 OBSESSION</div>
          <div style="display:grid;grid-template-columns:150px 1fr;gap:20px;align-items:center">
            <div style="aspect-ratio:3/4;border-radius:14px;overflow:hidden;border:2px solid rgba(255,255,255,0.35);cursor:pointer" onclick="openGameDetail(${ch.id})">
              ${_gameImg(ch) ? `<img src="${_esc(_gameImg(ch))}" style="width:100%;height:100%;object-fit:cover"/>` : `<div class="game-cover-fallback">${_esc(ch.name.slice(0, 2))}</div>`}
            </div>
            <div>
              <h2 class="rs-story-big" style="font-size:clamp(22px,3vw,32px)">《${_esc(ch.name)}》</h2>
              <div class="rs-story-desc" style="margin-top:10px">你为它倾注了 <strong style="color:#fde047;font-size:22px">${ch.hours} 小时</strong>，占据整个阶段 <strong>${ch.share_pct}%</strong> 的游戏生命。</div>
              <div style="margin-top:10px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px;opacity:0.9">${_renderRarityBadge(ch)}<span>平台：${_esc(_formatRecapPlat(ch.platform, ch.sub_platform))}${ch.screenshots ? ` · 留下 ${ch.screenshots} 张画面` : ""}</span></div>
            </div>
          </div>
        ` : `<div class="rs-story-kicker">CHAPTER 01</div><h2 class="rs-story-big">新的冒险正待启程</h2><div class="rs-story-desc">该时间段暂无游玩时长数据，切换至「今年」或「全部历程」即可观看完整故事！</div>`,
      },
      {
        title: "阵营版图",
        bg: "linear-gradient(155deg, #06283d 0%, #134e4a 52%, #1e3a8a 100%)",
        html: `
          <div class="rs-story-kicker">CHAPTER 02 · PLATFORM REALMS</div>
          <h2 class="rs-story-big">${camps.length ? `你的主场是「${_esc(camps[0].name)}」` : "多平台自由漫游"}</h2>
          <div class="rs-story-desc">${camps.length ? `贡献了 ${camps[0].hours} 小时（${camps[0].share_pct}%），横跨 ${(data.platforms || []).length} 个游戏平台。` : "暂无平台分布"}</div>
          <div style="display:flex;flex-direction:column;gap:8px;margin-top:6px">
            ${camps.slice(0, 5).map((c) => `
              <div>
                <div style="display:flex;justify-content:space-between;font-size:13px;font-weight:700;margin-bottom:3px">
                  <span>${_esc(c.icon)} ${_esc(c.name)} (${c.games}款)</span>
                  <span>${c.hours}h · ${c.share_pct}%</span>
                </div>
                <div style="height:10px;border-radius:999px;background:rgba(255,255,255,0.14);overflow:hidden">
                  <div style="height:100%;width:${Math.max(4, c.share_pct)}%;background:${c.color};border-radius:999px"></div>
                </div>
              </div>
            `).join("")}
          </div>
        `,
      },
      {
        title: "时光月历",
        bg: "linear-gradient(155deg, #1e1b4b 0%, #3730a3 50%, #0f172a 100%)",
        html: `
          <div class="rs-story-kicker">CHAPTER 03 · MONTHLY CHRONICLE</div>
          <h2 class="rs-story-big">${data.peak_bucket && data.peak_bucket.seconds > 0 ? `${_esc(data.peak_bucket.label)} 是你最燃的时刻` : "你的时段足迹"}</h2>
          <div class="rs-story-desc">${data.peak_bucket && data.peak_bucket.top_game_name ? `该时段狂玩 ${data.peak_bucket.hours} 小时，主打《${_esc(data.peak_bucket.top_game_name)}》。` : "翻看每个时段陪伴你的本命作品"}</div>
          <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:8px;margin-top:4px">
            ${activeMonths.slice(0, 6).map((b) => `
              <div style="background:rgba(255,255,255,0.1);border-radius:10px;overflow:hidden;border:1px solid rgba(255,255,255,0.18)">
                <div style="aspect-ratio:1/1;background:#0f172a;overflow:hidden">
                  ${_bucketImg(b) ? `<img src="${_esc(_bucketImg(b))}" style="width:100%;height:100%;object-fit:cover"/>` : ""}
                </div>
                <div style="padding:5px 6px;font-size:11px">
                  <div style="font-weight:800;color:#7dd3fc">${_esc(b.label)} · ${b.hours}h</div>
                  <div style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${_esc(b.top_game_name)}</div>
                </div>
              </div>
            `).join("")}
          </div>
        `,
      },
      {
        title: "颁奖典礼",
        bg: "linear-gradient(155deg, #27150a 0%, #7c2d12 52%, #1e1b4b 100%)",
        html: `
          <div class="rs-story-kicker">CHAPTER 04 · HALL OF AWARDS</div>
          <h2 class="rs-story-big">本阶段专属颁奖礼</h2>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px">
            ${awards.slice(0, 4).map((a) => `
              <div style="background:rgba(255,255,255,0.1);border:1px solid rgba(255,255,255,0.18);border-radius:12px;padding:11px 12px">
                <div style="font-size:12px;font-weight:800;color:#fde047">${_esc(a.badge)}</div>
                <div style="font-size:14.5px;font-weight:900;margin-top:3px">${_esc(a.game_name)}</div>
                <div style="font-size:12px;opacity:0.86;margin-top:3px">${_esc(a.metric)}</div>
              </div>
            `).join("") || `<div class="rs-story-desc">继续记录游玩历程，解锁全部 6 项趣味大奖！</div>`}
          </div>
        `,
      },
      {
        title: "生物钟与相册",
        bg: "linear-gradient(155deg, #091e2e 0%, #164e63 50%, #3b0764 100%)",
        html: `
          <div class="rs-story-kicker">CHAPTER 05 · RHYTHM & MEMORIES</div>
          <h2 class="rs-story-big">${_esc(chrono.icon || "🎮")} ${_esc(chrono.label || "全天候玩家")}</h2>
          <div class="rs-story-desc">${_esc(chrono.summary || "")}</div>
          ${shots.length ? `
            <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:2px">
              ${shots.map((s) => `<div style="aspect-ratio:16/9;overflow:hidden;border-radius:8px;border:1px solid rgba(255,255,255,0.22);background:rgba(0,0,0,0.3);cursor:pointer" onclick="openLightboxById(${s.id}, 'recap_hl')"><img src="${_esc(_shotThumb(s))}" style="width:100%;height:100%;object-fit:cover;display:block"/></div>`).join("")}
            </div>
          ` : ""}
        `,
      },
      {
        title: "终章寄语",
        bg: "linear-gradient(155deg, #1b0b2e 0%, #831843 52%, #1e293b 100%)",
        html: `
          <div class="rs-story-kicker">EPILOGUE · NEXT CHAPTER AWAITS</div>
          <h2 class="rs-story-big">✦ ${_esc(persona)}</h2>
          <div class="rs-quote-banner">“${_esc(quote)}”</div>
          <div class="rs-story-desc" style="max-height:165px;overflow-y:auto">
            ${aiBlock && aiBlock.ai_summary ? _esc(aiBlock.ai_summary).replace(/\n+/g, "<br/><br/>") : "每一次按下手柄与键鼠，都在构筑独一无二的游戏记忆。点击下方即可导出当前风格的专属高清纪念海报！"}
          </div>
          <div class="row-inline" style="gap:10px;margin-top:6px">
            <button type="button" class="rs-story-nav-btn" style="background:#ffffff;color:#0f172a" onclick="exportStyledRecapPoster()">🖼 一键导出当前风格海报</button>
            <button type="button" class="rs-story-nav-btn" onclick="rsSetLayout('bento')">🍱 回到完整 Bento 看板</button>
          </div>
        `,
      },
    ];
  }

  function renderStoryLayout(data) {
    // Recap Film 2.0: cinematic full-screen film launcher (old 7-slide deck replaced)
    if (typeof window.gcPlayRecapFilm === "function") {
      const top = (data.top_games || []).slice(0, 6);
      const mosaic = top.length
        ? Array.from({ length: 6 }, (_, i) => {
          const u = _gameImg(top[i % top.length]);
          return u ? `<img src="${_esc(u)}" alt=""/>` : `<div></div>`;
        }).join("")
        : "";
      const chapters = ["开机", "数字揭晓"];
      const hasData = Number(data.total_hours || 0) > 0 || Number(data.games_played || 0) > 0;
      if ((data.top_games || []).length >= 3) chapters.push("游戏星系");
      if (data.champion) chapters.push("绝对主角");
      for (const m of (data.story_moments || []).slice(0, 4)) chapters.push(m.kicker || "故事切片");
      if ((data.awards || []).length) chapters.push("颁奖典礼");
      if (hasData || Number(data.screenshots_count || 0) > 0) chapters.push("色彩 DNA");
      if (hasData) chapters.push("片尾字幕");
      chapters.push("存档");
      return `
        <div class="rf-launcher" onclick="gcPlayRecapFilm()">
          <div class="rf-launcher-mosaic">${mosaic}</div>
          <div class="rf-launcher-inner">
            <div class="rf-launcher-kicker">GAMECHRONICLE FILM · ${_esc(data.range_text)}</div>
            <h2 class="rf-launcher-title">${_esc(data.user_nickname || "玩家")} 的<br/>${_esc(data.label)}</h2>
            <button type="button" class="rf-launcher-play" title="播放年度短片" onclick="event.stopPropagation(); gcPlayRecapFilm()">▶</button>
            <div class="rf-launcher-chapters">${chapters.map((c, i) => `<span>${String(i + 1).padStart(2, "0")} ${_esc(c)}</span>`).join("")}</div>
            <div class="rf-launcher-hint">全屏播放 · 点击左/右翻页 · 按住暂停 · 支持键盘 ← → 与手柄 · Esc 退出</div>
          </div>
        </div>
      `;
    }
    const slides = buildStorySlides(data);
    rsState.storyIdx = Math.max(0, Math.min(slides.length - 1, rsState.storyIdx));
    const cur = slides[rsState.storyIdx];
    return `
      <div class="rs-story-shell" style="background:${cur.bg}">
        <div class="rs-story-progress" style="grid-template-columns:repeat(${slides.length}, 1fr)">
          ${slides.map((s, i) => `
            <div class="rs-story-bar ${i < rsState.storyIdx ? "done" : (i === rsState.storyIdx ? "active" : "")}" onclick="rsJumpStory(${i})" title="${_esc(s.title)}">
              <div class="rs-story-bar-fill"></div>
            </div>
          `).join("")}
        </div>
        <div class="rs-story-top">
          <span>${rsState.storyIdx + 1} / ${slides.length} · ${_esc(cur.title)}</span>
          <span style="opacity:0.75">键盘 ← / → 也可翻页</span>
        </div>
        <div class="rs-story-slide">${cur.html}</div>
        <div class="rs-story-foot">
          <button type="button" class="rs-story-nav-btn" onclick="rsStepStory(-1)" ${rsState.storyIdx <= 0 ? "disabled" : ""}>← 上一页</button>
          <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:center">
            ${slides.map((s, i) => `<button type="button" class="rs-story-nav-btn" style="padding:4px 9px;font-size:11.5px;${i === rsState.storyIdx ? "background:rgba(255,255,255,0.3)" : "opacity:0.7"}" onclick="rsJumpStory(${i})">${_esc(s.title)}</button>`).join("")}
          </div>
          <button type="button" class="rs-story-nav-btn" onclick="rsStepStory(1)" ${rsState.storyIdx >= slides.length - 1 ? "disabled" : ""}>下一页 →</button>
        </div>
      </div>
    `;
  }

  /* ---------- Main Studio Renderer ---------- */
  function renderRecapStudio(data) {
    const root = document.getElementById("recapStudioRoot");
    if (!root || !data) return;
    rsState.lastData = data;
    // Prune picked highlight shot IDs that don't exist in the current period/source view
    const validShotIds = new Set((data.highlight_shots || []).map((s) => s.id));
    for (const sid of [...rsState.pickedShotIds]) {
      if (!validShotIds.has(sid)) rsState.pickedShotIds.delete(sid);
    }
    syncToolbarActiveStates();
    syncQuoteAndAiInputs(data);

    const layout = rsState.prefs.layout || "bento";
    const style = rsState.prefs.style || "theme";

    let inner = "";
    if (layout === "story") {
      inner = renderStoryLayout(data);
    } else if (style === "receipt" && (layout === "strip" || layout === "bento")) {
      // Thermal Receipt shines best as a crisp centered receipt alongside optional photo/calendar drawer in Bento!
      if (layout === "strip") {
        inner = renderReceiptView(data);
      } else {
        inner = `
          <div class="rs-bento">
            <div class="rs-span-6">${renderReceiptView(data)}</div>
            <div class="rs-span-6" style="display:flex;flex-direction:column;gap:14px">
              ${renderAwardsModule(data)}
              ${renderChronotypeModule(data)}
              ${renderEditorialAndAiModule(data)}
            </div>
            <div class="rs-span-12">${renderCalendarWallModule(data)}</div>
            ${(data.highlight_shots || []).length ? `<div class="rs-span-12">${renderPhotoWallModule(data)}</div>` : ""}
          </div>
        `;
      }
    } else if (layout === "magazine") {
      const issueCode = (data.end_date || "2026").replace(/-/g, "").slice(0, 6);
      inner = `
        <div class="rs-mag-masthead">
          <div>
            <div class="rs-mag-brand">GAMECHRONICLE WEEKLY</div>
            <div class="rs-mag-meta">SPECIAL FEATURE ISSUE #${_esc(issueCode)} · ${_esc(data.range_text)}</div>
          </div>
          <div class="rs-mag-meta">EDITOR: ${_esc(data.user_nickname || "PLAYER")} · ${data.total_hours} HOURS LOGGED</div>
        </div>
        <div style="margin-bottom:16px">${renderHeroModule(data)}</div>
        <div class="rs-mag-grid">
          <div class="rs-mag-col">
            ${renderChampionModule(data)}
            ${renderTopGamesModule(data)}
            ${renderCalendarWallModule(data)}
            ${renderPhotoWallModule(data)}
          </div>
          <div class="rs-mag-col">
            ${renderEditorialAndAiModule(data)}
            ${renderYoyModule(data)}
            ${renderAwardsModule(data)}
            ${renderCampModule(data)}
            ${renderChronotypeModule(data)}
            ${renderRadarAndEraModule(data)}
          </div>
        </div>
      `;
    } else if (layout === "strip") {
      inner = `
        <div class="rs-strip-wrap">
          <div data-layout-card="hero">${renderHeroModule(data)}</div>
          <div data-layout-card="champion">${renderChampionModule(data)}</div>
          <div data-layout-card="yoy">${renderYoyModule(data)}</div>
          <div data-layout-card="top_games">${renderTopGamesModule(data)}</div>
          ${(data.awards || []).length ? `<div data-layout-card="awards">${renderAwardsModule(data)}</div>` : ""}
          <div data-layout-card="camp">${renderCampModule(data)}</div>
          <div data-layout-card="radar_era">${renderRadarAndEraModule(data)}</div>
          <div data-layout-card="calendar">${renderCalendarWallModule(data)}</div>
          <div data-layout-card="chronotype">${renderChronotypeModule(data)}</div>
          ${(data.highlight_shots || []).length ? `<div data-layout-card="photos">${renderPhotoWallModule(data)}</div>` : ""}
          <div data-layout-card="editorial_ai">${renderEditorialAndAiModule(data)}</div>
        </div>
      `;
    } else {
      // Default: Full-Width Responsive 12-Col Bento Dashboard (every card independently draggable & resizable!)
      inner = `
        <div class="rs-bento">
          <div class="rs-span-12" data-layout-card="hero">${renderHeroModule(data)}</div>
          <div class="rs-span-7" data-layout-card="champion">${renderChampionModule(data)}</div>
          <div class="rs-span-5" data-layout-card="yoy">${renderYoyModule(data)}</div>
          <div class="rs-span-12" data-layout-card="calendar">${renderCalendarWallModule(data)}</div>
          ${(data.awards || []).length ? `<div class="rs-span-12" data-layout-card="awards">${renderAwardsModule(data)}</div>` : ""}
          <div class="rs-span-7" data-layout-card="top_games">${renderTopGamesModule(data)}</div>
          <div class="rs-span-5" data-layout-card="camp">${renderCampModule(data)}</div>
          <div class="rs-span-6" data-layout-card="chronotype">${renderChronotypeModule(data)}</div>
          <div class="rs-span-6" data-layout-card="radar_era">${renderRadarAndEraModule(data)}</div>
          <div class="rs-span-12" data-layout-card="editorial_ai">${renderEditorialAndAiModule(data)}</div>
          ${(data.highlight_shots || []).length ? `<div class="rs-span-12" data-layout-card="photos">${renderPhotoWallModule(data)}</div>` : ""}
        </div>
      `;
    }

    const _prevWinY = window.scrollY || document.documentElement.scrollTop || 0;
    const _mainEl = document.querySelector(".main-area");
    const _prevMainY = _mainEl ? _mainEl.scrollTop : 0;
    if (document.activeElement && root.contains(document.activeElement)) {
      try { document.activeElement.blur(); } catch { }
    }
    root.innerHTML = `<div class="rs-stage" data-style="${_esc(style)}" data-layout="${_esc(layout)}">${inner}</div>`;
    if (typeof window.gcApplyRecapCustomLayout === "function") window.gcApplyRecapCustomLayout();
    const _restoreRecapScroll = () => {
      if (_mainEl && Math.abs(_mainEl.scrollTop - _prevMainY) > 2) _mainEl.scrollTop = _prevMainY;
      const curY = window.scrollY || document.documentElement.scrollTop || 0;
      if (Math.abs(curY - _prevWinY) > 2) window.scrollTo(0, _prevWinY);
    };
    _restoreRecapScroll();
    requestAnimationFrame(_restoreRecapScroll);
  }

  /* ---------- Interactive Controls ---------- */
  window.renderRecapStudio = renderRecapStudio;
  window.getRecapTone = () => rsState.prefs.tone || "warm";
  window.rsGetRecapData = () => rsState.lastData;
  window.rsGetActiveAiBlock = () => (rsState.lastData ? getActiveAiBlock(rsState.lastData) : null);

  window.rsSetLayout = (layoutId) => {
    if (!LAYOUTS.some((x) => x.id === layoutId)) return;
    rsState.prefs.layout = layoutId;
    savePrefs(rsState.prefs);
    if (window.playAnimeSfx) window.playAnimeSfx("click");
    if (rsState.lastData) renderRecapStudio(rsState.lastData);
  };

  window.rsSetStyle = (styleId) => {
    if (!STYLES.some((x) => x.id === styleId)) return;
    rsState.prefs.style = styleId;
    savePrefs(rsState.prefs);
    if (window.playAnimeSfx) window.playAnimeSfx("click");
    if (rsState.lastData) renderRecapStudio(rsState.lastData);
  };

  window.rsSetTone = (toneId) => {
    if (!TONES.some((x) => x.id === toneId)) return;
    rsState.prefs.tone = toneId;
    savePrefs(rsState.prefs);
    const qIn = document.getElementById("recapQuoteInput");
    if (qIn) delete qIn.dataset.userEdited;
    if (window.playAnimeSfx) window.playAnimeSfx("click");
    if (rsState.lastData) renderRecapStudio(rsState.lastData);
  };

  window.rsStepStory = (delta) => {
    if (!rsState.lastData) return;
    const slides = buildStorySlides(rsState.lastData);
    const nxt = Math.max(0, Math.min(slides.length - 1, rsState.storyIdx + delta));
    if (nxt === rsState.storyIdx) return;
    rsState.storyIdx = nxt;
    if (window.playAnimeSfx) window.playAnimeSfx("click");
    renderRecapStudio(rsState.lastData);
  };

  window.rsJumpStory = (idx) => {
    if (!rsState.lastData) return;
    rsState.storyIdx = Math.max(0, Number(idx) || 0);
    if (window.playAnimeSfx) window.playAnimeSfx("click");
    renderRecapStudio(rsState.lastData);
  };

  window.rsTogglePickShot = (shotId) => {
    if (rsState.pickedShotIds.has(shotId)) {
      rsState.pickedShotIds.delete(shotId);
    } else {
      if (rsState.pickedShotIds.size >= 6) {
        if (typeof toast === "function") toast("最多可自选 6 张高光画面进入导出海报", true);
        return;
      }
      rsState.pickedShotIds.add(shotId);
    }
    if (window.playAnimeSfx) window.playAnimeSfx("click");
    if (rsState.lastData) renderRecapStudio(rsState.lastData);
  };

  window.rsToggleExportsDrawer = () => {
    rsState.exportsOpen = !rsState.exportsOpen;
    syncToolbarActiveStates();
  };

  window.rsCopyAiSummary = async () => {
    const aiBlock = getActiveAiBlock(rsState.lastData);
    if (!aiBlock || !aiBlock.ai_summary) return;
    const txt = `${aiBlock.ai_quote ? `「${aiBlock.ai_quote}」\n\n` : ""}${aiBlock.ai_summary}`;
    try {
      await navigator.clipboard.writeText(txt);
      if (typeof toast === "function") toast("已复制本阶段 AI 文案到剪贴板");
    } catch {
      if (typeof toast === "function") toast("复制失败，请手动选中文本", true);
    }
  };

  window.rsClearCurrentAi = async () => {
    const ok = typeof showConfirm === "function"
      ? await showConfirm("确定清空当前风格与时间段的 AI 总结缓存吗？", { title: "清空 AI 缓存", okText: "确认清空", danger: false })
      : confirm("确定清空当前 AI 总结缓存吗？");
    if (!ok) return;
    try {
      await api("/api/recap/ai-cache/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          period_type: window.state.recapPeriod,
          start_date: window.state.recapStart || null,
          end_date: window.state.recapEnd || null,
          source_ids: getEnabledSourceIds(),
          tone: rsState.prefs.tone,
        }),
      });
      const qIn = document.getElementById("recapQuoteInput");
      if (qIn) { qIn.value = ""; delete qIn.dataset.userEdited; }
      if (typeof toast === "function") toast("已清空当前风格的 AI 总结缓存");
      if (typeof loadRecap === "function") await loadRecap();
    } catch (e) {
      if (typeof toast === "function") toast(e.message, true);
    }
  };

  /* ---------- Export Module Config Modal ---------- */
  window.openRecapExportConfigModal = () => {
    const box = document.getElementById("rsExportModulesList");
    if (box) {
      box.innerHTML = EXPORT_MODULE_DEFS.map((m) => `
        <label class="rs-export-mod-item">
          <input type="checkbox" data-mod="${m.key}" ${rsState.prefs.exportModules[m.key] ? "checked" : ""} />
          <span>${_esc(m.label)}</span>
        </label>
      `).join("");
      box.querySelectorAll("input[type=checkbox]").forEach((chk) => {
        chk.addEventListener("change", () => {
          rsState.prefs.exportModules[chk.dataset.mod] = chk.checked;
          savePrefs(rsState.prefs);
        });
      });
    }
    const hint = document.getElementById("rsExportStyleHint");
    if (hint) {
      const sObj = STYLES.find((x) => x.id === rsState.prefs.style) || STYLES[0];
      hint.textContent = `当前导出视觉风格：${sObj.label}（可切换工具栏视觉风格后再次导出）`;
    }
    if (typeof openModal === "function") openModal("recapExportModal");
  };

  /* ---------- High-DPI Multi-Style HTML5 Canvas 2D PNG Exporter ---------- */
  function loadCanvasImg(url, timeoutMs = 4000) {
    return new Promise((resolve) => {
      if (!url) return resolve(null);
      // Only load same-origin media so canvas.toBlob() can never throw CORS SecurityError!
      const isSameOrigin = url.startsWith("/") || url.startsWith(window.location.origin);
      if (!isSameOrigin) return resolve(null);
      const img = new Image();
      let settled = false;
      const done = (v) => { if (!settled) { settled = true; clearTimeout(tm); resolve(v); } };
      const tm = setTimeout(() => done(null), timeoutMs);
      img.onload = () => done(img);
      img.onerror = () => done(null);
      img.src = url;
    });
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    const rad = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  function drawCoverImage(ctx, img, x, y, w, h, r = 10) {
    ctx.save();
    roundRectPath(ctx, x, y, w, h, r);
    ctx.clip();
    if (img && img.naturalWidth && img.naturalHeight) {
      const ir = img.naturalWidth / img.naturalHeight;
      const tr = w / h;
      let sx = 0, sy = 0, sw = img.naturalWidth, sh = img.naturalHeight;
      if (ir > tr) {
        sw = img.naturalHeight * tr;
        sx = (img.naturalWidth - sw) / 2;
      } else {
        sh = img.naturalWidth / tr;
        sy = (img.naturalHeight - sh) / 2;
      }
      ctx.drawImage(img, sx, sy, sw, sh, x, y, w, h);
    } else {
      ctx.fillStyle = "rgba(127,127,127,0.22)";
      ctx.fillRect(x, y, w, h);
    }
    ctx.restore();
  }

  function wrapLines(ctx, text, maxW, maxLines = 4) {
    const chars = Array.from(String(text || ""));
    const lines = [];
    let cur = "";
    for (const ch of chars) {
      if (ch === "\n") {
        lines.push(cur);
        cur = "";
        if (lines.length >= maxLines) break;
        continue;
      }
      const test = cur + ch;
      if (ctx.measureText(test).width > maxW && cur) {
        lines.push(cur);
        cur = ch;
        if (lines.length >= maxLines) break;
      } else {
        cur = test;
      }
    }
    if (cur && lines.length < maxLines) lines.push(cur);
    return lines;
  }

  function getPosterPalette(style) {
    if (style === "journal") {
      return { bg: "#fffaf2", card: "#ffffff", soft: "#fdf2f8", border: "#f2bdd5", text: "#2e2032", muted: "#6c546e", accent: "#e11d74", accent2: "#f59e0b", accentInk: "#ffffff", isDark: false };
    }
    if (style === "receipt") {
      return { bg: "#f5f2e8", card: "#faf8f1", soft: "#efeadd", border: "#999488", text: "#191919", muted: "#4b4b45", accent: "#191919", accent2: "#c2410c", accentInk: "#faf8f1", isDark: false };
    }
    if (style === "cyber") {
      return { bg: "#080c18", card: "#101930", soft: "#152340", border: "#22d3ee", text: "#f1f5f9", muted: "#94a3b8", accent: "#22d3ee", accent2: "#f472b6", accentInk: "#04131c", isDark: true };
    }
    if (style === "magazine") {
      return { bg: "#fcfbf7", card: "#ffffff", soft: "#f4f1e8", border: "#18181b", text: "#18181b", muted: "#52525b", accent: "#c81e3a", accent2: "#0f766e", accentInk: "#ffffff", isDark: false };
    }
    // theme: sample live CSS variables cleanly with high-contrast accentInk
    const cs = getComputedStyle(document.documentElement);
    const modeLight = document.documentElement.dataset.themeMode === "light";
    return {
      bg: cs.getPropertyValue("--bg").trim() || (modeLight ? "#f4f7fb" : "#0b1410"),
      card: cs.getPropertyValue("--surface").trim() || (modeLight ? "#ffffff" : "#122119"),
      soft: cs.getPropertyValue("--bg-soft").trim() || (modeLight ? "#eef2f8" : "#182c21"),
      border: cs.getPropertyValue("--border").trim() || (modeLight ? "#d4deec" : "#274434"),
      text: cs.getPropertyValue("--text").trim() || (modeLight ? "#182230" : "#eef7f1"),
      muted: cs.getPropertyValue("--text-muted").trim() || (modeLight ? "#5b6b82" : "#95b2a1"),
      accent: cs.getPropertyValue("--accent").trim() || "#10b981",
      accent2: cs.getPropertyValue("--cyan").trim() || "#38bdf8",
      accentInk: cs.getPropertyValue("--accent-ink").trim() || (modeLight ? "#ffffff" : "#07140b"),
      isDark: !modeLight,
    };
  }

  async function renderReceiptCanvas(data, quote, aiBlock) {
    const W = 900;
    const top = (data.top_games || []).slice(0, 10);
    const camps = (data.camp_breakdown || []).slice(0, 5);
    const H = 680 + top.length * 44 + camps.length * 36 + (quote ? 120 : 0);
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d");

    ctx.fillStyle = "#e7e3d6";
    ctx.fillRect(0, 0, W, H);
    const px = 70, pw = W - 140, py = 40, ph = H - 80;
    ctx.fillStyle = "#faf8f1";
    ctx.fillRect(px, py, pw, ph);

    // Sawtooth top & bottom edges
    ctx.fillStyle = "#faf8f1";
    for (let x = px; x < px + pw; x += 24) {
      ctx.beginPath(); ctx.moveTo(x, py); ctx.lineTo(x + 12, py - 14); ctx.lineTo(x + 24, py); ctx.fill();
      ctx.beginPath(); ctx.moveTo(x, py + ph); ctx.lineTo(x + 12, py + ph + 14); ctx.lineTo(x + 24, py + ph); ctx.fill();
    }

    const mono = 'ui-monospace, Consolas, "Microsoft YaHei", monospace';
    let y = py + 54;
    ctx.fillStyle = "#191919";
    ctx.textAlign = "center";
    ctx.font = `900 36px ${mono}`;
    ctx.fillText("GAMECHRONICLE", W / 2, y);
    y += 34;
    ctx.font = `700 20px ${mono}`;
    ctx.fillText(`*** ${data.label} ***`, W / 2, y);
    y += 28;
    ctx.fillStyle = "#52524c";
    ctx.font = `600 16px ${mono}`;
    ctx.fillText(`${data.range_text}  ·  PLAYER: ${data.user_nickname || "PLAYER"}`, W / 2, y);
    y += 28;

    const dash = () => {
      ctx.save();
      ctx.setLineDash([7, 6]);
      ctx.strokeStyle = "#8a8579";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(px + 34, y); ctx.lineTo(px + pw - 34, y); ctx.stroke();
      ctx.restore();
      y += 26;
    };
    dash();

    ctx.textAlign = "left";
    ctx.fillStyle = "#52524c";
    ctx.font = `700 16px ${mono}`;
    ctx.fillText("NO   GAME TITLE", px + 36, y);
    ctx.textAlign = "right";
    ctx.fillText("HOURS", px + pw - 36, y);
    y += 32;

    ctx.fillStyle = "#191919";
    ctx.font = `600 19px ${mono}`;
    for (let i = 0; i < top.length; i++) {
      const g = top[i];
      ctx.textAlign = "left";
      const nm = g.name.length > 26 ? g.name.slice(0, 25) + "…" : g.name;
      ctx.fillText(`${String(i + 1).padStart(2, "0")}   ${nm}`, px + 36, y);
      ctx.textAlign = "right";
      ctx.fillText(`${Number(g.hours || 0).toFixed(1)}h`, px + pw - 36, y);
      y += 42;
    }
    dash();

    ctx.font = `900 22px ${mono}`;
    ctx.textAlign = "left"; ctx.fillText("TOTAL PLAYTIME", px + 36, y);
    ctx.textAlign = "right"; ctx.fillText(`${data.total_hours} HRS`, px + pw - 36, y);
    y += 34;
    ctx.font = `700 18px ${mono}`;
    ctx.textAlign = "left"; ctx.fillText("GAMES PLAYED / SESSIONS", px + 36, y);
    ctx.textAlign = "right"; ctx.fillText(`${data.games_played} / ${data.total_sessions}`, px + pw - 36, y);
    y += 30;
    ctx.textAlign = "left"; ctx.fillText("ACHIEVEMENTS / SHOTS", px + 36, y);
    ctx.textAlign = "right"; ctx.fillText(`${data.achievements_unlocked} / ${data.screenshots_count}`, px + pw - 36, y);
    y += 28;

    if (camps.length) {
      dash();
      ctx.font = `700 17px ${mono}`;
      for (const c of camps) {
        ctx.textAlign = "left"; ctx.fillText(`• ${c.name}`, px + 36, y);
        ctx.textAlign = "right"; ctx.fillText(`${c.hours}h (${c.share_pct}%)`, px + pw - 36, y);
        y += 32;
      }
    }

    if (quote) {
      dash();
      ctx.textAlign = "left";
      ctx.font = `700 18px "Microsoft YaHei", sans-serif`;
      const qlines = wrapLines(ctx, `“${quote}”`, pw - 80, 3);
      for (const ln of qlines) {
        ctx.fillText(ln, px + 36, y);
        y += 28;
      }
    }

    y += 18;
    // Barcode
    const bx = W / 2 - 200;
    let cx = bx;
    const widths = [3, 2, 5, 2, 1, 4, 2, 6, 2, 3, 1, 5, 3, 2, 4, 2, 2, 5, 1, 3, 4, 2, 5, 2, 3, 2, 6, 1, 4, 2, 3, 2];
    ctx.fillStyle = "#191919";
    for (let i = 0; i < widths.length * 2 && cx < bx + 400; i++) {
      const wBar = widths[i % widths.length] * 2;
      if (i % 2 === 0) ctx.fillRect(cx, y, wBar, 62);
      cx += wBar + 2;
    }
    y += 88;
    ctx.textAlign = "center";
    ctx.fillStyle = "#52524c";
    ctx.font = `600 16px ${mono}`;
    ctx.fillText("THANK YOU FOR PLAYING · GAMECHRONICLE", W / 2, y);
    return canvas;
  }

  async function renderStyledPosterCanvas(data) {
    const style = rsState.prefs.style || "theme";
    const mods = rsState.prefs.exportModules || DEFAULT_PREFS.exportModules;
    const aiBlock = getActiveAiBlock(data);
    const qIn = document.getElementById("recapQuoteInput");
    const quote = (qIn && qIn.value.trim()) || (aiBlock && aiBlock.ai_quote) || data.default_quote || "";

    if (style === "receipt") {
      return renderReceiptCanvas(data, quote, aiBlock);
    }

    const pal = getPosterPalette(style);
    const W = 1240;
    const pad = 44;
    const innerW = W - pad * 2;
    const sans = '"Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif';

    const top = (data.top_games || []).slice(0, 6);
    const awards = (data.awards || []).slice(0, 6);
    const buckets = (data.buckets || []).slice(0, 12);
    const camps = (data.camp_breakdown || []).slice(0, 5);
    const allShots = data.highlight_shots || [];
    const chosenShots = rsState.pickedShotIds.size > 0
      ? allShots.filter((s) => rsState.pickedShotIds.has(s.id)).slice(0, 6)
      : allShots.slice(0, 6);

    // Preload covers & chosen highlight images in parallel
    const imgCache = new Map();
    const urls = new Set();
    if (data.champion && _gameImg(data.champion)) urls.add(_gameImg(data.champion));
    for (const g of top) { const u = _gameImg(g); if (u) urls.add(u); }
    for (const a of awards) { const u = _gameImg(a); if (u) urls.add(u); }
    for (const b of buckets) { const u = _bucketImg(b); if (u) urls.add(u); }
    for (const s of chosenShots) urls.add(_shotThumb(s));
    await Promise.all([...urls].map(async (u) => { imgCache.set(u, await loadCanvasImg(u)); }));

    // Calculate dynamic total height with generous safety headroom (trimmed cleanly at the end)
    let estH = 400; // Hero
    if (mods.champion && data.champion) estH += 290;
    if (mods.yoy) estH += 190;
    if (mods.calendar && buckets.length) estH += 100 + Math.ceil(buckets.length / Math.min(6, Math.max(3, buckets.length))) * 170;
    if (mods.awards && awards.length) estH += 120 + Math.ceil(awards.length / 2) * 120;
    if (mods.top_games && top.length) estH += 380;
    if (mods.camps && camps.length) estH += 190;
    if (mods.chronotype) estH += 220;
    if (mods.photos && chosenShots.length) estH += 120 + Math.ceil(chosenShots.length / 3) * 230;
    if (mods.ai_summary && aiBlock && aiBlock.ai_summary) estH += 260;
    estH += 260; // footer + headroom

    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = estH;
    const ctx = canvas.getContext("2d");

    // Background
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, W, estH);
    if (style === "journal") {
      ctx.fillStyle = "rgba(225,29,116,0.12)";
      for (let gx = 20; gx < W; gx += 28) for (let gy = 20; gy < estH; gy += 28) ctx.fillRect(gx, gy, 2, 2);
    } else if (style === "cyber") {
      ctx.fillStyle = "rgba(255,255,255,0.03)";
      for (let gy = 0; gy < estH; gy += 4) ctx.fillRect(0, gy, W, 1);
    }

    let y = pad;

    const drawCard = (h) => {
      ctx.save();
      roundRectPath(ctx, pad, y, innerW, h, style === "magazine" ? 8 : 20);
      ctx.fillStyle = pal.card;
      ctx.fill();
      ctx.lineWidth = style === "cyber" ? 1.8 : 1.2;
      ctx.strokeStyle = pal.border;
      ctx.stroke();
      ctx.restore();
    };

    // 1. Hero Banner
    const heroH = 310;
    ctx.save();
    roundRectPath(ctx, pad, y, innerW, heroH, 22);
    ctx.clip();
    const grad = ctx.createLinearGradient(pad, y, pad + innerW, y + heroH);
    grad.addColorStop(0, style === "cyber" ? "#0b1433" : "#111e33");
    grad.addColorStop(1, style === "magazine" ? "#450a18" : "#251442");
    ctx.fillStyle = grad;
    ctx.fillRect(pad, y, innerW, heroH);
    // Mosaic covers behind hero
    if (top.length) {
      ctx.globalAlpha = 0.28;
      const cw = innerW / 6;
      for (let i = 0; i < 6; i++) {
        const im = imgCache.get(_gameImg(top[i % top.length]));
        if (im) drawCoverImage(ctx, im, pad + i * cw, y, cw, heroH, 0);
      }
      ctx.globalAlpha = 1;
    }
    const scrim = ctx.createLinearGradient(0, y, 0, y + heroH);
    scrim.addColorStop(0, "rgba(8,12,24,0.38)");
    scrim.addColorStop(1, "rgba(8,12,24,0.92)");
    ctx.fillStyle = scrim;
    ctx.fillRect(pad, y, innerW, heroH);

    ctx.fillStyle = "rgba(255,255,255,0.85)";
    ctx.font = `700 18px ${sans}`;
    ctx.fillText(`${data.user_nickname || "玩家"} 的游戏编年史 · ${data.range_text}`, pad + 32, y + 54);
    ctx.fillStyle = "#ffffff";
    ctx.font = `900 44px ${sans}`;
    ctx.fillText(data.label, pad + 32, y + 112);

    // Keywords pills
    const persona = (aiBlock && aiBlock.persona_title) || data.default_persona || "";
    const kws = ((aiBlock && aiBlock.keywords && aiBlock.keywords.length) ? aiBlock.keywords : (data.default_keywords || [])).slice(0, 3);
    let kx = pad + 32;
    const pills = [persona ? `✦ ${persona}` : "", ...kws.map((k) => `#${k}`)].filter(Boolean);
    ctx.font = `700 16px ${sans}`;
    pills.forEach((p, idx) => {
      const tw = ctx.measureText(p).width + 24;
      roundRectPath(ctx, kx, y + 132, tw, 32, 16);
      ctx.fillStyle = idx === 0 ? pal.accent : "rgba(255,255,255,0.18)";
      ctx.fill();
      ctx.fillStyle = idx === 0 ? (pal.accentInk || "#ffffff") : "#f8fafc";
      ctx.fillText(p, kx + 12, y + 153);
      kx += tw + 10;
    });

    // Right KPI pills
    const kpis = [
      [String(data.total_hours) + "h", "累计时长"],
      [String(data.games_played), "玩过游戏"],
      [String(data.achievements_unlocked || data.highlights_count), data.achievements_unlocked ? "解锁成就" : "高光抓拍"],
    ];
    kpis.forEach(([v, l], idx) => {
      const bx = pad + innerW - 32 - (3 - idx) * 140 + 10;
      roundRectPath(ctx, bx, y + 48, 128, 86, 14);
      ctx.fillStyle = "rgba(255,255,255,0.14)";
      ctx.fill();
      ctx.textAlign = "center";
      ctx.fillStyle = "#ffffff";
      ctx.font = `900 30px ${sans}`;
      ctx.fillText(v, bx + 64, y + 92);
      ctx.font = `600 14px ${sans}`;
      ctx.fillStyle = "rgba(255,255,255,0.8)";
      ctx.fillText(l, bx + 64, y + 118);
      ctx.textAlign = "left";
    });

    if (quote) {
      roundRectPath(ctx, pad + 32, y + 196, innerW - 64, 82, 12);
      ctx.fillStyle = "rgba(255,255,255,0.13)";
      ctx.fill();
      ctx.fillStyle = pal.accent;
      ctx.fillRect(pad + 32, y + 196, 5, 82);
      ctx.fillStyle = "#ffffff";
      ctx.font = `700 20px ${sans}`;
      const ql = wrapLines(ctx, `“${quote}”`, innerW - 110, 2);
      ql.forEach((ln, li) => ctx.fillText(ln, pad + 52, y + 230 + li * 30));
    }
    ctx.restore();
    y += heroH + 22;

    // 2. Champion Spotlight
    if (mods.champion && data.champion) {
      const ch = data.champion;
      const h = 246;
      drawCard(h);
      ctx.fillStyle = pal.accent;
      ctx.font = `800 18px ${sans}`;
      ctx.fillText("👑 本阶段绝对主角 SPOTLIGHT", pad + 26, y + 38);
      drawCoverImage(ctx, imgCache.get(_gameImg(ch)), pad + 26, y + 56, 130, 168, 12);
      _drawCanvasRarityPill(ctx, ch, pad + 32, y + 62, sans, true);
      ctx.fillStyle = pal.text;
      ctx.font = `900 30px ${sans}`;
      ctx.fillText(ch.name.slice(0, 28), pad + 180, y + 98);
      ctx.fillStyle = pal.muted;
      ctx.font = `600 17px ${sans}`;
      ctx.fillText(`平台：${_formatRecapPlat(ch.platform, ch.sub_platform)}  ·  轨迹：${ch.first_played || data.start_date} → ${ch.last_played || data.end_date}`, pad + 180, y + 132);
      const stats = [[`${ch.hours}h`, "投入时长"], [`${ch.share_pct}%`, "阶段占比"], [String(ch.screenshots || ch.sessions || 0), ch.screenshots ? "珍藏画面" : "游玩次数"]];
      stats.forEach(([v, l], idx) => {
        const sx = pad + 180 + idx * 176;
        roundRectPath(ctx, sx, y + 152, 160, 72, 12);
        ctx.fillStyle = pal.soft;
        ctx.fill();
        ctx.fillStyle = pal.accent;
        ctx.font = `900 26px ${sans}`;
        ctx.fillText(v, sx + 16, y + 188);
        ctx.fillStyle = pal.muted;
        ctx.font = `600 14px ${sans}`;
        ctx.fillText(l, sx + 16, y + 212);
      });
      y += h + 20;
    }

    // 3. YoY Comparison
    if (mods.yoy) {
      const yoy = data.yoy_comparison || {};
      const h = 148;
      drawCard(h);
      ctx.fillStyle = pal.text;
      ctx.font = `800 20px ${sans}`;
      ctx.fillText(yoy.available ? `📊 与上期对比（${yoy.prev_range}）` : "📊 全历程关键指标", pad + 26, y + 36);
      const tiles = [
        ["游玩时长", `${data.total_hours}h`, yoy.available ? `${yoy.hours_delta >= 0 ? "+" : ""}${yoy.hours_delta}h` : "总计"],
        ["玩过游戏", `${data.games_played} 款`, yoy.available ? `${yoy.games_delta >= 0 ? "+" : ""}${yoy.games_delta} 款` : "总计"],
        ["珍藏截图", `${data.screenshots_count}`, yoy.available ? `${yoy.shots_delta >= 0 ? "+" : ""}${yoy.shots_delta}` : "总计"],
        ["通关 / 白金", `${data.completed_count} / ${data.perfect_count}`, `评测 ${data.reviews_count} · 日志 ${data.ai_logs_count}`],
      ];
      const tw = (innerW - 52 - 36) / 4;
      tiles.forEach(([l, v, d], i) => {
        const tx = pad + 26 + i * (tw + 12);
        roundRectPath(ctx, tx, y + 52, tw, 78, 12);
        ctx.fillStyle = pal.soft;
        ctx.fill();
        ctx.fillStyle = pal.muted; ctx.font = `600 14px ${sans}`; ctx.fillText(l, tx + 14, y + 76);
        ctx.fillStyle = pal.text; ctx.font = `900 24px ${sans}`; ctx.fillText(v, tx + 14, y + 106);
        ctx.fillStyle = pal.accent; ctx.font = `700 13px ${sans}`; ctx.fillText(d, tx + 14, y + 124);
      });
      y += h + 20;
    }

    // 4. Monthly / Bucket Cover Calendar Wall
    if (mods.calendar && buckets.length) {
      const cols = Math.min(6, Math.max(3, buckets.length));
      const rows = Math.ceil(buckets.length / cols);
      const cellW = (innerW - 52 - (cols - 1) * 12) / cols;
      const cellH = 148;
      const h = 70 + rows * (cellH + 12);
      drawCard(h);
      ctx.fillStyle = pal.text;
      ctx.font = `800 20px ${sans}`;
      ctx.fillText(`📅 ${data.bucket_title || "每月本命封面墙"}`, pad + 26, y + 38);
      buckets.forEach((b, idx) => {
        const r = Math.floor(idx / cols), c = idx % cols;
        const bx = pad + 26 + c * (cellW + 12), by = y + 56 + r * (cellH + 12);
        const im = imgCache.get(_bucketImg(b));
        drawCoverImage(ctx, im, bx, by, cellW, cellH, 10);
        const gScrim = ctx.createLinearGradient(0, by, 0, by + cellH);
        gScrim.addColorStop(0, "rgba(0,0,0,0.35)");
        gScrim.addColorStop(1, "rgba(0,0,0,0.88)");
        ctx.save(); roundRectPath(ctx, bx, by, cellW, cellH, 10); ctx.fillStyle = gScrim; ctx.fill(); ctx.restore();
        ctx.fillStyle = b.is_peak ? pal.accent : "#ffffff";
        ctx.font = `800 14px ${sans}`;
        ctx.fillText(`${b.label}${b.hours > 0 ? ` · ${b.hours}h` : ""}`, bx + 10, by + 24);
        ctx.fillStyle = "#ffffff";
        ctx.font = `700 14px ${sans}`;
        ctx.fillText((b.top_game_name || "休养生息").slice(0, 11), bx + 10, by + cellH - 14);
      });
      y += h + 20;
    }

    // 5. Awards Ceremony
    if (mods.awards && awards.length) {
      const rows = Math.ceil(awards.length / 2);
      const h = 76 + rows * 108;
      drawCard(h);
      ctx.fillStyle = pal.text;
      ctx.font = `800 20px ${sans}`;
      ctx.fillText("🏆 本阶段之最 · 趣味颁奖典礼", pad + 26, y + 38);
      const cw = (innerW - 52 - 14) / 2;
      awards.forEach((a, idx) => {
        const r = Math.floor(idx / 2), c = idx % 2;
        const ax = pad + 26 + c * (cw + 14), ay = y + 56 + r * 108;
        roundRectPath(ctx, ax, ay, cw, 96, 12);
        ctx.fillStyle = pal.soft;
        ctx.fill();
        ctx.fillStyle = a.accent || pal.accent;
        ctx.fillRect(ax, ay + 12, 4, 72);
        drawCoverImage(ctx, imgCache.get(_gameImg(a)), ax + 14, ay + 10, 58, 76, 8);
        ctx.fillStyle = a.accent || pal.accent; ctx.font = `800 14px ${sans}`;
        ctx.fillText(a.badge, ax + 86, ay + 30);
        ctx.fillStyle = pal.text; ctx.font = `800 18px ${sans}`;
        ctx.fillText((a.game_name || a.title).slice(0, 20), ax + 86, ay + 56);
        ctx.fillStyle = pal.muted; ctx.font = `700 14px ${sans}`;
        ctx.fillText(a.metric, ax + 86, ay + 80);
      });
      y += h + 20;
    }

    // 6. Top Games Showcase
    if (mods.top_games && top.length) {
      const h = 336;
      drawCard(h);
      ctx.fillStyle = pal.text; ctx.font = `800 20px ${sans}`;
      ctx.fillText("🎮 最爱游戏 TOP 榜", pad + 26, y + 38);
      const cw = (innerW - 52 - 5 * 12) / 6;
      top.forEach((g, idx) => {
        const gx = pad + 26 + idx * (cw + 12), gy = y + 58;
        drawCoverImage(ctx, imgCache.get(_gameImg(g)), gx, gy, cw, 210, 10);
        _drawCanvasRarityPill(ctx, g, gx + 8, gy + 8, sans, false);
        ctx.fillStyle = pal.accent; ctx.font = `900 15px ${sans}`;
        ctx.fillText(`#${idx + 1} · ${g.hours}h`, gx, gy + 232);
        ctx.fillStyle = pal.text; ctx.font = `700 14px ${sans}`;
        ctx.fillText(g.name.slice(0, 11), gx, gy + 254);
      });
      y += h + 20;
    }

    // 7. Cross-Platform Camps
    if (mods.camps && camps.length) {
      const h = 152;
      drawCard(h);
      ctx.fillStyle = pal.text; ctx.font = `800 20px ${sans}`;
      ctx.fillText("⚔️ 跨平台阵营版图", pad + 26, y + 38);
      const barW = innerW - 52;
      let cx = pad + 26;
      camps.forEach((c) => {
        const sw = Math.max(12, (c.share_pct / 100) * barW);
        ctx.fillStyle = c.color;
        ctx.fillRect(cx, y + 56, sw - 2, 22);
        cx += sw;
      });
      camps.forEach((c, idx) => {
        const lx = pad + 26 + idx * (barW / camps.length);
        ctx.fillStyle = c.color; ctx.beginPath(); ctx.arc(lx + 7, y + 106, 6, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = pal.text; ctx.font = `800 16px ${sans}`;
        ctx.fillText(`${c.name} ${c.share_pct}%`, lx + 20, y + 111);
        ctx.fillStyle = pal.muted; ctx.font = `600 14px ${sans}`;
        ctx.fillText(`${c.hours}h · ${c.games}款`, lx + 20, y + 132);
      });
      y += h + 20;
    }

    // 8. Chronotype
    if (mods.chronotype && data.chronotype) {
      const ch = data.chronotype;
      const h = 176;
      drawCard(h);
      ctx.fillStyle = pal.text; ctx.font = `800 20px ${sans}`;
      ctx.fillText(`⏰ 玩家生物钟：${ch.icon || ""} ${ch.label || ""}`, pad + 26, y + 38);
      ctx.fillStyle = pal.muted; ctx.font = `600 15px ${sans}`;
      ctx.fillText(ch.summary || "", pad + 26, y + 66);
      const bw = (innerW - 52 - 36) / 4;
      (ch.bands || []).forEach((b, i) => {
        const bx = pad + 26 + i * (bw + 12);
        roundRectPath(ctx, bx, y + 84, bw, 72, 10);
        ctx.fillStyle = pal.soft; ctx.fill();
        ctx.fillStyle = pal.text; ctx.font = `700 15px ${sans}`;
        ctx.fillText(`${b.icon} ${b.label}`, bx + 14, y + 112);
        ctx.fillStyle = pal.accent; ctx.font = `900 22px ${sans}`;
        ctx.fillText(`${b.pct}% (${b.hours}h)`, bx + 14, y + 142);
      });
      y += h + 20;
    }

    // 9. Highlight Photos
    if (mods.photos && chosenShots.length) {
      const rows = Math.ceil(chosenShots.length / 3);
      const pw = (innerW - 52 - 28) / 3;
      const ph = Math.round(pw * 9 / 16);
      const h = 70 + rows * (ph + 14);
      drawCard(h);
      ctx.fillStyle = pal.text; ctx.font = `800 20px ${sans}`;
      ctx.fillText("🎞 高光珍藏画面墙", pad + 26, y + 38);
      chosenShots.forEach((s, idx) => {
        const r = Math.floor(idx / 3), c = idx % 3;
        const sx = pad + 26 + c * (pw + 14), sy = y + 54 + r * (ph + 14);
        drawCoverImage(ctx, imgCache.get(_shotThumb(s)), sx, sy, pw, ph, 10);
      });
      y += h + 20;
    }

    // 10. AI Commentary Summary
    if (mods.ai_summary && aiBlock && aiBlock.ai_summary) {
      const h = 216;
      drawCard(h);
      ctx.fillStyle = pal.accent; ctx.font = `800 19px ${sans}`;
      ctx.fillText("🎭 AI 阶段总结", pad + 26, y + 38);
      ctx.fillStyle = pal.text; ctx.font = `500 17px ${sans}`;
      const plain = String(aiBlock.ai_summary || "").replace(/[#*`]/g, "").replace(/\n+/g, " ");
      const lines = wrapLines(ctx, plain, innerW - 52, 5);
      lines.forEach((ln, i) => ctx.fillText(ln, pad + 26, y + 74 + i * 28));
      y += h + 20;
    }

    // Footer & Trim final height cleanly
    ctx.fillStyle = pal.muted;
    ctx.font = `700 15px ${sans}`;
    ctx.textAlign = "center";
    ctx.fillText(`GENERATED BY GAMECHRONICLE  ·  ${data.range_text}`, W / 2, y + 28);

    const finalH = Math.min(estH, y + 58);
    if (finalH < estH) {
      const trimmed = document.createElement("canvas");
      trimmed.width = W;
      trimmed.height = finalH;
      trimmed.getContext("2d").drawImage(canvas, 0, 0, W, finalH, 0, 0, W, finalH);
      return trimmed;
    }
    return canvas;
  }

  window.exportStyledRecapPoster = async () => {
    const data = rsState.lastData || (window.state && window.state.recapData);
    if (!data) return;
    const btn = document.getElementById("btnExportPoster");
    const oldTxt = btn ? btn.textContent : "";
    if (btn) { btn.disabled = true; btn.textContent = "渲染高清海报中..."; }
    try {
      const canvas = await renderStyledPosterCanvas(data);
      const blob = await new Promise((resolve) => canvas.toBlob((b) => resolve(b), "image/png"));
      if (!blob) throw new Error("Canvas PNG 生成失败");

      const aiBlock = getActiveAiBlock(data);
      const qIn = document.getElementById("recapQuoteInput");
      const quote = (qIn && qIn.value.trim()) || (aiBlock && aiBlock.ai_quote) || data.default_quote || "";
      const fd = new FormData();
      fd.append("file", blob, `recap_${data.period_type}_${rsState.prefs.style}.png`);
      fd.append("period_type", data.period_type || "year");
      fd.append("start_date", data.start_date || "");
      fd.append("end_date", data.end_date || "");
      fd.append("label", data.label || "阶段回顾");
      fd.append("style", rsState.prefs.style || "theme");
      fd.append("ai_quote", quote);
      fd.append("ai_summary", (aiBlock && aiBlock.ai_summary) || "");

      const res = await api("/api/recap/upload-poster", { method: "POST", body: fd });
      if (typeof toast === "function") toast("高清风格海报已导出并归档！");
      if (window.gcRecordEvent) window.gcRecordEvent("exports", 1);
      if (window.triggerAchievementUnlock) window.triggerAchievementUnlock("高清回顾海报已导出", res.filename || "已归档至导出记录", "🖼", "RECAP STUDIO");
      if (res && res.poster_url) window.open(res.poster_url, "_blank");
      const saved = await api("/api/recaps");
      if (typeof renderExportedPosters === "function") renderExportedPosters(saved);
    } catch (e) {
      if (typeof toast === "function") toast("导出失败：" + e.message, true);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = oldTxt; }
    }
  };

  window.exportClassicBackendPoster = async () => {
    if (typeof closeModal === "function") closeModal("recapExportModal");
    try {
      const qIn = document.getElementById("recapQuoteInput");
      const res = await api("/api/recap/export-poster", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          period_type: window.state.recapPeriod,
          start_date: window.state.recapStart || null,
          end_date: window.state.recapEnd || null,
          source_ids: getEnabledSourceIds(),
          ai_quote: qIn ? qIn.value.trim() : "",
          ai_summary: (window.state && window.state.recapAiSummary) || "",
        }),
      });
      if (typeof toast === "function") toast("经典 Steam 风格长图已导出！");
      if (window.gcRecordEvent) window.gcRecordEvent("exports", 1);
      if (res && res.poster_url) window.open(res.poster_url, "_blank");
      const saved = await api("/api/recaps");
      if (typeof renderExportedPosters === "function") renderExportedPosters(saved);
    } catch (e) {
      if (typeof toast === "function") toast("导出失败：" + e.message, true);
    }
  };

  /* ---------- Keyboard Support for Story Mode (strictly isolated from inputs & modals!) ---------- */
  document.addEventListener("keydown", (e) => {
    if (rsState.prefs.layout !== "story") return;
    if (typeof window.gcPlayRecapFilm === "function") return;
    if (!window.state || window.state.activeView !== "recap") return;
    if (document.querySelector(".modal-backdrop.open")) return;
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (e.key === "ArrowLeft") { e.preventDefault(); window.rsStepStory(-1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); window.rsStepStory(1); }
  });

  /* ---------- DOM Ready Bindings ---------- */
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("#rsLayoutBar .rs-seg-btn").forEach((b) => {
      b.addEventListener("click", () => window.rsSetLayout(b.dataset.layout));
    });
    document.querySelectorAll("#rsStyleBar .rs-seg-btn").forEach((b) => {
      b.addEventListener("click", () => window.rsSetStyle(b.dataset.style));
    });
    document.querySelectorAll("#rsToneBar .rs-tone-pill").forEach((b) => {
      b.addEventListener("click", () => window.rsSetTone(b.dataset.tone));
    });
    const btnDr = document.getElementById("btnToggleRecapExports");
    if (btnDr) btnDr.addEventListener("click", window.rsToggleExportsDrawer);
    const apDrawer = document.getElementById("rsAppearanceDrawer");
    const btnAp = document.getElementById("btnToggleRecapAppearance");
    if (apDrawer && btnAp) {
      const AP_KEY = "gc_recap_appearance_open_v1";
      const syncAp = (open) => {
        apDrawer.classList.toggle("hidden", !open);
        btnAp.classList.toggle("active", open);
        try { localStorage.setItem(AP_KEY, open ? "1" : "0"); } catch { }
      };
      syncAp(localStorage.getItem(AP_KEY) === "1");
      btnAp.addEventListener("click", () => syncAp(apDrawer.classList.contains("hidden")));
    }
    const btnCfg = document.getElementById("btnRecapExportConfig");
    if (btnCfg) btnCfg.addEventListener("click", window.openRecapExportConfigModal);
    const qIn = document.getElementById("recapQuoteInput");
    if (qIn) {
      let _qDeb = null;
      qIn.addEventListener("input", () => {
        qIn.dataset.userEdited = "1";
        const val = qIn.value.trim();
        const banner = document.querySelector("#recapStudioRoot .rs-quote-banner, #recapStudioRoot .rs-rec-quote");
        if (banner && val) {
          banner.textContent = `“${val}”`;
          return;
        }
        clearTimeout(_qDeb);
        _qDeb = setTimeout(() => {
          if (rsState.lastData) renderRecapStudio(rsState.lastData);
        }, 200);
      });
    }
    syncToolbarActiveStates();
  });
})();
