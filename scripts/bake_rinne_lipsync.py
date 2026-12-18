"""One-time GPU forced-alignment baker for Rinne's 2,000 static bilingual voice clips.

Uses Meta's `torchaudio.pipelines.MMS_FA` (Massively Multilingual Speech Forced Aligner)
on CUDA with `pypinyin` (Chinese) + `pykakasi` (Japanese) + real RMS silence/energy gating
to produce millisecond-accurate 8-viseme anime lip-sync timelines:

  0: closed / bilabial (b, p, m) / silence
  1: soft narrow crack (apical zh/ch/sh/r/z/c/s+i, f, soft consonant, close step-down)
  2: round O (o, uo, ong, お段)
  3: spread smile I (i, yi, い段)
  4: clear open A (a, ai, ao, an, ang, あ段)
  5: emphatic open A+ (high-energy stressed A peaks only)
  6: tight pursed U (u, ü/v, wu, ou tail, う段)
  7: calm half-open E (e, er, en, eng, ie, ue, え段)

Run using the local_tts CUDA venv from the project root:
  data/local_tts/venv/Scripts/python.exe scripts/bake_rinne_lipsync.py
"""
from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pykakasi
import pypinyin
import soundfile as sf
import torch
import torchaudio

ROOT = Path(__file__).resolve().parents[1]
VOICE_STATIC_DIR = ROOT / "data" / "rinne_voice_pack" / "static"
OUT_JSON = ROOT / "web" / "mascots" / "rinne_static_lipsync.json"

# Mandarin apical-i syllables ("zhi/chi/shi/ri/zi/ci/si") sound like buzzy schwa, NOT wide smile I
_APICAL_I_SYLS = frozenset({"zhi", "chi", "shi", "ri", "zi", "ci", "si"})
# Bilabial consonants (lips visibly close!)
_BILABIAL_CHARS = frozenset({"b", "p", "m"})
# Soft friction/labiodental consonants
_SOFT_CONS_CHARS = frozenset({"f", "s", "z", "c", "x", "h"})


def _load_static_lines() -> list[dict[str, Any]]:
    """Load the exact static 1,000 bilingual lines without pulling main-venv-only imports."""
    def _load_mod(mod_name: str, rel: str) -> Any:
        p = ROOT / rel
        spec = importlib.util.spec_from_file_location(mod_name, str(p))
        assert spec and spec.loader
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    part_a = _load_mod("_rc_a", "app/rinne_corpus_a.py").LINES_PART_A
    part_b = _load_mod("_rc_b", "app/rinne_corpus_b.py").LINES_PART_B
    part_c = _load_mod("_rc_c", "app/rinne_corpus_c.py").LINES_PART_C

    seen_zh: set[str] = set()
    all_count = 0
    items: list[dict[str, Any]] = []
    for zh, ja, mood, cat in (*part_a, *part_b, *part_c):
        z = (zh or "").strip()
        j = (ja or "").strip()
        if not z or z in seen_zh:
            continue
        seen_zh.add(z)
        all_count += 1
        if "{" in z or "{" in j:
            continue
        items.append({"id": all_count, "zh": z, "ja": j or z})
    return items


# Simple English letter fallback for mixed tokens like "Steam", "Switch", "RPG", "PS5"
_EN_DIGIT_ZH = {
    "0": "ling", "1": "yi", "2": "er", "3": "san", "4": "si",
    "5": "wu", "6": "liu", "7": "qi", "8": "ba", "9": "jiu",
}
_EN_DIGIT_JA = {
    "0": "zero", "1": "ichi", "2": "ni", "3": "san", "4": "yon",
    "5": "go", "6": "roku", "7": "nana", "8": "hachi", "9": "kyuu",
}
_ACRONYM_READ = {
    "rpg": "arupiji", "jrpg": "jeiarupiji", "fps": "efupiesu", "dlc": "dierushi",
    "bgm": "bijiemu", "npc": "enupishi", "pc": "pishi", "ps": "piesu",
    "ns": "enuesu", "ai": "eiai", "ui": "yuai", "hd": "eichidi", "vr": "buiaru",
    "ssr": "esuesuaru", "ur": "yuaru", "sr": "esuaru",
}


