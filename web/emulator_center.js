/* ============================================================================
   GameChronicle · AI Smart Emulator Recommendation & One-Click Installer UI
   ============================================================================ */
(() => {
  const _e = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));

  const ecState = {
    catalog: [],
    allCatalogById: new Map(),
    totalCatalogCount: 0,
    platforms: [],
    installedCount: 0,
    installDir: "",
    filterPlatform: "",
    contextGameId: null,
    contextGameName: "",
    aiResult: null,
    loadingAi: false,
  };

  const QUICK_PREFS = [
    "想要 4K 高清画质与最佳兼容性",
    "旧模拟器体验不好，想换更好的现代替代品",
    "轻量化低配优先，开箱即用少折腾",
    "想要一站式统一手柄、CRT 滤镜和复古成就",
  ];

  function _ensureModal() {
    let el = document.getElementById("emuCenterModal");
    if (el) return el;
    el = document.createElement("div");
    el.className = "modal-backdrop";
    el.id = "emuCenterModal";
    el.innerHTML = `
      <div class="modal modal-lg ec-modal">
        <div class="modal-head">
          <div class="row-inline" style="gap:10px;flex-wrap:wrap">
            <h3 style="margin:0">🤖 AI 模拟器智能推荐与一键安装中心</h3>
            <span class="badge badge-green" id="ecInstalledBadge">检测中...</span>
          </div>
          <button type="button" class="icon-btn" onclick="closeModal('emuCenterModal')">✕</button>
        </div>
        <div class="modal-body" id="ecModalBody" style="max-height:78vh;overflow-y:auto"></div>
        <div class="modal-foot">
          <span class="muted" style="font-size:12px">所有安装包均直连官方 GitHub Releases / 官网 CDN 绿色解压，安全可随时撤销</span>
          <div class="spacer"></div>
          <button type="button" class="btn btn-ghost" onclick="closeModal('emuCenterModal')">关闭</button>
        </div>
      </div>
    `;
    el.addEventListener("click", (ev) => {
      if (ev.target === el && typeof closeModal === "function") closeModal("emuCenterModal");
    });
    document.body.appendChild(el);
    return el;
  }

  async function _loadCatalog(subPlatform = "") {
    const qs = subPlatform ? `?sub_platform=${encodeURIComponent(subPlatform)}` : "";
    const res = await api(`/api/emulators/install-catalog${qs}`);
    ecState.catalog = res.items || [];
    for (const it of ecState.catalog) {
      if (it && it.id) ecState.allCatalogById.set(it.id, it);
    }
    ecState.totalCatalogCount = Number(res.total_catalog_count || ecState.catalog.length || 0);
    ecState.platforms = res.platforms || [];
    ecState.installedCount = Number(res.installed_count || 0);
    if (!ecState.installDir && res.default_install_dir) {
      ecState.installDir = res.default_install_dir;
    }
    ecState.filterPlatform = res.filter_platform || "";
    const badge = document.getElementById("ecInstalledBadge");
    if (badge) badge.textContent = `本机已检出 ${ecState.installedCount} 款主流模拟器`;
  }

  function _renderCardActions(emu, primaryAccent = false) {
    const bindBtn = (ecState.contextGameId && emu.installed)
      ? `<button type="button" class="btn btn-sm btn-accent" onclick="ecBindInstalled('${_e(emu.id)}')">⚡ 设为当前游戏启动器</button>`
      : "";
    const installLbl = emu.installed
      ? "🔄 安装/更新最新官方版"
      : (ecState.contextGameId ? "⬇ 一键安装并绑定启动" : "⬇ 一键下载安装");
    const installCls = (!emu.installed || primaryAccent) && !bindBtn ? "btn-accent" : "btn-outline";
    const openDirBtn = emu.installed_dir
      ? `<button type="button" class="btn btn-sm btn-ghost" onclick="ecOpenLocalDir('${_e(emu.installed_dir.replace(/\\/g, "\\\\"))}')" title="打开已安装目录">📂 目录</button>`
      : "";
    return `
      ${bindBtn}
      <button type="button" class="btn btn-sm ${installCls}" onclick="ecStartInstall('${_e(emu.id)}')">${installLbl}</button>
      ${openDirBtn}
      <a class="btn btn-sm btn-ghost" href="${_e(emu.fallback_url || emu.homepage)}" target="_blank" rel="noopener noreferrer" title="打开官方发布页">🌐 官网</a>
    `;
  }

  function _renderAiResultHtml() {
    if (ecState.loadingAi) {
      return `<div class="ec-ai-summary">✨ 正在结合目标平台、本机已装模拟器与你的需求生成最佳选型建议...</div>`;
    }
    const r = ecState.aiResult;
    if (!r) return "";
    const byId = new Map(ecState.allCatalogById);
    for (const x of ecState.catalog) byId.set(x.id, x);
    const recs = (r.recommendations || []).map((rec, idx) => {
      const emu = byId.get(rec.id);
      if (!emu) return "";
      return `
        <div class="ec-rec-card">
          <div class="ec-rec-top">
            <span class="ec-rec-title">${_e(emu.name)}</span>
            <span class="ec-rec-badge">${_e(rec.badge || (idx === 0 ? "首选推荐" : "备选方案"))}</span>
          </div>
          <div class="ec-rec-reason">${_e(rec.reason || emu.tagline)}</div>
          ${rec.upgrade_note ? `<div class="ec-rec-upgrade">🔄 ${_e(rec.upgrade_note)}</div>` : ""}
          ${(rec.setup_tips || []).length ? `<ul class="ec-rec-tips">${rec.setup_tips.map((t) => `<li>${_e(t)}</li>`).join("")}</ul>` : ""}
          <div class="ec-card-actions">${_renderCardActions(emu, idx === 0)}</div>
        </div>
      `;
    }).join("");
    const srcTag = r.used_ai
      ? `<span class="badge badge-cyan" style="margin-left:6px">AI 分析${r.model_used ? ` · ${_e(r.model_used)}` : ""}</span>`
      : `<span class="badge" style="margin-left:6px">专家规则推荐</span>`;
    return `
      <div class="ec-ai-result">
        <div class="ec-ai-summary">
          <div><strong>${_e(r.headline || "推荐方案")}</strong>${srcTag}</div>
          <div style="margin-top:4px">${_e(r.summary || "")}</div>
        </div>
        ${recs ? `<div class="ec-rec-grid">${recs}</div>` : ""}
      </div>
    `;
  }

  function _renderModalBody() {
    const body = document.getElementById("ecModalBody");
    if (!body) return;
    const prefVal = (document.getElementById("ecPrefInput")?.value || "").trim();
    const addScanChecked = document.getElementById("ecAddScanRoot") ? document.getElementById("ecAddScanRoot").checked : true;

    body.innerHTML = `
      ${ecState.contextGameId ? `
        <div class="ec-game-banner">
          <span>🎮 当前关联游戏：<strong>《${_e(ecState.contextGameName || `#${ecState.contextGameId}`)}》</strong>${ecState.filterPlatform ? `（${_e(ecState.filterPlatform)}）` : ""} · 安装新模拟器后会自动绑定为该游戏的默认启动器</span>
          <button type="button" class="btn btn-sm btn-ghost" onclick="ecClearGameContext()">取消游戏关联</button>
        </div>
      ` : ""}

      <div class="ec-dir-bar">
        <div class="ec-dir-row">
          <label class="field-label" style="margin:0;white-space:nowrap">📁 自定义安装根目录：</label>
          <input type="text" id="ecInstallDir" class="input input-sm" style="flex:1;min-width:220px" value="${_e(ecState.installDir)}" placeholder="例如 F:\\Emulators 或 C:\\Users\\...\\Desktop\\模拟器" />
          <button type="button" class="btn btn-sm btn-outline" onclick="ecBrowseInstallDir()">📂 选择目录</button>
        </div>
        <div class="ec-dir-row" style="justify-content:space-between">
          <label class="checkbox-label" style="font-size:12px">
            <input type="checkbox" id="ecAddScanRoot" ${addScanChecked ? "checked" : ""} />
            安装完成后自动将该目录加入模拟器索引，后续自动识别启动（绿色便携解压至子目录）
          </label>
          <span class="muted" style="font-size:11.5px">例：DuckStation 将解压到 <code>&lt;根目录&gt;\\DuckStation</code></span>
        </div>
      </div>

      <div class="ec-ai-box">
        <div class="ec-ai-head">
          <h4>✨ AI 智能选型与换模拟器顾问</h4>
          <span class="muted" style="font-size:12px">不知道选哪款、或嫌旧模拟器卡顿/过时？告诉 AI 你的平台或诉求</span>
        </div>
        <div class="row-inline" style="gap:8px;flex-wrap:wrap">
          <input type="text" id="ecPrefInput" class="input input-sm" style="flex:1;min-width:240px" value="${_e(prefVal)}" placeholder="输入需求，如：想玩战神2和旺达与巨像 / 之前用Project64想换更好的 / 低配电脑优先流畅..." />
          <button type="button" class="btn btn-sm btn-accent" id="btnEcRunAi" onclick="ecRunAiRecommend()" ${ecState.loadingAi ? "disabled" : ""}>${ecState.loadingAi ? "思考中..." : "✦ AI 智能推荐"}</button>
        </div>
        <div class="ec-pref-chips">
          ${QUICK_PREFS.map((p) => `<button type="button" class="ec-pref-chip" onclick="ecPickQuickPref('${_e(p)}')">${_e(p)}</button>`).join("")}
        </div>
        <div id="ecAiResultMount">${_renderAiResultHtml()}</div>
      </div>

      <div class="row-inline" style="justify-content:space-between;margin-bottom:8px;flex-wrap:wrap;gap:8px">
        <strong style="font-size:13.5px">📦 官方精选模拟器库（按平台筛选 · 支持一键安装/更新）</strong>
        <button type="button" class="btn btn-sm btn-ghost" onclick="ecRefreshStatus()">↻ 重新检测本机已装</button>
      </div>

      <div class="ec-plat-pills">
        <button type="button" class="ec-plat-pill ${!ecState.filterPlatform ? "active" : ""}" onclick="ecSelectPlatform('')">全部平台 (${ecState.totalCatalogCount || ecState.catalog.length})</button>
        ${ecState.filterPlatform && !ecState.platforms.includes(ecState.filterPlatform) ? `<button type="button" class="ec-plat-pill active" onclick="ecSelectPlatform('${_e(ecState.filterPlatform)}')">${_e(ecState.filterPlatform)}</button>` : ""}
        ${ecState.platforms.map((p) => `<button type="button" class="ec-plat-pill ${ecState.filterPlatform === p ? "active" : ""}" onclick="ecSelectPlatform('${_e(p)}')">${_e(p)}</button>`).join("")}
      </div>

      <div class="ec-catalog-grid">
        ${ecState.catalog.map((emu) => `
          <div class="ec-card ${emu.installed ? "is-installed" : ""}">
            <div class="ec-card-head">
              <div style="min-width:0">
                <div class="ec-card-name">${_e(emu.name)}</div>
                <div class="ec-card-sub">${_e(emu.tagline)}</div>
              </div>
              <span class="ec-status-pill ${emu.installed ? "ok" : "missing"}">${emu.installed ? "✓ 已安装" : "未安装"}</span>
            </div>
            <div class="ec-card-plats">
              ${(emu.platforms || []).slice(0, 7).map((p) => `<span class="ec-card-plat-tag">${_e(p)}</span>`).join("")}
              ${(emu.platforms || []).length > 7 ? `<span class="ec-card-plat-tag">+${emu.platforms.length - 7}</span>` : ""}
            </div>
            <ul class="ec-card-hl">
              ${(emu.highlights || []).map((h) => `<li>${_e(h)}</li>`).join("")}
            </ul>
            <div class="ec-card-bios">${emu.needs_bios ? "🔑 " : "⚡ "}${_e(emu.bios_hint)}</div>
            ${emu.installed_exe ? `<div class="ec-card-path" title="${_e(emu.installed_exe)}">📍 ${_e(emu.installed_exe)}</div>` : ""}
            <div class="ec-card-actions">${_renderCardActions(emu, false)}</div>
          </div>
        `).join("")}
      </div>
    `;

    const dirInp = document.getElementById("ecInstallDir");
    if (dirInp) {
      dirInp.addEventListener("input", () => { ecState.installDir = dirInp.value.trim(); });
    }
  }

  window.openEmulatorCenter = async (opts = {}) => {
    _ensureModal();
    ecState.filterPlatform = opts.subPlatform || "";
    ecState.contextGameId = opts.gameId ? Number(opts.gameId) : null;
    ecState.contextGameName = opts.gameName || "";
    ecState.aiResult = null;
    ecState.loadingAi = false;
    if (typeof openModal === "function") openModal("emuCenterModal");
    const body = document.getElementById("ecModalBody");
    if (body) body.innerHTML = `<div class="empty-state">正在检测本机已安装模拟器并加载官方库...</div>`;
    try {
      await _loadCatalog(ecState.filterPlatform);
      _renderModalBody();
      if (opts.autoRecommend || ecState.filterPlatform || ecState.contextGameId) {
        window.ecRunAiRecommend();
      }
    } catch (e) {
      if (body) body.innerHTML = `<div class="empty-state">加载失败：${_e(e.message)}</div>`;
    }
  };

  window.ecSelectPlatform = async (plat) => {
    ecState.filterPlatform = plat || "";
    ecState.aiResult = null;
    try {
      await _loadCatalog(ecState.filterPlatform);
      _renderModalBody();
    } catch (e) {
      if (typeof toast === "function") toast(e.message, true);
    }
  };

  window.ecRefreshStatus = async () => {
    try {
      await _loadCatalog(ecState.filterPlatform);
      _renderModalBody();
      if (typeof toast === "function") toast(`已刷新本机检测：共找到 ${ecState.installedCount} 款模拟器`);
    } catch (e) {
      if (typeof toast === "function") toast(e.message, true);
    }
  };

  window.ecClearGameContext = () => {
    ecState.contextGameId = null;
    ecState.contextGameName = "";
    _renderModalBody();
  };

  window.ecBrowseInstallDir = async () => {
    try {
      const res = await api("/api/sources/browse", { method: "POST" });
      if (res && res.ok && res.path) {
        ecState.installDir = res.path;
        const inp = document.getElementById("ecInstallDir");
        if (inp) inp.value = res.path;
      }
    } catch (e) {
      if (typeof toast === "function") toast("打开目录选择框失败：" + e.message, true);
    }
  };

  window.ecPickQuickPref = (text) => {
    const inp = document.getElementById("ecPrefInput");
    if (inp) inp.value = text;
    window.ecRunAiRecommend();
  };

  window.ecRunAiRecommend = async () => {
    const pref = (document.getElementById("ecPrefInput")?.value || "").trim();
    ecState.loadingAi = true;
    const mount = document.getElementById("ecAiResultMount");
    const btn = document.getElementById("btnEcRunAi");
    if (btn) { btn.disabled = true; btn.textContent = "思考中..."; }
    if (mount) mount.innerHTML = _renderAiResultHtml();
    try {
      const res = await api("/api/emulators/ai-recommend", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sub_platform: ecState.filterPlatform || "",
          game_id: ecState.contextGameId || null,
          game_name: ecState.contextGameName || "",
          preference: pref,
        }),
      });
      ecState.aiResult = res;
    } catch (e) {
      if (typeof toast === "function") toast("推荐请求失败：" + e.message, true);
    } finally {
      ecState.loadingAi = false;
      if (btn) { btn.disabled = false; btn.textContent = "✦ AI 智能推荐"; }
      const m2 = document.getElementById("ecAiResultMount");
      if (m2) m2.innerHTML = _renderAiResultHtml();
    }
  };

  window.ecStartInstall = async (emuId) => {
    const dirInp = document.getElementById("ecInstallDir");
    const installDir = (dirInp ? dirInp.value : ecState.installDir || "").trim();
    if (!installDir) {
      if (typeof toast === "function") toast("请先选择或填写模拟器安装根目录", true);
      if (dirInp) dirInp.focus();
      return;
    }
    ecState.installDir = installDir;
    const addScan = document.getElementById("ecAddScanRoot") ? document.getElementById("ecAddScanRoot").checked : true;
    const emu = ecState.catalog.find((x) => x.id === emuId);
    const emuName = emu ? emu.name : emuId;
    const targetPreview = `${installDir.replace(/[\\\/]+$/, "")}\\${emu ? emu.folder : emuId}`;

    if (typeof showConfirm === "function") {
      const ok = await showConfirm(
        `将从官方发布源下载最新 Windows 64 位绿色版「${emuName}」并解压至：\n${targetPreview}\n${ecState.contextGameId ? `安装完成后自动关联为《${ecState.contextGameName}》的默认启动器。` : "后台下载支持实时查看进度与随时撤销。"}`,
        { title: `一键安装 ${emuName}`, okText: "开始下载安装" }
      );
      if (!ok) return;
    }

    try {
      const res = await api("/api/emulators/install?async_mode=true", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          emu_id: emuId,
          install_dir: installDir,
          bind_game_id: ecState.contextGameId || null,
          add_to_scan_roots: addScan,
        }),
      });
      if (res && res.async && res.task && typeof attachSubmittedTask === "function") {
        if (attachSubmittedTask(res.task, true)) {
          toast(`已开始后台下载并安装 ${emuName}，可在右下角查看进度！`);
        }
        // Poll lightly until this install task finishes so modal status refreshes live if still open
        const tid = res.task.id;
        const poll = setInterval(async () => {
          try {
            const tr = await api(`/api/tasks/${tid}`);
            if (tr && ["done", "error", "cancelled"].includes(tr.status)) {
              clearInterval(poll);
              if (tr.status === "done") {
                if (document.getElementById("emuCenterModal")?.classList.contains("open")) {
                  await _loadCatalog(ecState.filterPlatform);
                  _renderModalBody();
                }
                if (ecState.contextGameId && typeof refreshDetailLaunchButtons === "function") {
                  refreshDetailLaunchButtons(ecState.contextGameId);
                }
              }
            }
          } catch { clearInterval(poll); }
        }, 1800);
      }
    } catch (e) {
      if (typeof toast === "function") toast("启动安装失败：" + e.message, true);
    }
  };

  window.ecBindInstalled = async (emuId) => {
    if (!ecState.contextGameId) return;
    try {
      const res = await api("/api/emulators/bind-installed", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ emu_id: emuId, game_id: ecState.contextGameId }),
      });
      if (res && res.game && typeof syncCachedGame === "function") syncCachedGame(res.game);
      if (typeof refreshDetailLaunchButtons === "function") refreshDetailLaunchButtons(ecState.contextGameId);
      if (typeof toast === "function") toast(`已将 ${res.emulator_name} 设为《${ecState.contextGameName}》的默认启动器！`);
      if (typeof closeModal === "function") closeModal("emuCenterModal");
    } catch (e) {
      if (typeof toast === "function") toast("绑定失败：" + e.message, true);
    }
  };

  window.ecOpenLocalDir = async (dirPath) => {
    try {
      const gid = ecState.contextGameId || (window.state && window.state.games && window.state.games[0] && window.state.games[0].id);
      if (gid) {
        await api(`/api/games/${gid}/open-dir`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: dirPath }),
        });
        if (typeof toast === "function") toast(`已打开目录：${dirPath}`);
      } else if (typeof toast === "function") {
        toast(`模拟器目录：${dirPath}`);
      }
    } catch (e) {
      if (typeof toast === "function") toast("打开目录失败：" + e.message, true);
    }
  };
})();
