"""HD PNG Steam-Replay-Strip Poster Renderer (Pure Pillow + Windows CJK Fonts).

Reproduces the sleek dark-emerald Steam Replay Strip long-poster aesthetic with:
- Blurred game-cover mosaic header + user avatar/nickname + period headline
- Neon-green accented AI quote callout
- Two hero metric cards (games played + highlights/achievements)
- Top 3 cover trio cards with % share & session counts
- Top 4–10 compact rows with cover thumbnails
- Glowing platform breakdown bars
- 2x supersampled 6-axis lavender genre radar ("玩出真我")
- 2x supersampled 3-segment release-era donut ("游戏发行年代")
- Activity bar chart with glowing green peak bar
- 3-column period favorites grid
- Bottom 2-column dotted activity ledger + footer
"""
from __future__ import annotations

import math
import os
import secrets
from datetime import datetime
import functools
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.config import COVERS_DIR, EXPORTS_DIR, SCREENSHOTS_DIR

# Palette matching Steam Replay Strip dark emerald theme
BG_TOP = (11, 27, 17)
BG_MID = (19, 46, 26)
BG_BOT = (10, 23, 15)
CARD_BG = (11, 19, 15, 224)
CARD_BORDER = (104, 214, 96, 48)
HERO_GREEN_TOP = (52, 92, 46, 215)
HERO_GREEN_BOT = (21, 40, 24, 225)
NEON_GREEN = (124, 242, 78)
SOFT_GREEN = (146, 210, 128)
CYAN_BAR = (130, 212, 236)
ERA_NEW = (74, 216, 244)
ERA_RECENT = (216, 102, 118)
ERA_CLASSIC = (242, 202, 78)
RADAR_FILL = (206, 184, 234, 190)
RADAR_STROKE = (232, 218, 250, 235)
TEXT_WHITE = (246, 250, 247)
TEXT_MUTED = (162, 184, 170)
TEXT_DIM = (112, 134, 120)


@functools.lru_cache(maxsize=32)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fonts_dir = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows") / "Fonts"
    names = ("msyhbd.ttc", "Dengb.ttf", "simhei.ttf") if bold else ("msyh.ttc", "Deng.ttf", "simhei.ttf")
    for fname in names:
        path = fonts_dir / fname
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _cover_image(cover_path: str, size: tuple[int, int], seed_text: str = "") -> Image.Image:
    """Load game cover cropped to fill `size` (strictly contained in covers/screenshots dirs), or synthesize fallback."""
    tw, th = size
    p = None
    if cover_path:
        from app import db as _db
        allowed_roots: list[Path] = []
        for d in (COVERS_DIR, _db.get_active_screenshots_dir(), SCREENSHOTS_DIR):
            try:
                allowed_roots.append(Path(d).resolve())
            except OSError:
                continue
        raw_p = Path(cover_path)
        if raw_p.is_absolute():
            try:
                rp = raw_p.resolve()
                if rp.is_file() and any(rp.is_relative_to(ar) for ar in allowed_roots):
                    p = rp
            except OSError:
                p = None
        else:
            for ar in allowed_roots:
                try:
                    cand = (ar / cover_path).resolve()
                    if cand.is_file() and cand.is_relative_to(ar):
                        p = cand
                        break
                except OSError:
                    continue
    if p is not None:
        try:
            with Image.open(p) as im:
                im = im.convert("RGB")
                src_ratio = im.width / float(im.height)
                dst_ratio = tw / float(th)
                if src_ratio > dst_ratio:
                    new_w = int(im.height * dst_ratio)
                    x0 = (im.width - new_w) // 2
                    im = im.crop((x0, 0, x0 + new_w, im.height))
                else:
                    new_h = int(im.width / dst_ratio)
                    y0 = (im.height - new_h) // 2
                    im = im.crop((0, y0, im.width, y0 + new_h))
                return im.resize((tw, th), Image.Resampling.LANCZOS)
        except Exception:
            pass

    # Deterministic atmospheric fallback card when no cover is uploaded yet
    h = abs(hash(seed_text or "game"))
    palettes = [
        ((32, 62, 86), (14, 24, 34)),
        ((58, 42, 78), (18, 16, 30)),
        ((34, 72, 54), (12, 26, 20)),
        ((82, 48, 36), (26, 16, 14)),
        ((38, 56, 74), (16, 22, 28)),
    ]
    c1, c2 = palettes[h % len(palettes)]
    img = Image.new("RGB", (tw, th), c2)
    dr = ImageDraw.Draw(img)
    for y in range(th):
        t = y / max(1, th - 1)
        col = tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))
        dr.line([(0, y), (tw, y)], fill=col)
    return img


