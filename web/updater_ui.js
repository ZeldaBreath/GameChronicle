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
    releases: [],
    backups: [],
    loadingReleases: false,
  };

  const UPD_DISMISS_KEY = "gc_upd_dismissed_ver_v1";

  function _dismissKeyForCheck(chk) {
    if (!chk) return "";
    return `${chk.update_kind || ""}:${chk.latest_version || ""}:${chk.latest_commit || ""}`;
  }

  function _hideUpdateBanner() {
    const el = document.getElementById("gcUpdateBanner");
    if (el) el.remove();
  }

  function _showUpdateBanner(chk, forceShow = false) {
    if (!chk || !chk.ok || !chk.has_update) {
      _hideUpdateBanner();
      return;
    }
    const key = _dismissKeyForCheck(chk);
    if (!forceShow) {
      try {
        if (key && localStorage.getItem(UPD_DISMISS_KEY) === key) return;
      } catch { }
    }
    _hideUpdateBanner();
    const banner = document.createElement("div");
    banner.id = "gcUpdateBanner";
    banner.className = "gc-upd-banner";
    const headline = chk.update_kind === "release"
      ? `发现新版本 v${chk.latest_version}`
      : `发现 ${chk.behind_commits || "最新"} 个开源更新提交`;
    const subTxt = (chk.release_notes || chk.message || "点击查看更新内容并一键安全备份升级")
      .replace(/\s+/g, " ")
      .slice(0, 72);
    banner.innerHTML = `
      <div class="gc-upd-banner-ico">🎉</div>
      <div class="gc-upd-banner-body">
        <div class="gc-upd-banner-title">${_e(headline)}</div>
        <div class="gc-upd-banner-sub">${_e(subTxt)}</div>
      </div>
      <div class="gc-upd-banner-ops">
        <button type="button" class="btn btn-xs btn-accent" id="gcUpdGoBtn">立即查看</button>
        <button type="button" class="btn btn-xs btn-ghost" id="gcUpdSkipBtn" title="本次版本不再提示">忽略</button>
      </div>
    `;
    document.body.appendChild(banner);
    banner.querySelector("#gcUpdGoBtn").addEventListener("click", () => {
      _hideUpdateBanner();
      if (typeof switchView === "function") switchView("settings");
      setTimeout(() => {
        const panel = document.getElementById("settingsUpdatePanel");
        if (panel) panel.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 160);
    });
    banner.querySelector("#gcUpdSkipBtn").addEventListener("click", () => {
      try { if (key) localStorage.setItem(UPD_DISMISS_KEY, key); } catch { }
      _hideUpdateBanner();
    });
  }

  window.previewUpdateBanner = (mockVer = "1.2.0") => {
    _showUpdateBanner({
      ok: true,
      has_update: true,
      update_kind: "release",
      latest_version: mockVer,
      release_notes: "新增雪窗双语声优演播、模拟器启动防误捕强化与后台异常一键重试。",
    }, true);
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
      if (meta && meta.cached_check && meta.cached_check.has_update && meta.auto_check !== false) {
        _showUpdateBanner(meta.cached_check, false);
      }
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
      const hasUpd = Boolean(res && res.ok && res.has_update);
      _setSidebarBadge(hasUpd);
      if (hasUpd) _showUpdateBanner(res, !silent);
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

  function _renderBackups() {
    const box = document.getElementById("updBackupsList");
    if (!box) return;
    if (!up.backups.length) {
      box.innerHTML = `<span class="muted">暂无快照（首次执行在线更新或版本切换时将自动生成 WAL 安全快照）。</span>`;
      return;
    }
    box.innerHTML = up.backups.map((b) => `
      <div class="row-inline" style="justify-content:space-between;gap:8px;padding:5px 0;border-bottom:1px dashed var(--border)">
        <div style="min-width:0">
          <span class="badge" style="margin-right:6px">${_e(b.kind || "快照")}</span>
          <code style="font-size:11.5px">${_e(b.filename)}</code>
          <span class="muted" style="margin-left:6px;font-size:11px">${_e(b.created_at)} · ${b.size_mb} MB</span>
        </div>
        <button type="button" class="btn btn-xs btn-outline gc-upd-restore-btn" data-bk="${_e(b.filename)}">♻ 恢复此快照</button>
      </div>
    `).join("");
    box.querySelectorAll(".gc-upd-restore-btn").forEach((btn) => {
      btn.addEventListener("click", () => window.restoreDbBackupNow(btn.dataset.bk || ""));
    });
  }

  function _renderReleasesSelect(noteText = "") {
    const sel = document.getElementById("updReleaseSelect");
    const rbBtn = document.getElementById("btnRollbackVersion");
    const noteEl = document.getElementById("updReleasesNote");
    if (noteEl && noteText) noteEl.textContent = noteText;
    if (!sel) return;
    if (!up.releases.length) {
      sel.innerHTML = `<option value="">暂无已发布的稳定 Release（可在 GitHub 创建 Tag / Release 后拉取）</option>`;
      if (rbBtn) rbBtn.disabled = true;
      return;
    }
    sel.innerHTML = up.releases.map((r, i) => {
      const curTag = r.is_current ? " [当前版本]" : "";
      const dt = r.published_at ? ` · ${r.published_at}` : "";
      return `<option value="${i}" ${r.is_current ? "selected" : ""}>${_e(r.tag_name)}${_e(curTag)} — ${_e(r.name)}${_e(dt)}</option>`;
    }).join("");
    if (rbBtn) rbBtn.disabled = false;
  }

  window.loadStableReleases = async (silent = false) => {
    if (up.loadingReleases) return;
    up.loadingReleases = true;
    const noteEl = document.getElementById("updReleasesNote");
    if (noteEl && !silent) noteEl.textContent = "正在拉取 GitHub 历史稳定版本列表与本地快照...";
    try {
      const repo = (document.getElementById("setUpdateRepo")?.value || "").trim();
      const res = await api(`/api/system/releases?repo=${encodeURIComponent(repo)}`);
      up.releases = (res && res.releases) || [];
      up.backups = (res && res.backups) || [];
      _renderReleasesSelect((res && res.source_note) || "");
      _renderBackups();
    } catch (e) {
      if (noteEl) noteEl.textContent = "拉取版本列表失败：" + e.message;
      if (!silent && typeof toast === "function") toast("拉取版本列表失败：" + e.message, true);
    } finally {
      up.loadingReleases = false;
    }
  };

  window.refreshDbBackups = async () => {
    try {
      const res = await api("/api/system/backups");
      up.backups = (res && res.backups) || [];
      _renderBackups();
    } catch { }
  };

  window.rollbackToSelectedVersion = async () => {
    const sel = document.getElementById("updReleaseSelect");
    const idx = sel ? Number(sel.value) : -1;
    const item = up.releases[idx];
    if (!item) return;
    if (!confirm(`确认将程序安全切换至版本 ${item.tag_name}？\n\n切换前会自动备份当前数据库快照，不会删除你的游戏记录、截图与封面。`)) return;
    const btn = document.getElementById("btnRollbackVersion");
    if (btn) btn.disabled = true;
    try {
      const repo = (document.getElementById("setUpdateRepo")?.value || "").trim();
      const res = await api("/api/system/rollback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_tag: item.tag_name, download_url: item.download_url || "", repo }),
      });
      if (res && res.task && typeof attachSubmittedTask === "function") {
        attachSubmittedTask(res.task, true);
        if (typeof toast === "function") toast(`已开始切换至 ${item.tag_name}（已自动留存数据库快照），完成后重启后台服务即可生效`);
      }
    } catch (e) {
      if (typeof toast === "function") toast("切换版本失败：" + e.message, true);
    } finally {
      if (btn) btn.disabled = false;
    }
  };

  window.restoreDbBackupNow = async (filename) => {
    if (!filename) return;
    if (!confirm(`确认将本地数据库恢复为快照 ${filename}？\n\n（恢复前会先为当前数据库自动留存一份保护快照，绝不丢失数据）`)) return;
    try {
      const res = await api("/api/system/restore-backup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename }),
      });
      if (typeof toast === "function") toast(res.message || "数据库快照已恢复");
      window.refreshDbBackups();
    } catch (e) {
      if (typeof toast === "function") toast("恢复快照失败：" + e.message, true);
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    const bChk = document.getElementById("btnCheckUpdate");
    if (bChk) bChk.addEventListener("click", () => window.checkAppUpdates(true, false));
    const bApp = document.getElementById("btnApplyUpdate");
    if (bApp) bApp.addEventListener("click", () => window.applyAppUpdateNow());
    const bRst = document.getElementById("btnRestartBackend");
    if (bRst) bRst.addEventListener("click", () => window.restartAppBackendNow());
    const bFetchRel = document.getElementById("btnFetchReleases");
    if (bFetchRel) bFetchRel.addEventListener("click", () => window.loadStableReleases(false));
    const bRb = document.getElementById("btnRollbackVersion");
    if (bRb) bRb.addEventListener("click", () => window.rollbackToSelectedVersion());
    const bRefBk = document.getElementById("btnRefreshBackups");
    if (bRefBk) bRefBk.addEventListener("click", () => window.refreshDbBackups());
    const autoChk = document.getElementById("setUpdateAutoCheck");
    if (autoChk) {
      autoChk.addEventListener("change", () => {
        const nextVal = autoChk.checked;
        if (window.state && window.state.settings) window.state.settings.update_auto_check = nextVal;
        api("/api/settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ update_auto_check: nextVal }),
        }).catch(() => {
          autoChk.checked = !nextVal;
          if (window.state && window.state.settings) window.state.settings.update_auto_check = !nextVal;
        });
        if (!nextVal) _hideUpdateBanner();
      });
    }
    const drawer = document.getElementById("updRollbackDrawer");
    if (drawer) {
      drawer.addEventListener("toggle", () => {
        if (drawer.open && !up.releases.length && !up.backups.length) {
          window.loadStableReleases(true);
        }
      });
    }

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
