/* ============================================================================
   GameChronicle · Multi-LLM Provider Switcher & Searchable Live Model Picker
   Supports Gemini, OpenAI GPT, Anthropic Claude, DeepSeek, Qwen, Kimi, GLM,
   Doubao, SiliconFlow, OpenRouter, xAI Grok, Ollama, and Custom OpenAI Relays.
   ============================================================================ */
(() => {
  const _e = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));

  const mp = {
    providers: {},
    cache: { vision: null, writer: null },
    openTier: null,
    filter: { vision: "all", writer: "all" },
    query: { vision: "", writer: "" },
  };

  function _collectForm() {
    if (typeof collectSettingsPatch === "function") return collectSettingsPatch();
    return {
      ai_provider_type: document.getElementById("setAiProvider")?.value || "gemini",
      ai_vision_model: document.getElementById("setVisionModel")?.value.trim() || "",
      ai_api_key: document.getElementById("setApiKey")?.value.trim() || "",
      ai_base_url: document.getElementById("setBaseUrl")?.value.trim() || "",
      ai_proxy: document.getElementById("setProxy")?.value.trim() || "",
      ai_writer_provider_type: document.getElementById("setWriterProvider")?.value || "",
      ai_writer_model: document.getElementById("setWriterModel")?.value.trim() || "",
      ai_writer_api_key: document.getElementById("setWriterKey")?.value.trim() || "",
      ai_writer_base_url: document.getElementById("setWriterBaseUrl")?.value.trim() || "",
    };
  }

  function _cacheKey(tier) {
    const f = _collectForm();
    if (tier === "writer") {
      const p = f.ai_writer_provider_type || f.ai_provider_type || "gemini";
      const u = f.ai_writer_base_url || f.ai_base_url || "";
      const k = (f.ai_writer_api_key || f.ai_api_key || "").slice(-6);
      return `${p}|${u}|${k}`;
    }
    return `${f.ai_provider_type || "gemini"}|${f.ai_base_url || ""}|${(f.ai_api_key || "").slice(-6)}`;
  }

  function _effectiveProvider(tier) {
    const f = _collectForm();
    return tier === "writer" ? (f.ai_writer_provider_type || f.ai_provider_type || "gemini") : (f.ai_provider_type || "gemini");
  }

  function _knownDefaultUrls() {
    return new Set(Object.values(mp.providers).map((p) => String(p.default_base_url || "").replace(/\/+$/, "").toLowerCase()).filter(Boolean));
  }

  function _updateProviderHint() {
    const hint = document.getElementById("aiProviderHint");
    if (!hint) return;
    const p = document.getElementById("setAiProvider")?.value || "gemini";
    if (p === "deepseek") {
      hint.textContent = "提示：DeepSeek 官方接口为纯文本模型（写作/分类/整理极高性价比）；若需看图写历程，建议上方用 Gemini / GPT-4o / Qwen-VL，下方「高级」单独给写作模型配 DeepSeek。";
      hint.style.display = "";
    } else if (p === "ollama") {
      hint.textContent = "提示：Ollama / LM Studio 本地服务无需 API Key；点「↻ 拉取列表」可自动读取本机已拉取的全部模型。";
      hint.style.display = "";
    } else if (p === "anthropic") {
      hint.textContent = "提示：已支持 Anthropic Claude 原生 /v1/messages 接口（原生视觉看图 + 扩展思考 + 实时拉取模型列表）。";
      hint.style.display = "";
    } else {
      hint.style.display = "none";
    }
  }

  function _closeAllPopovers() {
    mp.openTier = null;
    ["vision", "writer"].forEach((t) => {
      const pop = document.getElementById(t === "vision" ? "visionModelPop" : "writerModelPop");
      if (pop) pop.style.display = "none";
    });
  }

  function _renderPopover(tier) {
    const pop = document.getElementById(tier === "vision" ? "visionModelPop" : "writerModelPop");
    const inp = document.getElementById(tier === "vision" ? "setVisionModel" : "setWriterModel");
    if (!pop || !inp) return;

    const entry = mp.cache[tier];
    const pKey = _effectiveProvider(tier);
    const pMeta = mp.providers[pKey] || {};
    const models = (entry && entry.models) || pMeta.curated_models || [];
    const curVal = (inp.value || "").trim().toLowerCase();
    const q = (mp.query[tier] || "").trim().toLowerCase();
    const flt = mp.filter[tier] || "all";

    const filtered = models.filter((m) => {
      if (flt === "vision" && !m.vision) return false;
      if (flt === "reasoning" && !m.reasoning) return false;
      if (q) {
        const hay = `${m.id || ""} ${m.name || ""} ${m.desc || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const isLive = entry && entry.source === "live";
    const visCnt = models.filter((m) => m.vision).length;
    const reasCnt = models.filter((m) => m.reasoning).length;
    const srcBadge = isLive
      ? `<span class="gc-mp-badge live">✓ 在线 ${models.length} 个</span>`
      : `<span class="gc-mp-badge">推荐 ${models.length} 个</span>`;

    const noticeHtml = entry && entry.notice
      ? `<div class="gc-mp-notice">${_e(entry.notice)}</div>`
      : "";

    const rowsHtml = filtered.length
      ? filtered.slice(0, 120).map((m) => {
          const isCur = String(m.id || "").toLowerCase() === curVal;
          const tags = [
            m.vision ? `<span class="gc-mp-tag vis">视觉</span>` : "",
            m.reasoning ? `<span class="gc-mp-tag reas">推理</span>` : "",
          ].join("");
          const dispName = m.name && m.name !== m.id ? m.name : "";
          const descTxt = m.desc && m.desc !== m.name && m.desc !== m.id ? m.desc : "";
          const sub = [dispName, descTxt].filter(Boolean).join(" · ");
          return `
            <div class="gc-mp-item ${isCur ? "active" : ""}" data-mp-pick="${_e(m.id)}" data-mp-tier="${tier}">
              <div class="gc-mp-item-top">
                <span class="gc-mp-id">${isCur ? "✓ " : ""}${_e(m.id)}</span>
                <span class="gc-mp-tags">${tags}</span>
              </div>
              ${sub ? `<div class="gc-mp-sub">${_e(sub)}</div>` : ""}
            </div>`;
        }).join("") + (filtered.length > 120 ? `<div class="gc-mp-more">还有 ${filtered.length - 120} 个模型，请输入关键词缩小搜索范围</div>` : "")
      : `<div class="gc-mp-empty">没有匹配「${_e(q)}」的模型，也可直接在上方输入框手动填写任意模型 ID</div>`;

    pop.innerHTML = `
      <div class="gc-mp-head">
        <input type="text" class="input input-sm gc-mp-search" data-mp-search="${tier}" value="${_e(mp.query[tier] || "")}" placeholder="🔍 搜索模型 ID 或名称（如 deepseek / claude / gpt / gemini）..." />
        ${srcBadge}
        <button type="button" class="btn btn-sm btn-ghost gc-mp-refresh" data-mp-fetch="${tier}" title="重新在线拉取该服务商的全部可用模型">↻</button>
      </div>
      <div class="gc-mp-pills">
        <button type="button" class="gc-mp-pill ${flt === "all" ? "active" : ""}" data-mp-flt="all" data-mp-tier="${tier}">全部 (${models.length})</button>
        ${visCnt ? `<button type="button" class="gc-mp-pill ${flt === "vision" ? "active" : ""}" data-mp-flt="vision" data-mp-tier="${tier}">👁 支持看图 (${visCnt})</button>` : ""}
        ${reasCnt ? `<button type="button" class="gc-mp-pill ${flt === "reasoning" ? "active" : ""}" data-mp-flt="reasoning" data-mp-tier="${tier}">🧠 推理 (${reasCnt})</button>` : ""}
      </div>
      ${noticeHtml}
      <div class="gc-mp-list">${rowsHtml}</div>`;

    const sInp = pop.querySelector(".gc-mp-search");
    if (sInp && mp.openTier === tier) {
      sInp.addEventListener("input", () => {
        mp.query[tier] = sInp.value;
        _renderPopover(tier);
        const again = pop.querySelector(".gc-mp-search");
        if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); }
      });
      sInp.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") _closeAllPopovers();
        else if (ev.key === "Enter" && filtered.length) {
          ev.preventDefault();
          _pickModel(tier, filtered[0].id);
        }
      });
    }
  }

  function _pickModel(tier, modelId) {
    const inp = document.getElementById(tier === "vision" ? "setVisionModel" : "setWriterModel");
    if (inp) {
      inp.value = modelId;
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      inp.dispatchEvent(new Event("change", { bubbles: true }));
    }
    _closeAllPopovers();
  }

  window.fetchAiModelsFor = async (tier = "vision", openAfter = true) => {
    const btn = document.getElementById(tier === "vision" ? "btnFetchVisionModels" : "btnFetchWriterModels");
    const oldTxt = btn ? btn.textContent : "";
    if (btn) { btn.disabled = true; btn.textContent = "拉取中..."; }
    try {
      const res = await api(`/api/settings/ai-models?tier=${encodeURIComponent(tier)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(_collectForm()),
      });
      mp.cache[tier] = { ...res, key: _cacheKey(tier) };
      if (openAfter) {
        _closeAllPopovers();
        mp.openTier = tier;
        mp.query[tier] = "";
        const pop = document.getElementById(tier === "vision" ? "visionModelPop" : "writerModelPop");
        if (pop) {
          pop.style.display = "block";
          _renderPopover(tier);
          const sInp = pop.querySelector(".gc-mp-search");
          if (sInp) setTimeout(() => sInp.focus(), 30);
        }
      }
      if (typeof toast === "function") {
        if (res.source === "live") toast(`已实时拉取 ${res.count} 个可用模型（支持搜索筛选）`);
        else if (res.notice) toast(res.notice);
      }
    } catch (e) {
      if (typeof toast === "function") toast("拉取模型列表失败：" + e.message, true);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = oldTxt || "↻ 拉取列表"; }
    }
  };

  window.toggleModelPicker = async (tier = "vision", ev = null) => {
    if (ev) ev.stopPropagation();
    const pop = document.getElementById(tier === "vision" ? "visionModelPop" : "writerModelPop");
    if (!pop) return;
    if (mp.openTier === tier && pop.style.display !== "none") {
      _closeAllPopovers();
      return;
    }
    _closeAllPopovers();
    mp.openTier = tier;
    mp.query[tier] = "";
    pop.style.display = "block";
    _renderPopover(tier);
    const sInp = pop.querySelector(".gc-mp-search");
    if (sInp) setTimeout(() => sInp.focus(), 30);

    // Auto-fetch live list once if key is present and cache key changed
    const curKey = _cacheKey(tier);
    const f = _collectForm();
    const prov = _effectiveProvider(tier);
    const hasKey = prov === "ollama" || Boolean(tier === "writer" ? (f.ai_writer_api_key || f.ai_api_key) : f.ai_api_key);
    if (hasKey && (!mp.cache[tier] || mp.cache[tier].key !== curKey)) {
      window.fetchAiModelsFor(tier, true);
    }
  };

  function _onProviderChange(tier) {
    const sel = document.getElementById(tier === "vision" ? "setAiProvider" : "setWriterProvider");
    const urlInp = document.getElementById(tier === "vision" ? "setBaseUrl" : "setWriterBaseUrl");
    const modInp = document.getElementById(tier === "vision" ? "setVisionModel" : "setWriterModel");
    if (!sel) return;
    const pKey = sel.value;
    mp.cache[tier] = null;
    if (tier === "vision") _updateProviderHint();
    if (!pKey) {
      if (urlInp) urlInp.placeholder = "留空则沿用上方 Base URL";
      return;
    }
    const meta = mp.providers[pKey];
    if (!meta) return;
    if (urlInp) {
      urlInp.placeholder = meta.default_base_url || "";
      const curUrl = (urlInp.value || "").trim().replace(/\/+$/, "").toLowerCase();
      if (!curUrl || _knownDefaultUrls().has(curUrl)) {
        urlInp.value = meta.default_base_url || "";
      }
    }
    if (modInp) {
      const defModel = tier === "writer" ? meta.default_writer_model : meta.default_vision_model;
      modInp.placeholder = defModel || "";
      // Replace model automatically only if current value is empty or another provider's default model
      const allDefs = new Set(
        Object.values(mp.providers).flatMap((x) => [x.default_vision_model, x.default_writer_model]).filter(Boolean).map((s) => s.toLowerCase())
      );
      if (!modInp.value.trim() || allDefs.has(modInp.value.trim().toLowerCase())) {
        modInp.value = defModel || "";
      }
      if (tier === "vision") {
        // Also update writer model placeholder/default if writer inherits primary provider
        const wp = document.getElementById("setWriterProvider")?.value || "";
        const wm = document.getElementById("setWriterModel");
        if (!wp && wm) {
          wm.placeholder = meta.default_writer_model || "";
          if (!wm.value.trim() || allDefs.has(wm.value.trim().toLowerCase())) {
            wm.value = meta.default_writer_model || "";
          }
        }
      }
    }
  }

  document.addEventListener("click", (e) => {
    const pick = e.target.closest("[data-mp-pick]");
    if (pick) {
      _pickModel(pick.dataset.mpTier, pick.dataset.mpPick);
      return;
    }
    const flt = e.target.closest("[data-mp-flt]");
    if (flt) {
      const t = flt.dataset.mpTier;
      mp.filter[t] = flt.dataset.mpFlt;
      _renderPopover(t);
      return;
    }
    const ref = e.target.closest("[data-mp-fetch]");
    if (ref) {
      window.fetchAiModelsFor(ref.dataset.mpFetch, true);
      return;
    }
    if (!e.target.closest(".gc-mp-wrap")) _closeAllPopovers();
  });

  document.addEventListener("DOMContentLoaded", async () => {
    try {
      const res = await api("/api/settings/ai-providers");
      if (res && res.providers) mp.providers = res.providers;
    } catch { }
    _updateProviderHint();

    const pSel = document.getElementById("setAiProvider");
    if (pSel) pSel.addEventListener("change", () => _onProviderChange("vision"));
    const wpSel = document.getElementById("setWriterProvider");
    if (wpSel) wpSel.addEventListener("change", () => _onProviderChange("writer"));

    const bVis = document.getElementById("btnFetchVisionModels");
    if (bVis) bVis.addEventListener("click", () => window.fetchAiModelsFor("vision", true));
    const bWri = document.getElementById("btnFetchWriterModels");
    if (bWri) bWri.addEventListener("click", () => window.fetchAiModelsFor("writer", true));
    const bVisDrop = document.getElementById("btnOpenVisionPicker");
    if (bVisDrop) bVisDrop.addEventListener("click", (e) => window.toggleModelPicker("vision", e));
    const bWriDrop = document.getElementById("btnOpenWriterPicker");
    if (bWriDrop) bWriDrop.addEventListener("click", (e) => window.toggleModelPicker("writer", e));
  });
})();
