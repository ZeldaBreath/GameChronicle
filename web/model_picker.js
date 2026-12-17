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
    fetchSeq: { vision: 0, writer: 0 },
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

  const KEY_PORTAL_FALLBACK = {
    gemini:      { url: "https://aistudio.google.com/app/apikey", label: "Google AI Studio 获取 Key" },
    openai:      { url: "https://platform.openai.com/api-keys", label: "OpenAI 控制台获取 Key" },
    anthropic:   { url: "https://console.anthropic.com/settings/keys", label: "Anthropic 控制台获取 Key" },
    deepseek:    { url: "https://platform.deepseek.com/api_keys", label: "DeepSeek 开放平台获取 Key" },
    qwen:        { url: "https://bailian.console.aliyun.com/?apiKey=1#/api-key", label: "阿里云百炼获取 Key" },
    moonshot:    { url: "https://platform.moonshot.cn/console/api-keys", label: "Kimi 开放平台获取 Key" },
    zhipu:       { url: "https://bigmodel.cn/usercenter/proj-mgmt/apikeys", label: "智谱 BigModel 获取 Key" },
    doubao:      { url: "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey", label: "火山方舟获取 Key" },
    siliconflow: { url: "https://cloud.siliconflow.cn/account/ak", label: "硅基流动获取 Key" },
    openrouter:  { url: "https://openrouter.ai/settings/keys", label: "OpenRouter 获取 Key" },
    xai:         { url: "https://console.x.ai/", label: "xAI 控制台获取 Key" },
    ollama:      { url: "https://ollama.com/download", label: "本地免 Key · 下载 Ollama" },
    openai_compat: { url: "", label: "" },
  };

  function _updateKeyLink(tier) {
    const isWriter = tier === "writer";
    const sel = document.getElementById(isWriter ? "setWriterProvider" : "setAiProvider");
    const link = document.getElementById(isWriter ? "writerKeyGetLink" : "aiKeyGetLink");
    const hint = document.getElementById(isWriter ? "writerKeyGetHint" : "aiKeyGetHint");
    if (!sel || !link) return;
    const pKey = sel.value || "";
    if (isWriter && !pKey) {
      link.style.display = "none";
      if (hint) {
        hint.textContent = "留空沿用主模型 Key";
        hint.style.display = "";
      }
      return;
    }
    const effKey = pKey || "gemini";
    const meta = mp.providers[effKey] || {};
    const fb = KEY_PORTAL_FALLBACK[effKey] || {};
    const url = String(meta.api_key_url ?? fb.url ?? "").trim();
    const label = String(meta.api_key_label ?? fb.label ?? "").trim();
    if (url && /^https?:\/\//i.test(url)) {
      link.href = url;
      link.rel = "noopener noreferrer";
      link.textContent = `🔑 ${label || "获取 API Key"} ↗`;
      link.style.display = "";
      if (hint) hint.style.display = "none";
    } else {
      link.style.display = "none";
      if (hint) {
        hint.textContent = effKey === "openai_compat" ? "请前往你使用的中转站控制台获取" : "";
        hint.style.display = hint.textContent ? "" : "none";
      }
    }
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

  window.refreshAiProviderUi = () => {
    _updateProviderHint();
    _updateKeyLink("vision");
    _updateKeyLink("writer");
  };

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

    const existingSearch = pop.querySelector(`.gc-mp-search[data-mp-search="${tier}"]`);
    const pillsHtml = `
        <button type="button" class="gc-mp-pill ${flt === "all" ? "active" : ""}" data-mp-flt="all" data-mp-tier="${tier}">全部 (${models.length})</button>
        ${visCnt ? `<button type="button" class="gc-mp-pill ${flt === "vision" ? "active" : ""}" data-mp-flt="vision" data-mp-tier="${tier}">👁 支持看图 (${visCnt})</button>` : ""}
        ${reasCnt ? `<button type="button" class="gc-mp-pill ${flt === "reasoning" ? "active" : ""}" data-mp-flt="reasoning" data-mp-tier="${tier}">🧠 推理 (${reasCnt})</button>` : ""}`;

    if (existingSearch) {
      if (existingSearch.value !== (mp.query[tier] || "")) existingSearch.value = mp.query[tier] || "";
      const badgeEl = pop.querySelector(".gc-mp-badge-slot");
      if (badgeEl) badgeEl.innerHTML = srcBadge;
      const pillsEl = pop.querySelector(".gc-mp-pills");
      if (pillsEl) pillsEl.innerHTML = pillsHtml;
      const noticeSlot = pop.querySelector(".gc-mp-notice-slot");
      if (noticeSlot) noticeSlot.innerHTML = noticeHtml;
      const listEl = pop.querySelector(".gc-mp-list");
      if (listEl) listEl.innerHTML = rowsHtml;
      pop._mpFirstId = filtered.length ? filtered[0].id : "";
      return;
    }

    pop.innerHTML = `
      <div class="gc-mp-head">
        <input type="text" class="input input-sm gc-mp-search" data-mp-search="${tier}" value="${_e(mp.query[tier] || "")}" placeholder="🔍 搜索模型 ID 或名称（如 deepseek / claude / gpt / gemini）..." />
        <span class="gc-mp-badge-slot">${srcBadge}</span>
        <button type="button" class="btn btn-sm btn-ghost gc-mp-refresh" data-mp-fetch="${tier}" title="重新在线拉取该服务商的全部可用模型">↻</button>
      </div>
      <div class="gc-mp-pills">${pillsHtml}</div>
      <div class="gc-mp-notice-slot">${noticeHtml}</div>
      <div class="gc-mp-list">${rowsHtml}</div>`;
    pop._mpFirstId = filtered.length ? filtered[0].id : "";

    const sInp = pop.querySelector(".gc-mp-search");
    if (sInp) {
      sInp.addEventListener("input", () => {
        mp.query[tier] = sInp.value;
        _renderPopover(tier);
      });
      sInp.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") _closeAllPopovers();
        else if (ev.key === "Enter" && pop._mpFirstId) {
          ev.preventDefault();
          _pickModel(tier, pop._mpFirstId);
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

  window.fetchAiModelsFor = async (tier = "vision", openAfter = true, opts = {}) => {
    const reqSeq = ++mp.fetchSeq[tier];
    const reqKey = _cacheKey(tier);
    const autoTriggered = Boolean(opts && opts.autoTriggered);
    const btn = document.getElementById(tier === "vision" ? "btnFetchVisionModels" : "btnFetchWriterModels");
    if (btn) {
      if (!btn.dataset.origTxt) btn.dataset.origTxt = btn.textContent || "↻ 拉取列表";
      btn.disabled = true;
      btn.textContent = "拉取中...";
    }
    try {
      const res = await api(`/api/settings/ai-models?tier=${encodeURIComponent(tier)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(_collectForm()),
      });
      if (reqSeq !== mp.fetchSeq[tier] || reqKey !== _cacheKey(tier)) return;
      mp.cache[tier] = { ...res, key: reqKey };
      const shouldRenderOpen = openAfter && (!autoTriggered || mp.openTier === tier);
      if (shouldRenderOpen) {
        if (mp.openTier !== tier) {
          _closeAllPopovers();
          mp.openTier = tier;
          mp.query[tier] = "";
        }
        const pop = document.getElementById(tier === "vision" ? "visionModelPop" : "writerModelPop");
        if (pop) {
          pop.style.display = "block";
          _renderPopover(tier);
          if (!autoTriggered) {
            const sInp = pop.querySelector(".gc-mp-search");
            if (sInp) setTimeout(() => sInp.focus(), 30);
          }
        }
      }
      if (typeof toast === "function") {
        if (res.source === "live") toast(`已实时拉取 ${res.count} 个可用模型（支持搜索筛选）`);
        else if (res.notice) toast(res.notice);
      }
    } catch (e) {
      if (reqSeq !== mp.fetchSeq[tier]) return;
      if (typeof toast === "function") toast("拉取模型列表失败：" + e.message, true);
    } finally {
      if (btn && reqSeq === mp.fetchSeq[tier]) {
        btn.disabled = false;
        btn.textContent = btn.dataset.origTxt || "↻ 拉取列表";
      }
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
      window.fetchAiModelsFor(tier, true, { autoTriggered: true });
    }
  };

  function _onProviderChange(tier) {
    const sel = document.getElementById(tier === "vision" ? "setAiProvider" : "setWriterProvider");
    const urlInp = document.getElementById(tier === "vision" ? "setBaseUrl" : "setWriterBaseUrl");
    const modInp = document.getElementById(tier === "vision" ? "setVisionModel" : "setWriterModel");
    if (!sel) return;
    const pKey = sel.value;
    mp.cache[tier] = null;
    mp.fetchSeq[tier] += 1;
    if (tier === "vision") {
      _updateProviderHint();
      if (!(document.getElementById("setWriterProvider")?.value || "")) {
        mp.cache.writer = null;
        mp.fetchSeq.writer += 1;
      }
    }
    _updateKeyLink(tier);
    if (tier === "vision") _updateKeyLink("writer");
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
    const tgt = e.target;
    if (!tgt || !tgt.closest) return;
    const pick = tgt.closest("[data-mp-pick]");
    if (pick) {
      _pickModel(pick.dataset.mpTier, pick.dataset.mpPick);
      return;
    }
    const flt = tgt.closest("[data-mp-flt]");
    if (flt) {
      const t = flt.dataset.mpTier;
      mp.filter[t] = flt.dataset.mpFlt;
      _renderPopover(t);
      return;
    }
    const ref = tgt.closest("[data-mp-fetch]");
    if (ref) {
      window.fetchAiModelsFor(ref.dataset.mpFetch, true);
      return;
    }
    if (!tgt.closest(".gc-mp-wrap")) _closeAllPopovers();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && mp.openTier) _closeAllPopovers();
  });

  document.addEventListener("DOMContentLoaded", async () => {
    window.refreshAiProviderUi();
    try {
      const res = await api("/api/settings/ai-providers");
      if (res && res.providers) mp.providers = res.providers;
    } catch { }
    window.refreshAiProviderUi();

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
