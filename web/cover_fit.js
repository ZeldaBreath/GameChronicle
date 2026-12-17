/* ============================================================================
   GameChronicle · 封面自适应显示
   封面来源比例五花八门（Steam 横版头图 / 竖版海报 / 方形卡带 / 截图兜底）。
   当图片比例与容器差异明显时，改为完整显示（contain），空白处用同图模糊铺底，
   避免标题文字被裁掉；比例接近时保持铺满裁切。
   ============================================================================ */
(() => {
  const MIN_BOX = 80;          // tiny list icons keep plain cropping
  const MISMATCH = 1.22;       // aspect difference that triggers full display
  const SKIP = ".avatar-preview, .guild-avatar, [class*='avatar'], .shot-thumb, .strip-thumb, .lightbox, .gc-mascot, .theme-bg-layer, .shots-row, .session-shots";

  function isCoverImg(img) {
    const src = img.currentSrc || img.src || "";
    if (src.includes("/media/covers/")) return true;
    // screenshot used as a cover fallback inside a cover container
    return Boolean(img.closest(".game-cover-wrap, .game-hero-cover, .rs-cal-cell, .gg-cover, .hof-pick-cov, .era-mini-cov"));
  }

  function fit(img) {
    if (!img || !img.naturalWidth || !img.naturalHeight || img.closest(SKIP) || !isCoverImg(img)) return;
    const box = img.parentElement;
    if (!box) return;
    const bw = box.clientWidth;
    const bh = box.clientHeight;
    if (bw < MIN_BOX || bh < MIN_BOX) return;
    // Height-auto containers (detail hero) already show the whole image
    if (getComputedStyle(img).height === "auto" || img.closest(".game-hero-cover")) return;
    const ir = img.naturalWidth / img.naturalHeight;
    const br = bw / bh;
    const diff = Math.max(ir / br, br / ir);
    if (diff < MISMATCH) {
      img.classList.remove("cov-fit");
      box.classList.remove("cov-blur");
      return;
    }
    img.classList.add("cov-fit");
    box.classList.add("cov-blur");
    box.style.setProperty("--cov-bg", `url("${(img.currentSrc || img.src).replace(/"/g, "%22")}")`);
    if (getComputedStyle(box).position === "static") box.style.position = "relative";
  }

  // Capture-phase load listener catches every <img> rendered later by the SPA
  document.addEventListener("load", (e) => { if (e.target && e.target.tagName === "IMG") fit(e.target); }, true);

  // Images already complete when inserted (memory cache) may not fire load in time
  const mo = new MutationObserver((muts) => {
    for (const m of muts) {
      for (const n of m.addedNodes) {
        if (n.nodeType !== 1) continue;
        const imgs = n.tagName === "IMG" ? [n] : n.querySelectorAll ? n.querySelectorAll("img") : [];
        for (const img of imgs) if (img.complete && img.naturalWidth) requestAnimationFrame(() => fit(img));
      }
    }
  });
  document.addEventListener("DOMContentLoaded", () => mo.observe(document.body, { childList: true, subtree: true }));
  window.gcFitCovers = (root = document) => root.querySelectorAll("img").forEach(fit);
})();
