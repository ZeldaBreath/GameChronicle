/* ============================================================================
   GameChronicle · Custom Drag-and-Drop Card Layout Editor
   Supports:
   - Dashboard (`#dashLayoutGrid`) card reorder, width cycling (6/12 cols), hide/show & reset
   - Recap Studio (`#recapStudioRoot .rs-bento` / `.rs-strip-wrap`) card reorder, width cycling (5/6/7/12), hide/show & reset
   - Persistent sync to localStorage + backend settings (`custom_layouts`)
   ============================================================================ */
(() => {
  const STORAGE_KEY = "gc_custom_layouts_v1";

  const DASH_DEFAULT = [
    { id: "kpi",       label: "核心数据指标",     span: 12, hidden: false, spans: [12] },
    { id: "platform",  label: "各平台游戏时长分布", span: 6,  hidden: false, spans: [6, 12] },
    { id: "top_games", label: "全平台时长风云榜",   span: 6,  hidden: false, spans: [6, 12] },
    { id: "heatmap",   label: "年度游玩热力图",     span: 12, hidden: false, spans: [6, 12] },
    { id: "showcase",  label: "3×3 生涯九宫格",     span: 12, hidden: false, spans: [6, 12] },
    { id: "sessions",  label: "最近游玩历程",       span: 12, hidden: false, spans: [6, 12] },
  ];

  const RECAP_DEFAULT = [
    { id: "hero",         label: "阶段战报封面",     span: 12, hidden: false, spans: [12] },
    { id: "champion",     label: "本阶段绝对主角",   span: 7,  hidden: false, spans: [5, 6, 7, 12] },
    { id: "yoy",          label: "上期对比 / 档案",   span: 5,  hidden: false, spans: [5, 6, 7, 12] },
    { id: "calendar",     label: "每月本命封面墙",   span: 12, hidden: false, spans: [6, 12] },
    { id: "awards",       label: "趣味颁奖典礼",     span: 12, hidden: false, spans: [6, 12] },
    { id: "top_games",    label: "最爱游戏 TOP 榜",  span: 7,  hidden: false, spans: [5, 6, 7, 12] },
    { id: "camp",         label: "跨平台阵营版图",   span: 5,  hidden: false, spans: [5, 6, 7, 12] },
    { id: "chronotype",   label: "24h 玩家生物钟",   span: 6,  hidden: false, spans: [5, 6, 7, 12] },
    { id: "radar_era",    label: "玩出真我 & 年代",  span: 6,  hidden: false, spans: [5, 6, 7, 12] },
    { id: "editorial_ai", label: "AI 阶段锐评 & 评测", span: 12, hidden: false, spans: [6, 12] },
    { id: "photos",       label: "高光精选照片墙",   span: 12, hidden: false, spans: [6, 12] },
  ];

  const SPAN_LABEL = { 4: "1/3 宽", 5: "窄半宽", 6: "半宽", 7: "宽半宽", 8: "2/3 宽", 12: "整行" };

  const edState = {
    editing: { dashboard: false, recap: false },
    compact: { dashboard: true, recap: true },
    layouts: { dashboard: null, recap: null },
    dragId: null,
    dragScope: null,
    saveTimer: 0,
  };

  function _captureScroll() {
    const mainEl = document.querySelector(".main-area");
    return {
      winY: window.scrollY || document.documentElement.scrollTop || 0,
      mainY: mainEl ? mainEl.scrollTop : 0,
    };
  }

  function _restoreScroll(snap) {
    if (!snap) return;
    const apply = () => {
      const mainEl = document.querySelector(".main-area");
      if (mainEl && Math.abs(mainEl.scrollTop - snap.mainY) > 2) mainEl.scrollTop = snap.mainY;
      const curY = window.scrollY || document.documentElement.scrollTop || 0;
      if (Math.abs(curY - snap.winY) > 2) window.scrollTo(0, snap.winY);
    };
    apply();
    requestAnimationFrame(apply);
  }

  function _defaultsFor(scope) {
    return scope === "recap" ? RECAP_DEFAULT : DASH_DEFAULT;
  }

  function _normalizeLayout(scope, raw) {
    const defs = _defaultsFor(scope);
    const defMap = new Map(defs.map((d) => [d.id, d]));
    const out = [];
    const seen = new Set();
    if (Array.isArray(raw)) {
      for (const item of raw) {
        if (!item || !defMap.has(item.id) || seen.has(item.id)) continue;
        const d = defMap.get(item.id);
        const span = d.spans.includes(Number(item.span)) ? Number(item.span) : d.span;
        out.push({ id: d.id, label: d.label, span, hidden: Boolean(item.hidden), spans: d.spans });
        seen.add(d.id);
      }
    }
    for (const d of defs) {
      if (!seen.has(d.id)) {
        out.push({ id: d.id, label: d.label, span: d.span, hidden: false, spans: d.spans });
      }
    }
    return out;
  }

  function _loadFromLocal() {
    try {
      const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
      edState.layouts.dashboard = _normalizeLayout("dashboard", parsed.dashboard);
      edState.layouts.recap = _normalizeLayout("recap", parsed.recap);
    } catch {
      edState.layouts.dashboard = _normalizeLayout("dashboard", null);
      edState.layouts.recap = _normalizeLayout("recap", null);
    }
  }

  function _persistLayouts(syncServer = true) {
    const payload = {
      dashboard: (edState.layouts.dashboard || []).map(({ id, span, hidden }) => ({ id, span, hidden })),
      recap: (edState.layouts.recap || []).map(({ id, span, hidden }) => ({ id, span, hidden })),
    };
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
    } catch { }
    if (window.state && window.state.settings) {
      window.state.settings.custom_layouts = payload;
    }
    if (syncServer && typeof api === "function") {
      if (edState.saveTimer) clearTimeout(edState.saveTimer);
      edState.saveTimer = setTimeout(() => {
        api("/api/settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ custom_layouts: payload }),
        }).catch(() => {});
      }, 450);
    }
  }

  function _getLayout(scope) {
    if (!edState.layouts[scope]) _loadFromLocal();
    return edState.layouts[scope];
  }

  function _ensureCardOverlay(cardEl, scope, item, allowResize = true) {
    let bar = cardEl.querySelector(":scope > .gc-card-edit-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "gc-card-edit-bar";
      cardEl.prepend(bar);
    }
    const canResize = allowResize && item.spans && item.spans.length > 1;
    bar.innerHTML = `
      <span class="gc-drag-grip" title="按住拖拽调整顺序">⋮⋮ ${item.label}</span>
      <div class="gc-card-edit-btns">
        ${canResize ? `<button type="button" class="gc-card-mini-btn" data-act="width" title="切换卡片宽度">↔ ${SPAN_LABEL[item.span] || `${item.span}列`}</button>` : ""}
        <button type="button" class="gc-card-mini-btn" data-act="up" title="向前移动一格">↑</button>
        <button type="button" class="gc-card-mini-btn" data-act="down" title="向后移动一格">↓</button>
        <button type="button" class="gc-card-mini-btn" data-act="hide" title="暂时隐藏此模块">👁 隐藏</button>
      </div>
    `;
    bar.querySelectorAll(".gc-card-mini-btn").forEach((btn) => {
      btn.onclick = (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        btn.blur();
        const act = btn.dataset.act;
        if (act === "width") cycleCardWidth(scope, item.id);
        else if (act === "up") nudgeCard(scope, item.id, -1);
        else if (act === "down") nudgeCard(scope, item.id, 1);
        else if (act === "hide") toggleCardHidden(scope, item.id, true);
      };
    });
  }

  function _bindCardDrag(cardEl, scope, cardId) {
    if (cardEl.dataset.gcDragBound === "1") return;
    cardEl.dataset.gcDragBound = "1";

    cardEl.addEventListener("dragstart", (ev) => {
      if (!edState.editing[scope]) { ev.preventDefault(); return; }
      edState.dragId = cardId;
      edState.dragScope = scope;
      cardEl.classList.add("gc-dragging");
      try {
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", `${scope}:${cardId}`);
      } catch { }
    });

    cardEl.addEventListener("dragend", () => {
      cardEl.classList.remove("gc-dragging");
      edState.dragId = null;
      edState.dragScope = null;
      document.querySelectorAll(".gc-draggable-card.gc-drag-over").forEach((el) => el.classList.remove("gc-drag-over"));
    });

    cardEl.addEventListener("dragover", (ev) => {
      if (!edState.editing[scope] || edState.dragScope !== scope || !edState.dragId || edState.dragId === cardId) return;
      ev.preventDefault();
      try { ev.dataTransfer.dropEffect = "move"; } catch { }
      cardEl.classList.add("gc-drag-over");
    });

    cardEl.addEventListener("dragleave", (ev) => {
      if (!cardEl.contains(ev.relatedTarget)) cardEl.classList.remove("gc-drag-over");
    });

    cardEl.addEventListener("drop", (ev) => {
      if (!edState.editing[scope] || edState.dragScope !== scope || !edState.dragId || edState.dragId === cardId) return;
      ev.preventDefault();
      cardEl.classList.remove("gc-drag-over");
      moveCardBeforeOrAfter(scope, edState.dragId, cardId);
    });
  }

  function moveCardBeforeOrAfter(scope, fromId, toId) {
    const list = _getLayout(scope);
    const fromIdx = list.findIndex((x) => x.id === fromId);
    const toIdx = list.findIndex((x) => x.id === toId);
    if (fromIdx < 0 || toIdx < 0 || fromIdx === toIdx) return;
    const [moved] = list.splice(fromIdx, 1);
    list.splice(toIdx, 0, moved);
    _persistLayouts(true);
    applyLayout(scope);
    if (window.playAnimeSfx) window.playAnimeSfx("click");
  }

  function nudgeCard(scope, cardId, delta) {
    const list = _getLayout(scope);
    const vis = list.filter((x) => !x.hidden);
    const vIdx = vis.findIndex((x) => x.id === cardId);
    if (vIdx < 0) return;
    const target = vis[vIdx + delta];
    if (!target) return;
    moveCardBeforeOrAfter(scope, cardId, target.id);
  }

  function cycleCardWidth(scope, cardId) {
    const list = _getLayout(scope);
    const item = list.find((x) => x.id === cardId);
    if (!item || !item.spans || item.spans.length <= 1) return;
    const idx = item.spans.indexOf(item.span);
    item.span = item.spans[(idx + 1) % item.spans.length];
    _persistLayouts(true);
    applyLayout(scope);
    if (window.playAnimeSfx) window.playAnimeSfx("click");
  }

  function toggleCardHidden(scope, cardId, hide) {
    const list = _getLayout(scope);
    const item = list.find((x) => x.id === cardId);
    if (!item) return;
    let renderedIds = null;
    if (scope === "dashboard") {
      const grid = document.getElementById("dashLayoutGrid");
      if (grid) renderedIds = new Set(Array.from(grid.querySelectorAll(":scope > [data-layout-card]")).map((el) => el.dataset.layoutCard));
    } else if (scope === "recap") {
      const cont = document.querySelector("#recapStudioRoot .rs-bento, #recapStudioRoot .rs-strip-wrap");
      if (cont) renderedIds = new Set(Array.from(cont.querySelectorAll(":scope > [data-layout-card]")).map((el) => el.dataset.layoutCard));
    }
    const visibleCount = list.filter((x) => !x.hidden && (!renderedIds || renderedIds.has(x.id))).length;
    if (hide && visibleCount <= 1) {
      if (typeof toast === "function") toast("至少需要保留 1 个显示模块", true);
      return;
    }
    item.hidden = Boolean(hide);
    _persistLayouts(true);
    applyLayout(scope);
  }

  function resetLayout(scope) {
    edState.layouts[scope] = _normalizeLayout(scope, null);
    _persistLayouts(true);
    applyLayout(scope);
    if (typeof toast === "function") toast(scope === "recap" ? "阶段回顾布局已恢复默认" : "总览面板布局已恢复默认");
  }

  function _renderToolbar(scope) {
    const isEd = Boolean(edState.editing[scope]);
    const isCmp = Boolean(edState.compact[scope]);
    const list = _getLayout(scope);
    const hiddenItems = list.filter((x) => x.hidden);

    if (scope === "dashboard") {
      const bar = document.getElementById("dashLayoutToolbar");
      if (!bar) return;
      bar.classList.toggle("is-editing", isEd);
      if (!isEd) {
        bar.innerHTML = `
          ${hiddenItems.length ? `<span class="muted" style="font-size:12px">已隐藏 ${hiddenItems.length} 个模块</span>` : ""}
          <button type="button" class="btn btn-sm btn-ghost" id="btnToggleDashLayoutEdit" title="拖拽调整总览面板卡片顺序与宽度">🎛 自定义布局</button>
        `;
      } else {
        bar.innerHTML = `
          <span class="gc-layout-tip">🎛 布局编辑模式 · ${isCmp ? "已折叠为精简块，一屏轻松拖排顺序与宽度" : "拖动卡片排序，点击宽度按钮切换半宽 / 整行"}</span>
          <div class="row-inline" style="gap:6px;flex-wrap:wrap">
            <button type="button" class="btn btn-sm btn-outline" id="btnCompactDashLayout">${isCmp ? "📖 展开内容预览" : "📦 折叠成精简块"}</button>
            <button type="button" class="btn btn-sm btn-ghost" id="btnResetDashLayout">↺ 恢复默认</button>
            <button type="button" class="btn btn-sm btn-accent" id="btnToggleDashLayoutEdit">✓ 完成调整</button>
          </div>
          ${hiddenItems.length ? `
            <div class="gc-layout-hidden-chips">
              <span class="muted" style="font-size:11.5px">已隐藏模块（点击恢复）：</span>
              ${hiddenItems.map((h) => `<button type="button" class="gc-layout-hidden-chip" data-restore="${h.id}">+ ${h.label}</button>`).join("")}
            </div>
          ` : ""}
        `;
      }
      const toggleBtn = document.getElementById("btnToggleDashLayoutEdit");
      if (toggleBtn) toggleBtn.onclick = () => window.gcToggleLayoutEdit("dashboard");
      const cmpBtn = document.getElementById("btnCompactDashLayout");
      if (cmpBtn) cmpBtn.onclick = () => { edState.compact.dashboard = !edState.compact.dashboard; applyLayout("dashboard"); };
      const resetBtn = document.getElementById("btnResetDashLayout");
      if (resetBtn) resetBtn.onclick = () => resetLayout("dashboard");
      bar.querySelectorAll("[data-restore]").forEach((b) => {
        b.onclick = () => toggleCardHidden("dashboard", b.dataset.restore, false);
      });
    } else if (scope === "recap") {
      const trigBtn = document.getElementById("btnToggleRecapLayoutEdit");
      if (trigBtn) {
        trigBtn.classList.toggle("btn-accent", isEd);
        trigBtn.classList.toggle("btn-ghost", !isEd);
        trigBtn.textContent = isEd ? "✓ 完成排版" : "🎛 拖拽排版";
      }
      const banner = document.getElementById("recapLayoutEditBanner");
      if (!banner) return;
      banner.classList.toggle("is-editing", isEd);
      if (isEd) {
        banner.innerHTML = `
          <span class="gc-layout-tip">🎛 阶段回顾拖拽排版 · ${isCmp ? `已折叠为精简块，一屏拖动 ${list.length} 张卡片更轻松` : "拖动卡片重排顺序，支持切换列宽与显隐"}</span>
          <div class="row-inline" style="gap:6px;flex-wrap:wrap">
            <button type="button" class="btn btn-sm btn-outline" id="btnCompactRecapLayout">${isCmp ? "📖 展开内容预览" : "📦 折叠成精简块"}</button>
            <button type="button" class="btn btn-sm btn-ghost" id="btnResetRecapLayout">↺ 恢复默认</button>
            <button type="button" class="btn btn-sm btn-accent" id="btnDoneRecapLayout">✓ 完成</button>
          </div>
          ${hiddenItems.length ? `
            <div class="gc-layout-hidden-chips">
              <span class="muted" style="font-size:11.5px">已隐藏卡片（点击恢复）：</span>
              ${hiddenItems.map((h) => `<button type="button" class="gc-layout-hidden-chip" data-restore="${h.id}">+ ${h.label}</button>`).join("")}
            </div>
          ` : ""}
        `;
        const cb = document.getElementById("btnCompactRecapLayout");
        if (cb) cb.onclick = () => { edState.compact.recap = !edState.compact.recap; applyLayout("recap"); };
        const rb = document.getElementById("btnResetRecapLayout");
        if (rb) rb.onclick = () => resetLayout("recap");
        const db = document.getElementById("btnDoneRecapLayout");
        if (db) db.onclick = () => window.gcToggleLayoutEdit("recap", false);
        banner.querySelectorAll("[data-restore]").forEach((b) => {
          b.onclick = () => toggleCardHidden("recap", b.dataset.restore, false);
        });
      } else {
        banner.innerHTML = "";
      }
    }
  }

  function _syncChildrenOrderWithoutScrollJump(container, desiredEls) {
    const curEls = Array.from(container.children).filter((el) => el.hasAttribute("data-layout-card"));
    const sameOrder = curEls.length === desiredEls.length && curEls.every((el, idx) => el === desiredEls[idx]);
    if (sameOrder) return; // Zero DOM detach/attach when only width or visibility changed!
    for (const el of desiredEls) container.appendChild(el);
  }

  function applyLayout(scope) {
    const scrollSnap = _captureScroll();
    const isEd = Boolean(edState.editing[scope]);
    const isCmp = Boolean(edState.compact[scope]);
    const list = _getLayout(scope);
    _renderToolbar(scope);

    if (scope === "dashboard") {
      const grid = document.getElementById("dashLayoutGrid");
      if (!grid) return;
      grid.classList.toggle("gc-layout-editing", isEd);
      grid.classList.toggle("gc-layout-compact", isEd && isCmp);
      const map = new Map();
      grid.querySelectorAll(":scope > [data-layout-card]").forEach((el) => {
        map.set(el.dataset.layoutCard, el);
      });
      const ordered = [];
      for (const item of list) {
        const el = map.get(item.id);
        if (!el) continue;
        el.classList.add("gc-draggable-card");
        el.classList.remove("gc-span-12", "gc-span-8", "gc-span-7", "gc-span-6", "gc-span-5", "gc-span-4");
        el.classList.add(`gc-span-${item.span}`);
        el.classList.toggle("gc-layout-hidden", Boolean(item.hidden));
        el.setAttribute("draggable", isEd ? "true" : "false");
        _ensureCardOverlay(el, "dashboard", item);
        _bindCardDrag(el, "dashboard", item.id);
        ordered.push(el);
      }
      _syncChildrenOrderWithoutScrollJump(grid, ordered);
    } else if (scope === "recap") {
      const container = document.querySelector("#recapStudioRoot .rs-bento, #recapStudioRoot .rs-strip-wrap");
      if (!container) {
        if (edState.editing.recap) {
          edState.editing.recap = false;
          _renderToolbar("recap");
        }
        return;
      }
      const isBento = container.classList.contains("rs-bento");
      container.classList.toggle("gc-layout-editing", isEd);
      container.classList.toggle("gc-layout-compact", isEd && isCmp);
      const map = new Map();
      container.querySelectorAll(":scope > [data-layout-card]").forEach((el) => {
        map.set(el.dataset.layoutCard, el);
      });
      const ordered = [];
      for (const item of list) {
        const el = map.get(item.id);
        if (!el) continue;
        el.classList.add("gc-draggable-card");
        if (isBento) {
          el.classList.remove("rs-span-12", "rs-span-8", "rs-span-7", "rs-span-6", "rs-span-5", "rs-span-4");
          el.classList.add(`rs-span-${item.span}`);
        }
        el.classList.toggle("gc-layout-hidden", Boolean(item.hidden));
        el.setAttribute("draggable", isEd ? "true" : "false");
        _ensureCardOverlay(el, "recap", item, isBento);
        _bindCardDrag(el, "recap", item.id);
        ordered.push(el);
      }
      _syncChildrenOrderWithoutScrollJump(container, ordered);
    }
    _restoreScroll(scrollSnap);
  }

  window.gcToggleLayoutEdit = (scope, force) => {
    const next = typeof force === "boolean" ? force : !edState.editing[scope];
    if (scope === "recap" && next) {
      // Ensure Recap is in a card-grid mode (bento or strip) if user was in story/magazine/receipt mode
      const stage = document.querySelector("#recapStudioRoot .rs-stage");
      const curLay = stage ? stage.dataset.layout : "bento";
      const curStyle = stage ? stage.dataset.style : "theme";
      if (curStyle === "receipt" || curLay === "story" || curLay === "magazine") {
        if (curStyle === "receipt" && typeof window.rsSetStyle === "function") window.rsSetStyle("theme");
        if (typeof window.rsSetLayout === "function") window.rsSetLayout("bento");
        if (typeof toast === "function") toast("已切换至 Bento 看板模式以支持拖拽排版");
      }
    }
    edState.editing[scope] = next;
    applyLayout(scope);
    if (window.playAnimeSfx) window.playAnimeSfx("click");
  };

  window.gcApplyRecapCustomLayout = () => applyLayout("recap");
  window.gcApplyDashboardCustomLayout = () => applyLayout("dashboard");
  window.gcResetCustomLayout = (scope) => resetLayout(scope);

  window.gcHydrateLayoutsFromSettings = (settings) => {
    const remote = settings && settings.custom_layouts;
    if (!remote || typeof remote !== "object") return;
    let changed = false;
    if (Array.isArray(remote.dashboard) && remote.dashboard.length) {
      edState.layouts.dashboard = _normalizeLayout("dashboard", remote.dashboard);
      changed = true;
    }
    if (Array.isArray(remote.recap) && remote.recap.length) {
      edState.layouts.recap = _normalizeLayout("recap", remote.recap);
      changed = true;
    }
    if (changed) {
      _persistLayouts(false);
      applyLayout("dashboard");
      applyLayout("recap");
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    _loadFromLocal();
    applyLayout("dashboard");
    const recapBtn = document.getElementById("btnToggleRecapLayoutEdit");
    if (recapBtn) recapBtn.addEventListener("click", () => window.gcToggleLayoutEdit("recap"));
    // Hydrate from server settings once app loads them
    setTimeout(() => {
      if (window.state && window.state.settings) window.gcHydrateLayoutsFromSettings(window.state.settings);
    }, 900);
  });
})();