def _truncate(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> str:
    if not text:
        return ""
    if draw.textlength(text, font=font) <= max_w:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(text[:mid] + ell, font=font) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ell


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int, max_lines: int = 3) -> list[str]:
    s = (text or "").replace("\r", "").replace("\n", " ").strip()
    if not s or max_lines <= 0:
        return []
    lines: list[str] = []
    cur = ""
    for idx, ch in enumerate(s):
        if draw.textlength(cur + ch, font=font) <= max_w:
            cur += ch
        else:
            if len(lines) >= max_lines - 1:
                lines.append(_truncate(draw, cur + s[idx:], font, max_w))
                return lines
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(_truncate(draw, cur, font, max_w))
    return lines[:max_lines]


def _draw_vertical_gradient(img: Image.Image, box: tuple[int, int, int, int], c1: tuple, c2: tuple) -> None:
    x0, y0, x1, y1 = box
    h = max(1, y1 - y0)
    overlay = Image.new("RGBA", (x1 - x0, h))
    dr = ImageDraw.Draw(overlay)
    for y in range(h):
        t = y / max(1, h - 1)
        col = tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(len(c1)))
        dr.line([(0, y), (x1 - x0, y)], fill=col)
    img.alpha_composite(overlay, (x0, y0))


def _render_radar_widget(genre_radar: list[dict[str, Any]], w: int, h: int) -> Image.Image:
    """2x supersampled 6-axis radar chart ('玩出真我')."""
    S = 2
    img = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    cx, cy = (w * S) // 2, (h * S) // 2 + 12 * S
    radius = int(min(w, h) * 0.31 * S)

    items = (genre_radar or [])[:6]
    if len(items) < 3:
        return img.resize((w, h), Image.Resampling.LANCZOS)

    n = len(items)
    angles = [-math.pi / 2 + i * (2 * math.pi / n) for i in range(n)]

    # Concentric grid polygons
    for frac in (0.33, 0.66, 1.0):
        pts = [(cx + math.cos(a) * radius * frac, cy + math.sin(a) * radius * frac) for a in angles]
        dr.polygon(pts, outline=(74, 96, 82, 130), width=2)

    # Spokes
    for a in angles:
        dr.line([(cx, cy), (cx + math.cos(a) * radius, cy + math.sin(a) * radius)], fill=(74, 96, 82, 110), width=2)

    # Value polygon
    val_pts = []
    for item, a in zip(items, angles):
        sc = max(12.0, min(100.0, float(item.get("score") or 0))) / 100.0
        if float(item.get("score") or 0) <= 0:
            sc = 0.08
        val_pts.append((cx + math.cos(a) * radius * sc, cy + math.sin(a) * radius * sc))

    dr.polygon(val_pts, fill=RADAR_FILL, outline=RADAR_STROKE, width=3)

    # Axis labels
    lbl_font = _font(14 * S, bold=True)
    for item, a in zip(items, angles):
        lx = cx + math.cos(a) * (radius + 24 * S)
        ly = cy + math.sin(a) * (radius + 20 * S)
        txt = str(item.get("genre") or "")[:7]
        bbox = dr.textbbox((0, 0), txt, font=lbl_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if math.cos(a) < -0.25:
            tx = lx - tw + 8 * S
        elif math.cos(a) > 0.25:
            tx = lx - 8 * S
        else:
            tx = lx - tw / 2
        ty = ly - th / 2
        dr.text((tx, ty), txt, font=lbl_font, fill=TEXT_WHITE)

    return img.resize((w, h), Image.Resampling.LANCZOS)


def _render_donut_widget(release_eras: dict[str, Any], w: int, h: int) -> Image.Image:
    """2x supersampled 3-segment release-era donut ('游戏发行年代')."""
    S = 2
    img = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)

    new_p = int(release_eras.get("new_pct") or 0)
    rec_p = int(release_eras.get("recent_pct") or 0)
    cls_p = int(release_eras.get("classic_pct") or 0)

    cx, cy = (w * S) // 2, int(h * 0.41 * S)
    r_out = int(min(w, h) * 0.30 * S)
    r_in = int(r_out * 0.56)
    bbox = [cx - r_out, cy - r_out, cx + r_out, cy + r_out]

    segs = [
        ("新品", new_p, ERA_NEW),
        ("近年作品", rec_p, ERA_RECENT),
        ("经典之作", cls_p, ERA_CLASSIC),
    ]
    total = sum(p for _, p, _ in segs)
    if total <= 0:
        dr.ellipse(bbox, outline=(70, 90, 78, 160), width=r_out - r_in)
    else:
        angle = -90.0
        for _, pct, col in segs:
            if pct <= 0:
                continue
            sweep = 360.0 * (pct / float(total))
            dr.pieslice(bbox, start=angle, end=angle + sweep, fill=col)
            angle += sweep
        dr.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=(12, 20, 16, 255))

    # Center highlight
    lead_label, lead_pct, lead_col = max(segs, key=lambda x: x[1])
    f_lbl = _font(14 * S, bold=True)
    f_pct = _font(22 * S, bold=True)
    t1 = lead_label if total > 0 else "暂无"
    t2 = f"{lead_pct}%" if total > 0 else "--"
    w1 = dr.textlength(t1, font=f_lbl)
    w2 = dr.textlength(t2, font=f_pct)
    dr.text((cx - w1 / 2, cy - 22 * S), t1, font=f_lbl, fill=TEXT_WHITE)
    dr.text((cx - w2 / 2, cy - 2 * S), t2, font=f_pct, fill=lead_col if total > 0 else TEXT_MUTED)

    # Bottom 3-column legend
    y_leg = int(h * 0.78 * S)
    f_num = _font(20 * S, bold=True)
    f_sub = _font(13 * S, bold=False)
    col_w = (w * S) // 3
    for idx, (lbl, pct, col) in enumerate(segs):
        lx = idx * col_w + col_w // 2
        p_txt = f"{pct}%"
        pw = dr.textlength(p_txt, font=f_num)
        lw = dr.textlength(lbl, font=f_sub)
        dr.text((lx - pw / 2, y_leg), p_txt, font=f_num, fill=col)
        dr.text((lx - lw / 2, y_leg + 26 * S), lbl, font=f_sub, fill=TEXT_WHITE)

    return img.resize((w, h), Image.Resampling.LANCZOS)


