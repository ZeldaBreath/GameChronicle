/* ============================================================================
   GameChronicle · Pure Instrumental Synthesizer & Full-Song MIDI Engine
   - 5 Expressive Lead Instruments (Piano / Guitar / Violin / Music Box / Anime Synth)
   - 6 Multi-Instrument Backing Arrangement Styles (Pop / Rock / Electro / Piano Rock / Future / Ballad)
   - Pure-JS Standard MIDI File (SMF Format 0 & 1) Full-Song Parser
   - Chroma Key + Scale-Snapped YIN Melody Audio Transcriber (Instrumental)
   ============================================================================ */
(() => {
  const midiToHz = (m) => 440 * Math.pow(2, (m - 69) / 12);
  const _safeFreq = (ac, f) => Math.max(20, Math.min(Number(f) || 440, ((ac && ac.sampleRate) || 48000) * 0.48));
  const _autoDisconnect = (src, ...nodes) => {
    if (!src) return;
    src.onended = () => {
      for (const n of nodes) {
        if (n && typeof n.disconnect === "function") {
          try { n.disconnect(); } catch { }
        }
      }
      try { src.disconnect(); } catch { }
    };
  };

  // 6 Multi-Instrument Backing Arrangement Presets (keys kept for saved-preference compatibility)
  const PRODUCERS = {
    mitchie_m: {
      name: "🎹 流行钢琴电音",
      short: "流行钢琴",
      backing: "pop", desc: "明亮饱满流行钢琴和弦 + 轻快跳跃鼓组与贝斯",
    },
    ryo: {
      name: "🎸 疾走摇滚乐队",
      short: "疾走摇滚",
      backing: "rock", desc: "高能量摇滚钢琴 + 爆发力强贝斯与摇滚鼓组",
    },
    deco27: {
      name: "⚡ 流行电音节拍",
      short: "流行电音",
      backing: "electro", desc: "爽脆电音和弦 + 4/4 电音贝斯与节拍鼓组",
    },
    wowaka: {
      name: "🔥 疾走钢琴摇滚",
      short: "钢琴摇滚",
      backing: "piano_rock", desc: "高速密集高音区钢琴切分 + 疾走双踩鼓组",
    },
    kz: {
      name: "💎 透明 Future-Pop",
      short: "Future-Pop",
      backing: "future", desc: "梦幻星光铺底和弦 + 通透电子琶音与清脆节奏",
    },
    "40mp": {
      name: "☁ 温暖治愈抒情",
      short: "温暖抒情",
      backing: "ballad", desc: "柔和电钢铺底 + 温暖木吉他分解与轻柔鼓点",
    },
  };

  /* =========================================================================
     1B. Expressive Pure Instrumental Lead Synthesizer (Piano / Guitar / Violin / Musicbox / Synth)
     Used automatically for pure instrumental pieces & instrumental intro/interlude bars (ZERO vocals!)
     ========================================================================= */
  function schedLeadInstrumentNote(ac, dest, at, midi, dur, instKind = "piano") {
    if (!ac || !dest || !midi || dur <= 0.02) return;
    at = Math.max(ac.currentTime, Number(at) || 0);
    const freq = _safeFreq(ac, midiToHz(midi));
    const kind = String(instKind || "piano").toLowerCase();

    if (kind === "violin") {
      // Expressive bowed string with delayed vibrato & warm lowpass
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      o1.type = "sawtooth"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 1.0035), at);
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
      _autoDisconnect(o1, o2, lfo, lg, flt, g);
      o1.start(at); o2.start(at); lfo.start(at);
      o1.stop(at + dur + 0.1); o2.stop(at + dur + 0.1); lfo.stop(at + dur + 0.1);
    } else if (kind === "guitar") {
      // Crisp plucked acoustic/clean guitar (strong transient + rapid brightness decay)
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      o1.type = "triangle"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 2), at);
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
      _autoDisconnect(o1, o2, g2, flt, g);
      o1.start(at); o2.start(at);
      o1.stop(at + ring + 0.03); o2.stop(at + ring + 0.03);
    } else if (kind === "musicbox") {
      // Crystalline anime music box (sine fundamental + bell overtone)
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      o1.type = "sine"; o2.type = "sine";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 2.998), at);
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
      _autoDisconnect(o1, o2, g1, g2);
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
      _autoDisconnect(o1, flt, g);
      o1.start(at); o1.stop(at + dur + 0.06);
    } else {
      // Concert Grand Piano (rich layered fundamental + 2nd/3rd harmonics + realistic hammer decay)
      const o1 = ac.createOscillator(), o2 = ac.createOscillator(), o3 = ac.createOscillator();
      o1.type = "triangle"; o2.type = "sine"; o3.type = "sine";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 2), at);
      o3.frequency.setValueAtTime(_safeFreq(ac, freq * 3), at);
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
      _autoDisconnect(o1, o2, o3, g2, g3, flt, g);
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
    at = Math.max(ac.currentTime, Number(at) || 0);
    dur = Math.max(0.03, Number(dur) || 0.2);
    const osc = ac.createOscillator();
    const osc2 = ac.createOscillator();
    const flt = ac.createBiquadFilter();
    const g = ac.createGain();
    const f = _safeFreq(ac, midiToHz(midi));
    osc.type = "triangle";
    osc2.type = "sine";
    osc.frequency.setValueAtTime(f, at);
    osc2.frequency.setValueAtTime(_safeFreq(ac, f * 2), at);
    flt.type = "lowpass";
    flt.frequency.setValueAtTime(bright, at);
    flt.frequency.exponentialRampToValueAtTime(Math.max(480, bright * 0.32), at + dur);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(Math.max(0.0002, gainPeak), at + 0.008);
    g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
    const g2 = ac.createGain(); g2.gain.value = 0.25;
    osc.connect(flt); osc2.connect(g2); g2.connect(flt);
    flt.connect(g); g.connect(dest);
    _autoDisconnect(osc, osc2, g2, flt, g);
    osc.start(at); osc2.start(at);
    osc.stop(at + dur + 0.03); osc2.stop(at + dur + 0.03);
  }

  function _schedPadChord(ac, dest, at, chord, dur, gainPeak = 0.055) {
    at = Math.max(ac.currentTime, Number(at) || 0);
    dur = Math.max(0.05, Number(dur) || 0.4);
    for (const m of chord.slice(0, 3)) {
      const o1 = ac.createOscillator();
      const o2 = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      const f = _safeFreq(ac, midiToHz(m));
      o1.type = "sawtooth"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(f * 0.996, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, f * 1.004), at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(1500, at);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(Math.max(0.0002, gainPeak), at + Math.min(0.18, dur * 0.3));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      o1.connect(flt); o2.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, o2, flt, g);
      o1.start(at); o2.start(at);
      o1.stop(at + dur + 0.04); o2.stop(at + dur + 0.04);
    }
  }

  function _schedBass(ac, dest, at, midi, dur, punchy = true, gainPeak = 0.17) {
    at = Math.max(ac.currentTime, Number(at) || 0);
    dur = Math.max(0.03, Number(dur) || 0.2);
    const osc = ac.createOscillator();
    const flt = ac.createBiquadFilter();
    const g = ac.createGain();
    osc.type = punchy ? "sawtooth" : "triangle";
    osc.frequency.setValueAtTime(_safeFreq(ac, midiToHz(midi)), at);
    flt.type = "lowpass";
    flt.frequency.setValueAtTime(punchy ? 460 : 300, at);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(Math.max(0.0002, gainPeak), at + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
    osc.connect(flt); flt.connect(g); g.connect(dest);
    _autoDisconnect(osc, flt, g);
    osc.start(at); osc.stop(at + dur + 0.03);
  }

  function _schedKick(ac, dest, at, gainPeak = 0.30) {
    at = Math.max(ac.currentTime, Number(at) || 0);
    const osc = ac.createOscillator();
    const g = ac.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(145, at);
    osc.frequency.exponentialRampToValueAtTime(42, at + 0.11);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(Math.max(0.0002, gainPeak), at + 0.004);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.15);
    osc.connect(g); g.connect(dest);
    _autoDisconnect(osc, g);
    osc.start(at); osc.stop(at + 0.17);
  }

  function _schedSnare(ac, dest, noiseBuf, at, gainPeak = 0.14) {
    if (!noiseBuf) return;
    at = Math.max(ac.currentTime, Number(at) || 0);
    const src = ac.createBufferSource();
    src.buffer = noiseBuf;
    const bp = ac.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.setValueAtTime(1850, at);
    const g = ac.createGain();
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(Math.max(0.0002, gainPeak), at + 0.003);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.11);
    src.connect(bp); bp.connect(g); g.connect(dest);
    _autoDisconnect(src, bp, g);
    src.start(at); src.stop(at + 0.13);
  }

  function _schedHat(ac, dest, noiseBuf, at, open = false, gainPeak = 0.055) {
    if (!noiseBuf) return;
    at = Math.max(ac.currentTime, Number(at) || 0);
    const src = ac.createBufferSource();
    src.buffer = noiseBuf;
    const hp = ac.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.setValueAtTime(7200, at);
    const g = ac.createGain();
    const d = open ? 0.11 : 0.038;
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(Math.max(0.0002, gainPeak), at + 0.002);
    g.gain.exponentialRampToValueAtTime(0.0001, at + d);
    src.connect(hp); hp.connect(g); g.connect(dest);
    _autoDisconnect(src, hp, g);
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
     2B. Full Polyphonic General MIDI Synthesizer (Multi-Track + Channel 9 Drums)
     ========================================================================= */
  function _gmProgramToKind(prog) {
    if (prog < 0) return "drum";
    if (prog <= 7) return "piano";
    if (prog <= 15) return "bell";
    if (prog <= 23) return "organ";
    if (prog <= 31) return "guitar";
    if (prog <= 39) return "bass";
    if (prog <= 55) return "strings";
    if (prog <= 79) return "brass";
    if (prog <= 111) return "synth";
    return "bell";
  }

  function _schedGmDrum(ac, dest, noiseBuf, at, note, vel, scale = 1.0) {
    at = Math.max(ac.currentTime, Number(at) || 0);
    const v = Math.max(0.08, Math.min(1.0, vel || 0.7)) * Math.max(0.05, scale);
    if (note === 35 || note === 36) {
      // Acoustic / Electric Bass Drum
      _schedKick(ac, dest, at, 0.34 * v);
      return;
    }
    if (note === 38 || note === 40) {
      // Acoustic / Electric Snare (body tone + noise)
      _schedSnare(ac, dest, noiseBuf, at, 0.19 * v);
      const o = ac.createOscillator();
      const g = ac.createGain();
      o.type = "triangle";
      o.frequency.setValueAtTime(195, at);
      o.frequency.exponentialRampToValueAtTime(115, at + 0.06);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(Math.max(0.0002, 0.11 * v), at + 0.003);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.08);
      o.connect(g); g.connect(dest);
      _autoDisconnect(o, g);
      o.start(at); o.stop(at + 0.09);
      return;
    }
    if (note === 37 || note === 39) {
      // Side Stick / Hand Clap
      _schedSnare(ac, dest, noiseBuf, at, 0.13 * v);
      return;
    }
    if (note === 42 || note === 44) {
      // Closed / Pedal Hi-Hat
      _schedHat(ac, dest, noiseBuf, at, false, 0.085 * v);
      return;
    }
    if (note === 46) {
      // Open Hi-Hat
      _schedHat(ac, dest, noiseBuf, at, true, 0.095 * v);
      return;
    }
    if (note === 49 || note === 51 || note === 52 || note === 55 || note === 57 || note === 59) {
      // Crash / Ride Cymbal
      if (!noiseBuf) return;
      const src = ac.createBufferSource();
      src.buffer = noiseBuf;
      src.loop = true;
      const hp = ac.createBiquadFilter();
      hp.type = "highpass";
      hp.frequency.setValueAtTime(note === 51 || note === 59 ? 6200 : 4800, at);
      const g = ac.createGain();
      const dur = (note === 51 || note === 59) ? 0.20 : 0.42;
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(Math.max(0.0002, 0.095 * v), at + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      src.connect(hp); hp.connect(g); g.connect(dest);
      _autoDisconnect(src, hp, g);
      src.start(at); src.stop(at + dur + 0.03);
      return;
    }
    if (note === 41 || note === 43 || note === 45 || note === 47 || note === 48 || note === 50) {
      // Low -> High Toms
      const tomHz = { 41: 82, 43: 98, 45: 118, 47: 142, 48: 168, 50: 198 }[note] || 130;
      const o = ac.createOscillator();
      const g = ac.createGain();
      o.type = "sine";
      o.frequency.setValueAtTime(tomHz * 1.25, at);
      o.frequency.exponentialRampToValueAtTime(tomHz * 0.72, at + 0.14);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(Math.max(0.0002, 0.22 * v), at + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.18);
      o.connect(g); g.connect(dest);
      _autoDisconnect(o, g);
      o.start(at); o.stop(at + 0.20);
      return;
    }
    // Aux percussion (tambourine / shaker / cowbell / bongo)
    _schedHat(ac, dest, noiseBuf, at, false, 0.06 * v);
  }

  function schedMidiEvent(ac, dest, noiseBuf, at, ev, opts = {}) {
    if (!ac || !dest || !ev) return;
    at = Math.max(ac.currentTime, Number(at) || 0);
    const scale = Math.max(0.05, Number(opts.gainScale || 0.72));
    const kindRaw = ev.k || _gmProgramToKind(ev.p ?? 0);
    if (kindRaw === "drum" || ev.p === -1) {
      _schedGmDrum(ac, dest, noiseBuf, at, ev.m, ev.v ?? 0.75, scale * 1.15);
      return;
    }
    const midi = Number(ev.m || 0);
    if (midi < 21 || midi > 112) return;
    const dur = Math.max(0.045, Math.min(4.2, Number(ev.d || 0.25)));
    const vel = Math.max(0.08, Math.min(1.0, Number(ev.v || 0.7)));
    const override = opts.overrideInst && opts.overrideInst !== "auto" ? opts.overrideInst : "";
    const kind = (override && kindRaw !== "bass") ? override : kindRaw;
    const freq = _safeFreq(ac, midiToHz(midi));

    if (kind === "bass") {
      const peak = Math.max(0.0002, 0.16 * vel * scale);
      const o1 = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      o1.type = (ev.p >= 38) ? "sawtooth" : "triangle";
      o1.frequency.setValueAtTime(freq, at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(Math.min(720, Math.max(240, freq * 3.4)), at);
      flt.frequency.exponentialRampToValueAtTime(Math.max(180, freq * 1.6), at + dur);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + 0.008);
      g.gain.setValueAtTime(peak * 0.82, at + Math.max(0.015, dur * 0.72));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.04);
      o1.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, flt, g);
      o1.start(at); o1.stop(at + dur + 0.06);
      return;
    }

    if (kind === "strings" || kind === "violin") {
      const peak = Math.max(0.0002, 0.085 * vel * scale);
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      o1.type = "sawtooth"; o2.type = "triangle";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 1.003), at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(Math.min(2800, Math.max(900, freq * 3.2)), at);
      const atk = Math.min(0.055, dur * 0.28);
      const rel = Math.min(0.14, Math.max(0.05, dur * 0.25));
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + atk);
      g.gain.setValueAtTime(peak * 0.85, at + Math.max(atk + 0.01, dur));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + rel);
      o1.connect(flt); o2.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, o2, flt, g);
      o1.start(at); o2.start(at);
      o1.stop(at + dur + rel + 0.03); o2.stop(at + dur + rel + 0.03);
      return;
    }

    if (kind === "brass") {
      const peak = Math.max(0.0002, 0.11 * vel * scale);
      const o1 = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      o1.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      flt.type = "lowpass";
      const fHi = Math.min(3600, Math.max(1100, freq * 4.2));
      flt.frequency.setValueAtTime(Math.max(420, fHi * 0.35), at);
      flt.frequency.linearRampToValueAtTime(fHi, at + Math.min(0.045, dur * 0.25));
      flt.frequency.exponentialRampToValueAtTime(Math.max(550, fHi * 0.55), at + dur);
      const atk = Math.min(0.028, dur * 0.2);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + atk);
      g.gain.setValueAtTime(peak * 0.84, at + Math.max(atk + 0.01, dur * 0.85));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.07);
      o1.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, flt, g);
      o1.start(at); o1.stop(at + dur + 0.09);
      return;
    }

    if (kind === "organ") {
      const peak = Math.max(0.0002, 0.095 * vel * scale);
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      const g2 = ac.createGain(), flt = ac.createBiquadFilter(), g = ac.createGain();
      o1.type = "triangle"; o2.type = "sine";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 2), at);
      g2.gain.value = 0.38;
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(2600, at);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + 0.012);
      g.gain.setValueAtTime(peak * 0.9, at + Math.max(0.02, dur));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.06);
      o1.connect(flt); o2.connect(g2); g2.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, o2, g2, flt, g);
      o1.start(at); o2.start(at);
      o1.stop(at + dur + 0.08); o2.stop(at + dur + 0.08);
      return;
    }

    if (kind === "guitar") {
      const peak = Math.max(0.0002, 0.13 * vel * scale);
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      const g2 = ac.createGain(), flt = ac.createBiquadFilter(), g = ac.createGain();
      o1.type = "triangle"; o2.type = "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(freq, at);
      g2.gain.value = 0.24;
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(Math.min(4200, freq * 5.2), at);
      flt.frequency.exponentialRampToValueAtTime(Math.max(460, freq * 1.5), at + Math.min(0.45, dur + 0.15));
      const ring = Math.max(dur, 0.20) + 0.10;
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + 0.005);
      g.gain.exponentialRampToValueAtTime(Math.max(0.0002, peak * 0.22), at + Math.min(ring * 0.6, dur + 0.05));
      g.gain.exponentialRampToValueAtTime(0.0001, at + ring);
      o1.connect(flt); o2.connect(g2); g2.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, o2, g2, flt, g);
      o1.start(at); o2.start(at);
      o1.stop(at + ring + 0.03); o2.stop(at + ring + 0.03);
      return;
    }

    if (kind === "bell" || kind === "musicbox") {
      const peak = Math.max(0.0002, 0.11 * vel * scale);
      const o1 = ac.createOscillator(), o2 = ac.createOscillator();
      const g2 = ac.createGain(), g = ac.createGain();
      o1.type = "sine"; o2.type = "sine";
      o1.frequency.setValueAtTime(freq, at);
      o2.frequency.setValueAtTime(_safeFreq(ac, freq * 3.0), at);
      g2.gain.value = 0.22;
      const ring = Math.max(dur, 0.34) + 0.18;
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, at + ring);
      o1.connect(g); o2.connect(g2); g2.connect(g); g.connect(dest);
      _autoDisconnect(o1, o2, g2, g);
      o1.start(at); o2.start(at);
      o1.stop(at + ring + 0.03); o2.stop(at + ring + 0.03);
      return;
    }

    if (kind === "synth") {
      const peak = Math.max(0.0002, 0.105 * vel * scale);
      const o1 = ac.createOscillator();
      const flt = ac.createBiquadFilter();
      const g = ac.createGain();
      o1.type = (ev.p === 80) ? "square" : "sawtooth";
      o1.frequency.setValueAtTime(freq, at);
      flt.type = "lowpass";
      flt.frequency.setValueAtTime(Math.min(3800, freq * 4.5), at);
      flt.frequency.exponentialRampToValueAtTime(Math.max(650, freq * 1.8), at + dur);
      g.gain.setValueAtTime(0.0001, at);
      g.gain.linearRampToValueAtTime(peak, at + 0.008);
      g.gain.setValueAtTime(peak * 0.82, at + Math.max(0.015, dur * 0.82));
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur + 0.06);
      o1.connect(flt); flt.connect(g); g.connect(dest);
      _autoDisconnect(o1, flt, g);
      o1.start(at); o1.stop(at + dur + 0.08);
      return;
    }

    // Default: Expressive Polyphonic Piano
    const peak = Math.max(0.0002, 0.135 * vel * scale);
    const o1 = ac.createOscillator(), o2 = ac.createOscillator();
    const g2 = ac.createGain(), flt = ac.createBiquadFilter(), g = ac.createGain();
    o1.type = "triangle"; o2.type = "sine";
    o1.frequency.setValueAtTime(freq, at);
    o2.frequency.setValueAtTime(_safeFreq(ac, freq * 2), at);
    g2.gain.value = 0.28;
    flt.type = "lowpass";
    flt.frequency.setValueAtTime(Math.min(4800, Math.max(1200, freq * 5.2)), at);
    flt.frequency.exponentialRampToValueAtTime(Math.max(520, freq * 1.6), at + Math.min(0.6, dur + 0.15));
    const ring = Math.max(dur, 0.16) + 0.12;
    g.gain.setValueAtTime(0.0001, at);
    g.gain.linearRampToValueAtTime(peak, at + 0.005);
    g.gain.exponentialRampToValueAtTime(Math.max(0.0002, peak * 0.28), at + Math.min(ring * 0.72, dur + 0.04));
    g.gain.exponentialRampToValueAtTime(0.0001, at + ring);
    o1.connect(flt); o2.connect(g2); g2.connect(flt); flt.connect(g); g.connect(dest);
    _autoDisconnect(o1, o2, g2, flt, g);
    o1.start(at); o2.start(at);
    o1.stop(at + ring + 0.03); o2.stop(at + ring + 0.03);
  }

  /* =========================================================================
     3. Pure-JS Standard MIDI File (SMF Format 0 & 1) Full-Polyphony Parser
     ========================================================================= */
  function parseMidiToScore(arrayBuffer, title = "MIDI 曲目", artist = "") {
    const dv = new DataView(arrayBuffer);
    const len = dv.byteLength;
    if (len < 22 || dv.getUint32(0) !== 0x4D546864) { // 'MThd'
      throw new Error("不是有效的标准 MIDI (.mid) 文件");
    }
    const headerLen = dv.getUint32(4);
    if (headerLen < 6 || 8 + headerLen > len) {
      throw new Error("MIDI 文件头长度损坏");
    }
    const nTracks = dv.getUint16(10);
    const division = dv.getUint16(12);
    if (division & 0x8000) throw new Error("暂不支持 SMPTE 时间码 MIDI");
    const ppq = Math.max(24, division);

    let offset = 8 + headerLen;
    const tempoEvents = [{ tick: 0, usPerBeat: 500000 }]; // default 120 BPM
    // Group notes by logical voice `(trackIdx, channel)` so SMF Format 0 & 1 both separate instruments cleanly!
    const voiceBuckets = new Map();
    const drumRaw = [];

    const readVLQ = (bound = len) => {
      let val = 0;
      for (let i = 0; i < 4 && offset < bound; i++) {
        const b = dv.getUint8(offset++);
        val = (val << 7) | (b & 0x7F);
        if ((b & 0x80) === 0) break;
      }
      return val;
    };

    for (let t = 0; t < nTracks && offset + 8 <= len; t++) {
      if (dv.getUint32(offset) !== 0x4D54726B) { // 'MTrk'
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
      const chProg = new Array(16).fill(0);
      const chVol = new Array(16).fill(100);
      const chExpr = new Array(16).fill(127);

      const pushFinishedNote = (st, endTick) => {
        if (endTick <= st.startTick) return;
        const item = { ...st, endTick };
        if (st.ch === 9) {
          drumRaw.push(item);
        } else {
          const bk = `${t}:${st.ch}`;
          if (!voiceBuckets.has(bk)) voiceBuckets.set(bk, []);
          voiceBuckets.get(bk).push(item);
        }
      };

      while (offset < trkEnd) {
        tick += readVLQ(trkEnd);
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
          const mLen = readVLQ(trkEnd);
          if (metaType === 0x51 && mLen === 3 && offset + 3 <= trkEnd) {
            const us = (dv.getUint8(offset) << 16) | (dv.getUint8(offset + 1) << 8) | dv.getUint8(offset + 2);
            if (us > 100000 && us < 2000000) tempoEvents.push({ tick, usPerBeat: us });
          }
          offset = Math.min(trkEnd, offset + mLen);
        } else if (status === 0xF0 || status === 0xF7) {
          const sLen = readVLQ(trkEnd);
          offset = Math.min(trkEnd, offset + sLen);
        } else if (type === 0x90 || type === 0x80) {
          if (offset + 2 > trkEnd) break;
          const note = dv.getUint8(offset++);
          const vel = dv.getUint8(offset++);
          const key = (ch << 8) | note;
          if (type === 0x90 && vel > 0) {
            if (active.has(key)) {
              pushFinishedNote(active.get(key), tick);
            }
            const effVel = Math.max(0.08, Math.min(1.0, (vel / 127) * (chVol[ch] / 127) * (chExpr[ch] / 127)));
            active.set(key, {
              startTick: tick,
              midi: note,
              vel: effVel,
              ch,
              prog: ch === 9 ? -1 : chProg[ch],
            });
          } else {
            const st = active.get(key);
            if (st) {
              active.delete(key);
              pushFinishedNote(st, tick);
            }
          }
        } else if (type === 0xC0) {
          if (offset < trkEnd) chProg[ch] = dv.getUint8(offset++) & 0x7F;
        } else if (type === 0xD0) {
          offset = Math.min(trkEnd, offset + 1);
        } else if (type === 0xB0) {
          if (offset + 2 > trkEnd) break;
          const ctrl = dv.getUint8(offset++);
          const val = dv.getUint8(offset++);
          if (ctrl === 7) chVol[ch] = val;
          else if (ctrl === 11) chExpr[ch] = val;
        } else if (type === 0xA0 || type === 0xE0) {
          offset = Math.min(trkEnd, offset + 2);
        } else {
          break;
        }
      }
      // Close any hanging notes cleanly at end of track
      for (const st of active.values()) {
        pushFinishedNote(st, Math.max(tick, st.startTick + ppq));
      }
      offset = trkEnd;
    }

    const rawVoices = [...voiceBuckets.values()].filter((arr) => arr.length >= 4);
    if (!rawVoices.length && !drumRaw.length) throw new Error("此 MIDI 文件中未解析到可用音轨");

    // Sort tempo map & convert ticks -> seconds accurately across ALL tempo changes
    tempoEvents.sort((a, b) => a.tick - b.tick);
    const dedupTempos = [];
    for (const te of tempoEvents) {
      if (dedupTempos.length && dedupTempos[dedupTempos.length - 1].tick === te.tick) {
        dedupTempos[dedupTempos.length - 1] = te;
      } else {
        dedupTempos.push(te);
      }
    }
    // Precompute cumulative seconds for O(log T) binary search across large rubato tempo maps
    let accSec = 0;
    for (let i = 0; i < dedupTempos.length; i++) {
      if (i > 0) {
        accSec += ((dedupTempos[i].tick - dedupTempos[i - 1].tick) / ppq) * (dedupTempos[i - 1].usPerBeat / 1e6);
      }
      dedupTempos[i].baseSec = accSec;
    }
    const tickToSec = (tk) => {
      let lo = 0, hi = dedupTempos.length - 1;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (dedupTempos[mid].tick <= tk) lo = mid;
        else hi = mid - 1;
      }
      const cur = dedupTempos[lo];
      if (tk <= cur.tick) return cur.baseSec;
      return cur.baseSec + ((tk - cur.tick) / ppq) * (cur.usPerBeat / 1e6);
    };

    const timedVoices = rawVoices.map((tr) =>
      tr.map((n) => {
        const t0 = tickToSec(n.startTick);
        const t1 = tickToSec(n.endTick);
        return {
          t: Number(t0.toFixed(4)),
          d: Number(Math.max(0.045, Math.min(4.2, t1 - t0)).toFixed(4)),
          m: n.midi,
          v: Number(n.vel.toFixed(3)),
          p: n.prog,
          k: _gmProgramToKind(n.prog),
        };
      }).sort((a, b) => a.t - b.t)
    );

    const timedDrums = drumRaw.map((n) => ({
      t: Number(tickToSec(n.startTick).toFixed(4)),
      d: 0.08,
      m: n.midi,
      v: Number(n.vel.toFixed(3)),
      p: -1,
      k: "drum",
    })).sort((a, b) => a.t - b.t);

    // Combine ALL tracks (melody + harmony + bass + drums) into a single faithful polyphonic event timeline!
    let allEvents = timedVoices.flat().concat(timedDrums);
    allEvents.sort((a, b) => a.t - b.t || a.p - b.p);
    // Cap extreme black-MIDI files safely without dropping musical structure
    if (allEvents.length > 16000) {
      const stride = Math.ceil(allEvents.length / 16000);
      allEvents = allEvents.filter((_, idx) => idx % stride === 0);
    }

    const maxEnd = allEvents.reduce((mx, e) => Math.max(mx, e.t + e.d), 10);
    const songDur = Math.min(360, maxEnd + 1.5);
    if (maxEnd + 1.5 > 360) {
      allEvents = allEvents.filter((e) => e.t <= songDur - 0.1);
    }

    // Compute duration-weighted dominant BPM across the entire tempo map (not just tick 0!)
    let domUs = dedupTempos[0].usPerBeat || 500000;
    let bestSpanSec = -1;
    const maxTick = [...rawVoices.flat(), ...drumRaw].reduce((mx, n) => Math.max(mx, n.endTick), ppq * 16);
    for (let i = 0; i < dedupTempos.length; i++) {
      const tStart = dedupTempos[i].tick;
      const tEnd = (i + 1 < dedupTempos.length) ? Math.min(maxTick, dedupTempos[i + 1].tick) : maxTick;
      if (tEnd <= tStart) continue;
      const spanSec = ((tEnd - tStart) / ppq) * (dedupTempos[i].usPerBeat / 1e6);
      if (spanSec > bestSpanSec) {
        bestSpanSec = spanSec;
        domUs = dedupTempos[i].usPerBeat;
      }
    }
    const mainBpm = Math.round(Math.max(60, Math.min(210, 60e6 / (domUs || 500000))));

    // Estimate average polyphony density to set a clean non-clipping mix gain scale
    const avgNotesPerSec = allEvents.length / Math.max(10, maxEnd);
    const polyGainScale = Number(Math.max(0.42, Math.min(0.95, 1.35 / Math.pow(Math.max(2.5, avgNotesPerSec), 0.34))).toFixed(3));

    // Pick the BEST Lead Melody voice ONLY for generating the 4-lane rhythm game chart (playback uses ALL tracks!)
    let chartSource = timedVoices[0] || timedDrums || [];
    let bestChartScore = -1;
    for (const tr of timedVoices) {
      if (tr.length < 12) continue;
      let sumM = 0, monoHits = 0;
      const pitchSet = new Set();
      let bassCount = 0;
      for (let i = 0; i < tr.length; i++) {
        sumM += tr[i].m;
        pitchSet.add(tr[i].m);
        if (tr[i].k === "bass") bassCount += 1;
        if (i === 0 || tr[i].t - tr[i - 1].t > 0.045) monoHits += 1;
      }
      if (bassCount > tr.length * 0.5) continue;
      const avgMidi = sumM / tr.length;
      if (avgMidi < 50) continue;
      const span = Math.max(1, tr[tr.length - 1].t - tr[0].t);
      const coverage = Math.min(1, span / Math.max(1, maxEnd * 0.75));
      const nps = monoHits / span;
      // Sweet spot for playable lead melody: 1.0 ~ 6.0 hits/sec
      const densityScore = (nps >= 1.0 && nps <= 6.0) ? 1.35 : (nps > 6.0 ? Math.max(0.35, 6.0 / nps) : Math.max(0.25, nps));
      const regScore = (avgMidi >= 60 && avgMidi <= 84) ? 1.5 : (avgMidi >= 54 ? 1.05 : 0.6);
      const pitchVar = Math.min(1.6, pitchSet.size / 10);
      const monoRatio = monoHits / tr.length;
      const sc = coverage * densityScore * regScore * pitchVar * (0.5 + 0.5 * monoRatio) * Math.min(260, monoHits);
      if (sc > bestChartScore) {
        bestChartScore = sc;
        chartSource = tr;
      }
    }

    // Build clean chart-reference melody hits from best lead track (for 4-lane note generation)
    const chartNotes = [];
    for (let i = 0; i < chartSource.length; i++) {
      const n = chartSource[i];
      if (n.t > songDur - 0.3) break;
      if (chartNotes.length && Math.abs(n.t - chartNotes[chartNotes.length - 1].time) < 0.045) {
        if (n.m > chartNotes[chartNotes.length - 1].midi) chartNotes[chartNotes.length - 1].midi = n.m;
        continue;
      }
      chartNotes.push({ time: n.t, dur: n.d, midi: n.m, art: "inst", txt: "♪" });
    }

    return {
      title,
      artist,
      is_instrumental: true,
      is_poly_midi: true,
      lead_instrument: "auto",
      bpm: mainBpm,
      duration: Number(songDur.toFixed(2)),
      bar_count: Math.max(4, Math.ceil(maxEnd / ((60 / mainBpm) * 4))),
      track_count: timedVoices.length + (timedDrums.length ? 1 : 0),
      drum_count: timedDrums.length,
      poly_gain_scale: polyGainScale,
      midi_events: allEvents,
      vocal_notes: chartNotes,
      chord_bars: [],
      source_kind: "midi",
    };
  }

  /* =========================================================================
     4. Pure Instrumental Audio Transcriber (Key-Snapped Melody + Chroma Chords)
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
    let cur = null;
    for (let i = 0; i < frames.length; i++) {
      const m = smooth[i], t = frames[i].t;
      if (!m) { if (cur) { vocalNotes.push(cur); cur = null; } continue; }
      if (cur && cur.midi === m && (t - cur.time) < 1.25) {
        cur.dur = Math.min(1.4, (t - cur.time) + stepSec * 0.92);
      } else {
        if (cur) vocalNotes.push(cur);
        cur = { time: t, dur: stepSec * 0.92, midi: m, art: "inst", txt: "♪" };
      }
    }
    if (cur) vocalNotes.push(cur);

    const guessedInst = /music box|orgel|八音盒/i.test(title) ? "musicbox"
      : (/violin|小提琴|弦乐/i.test(title) ? "violin"
        : (/guitar|吉他/i.test(title) ? "guitar"
          : (/synth|electro|电音|合成/i.test(title) ? "synth" : "piano")));
    return {
      title,
      artist,
      is_instrumental: true,
      lead_instrument: guessedInst,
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

    // Beat-priority selection: ensure chronological order after grid snapping, then replace weaker notes within minGap!
    candidates.sort((a, b) => a.time - b.time);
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
    PRODUCERS,
    schedLeadInstrumentNote,
    schedProducerBackingStep,
    schedMidiEvent,
    isLikelyInstrumentalTitle,
    parseMidiToScore,
    transcribeAudioToPureScore,
    buildChartFromScore,
  };
})();
