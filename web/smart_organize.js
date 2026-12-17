/* ============================================================================
   GameChronicle · 智能整理（统一 AI 入口）+ 新手引导
   - 一个入口：平台数据（评分 + Steam/Bangumi 投票标签，免 AI）→ AI 精修分类 → AI 补全评分 → AI 多平台合并
   - 首次使用时的分步引导，强烈建议配置 AI 后一键整理
   ============================================================================ */
(() => {
  const _e = (s) => (typeof esc === "function" ? esc(s) : String(s ?? ""));
  const ONBOARD_KEY = "gc_onboard_v1";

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
    try {
      const s = await api("/api/smart-organize/stats");
      const t = s.tags || {};
      box.innerHTML = `
        <div><b>${s.total}</b><span>游戏</span></div>
        <div><b>${t.ai || 0}</b><span>AI 分类</span></div>
        <div><b>${t.auto || 0}</b><span>平台标签</span></div>
        <div><b>${s.rated || 0}</b><span>已评分</span></div>
        <div><b>${s.aliased || 0}</b><span>搜索索引</span></div>
        <div><b>${s.described || 0}</b><span>游戏简介</span></div>`;
      const warn = document.getElementById("soAiWarn");
      warn.style.display = s.has_ai ? "none" : "";
      ["soAiTags", "soAiRatings", "soAiAliases", "soAiDescriptions", "soAiMerge"].forEach((id) => {
        const el = document.getElementById(id);
        el.disabled = !s.has_ai;
        if (!s.has_ai) el.checked = false;
        el.closest(".so-opt").classList.toggle("so-disabled", !s.has_ai);
      });
    } catch (e) {
      box.textContent = "统计失败：" + e.message;
    }
  }

  window.openSmartOrganize = () => {
    ensureModal();
    openModal("smartOrganizeModal");
    refreshStats();
  };

  async function start() {
    const platform = document.getElementById("soPlatform").checked;
    const aiTags = document.getElementById("soAiTags").checked;
    const aiRatings = document.getElementById("soAiRatings").checked;
    const aiAliases = document.getElementById("soAiAliases").checked;
    const aiDescriptions = document.getElementById("soAiDescriptions")?.checked || false;
    const autoLaunch = document.getElementById("soAutoLaunch").checked;
    const aiMerge = document.getElementById("soAiMerge").checked;
    const scope = (document.querySelector('input[name="soScope"]:checked') || {}).value || "pending";
    const workers = Number(document.getElementById("soWorkers")?.value || 8);
    if (!platform && !aiTags && !aiAliases && !aiDescriptions && !autoLaunch && !aiMerge) { toast("请至少勾选一项", true); return; }
    closeModal("smartOrganizeModal");
    try {
      if (platform || aiTags || aiAliases || aiDescriptions || autoLaunch) {
        const res = await api("/api/smart-organize", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            platform_data: platform,
            ai_tags: aiTags,
            ai_ratings: aiRatings && platform,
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
    } catch (e) { toast("启动失败：" + e.message, true); }
  }

  /* ---------------- 新手引导 ---------------- */
  let stepIdx = 0;
  let aiSetupOpened = false;

  function hasAiKeyConfigured() {
    const inp = document.getElementById("setApiKey");
    if (inp && inp.value.trim()) return true;
    const s = (window.state && window.state.settings) || {};
    return Boolean((s.ai_api_key || "").trim() || (s.ai_writer_api_key || "").trim());
  }

  function getSteps() {
    const onSettings = window.state && window.state.activeView === "settings";
    const inAiStep = aiSetupOpened && onSettings;
    const hasKey = hasAiKeyConfigured();
    return [
      {
        icon: "🎮", title: "欢迎使用 GameChronicle",
        body: "自动记录你玩过的每款游戏：时长、截图、成就，并用 AI 写历程日志和评测。先花 1 分钟完成下面几步。",
      },
      {
        icon: "📥", title: "导入游戏", target: "#view-games .gc-menu-wrap .gc-menu-trigger", view: "games",
        body: "点「导入」扫描本机 PC 游戏和模拟器，或连接 Steam / PlayStation / Xbox / Switch 账号同步时长。",
      },
      {
        icon: "🤖", title: "配置 AI（强烈推荐）",
        dockCorner: inAiStep,
        action: inAiStep
          ? { label: "定位 API Key", secondary: true, fn: () => gotoAiSettings(true) }
          : {
              label: "去配置 AI",
              fn: () => {
                // Keep onboarding alive! Jump to Settings -> AI section and dock the guide card neatly out of the way.
                aiSetupOpened = true;
                gotoAiSettings(true);
                renderStep();
              },
            },
        body: inAiStep
          ? (hasKey
              ? "已检测到 API Key ✓。如需调整可在上方修改并点右下角「保存全部设置」，完成后点「下一步」继续体验一键智能整理。"
              : "请在上方填入 API Key（支持 Gemini / OpenAI 兼容接口）并点右下角「保存全部设置」，配好后点「下一步」继续引导。")
          : "配置后可以：<br>· 在 Steam 玩家标签基础上精修分类，非 Steam 游戏也能准确归类<br>· 自动补全缺失的媒体评分和稀有度<br>· 生成游玩历程日志、评测和阶段回顾",
        strong: true,
      },
      {
        icon: "✨", title: "一键智能整理", target: "#btnSmartOrganize", view: "games", menu: true,
        action: { label: "立即整理", fn: () => { finish(); openSmartOrganize(); } },
        body: "在「整理」菜单里点「智能整理」，多路并发一次完成全库评分、分类和多平台合并。之后新导入的游戏也可随时再整理。",
      },
    ];
  }

  function clearRing() {
    document.querySelectorAll(".gc-onboard-ring").forEach((el) => el.classList.remove("gc-onboard-ring"));
    document.querySelectorAll(".gc-menu-wrap.gc-onboard-open").forEach((el) => el.classList.remove("gc-onboard-open"));
  }

  function renderStep() {
    const ov = document.getElementById("gcOnboard");
    if (!ov) return;
    const steps = getSteps();
    const st = steps[stepIdx];
    clearRing();
    ov.classList.toggle("gco-dock-corner", Boolean(st.dockCorner));
    if (st.view && typeof switchView === "function" && state.activeView !== st.view) switchView(st.view);
    if (st.dockCorner) {
      setTimeout(() => {
        const panel = document.getElementById("setApiKey")?.closest(".panel");
        if (panel) panel.classList.add("gc-onboard-ring");
      }, 80);
    } else {
      setTimeout(() => {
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
      <div class="gco-icon">${st.icon}</div>
      <div class="gco-title">${_e(st.title)}${st.strong ? ` <span class="gco-badge">推荐</span>` : ""}</div>
      <div class="gco-body">${st.body}</div>
      <div class="gco-dots">${steps.map((_, i) => `<i class="${i === stepIdx ? "on" : ""}"></i>`).join("")}</div>
      <div class="gco-acts">
        <button type="button" class="btn btn-sm btn-ghost" data-gco="skip">跳过</button>
        <div class="spacer"></div>
        ${stepIdx > 0 ? `<button type="button" class="btn btn-sm btn-ghost" data-gco="prev">上一步</button>` : ""}
        ${st.action ? `<button type="button" class="btn btn-sm ${st.action.secondary ? "btn-ghost" : (last || actionPrimary ? "btn-accent" : "btn-outline")}" data-gco="action">${_e(st.action.label)}</button>` : ""}
        <button type="button" class="btn btn-sm ${nextIsPrimary ? "btn-accent" : "btn-outline"}" data-gco="next">${last ? "完成" : "下一步"}</button>
      </div>`;
  }

  function finish() {
    clearRing();
    aiSetupOpened = false;
    const ov = document.getElementById("gcOnboard");
    if (ov) ov.remove();
    try { localStorage.setItem(ONBOARD_KEY, "1"); } catch { /* ignore */ }
    api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ onboarding_done: true }) }).catch(() => { });
    if (state.settings) state.settings.onboarding_done = true;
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
      const b = e.target.closest("[data-gco]");
      if (!b) return;
      const k = b.dataset.gco;
      const steps = getSteps();
      if (k === "skip") finish();
      else if (k === "prev") { stepIdx = Math.max(0, stepIdx - 1); renderStep(); }
      else if (k === "next") { if (stepIdx >= steps.length - 1) finish(); else { stepIdx += 1; renderStep(); } }
      else if (k === "action" && steps[stepIdx].action) steps[stepIdx].action.fn();
    });
    renderStep();
  };

  function maybeAutoOnboard(tries = 0) {
    let seen = false;
    try { seen = localStorage.getItem(ONBOARD_KEY) === "1"; } catch { /* ignore */ }
    if (seen) return;
    if (!state.settings || !Object.keys(state.settings).length) {
      if (tries < 20) setTimeout(() => maybeAutoOnboard(tries + 1), 500);
      return;
    }
    if (state.settings.onboarding_done) { try { localStorage.setItem(ONBOARD_KEY, "1"); } catch { /* ignore */ } return; }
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
        if (!document.getElementById("gcOnboard") || stepIdx !== 2 || !aiSetupOpened) return;
        const cur = hasAiKeyConfigured();
        if (cur !== prevHas) {
          prevHas = cur;
          const bEl = document.querySelector("#gcOnboard .gco-body");
          if (bEl) bEl.innerHTML = getSteps()[2].body;
        }
      });
    }
    setTimeout(() => maybeAutoOnboard(), 1200);
  });
})();
