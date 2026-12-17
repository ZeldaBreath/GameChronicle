/* ============================================================================
   GameChronicle · 智能整理（统一 AI 入口）+ 新手引导
   - 一个入口：平台数据（评分 + Steam/Bangumi 投票标签，免 AI）→ AI 精修分类 → AI 补全评分 → AI 多平台合并
   - 首次使用时的分步引导，强烈建议配置 AI 后一键整理
   ============================================================================ */
(() => {
  const _e = (s) => (typeof esc === "function"
    ? esc(s)
    : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const ONBOARD_KEY = "gc_onboard_v1";
  let hadAiPrev = null;
  let organizeSubmitting = false;
  let ringTimer = null;

  function ensureModal() {
    let m = document.getElementById("smartOrganizeModal");
    if (m) return m;
    m = document.createElement("div");
    m.className = "modal-backdrop";
    m.id = "smartOrganizeModal";
    m.innerHTML = `
      <div class="modal" style="max-width:560px">
        <div class="modal-head">
          <h3>✨ 智能整理</h3>
          <button class="icon-btn" type="button" data-so-close>✕</button>
        </div>
        <div class="modal-body so-body">
          <div class="so-stats" id="soStats">统计中...</div>
          <div class="so-ai-warn" id="soAiWarn" style="display:none">
            <b>未配置 AI</b>：目前只能用平台标签分类，部分游戏会缺标签。配置后分类更准，还能补全评分。
            <button type="button" class="btn btn-sm btn-accent" data-so-goto-ai>去配置</button>
          </div>
          <label class="so-opt">
            <input type="checkbox" id="soPlatform" checked />
            <div><b>平台数据</b><span>全量多路并发拉取评分和 Steam 玩家投票 / Bangumi 社区标签（无需 AI）</span></div>
          </label>
          <label class="so-opt so-ai">
            <input type="checkbox" id="soAiTags" checked />
            <div><b>AI 精修分类 <em>推荐</em></b><span>全量多路并发：在平台标签基础上精修、合并同义、补齐缺失，每批 30 款</span></div>
          </label>
          <label class="so-opt so-ai">
            <input type="checkbox" id="soAiRatings" checked />
            <div><b>AI 补全评分</b><span>Steam / MC 都缺失时联网检索 MC、OpenCritic、PS 商店等评分</span></div>
          </label>
          <label class="so-opt so-ai">
            <input type="checkbox" id="soAiAliases" checked />
            <div><b>AI 跨语言搜索索引 <em>推荐</em></b><span>多路并发为全库游戏建立中/英/日译名与常见简称索引，搜中文秒找英文/日文游戏</span></div>
          </label>
          <label class="so-opt so-ai">
            <input type="checkbox" id="soAiDescriptions" checked />
            <div><b>AI 补全游戏简介 <em>推荐</em></b><span>多路并发生成精炼无剧透的中文游戏简介，展示在游戏详情页顶部</span></div>
          </label>
          <label class="so-opt">
            <input type="checkbox" id="soAutoLaunch" checked />
            <div><b>自动配置启动路径（启发式 + AI）</b><span>匹配本机 PC 平台库、启动器、模拟器快捷方式与目录，自动跳过非 PC 主机平台</span></div>
          </label>
          <label class="so-opt so-ai">
            <input type="checkbox" id="soAiMerge" />
            <div><b>AI 多平台合并</b><span>多路并发识别同一游戏的多平台版本，分析完由你确认后才合并</span></div>
          </label>
          <div class="so-scope">
            <span class="muted">范围</span>
            <label><input type="radio" name="soScope" value="pending" checked /> 仅未整理的</label>
            <label><input type="radio" name="soScope" value="all" /> 全部重跑</label>
            <span class="spacer"></span>
            <label class="so-workers-lbl"><span class="muted">并发</span>
              <select id="soWorkers" class="input input-sm" style="width:auto;padding:3px 8px">
                <option value="4">4 路</option>
                <option value="8" selected>8 路（推荐）</option>
                <option value="12">12 路（高速）</option>
              </select>
            </label>
          </div>
          <div class="field-hint">手动编辑过的标签和手动录入的评分不会被覆盖。全库首次整理较久，可在右下角随时撤销。</div>
        </div>
        <div class="modal-head modal-foot">
          <button type="button" class="btn btn-sm btn-ghost" id="soOpenMerge">查看合并建议</button>
          <div class="spacer"></div>
          <button type="button" class="btn btn-sm btn-ghost" data-so-close>取消</button>
          <button type="button" class="btn btn-sm btn-accent" id="soStart">开始整理</button>
        </div>
      </div>`;
    document.body.appendChild(m);
    m.addEventListener("click", (e) => {
      if (e.target === m || e.target.closest("[data-so-close]")) closeModal("smartOrganizeModal");
      if (e.target.closest("[data-so-goto-ai]")) { closeModal("smartOrganizeModal"); gotoAiSettings(); }
    });
    m.querySelector("#soStart").addEventListener("click", start);
    m.querySelector("#soOpenMerge").addEventListener("click", () => {
      closeModal("smartOrganizeModal");
      if (typeof openAiMergeModal === "function") openAiMergeModal();
    });
    return m;
  }

  function gotoAiSettings(highlight = false) {
    if (typeof switchView === "function") switchView("settings");
    setTimeout(() => {
      const el = document.getElementById("setApiKey");
      if (el) {
        const panel = el.closest(".panel");
        if (highlight && panel) panel.classList.add("gc-onboard-ring");
        el.scrollIntoView({ behavior: "smooth", block: "center" });
        el.focus();
      }
    }, 220);
  }

  async function refreshStats() {
    const box = document.getElementById("soStats");
    if (!box) return;
    try {
      const s = await api("/api/smart-organize/stats");
      const t = s.tags || {};
      box.innerHTML = `
        <div><b>${Number(s.total || 0)}</b><span>游戏</span></div>
        <div><b>${Number(t.ai || 0)}</b><span>AI 分类</span></div>
        <div><b>${Number(t.auto || 0)}</b><span>平台标签</span></div>
        <div><b>${Number(s.rated || 0)}</b><span>已评分</span></div>
        <div><b>${Number(s.aliased || 0)}</b><span>搜索索引</span></div>
        <div><b>${Number(s.described || 0)}</b><span>游戏简介</span></div>`;
      const hasAi = Boolean(s.has_ai);
      const warn = document.getElementById("soAiWarn");
      if (warn) warn.style.display = hasAi ? "none" : "";
      const defaultChecked = new Set(["soAiTags", "soAiRatings", "soAiAliases", "soAiDescriptions"]);
      ["soAiTags", "soAiRatings", "soAiAliases", "soAiDescriptions", "soAiMerge"].forEach((id) => {
        const el = document.getElementById(id);
        if (!el) return;
        el.disabled = !hasAi;
        if (!hasAi) el.checked = false;
        else if (hadAiPrev === false && defaultChecked.has(id)) el.checked = true;
        const wrap = el.closest(".so-opt");
        if (wrap) wrap.classList.toggle("so-disabled", !hasAi);
      });
      hadAiPrev = hasAi;
    } catch (e) {
      box.textContent = "统计失败：" + (e.message || e);
    }
  }

  window.openSmartOrganize = () => {
    ensureModal();
    openModal("smartOrganizeModal");
    refreshStats();
  };

  async function start() {
    if (organizeSubmitting) return;
    const platform = Boolean(document.getElementById("soPlatform")?.checked);
    const aiTags = Boolean(document.getElementById("soAiTags")?.checked);
    const aiRatings = Boolean(document.getElementById("soAiRatings")?.checked);
    const aiAliases = Boolean(document.getElementById("soAiAliases")?.checked);
    const aiDescriptions = Boolean(document.getElementById("soAiDescriptions")?.checked);
    const autoLaunch = Boolean(document.getElementById("soAutoLaunch")?.checked);
    const aiMerge = Boolean(document.getElementById("soAiMerge")?.checked);
    const scope = (document.querySelector('input[name="soScope"]:checked') || {}).value || "pending";
    const workers = Number(document.getElementById("soWorkers")?.value || 8);
    if (!platform && !aiTags && !aiRatings && !aiAliases && !aiDescriptions && !autoLaunch && !aiMerge) { toast("请至少勾选一项", true); return; }
    organizeSubmitting = true;
    closeModal("smartOrganizeModal");
    try {
      if (platform || aiTags || aiRatings || aiAliases || aiDescriptions || autoLaunch) {
        const res = await api("/api/smart-organize", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            platform_data: platform,
            ai_tags: aiTags,
            ai_ratings: aiRatings,
            ai_aliases: aiAliases,
            ai_descriptions: aiDescriptions,
            auto_launch: autoLaunch,
            scope,
            workers,
          }),
        });
        if (res && res.task && attachSubmittedTask(res.task, true)) toast(`智能整理（${workers}路并发）已在后台开始`);
      }
      if (aiMerge && typeof runAiMergeAnalysis === "function") await runAiMergeAnalysis();
    } catch (e) {
      toast("启动失败：" + (e.message || e), true);
    } finally {
      organizeSubmitting = false;
    }
  }

  /* ---------------- 新手引导（3D 看板娘主持的 7 步全系统导览） ---------------- */
  let stepIdx = 0;
  let aiSetupOpened = false;

  function hasAiKeyConfigured() {
    const inp = document.getElementById("setApiKey");
    if (inp && inp.value.trim()) return true;
    const s = (window.state && window.state.settings) || {};
    return Boolean((s.ai_api_key || "").trim() || (s.ai_writer_api_key || "").trim());
  }

  function getMascotHost() {
    if (typeof window.gcGetActiveMascotVisual === "function") {
      return window.gcGetActiveMascotVisual();
    }
    const name = (window.state && window.state.settings && window.state.settings.fx_mascot_name) || "星璃";
    return {
      name,
      html: `<img src="/static/mascots/lapwing_3d.webp" alt="${_e(name)}" draggable="false" />`,
      presetLabel: "田凫风 3D",
    };
  }

  function getSteps() {
    const host = getMascotHost();
    const mName = host.name || "星璃";
    const onSettings = window.state && window.state.activeView === "settings";
    const inAiStep = aiSetupOpened && onSettings;
    const hasKey = hasAiKeyConfigured();
    return [
      {
        icon: "🌸", title: `你好呀！我是 ${mName}，欢迎来到 GameChronicle`,
        body: `很高兴陪你开启专属游戏编年史！我先花 1 分钟带你熟悉整套系统的核心能力：
          <div class="gco-chips">
            <div class="gco-chip"><b>⏱ 全平台自动记录</b>PC / 主机 / 模拟器时长汇总，游戏时纯窗口免注入定时截屏 + 热键抓高光</div>
            <div class="gco-chip"><b>🧠 AI 历程与深度评测</b>结合你的高光截图与全网口碑，自动写冒险日志、专业长评与 LOL 战绩复盘</div>
            <div class="gco-chip"><b>🗂 全库智能整理</b>多路并发补全实体盒绘、权威口碑分、中/英/日搜索别名、简介与平台合并</div>
            <div class="gco-chip"><b>✨ 阶段回顾 & 个性装扮</b>年度热力图、3×3 神作殿堂、RPG 公会卡、命运扭蛋与自定义二次元主题</div>
          </div>`,
      },
      {
        icon: "📐", title: "总览面板 · 自由拖拽布局与历程分页",
        target: "#btnToggleDashLayoutEdit", view: "dashboard",
        body: `「总览面板」聚合了各平台时长占比、年度游玩热力图、人生必玩 3×3 九宫格和分页展示的「最近游玩历程」。
          <div class="gco-sub">💡 点击右上角 <b>「🎛 自定义布局」</b> 时，所有卡片会自动折叠成精简拖拽条，方便你轻松跨屏拖排序、切换整行/半宽或隐藏不需要的模块！</div>`,
      },
      {
        icon: "📥", title: "导入全平台游戏 & AI 模拟器中心",
        target: "#view-games .gc-menu-wrap .gc-menu-trigger", view: "games",
        body: `在「游戏库」点 <b>「导入」</b>，一键扫描 Steam / Epic / Xbox / Ubisoft / GOG / EA 本机游戏，同步 PlayStation / Switch / Xbox 云端时长，并自动扫描 FC / SFC / GBA / PS1 / PS2 / DC / NS 等复古模拟器 ROM。
          <div class="gco-sub">🕹 缺模拟器或想换更好的版本？直接在「导入」里打开 <b>「AI 模拟器推荐安装」</b>，自动识别平台并下载到你指定的目录。</div>`,
      },
      {
        icon: "🤖", title: "配置 AI 大模型（解锁全部灵魂功能）",
        dockCorner: inAiStep,
        action: inAiStep
          ? { label: "定位 API Key", secondary: true, fn: () => gotoAiSettings(true) }
          : {
              label: "去配置 AI",
              fn: () => {
                aiSetupOpened = true;
                gotoAiSettings(true);
                renderStep();
              },
            },
        body: inAiStep
          ? (hasKey
              ? `已检测到 API Key ✓！你可以在上方继续切换厂商（支持 Gemini / DeepSeek / GPT / Claude / OpenRouter / SiliconFlow / Ollama）并拉取模型列表，保存后点「下一步」继续导览。`
              : `请在上方选择 AI 厂商、填入 API Key 并拉取模型列表，再点右下角 <b>「保存全部设置」</b>；配置好后点「下一步」继续！`)
          : `支持 Gemini / DeepSeek / GPT / Claude / 硅基流动 / 本地 Ollama 等主流模型，可自由配置「视觉识图模型」与「旗舰写作模型」：
            <div class="gco-chips">
              <div class="gco-chip"><b>🏷 精准标签与口碑分</b>基于 Steam / MC / PS / Xbox 权威数据精修分类与避雷/神作评级</div>
              <div class="gco-chip"><b>📖 简介与跨语言搜索</b>自动补齐游戏简介、中/英/日多语言别名，搜简称也能秒出</div>
            </div>`,
        strong: true,
      },
      {
        icon: "✨", title: "一键 AI 智能整理",
        target: "#btnSmartOrganize", view: "games", menu: true,
        action: { label: "立即打开智能整理", fn: () => { finish(); openSmartOrganize(); } },
        body: `在「整理」菜单里点击 <b>「智能整理」</b>，支持多路并发一次性全量执行：权威口碑补全、AI 精修标签、游戏简介、跨语言搜索索引、自动配置启动路径以及多平台版本智能去重（自动区分移植版与重制版）。`,
      },
      {
        icon: "✦", title: "阶段回顾工作室 & LOL 战绩复盘",
        view: "recap",
        body: `在「阶段回顾」里可以按年/月/自定义区间生成你的游戏报告，支持 <b>4 种视觉画风</b> 与 <b>4 种 AI 锐评口吻</b>，也能拖拽自定义卡片排版并导出分享长图。
          <div class="gco-sub">⚔️ 玩《英雄联盟》的玩家可在详情页点击 <b>「拉取近期 LOL 战绩」</b>（纯官方本地只读接口，绝不注入内存、反作弊 100% 安全），一键生成基于真实 KDA / 伤害 / 视野 / 出装的 AI 深度复盘！</div>`,
      },
      {
        icon: "🐾", title: `随时陪伴你的 3D 看板娘`,
        target: "#gcMascotDock",
        action: { label: "🎭 切换我的 3D 形象", secondary: true, fn: () => { if (typeof window.cycleMascotPreset === "function") window.cycleMascotPreset(); } },
        body: `以后我就会常驻在屏幕角落陪你打游戏啦！你可以 <b>按住我的头像把我拖到屏幕任意位置</b>，随时切换内置 3D 形象或上传你喜欢的自定义立绘，也可以从气泡直达「命运扭蛋」和「RPG 公会卡」。
          <div class="gco-sub">💡 以后随时可以点击左侧栏 <b>「🧭 新人导览教程」</b> 或我气泡里的 <b>「🧭 教程」</b> 按钮重看这份导览哦～</div>`,
      },
    ];
  }

  function clearRing() {
    if (ringTimer) { clearTimeout(ringTimer); ringTimer = null; }
    document.querySelectorAll(".gc-onboard-ring").forEach((el) => el.classList.remove("gc-onboard-ring"));
    document.querySelectorAll(".gc-menu-wrap.gc-onboard-open").forEach((el) => el.classList.remove("gc-onboard-open"));
  }

  window.gcRefreshOnboardingAvatar = () => {
    const ov = document.getElementById("gcOnboard");
    if (!ov) return;
    const host = getMascotHost();
    const av = ov.querySelector(".gco-avatar");
    if (av) av.innerHTML = host.html;
    const nm = ov.querySelector(".gco-host-name");
    if (nm) nm.textContent = `${host.name} · 专属向导`;
  };

  function renderStep() {
    const ov = document.getElementById("gcOnboard");
    if (!ov) return;
    const steps = getSteps();
    stepIdx = Math.max(0, Math.min(steps.length - 1, stepIdx));
    const st = steps[stepIdx];
    const host = getMascotHost();
    clearRing();
    ov.classList.toggle("gco-dock-corner", Boolean(st.dockCorner));
    if (st.view && typeof switchView === "function" && (!window.state || window.state.activeView !== st.view)) switchView(st.view);
    if (st.dockCorner) {
      ringTimer = setTimeout(() => {
        ringTimer = null;
        const panel = document.getElementById("setApiKey")?.closest(".panel");
        if (panel) panel.classList.add("gc-onboard-ring");
      }, 80);
    } else {
      ringTimer = setTimeout(() => {
        ringTimer = null;
        const t = st.target ? document.querySelector(st.target) : null;
        if (t) {
          t.classList.add("gc-onboard-ring");
          if (st.menu) { const w = t.closest(".gc-menu-wrap"); if (w) w.classList.add("gc-onboard-open"); }
        }
      }, 120);
    }
    const last = stepIdx === steps.length - 1;
    const actionPrimary = st.action && !st.action.secondary && !last;
    const nextIsPrimary = last ? !st.action : !actionPrimary;
    ov.querySelector(".gco-card").innerHTML = `
      <div class="gco-host-row">
        <div class="gco-avatar">${host.html}</div>
        <div class="gco-host-meta">
          <div class="gco-host-top">
            <span class="gco-host-name">${_e(host.name)} · 专属向导</span>
            <span class="gco-step-num">第 ${stepIdx + 1} / ${steps.length} 步</span>
            <button type="button" class="gco-swap-btn" data-gco="swap" title="切换 3D 看板娘形象">🎭 换形象</button>
          </div>
          <div class="gco-title"><span>${st.icon}</span><span>${_e(st.title)}</span>${st.strong ? ` <span class="gco-badge">推荐</span>` : ""}</div>
        </div>
      </div>
      <div class="gco-body">${st.body}</div>
      <div class="gco-dots">${steps.map((s, i) => `<button type="button" class="${i === stepIdx ? "on" : ""}" data-gco-jump="${i}" title="${_e(s.title)}"></button>`).join("")}</div>
      <div class="gco-acts">
        <button type="button" class="btn btn-sm btn-ghost" data-gco="skip">不看了</button>
        <div class="spacer"></div>
        ${stepIdx > 0 ? `<button type="button" class="btn btn-sm btn-ghost" data-gco="prev">上一步</button>` : ""}
        ${st.action ? `<button type="button" class="btn btn-sm ${st.action.secondary ? "btn-ghost" : (last || actionPrimary ? "btn-accent" : "btn-outline")}" data-gco="action">${_e(st.action.label)}</button>` : ""}
        <button type="button" class="btn btn-sm ${nextIsPrimary ? "btn-accent" : "btn-outline"}" data-gco="next">${last ? "开始探索！" : "下一步"}</button>
      </div>`;
  }

  function finish() {
    clearRing();
    aiSetupOpened = false;
    const ov = document.getElementById("gcOnboard");
    if (ov) ov.remove();
    try { localStorage.setItem(ONBOARD_KEY, "1"); } catch { /* ignore */ }
    api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ onboarding_done: true }) }).catch(() => { });
    if (window.state && window.state.settings) window.state.settings.onboarding_done = true;
  }

  window.startOnboarding = () => {
    document.getElementById("gcOnboard")?.remove();
    stepIdx = 0;
    aiSetupOpened = false;
    const ov = document.createElement("div");
    ov.id = "gcOnboard";
    ov.className = "gco-wrap";
    ov.innerHTML = `<div class="gco-card" role="dialog" aria-label="新手引导"></div>`;
    document.body.appendChild(ov);
    ov.addEventListener("click", (e) => {
      const jump = e.target.closest("[data-gco-jump]");
      if (jump) {
        stepIdx = Number(jump.dataset.gcoJump) || 0;
        renderStep();
        return;
      }
      const b = e.target.closest("[data-gco]");
      if (!b) return;
      const k = b.dataset.gco;
      const steps = getSteps();
      if (k === "skip") finish();
      else if (k === "swap") { if (typeof window.cycleMascotPreset === "function") window.cycleMascotPreset(); }
      else if (k === "prev") { stepIdx = Math.max(0, stepIdx - 1); renderStep(); }
      else if (k === "next") { if (stepIdx >= steps.length - 1) finish(); else { stepIdx += 1; renderStep(); } }
      else if (k === "action" && steps[stepIdx] && steps[stepIdx].action) steps[stepIdx].action.fn();
    });
    renderStep();
  };

  function maybeAutoOnboard(tries = 0) {
    let seen = false;
    try { seen = localStorage.getItem(ONBOARD_KEY) === "1"; } catch { /* ignore */ }
    if (seen) return;
    const stSettings = window.state && window.state.settings;
    if (!stSettings || !Object.keys(stSettings).length) {
      if (tries < 20) setTimeout(() => maybeAutoOnboard(tries + 1), 500);
      return;
    }
    if (stSettings.onboarding_done) { try { localStorage.setItem(ONBOARD_KEY, "1"); } catch { /* ignore */ } return; }
    startOnboarding();
  }

  document.addEventListener("DOMContentLoaded", () => {
    const b = document.getElementById("btnSmartOrganize");
    if (b) b.addEventListener("click", () => openSmartOrganize());
    const r = document.getElementById("btnReplayOnboarding");
    if (r) r.addEventListener("click", () => startOnboarding());
    const ak = document.getElementById("setApiKey");
    if (ak) {
      let prevHas = null;
      ak.addEventListener("input", () => {
        if (!document.getElementById("gcOnboard") || stepIdx !== 3 || !aiSetupOpened) return;
        const cur = hasAiKeyConfigured();
        if (cur !== prevHas) {
          prevHas = cur;
          const bEl = document.querySelector("#gcOnboard .gco-body");
          if (bEl) bEl.innerHTML = getSteps()[3].body;
        }
      });
    }
    setTimeout(() => maybeAutoOnboard(), 1200);
  });
})();