def render_replay_poster(
    recap: dict[str, Any],
    ai_quote: str = "",
    output_filename: str | None = None,
) -> Path:
    """Render a crisp 900px-wide HD PNG Steam-Replay-Strip poster and return its Path."""
    W = 900
    PAD = 34
    INNER_W = W - PAD * 2

    top_games = recap.get("top_games") or []
    top3 = top_games[:3]
    top4_10 = top_games[3:10]
    platforms = (recap.get("platforms") or [])[:5]
    buckets = recap.get("buckets") or []
    fav_buckets = [b for b in buckets if b.get("seconds", 0) > 0 or len(buckets) <= 12][:12]

    # Pre-calculate exact dynamic height so there's zero awkward empty space
    quote_text = (ai_quote or recap.get("default_quote") or "").strip()
    h_header = 210
    h_quote = 96 if quote_text else 0
    h_hero = 178
    h_top3 = 266 if top3 else 0
    h_top4_10 = (len(top4_10) * 58 + 20) if top4_10 else 0
    h_platforms = (84 + max(1, len(platforms)) * 44 + 14)
    h_charts = 350
    fav_rows = math.ceil(len(fav_buckets) / 3) if fav_buckets else 0
    h_monthly = 278 + (56 + fav_rows * 66 if fav_rows else 12)
    h_ledger = 228
    h_footer = 92

    # Exact dynamic height matching rendered y offsets (zero awkward extra padding when sections are empty)
    H = (
        (h_header - 6)
        + ((h_quote + 18) if quote_text else 0)
        + (h_hero + 18)
        + ((h_top3 + 16) if top3 else 0)
        + ((h_top4_10 + 18) if top4_10 else 0)
        + (h_platforms + 18)
        + (h_charts + 18)
        + (h_monthly + 18)
        + (h_ledger + 26)
        + h_footer
    )

    canvas = Image.new("RGBA", (W, H), (*BG_TOP, 255))

    # Rich dark emerald vertical gradient backdrop
    _draw_vertical_gradient(canvas, (0, 0, W, H // 2), (*BG_TOP, 255), (*BG_MID, 255))
    _draw_vertical_gradient(canvas, (0, H // 2, W, H), (*BG_MID, 255), (*BG_BOT, 255))

    # Subtle side emerald glow aura
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdr = ImageDraw.Draw(glow)
    gdr.ellipse([-200, 120, 420, 760], fill=(70, 180, 62, 34))
    gdr.ellipse([W - 420, 480, W + 220, 1200], fill=(56, 168, 72, 28))
    gdr.ellipse([-160, H - 720, 440, H - 60], fill=(64, 175, 68, 26))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
    canvas.alpha_composite(glow)

    # 1. HEADER MOSAIC BANNER
    mosaic = Image.new("RGB", (W, h_header), (14, 28, 20))
    mosaic_sources = top_games[:6]
    if mosaic_sources:
        tile_w = W // 3
        tile_h = h_header // 2
        for idx in range(6):
            g = mosaic_sources[idx % len(mosaic_sources)]
            tile = _cover_image(g.get("cover_path", ""), (tile_w + 4, tile_h + 4), g.get("name", ""))
            mosaic.paste(tile, ((idx % 3) * tile_w, (idx // 3) * tile_h))
    mosaic = mosaic.filter(ImageFilter.GaussianBlur(radius=7))
    mosaic_rgba = mosaic.convert("RGBA")
    _draw_vertical_gradient(mosaic_rgba, (0, 0, W, h_header), (10, 22, 16, 155), (*BG_TOP, 252))
    canvas.alpha_composite(mosaic_rgba, (0, 0))

    draw = ImageDraw.Draw(canvas)

    # Avatar + Nickname
    nick = str(recap.get("user_nickname") or "玩家")
    f_nick = _font(22, bold=True)
    f_de = _font(20, bold=False)
    nick_w = draw.textlength(nick, font=f_nick)
    de_w = draw.textlength(" 的", font=f_de)
    av_size = 38
    row_w = av_size + 12 + nick_w + de_w
    rx = (W - row_w) / 2
    ry = 34

    av_img = _cover_image(recap.get("user_avatar", ""), (av_size, av_size), nick)
    mask = Image.new("L", (av_size, av_size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, av_size, av_size], radius=8, fill=255)
    canvas.paste(av_img, (int(rx), int(ry)), mask)
    draw.rounded_rectangle([int(rx), int(ry), int(rx) + av_size, int(ry) + av_size], radius=8, outline=NEON_GREEN, width=2)
    draw.text((rx + av_size + 12, ry + 5), nick, font=f_nick, fill=NEON_GREEN)
    draw.text((rx + av_size + 12 + nick_w, ry + 7), " 的", font=f_de, fill=TEXT_WHITE)

    # Big Title
    title = str(recap.get("label") or "游戏历程回顾")
    f_title = _font(44, bold=True)
    if draw.textlength(title, font=f_title) > INNER_W:
        f_title = _font(34, bold=True)
    tw = draw.textlength(title, font=f_title)
    draw.text(((W - tw) / 2, 86), title, font=f_title, fill=TEXT_WHITE)

    # Subtitle hours / sessions
    sub = f"约 {recap.get('total_hours', 0):,} 小时   /   {recap.get('total_sessions', 0):,} 次游戏会话"
    f_sub = _font(20, bold=False)
    sw = draw.textlength(sub, font=f_sub)
    draw.text(((W - sw) / 2, 148), sub, font=f_sub, fill=TEXT_MUTED)

    y = h_header - 6

    # 2. AI QUOTE CALLOUT
    if quote_text:
        q_box = [PAD, y, W - PAD, y + h_quote]
        draw.rounded_rectangle(q_box, radius=10, fill=CARD_BG, outline=CARD_BORDER, width=1)
        draw.rounded_rectangle([PAD, y + 6, PAD + 6, y + h_quote - 6], radius=3, fill=NEON_GREEN)
        f_q = _font(20, bold=True)
        q_lines = _wrap_text(draw, quote_text, f_q, INNER_W - 56, max_lines=2)
        total_lh = len(q_lines) * 30
        qy = y + (h_quote - total_lh) / 2
        for line in q_lines:
            lw = draw.textlength(line, font=f_q)
            draw.text(((W - lw) / 2 + 4, qy), line, font=f_q, fill=TEXT_WHITE)
            qy += 30
        y += h_quote + 18

    # 3. TWO BIG HERO METRIC CARDS
    col_gap = 18
    col_w = (INNER_W - col_gap) // 2
    for idx in range(2):
        cx0 = PAD + idx * (col_w + col_gap)
        cx1 = cx0 + col_w
        card_img = Image.new("RGBA", (col_w, h_hero), (0, 0, 0, 0))
        _draw_vertical_gradient(card_img, (0, 0, col_w, h_hero), HERO_GREEN_TOP, HERO_GREEN_BOT)
        rmask = Image.new("L", (col_w, h_hero), 0)
        ImageDraw.Draw(rmask).rounded_rectangle([0, 0, col_w, h_hero], radius=14, fill=255)
        canvas.paste(card_img, (cx0, y), rmask)
        draw.rounded_rectangle([cx0, y, cx1, y + h_hero], radius=14, outline=(126, 232, 92, 68), width=1)

        mid_x = cx0 + col_w / 2
        f_big = _font(54, bold=True)
        f_lbl = _font(20, bold=True)
        f_meta = _font(15, bold=False)

        if idx == 0:
            val_txt = f"{recap.get('games_played', 0):,}"
            lbl_txt = "玩过的游戏"
            delta = recap.get("games_delta", 0)
            delta_txt = (
                f"比上期{'多' if delta >= 0 else '少'} {abs(delta)} 款 · 总计 {recap.get('total_hours', 0)} 小时"
                if recap.get("has_prev")
                else f"累计游玩 {recap.get('total_hours', 0)} 小时"
            )
            bot_txt = f"{recap.get('first_time_games', 0)} 首次玩  ·  {recap.get('completed_count', 0)} 已通关  ·  {recap.get('perfect_count', 0)} 全成就"
        else:
            ach = int(recap.get("achievements_unlocked") or 0)
            if ach > 0:
                val_txt = f"{ach:,}"
                lbl_txt = "解锁的成就"
                delta_txt = f"AI 冒险日志 {recap.get('ai_logs_count', 0)} 篇 · 评测 {recap.get('reviews_count', 0)} 篇"
                bot_txt = f"{recap.get('rare_achievements', 0)} 稀有成就  ·  {recap.get('perfect_count', 0)} 全成就游戏"
            else:
                hl_tot = int(recap.get("highlights_count") or 0) + int(recap.get("ai_logs_count") or 0)
                val_txt = f"{hl_tot:,}"
                lbl_txt = "高光与冒险日志"
                delta_txt = f"自动记录 {recap.get('screenshots_count', 0):,} 帧游戏瞬间"
                bot_txt = f"{recap.get('highlights_count', 0)} 手动高光  ·  {recap.get('ai_logs_count', 0)} AI日志  ·  {recap.get('reviews_count', 0)} 评测"

        for txt, fy, fnt, col in [
            (val_txt, y + 18, f_big, TEXT_WHITE),
            (lbl_txt, y + 84, f_lbl, (226, 240, 230)),
            (delta_txt, y + 114, f_meta, SOFT_GREEN),
            (bot_txt, y + 142, f_meta, TEXT_WHITE),
        ]:
            w_t = draw.textlength(txt, font=fnt)
            draw.text((mid_x - w_t / 2, fy), txt, font=fnt, fill=col)

    y += h_hero + 18

    # 4. TOP 3 COVER TRIO
    if top3:
        gap3 = 14
        w3 = (INNER_W - gap3 * 2) // 3
        for idx, g in enumerate(top3):
            x0 = PAD + idx * (w3 + gap3)
            cov = _cover_image(g.get("cover_path", ""), (w3, h_top3), g.get("name", ""))
            cov_rgba = cov.convert("RGBA")
            _draw_vertical_gradient(cov_rgba, (0, int(h_top3 * 0.35), w3, h_top3), (0, 0, 0, 0), (8, 14, 11, 242))
            rmask = Image.new("L", (w3, h_top3), 0)
            ImageDraw.Draw(rmask).rounded_rectangle([0, 0, w3, h_top3], radius=12, fill=255)
            canvas.paste(cov_rgba, (x0, y), rmask)
            draw.rounded_rectangle([x0, y, x0 + w3, y + h_top3], radius=12, outline=(255, 255, 255, 40), width=1)

            # Top-left rank pill & top-right hours pill
            f_pill = _font(14, bold=True)
            draw.rounded_rectangle([x0 + 10, y + 10, x0 + 50, y + 34], radius=6, fill=(10, 18, 14, 210))
            draw.text((x0 + 18, y + 13), f"#{idx + 1}", font=f_pill, fill=NEON_GREEN)

            h_txt = f"{g['hours']}h"
            hw = draw.textlength(h_txt, font=f_pill)
            draw.rounded_rectangle([x0 + w3 - hw - 24, y + 10, x0 + w3 - 10, y + 34], radius=6, fill=(10, 18, 14, 210))
            draw.text((x0 + w3 - hw - 17, y + 13), h_txt, font=f_pill, fill=TEXT_WHITE)

            # Title
            f_gt = _font(21, bold=True)
            gname = _truncate(draw, g["name"], f_gt, w3 - 24)
            gtw = draw.textlength(gname, font=f_gt)
            draw.text((x0 + (w3 - gtw) / 2, y + h_top3 - 104), gname, font=f_gt, fill=TEXT_WHITE)

            # Share% & Sessions
            f_num = _font(26, bold=True)
            f_cap = _font(13, bold=False)
            p_str = f"{g['share_pct']}%"
            s_str = str(g["sessions"])
            draw.text((x0 + 22, y + h_top3 - 64), p_str, font=f_num, fill=TEXT_WHITE)
            draw.text((x0 + 24, y + h_top3 - 30), "时间占比", font=f_cap, fill=TEXT_MUTED)
            sx = x0 + w3 - 86
            draw.text((sx, y + h_top3 - 64), s_str, font=f_num, fill=TEXT_WHITE)
            draw.text((sx, y + h_top3 - 30), "会话数", font=f_cap, fill=TEXT_MUTED)

        y += h_top3 + 16

    # 5. TOP 4–10 COMPACT LIST
    if top4_10:
        draw.rounded_rectangle([PAD, y, W - PAD, y + h_top4_10], radius=12, fill=CARD_BG, outline=CARD_BORDER, width=1)
        f_rk = _font(18, bold=True)
        f_nm = _font(19, bold=True)
        f_pc = _font(19, bold=True)
        f_ss = _font(16, bold=False)
        ry = y + 12
        for idx, g in enumerate(top4_10, start=4):
            draw.text((PAD + 18, ry + 12), f"{idx:02d}", font=f_rk, fill=NEON_GREEN)
            thumb = _cover_image(g.get("cover_path", ""), (96, 44), g["name"])
            tmask = Image.new("L", (96, 44), 0)
            ImageDraw.Draw(tmask).rounded_rectangle([0, 0, 96, 44], radius=6, fill=255)
            canvas.paste(thumb, (PAD + 58, ry + 3), tmask)

            nm = _truncate(draw, g["name"], f_nm, INNER_W - 360)
            draw.text((PAD + 172, ry + 11), nm, font=f_nm, fill=TEXT_WHITE)

            pct_txt = f"{g['share_pct']}%"
            pw = draw.textlength(pct_txt, font=f_pc)
            draw.text((W - PAD - 146 - pw, ry + 11), pct_txt, font=f_pc, fill=TEXT_WHITE)

            ses_txt = f"{g['sessions']} 次"
            sw = draw.textlength(ses_txt, font=f_ss)
            draw.text((W - PAD - 20 - sw, ry + 13), ses_txt, font=f_ss, fill=TEXT_MUTED)

            if idx < 3 + len(top4_10):
                draw.line([(PAD + 16, ry + 54), (W - PAD - 16, ry + 54)], fill=(255, 255, 255, 16), width=1)
            ry += 58
        y += h_top4_10 + 18

    # 6. PLATFORMS ("游玩设备")
    draw.rounded_rectangle([PAD, y, W - PAD, y + h_platforms], radius=12, fill=CARD_BG, outline=CARD_BORDER, width=1)
    f_sec = _font(23, bold=True)
    f_hdr = _font(14, bold=False)
    f_row = _font(17, bold=True)
    draw.text((PAD + 22, y + 16), "游玩设备", font=f_sec, fill=TEXT_WHITE)
    hy = y + 52
    draw.text((PAD + 22, hy), "平台", font=f_hdr, fill=TEXT_MUTED)
    draw.text((PAD + 245, hy), "游戏数", font=f_hdr, fill=TEXT_MUTED)
    draw.text((PAD + 370, hy), "会话数", font=f_hdr, fill=TEXT_MUTED)
    draw.text((W - PAD - 82, hy), "时长占比", font=f_hdr, fill=TEXT_MUTED)

    py = hy + 28
    bar_x0 = PAD + 475
    bar_w = 215
    for idx, p in enumerate(platforms or [{"platform": "Windows", "games": 0, "sessions": 0, "share_pct": 0.0}]):
        draw.text((PAD + 22, py), _truncate(draw, p["platform"], f_row, 200), font=f_row, fill=TEXT_WHITE)
        draw.text((PAD + 258, py), str(p["games"]), font=f_row, fill=TEXT_WHITE)
        draw.text((PAD + 382, py), str(p["sessions"]), font=f_row, fill=TEXT_WHITE)
        # Track & fill bar
        draw.rounded_rectangle([bar_x0, py + 8, bar_x0 + bar_w, py + 18], radius=5, fill=(38, 52, 42, 220))
        fw = max(6, int(bar_w * min(100.0, float(p["share_pct"])) / 100.0)) if p["share_pct"] > 0 else 0
        if fw > 0:
            col = NEON_GREEN if idx == 0 else (102, 168, 96)
            draw.rounded_rectangle([bar_x0, py + 8, bar_x0 + fw, py + 18], radius=5, fill=col)
        ptxt = f"{p['share_pct']:.2f}%"
        pw = draw.textlength(ptxt, font=f_row)
        draw.text((W - PAD - 22 - pw, py), ptxt, font=f_row, fill=TEXT_WHITE)
        py += 44
    y += h_platforms + 18

    # 7. TWO-COLUMN CHARTS ("玩出真我" + "游戏发行年代")
    half_gap = 18
    half_w = (INNER_W - half_gap) // 2
    for idx in range(2):
        cx0 = PAD + idx * (half_w + half_gap)
        draw.rounded_rectangle([cx0, y, cx0 + half_w, y + h_charts], radius=12, fill=CARD_BG, outline=CARD_BORDER, width=1)
        ctitle = "玩出真我" if idx == 0 else "游戏发行年代"
        ctw = draw.textlength(ctitle, font=f_sec)
        draw.text((cx0 + (half_w - ctw) / 2, y + 18), ctitle, font=f_sec, fill=TEXT_WHITE)

    radar_img = _render_radar_widget(recap.get("genre_radar") or [], half_w - 16, h_charts - 58)
    canvas.alpha_composite(radar_img, (PAD + 8, y + 48))

    donut_img = _render_donut_widget(recap.get("release_eras") or {}, half_w - 16, h_charts - 58)
    canvas.alpha_composite(donut_img, (PAD + half_w + half_gap + 8, y + 48))
    y += h_charts + 18

    # 8. MONTHLY / PERIOD BAR CHART + FAVORITES GRID
    draw.rounded_rectangle([PAD, y, W - PAD, y + h_monthly], radius=12, fill=CARD_BG, outline=CARD_BORDER, width=1)
    btitle = str(recap.get("bucket_title") or "每月游戏时间")
    draw.text((PAD + 22, y + 18), btitle, font=f_sec, fill=TEXT_WHITE)
    peak = recap.get("peak_bucket")
    if peak and peak.get("seconds", 0) > 0:
        ptxt = f"{peak['label']} 最活跃"
        f_pk = _font(19, bold=True)
        pw = draw.textlength(ptxt, font=f_pk)
        draw.text((W - PAD - 22 - pw, y + 22), ptxt, font=f_pk, fill=NEON_GREEN)

    # Bar chart plot area
    plot_x = PAD + 26
    plot_w = INNER_W - 52
    plot_bot = y + 228
    plot_max_h = 136
    if buckets:
        max_sec = max((b["seconds"] for b in buckets), default=1) or 1
        step_w = plot_w / float(len(buckets))
        bw = max(14, min(42, int(step_w * 0.56)))
        f_bp = _font(13, bold=True)
        f_bl = _font(14, bold=False)
        for i, b in enumerate(buckets):
            bx_center = plot_x + step_w * (i + 0.5)
            bx0 = int(bx_center - bw / 2)
            bh = int((b["seconds"] / float(max_sec)) * plot_max_h) if b["seconds"] > 0 else 4
            bh = max(4, bh)
            col = NEON_GREEN if b.get("is_peak") else CYAN_BAR
            draw.rounded_rectangle([bx0, plot_bot - bh, bx0 + bw, plot_bot], radius=5, fill=col)

            ptxt = f"{b['share_pct']}%"
            ptw = draw.textlength(ptxt, font=f_bp)
            draw.text((bx_center - ptw / 2, plot_bot - bh - 20), ptxt, font=f_bp, fill=NEON_GREEN if b.get("is_peak") else TEXT_WHITE)

            lbl = str(b["label"])
            lw = draw.textlength(lbl, font=f_bl)
            draw.text((bx_center - lw / 2, plot_bot + 10), lbl, font=f_bl, fill=NEON_GREEN if b.get("is_peak") else TEXT_MUTED)

    # Period Favorites 3-column grid
    if fav_buckets:
        fy = y + 270
        draw.line([(PAD + 20, fy - 12), (W - PAD - 20, fy - 12)], fill=(255, 255, 255, 20), width=1)
        f_fav_t = _font(19, bold=True)
        draw.text((PAD + 22, fy), "时段最爱", font=f_fav_t, fill=TEXT_WHITE)
        note = "时段总时长 / 第一名及其占比"
        nw = draw.textlength(note, font=f_hdr)
        draw.text((W - PAD - 22 - nw, fy + 4), note, font=f_hdr, fill=TEXT_MUTED)

        gx0 = PAD + 22
        gw = (INNER_W - 44 - 24) // 3
        gy = fy + 38
        f_fl = _font(15, bold=True)
        f_fh = _font(14, bold=False)
        f_fg = _font(14, bold=True)
        for idx, b in enumerate(fav_buckets):
            col_i = idx % 3
            row_i = idx // 3
            cx = gx0 + col_i * (gw + 12)
            cy = gy + row_i * 64
            draw.rounded_rectangle([cx, cy, cx + gw, cy + 56], radius=8, fill=(18, 30, 22, 220), outline=(92, 180, 88, 32), width=1)
            draw.text((cx + 10, cy + 7), b["label"], font=f_fl, fill=NEON_GREEN)
            htxt = f"{b['hours']} 小时"
            hw = draw.textlength(htxt, font=f_fh)
            draw.text((cx + gw - 10 - hw, cy + 8), htxt, font=f_fh, fill=TEXT_MUTED)

            gname = b.get("top_game_name") or "暂无记录"
            share = f" {b['top_game_share']}%" if b.get("top_game_name") else ""
            sh_w = draw.textlength(share, font=f_fh)
            gn_fit = _truncate(draw, gname, f_fg, gw - 24 - sh_w)
            draw.text((cx + 10, cy + 31), gn_fit, font=f_fg, fill=TEXT_WHITE)
            if share:
                draw.text((cx + gw - 10 - sh_w, cy + 32), share, font=f_fh, fill=TEXT_MUTED)

    y += h_monthly + 18

    # 9. ACTIVITY LEDGER ("历程动态")
    draw.rounded_rectangle([PAD, y, W - PAD, y + h_ledger], radius=12, fill=CARD_BG, outline=CARD_BORDER, width=1)
    draw.text((PAD + 22, y + 16), "历程动态", font=f_sec, fill=TEXT_WHITE)

    ledger_rows = [
        ("撰写评测小作文", f"{recap.get('reviews_count', 0)}", "AI 冒险日志", f"{recap.get('ai_logs_count', 0)}"),
        ("抓拍高光瞬间", f"{recap.get('highlights_count', 0)}", "自动记录截帧", f"{recap.get('screenshots_count', 0):,}"),
        ("已通关游戏", f"{recap.get('completed_count', 0)}", "全成就游戏", f"{recap.get('perfect_count', 0)}"),
        ("首次游玩新坑", f"{recap.get('first_time_games', 0)}", "最长单次马拉松", f"{recap.get('longest_session_hours', 0)}h"),
    ]
    f_lk = _font(16, bold=False)
    f_lv = _font(18, bold=True)
    ly = y + 60
    lcol_w = (INNER_W - 76) // 2
    for lk1, lv1, lk2, lv2 in ledger_rows:
        for cidx, (k_txt, v_txt) in enumerate([(lk1, lv1), (lk2, lv2)]):
            lx0 = PAD + 22 + cidx * (lcol_w + 32)
            lx1 = lx0 + lcol_w
            draw.text((lx0, ly), k_txt, font=f_lk, fill=(214, 230, 220))
            vw = draw.textlength(v_txt, font=f_lv)
            draw.text((lx1 - vw, ly - 1), v_txt, font=f_lv, fill=TEXT_WHITE)
            # Dotted leader
            kw = draw.textlength(k_txt, font=f_lk)
            dot_x = int(lx0 + kw + 10)
            dot_end = int(lx1 - vw - 10)
            for dx in range(dot_x, dot_end, 8):
                draw.ellipse([dx, ly + 11, dx + 2, ly + 13], fill=(90, 120, 100, 130))
        ly += 38

    y += h_ledger + 26

    # 10. FOOTER
    f_ft1 = _font(14, bold=True)
    f_ft2 = _font(12, bold=False)
    ft1 = f"GAMECHRONICLE REPLAY STRIP   /   {recap.get('range_text', '')}"
    ft2 = "由 GameChronicle 本地自动记录生成 · 数据与截图均安全存储于本机"
    draw.text(((W - draw.textlength(ft1, font=f_ft1)) / 2, y), ft1, font=f_ft1, fill=SOFT_GREEN)
    draw.text(((W - draw.textlength(ft2, font=f_ft2)) / 2, y + 24), ft2, font=f_ft2, fill=TEXT_DIM)

    fname = output_filename or f"recap_{recap.get('period_type', 'custom')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(2)}.png"
    from app import db as _db
    exp_dir = _db.get_active_exports_dir()
    exp_dir.mkdir(parents=True, exist_ok=True)
    out_path = exp_dir / fname
    canvas.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path
