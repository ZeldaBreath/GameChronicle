/* ============================================================================
   GameChronicle · Open-Source Software Updater UI (GitHub Releases + Git)
   ============================================================================ */
(() => {
  const _e = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));

  const up = {
    meta: null,
    latestCheck: null,
    checking: false,
    restarting: false,
  };

  function _setSidebarBadge(show) {
    const navBtn = document.querySelector('#mainNav .nav-item[data-view="settings"]');
    if (!navBtn) return;
    let dot = navBtn.querySelector(".gc-upd-dot");
    if (show) {
      if (!dot) {
        dot = document.createElement("span");
        dot.className = "gc-upd-dot";
        dot.title = "发现新版本可更新";
        navBtn.appendChild(dot);
      }
    } else if (dot) {
      dot.remove();
    }
  }

  function _renderCard() {
    const verEl = document.getElementById("updCurrentBadge");
    const statusEl = document.getElementById("updStatusBox");
    const notesEl = document.getElementById("updNotesBox");
    const applyBtn = document.getElementById("btnApplyUpdate");
    const relLink = document.getElementById("updReleaseLink");
    if (!verEl || !statusEl) return;

    const cur = (up.meta && up.meta.current) || {};
    const modeLbl = cur.install_mode === "git" ? "Git 源码模式" : "发行版模式";
    const shaTxt = cur.commit_short ? ` · ${cur.commit_short}` : "";
    verEl.innerHTML = `<span class="badge badge-cyan">v${_e(cur.version || "1.0.0")}${_e(shaTxt)}</span><span class="badge">${modeLbl}</span>`;

    const chk = up.latestCheck;
    if (relLink) {
      const href = (chk && chk.release_url) || (up.meta && up.meta.releases_url) || "https://github.com/ZeldaBreath/GameChronicle/releases";
      relLink.href = href;
    }

    if (up.checking) {
      statusEl.className = "gc-upd-status";
      statusEl.textContent = "正在连接 GitHub 检查最新版本...";
      if (applyBtn) applyBtn.style.display = "none";
      if (notesEl) notesEl.style.display = "none";
      return;
    }

    if (!chk) {
      statusEl.className = "gc-upd-status";
      statusEl.textContent = "点击右侧「🔍 检查更新」获取 GitHub 最新发布版或主分支更新（更新前会自动备份本地数据库，绝不覆盖 data/ 数据）。";
      if (applyBtn) applyBtn.style.display = "none";
      if (notesEl) notesEl.style.display = "none";
      return;
    }

    if (!chk.ok) {
      statusEl.className = "gc-upd-status is-err";
      statusEl.textContent = chk.error || "检查更新失败";
      if (applyBtn) applyBtn.style.display = "none";
      if (notesEl) notesEl.style.display = "none";
      return;
    }

    _setSidebarBadge(Boolean(chk.has_update));

    if (chk.has_update) {
      statusEl.className = "gc-upd-status is-new";
      const pub = chk.published_at ? ` · 发布于 ${chk.published_at}` : "";
      statusEl.innerHTML = `<strong>🎉 ${_e(chk.message)}</strong><span class="muted" style="margin-left:6px;font-size:12px">${_e(pub)}</span>`;
      if (applyBtn) {
        applyBtn.style.display = "";
        applyBtn.textContent = chk.update_kind === "release" ? `⬇ 一键更新至 v${chk.latest_version}` : `⬇ 一键拉取 ${chk.behind_commits || ""} 个新提交`;
      }
      if (notesEl) {
        if (chk.release_notes) {
          notesEl.style.display = "";
          notesEl.innerHTML = `<div class="gc-upd-notes-head">${_e(chk.release_name || "更新日志")}</div><pre class="gc-upd-notes-pre">${_e(chk.release_notes)}</pre>`;
        } else {
          notesEl.style.display = "none";
        }
      }
    } else {
      statusEl.className = "gc-upd-status is-ok";
      statusEl.textContent = `✓ ${chk.message || "当前已是最新版本"}（检查于 ${chk.checked_at || "刚刚"}）`;
      if (applyBtn) applyBtn.style.display = "none";
      if (notesEl) notesEl.style.display = "none";
    }
  }

  window.loadUpdateCard = async (silentAutoCheck = false) => {
    try {
      const meta = await api("/api/system/version");
      up.meta = meta;
      if (meta && meta.cached_check) up.latestCheck = meta.cached_check;
      const autoChk = document.getElementById("setUpdateAutoCheck");
      const repoInp = document.getElementById("setUpdateRepo");
      const chanSel = document.getElementById("setUpdateChannel");
      if (autoChk) autoChk.checked = meta.auto_check !== false;
      if (repoInp) repoInp.value = meta.repo || "ZeldaBreath/GameChronicle";
      if (chanSel) chanSel.value = meta.channel || "auto";
      _renderCard();
      if (silentAutoCheck && meta.auto_check !== false && !meta.cached_check) {
        window.checkAppUpdates(false, true);
      }
    } catch { }
  };

  window.checkAppUpdates = async (force = true, silent = false) => {
    if (up.checking) return;
    up.checking = true;
    if (!silent) _renderCard();
    try {
      const repo = (document.getElementById("setUpdateRepo")?.value || "").trim();
      const channel = (document.getElementById("setUpdateChannel")?.value || "").trim();
      const res = await api("/api/system/check-update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ force, repo, channel }),
      });
      up.latestCheck = res;
      _setSidebarBadge(Boolean(res && res.ok && res.has_update));
      if (!silent && typeof toast === "function") {
        if (!res.ok) toast(res.error || "检查更新失败", true);
        else if (res.has_update) toast(`🎉 ${res.message}`);
        else toast(res.message || "当前已是最新版本");
      }
    } catch (e) {
      up.latestCheck = { ok: false, error: e.message };
      if (!silent && typeof toast === "function") toast("检查更新失败：" + e.message, true);
    } finally {
      up.checking = false;
      _renderCard();
    }
  };

  window.applyAppUpdateNow = async () => {
    const btn = document.getElementById("btnApplyUpdate");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/system/apply-update", { method: "POST" });
      if (res && res.task && typeof attachSubmittedTask === "function") {
        attachSubmittedTask(res.task, true);
        toast("已开始后台安全更新（自动备份数据库），完成后点击「重启后台服务」即可生效");
      }
    } catch (e) {
      toast("启动更新失败：" + e.message, true);
    } finally {
      if (btn) btn.disabled = false;
    }
  };

  window.restartAppBackendNow = async () => {
    if (up.restarting) return;
    up.restarting = true;
    const btn = document.getElementById("btnRestartBackend");
    const oldTxt = btn ? btn.textContent : "";
    if (btn) { btn.disabled = true; btn.textContent = "正在重启..."; }
    try {
      await api("/api/system/restart", { method: "POST" });
      if (typeof toast === "function") toast("后台服务正在重启，等待自动重连...");
      // Wait for old server to drop & new server to come online, then reload UI cleanly
      const start = Date.now();
      await new Promise((r) => setTimeout(r, 1400));
      while (Date.now() - start < 22000) {
        try {
          const r = await fetch("/api/status", { cache: "no-store" });
          if (r.ok) {
            location.reload();
            return;
          }
        } catch { }
        await new Promise((r) => setTimeout(r, 600));
      }
      if (typeof toast === "function") toast("服务重启耗时较长，请稍后手动刷新页面", true);
    } catch (e) {
      if (typeof toast === "function") toast("重启失败：" + e.message, true);
    } finally {
      up.restarting = false;
      if (btn) { btn.disabled = false; btn.textContent = oldTxt || "🔄 重启后台服务"; }
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    const bChk = document.getElementById("btnCheckUpdate");
    if (bChk) bChk.addEventListener("click", () => window.checkAppUpdates(true, false));
    const bApp = document.getElementById("btnApplyUpdate");
    if (bApp) bApp.addEventListener("click", () => window.applyAppUpdateNow());
    const bRst = document.getElementById("btnRestartBackend");
    if (bRst) bRst.addEventListener("click", () => window.restartAppBackendNow());

    // Handle tray link /#settings-update
    if (location.hash === "#settings-update") {
      setTimeout(() => {
        if (typeof switchView === "function") switchView("settings");
        const panel = document.getElementById("settingsUpdatePanel");
        if (panel) panel.scrollIntoView({ behavior: "smooth", block: "center" });
        window.checkAppUpdates(true, false);
      }, 450);
    } else {
      setTimeout(() => window.loadUpdateCard(true), 1200);
    }
  });
})();
