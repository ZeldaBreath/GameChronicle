/* ============================================================================
   GameChronicle · Recap Film 2.0 — Full-Screen Cinematic Personal Game Film
   - Platform-aware boot sequence · Odometer reveal · CSS-3D cover galaxy
   - View-Transition champion morph · Private story moments · Award ceremony
   - Color-DNA barcode + 24h dial · Movie credits roll · Save-complete ending
   - Pausable scene clock (hold to pause), keyboard / tap / Gamepad navigation
   - Respects fx_preset, prefers-reduced-motion, and auto-lightens while gaming
   ============================================================================ */
(() => {
  const MUTE_KEY = "gc_recap_film_muted_v1";

  const _esc = (s) => (typeof window.esc === "function"
    ? window.esc(s)
    : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));

  function _coverUrl(p) {
    if (!p) return "";
    if (typeof window.coverUrl === "function") return window.coverUrl(p);
    if (/^https?:\/\//i.test(p) || p.startsWith("/")) return p;
    return `/media/covers/${encodeURIComponent(p)}`;
  }

  function gameImg(g, w = 640) {
    if (!g) return "";
    if (typeof window.topGameCoverUrl === "function" && (g.cover_path !== undefined || g.cover_shot_id !== undefined)) {
      const u = window.topGameCoverUrl(g);
      if (u) return u;
    }
    if (g.cover_shot_id) return `/api/media/shot/${g.cover_shot_id}?w=${w}`;
    if (g.cover_path) return _coverUrl(g.cover_path);
    return "";
  }

  const shotUrl = (id, w = 960) => (id ? `/api/media/shot/${id}?w=${w}` : "");
  const ease = (t) => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);
  const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const fmtNum = (n) => Number(n || 0).toLocaleString("en-US");
  const cssBgUrl = (u) => String(u || "").replace(/["'()\\]/g, "\\$&");

  /* ---------------------------------------------------------------------------
     1. WebAudio SFX Synth (no audio files, zero copyright)
     --------------------------------------------------------------------------- */
  const Sfx = {
    ctx: null,
    master: null,
    muted: localStorage.getItem(MUTE_KEY) === "1",
    ensure() {
      if (this.ctx) {
        if (this.ctx.state === "suspended") this.ctx.resume().catch(() => { });
        if (!this.master) {
          this.master = this.ctx.createGain();
          this.master.gain.value = this.muted ? 0 : 0.22;
          this.master.connect(this.ctx.destination);
        }
        return this.ctx;
      }
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        this.ctx = new AC();
        this.master = this.ctx.createGain();
        this.master.gain.value = this.muted ? 0 : 0.22;
        this.master.connect(this.ctx.destination);
      } catch { this.ctx = null; }
      return this.ctx;
    },
    stopAll() {
      if (!this.ctx || !this.master) return;
      try {
        this.master.gain.setValueAtTime(0, this.ctx.currentTime);
        this.master.disconnect();
      } catch { }
      this.master = null;
    },
    setMuted(m) {
      this.muted = Boolean(m);
      try { localStorage.setItem(MUTE_KEY, this.muted ? "1" : "0"); } catch { }
      if (this.master) this.master.gain.value = this.muted ? 0 : 0.22;
    },
    tone(freq, dur = 0.3, type = "sine", vol = 0.4, delay = 0, glideTo = 0) {
      const ctx = this.ensure();
      if (!ctx || !this.master || this.muted) return;
      const t0 = ctx.currentTime + delay;
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.type = type;
      o.frequency.setValueAtTime(freq, t0);
      if (glideTo) o.frequency.exponentialRampToValueAtTime(glideTo, t0 + dur);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.linearRampToValueAtTime(vol, t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0008, t0 + dur);
      o.connect(g);
      g.connect(this.master);
      o.start(t0);
      o.stop(t0 + dur + 0.05);
    },
    noise(dur = 0.5, from = 400, to = 4000, vol = 0.25, delay = 0) {
      const ctx = this.ensure();
      if (!ctx || !this.master || this.muted) return;
      const len = Math.floor(ctx.sampleRate * dur);
      const buf = ctx.createBuffer(1, len, ctx.sampleRate);
      const d = buf.getChannelData(0);
      for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / len);
      const src = ctx.createBufferSource();
      src.buffer = buf;
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.Q.value = 1.4;
      const t0 = ctx.currentTime + delay;
      bp.frequency.setValueAtTime(from, t0);
      bp.frequency.exponentialRampToValueAtTime(to, t0 + dur);
      const g = ctx.createGain();
      g.gain.setValueAtTime(vol, t0);
      g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
      src.connect(bp);
      bp.connect(g);
      g.connect(this.master);
      src.start(t0);
    },
    whoosh() { this.noise(0.42, 300, 3200, 0.18); },
    tick() { this.tone(1800, 0.04, "square", 0.05); },
    chime() { [1046.5, 1318.5, 1568].forEach((f, i) => this.tone(f, 0.9, "sine", 0.18, i * 0.07)); },
    pop() { this.tone(520, 0.16, "triangle", 0.25, 0, 980); },
    fanfare() {
      [[523.25, 0], [659.25, 0.12], [783.99, 0.24], [1046.5, 0.42]].forEach(([f, d]) => {
        this.tone(f, 0.55, "sawtooth", 0.07, d);
        this.tone(f, 0.7, "triangle", 0.12, d);
      });
    },
    boot(kind) {
      if (kind === "bios") {
        this.tone(1000, 0.14, "square", 0.12);
        for (let i = 0; i < 6; i++) this.tone(180 + Math.random() * 60, 0.05, "square", 0.03, 0.4 + i * 0.22);
      } else if (kind === "ring") {
        this.tone(55, 2.2, "sine", 0.35, 0, 82);
        this.tone(110, 2.0, "triangle", 0.12, 0.1, 164);
        this.chime();
      } else {
        this.tone(1568, 0.35, "square", 0.08, 1.05);
        this.tone(2093, 0.9, "square", 0.08, 1.15);
      }
    },
  };

  /* ---------------------------------------------------------------------------
     2. Color DNA extraction from the user's real covers & screenshots
     --------------------------------------------------------------------------- */
  function loadImg(url, timeoutMs = 3500) {
    return new Promise((resolve) => {
      if (!url) return resolve(null);
      const im = new Image();
      let done = false;
      const finish = (v) => {
        if (done) return;
        done = true;
        clearTimeout(tm);
        resolve(v);
      };
      const tm = setTimeout(() => finish(null), timeoutMs);
      im.decoding = "async";
      if (/^https?:\/\//i.test(url) && !url.startsWith(location.origin)) im.crossOrigin = "anonymous";
      im.onload = () => finish(im);
      im.onerror = () => finish(null);
      im.src = url;
    });
  }

  function rgbToHsl(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    let h = 0, s = 0;
    const l = (mx + mn) / 2;
    if (mx !== mn) {
      const d = mx - mn;
      s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
      if (mx === r) h = (g - b) / d + (g < b ? 6 : 0);
      else if (mx === g) h = (b - r) / d + 2;
      else h = (r - g) / d + 4;
      h /= 6;
    }
    return [h, s, l];
  }

  function hslCss(h, s, l) {
    return `hsl(${Math.round(((h % 1) + 1) % 1 * 360)}, ${Math.round(Math.max(0, Math.min(1, s)) * 100)}%, ${Math.round(Math.max(0, Math.min(1, l)) * 100)}%)`;
  }

  function gradeCinemaBar(r, g, b) {
    // Keep each image's true hue & moody atmosphere while lifting pitch-black voids into legible cinema tones
    const [h, s, l] = rgbToHsl(r, g, b);
    const gl = Math.max(0.24, Math.min(0.68, l * 0.78 + 0.19));
    const gs = s < 0.08 ? Math.max(0.08, s * 1.1) : Math.max(0.26, Math.min(0.76, s * 1.16));
    return hslCss(h, gs, gl);
  }

  async function extractColorDna(urls) {
    const fallback = ["#7c3aed", "#ec4899", "#22d3ee", "#f59e0b", "#10b981", "#3b82f6"];
    const uniqueUrls = [...new Set(urls.filter(Boolean))].slice(0, 10);
    const ims = (await Promise.all(uniqueUrls.map((u) => loadImg(u)))).filter(Boolean);
    if (!ims.length) return { palette: fallback, bars: [] };
    const cv = document.createElement("canvas");
    cv.width = 28;
    cv.height = 28;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    const buckets = new Map();
    const bars = [];
    for (const im of ims) {
      try {
        ctx.clearRect(0, 0, 28, 28);
        ctx.drawImage(im, 0, 0, 28, 28);
        const px = ctx.getImageData(0, 0, 28, 28).data;
        for (let i = 0; i < px.length; i += 4) {
          const r = px[i], g = px[i + 1], b = px[i + 2];
          const [, s, l] = rgbToHsl(r, g, b);
          if (l < 0.09 || l > 0.93) continue;
          const key = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);
          const w = 0.5 + s * 3.0;
          const cur = buckets.get(key) || { r: 0, g: 0, b: 0, w: 0 };
          cur.r += r * w; cur.g += g * w; cur.b += b * w; cur.w += w;
          buckets.set(key, cur);
        }
        // Sample 7 vertical film slices (ignoring top/bottom 2px letterbox borders) with chroma-aware weighting
        for (let x = 0; x < 28; x += 4) {
          const col = ctx.getImageData(x, 2, 4, 24).data;
          let wr = 0, wg = 0, wb = 0, wt = 0;
          let ar = 0, ag = 0, ab = 0, an = 0;
          for (let i = 0; i < col.length; i += 4) {
            const r = col[i], g = col[i + 1], b = col[i + 2];
            ar += r; ag += g; ab += b; an++;
            const [, s, l] = rgbToHsl(r, g, b);
            if (l < 0.08 || l > 0.94) continue;
            const w = 0.35 + s * 2.6 + (l > 0.16 && l < 0.8 ? 0.35 : 0);
            wr += r * w; wg += g * w; wb += b * w; wt += w;
          }
          if (wt > 0) {
            bars.push(gradeCinemaBar(wr / wt, wg / wt, wb / wt));
          } else if (an > 0) {
            bars.push(gradeCinemaBar(ar / an, ag / an, ab / an));
          }
        }
      } catch {
        // Tainted cross-origin cover — skip silently
      }
    }
    const ranked = [...buckets.values()]
      .map((c) => ({ r: c.r / c.w, g: c.g / c.w, b: c.b / c.w, w: c.w }))
      .sort((a, b) => b.w - a.w);
    const picked = [];
    for (const c of ranked) {
      const [h, s, l] = rgbToHsl(c.r, c.g, c.b);
      if (s < 0.14) continue;
      if (picked.some((p) => {
        const d = Math.abs(p.h - h);
        return Math.min(d, 1 - d) < 0.075;
      })) continue;
      // Harmonize swatches directly with the graded barcode (authentic hues, cohesive cinema luminance)
      const vs = Math.max(0.36, Math.min(0.78, s * 1.18));
      const vl = Math.max(0.44, Math.min(0.64, l * 0.65 + 0.26));
      picked.push({ h, hex: hslCss(h, vs, vl) });
      if (picked.length >= 6) break;
    }
    // If all games were ultra-desaturated, still include top neutral/warm tones before falling back
    if (picked.length < 4) {
      for (const c of ranked) {
        const [h, s, l] = rgbToHsl(c.r, c.g, c.b);
        if (picked.some((p) => Math.min(Math.abs(p.h - h), 1 - Math.abs(p.h - h)) < 0.08)) continue;
        picked.push({ h, hex: hslCss(h, Math.max(0.24, Math.min(0.62, s * 1.2)), Math.max(0.42, Math.min(0.62, l * 0.6 + 0.25))) });
        if (picked.length >= 6) break;
      }
    }
    const palette = picked.map((p) => p.hex);
    while (palette.length < 4) palette.push(fallback[palette.length]);
    return { palette, bars: bars.slice(0, 70) };
  }

  /* ---------------------------------------------------------------------------
     3. Lightweight Particle Engine (bursts, confetti, stars)
     --------------------------------------------------------------------------- */
  function createParticles(canvas, isLight) {
    const ctx = canvas.getContext("2d");
    let parts = [];
    let dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    return {
      resize,
      burst(x, y, colors, n = 90, power = 9, ringRadius = 0) {
        if (isLight()) n = Math.round(n * 0.35);
        for (let i = 0; i < n; i++) {
          const a = Math.random() * Math.PI * 2;
          const v = (0.45 + Math.random()) * power;
          parts.push({
            x: x + Math.cos(a) * ringRadius,
            y: y + Math.sin(a) * ringRadius,
            vx: Math.cos(a) * v,
            vy: Math.sin(a) * v - 1.6,
            g: 0.16,
            life: 1,
            decay: 0.009 + Math.random() * 0.012,
            size: 2 + Math.random() * 4,
            color: colors[i % colors.length],
            rot: Math.random() * 6,
            vr: (Math.random() - 0.5) * 0.3,
            shape: Math.random() < 0.45 ? "rect" : "dot",
          });
        }
      },
      confetti(colors, n = 140) {
        if (isLight()) n = Math.round(n * 0.3);
        for (let i = 0; i < n; i++) {
          parts.push({
            x: Math.random() * window.innerWidth,
            y: -20 - Math.random() * window.innerHeight * 0.4,
            vx: (Math.random() - 0.5) * 2,
            vy: 2 + Math.random() * 3,
            g: 0.02,
            life: 1,
            decay: 0.0035 + Math.random() * 0.003,
            size: 4 + Math.random() * 5,
            color: colors[i % colors.length],
            rot: Math.random() * 6,
            vr: (Math.random() - 0.5) * 0.25,
            shape: "rect",
          });
        }
      },
      hasActive() {
        return parts.length > 0;
      },
      step() {
        if (!parts.length) {
          if (canvas._gcDirty) {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            canvas._gcDirty = false;
          }
          return false;
        }
        canvas._gcDirty = true;
        ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
        const next = [];
        for (const p of parts) {
          p.vx *= 0.985;
          p.vy = p.vy * 0.985 + p.g;
          p.x += p.vx;
          p.y += p.vy;
          p.rot += p.vr;
          p.life -= p.decay;
          if (p.life <= 0 || p.y > window.innerHeight + 40) continue;
          ctx.globalAlpha = Math.max(0, Math.min(1, p.life * 1.4));
          ctx.fillStyle = p.color;
          if (p.shape === "rect") {
            ctx.save();
            ctx.translate(p.x, p.y);
            ctx.rotate(p.rot);
            ctx.fillRect(-p.size / 2, -p.size / 4, p.size, p.size / 2);
            ctx.restore();
          } else {
            ctx.beginPath();
            ctx.arc(p.x, p.y, p.size / 2, 0, Math.PI * 2);
            ctx.fill();
          }
          next.push(p);
        }
        ctx.globalAlpha = 1;
        parts = next;
        return true;
      },
      clear() { parts = []; ctx.clearRect(0, 0, window.innerWidth, window.innerHeight); },
    };
  }

  /* ---------------------------------------------------------------------------
     4. Scene Builders
     --------------------------------------------------------------------------- */
  function bootKind(data) {
    const top = ((data.camp_breakdown || [])[0] || {}).id || "pc_other";
    if (top === "playstation" || top === "xbox") return "ring";
    if (top === "nintendo" || top === "retro") return "drop";
    return "bios";
  }

  function sceneBoot(stage, api, F) {
    const kind = bootKind(F.data);
    F.root.dataset.boot = kind;
    const d = F.data;
    const opening = F.lines.opening;
    if (kind === "bios") {
      const lines = [
        "GAMECHRONICLE BIOS  v2026.12  (C) Player Memory Systems",
        "",
        `CPU : 玩家之魂 @ ${fmtNum(d.total_hours)} 小时`,
        `MEM : ${fmtNum(d.screenshots_count)} 帧画面 ........ OK`,
        `HDD : 检测到 ${fmtNum(d.games_played)} 个游戏世界 .... OK`,
        `USR : ${d.user_nickname || "PLAYER"}  ·  ${d.label}`,
        "",
        "正在载入存档 ▮",
      ];
      stage.innerHTML = `<div class="rf-boot-bios"><pre id="rfBios"></pre></div><div class="rf-opening" id="rfOpening">${_esc(opening)}</div>`;
      const pre = stage.querySelector("#rfBios");
      lines.forEach((ln, i) => api.at(180 + i * 260, () => {
        if (!pre) return;
        pre.textContent += (i ? "\n" : "") + ln;
        Sfx.tick();
      }));
    } else if (kind === "ring") {
      stage.innerHTML = `
        <div class="rf-boot-ring">
          <div class="rf-ring r1"></div><div class="rf-ring r2"></div><div class="rf-ring r3"></div>
          <div class="rf-boot-word">GAMECHRONICLE</div>
        </div>
        <div class="rf-opening" id="rfOpening">${_esc(opening)}</div>`;
    } else {
      stage.innerHTML = `
        <div class="rf-boot-drop">
          <div class="rf-drop-word">GAMECHRONICLE</div>
          <div class="rf-drop-bar"></div>
        </div>
        <div class="rf-opening is-light" id="rfOpening">${_esc(opening)}</div>`;
    }
    api.at(60, () => Sfx.boot(kind));
    api.at(kind === "bios" ? 2600 : 1950, () => {
      const op = stage.querySelector("#rfOpening");
      if (op) op.classList.add("show");
    });
  }

  const ODO_ROW_EM = 1.16;

  function odometerHtml(chars) {
    let digitIdx = 0;
    return `<div class="rf-odo">${chars.map((ch) => {
      if (/\d/.test(ch)) {
        const k = digitIdx++;
        return `<span class="rf-odo-col" data-k="${k}" data-target="${ch}"><span class="rf-odo-strip">${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0].map((n) => `<b>${n}</b>`).join("")}</span></span>`;
      }
      return `<span class="rf-odo-sep">${_esc(ch)}</span>`;
    }).join("")}</div>`;
  }

  function sceneCounter(stage, api, F) {
    const d = F.data;
    const rawHours = Math.max(0, Number(d.total_hours || 0));
    const displayStr = rawHours > 0 && rawHours < 10
      ? rawHours.toFixed(1)
      : Math.round(rawHours).toLocaleString("en-US");
    const chars = displayStr.split("");
    stage.innerHTML = `
      <div class="rf-counter">
        <div class="rf-kicker">${_esc(d.range_text || "")}</div>
        <div class="rf-counter-label">${_esc(d.user_nickname || "玩家")} 的 ${_esc(d.label || "")}</div>
        <div class="rf-counter-main">${odometerHtml(chars)}<span class="rf-counter-unit">小时</span></div>
        <div class="rf-counter-stats">
          <div><strong data-to="${d.games_played || 0}">0</strong><span>款游戏</span></div>
          <div><strong data-to="${d.total_sessions || 0}">0</strong><span>次游玩</span></div>
          <div><strong data-to="${d.screenshots_count || 0}">0</strong><span>帧画面</span></div>
          <div><strong data-to="${d.first_time_games || 0}">0</strong><span>款新入坑</span></div>
        </div>
      </div>`;
    const cols = [...stage.querySelectorAll(".rf-odo-col")];
    const colCount = cols.length;
    // Each digit column spins independently and locks strictly onto its exact integer target (zero half-digit drift!)
    api.tween(320, 2100, (t) => {
      cols.forEach((col) => {
        const k = Number(col.dataset.k);
        const target = Number(col.dataset.target);
        const strip = col.firstElementChild;
        if (!strip) return;
        if (rawHours === 0) {
          strip.style.transform = `translateY(${(-target * ODO_ROW_EM).toFixed(4)}em)`;
          return;
        }
        const colEnd = colCount <= 1 ? 1 : (0.64 + 0.36 * (k / (colCount - 1)));
        const colT = Math.min(1, t / colEnd);
        if (colT >= 1) {
          strip.style.transform = `translateY(${(-target * ODO_ROW_EM).toFixed(4)}em)`;
        } else {
          const spins = Math.min(3, k + 1);
          const pos = (spins * 10 + target) * ease(colT);
          const wrapped = pos % 10;
          strip.style.transform = `translateY(${(-wrapped * ODO_ROW_EM).toFixed(4)}em)`;
        }
      });
      if (rawHours > 0 && Math.random() < 0.22 && t < 0.96) Sfx.tick();
    });
    const stats = [...stage.querySelectorAll(".rf-counter-stats strong")];
    api.tween(2100, 1400, (t) => {
      stats.forEach((el) => { el.textContent = fmtNum(Math.round(Number(el.dataset.to) * ease(t))); });
    });
    api.at(2500, () => {
      const mainEl = stage.querySelector(".rf-counter-main");
      if (mainEl) {
        const r = mainEl.getBoundingClientRect();
        const ringR = Math.max(70, Math.min(150, r.width * 0.42));
        api.particles.burst(r.left + r.width / 2, r.top + r.height / 2, F.palette, 100, 9.5, ringR);
      }
      if (rawHours > 0) {
        F.root.classList.add("rf-shake");
        api.at(2920, () => F.root.classList.remove("rf-shake"));
      }
      Sfx.pop();
      Sfx.chime();
    });
  }

  function sceneGalaxy(stage, api, F) {
    const d = F.data;
    const tops = (d.top_games || []).slice(0, 18);
    const champ = d.champion || tops[0];
    const others = tops.filter((g) => !champ || g.id !== champ.id);
    const maxH = Math.max(...tops.map((g) => g.hours || 0), 1);
    const rings = [others.slice(0, 5), others.slice(5, 11), others.slice(11, 17)];
    const radii = [31, 45, 59];
    const ringHtml = rings.map((list, ri) => {
      if (!list.length) return "";
      const startOff = ri * 28;
      return `<div class="rf-orbit" style="--r:${radii[ri]}vmin;--spin:${40 + ri * 14}s;--dir:${ri % 2 ? -1 : 1}">
        ${list.map((g, i) => {
          const a = startOff + (360 / list.length) * i;
          const sz = 6.8 + (g.hours / maxH) * 6.2;
          const u = gameImg(g, 320);
          return `<div class="rf-planet" style="--a:${a.toFixed(1)}deg;--sz:${sz.toFixed(1)}vmin">
            <div class="rf-planet-face">${u ? `<img src="${_esc(u)}" alt="" loading="eager"/>` : `<span>${_esc((g.name || "?").slice(0, 2))}</span>`}</div>
          </div>`;
        }).join("")}
      </div>`;
    }).join("");
    const cu = gameImg(champ, 640);
    stage.innerHTML = `
      <div class="rf-galaxy-wrap">
        <div class="rf-kicker rf-abs-top">CHAPTER 01 · 你的游戏星系</div>
        <div class="rf-galaxy">
          <div class="rf-galaxy-tilt">${ringHtml}</div>
          ${champ ? `<div class="rf-sun" style="view-transition-name: rf-champ">${cu ? `<img src="${_esc(cu)}" alt=""/>` : ""}</div>` : ""}
        </div>
        <div class="rf-galaxy-caption">${_esc(others.length)} 颗星球绕着你的年度中心旋转 · 时长越长离你越近</div>
      </div>`;
    api.at(200, () => Sfx.whoosh());
  }

  function sceneChampion(stage, api, F) {
    const ch = F.data.champion;
    if (!ch) {
      stage.innerHTML = `<div class="rf-center"><div class="rf-kicker">CHAPTER 02</div><h2 class="rf-big">新的冒险还没开始</h2></div>`;
      return;
    }
    const cu = gameImg(ch, 960);
    const bg = ch.cover_shot_id ? shotUrl(ch.cover_shot_id, 960) : cu;
    stage.innerHTML = `
      <div class="rf-champ">
        <div class="rf-champ-bg" style="background-image:url('${_esc(cssBgUrl(bg))}')"></div>
        <div class="rf-leak"></div>
        <div class="rf-champ-grid">
          <div class="rf-champ-poster" style="view-transition-name: rf-champ">${cu ? `<img src="${_esc(cu)}" alt=""/>` : ""}<span class="rf-champ-tag">TOP #1</span></div>
          <div class="rf-champ-info">
            <div class="rf-kicker">CHAPTER 02 · 本阶段绝对主角</div>
            <h2 class="rf-champ-name">${_esc(ch.name)}</h2>
            <div class="rf-champ-hours"><strong data-to="${ch.hours || 0}">0</strong><span>小时</span></div>
            <div class="rf-champ-share"><div class="rf-share-bar"><i style="--w:${Math.max(3, ch.share_pct || 0)}%"></i></div><span>占本阶段 ${_esc(ch.share_pct)}%</span></div>
            <div class="rf-champ-line">${_esc(F.lines.champion)}</div>
          </div>
        </div>
      </div>`;
    const el = stage.querySelector(".rf-champ-hours strong");
    api.tween(500, 1600, (t) => { if (el) el.textContent = (Number(el.dataset.to) * ease(t)).toFixed(1); });
    api.at(2100, () => {
      const box = stage.querySelector(".rf-champ");
      if (box) box.classList.add("lit");
      Sfx.chime();
    });
  }

  function sceneMoment(stage, api, F, m) {
    const line = F.lines.moments;
    if (m.id === "latest_night" || m.id === "marathon") {
      const hasShot = Boolean(m.shot_id);
      const pic = hasShot ? shotUrl(m.shot_id, 960) : gameImg(m, 960);
      const endT = String(m.end_time || "02:00");
      const isNight = m.id === "latest_night";
      const clockHtml = isNight
        ? `<div class="rf-clock">${endT.split("").map((c) => (c === ":" ? `<span class="rf-clock-sep">:</span>` : `<span class="rf-clock-d">${_esc(c)}</span>`)).join("")}</div>`
        : `<div class="rf-marathon-badge"><strong>${_esc(m.hours || 0)}</strong><span>小时一口气</span></div>`;
      stage.innerHTML = `
        <div class="rf-night ${isNight ? "is-night" : ""}">
          <div class="rf-stars"></div>
          <div class="rf-kicker">${_esc(m.kicker)} · ${_esc(m.date)}</div>
          ${clockHtml}
          ${pic ? `<div class="rf-polaroid ${hasShot ? "" : "is-cover"}"><img src="${_esc(pic)}" alt=""/><div class="rf-polaroid-cap">${_esc(m.game_name)} · ${_esc(m.start_time)} → ${_esc(endT)}</div></div>` : ""}
          <div class="rf-moment-head">${_esc(m.headline)}</div>
          ${m.note ? `<div class="rf-moment-note">你当时写下：「${_esc(m.note)}」</div>` : ""}
        </div>`;
      api.at(150, () => Sfx.tone(196, 1.4, "sine", 0.18));
    } else if (m.id === "taste_contrast") {
      const [a, b] = m.games || [];
      const fmtMeta = (g) => [...((g && g.genres) || []), g && g.hours != null ? `${g.hours}h` : ""].filter(Boolean).join(" · ");
      stage.innerHTML = `
        <div class="rf-vs">
          <div class="rf-kicker rf-abs-top">${_esc(m.kicker)}</div>
          <div class="rf-vs-side left"><div class="rf-vs-card">${gameImg(a) ? `<img src="${_esc(gameImg(a))}" alt=""/>` : ""}</div><div class="rf-vs-name">${_esc(a && a.name)}</div><div class="rf-vs-meta">${_esc(fmtMeta(a))}</div></div>
          <div class="rf-vs-bolt">VS</div>
          <div class="rf-vs-side right"><div class="rf-vs-card">${gameImg(b) ? `<img src="${_esc(gameImg(b))}" alt=""/>` : ""}</div><div class="rf-vs-name">${_esc(b && b.name)}</div><div class="rf-vs-meta">${_esc(fmtMeta(b))}</div></div>
          <div class="rf-moment-head rf-abs-bottom">${_esc(m.headline)}</div>
        </div>`;
      api.at(700, () => {
        Sfx.noise(0.25, 2000, 200, 0.3);
        const bolt = stage.querySelector(".rf-vs-bolt");
        if (bolt) {
          const r = bolt.getBoundingClientRect();
          api.particles.burst(r.left + r.width / 2, r.top + r.height / 2, ["#fde047", "#ffffff", ...F.palette], 70, 8);
        }
      });
    } else if (m.id === "era_span") {
      const [o, n] = m.games || [];
      const y0 = Number((o && o.year) || 2000);
      const y1 = Number((n && n.year) || 2026);
      stage.innerHTML = `
        <div class="rf-era">
          <div class="rf-kicker">${_esc(m.kicker)}</div>
          <div class="rf-era-year" id="rfEraYear">${y0}</div>
          <div class="rf-era-track"><i id="rfEraFill"></i>
            <div class="rf-era-end left"><div class="rf-era-card">${gameImg(o) ? `<img src="${_esc(gameImg(o))}" alt=""/>` : ""}</div><b>${y0}</b><span>${_esc(o && o.name)}</span></div>
            <div class="rf-era-end right"><div class="rf-era-card">${gameImg(n) ? `<img src="${_esc(gameImg(n))}" alt=""/>` : ""}</div><b>${y1}</b><span>${_esc(n && n.name)}</span></div>
          </div>
          <div class="rf-moment-head">${_esc(m.headline)}</div>
        </div>`;
      const yEl = stage.querySelector("#rfEraYear");
      const fill = stage.querySelector("#rfEraFill");
      api.tween(500, 2600, (t) => {
        const e = easeInOut(t);
        if (yEl) yEl.textContent = String(Math.round(y0 + (y1 - y0) * e));
        if (fill) fill.style.width = `${e * 100}%`;
        if (Math.random() < 0.2 && t < 1) Sfx.tick();
      });
    } else if (m.id === "streak") {
      const realDays = Math.max(1, Number(m.days || 3));
      const gridDays = Math.min(28, realDays);
      const overflow = realDays - gridDays;
      const cu = gameImg(m, 480);
      stage.innerHTML = `
        <div class="rf-streak">
          <div class="rf-kicker">${_esc(m.kicker)} · ${_esc(m.start)} → ${_esc(m.end)}</div>
          <div class="rf-streak-num"><strong>${realDays}</strong><span>天</span></div>
          <div class="rf-streak-grid">${Array.from({ length: gridDays }, (_, i) => `<i style="--d:${i}">${cu ? `<img src="${_esc(cu)}" alt=""/>` : ""}<em>D${i + 1}</em></i>`).join("")}${overflow > 0 ? `<span class="rf-streak-more">+${overflow}天</span>` : ""}</div>
          <div class="rf-moment-head">${_esc(m.headline)}</div>
        </div>`;
      const cells = [...stage.querySelectorAll(".rf-streak-grid i")];
      cells.forEach((c, i) => api.at(260 + i * Math.min(150, 2400 / gridDays), () => {
        c.classList.add("on");
        Sfx.tone(580 + i * 28, 0.08, "triangle", 0.08);
      }));
    }
    if (line && m === (F.data.story_moments || [])[0] && !stage.querySelector(".rf-moment-voice")) {
      stage.insertAdjacentHTML("beforeend", `<div class="rf-moment-voice">${_esc(line)}</div>`);
    }
  }

  function sceneAwards(stage, api, F) {
    const awards = (F.data.awards || []).slice(0, 4);
    stage.innerHTML = `
      <div class="rf-awards">
        <div class="rf-curtain left"></div><div class="rf-curtain right"></div>
        <div class="rf-spot"></div>
        <div class="rf-kicker rf-abs-top">CHAPTER 04 · 颁奖典礼</div>
        <div class="rf-awards-title">${_esc(F.lines.awards)}</div>
        <div class="rf-env-row">
          ${awards.map((a) => {
            const u = gameImg(a, 480);
            return `<div class="rf-env" style="--ac:${_esc(a.accent || "#f59e0b")}">
              <div class="rf-env-card">${u ? `<img src="${_esc(u)}" alt=""/>` : ""}<div class="rf-env-badge">${_esc(a.badge)}</div><div class="rf-env-game">${_esc(a.game_name)}</div><div class="rf-env-metric">${_esc(a.metric)}</div></div>
              <div class="rf-env-back"><span class="rf-env-foil">AWARD</span></div>
              <div class="rf-env-flap"></div>
              <div class="rf-env-seal">★</div>
            </div>`;
          }).join("")}
        </div>
      </div>`;
    api.at(100, () => {
      const box = stage.querySelector(".rf-awards");
      if (box) box.classList.add("open");
      Sfx.noise(0.9, 200, 900, 0.12);
    });
    const envs = [...stage.querySelectorAll(".rf-env")];
    envs.forEach((e, i) => api.at(1300 + i * 1100, () => {
      e.classList.add("torn");
      Sfx.noise(0.2, 3000, 6000, 0.2);
      Sfx.fanfare();
      const r = e.getBoundingClientRect();
      api.particles.burst(r.left + r.width / 2, r.top + r.height * 0.25, [getComputedStyle(e).getPropertyValue("--ac").trim() || "#f59e0b", "#fde047", "#ffffff"], 54, 7, 24);
    }));
  }

  function dialBandColor(h) {
    if (h >= 6 && h < 12) return "#fbbf24";  // 晨光早鸟 06-11
    if (h >= 12 && h < 18) return "#38bdf8"; // 午后漫游 12-17
    if (h >= 18 && h < 23) return "#f472b6"; // 黄金晚间 18-22
    return "#818cf8";                         // 深夜修仙 23-05
  }

  function sceneDna(stage, api, F) {
    const ch = F.data.chronotype || {};
    const hourly = Array.from({ length: 24 }, (_, h) => Number((ch.hourly && ch.hourly[h]) || 0));
    const maxH = Math.max(...hourly, 0);
    const hasHourly = maxH > 0;
    const peakHour = hasHourly ? hourly.indexOf(maxH) : -1;
    const bars = F.bars.length ? F.bars : F.palette;
    const cx = 132, cy = 132, r0 = 58, r1 = 100;
    const pt = (a, rad) => `${(cx + Math.cos(a) * rad).toFixed(1)},${(cy + Math.sin(a) * rad).toFixed(1)}`;
    const segs = Array.from({ length: 24 }, (_, h) => {
      const val = hourly[h];
      const v = hasHourly ? val / maxH : 0;
      const a0 = ((h / 24) * 360 - 90) * Math.PI / 180;
      const a1 = (((h + 0.82) / 24) * 360 - 90) * Math.PI / 180;
      const rr = val > 0 ? (r0 + 6 + (r1 - r0 - 6) * v) : (r0 + 3.5);
      const col = dialBandColor(h);
      const op = val > 0 ? (0.42 + v * 0.58) : 0.16;
      const isPeak = h === peakHour;
      return `<path class="rf-dial-seg ${isPeak ? "is-peak" : ""}" style="--d:${h};--o:${op.toFixed(2)}" d="M${pt(a0, r0)} L${pt(a0, rr)} A${rr.toFixed(1)},${rr.toFixed(1)} 0 0 1 ${pt(a1, rr)} L${pt(a1, r0)} A${r0},${r0} 0 0 0 ${pt(a0, r0)} Z" fill="${col}"/>`;
    }).join("");
    const ticks = [0, 3, 6, 9, 12, 15, 18, 21].map((h) => {
      const a = ((h / 24) * 360 - 90) * Math.PI / 180;
      const major = h % 6 === 0;
      const t0 = r1 + 4, t1 = r1 + (major ? 9 : 6);
      return `<line x1="${(cx + Math.cos(a) * t0).toFixed(1)}" y1="${(cy + Math.sin(a) * t0).toFixed(1)}" x2="${(cx + Math.cos(a) * t1).toFixed(1)}" y2="${(cy + Math.sin(a) * t1).toFixed(1)}" stroke="rgba(226,232,240,${major ? 0.45 : 0.2})" stroke-width="${major ? 1.5 : 1}"/>`;
    }).join("");
    const metaLine = hasHourly
      ? `峰值时段 ${String(peakHour).padStart(2, "0")}:00（${maxH.toFixed(1)}h）· 周末占比 ${ch.weekend_pct || 0}%`
      : "本阶段以跨平台云端汇总记录为主 · 画面主色调已印入上方色彩条形码";
    stage.innerHTML = `
      <div class="rf-dna">
        <div class="rf-kicker">CHAPTER 05 · 你的色彩 DNA 与生物钟</div>
        <div class="rf-barcode">${bars.map((c, i) => `<i style="background:${_esc(c)};--d:${i}"></i>`).join("")}</div>
        <div class="rf-palette">${F.palette.map((c) => `<span style="background:${_esc(c)}" title="${_esc(c)}"></span>`).join("")}</div>
        <div class="rf-dna-row">
          <svg class="rf-dial" viewBox="0 0 264 264" aria-label="24小时游玩分布">
            <circle cx="${cx}" cy="${cy}" r="${r0}" fill="rgba(15,23,42,0.45)" stroke="rgba(255,255,255,0.12)" stroke-width="1"/>
            <circle cx="${cx}" cy="${cy}" r="${r1}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-dasharray="2 4" stroke-width="1"/>
            ${ticks}
            ${segs}
            <text x="${cx}" y="14" text-anchor="middle" dominant-baseline="central" class="rf-dial-hr">00</text>
            <text x="250" y="${cy}" text-anchor="middle" dominant-baseline="central" class="rf-dial-hr">06</text>
            <text x="${cx}" y="250" text-anchor="middle" dominant-baseline="central" class="rf-dial-hr">12</text>
            <text x="14" y="${cy}" text-anchor="middle" dominant-baseline="central" class="rf-dial-hr">18</text>
            <text x="${cx}" y="${cy - 10}" text-anchor="middle" dominant-baseline="central" class="rf-dial-ico">${_esc(ch.icon || "🎮")}</text>
            <text x="${cx}" y="${cy + 20}" text-anchor="middle" dominant-baseline="central" class="rf-dial-lbl">24H</text>
          </svg>
          <div class="rf-dna-text">
            <h3>${_esc(ch.label || "全天候玩家")}</h3>
            <p>${_esc(ch.summary || "")}</p>
            <p class="rf-dim">${_esc(metaLine)}</p>
            <div class="rf-dna-legend">
              <span><b style="background:#fbbf24"></b>06-11 晨光</span>
              <span><b style="background:#38bdf8"></b>12-17 午后</span>
              <span><b style="background:#f472b6"></b>18-22 晚间</span>
              <span><b style="background:#818cf8"></b>23-05 深夜</span>
            </div>
          </div>
        </div>
      </div>`;
    api.at(200, () => Sfx.noise(1.4, 200, 6000, 0.08));
  }

  function sceneCredits(stage, api, F) {
    const d = F.data;
    const tops = (d.top_games || []).slice(0, 10);
    const awards = (d.awards || []).slice(0, 6);
    const plats = (d.camp_breakdown || []).map((c) => c.name);
    stage.innerHTML = `
      <div class="rf-credits">
        <div class="rf-credits-mask">
          <div class="rf-credits-roll" id="rfRoll">
            <div class="rf-cr-title">${_esc(d.user_nickname || "玩家")} 的 ${_esc(d.label || "")}</div>
            <div class="rf-cr-sub">${_esc(d.range_text || "")}</div>
            ${tops.length ? `<div class="rf-cr-sec">主演</div>${tops.map((g) => `<div class="rf-cr-row"><span>${_esc(g.name)}</span><i></i><b>${_esc(g.hours)} 小时</b></div>`).join("")}` : ""}
            ${awards.length ? `<div class="rf-cr-sec">特别出演</div>${awards.map((a) => `<div class="rf-cr-row"><span>${_esc(a.badge)}</span><i></i><b>${_esc(a.game_name)}</b></div>`).join("")}` : ""}
            <div class="rf-cr-sec">摄影</div>
            <div class="rf-cr-row"><span>游戏画面</span><i></i><b>${fmtNum(d.screenshots_count)} 帧</b></div>
            <div class="rf-cr-row"><span>高光抓拍</span><i></i><b>${fmtNum(d.highlights_count)} 次</b></div>
            ${plats.length ? `<div class="rf-cr-sec">取景地</div><div class="rf-cr-center">${plats.map(_esc).join(" · ")}</div>` : ""}
            <div class="rf-cr-sec">人设</div>
            <div class="rf-cr-center">✦ ${_esc(F.persona)}</div>
            <div class="rf-cr-end">${_esc(F.lines.ending)}</div>
            <div class="rf-cr-thanks">Thanks for Playing</div>
          </div>
        </div>
      </div>`;
    const roll = stage.querySelector("#rfRoll");
    const thanks = roll ? roll.querySelector(".rf-cr-thanks") : null;
    let cachedVh = window.innerHeight;
    let cachedTargetCenter = thanks ? (thanks.offsetTop + thanks.offsetHeight / 2) : (roll ? roll.offsetHeight : 0);
    const applyPos = (t) => {
      if (!roll) return;
      const vh = window.innerHeight;
      if (vh !== cachedVh || !cachedTargetCenter) {
        cachedVh = vh;
        cachedTargetCenter = thanks ? (thanks.offsetTop + thanks.offsetHeight / 2) : roll.offsetHeight;
      }
      const startY = Math.round(vh * 0.9);
      const endY = Math.round(vh * 0.5 - cachedTargetCenter);
      roll.style.transform = `translate3d(0, ${(startY + (endY - startY) * t).toFixed(1)}px, 0)`;
    };
    // Position synchronously before first paint so credits NEVER flash at y=0 and jump back down
    applyPos(0);
    api.tween(0, Math.max(3000, F.durCredits - 1100), applyPos);
  }

  function formatSaveSlot(d) {
    const pt = String(d.period_type || "year").toLowerCase();
    const s = String(d.start_date || "");
    const e = String(d.end_date || String(new Date().getFullYear()));
    const yr = e.slice(0, 4) || String(new Date().getFullYear());
    if (pt === "all") return "SLOT ALL";
    if (pt === "week") return "SLOT 7D";
    if (pt === "month" && e.length >= 7) return `SLOT ${e.slice(0, 7)}`;
    if (pt === "quarter" && e.length >= 7) {
      const m = Math.max(1, Math.min(12, parseInt(e.slice(5, 7), 10) || 1));
      return `SLOT ${yr} Q${Math.ceil(m / 3)}`;
    }
    if (pt === "custom" && s.length >= 10 && e.length >= 10) {
      return s.slice(0, 4) === e.slice(0, 4)
        ? `SLOT ${s.slice(5)}~${e.slice(5)}`
        : `SLOT ${s.slice(0, 7)}~${e.slice(0, 7)}`;
    }
    return `SLOT ${yr}`;
  }

  function sceneSave(stage, api, F) {
    const slot = formatSaveSlot(F.data);
    const posterIcon = `<svg class="rf-btn-svg" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/></svg>`;
    stage.innerHTML = `
      <div class="rf-save">
        <div class="rf-save-ico"></div>
        <div class="rf-save-text" id="rfSaveTxt">正在保存……请勿关闭电源</div>
        <div class="rf-save-done" id="rfSaveDone">
          <div class="rf-save-slot">已存档 · ${_esc(slot)}</div>
          <div class="rf-save-quote">“${_esc(F.quote)}”</div>
          <div class="rf-save-actions">
            <button type="button" class="rf-btn" data-act="replay">↺ 重新播放</button>
            <button type="button" class="rf-btn primary" data-act="poster">${posterIcon}<span>导出当前风格海报</span></button>
            <button type="button" class="rf-btn" data-act="close">✕ 退出短片</button>
          </div>
        </div>
      </div>`;
    api.at(1600, () => {
      const box = stage.querySelector(".rf-save");
      if (box) box.classList.add("done");
      Sfx.chime();
      api.particles.confetti(F.palette, 150);
    });
  }

  /* ---------------------------------------------------------------------------
     5. Film Controller (pausable scene clock + navigation)
     --------------------------------------------------------------------------- */
  let film = null;
  let loadToken = 0;
  let loadingRoot = null;

  function fallbackLines(d, ai) {
    const fl = (ai && ai.film_lines) || {};
    const ch = d.champion;
    return {
      opening: fl.opening || (Number(d.games_played || 0) > 0
        ? `${d.range_text || ""}，${fmtNum(d.total_hours)} 小时，${fmtNum(d.games_played)} 款游戏`
        : `${d.range_text || ""} · 新的冒险正待启程`),
      champion: fl.champion || (ch ? `${ch.share_pct}% 的游戏时间，都给了《${ch.name}》` : ""),
      moments: fl.moments || "",
      awards: fl.awards || "接下来，颁几个只有你能拿的奖",
      ending: fl.ending || (ai && ai.ai_quote) || d.default_quote || "下一段存档，从下一次按下开始键算起",
    };
  }

  function buildPlaylist(F) {
    const d = F.data;
    const hasData = Number(d.total_hours || 0) > 0 || Number(d.games_played || 0) > 0;
    const list = [
      { id: "boot", title: "开机", dur: 5400, fn: sceneBoot },
      { id: "counter", title: "数字揭晓", dur: 5200, fn: sceneCounter },
    ];
    if ((d.top_games || []).length >= 3) list.push({ id: "galaxy", title: "游戏星系", dur: 5600, fn: sceneGalaxy });
    if (d.champion) list.push({ id: "champion", title: "绝对主角", dur: 6200, fn: sceneChampion });
    for (const m of (d.story_moments || []).slice(0, 4)) {
      list.push({ id: `moment_${m.id}`, title: m.kicker || "故事切片", dur: 6200, fn: (s, a, f) => sceneMoment(s, a, f, m) });
    }
    const awardsN = Math.min(4, (d.awards || []).length);
    if (awardsN) list.push({ id: "awards", title: "颁奖典礼", dur: 2400 + awardsN * 1100 + 1800, fn: sceneAwards });
    if (hasData || Number(d.screenshots_count || 0) > 0) list.push({ id: "dna", title: "色彩 DNA", dur: 6400, fn: sceneDna });
    if (hasData) list.push({ id: "credits", title: "片尾字幕", dur: F.durCredits, fn: sceneCredits });
    list.push({ id: "save", title: "存档", dur: Infinity, fn: sceneSave });
    return list;
  }

  function isLightMode() {
    const s = (window.state && window.state.settings) || {};
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const gaming = Boolean(window.state && window.state.status && window.state.status.active_session_id);
    return reduced || s.fx_preset === "off" || gaming;
  }

  function renderScene(idx, opts = {}) {
    if (!film) return;
    const F = film;
    const scene = F.list[idx];
    if (!scene) return;
    if (F.vtTimer) { clearTimeout(F.vtTimer); F.vtTimer = 0; }
    F.idx = idx;
    F.renderedIdx = -1;
    F.elapsed = 0;
    F.lastTs = performance.now();
    F.timers = [];
    F.tweens = [];
    F.particles.clear();
    F.root.classList.remove("rf-shake");
    F.root.dataset.scene = scene.id;
    F.root.classList.toggle("rf-light", isLightMode());

    const doRender = () => {
      // Guard: a delayed View-Transition callback must never overwrite a newer scene
      if (!film || film !== F || F.idx !== idx || F.renderedIdx === idx) return;
      F.renderedIdx = idx;
      F.elapsed = 0;
      F.lastTs = performance.now();
      const stage = F.root.querySelector(".rf-stage");
      if (!stage) return;
      stage.classList.remove("rf-enter");
      stage.innerHTML = "";
      const api = {
        at: (ms, fn) => F.timers.push({ at: ms, fn, done: false }),
        tween: (start, dur, fn) => F.tweens.push({ start, dur, fn, done: false }),
        particles: F.particles,
      };
      try { scene.fn(stage, api, F); } catch (e) { console.error("[recap-film]", scene.id, e); }
      F.root.querySelectorAll(".rf-prog i").forEach((bar, i) => {
        bar.classList.toggle("done", i < idx);
        bar.classList.toggle("active", i === idx);
        if (i !== idx) bar.style.setProperty("--p", i < idx ? "1" : "0");
      });
      const ttl = F.root.querySelector(".rf-scene-title");
      if (ttl) ttl.textContent = `${idx + 1} / ${F.list.length} · ${scene.title}`;
    };

    const canVT = typeof document.startViewTransition === "function" && !opts.instant && !isLightMode()
      && scene.id === "champion" && opts.fromId === "galaxy";
    if (F.vt) {
      try { F.vt.skipTransition(); } catch { }
      F.vt = null;
    }
    if (canVT) {
      try {
        const vt = document.startViewTransition(doRender);
        F.vt = vt;
        const clear = () => { if (F.vt === vt) F.vt = null; };
        vt.finished.then(clear, clear);
        vt.ready.catch(() => { });
        vt.updateCallbackDone.catch(() => { });
        // Safety net: if the browser never captures a frame (occluded window), render directly
        F.vtTimer = setTimeout(() => {
          F.vtTimer = 0;
          if (film === F && F.idx === idx && F.renderedIdx !== idx) {
            try { vt.skipTransition(); } catch { }
            doRender();
          }
        }, 700);
      } catch { doRender(); }
    } else {
      doRender();
      const stage = F.root.querySelector(".rf-stage");
      if (stage && !opts.instant) {
        stage.classList.remove("rf-enter");
        void stage.offsetWidth;
        stage.classList.add("rf-enter");
      }
    }
    if (idx > 0 && !opts.silent) Sfx.whoosh();
    if (!F.raf) F.raf = requestAnimationFrame(tick);
  }

  function go(delta) {
    if (!film) return;
    const next = Math.max(0, Math.min(film.list.length - 1, film.idx + delta));
    if (next !== film.idx) {
      const fromId = (film.list[film.idx] || {}).id;
      renderScene(next, { fromId });
    }
  }

  function setPaused(p) {
    if (!film) return;
    film.paused = Boolean(p);
    film.root.classList.toggle("paused", film.paused);
    const btn = film.root.querySelector("[data-act='pause']");
    if (btn) {
      btn.textContent = film.paused ? "▶" : "⏸";
      btn.setAttribute("aria-pressed", film.paused ? "true" : "false");
    }
  }

  function tick(now) {
    if (!film) return;
    const F = film;
    advance(now);
    const activeParts = F.particles.step();
    const curScene = F.list[F.idx];
    const settledOnSave = Boolean(
      curScene
      && curScene.id === "save"
      && !activeParts
      && F.timers.every((t) => t.done)
      && F.tweens.every((tw) => tw.done)
    );
    if (settledOnSave) {
      F.raf = 0;
      return;
    }
    F.raf = requestAnimationFrame(tick);
  }

  // Scene clock: driven by rAF, with an interval fallback so occluded / throttled windows never freeze the film
  function advance(now) {
    if (!film) return;
    const F = film;
    // Cap per-frame delta at 250ms so sparse frames still advance smoothly, without huge jumps after stalls
    const dt = Math.min(250, Math.max(0, now - (F.lastTs || now)));
    F.lastTs = now;
    pollGamepad();
    const hidden = document.hidden;
    if (!F.paused && !F.holding && !hidden) {
      F.elapsed += dt;
      for (const t of F.timers) {
        if (!t.done && F.elapsed >= t.at) {
          t.done = true;
          try { t.fn(); } catch (e) { console.error("[recap-film]", e); }
        }
      }
      for (const tw of F.tweens) {
        if (tw.done || F.elapsed < tw.start) continue;
        const t = Math.min(1, (F.elapsed - tw.start) / Math.max(1, tw.dur));
        try { tw.fn(t); } catch { }
        if (t >= 1) tw.done = true;
      }
      const scene = F.list[F.idx];
      if (scene && Number.isFinite(scene.dur)) {
        const bar = F.root.querySelectorAll(".rf-prog i")[F.idx];
        if (bar) bar.style.setProperty("--p", String(Math.min(1, F.elapsed / scene.dur)));
        if (F.elapsed >= scene.dur) go(1);
      }
    }
  }

  const _padPrev = {};
  function pollGamepad() {
    if (!navigator.getGamepads || !film) return;
    let pads = [];
    try { pads = [...navigator.getGamepads()].filter(Boolean); } catch { return; }
    for (const pad of pads) {
      const pressed = (i) => Boolean(pad.buttons[i] && pad.buttons[i].pressed);
      const edge = (i) => {
        const k = `${pad.index}:${i}`;
        const now = pressed(i);
        const was = _padPrev[k];
        _padPrev[k] = now;
        return now && !was;
      };
      if (edge(0) || edge(15) || edge(5)) go(1);
      if (edge(1) || edge(14) || edge(4)) go(-1);
      if (edge(9)) setPaused(!film.paused);
      if (edge(8)) { window.gcCloseRecapFilm(); return; }
    }
  }

  function onKey(e) {
    if (!film && !loadingRoot) return;
    const k = e.key;
    if (!["ArrowRight", "ArrowLeft", " ", "Escape", "m", "M"].includes(k)) return;
    e.preventDefault();
    e.stopPropagation();
    e.stopImmediatePropagation();
    if (k === "Escape") { window.gcCloseRecapFilm(); return; }
    if (!film) return;
    if (k === "ArrowRight") go(1);
    else if (k === "ArrowLeft") go(-1);
    else if (k === " ") setPaused(!film.paused);
    else toggleMute();
  }

  function toggleMute() {
    Sfx.setMuted(!Sfx.muted);
    const root = (film && film.root) || loadingRoot;
    const b = root && root.querySelector("[data-act='mute']");
    if (b) b.textContent = Sfx.muted ? "🔇" : "🔊";
  }

  function bindPointer(root) {
    let downAt = 0;
    let holdTimer = 0;
    root.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button, a") || !film) return;
      downAt = performance.now();
      holdTimer = setTimeout(() => { if (film) { film.holding = true; root.classList.add("paused"); } }, 220);
    });
    const end = (e) => {
      clearTimeout(holdTimer);
      if (!film) { downAt = 0; return; }
      const wasHold = film.holding;
      film.holding = false;
      if (!film.paused) root.classList.remove("paused");
      if (wasHold || !downAt || e.type === "pointercancel") { downAt = 0; return; }
      if (e.target.closest("button, a")) { downAt = 0; return; }
      const x = e.clientX / window.innerWidth;
      downAt = 0;
      go(x < 0.3 ? -1 : 1);
    };
    root.addEventListener("pointerup", end);
    root.addEventListener("pointercancel", end);
    root.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn) return;
      e.stopPropagation();
      const act = btn.dataset.act;
      if (act === "close") window.gcCloseRecapFilm();
      else if (act === "mute") toggleMute();
      else if (act === "pause" && film) setPaused(!film.paused);
      else if (act === "replay" && film) { setPaused(false); renderScene(0); }
      else if (act === "poster") {
        window.gcCloseRecapFilm();
        if (typeof window.exportStyledRecapPoster === "function") window.exportStyledRecapPoster();
      }
    });
  }

  window.gcPlayRecapFilm = async (dataIn = null) => {
    const data = dataIn || (typeof window.rsGetRecapData === "function" ? window.rsGetRecapData() : null);
    if (!data) {
      if (typeof window.toast === "function") window.toast("回顾数据还在加载，请稍候再试", true);
      return;
    }
    // Abort any running or still-loading film immediately (prevents double-click duplicate overlays!)
    window.gcCloseRecapFilm(true);
    const myToken = ++loadToken;
    Sfx.ensure();
    const ai = typeof window.rsGetActiveAiBlock === "function" ? window.rsGetActiveAiBlock() : null;
    const qIn = document.getElementById("recapQuoteInput");
    const quote = (qIn && qIn.value.trim()) || (ai && ai.ai_quote) || data.default_quote || "";

    const root = document.createElement("div");
    root.className = "rf-root";
    root.id = "gcRecapFilm";
    root.innerHTML = `
      <div class="rf-bg"></div>
      <div class="rf-grain"></div>
      <div class="rf-vignette"></div>
      <div class="rf-stage"></div>
      <canvas class="rf-fx"></canvas>
      <div class="rf-hud">
        <div class="rf-prog"></div>
        <div class="rf-hud-row">
          <span class="rf-scene-title"></span>
          <div class="rf-hud-ops">
            <button type="button" class="rf-ico" data-act="pause" title="暂停 / 继续（空格，或按住屏幕）" aria-pressed="false">⏸</button>
            <button type="button" class="rf-ico" data-act="mute" title="静音（M）">${Sfx.muted ? "🔇" : "🔊"}</button>
            <button type="button" class="rf-ico" data-act="close" title="退出（Esc）">✕</button>
          </div>
        </div>
      </div>
      <div class="rf-loading">正在冲洗你的年度胶片……</div>`;
    loadingRoot = root;
    bindPointer(root);
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(root);
    document.documentElement.classList.add("rf-open");
    requestAnimationFrame(() => root.classList.add("show"));

    const urls = [];
    if (data.champion) urls.push(gameImg(data.champion, 320));
    for (const s of (data.highlight_shots || []).slice(0, 5)) urls.push(shotUrl(s.id, 320));
    for (const g of (data.top_games || []).slice(0, 8)) urls.push(gameImg(g, 320));
    const { palette, bars } = await extractColorDna(urls);
    if (myToken !== loadToken || !document.body.contains(root)) return;
    loadingRoot = null;
    root.style.setProperty("--rf-c1", palette[0]);
    root.style.setProperty("--rf-c2", palette[1]);
    root.style.setProperty("--rf-c3", palette[2]);
    root.style.setProperty("--rf-c4", palette[3]);

    const particles = createParticles(root.querySelector(".rf-fx"), isLightMode);
    film = {
      root,
      data,
      ai,
      quote,
      persona: (ai && ai.persona_title) || data.default_persona || "次元旅人",
      lines: fallbackLines(data, ai),
      palette,
      bars,
      particles,
      durCredits: 9000 + Math.min(10, (data.top_games || []).length) * 450 + Math.min(6, (data.awards || []).length) * 380,
      idx: 0,
      elapsed: 0,
      timers: [],
      tweens: [],
      paused: false,
      holding: false,
      lastTs: 0,
      raf: 0,
      vt: null,
      vtTimer: 0,
      onResize: () => particles.resize(),
    };
    film.list = buildPlaylist(film);
    root.querySelector(".rf-prog").innerHTML = film.list.map(() => "<i></i>").join("");
    root.querySelector(".rf-prog").style.gridTemplateColumns = `repeat(${film.list.length}, 1fr)`;
    const ld = root.querySelector(".rf-loading");
    if (ld) ld.remove();
    window.addEventListener("resize", film.onResize);
    renderScene(0, { instant: true, silent: true });
    film.raf = requestAnimationFrame(tick);
    film.backupTimer = setInterval(() => {
      if (!film) return;
      const now = performance.now();
      if (now - (film.lastTs || now) > 200) advance(now);
    }, 120);
  };

  window.gcCloseRecapFilm = (immediate = false) => {
    loadToken++;
    Sfx.stopAll();
    document.removeEventListener("keydown", onKey, true);
    if (loadingRoot) {
      const lr = loadingRoot;
      loadingRoot = null;
      lr.remove();
      document.documentElement.classList.remove("rf-open");
    }
    if (!film) return;
    const F = film;
    film = null;
    cancelAnimationFrame(F.raf);
    clearInterval(F.backupTimer);
    if (F.vtTimer) clearTimeout(F.vtTimer);
    if (F.vt) { try { F.vt.skipTransition(); } catch { } F.vt = null; }
    window.removeEventListener("resize", F.onResize);
    document.documentElement.classList.remove("rf-open");
    if (immediate) {
      F.root.remove();
      return;
    }
    F.root.classList.remove("show");
    F.root.classList.add("closing");
    setTimeout(() => F.root.remove(), 420);
  };

  window.gcIsRecapFilmOpen = () => Boolean(film || loadingRoot);
})();