def _clean_alpha(s: str, vocab: set[str]) -> str:
    s = s.lower().replace("ü", "u").replace("v", "u").replace("ā", "a").replace("ō", "o").replace("ū", "u").replace("ē", "e").replace("ī", "i")
    return "".join(ch for ch in s if ch in vocab and ch not in ("-", "*", "'"))


def _tokenize_zh(text: str, vocab: set[str]) -> list[tuple[str, str]]:
    """Return list of (mms_token, phonetic_syl_tag) for Mandarin text."""
    # Expand standalone digits cleanly
    expanded = re.sub(r"\d", lambda m: " " + _EN_DIGIT_ZH.get(m.group(0), "") + " ", text)
    raw = pypinyin.lazy_pinyin(
        expanded,
        style=pypinyin.Style.NORMAL,
        errors=lambda s: [w for w in re.findall(r"[A-Za-z]+", s)],
    )
    out: list[tuple[str, str]] = []
    for item in raw:
        tok = _clean_alpha(str(item), vocab)
        if not tok:
            continue
        if tok in _ACRONYM_READ:
            out.append((_clean_alpha(_ACRONYM_READ[tok], vocab), tok))
        else:
            out.append((tok, tok))
    return out


def _tokenize_ja(text: str, kks: Any, vocab: set[str]) -> list[tuple[str, str]]:
    """Return list of (mms_token, hepburn_tag) for Japanese text."""
    expanded = re.sub(r"\d", lambda m: " " + _EN_DIGIT_JA.get(m.group(0), "") + " ", text)
    out: list[tuple[str, str]] = []
    for chunk in kks.convert(expanded):
        hep = str(chunk.get("hepburn") or "").strip().lower()
        # Split mixed whitespace / hyphens
        for sub in re.split(r"[^a-zA-Z']+", hep):
            tok = _clean_alpha(sub, vocab)
            if not tok:
                continue
            if tok in _ACRONYM_READ:
                out.append((_clean_alpha(_ACRONYM_READ[tok], vocab), tok))
            else:
                out.append((tok, tok))
    return out


def _char_to_viseme(ch: str, syl: str, lang: str, pos: int) -> int | None:
    """Map an aligned character within a syllable/word to one of the 8 viseme IDs (or None if transparent)."""
    if ch in _BILABIAL_CHARS:
        return 0
    if ch == "a":
        return 4
    if ch == "o":
        # Pinyin "ong" / "ou" / "uo" -> round O (2)
        return 2
    if ch == "u":
        return 6
    if ch == "i":
        if lang == "zh" and syl in _APICAL_I_SYLS and pos == len(syl) - 1:
            return 1  # Apical zhi/chi/shi/ri/zi/ci/si: narrow slight mouth, NOT wide smile
        return 3
    if ch == "e":
        # Pinyin "ye/yue/ie/ue/en/eng/er/ei/e" and Japanese "e" -> calm half-open E (7)
        return 7
    if ch == "w":
        return 6  # Lip rounding onset
    if ch == "y":
        return 3  # Palatal spread onset
    if ch in _SOFT_CONS_CHARS:
        return 1
    # Other consonants (d, t, n, l, g, k, j, q, r) are short tongue/alveolar articulations
    return None


