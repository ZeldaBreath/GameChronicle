/* ============================================================================
   GameChronicle · Pure Hatsune Miku / Virtual Singer Re-Arrangement Engine
   - 8 Virtual Singer Voicebanks (Hatsune Miku Classic/Sweet/Dark/Solid/Vivid/Soft + Teto UTAU + Luo Tianyi)
   - 6 Legendary P-Producer Tuning & Re-Arrangement Presets (Mitchie M / ryo / DECO*27 / wowaka / kz / 40mP)
   - Pure-JS Standard MIDI File (SMF Format 0 & 1) Full-Song Parser
   - 4-Stem Chroma Key + Scale-Snapped YIN Melody Audio Transcriber (ZERO original voice bleed!)
   ============================================================================ */
(() => {
  const midiToHz = (m) => 440 * Math.pow(2, (m - 69) / 12);

  const VOICES = {
    miku_classic: { name: "初音 · Classic (V2/V3)",      short: "初音 Classic", formant: 1.24, oct: 0,   vibRate: 5.8, vibDepth: 11, breath: 0.045, bright: 1.18, color: "#39c5bb" },
    miku_sweet:   { name: "初音 · Sweet (甜美气声)",      short: "初音 Sweet",   formant: 1.32, oct: 0,   vibRate: 5.1, vibDepth: 8,  breath: 0.115, bright: 0.94, color: "#f9a8d4" },
    miku_dark:    { name: "初音 · Dark (深邃空灵)",       short: "初音 Dark",    formant: 1.07, oct: -12, vibRate: 4.6, vibDepth: 14, breath: 0.095, bright: 0.76, color: "#818cf8" },
    miku_solid:   { name: "初音 · Solid / NT (力量电子)", short: "初音 Solid",   formant: 1.18, oct: 0,   vibRate: 6.2, vibDepth: 14, breath: 0.028, bright: 1.42, color: "#22d3ee" },
    miku_vivid:   { name: "初音 · Vivid (元气高音)",      short: "初音 Vivid",   formant: 1.35, oct: 0,   vibRate: 6.0, vibDepth: 10, breath: 0.042, bright: 1.32, color: "#34d399" },
    miku_soft:    { name: "初音 · Soft (温柔治愈)",       short: "初音 Soft",    formant: 1.22, oct: 0,   vibRate: 4.9, vibDepth: 9,  breath: 0.120, bright: 0.82, color: "#93c5fd" },
    teto_utau:    { name: "重音 Teto 风 (UTAU 开源)",     short: "重音 Teto",    formant: 1.15, oct: 0,   vibRate: 6.6, vibDepth: 18, breath: 0.052, bright: 1.28, color: "#fb7185" },
    luotianyi:    { name: "洛天依风 (国风甜嗓)",          short: "洛天依风",     formant: 1.27, oct: 0,   vibRate: 5.3, vibDepth: 12, breath: 0.082, bright: 0.98, color: "#66ccff" },
  };

  // 6 Legendary Vocaloid P-Producer Vocal Tuning & Re-Arrangement Presets
  const PRODUCERS = {
    mitchie_m: {
      name: "🌟 Mitchie M · 拟真神调教",
      short: "Mitchie M 调教",
      scoopSemi: -1.5, scoopMs: 0.055, flickSemi: 0, fallSemi: -0.6,
      vibMul: 1.12, breathMul: 1.25, brightAdd: 0.12, swell: true, consonant: 1.15,
      backing: "pop", desc: "自然起音滑音 + 真实换气强弱动态 + 明亮流行钢琴电音",
    },
    ryo: {
      name: "🎸 ryo (supercell) · 疾走摇滚",
      short: "ryo 摇滚调教",
      scoopSemi: -0.9, scoopMs: 0.036, flickSemi: 0.35, fallSemi: -1.8,
      vibMul: 1.45, breathMul: 0.95, brightAdd: 0.22, swell: true, consonant: 1.05,
      backing: "rock", desc: "高张力清亮嗓音 + 句尾情绪滑落 + 爆发摇滚钢琴电吉他",
    },
    deco27: {
      name: "⚡ DECO*27 · 流行电音爆裂",
      short: "DECO*27 电音调教",
      scoopSemi: 0, scoopMs: 0.022, flickSemi: 0.95, fallSemi: -0.5,
      vibMul: 0.95, breathMul: 0.85, brightAdd: 0.30, swell: false, consonant: 1.35,
      backing: "electro", desc: "爽脆断奏 + 句头尖锐上挑 Pitch Flick + 4/4 电音贝斯鼓组",
    },
    wowaka: {
      name: "🎹 wowaka · 疾走钢琴摇滚",
      short: "wowaka 疾走调教",
      scoopSemi: -0.5, scoopMs: 0.020, flickSemi: 0.55, fallSemi: -1.2,
      vibMul: 0.85, breathMul: 1.15, brightAdd: 0.25, swell: false, consonant: 1.25,
      backing: "piano_rock", desc: "高速紧密连唱 + 紧绷情绪颗粒感 + 疾走强钢琴与双踩",
    },
    kz: {
      name: "💎 kz (livetune) · 透明 Future-Pop",
      short: "kz 透明电音调教",
      scoopSemi: -0.7, scoopMs: 0.048, flickSemi: 0, fallSemi: -0.3,
      vibMul: 1.05, breathMul: 1.10, brightAdd: 0.26, swell: true, consonant: 0.85,
      backing: "future", desc: "极致通透空气高音 + 丝滑连音 + 梦幻星光 Supersaw 琶音",
    },
    "40mp": {
      name: "☁ 40mP · 温暖治愈抒情",
      short: "40mP 抒情调教",
      scoopSemi: -1.1, scoopMs: 0.062, flickSemi: 0, fallSemi: -0.9,
      vibMul: 1.20, breathMul: 1.55, brightAdd: -0.08, swell: true, consonant: 0.80,
      backing: "ballad", desc: "柔和气声包裹 + 温柔慢颤音 + 温暖电钢与木吉他分解",
    },
  };

  const VOWEL_FORMANTS = {
    a: [[780, 7.2, 1.00], [1280, 9.2, 0.74], [2750, 12.0, 0.34]],
    i: [[310, 7.8, 0.95], [2350, 11.2, 0.80], [3150, 12.8, 0.38]],
    u: [[360, 7.8, 0.95], [960, 9.2, 0.60],  [2450, 12.0, 0.26]],
    e: [[530, 7.8, 0.95], [1960, 10.2, 0.76], [2800, 12.0, 0.35]],
    o: [[490, 7.8, 0.95], [920, 9.2, 0.66],  [2600, 12.0, 0.30]],
  };

  const SING_SYLLABLES = [
    { v: "i", txt: "ミ", cons: 2600 }, { v: "u", txt: "ク", cons: 3400 },
    { v: "a", txt: "ラ", cons: 2200 }, { v: "o", txt: "ノ", cons: 1900 },
    { v: "i", txt: "ヒ", cons: 4100 }, { v: "a", txt: "カ", cons: 3300 },
    { v: "i", txt: "リ", cons: 2400 }, { v: "e", txt: "セ", cons: 5200 },
    { v: "a", txt: "カ", cons: 3300 }, { v: "i", txt: "イ", cons: 2600 },
    { v: "o", txt: "ソ", cons: 4800 }, { v: "a", txt: "ラ", cons: 2200 },
    { v: "u", txt: "ユ", cons: 2500 }, { v: "e", txt: "メ", cons: 2000 },
    { v: "a", txt: "ハ", cons: 3900 }, { v: "e", txt: "ネ", cons: 2100 },
  ];

  /* =========================================================================
     1. P-Producer Tuned 3-Formant Vocal Synthesizer
     ========================================================================= */
  function schedVocalNote(ac, vocalBus, noiseBuf, at, midi, dur, voiceKey, producerKey, vowelKey = "a", glideFromMidi = 0, opts = {}) {
    if (!vocalBus || !midi || dur <= 0.02) return;
    const vp = VOICES[voiceKey] || VOICES.miku_classic;
    const pp = PRODUCERS[producerKey] || PRODUCERS.mitchie_m;

    let targetMidi = midi + (vp.oct || 0);
    while (targetMidi > 88) targetMidi -= 12;
    while (targetMidi < 55) targetMidi += 12;
    const freq = midiToHz(targetMidi);

    const isPhraseStart = Boolean(opts.phraseStart);
    const isPhraseEnd = Boolean(opts.phraseEnd);
    const art = String(opts.art || "legato").toLowerCase();
    const prevValid = glideFromMidi && Math.abs(glideFromMidi - targetMidi) <= 10;

    // P-Producer + Original Singing Articulation Pitch Curve (PIT)
    let startFreq = freq;
    let glideSec = 0.032;
    if (art === "scoop" || (isPhraseStart && pp.scoopSemi)) {
      const semi = art === "scoop" ? -1.45 : pp.scoopSemi;
      startFreq = freq * Math.pow(2, semi / 12);
      glideSec = Math.min(dur * 0.36, pp.scoopMs || 0.05);
    } else if (pp.flickSemi && !prevValid) {
      startFreq = freq * Math.pow(2, pp.flickSemi / 12);
      glideSec = Math.min(dur * 0.22, 0.028);
    } else if (prevValid) {
      startFreq = midiToHz(glideFromMidi);
      glideSec = Math.min(dur * 0.32, (art === "legato" || producerKey === "kz") ? 0.052 : 0.028);
    } else {
      startFreq = freq * 0.988;
    }

    // Glottal oscillators: main saw + chorus detuned saw + warm fundamental sine
    const osc1 = ac.createOscillator();
    const osc2 = ac.createOscillator();
    const sub = ac.createOscillator();
    osc1.type = "sawtooth";
    osc2.type = "sawtooth";
    sub.type = "sine";

    const applyPitchCurve = (param, detuneRatio) => {
      param.setValueAtTime(Math.max(40, startFreq * detuneRatio), at);
      param.exponentialRampToValueAtTime(Math.max(40, freq * detuneRatio), at + Math.max(0.012, glideSec));
      if (isPhraseEnd && dur >= 0.24 && pp.fallSemi) {
        const tailStart = at + Math.max(glideSec + 0.04, dur * 0.74);
        param.setValueAtTime(Math.max(40, freq * detuneRatio), tailStart);
        param.exponentialRampToValueAtTime(Math.max(40, freq * detuneRatio * Math.pow(2, pp.fallSemi / 12)), at + dur + 0.02);
      }
    };
    applyPitchCurve(osc1.frequency, 1.0);
    applyPitchCurve(osc2.frequency, producerKey === "kz" ? 1.0048 : 1.0034);
    applyPitchCurve(sub.frequency, 1.0);

    // Delayed Vibrato LFO (VIB) scaled by both Voicebank & P-Producer
    const lfo = ac.createOscillator();
    const lfoG = ac.createGain();
    lfo.type = "sine";
    lfo.frequency.setValueAtTime(vp.vibRate * (producerKey === "ryo" ? 1.05 : (producerKey === "40mp" ? 0.88 : 1.0)), at);
    lfoG.gain.setValueAtTime(0.0001, at);
    const vibBoost = art === "vibrato" ? 1.55 : (art === "staccato" ? 0.55 : 1.0);
    const vibDepth = vp.vibDepth * (pp.vibMul || 1.0) * vibBoost * (dur > 0.34 ? 1.25 : 0.72);
    lfoG.gain.linearRampToValueAtTime(vibDepth, at + Math.min(0.15, dur * 0.55));
    lfo.connect(lfoG);
    lfoG.connect(osc1.detune);
    lfoG.connect(osc2.detune);

    const srcMix = ac.createGain();
    const g1 = ac.createGain(); g1.gain.value = 0.54;
    const g2 = ac.createGain(); g2.gain.value = 0.35;
    const gSub = ac.createGain(); gSub.gain.value = 0.30;
    osc1.connect(g1); g1.connect(srcMix);
    osc2.connect(g2); g2.connect(srcMix);
    sub.connect(gSub); gSub.connect(srcMix);

    // Consonant articulation burst + expressive breathiness (BRE)
    if (noiseBuf && opts.consHz !== 0) {
      const br = ac.createBufferSource();
      br.buffer = noiseBuf;
      br.loop = true;
      const brFlt = ac.createBiquadFilter();
      brFlt.type = "bandpass";
      const consHz = Number(opts.consHz || 3100) * Math.max(0.75, vp.bright + (pp.brightAdd || 0) * 0.4);
      brFlt.frequency.setValueAtTime(Math.min(7200, consHz), at);
      brFlt.Q.value = 1.9;
      const brG = ac.createGain();
      const bBoost = art === "breath" ? 1.65 : 1.0;
      const bAmt = Math.min(0.28, vp.breath * (pp.breathMul || 1.0) * bBoost);
      const cAmt = Math.min(0.32, bAmt * 1.95 * (pp.consonant || 1.0));
      const cDur = Math.max(0.014, Math.min(0.044, Number(opts.consMs || 24) / 1000));
      const tAtkB = at + Math.min(0.010, dur * 0.20);
      const tDecB = at + Math.min(cDur, dur * 0.50);
      const tEndB = at + Math.max(0.045, dur);
      brG.gain.setValueAtTime(0.0001, at);
      brG.gain.linearRampToValueAtTime(cAmt, tAtkB);
      brG.gain.exponentialRampToValueAtTime(Math.max(0.001, bAmt * 0.42), tDecB);
      brG.gain.exponentialRampToValueAtTime(0.0001, tEndB);
      br.connect(brFlt); brFlt.connect(brG); brG.connect(srcMix);
      br.start(at); br.stop(tEndB + 0.03);
    }

    // 3-Band Parallel Vowel Formant Resonator Bank with Diphthong Glide (v1 -> v2 for authentic CN/JP singing!)
    const formants = VOWEL_FORMANTS[vowelKey] || VOWEL_FORMANTS.a;
    const v2Key = String(opts.v2 || "").trim().toLowerCase();
    const formants2 = (v2Key && v2Key !== vowelKey && VOWEL_FORMANTS[v2Key]) ? VOWEL_FORMANTS[v2Key] : null;
    const formantOut = ac.createGain();
    for (let fi = 0; fi < formants.length; fi++) {
      const [fHz, q, amp] = formants[fi];
      const bp = ac.createBiquadFilter();
      bp.type = "bandpass";
      const f1 = Math.min(7400, fHz * vp.formant);
      bp.frequency.setValueAtTime(f1, at);
      if (formants2 && dur >= 0.14) {
        const f2 = Math.min(7400, formants2[fi][0] * vp.formant);
        bp.frequency.setValueAtTime(f1, at + dur * 0.26);
        bp.frequency.exponentialRampToValueAtTime(Math.max(120, f2), at + dur * 0.84);
      }
      bp.Q.value = q;
      const fg = ac.createGain();
      fg.gain.value = amp;
      srcMix.connect(bp); bp.connect(fg); fg.connect(formantOut);
    }

    // Presence air shelf (BRI / CLE)
    const shelf = ac.createBiquadFilter();
    shelf.type = "highshelf";
    shelf.frequency.setValueAtTime(2900, at);
    shelf.gain.setValueAtTime(((vp.bright + (pp.brightAdd || 0)) - 1.0) * 9.5, at);

    // Expressive Dynamics Envelope (DYN) respecting original articulation (staccato vs legato)
    const env = ac.createGain();
    const effDur = art === "staccato" ? Math.max(0.06, dur * 0.68) : dur;
    const atk = Math.min((pp.swell && art !== "staccato") ? 0.042 : 0.016, effDur * 0.25);
    const rel = Math.min(isPhraseEnd ? 0.11 : (art === "staccato" ? 0.035 : 0.065), effDur * 0.30);
    env.gain.setValueAtTime(0.0001, at);
    if (pp.swell && art !== "staccato" && effDur >= 0.28) {
      env.gain.linearRampToValueAtTime(0.38, at + atk);
      env.gain.linearRampToValueAtTime(0.50, at + effDur * 0.45);
      env.gain.linearRampToValueAtTime(0.38, Math.max(at + atk + 0.01, at + effDur - rel));
    } else {
      env.gain.linearRampToValueAtTime(0.48, at + atk);
      env.gain.setValueAtTime(0.42, Math.max(at + atk + 0.01, at + effDur - rel));
    }
    env.gain.exponentialRampToValueAtTime(0.0001, at + effDur + 0.04);

    formantOut.connect(shelf);
    shelf.connect(env);
    env.connect(vocalBus);

    osc1.start(at); osc2.start(at); sub.start(at); lfo.start(at);
    const stopT = at + Math.max(dur, effDur) + 0.06;
    osc1.stop(stopT); osc2.stop(stopT); sub.stop(stopT); lfo.stop(stopT);
  }

  /* =========================================================================
     1B. Expressive Pure Instrumental Lead Synthesizer (Piano / Guitar / Violin / Musicbox / Synth)
     Used automatically for pure instrumental pieces & instrumental intro/interlude bars (ZERO vocals!)
     ========================================================================= */
  function schedLeadInstrumentNote(ac, dest, at, midi, dur, instKind = "piano") {
    if (!dest || !midi || dur <= 0.02) return;
    const freq = midiToHz(midi);
    const kind = String(instKind || "piano").toLowerCase();

    if (kind === "violin") {
      // Expressive bowed string with delayed vibrato & warm lowpass
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      o1.type = "sawtooth"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(freq * 1.0035, at);
      const lfo = ac.createOscillator(), lg = ac.createGain();
      lfo.frequency.setValueAtTime(5.4, at);
      lg.gain.setValueAtTime(0.0001, at);
      lg.gain.linearRampToValueAtTime(10, at + Math.min(0.18, dur * 0.5));
      lfo.connect(lg); lg.connect(o1.detune); lg.connect(o2.detune);
      const flt = ac.createBiquadFilter(); flt.type = "lowpass"; flt.frequency.setValueAtTime(2400, at);
      const g = ac.createGain();
      const atk = Math.min(0.075, dur * 0.30);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(0.16, at + atk);
      g.gain.setValueAtTime(0.14, Math.max(at + atk + 0.01, at + dur * 0.8));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.08);
      o1.connect(flt); o2.connect(flt); flt.connect(g); g.connect(dest);
      o1.start(at); o2.start(at); lfo.start(at);
      o1.stop(at + dur + 0.1); o2.stop(at + dur + 0.1); lfo.stop(at + dur + 0.1);
    } else if (kind === "guitar") {
      // Crisp plucked acoustic/clean guitar (strong transient + rapid brightness decay)
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      o1.type = "triangle"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(freq * 2, at);
      const g2 = ac.createGain(); g2.gain.value = 0.22;
      const flt = ac.createBiquadFilter(); flt.type = "lowpass";
      flt.frequency.setValueAtTime(4400, at);
      flt.frequency.exponentialRampToValueAtTime(680, at + Math.max(0.18, dur * 1.1));
      const g = ac.createGain();
      const ring = Math.max(0.28, dur * 1.35);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(0.24, at + 0.005);
      g.gain.exponentialRampToValueAtTime(0.0001, at + ring);
      o1.connect(flt); o2.connect(g2); g2.connect(flt); flt.connect(g); g.connect(dest);
      o1.start(at); o2.start(at);
      o1.stop(at + ring + 0.03); o2.stop(at + ring + 0.03);
    } else if (kind === "musicbox") {
      // Crystalline anime music box (sine fundamental + bell overtone)
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      o1.type = "sine"; o2.type = "sine";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(freq * 2.998, at);
      const g1 = ac.createGain(), g2 = ac.createGain();
      const ring = Math.max(0.35, dur * 1.5);
      g1.gain.setValueAtTime(0.0001, at);
      g1.gain.linearRampToValueAtTime(0.20, at + 0.004);
      g1.gain.exponentialRampToValueAtTime(0.0001, at + ring);
      g2.gain.setValueAtTime(0.0001, at);
      g2.gain.linearRampToValueAtTime(0.07, at + 0.003);
      g2.gain.exponentialRampToValueAtTime(0.0001, at + ring * 0.45);
      o1.connect(g1); g1.connect(dest);
      o2.connect(g2); g2.connect(dest);
      o1.start(at); o2.start(at);
      o1.stop(at + ring + 0.03); o2.stop(at + ring + 0.03);
    } else if (kind === "synth") {
      const o1 = ac.createOscillator();
      o1.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      const flt = ac.createBiquadFilter(); flt.type = "lowpass";
      flt.frequency.setValueAtTime(3600, at);
      flt.frequency.exponentialRampToValueAtTime(1200, at + dur);
      const g = ac.createGain();
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(0.16, at + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.04);
      o1.connect(flt); flt.connect(g); g.connect(dest);
      o1.start(at); o1.stop(at + dur + 0.06);
    } else {
      // Concert Grand Piano (rich layered fundamental + 2nd/3rd harmonics + realistic hammer decay)
      const o1 = ac.createOscillator(), o2 = ac.createOscillator(), o3 = ac.createOscillator();
      o1.type = "triangle"; o2.type = "sine"; o3.type = "sine";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(freq * 2, at);
      o3.frequency.setValueAtTime(freq * 3, at);
      const g2 = ac.createGain(); g2.gain.value = 0.32;
      const g3 = ac.createGain(); g3.gain.value = 0.10;
      const flt = ac.createBiquadFilter(); flt.type = "lowpass";
      flt.frequency.setValueAtTime(4200, at);
      flt.frequency.exponentialRampToValueAtTime(920, at + Math.max(0.25, dur * 1.25));
      const g = ac.createGain();
      const ring = Math.max(0.32, dur * 1.38);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(0.23, at + 0.006);
      g.gain.exponentialRampToValueAtTime(0.0001, at + ring);
      o1.connect(flt); o2.connect(g2); g2.connect(flt); o3.connect(g3); g3.connect(flt);
      flt.connect(g); g.connect(dest);
      o1.start(at); o2.start(at); o3.start(at);
      o1.stop(at + ring + 0.04); o2.stop(at + ring + 0.04); o3.stop(at + ring + 0.04);
    }
  }

  const _INST_TITLE_RE = /(?:纯音乐|钢琴|八音盒|交响|管弦|卡农|canon|river flows|kiss the rain|music box|orgel|piano|instrumental|\bost\b|\bbgm\b|overture|prelude|hyrule|zelda|castlevania|theme\b|field\b|castle\b|town\b|battle\b)/i;
  function isLikelyInstrumentalTitle(title = "", artist = "") {
    return _INST_TITLE_RE.test(`${title} ${artist}`);
  }

  /* =========================================================================
     2. P-Producer Multi-Instrument Re-Arrangement Backing Synthesizers
     ========================================================================= */
  function _schedPianoNote(ac, dest, at, midi, dur, gainPeak = 0.09, bright = 2600) {
    const osc = ac.createOscillator();
    const osc2 = ac.createOscillator();
    const flt = ac.createBiquadFilter();
    const g = ac.createGain();
    const f = midiToHz(midi);
    osc.type = "triangle";
    osc2.type = "sine";
    osc.frequency.setValueAtTime(f, at);
    osc2.frequency.setValueAtTime(f * 2, at);
    flt.type = "lowpass";
    flt.frequency.setValueAtTime(bright, at);
    flt.frequency.exponentialRampToValueAtTime(Math.max(480, bright * 0.32), at + dur);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(gainPeak, at + 0.008);
    g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
    const g2 = ac.createGain(); g2.gain.value = 0.25;
    osc.connect(flt); osc2.connect(g2); g2.connect(flt);
    flt.connect(g); g.connect(dest);
    osc.start(at); osc2.start(at);
    osc.stop(at + dur + 0.03); osc2.stop(at + dur + 0.03);
  }

  function _schedPadChord(ac, dest, at, chord, dur, gainPeak = 0.055) {
    for (const m of chord.slice(0, 3)) {
      const o1 = ac.createOscillator();
      const o2 = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      const f = midiToHz(m);
      o1.type = "sawtooth"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(f * 0.996, at);
      o2.frequency.setValueAtTime(f * 1.004, at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(1500, at);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(gainPeak, at + Math.min(0.18, dur * 0.3));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      o1.connect(flt); o2.connect(flt); flt.connect(g); g.connect(dest);
      o1.start(at); o2.start(at);
      o1.stop(at + dur + 0.04); o2.stop(at + dur + 0.04);
    }
  }

  function _schedBass(ac, dest, at, midi, dur, punchy = true, gainPeak = 0.17) {
    const osc = ac.createOscillator();
    const flt = ac.createBiquadFilter();
    const g = ac.createGain();
    osc.type = punchy ? "sawtooth" : "triangle";
    osc.frequency.setValueAtTime(midiToHz(midi), at);
    flt.type = "lowpass";
    flt.frequency.setValueAtTime(punchy ? 460 : 300, at);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(gainPeak, at + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
    osc.connect(flt); flt.connect(g); g.connect(dest);
    osc.start(at); osc.stop(at + dur + 0.03);
  }

  function _schedKick(ac, dest, at, gainPeak = 0.30) {
    const osc = ac.createOscillator();
    const g = ac.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(145, at);
    osc.frequency.exponentialRampToValueAtTime(42, at + 0.11);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(gainPeak, at + 0.004);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.15);
    osc.connect(g); g.connect(dest);
    osc.start(at); osc.stop(at + 0.17);
  }

  function _schedSnare(ac, dest, noiseBuf, at, gainPeak = 0.14) {
    if (!noiseBuf) return;
    const src = ac.createBufferSource();
    src.buffer = noiseBuf;
    const bp = ac.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.setValueAtTime(1850, at);
    const g = ac.createGain();
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(gainPeak, at + 0.003);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.11);
    src.connect(bp); bp.connect(g); g.connect(dest);
    src.start(at); src.stop(at + 0.13);
  }

  function _schedHat(ac, dest, noiseBuf, at, open = false, gainPeak = 0.055) {
    if (!noiseBuf) return;
    const src = ac.createBufferSource();
    src.buffer = noiseBuf;
    const hp = ac.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.setValueAtTime(7200, at);
    const g = ac.createGain();
    const d = open ? 0.11 : 0.038;
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(gainPeak, at + 0.002);
    g.gain.exponentialRampToValueAtTime(0.0001, at + d);
    src.connect(hp); hp.connect(g); g.connect(dest);
    src.start(at); src.stop(at + d + 0.02);
  }

  function schedProducerBackingStep(ac, dest, noiseBuf, at, stepSec, inBar, chord, bassMidi, producerKey) {
    if (!dest) return;
    const pp = PRODUCERS[producerKey] || PRODUCERS.mitchie_m;
    const bk = pp.backing || "pop";
    const ch = (chord && chord.length) ? chord : [60, 64, 67];
    const bs = bassMidi || (ch[0] - 12);

    if (bk === "rock" || bk === "piano_rock") {
      // Driving piano chords (ryo / wowaka signature!)
      const pianoHit = bk === "piano_rock" ? (inBar % 2 === 0 || inBar === 3 || inBar === 7) : (inBar === 0 || inBar === 3 || inBar === 4 || inBar === 6);
      if (pianoHit) {
        const octUp = bk === "piano_rock" ? 12 : 0;
        for (const m of ch.slice(0, 3)) {
          _schedPianoNote(ac, dest, at, m + octUp, stepSec * (bk === "piano_rock" ? 0.95 : 1.55), 0.068, 3600);
        }
      }
      // Power-guitar sustain on bar beat 0 for ryo
      if (bk === "rock" && (inBar === 0 || inBar === 4)) {
        _schedPadChord(ac, dest, at, [bs + 12, bs + 19], stepSec * 3.5, 0.048);
      }
      _schedBass(ac, dest, at, inBar % 2 === 0 ? bs : bs + (inBar === 7 ? 7 : 0), stepSec * 0.85, true, 0.15);
      if (inBar === 0 || inBar === 3 || inBar === 4 || (bk === "piano_rock" && inBar === 6)) _schedKick(ac, dest, at, 0.30);
      if (inBar === 2 || inBar === 6) _schedSnare(ac, dest, noiseBuf, at, 0.16);
      _schedHat(ac, dest, noiseBuf, at, inBar === 0, inBar % 2 === 0 ? 0.055 : 0.038);
    } else if (bk === "electro" || bk === "future") {
      // 4-on-the-floor electro groove (DECO*27 / kz)
      if (bk === "future" && inBar === 0) {
        _schedPadChord(ac, dest, at, ch, stepSec * 7.6, 0.05);
      }
      const arpNote = ch[inBar % ch.length] + (inBar >= 4 ? 12 : 0);
      _schedPianoNote(ac, dest, at, arpNote + (bk === "future" ? 12 : 0), stepSec * 0.72, bk === "future" ? 0.065 : 0.075, 4200);
      if (bk === "electro" && (inBar === 0 || inBar === 3 || inBar === 6)) {
        for (const m of ch.slice(0, 3)) _schedPianoNote(ac, dest, at, m, stepSec * 0.7, 0.05, 3400);
      }
      _schedBass(ac, dest, at, inBar % 2 === 0 ? bs : bs + 12, stepSec * 0.82, true, 0.155);
      if (inBar % 2 === 0) _schedKick(ac, dest, at, 0.32);
      if (inBar === 2 || inBar === 6) _schedSnare(ac, dest, noiseBuf, at, 0.15);
      _schedHat(ac, dest, noiseBuf, at, inBar % 2 === 1, inBar % 2 === 1 ? 0.065 : 0.032);
    } else if (bk === "ballad") {
      // Warm Rhodes + delicate arp (40mP)
      if (inBar === 0 || inBar === 4) {
        for (const m of ch.slice(0, 3)) _schedPianoNote(ac, dest, at, m, stepSec * 3.8, 0.065, 1650);
      }
      if (inBar % 2 === 0 || inBar === 5) {
        _schedPianoNote(ac, dest, at, ch[inBar % ch.length] + 12, stepSec * 1.4, 0.055, 2200);
      }
      if (inBar === 0 || inBar === 4) _schedBass(ac, dest, at, bs, stepSec * 3.4, false, 0.15);
      if (inBar === 0 || inBar === 4) _schedKick(ac, dest, at, 0.22);
      if (inBar === 2 || inBar === 6) _schedSnare(ac, dest, noiseBuf, at, 0.085);
      if (inBar % 2 === 0) _schedHat(ac, dest, noiseBuf, at, false, 0.032);
    } else {
      // Pop (Mitchie M): bouncy anime piano + crisp sparkle arp + upbeat groove
      if (inBar === 0 || inBar === 3 || inBar === 4) {
        for (const m of ch.slice(0, 3)) _schedPianoNote(ac, dest, at, m, stepSec * 1.65, 0.068, 3000);
      }
      _schedPianoNote(ac, dest, at, ch[inBar % ch.length] + 12, stepSec * 0.78, 0.052, 3600);
      if (inBar % 2 === 0 || inBar === 7) _schedBass(ac, dest, at, inBar === 7 ? bs + 12 : bs, stepSec * 0.9, true, 0.15);
      if (inBar === 0 || inBar === 4 || inBar === 5) _schedKick(ac, dest, at, 0.28);
      if (inBar === 2 || inBar === 6) _schedSnare(ac, dest, noiseBuf, at, 0.13);
      _schedHat(ac, dest, noiseBuf, at, inBar === 7, inBar % 2 === 1 ? 0.055 : 0.032);
    }
  }

  /* =========================================================================
     3. Pure-JS Standard MIDI File (SMF Format 0 & 1) Full-Song Parser
     ========================================================================= */
  function parseMidiToScore(arrayBuffer, title = "MIDI 曲目", artist = "") {
    const dv = new DataView(arrayBuffer);
    const len = dv.byteLength;
    if (len < 22 || dv.getUint32(0) !== 0x4D546864) { // 'MThd'
      throw new Error("不是有效的标准 MIDI (.mid) 文件");
    }
    const headerLen = dv.getUint32(4);
    const nTracks = dv.getUint16(10);
    const division = dv.getUint16(12);
    if (division & 0x8000) throw new Error("暂不支持 SMPTE 时间码 MIDI");
    const ppq = Math.max(24, division);

    let offset = 8 + headerLen;
    const tempoEvents = [{ tick: 0, usPerBeat: 500000 }]; // default 120 BPM
    const trackNotes = []; // array of arrays of { startTick, endTick, midi, vel, ch }

    const readVLQ = () => {
      let val = 0;
      for (let i = 0; i < 4 && offset < len; i++) {
        const b = dv.getUint8(offset++);
        val = (val << 7) | (b & 0x7F);
        if ((b & 0x80) === 0) break;
      }
      return val;
    };

    for (let t = 0; t < nTracks && offset + 8 <= len; t++) {
      if (dv.getUint32(offset) !== 0x4D54726B) { // 'MTrk'
        // Skip unknown chunk safely
        const sk = dv.getUint32(offset + 4);
        offset += 8 + sk;
        continue;
      }
      const trkLen = dv.getUint32(offset + 4);
      offset += 8;
      const trkEnd = Math.min(len, offset + trkLen);
      let tick = 0;
      let runStatus = 0;
      const active = new Map();
      const notes = [];

      while (offset < trkEnd) {
        tick += readVLQ();
        if (offset >= trkEnd) break;
        let status = dv.getUint8(offset);
        if (status < 0x80) {
          status = runStatus;
        } else {
          offset++;
          if (status < 0xF0) runStatus = status;
        }
        const type = status & 0xF0;
        const ch = status & 0x0F;

        if (status === 0xFF) {
          if (offset >= trkEnd) break;
          const metaType = dv.getUint8(offset++);
          const mLen = readVLQ();
          if (metaType === 0x51 && mLen === 3 && offset + 3 <= trkEnd) {
            const us = (dv.getUint8(offset) << 16) | (dv.getUint8(offset + 1) << 8) | dv.getUint8(offset + 2);
            if (us > 100000 && us < 2000000) tempoEvents.push({ tick, usPerBeat: us });
          }
          offset = Math.min(trkEnd, offset + mLen);
        } else if (status === 0xF0 || status === 0xF7) {
          const sLen = readVLQ();
          offset = Math.min(trkEnd, offset + sLen);
        } else if (type === 0x90 || type === 0x80) {
          if (offset + 2 > trkEnd) break;
          const note = dv.getUint8(offset++);
          const vel = dv.getUint8(offset++);
          const key = (ch << 8) | note;
          if (type === 0x90 && vel > 0) {
            active.set(key, { startTick: tick, midi: note, vel, ch });
          } else {
            const st = active.get(key);
            if (st) {
              active.delete(key);
              if (tick > st.startTick) notes.push({ ...st, endTick: tick });
            }
          }
        } else if (type === 0xC0 || type === 0xD0) {
          offset = Math.min(trkEnd, offset + 1);
        } else if (type === 0xA0 || type === 0xB0 || type === 0xE0) {
          offset = Math.min(trkEnd, offset + 2);
        } else {
          break;
        }
      }
      offset = trkEnd;
      const nonDrum = notes.filter((n) => n.ch !== 9);
      if (nonDrum.length >= 6) trackNotes.push(nonDrum);
    }

    if (!trackNotes.length) throw new Error("此 MIDI 文件中未解析到可用旋律音轨");

    // Sort tempo map & convert ticks -> seconds accurately across tempo changes
    tempoEvents.sort((a, b) => a.tick - b.tick);
    const dedupTempos = [];
    for (const te of tempoEvents) {
      if (dedupTempos.length && dedupTempos[dedupTempos.length - 1].tick === te.tick) {
        dedupTempos[dedupTempos.length - 1] = te;
      } else {
        dedupTempos.push(te);
      }
    }
    const tickToSec = (tk) => {
      let sec = 0;
      for (let i = 0; i < dedupTempos.length; i++) {
        const cur = dedupTempos[i];
        const nextTick = (i + 1 < dedupTempos.length) ? dedupTempos[i + 1].tick : Infinity;
        if (tk <= cur.tick) break;
        const span = Math.min(tk, nextTick) - cur.tick;
        sec += (span / ppq) * (cur.usPerBeat / 1e6);
        if (tk <= nextTick) break;
      }
      return sec;
    };

    const mainBpm = Math.round(Math.max(68, Math.min(196, 60e6 / (dedupTempos[0].usPerBeat || 500000))));
    const allTimedTracks = trackNotes.map((tr) =>
      tr.map((n) => ({
        time: tickToSec(n.startTick),
        dur: Math.max(0.06, Math.min(2.2, tickToSec(n.endTick) - tickToSec(n.startTick))),
        midi: n.midi,
        vel: n.vel,
      })).sort((a, b) => a.time - b.time)
    );

    // Pick best Lead Vocal Melody Track: singing register (60-84), high monophonic clarity, strong note density
    let bestIdx = 0, bestScore = -1;
    allTimedTracks.forEach((tr, idx) => {
      let avgMidi = 0, monoHits = 0;
      for (let i = 0; i < tr.length; i++) {
        avgMidi += tr[i].midi;
        if (i === 0 || tr[i].time - tr[i - 1].time > 0.04) monoHits += 1;
      }
      avgMidi /= tr.length;
      const monoRatio = monoHits / tr.length;
      const regBonus = (avgMidi >= 60 && avgMidi <= 84) ? 1.5 : (avgMidi >= 54 ? 1.0 : 0.4);
      const sc = monoRatio * regBonus * Math.min(260, tr.length);
      if (sc > bestScore) { bestScore = sc; bestIdx = idx; }
    });

    // Build monophonic top-line vocal melody from chosen lead track
    const rawLead = allTimedTracks[bestIdx];
    const vocalNotes = [];
    let sylPtr = 0;
    for (let i = 0; i < rawLead.length; i++) {
      const n = rawLead[i];
      if (vocalNotes.length && Math.abs(n.time - vocalNotes[vocalNotes.length - 1].time) < 0.045) {
        // Keep highest pitch on simultaneous chord hits in lead track
        if (n.midi > vocalNotes[vocalNotes.length - 1].midi) vocalNotes[vocalNotes.length - 1].midi = n.midi;
        continue;
      }
      // Trim previous note slightly so vocal stays crisp & monophonic
      if (vocalNotes.length) {
        const prev = vocalNotes[vocalNotes.length - 1];
        if (prev.time + prev.dur > n.time - 0.015) {
          prev.dur = Math.max(0.06, n.time - prev.time - 0.015);
        }
      }
      let m = n.midi;
      while (m < 60) m += 12;
      while (m > 86) m -= 12;
      const syl = SING_SYLLABLES[sylPtr % SING_SYLLABLES.length];
      sylPtr += 1;
      vocalNotes.push({ time: n.time, dur: n.dur, midi: m, v: syl.v, txt: syl.txt, consHz: syl.cons });
    }

    // Build per-bar chords & bassline from ALL tracks!
    const allNotes = allTimedTracks.flat();
    const maxEnd = allNotes.reduce((mx, n) => Math.max(mx, n.time + n.dur), 10);
    const barDur = (60 / mainBpm) * 4;
    const totalBars = Math.max(4, Math.ceil(maxEnd / barDur));
    const chordBars = [];
    for (let b = 0; b < totalBars; b++) {
      const t0 = b * barDur, t1 = (b + 1) * barDur;
      const pcHist = new Array(12).fill(0);
      let lowestMidi = 999;
      for (const n of allNotes) {
        if (n.time >= t1) continue;
        if (n.time + n.dur <= t0) continue;
        const w = Math.min(t1, n.time + n.dur) - Math.max(t0, n.time);
        pcHist[n.midi % 12] += w;
        if (n.midi < lowestMidi) lowestMidi = n.midi;
      }
      const ranked = pcHist.map((w, pc) => ({ pc, w })).filter((x) => x.w > 0).sort((a, b) => b.w - a.w);
      const topPCs = ranked.slice(0, 3).map((x) => x.pc);
      const rootPc = lowestMidi < 999 ? (lowestMidi % 12) : (topPCs[0] ?? 0);
      const chord = topPCs.length >= 3
        ? topPCs.map((pc) => 60 + pc)
        : [60 + rootPc, 60 + ((rootPc + 4) % 12), 60 + ((rootPc + 7) % 12)];
      let bass = lowestMidi < 999 ? lowestMidi : (48 + rootPc);
      while (bass < 36) bass += 12;
      while (bass > 55) bass -= 12;
      chordBars.push({ time: t0, dur: barDur, chord, bass });
    }

    const isInst = isLikelyInstrumentalTitle(title, artist);
    return {
      title,
      artist,
      is_instrumental: isInst,
      lead_instrument: /piano|钢琴/i.test(title) ? "piano" : (/box|orgel|八音盒/i.test(title) ? "musicbox" : "piano"),
      bpm: mainBpm,
      duration: Math.min(360, maxEnd + 1.5),
      bar_count: totalBars,
      vocal_notes: vocalNotes,
      chord_bars: chordBars,
      source_kind: "midi",
    };
  }

  /* =========================================================================
     4. 4-Stem Pure-Miku Audio Transcriber (Key-Snapped Melody + Chroma Chords — ZERO Original Audio!)
     ========================================================================= */
  const MAJOR_INTERVALS = [0, 2, 4, 5, 7, 9, 11];
  const MINOR_INTERVALS = [0, 2, 3, 5, 7, 8, 10];
  const NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];

  function _computeChromaForSlice(sig, sr, start, count) {
    const chroma = new Float32Array(12);
    const step = Math.max(1, Math.floor(count / 1024));
    const nUsed = Math.floor(count / step);
    if (nUsed < 32) return chroma;
    const effSr = sr / step;
    // Goertzel energy across 2 octaves (C3=130.8Hz .. B4=493.9Hz) for clean harmonic chroma
    for (let pc = 0; pc < 12; pc++) {
      let tot = 0;
      for (let oct = 3; oct <= 4; oct++) {
        const hz = midiToHz(12 * (oct + 1) + pc);
        const w = (2 * Math.PI * hz) / effSr;
        const coeff = 2 * Math.cos(w);
        let s0 = 0, s1 = 0, s2 = 0;
        for (let i = 0; i < nUsed; i++) {
          s0 = sig[start + i * step] + coeff * s1 - s2;
          s2 = s1; s1 = s0;
        }
        tot += Math.max(0, s1 * s1 + s2 * s2 - coeff * s1 * s2);
      }
      chroma[pc] = Math.sqrt(tot) / nUsed;
    }
    return chroma;
  }

  function transcribeAudioToPureScore(audioBuffer, bpm, title = "", artist = "") {
    const sr = audioBuffer.sampleRate;
    const len = audioBuffer.length;
    const nCh = audioBuffer.numberOfChannels;
    const dec = Math.max(1, Math.round(sr / 11025));
    const dsr = sr / dec;
    const dLen = Math.floor(len / dec);
    if (dLen < 512) return { title, artist, bpm: bpm || 120, duration: audioBuffer.duration, vocal_notes: [], chord_bars: [], source_kind: "audio_pure" };

    // 1. Mix mono for harmonic chroma + vocal-band filtered copy for YIN melody tracking
    const rawMono = new Float32Array(dLen);
    if (nCh >= 2) {
      const c0 = audioBuffer.getChannelData(0), c1 = audioBuffer.getChannelData(1);
      for (let i = 0; i < dLen; i++) rawMono[i] = (c0[i * dec] + c1[i * dec]) * 0.5;
    } else {
      const c0 = audioBuffer.getChannelData(0);
      for (let i = 0; i < dLen; i++) rawMono[i] = c0[i * dec];
    }

    // 2. Global 12-bin Chroma -> Detect Musical Key & Scale (Major / Minor)
    const globalChroma = new Float32Array(12);
    const segSamples = Math.min(dLen, Math.round(dsr * 2.0));
    const numSegs = Math.min(14, Math.max(1, Math.floor(dLen / segSamples)));
    for (let s = 0; s < numSegs; s++) {
      const ch = _computeChromaForSlice(rawMono, dsr, s * segSamples, segSamples);
      for (let pc = 0; pc < 12; pc++) globalChroma[pc] += ch[pc];
    }
    let bestRoot = 0, bestMode = "major", bestKeyScore = -1;
    for (let r = 0; r < 12; r++) {
      for (const [mName, ivs] of [["major", MAJOR_INTERVALS], ["minor", MINOR_INTERVALS]]) {
        let sc = 0;
        for (const iv of ivs) sc += globalChroma[(r + iv) % 12] * (iv === 0 || iv === 7 ? 1.35 : 1.0);
        if (sc > bestKeyScore) { bestKeyScore = sc; bestRoot = r; bestMode = mName; }
      }
    }
    const scaleSet = new Set((bestMode === "major" ? MAJOR_INTERVALS : MINOR_INTERVALS).map((iv) => (bestRoot + iv) % 12));
    const snapToScale = (midi) => {
      if (scaleSet.has(midi % 12)) return midi;
      if (scaleSet.has((midi + 1) % 12)) return midi + 1;
      if (scaleSet.has((midi - 1 + 12) % 12)) return midi - 1;
      return midi;
    };

    // 3. Per-Bar Chroma Chord Recognition (24 triads biased to detected key!)
    const safeBpm = Math.max(70, Math.min(188, bpm || 120));
    const barDur = (60 / safeBpm) * 4;
    const totalBars = Math.max(2, Math.ceil(audioBuffer.duration / barDur));
    const chordBars = [];
    for (let b = 0; b < totalBars; b++) {
      const s0 = Math.min(dLen - 64, Math.floor(b * barDur * dsr));
      const cnt = Math.max(64, Math.min(dLen - s0, Math.floor(barDur * dsr)));
      const bc = _computeChromaForSlice(rawMono, dsr, s0, cnt);
      let bRoot = bestRoot, bMinor = (bestMode === "minor"), bBest = -1;
      for (let r = 0; r < 12; r++) {
        for (const isMin of [false, true]) {
          const tri = [r, (r + (isMin ? 3 : 4)) % 12, (r + 7) % 12];
          const inKey = tri.every((p) => scaleSet.has(p)) ? 1.28 : 0.86;
          const sc = (bc[tri[0]] * 1.35 + bc[tri[1]] + bc[tri[2]] * 1.1) * inKey;
          if (sc > bBest) { bBest = sc; bRoot = r; bMinor = isMin; }
        }
      }
      const chord = [60 + bRoot, 60 + ((bRoot + (bMinor ? 3 : 4)) % 12), 60 + ((bRoot + 7) % 12)];
      let bass = 48 + bRoot;
      if (bass > 53) bass -= 12;
      chordBars.push({ time: b * barDur, dur: barDur, chord, bass });
    }

    // 4. Center-Focused Vocal Band + YIN + In-Key Goertzel Harmonic Fallback (works even under loud guitars/drums!)
    const sig = new Float32Array(dLen);
    const aHp = Math.exp(-2 * Math.PI * 200 / dsr);
    const aLp = Math.exp(-2 * Math.PI * 1950 / dsr);
    let prevX = 0, hpY = 0, lpY = 0, rmsSum = 0;
    for (let i = 0; i < dLen; i++) {
      const x = rawMono[i];
      hpY = aHp * (hpY + x - prevX); prevX = x;
      lpY = aLp * lpY + (1 - aLp) * hpY;
      sig[i] = lpY; rmsSum += lpY * lpY;
    }
    const globalRms = Math.sqrt(rmsSum / dLen);
    const stepSec = Math.max(0.11, Math.min(0.24, (60 / safeBpm) / 2));
    const hop = Math.max(256, Math.round(dsr * stepSec));
    const win = 256;
    const minTau = Math.max(8, Math.floor(dsr / 980));
    const maxTau = Math.min(win - 2, Math.ceil(dsr / 175));
    const diff = new Float32Array(maxTau + 1);
    const frames = [];

    // Pre-build in-key candidate vocal MIDI notes (C4..G5) for robust Goertzel fallback on guitar/drum-heavy mixes
    const inKeyMidis = [];
    for (let m = 60; m <= 79; m++) {
      if (scaleSet.has(m % 12)) inKeyMidis.push(m);
    }
    const goertzelCoeffs = inKeyMidis.map((m) => ({
      midi: m,
      c1: 2 * Math.cos((2 * Math.PI * midiToHz(m)) / dsr),
      c2: 2 * Math.cos((2 * Math.PI * midiToHz(m) * 2) / dsr),
    }));

    for (let pos = 0; pos + win + maxTau < dLen; pos += hop) {
      let e = 0, zcr = 0;
      for (let j = 0; j < win; j++) {
        const v = sig[pos + j];
        e += v * v;
        if (j > 0 && ((v >= 0) !== (sig[pos + j - 1] >= 0))) zcr += 1;
      }
      const frameRms = Math.sqrt(e / win);
      if (frameRms < globalRms * 0.26) {
        frames.push({ t: pos / dsr, midi: 0, bright: 0 });
        continue;
      }
      diff[0] = 0;
      let runSum = 0, bestTau = 0, bestVal = 1.0;
      for (let tau = 1; tau <= maxTau; tau++) {
        let sum = 0;
        for (let j = 0; j < win; j++) {
          const d = sig[pos + j] - sig[pos + j + tau];
          sum += d * d;
        }
        runSum += sum;
        const cmnd = runSum > 1e-9 ? (sum * tau) / runSum : 1.0;
        diff[tau] = cmnd;
        if (tau >= minTau) {
          if (cmnd < 0.34 && cmnd < bestVal) {
            bestVal = cmnd; bestTau = tau;
            if (tau > minTau && diff[tau] > diff[tau - 1]) { bestTau = tau - 1; break; }
          } else if (!bestTau && cmnd < bestVal) {
            bestVal = cmnd; bestTau = tau;
          }
        }
      }
      if (bestTau >= minTau && bestVal < 0.56) {
        let rTau = bestTau;
        if (bestTau > minTau && bestTau < maxTau) {
          const s0 = diff[bestTau - 1], s1 = diff[bestTau], s2 = diff[bestTau + 1];
          const den = 2 * (2 * s1 - s2 - s0);
          if (Math.abs(den) > 1e-6) rTau += (s2 - s0) / den;
        }
        let midi = Math.round(69 + 12 * Math.log2((dsr / Math.max(minTau, rTau)) / 440));
        while (midi < 60) midi += 12;
        while (midi > 84) midi -= 12;
        frames.push({ t: pos / dsr, midi: snapToScale(midi), bright: zcr / win });
      } else {
        // Harmonic-sum Goertzel fallback on active vocal-band frames (resilient to acoustic guitar & snare!)
        let bestM = 0, bestPow = 0;
        for (const gc of goertzelCoeffs) {
          let s1 = 0, s2 = 0, t1 = 0, t2 = 0;
          for (let j = 0; j < win; j++) {
            const x = sig[pos + j];
            const n1 = x + gc.c1 * s1 - s2; s2 = s1; s1 = n1;
            const n2 = x + gc.c2 * t1 - t2; t2 = t1; t1 = n2;
          }
          const p1 = Math.max(0, s1 * s1 + s2 * s2 - gc.c1 * s1 * s2);
          const p2 = Math.max(0, t1 * t1 + t2 * t2 - gc.c2 * t1 * t2);
          const tot = p1 + p2 * 0.65;
          if (tot > bestPow) { bestPow = tot; bestM = gc.midi; }
        }
        frames.push({ t: pos / dsr, midi: bestM, bright: zcr / win });
      }
    }

    // 5-frame median filter for silky in-tune vocal contour
    const smooth = frames.map((f, i) => {
      if (!f.midi) return 0;
      const winVals = [];
      for (let k = Math.max(0, i - 2); k <= Math.min(frames.length - 1, i + 2); k++) {
        if (frames[k].midi) winVals.push(frames[k].midi);
      }
      winVals.sort((a, b) => a - b);
      return winVals[Math.floor(winVals.length / 2)] || f.midi;
    });

    const vocalNotes = [];
    const VOWELS = ["u", "o", "a", "e", "i"];
    let sylIdx = 0, cur = null;
    for (let i = 0; i < frames.length; i++) {
      const m = smooth[i], t = frames[i].t;
      if (!m) { if (cur) { vocalNotes.push(cur); cur = null; } continue; }
      if (cur && cur.midi === m && (t - cur.time) < 1.25) {
        cur.dur = Math.min(1.4, (t - cur.time) + stepSec * 0.92);
      } else {
        if (cur) vocalNotes.push(cur);
        const vIdx = Math.max(0, Math.min(4, Math.floor((frames[i].bright || 0.12) * 14)));
        const syl = SING_SYLLABLES[sylIdx % SING_SYLLABLES.length];
        sylIdx += 1;
        cur = { time: t, dur: stepSec * 0.92, midi: m, v: VOWELS[vIdx] || syl.v, txt: syl.txt, consHz: syl.cons };
      }
    }
    if (cur) vocalNotes.push(cur);

    const isInst = isLikelyInstrumentalTitle(title, artist);
    return {
      title,
      artist,
      is_instrumental: isInst,
      lead_instrument: /piano|钢琴/i.test(title) ? "piano" : "piano",
      bpm: safeBpm,
      key: `${NOTE_NAMES[bestRoot]} ${bestMode === "major" ? "Major" : "Minor"}`,
      duration: audioBuffer.duration,
      bar_count: totalBars,
      vocal_notes: vocalNotes,
      chord_bars: chordBars,
      source_kind: "audio_pure",
    };
  }

  /* =========================================================================
     5. Build Beat-Locked 4-Lane Rhythm Game Chart from Any Unified Score
     ========================================================================= */
  function buildChartFromScore(score, diffKey = "normal") {
    const vNotes = (score && score.vocal_notes) || [];
    const bpm = Math.max(58, Math.min(204, Number(score && score.bpm) || 126));
    const beatSec = 60 / bpm;
    const sixteenth = beatSec / 4;
    const speed = diffKey === "easy" ? 290 : (diffKey === "hard" ? 425 : 355);
    const minGap = diffKey === "easy" ? Math.max(0.26, beatSec * 0.48) : (diffKey === "hard" ? Math.max(0.105, sixteenth * 0.92) : Math.max(0.165, sixteenth * 1.75));
    const laneMinGap = diffKey === "easy" ? 0.34 : (diffKey === "hard" ? 0.14 : 0.22);

    // Estimate natural phase offset from vocal note starts against beat grid
    let phaseOffset = 0;
    if (vNotes.length >= 6) {
      let bestPhi = 0, bestSc = -1;
      for (let p = 0; p < 24; p++) {
        const phi = (p / 24) * beatSec;
        let sc = 0;
        for (let i = 0; i < Math.min(80, vNotes.length); i++) {
          const pos = (vNotes[i].time - phi) / (beatSec / 2);
          const dist = Math.abs(pos - Math.round(pos));
          if (dist < 0.16) sc += (1 - dist / 0.16) * (Math.round(pos) % 2 === 0 ? 1.5 : 1.0);
        }
        if (sc > bestSc) { bestSc = sc; bestPhi = phi; }
      }
      phaseOffset = bestPhi;
    }

    // Score each vocal note by beat-grid hierarchy so strong beats are NEVER dropped for weak grace notes!
    const candidates = [];
    for (let i = 0; i < vNotes.length; i++) {
      const vn = vNotes[i];
      let t = Number(vn.time || 0);
      if (t < 0.05) continue;
      // Softly tighten tiny MIDI humanization jitter (<= 18ms) onto the 1/16 beat grid
      const qIdx = Math.round((t - phaseOffset) / sixteenth);
      const qTime = phaseOffset + qIdx * sixteenth;
      if (Math.abs(qTime - t) <= 0.018) t = qTime;

      const mod16 = ((qIdx % 16) + 16) % 16;
      const isDownbeat = mod16 === 0 || mod16 === 8;
      const isBeat = mod16 % 4 === 0;
      const isEighth = mod16 % 2 === 0;
      const isPhraseStart = i === 0 || (vn.time - (vNotes[i - 1].time + (vNotes[i - 1].dur || 0.15))) > 0.25;
      const strength = (isDownbeat ? 3.2 : (isBeat ? 2.4 : (isEighth ? 1.5 : 0.75)))
        + (isPhraseStart ? 0.9 : 0)
        + Math.min(0.6, (vn.dur || 0.15) * 0.5);
      candidates.push({ time: t, midi: vn.midi || 72, strength, isDownbeat, isBeat, isPhraseStart });
    }

    // Beat-priority selection: if a stronger on-beat note arrives within minGap of a weaker note, replace the weaker one!
    const kept = [];
    for (const c of candidates) {
      if (!kept.length) {
        kept.push(c);
        continue;
      }
      const prev = kept[kept.length - 1];
      if (c.time - prev.time < minGap) {
        if (c.strength > prev.strength + 0.15) {
          kept[kept.length - 1] = c;
        }
        continue;
      }
      kept.push(c);
    }

    const out = [];
    const laneLastT = [-9, -9, -9, -9];
    let prevLane = 1, prevMidi = 72;
    for (let i = 0; i < kept.length; i++) {
      const c = kept[i];
      let lane = prevLane;
      if (c.midi > prevMidi + 2) lane = Math.min(3, prevLane + 1);
      else if (c.midi < prevMidi - 2) lane = Math.max(0, prevLane - 1);
      else if (c.midi !== prevMidi) lane = (prevLane + (c.midi > prevMidi ? 1 : 3)) % 4;
      else lane = (prevLane + (i % 2 === 0 ? 1 : 2)) % 4;

      if (c.time - laneLastT[lane] < laneMinGap) {
        for (let tries = 1; tries <= 4; tries++) {
          const alt = (lane + tries) % 4;
          if (c.time - laneLastT[alt] >= laneMinGap) { lane = alt; break; }
        }
      }

      out.push({ lane, time: c.time, judged: false });
      laneLastT[lane] = c.time;

      // Musical 2-note chord accent strictly on strong bar downbeats / phrase climaxes
      if (diffKey !== "easy" && c.isDownbeat && c.isPhraseStart) {
        const pair = (lane + 2) % 4;
        if (c.time - laneLastT[pair] >= laneMinGap) {
          out.push({ lane: pair, time: c.time, judged: false });
          laneLastT[pair] = c.time;
        }
      }
      prevLane = lane;
      prevMidi = c.midi;
    }
    return { notes: out, bpm, speed, phaseOffset };
  }

  window.GCVocaloid = {
    VOICES,
    PRODUCERS,
    SING_SYLLABLES,
    schedVocalNote,
    schedLeadInstrumentNote,
    schedProducerBackingStep,
    isLikelyInstrumentalTitle,
    parseMidiToScore,
    transcribeAudioToPureScore,
    buildChartFromScore,
  };
})();