def _compute_rms_10ms(wav_16k: np.ndarray, sr: int = 16000) -> tuple[np.ndarray, float, float, float]:
    """Compute 10ms RMS envelope + adaptive silence floor / voiced percentiles."""
    hop = sr // 100  # 160 samples = 10ms
    win = int(sr * 0.025)  # 25ms window
    n_frames = max(1, int(math.ceil(len(wav_16k) / hop)))
    rms = np.zeros(n_frames, dtype=np.float32)
    padded = np.pad(wav_16k, (win // 2, win // 2))
    for i in range(n_frames):
        seg = padded[i * hop : i * hop + win]
        rms[i] = float(np.sqrt(np.mean(seg * seg) + 1e-12))
    voiced = rms[rms > 0.008]
    if len(voiced) >= 5:
        p90 = float(np.percentile(voiced, 90))
        p95 = float(np.percentile(voiced, 95))
    elif len(voiced) > 0:
        p90 = float(np.max(voiced))
        p95 = p90
    else:
        p90 = 0.05
        p95 = 0.05
    p90 = max(0.035, p90)
    p95 = max(p90, p95)
    floor = max(0.009, p90 * 0.13)
    return rms, floor, p90, p95


def _build_viseme_rle(
    wav_16k: np.ndarray,
    toks_meta: list[tuple[str, str]],
    token_spans: list[list[Any]],
    ratio_sec: float,
    lang: str,
) -> list[int]:
    """Convert character-level MMS_FA spans + 10ms RMS energy into compact RLE [t_cs, vis, ...]."""
    rms, floor, p90, p95 = _compute_rms_10ms(wav_16k)
    n_cs = len(rms)
    # Track per-10ms viseme (-1 = unassigned yet)
    grid = np.full(n_cs, -1, dtype=np.int16)
    bilabial_mask = np.zeros(n_cs, dtype=np.bool_)

    # 1. Paint aligned phoneme spans onto the 10ms grid
    # Process vowels & bilabials with clear priority: bilabials carve crisp 40-70ms closures
    for (tok, syl), spans in zip(toks_meta, token_spans):
        if not spans or len(spans) != len(tok):
            # Fallback if span length differs: assign word's dominant vowel across full word span
            if not spans:
                continue
            s_cs = max(0, min(n_cs - 1, int(round(spans[0].start * ratio_sec * 100))))
            e_cs = max(s_cs + 1, min(n_cs, int(round(spans[-1].end * ratio_sec * 100))))
            dom_v = 7
            for idx_c, ch in enumerate(tok):
                mv = _char_to_viseme(ch, syl, lang, idx_c)
                if mv in (4, 2, 6, 3, 7):
                    dom_v = mv
                    break
            grid[s_cs:e_cs] = dom_v
            continue

        # Identify each character's mapped viseme and frame window
        char_vis: list[tuple[int, int, int | None, str]] = []
        for idx_c, (ch, sp) in enumerate(zip(tok, spans)):
            s_cs = max(0, min(n_cs - 1, int(round(sp.start * ratio_sec * 100))))
            e_cs = max(s_cs + 1, min(n_cs, int(round(sp.end * ratio_sec * 100))))
            v = _char_to_viseme(ch, syl, lang, idx_c)
            char_vis.append((s_cs, e_cs, v, ch))

        # Word boundary
        w_start = char_vis[0][0]
        w_end = char_vis[-1][1]

        # Fill syllable span with its vowels first (so transparent consonants carry adjacent vowel smoothly)
        last_v = 1
        # Find first vowel in word for leading non-bilabial consonants
        first_v = next((v for _, _, v, _ in char_vis if v in (2, 3, 4, 6, 7)), 1)
        for idx_c, (s_cs, e_cs, v, ch) in enumerate(char_vis):
            if v == 0:  # Bilabial b/p/m! Guarantee crisp visible 50ms lip closure
                close_end = min(n_cs, max(e_cs, s_cs + 5))
                # Don't eat more than 40% of the immediately following vowel
                if idx_c + 1 < len(char_vis):
                    nxt_s, nxt_e, nxt_v, _ = char_vis[idx_c + 1]
                    if nxt_v in (2, 3, 4, 6, 7):
                        close_end = min(close_end, nxt_s + max(1, (nxt_e - nxt_s) // 3))
                grid[s_cs:close_end] = 0
                bilabial_mask[s_cs:close_end] = True
                last_v = 0
            elif v in (2, 3, 4, 6, 7):
                # Stretch vowel slightly across immediately following transparent coda consonant (n/ng/r)
                stretch_e = e_cs
                if idx_c + 1 < len(char_vis) and char_vis[idx_c + 1][2] is None:
                    stretch_e = char_vis[idx_c + 1][1]
                # Preserve any already-painted bilabial closure
                for t in range(s_cs, min(n_cs, stretch_e)):
                    if not bilabial_mask[t]:
                        grid[t] = v
                last_v = v
            elif v == 1:
                for t in range(s_cs, min(n_cs, e_cs)):
                    if grid[t] == -1:
                        grid[t] = 1
                last_v = 1
            else:
                # Transparent consonant (d/t/n/l/g/k/j/q/r): fill with soft crack if at onset, else carry vowel
                fill_v = first_v if idx_c == 0 else (last_v if last_v > 0 else first_v)
                for t in range(s_cs, min(n_cs, e_cs)):
                    if grid[t] == -1:
                        grid[t] = 1 if (idx_c == 0 and (e_cs - s_cs) >= 5) else fill_v

        # Fill tiny internal 1-2 tick gaps inside the word
        for t in range(w_start, min(n_cs, w_end)):
            if grid[t] == -1:
                grid[t] = grid[t - 1] if t > 0 and grid[t - 1] >= 0 else first_v

    # 2. Cross-check against real 10ms RMS energy:
    #    - Force 0 (closed) during real silence / breath pauses
    #    - Fill voiced regions where grid == -1 with nearest neighbor or soft energy pose
    #    - Modulate A (4) -> A+ (5) on loud peak stress, and soften wide poses on whispers
    smooth_rms = np.convolve(rms, np.array([0.2, 0.6, 0.2], dtype=np.float32), mode="same")
    for t in range(n_cs):
        e = float(smooth_rms[t])
        if e < floor:
            grid[t] = 0
            continue
        if bilabial_mask[t]:
            grid[t] = 0
            continue
        if grid[t] == -1:
            # Look within ±60ms for nearest aligned voiced viseme
            found_v = -1
            for d in range(1, 7):
                if t - d >= 0 and grid[t - d] > 0:
                    found_v = int(grid[t - d])
                    break
                if t + d < n_cs and grid[t + d] > 0:
                    found_v = int(grid[t + d])
                    break
            if found_v > 0:
                grid[t] = found_v
            else:
                norm_e = (e - floor) / max(1e-5, p90 - floor)
                grid[t] = 1 if norm_e < 0.35 else (7 if norm_e < 0.72 else 4)
        else:
            norm_e = (e - floor) / max(1e-5, p90 - floor)
            v = int(grid[t])
            if v == 4 and e >= p95 * 0.92 and norm_e >= 0.90:
                grid[t] = 5  # Subtle emphatic A+ peak
            elif v in (4, 5) and norm_e < 0.22:
                grid[t] = 7  # Quiet whisper A -> calm half-open E
            elif v in (2, 3, 7) and norm_e < 0.14:
                grid[t] = 1  # Very faint trailing sound -> slight crack

    # 3. Extract raw segments [(start_cs, end_cs, viseme)]
    def _to_segs(arr: np.ndarray) -> list[list[int]]:
        segs: list[list[int]] = []
        cur = int(arr[0])
        st = 0
        for i in range(1, len(arr)):
            v = int(arr[i])
            if v != cur:
                segs.append([st, i, cur])
                st = i
                cur = v
        segs.append([st, len(arr), cur])
        return segs

    def _merge_adj(segs: list[list[int]]) -> list[list[int]]:
        out: list[list[int]] = []
        for s in segs:
            if out and out[-1][2] == s[2]:
                out[-1][1] = s[1]
            else:
                out.append(list(s))
        return out

    segs = _to_segs(grid)

    # 4. Anime "一拍二 / 一拍三" anti-flicker cleanup:
    #    Keep intentional bilabials >= 40ms (4 ticks), absorb micro-blips < 60ms (6 ticks) into stronger neighbor
    for pass_min in (4, 6):
        changed = True
        while changed and len(segs) > 1:
            changed = False
            i = 0
            while i < len(segs):
                st, en, v = segs[i]
                dur = en - st
                min_req = 4 if v == 0 else pass_min
                if dur < min_req:
                    # Absorb into previous or next segment (prefer non-zero vowel if both non-zero)
                    prev_s = segs[i - 1] if i > 0 else None
                    next_s = segs[i + 1] if i + 1 < len(segs) else None
                    if prev_s and next_s:
                        if prev_s[2] == next_s[2]:
                            prev_s[1] = next_s[1]
                            del segs[i : i + 2]
                            changed = True
                            continue
                        # Give tiny blip to whichever neighbor is longer
                        if (prev_s[1] - prev_s[0]) >= (next_s[1] - next_s[0]):
                            prev_s[1] = en
                        else:
                            next_s[0] = st
                        del segs[i]
                        changed = True
                        continue
                    elif prev_s:
                        prev_s[1] = en
                        del segs[i]
                        changed = True
                        continue
                    elif next_s:
                        next_s[0] = st
                        del segs[i]
                        changed = True
                        continue
                i += 1
            segs = _merge_adj(segs)

    # 5. Graceful phrase-end step-down: wide open (4/5) -> long pause (0, >= 100ms) gets a 40ms soft close (1)
    polished: list[list[int]] = []
    for idx, (st, en, v) in enumerate(segs):
        if polished and polished[-1][2] in (4, 5) and v == 0 and (en - st) >= 10:
            # Steal 40ms from start of pause for smooth closing mouth (frame 1)
            polished.append([st, st + 4, 1])
            polished.append([st + 4, en, 0])
        else:
            polished.append([st, en, v])
    polished = _merge_adj(polished)

    # Ensure final segment settles cleanly at 0 (closed)
    if polished and polished[-1][2] != 0:
        polished.append([n_cs, n_cs + 1, 0])

    # Pack into compact flat RLE: [t0, v0, t1, v1, ...]
    rle: list[int] = []
    for st, _en, v in polished:
        rle.append(int(st))
        rle.append(int(v))
    return rle


def main() -> None:
    t_all = time.time()
    lines = _load_static_lines()
    print(f"[lipsync-baker] Loaded {len(lines)} static bilingual lines")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    bundle = torchaudio.pipelines.MMS_FA
    vocab = set(bundle.get_dict().keys())
    model = bundle.get_model(with_star=True).to(device).eval()
    tokenizer = bundle.get_tokenizer()
    aligner = bundle.get_aligner()
    kks = pykakasi.kakasi()
    print(f"[lipsync-baker] MMS_FA ready on {device} ({time.time() - t_all:.1f}s)")

    out: dict[str, Any] = {"v": 2, "fps": 100, "visemes": 8, "zh": {}, "ja": {}}
    total = len(lines) * 2
    done = 0
    fallback_cnt = 0
    resamplers: dict[int, torchaudio.transforms.Resample] = {}

    for lang in ("zh", "ja"):
        lang_dir = VOICE_STATIC_DIR / lang
        t_lang = time.time()
        for item in lines:
            lid = int(item["id"])
            ogg = lang_dir / f"line_{lid:04d}.ogg"
            if not ogg.exists():
                ogg = lang_dir / f"line_{lid:04d}.wav"
            if not ogg.exists():
                done += 1
                continue

            wav, sr = sf.read(str(ogg), dtype="float32")
            if wav.ndim > 1:
                wav = wav.mean(axis=1)
            ten = torch.from_numpy(wav).unsqueeze(0)
            if sr != bundle.sample_rate:
                if sr not in resamplers:
                    resamplers[sr] = torchaudio.transforms.Resample(sr, bundle.sample_rate)
                ten = resamplers[sr](ten)
            wav_16k = ten[0].numpy()

            txt = item[lang]
            toks_meta = _tokenize_zh(txt, vocab) if lang == "zh" else _tokenize_ja(txt, kks, vocab)
            toks = [t for t, _ in toks_meta]

            rle: list[int]
            try:
                if not toks:
                    raise ValueError("empty transcript")
                with torch.inference_mode():
                    em, _ = model(ten.to(device))
                    token_spans = aligner(em[0].cpu(), tokenizer(toks))
                ratio_sec = ten.size(1) / em.size(1) / bundle.sample_rate
                rle = _build_viseme_rle(wav_16k, toks_meta, token_spans, ratio_sec, lang)
            except Exception:
                # Safe fallback: pure RMS envelope mapping onto 0/1/7/4
                fallback_cnt += 1
                rms, floor, p90, _p95 = _compute_rms_10ms(wav_16k)
                rle = []
                prev_v = -1
                for t_cs, e in enumerate(rms):
                    if e < floor:
                        v = 0
                    else:
                        ne = (e - floor) / max(1e-5, p90 - floor)
                        v = 1 if ne < 0.30 else (7 if ne < 0.65 else 4)
                    if v != prev_v:
                        rle.extend((t_cs, v))
                        prev_v = v

            out[lang][str(lid)] = rle
            done += 1
            if done % 250 == 0 or done == total:
                el = time.time() - t_all
                rate = done / max(0.1, el)
                eta = (total - done) / max(0.1, rate)
                print(f"[lipsync-baker] {done}/{total} ({lang} #{lid}) | {rate:.1f} clips/s | ETA {eta:.0f}s | fallbacks={fallback_cnt}", flush=True)

        print(f"[lipsync-baker] Finished {lang}: {len(out[lang])} clips in {time.time() - t_lang:.1f}s", flush=True)

    # Build ultra-compact Hanzi (GB2312 ~6,763 chars) & Japanese Kanji viseme lookup buckets
    # so dynamic / AI-generated Chinese & Japanese lines get 100% offline exact-phoneme lip-sync in JS!
    zh_buckets: dict[str, list[str]] = {k: [] for k in ("a", "o", "u", "i", "e", "s", "ba", "bo", "bu", "bi", "be", "bs")}
    ja_buckets: dict[str, list[str]] = {k: [] for k in ("a", "o", "u", "i", "e", "ba", "bo", "bu", "bi", "be")}

    # Enumerate GB2312 Level 1 + Level 2 Hanzi (~6,763 chars, covers 99.98% of modern Chinese)
    gb_chars: list[str] = []
    for b1 in range(0xB0, 0xF8):
        for b2 in range(0xA1, 0xFF):
            try:
                ch = bytes([b1, b2]).decode("gb2312")
                if "\u4e00" <= ch <= "\u9fff":
                    gb_chars.append(ch)
            except Exception:
                pass
    # Also include any CJK character present in the 1,000-line corpus (covers Traditional / Japanese Kanji too)
    corpus_cjk = {ch for item in lines for ch in (item["zh"] + item["ja"]) if "\u4e00" <= ch <= "\u9fff"}
    for ch in sorted(set(gb_chars) | corpus_cjk):
        py_list = pypinyin.lazy_pinyin(ch, style=pypinyin.Style.NORMAL)
        if not py_list:
            continue
        syl = _clean_alpha(py_list[0], vocab)
        if not syl:
            continue
        bilab = syl[0] in _BILABIAL_CHARS
        if syl in _APICAL_I_SYLS:
            vk = "s"
        else:
            # Dominant main vowel in Mandarin syllable (a > o > e > u > i priority matches acoustic openness!)
            if "a" in syl:
                vk = "a"
            elif "o" in syl:
                vk = "o"
            elif "e" in syl:
                vk = "e"
            elif "u" in syl:
                vk = "u"
            elif "i" in syl:
                vk = "i"
            else:
                vk = "e"
        key = ("b" + vk) if bilab else vk
        zh_buckets[key].append(ch)

    # Japanese Kanji dominant-vowel table (corpus Kanji + common JIS Level-1 Kanji ~2,965 chars)
    jis_kanji: set[str] = set(corpus_cjk)
    for b1 in range(0x88, 0x99):
        for b2 in range(0x40, 0xFD):
            if b2 == 0x7F:
                continue
            try:
                ch = bytes([b1, b2]).decode("shift_jis")
                if "\u4e00" <= ch <= "\u9fff":
                    jis_kanji.add(ch)
            except Exception:
                pass
    for ch in sorted(jis_kanji):
        conv = kks.convert(ch)
        hep = _clean_alpha("".join(x.get("hepburn") or "" for x in conv), vocab)
        if not hep:
            continue
        bilab = hep[0] in _BILABIAL_CHARS
        v_first = next((c for c in hep if c in "aouie"), "e")
        key = ("b" + v_first) if bilab else v_first
        ja_buckets[key].append(ch)

    out["zh_map"] = {k: "".join(v) for k, v in zh_buckets.items() if v}
    out["ja_map"] = {k: "".join(v) for k, v in ja_buckets.items() if v}

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_JSON.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    tmp.replace(OUT_JSON)
    sz_kb = OUT_JSON.stat().st_size / 1024.0
    print(f"[lipsync-baker] DONE! Wrote {OUT_JSON} ({sz_kb:.1f} KB, zh={len(out['zh'])}, ja={len(out['ja'])}, zh_chars={sum(len(v) for v in out['zh_map'].values())}, ja_kanji={sum(len(v) for v in out['ja_map'].values())}, fallbacks={fallback_cnt}) in {time.time() - t_all:.1f}s")


if __name__ == "__main__":
    main()
