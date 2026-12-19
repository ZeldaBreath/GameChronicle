"""Non-AI game classification from platform / community metadata.

Sources (vote-weighted, so the *most representative* tags win without needing AI):
- Steam user tags via SteamSpy appdetails  -> {"Souls-like": 9123, "Open World": 7710, ...} (ordered by player votes)
- Bangumi subject tags                     -> [{"name": "ACT", "count": 312}, ...]

Raw tags are normalised into one Chinese vocabulary. Generic / meta tags (Singleplayer, Great Soundtrack,
platform names, years ...) are dropped. A tag is kept when its votes reach a share of the top tag, so the
result is the handful of tags players agree on most. AI refinement (ai_service.batch_tag_games) then
starts from these instead of guessing from the title alone.
"""
from __future__ import annotations

import re
from typing import Any

from app import db

# Steam tag (lower-case) -> Chinese vocabulary tag
STEAM_TAG_MAP: dict[str, str] = {
    "souls-like": "魂系", "soulslike": "魂系", "metroidvania": "类银河恶魔城", "open world": "开放世界",
    "jrpg": "JRPG", "action rpg": "ARPG", "arpg": "ARPG", "crpg": "CRPG", "rpg": "角色扮演", "party-based rpg": "队伍RPG",
    "turn-based combat": "回合制", "turn-based": "回合制", "turn-based strategy": "回合策略", "turn-based tactics": "战棋策略",
    "tactical rpg": "战棋策略", "strategy rpg": "战棋策略", "grand strategy": "大战略", "4x": "4X策略", "rts": "即时战略",
    "real-time strategy": "即时战略", "strategy": "策略", "tower defense": "塔防", "city builder": "城市建造",
    "colony sim": "殖民模拟", "base building": "基地建设", "automation": "自动化", "management": "模拟经营",
    "simulation": "模拟", "farming sim": "治愈种田", "life sim": "生活模拟", "life simulation": "生活模拟", "dating sim": "恋爱模拟",
    "roguelike": "肉鸽", "roguelite": "肉鸽", "action roguelike": "肉鸽", "roguelike deckbuilder": "卡牌肉鸽",
    "deckbuilding": "卡组构筑", "card game": "卡牌", "card battler": "卡牌", "looter shooter": "刷宝射击", "loot": "刷宝",
    "hack and slash": "砍杀", "character action game": "高速动作", "spectacle fighter": "高速动作", "beat 'em up": "清版动作",
    "fighting": "格斗", "2d fighter": "格斗", "3d fighter": "格斗", "action": "动作", "action-adventure": "动作冒险",
    "adventure": "冒险", "platformer": "平台跳跃", "2d platformer": "平台跳跃", "3d platformer": "3D平台跳跃",
    "precision platformer": "硬核跳跃", "puzzle": "解谜", "puzzle platformer": "解谜", "logic": "解谜",
    "point & click": "点击解谜", "hidden object": "找物解谜", "escape room": "密室逃脱", "detective": "推理侦探",
    "mystery": "悬疑", "investigation": "推理侦探", "visual novel": "视觉小说", "interactive fiction": "互动小说",
    "choose your own adventure": "互动小说", "choices matter": "选择影响剧情", "multiple endings": "多结局",
    "story rich": "剧情丰富", "narrative": "叙事驱动", "walking simulator": "步行模拟",
    "horror": "恐怖", "survival horror": "生存恐怖", "psychological horror": "心理恐怖", "lovecraftian": "克苏鲁",
    "survival": "生存", "open world survival craft": "开放世界生存", "crafting": "制作建造", "sandbox": "沙盒",
    "building": "建造", "exploration": "探索", "stealth": "潜行", "shooter": "射击", "fps": "FPS", "third-person shooter": "TPS",
    "top-down shooter": "俯视射击", "twin stick shooter": "双摇杆射击", "shoot 'em up": "弹幕射击", "bullet hell": "弹幕射击",
    "arena shooter": "竞技射击", "hero shooter": "英雄射击", "tactical": "战术", "military": "军事", "war": "战争",
    "battle royale": "大逃杀", "moba": "MOBA", "pvp": "PVP", "online co-op": "联机合作", "co-op": "联机合作",
    "local co-op": "本地合作", "local multiplayer": "同屏多人", "co-op campaign": "合作战役", "mmorpg": "MMORPG", "massively multiplayer": "MMO",
    "racing": "竞速", "driving": "驾驶", "sports": "体育", "football (soccer)": "足球", "basketball": "篮球", "golf": "高尔夫",
    "rhythm": "音游", "music": "音乐", "dungeon crawler": "地牢探索", "monster tamer": "怪物收集", "creature collector": "怪物收集",
    "mechs": "机甲", "space": "太空", "space sim": "太空模拟", "sci-fi": "科幻", "cyberpunk": "赛博朋克", "post-apocalyptic": "末世",
    "dark fantasy": "黑暗奇幻", "fantasy": "奇幻", "medieval": "中世纪", "historical": "历史", "mythology": "神话",
    "zombies": "丧尸", "vampire": "吸血鬼", "pirates": "海盗", "ninja": "忍者", "samurai": "武士", "martial arts": "武侠功夫",
    "anime": "二次元", "cute": "可爱", "pixel graphics": "像素", "retro": "复古", "hand-drawn": "手绘", "cartoony": "卡通",
    "colorful": "色彩缤纷", "atmospheric": "氛围感", "relaxing": "休闲治愈", "cozy": "治愈", "wholesome": "治愈", "funny": "搞笑",
    "comedy": "搞笑", "dark": "暗黑", "gore": "血腥", "difficult": "高难度", "great soundtrack": "", "classic": "经典",
    "female protagonist": "女主角", "linear": "线性流程", "nonlinear": "非线性", "replay value": "耐玩",
    "time management": "时间管理", "trading": "交易", "economy": "经济", "politics": "政治", "naval": "海战",
    "flight": "飞行", "otome": "乙女", "dating": "恋爱", "romance": "恋爱", "yuri": "百合", "magic": "魔法",
    "immersive sim": "沉浸模拟", "boomer shooter": "复古射击", "parkour": "跑酷", "physics": "物理", "destruction": "破坏",
    "idler": "放置", "clicker": "放置", "incremental": "放置", "minimalist": "极简", "experimental": "实验性",
    "boss rush": "Boss战", "competitive": "竞技", "esports": "电竞", "mystery dungeon": "不可思议迷宫",
    "indie": "独立游戏", "remake": "重制", "remaster": "复刻",
    "alternate history": "架空历史", "world war ii": "二战", "world war i": "一战", "cold war": "冷战",
    "hunting": "狩猎", "isometric": "等距视角", "rpgmaker": "RPG Maker", "jump scare": "惊吓",
    "underwater": "水下", "dinosaurs": "恐龙", "robots": "机器人", "superhero": "超级英雄", "lego": "乐高",
    "heist": "抢劫", "crime": "犯罪", "noir": "黑色电影", "western": "西部",
}

# Bangumi tags (exact, case-insensitive) -> Chinese vocabulary tag
BGM_TAG_MAP: dict[str, str] = {
    "act": "动作", "arpg": "ARPG", "rpg": "角色扮演", "jrpg": "JRPG", "srpg": "战棋策略", "slg": "策略", "avg": "冒险",
    "aavg": "动作冒险", "stg": "射击", "fps": "FPS", "tps": "TPS", "ftg": "格斗", "格斗": "格斗", "puz": "解谜", "解谜": "解谜",
    "rac": "竞速", "spg": "体育", "mug": "音游", "音游": "音游", "rhythm": "音游", "etc": "", "sim": "模拟", "模拟经营": "模拟经营",
    "galgame": "视觉小说", "gal": "视觉小说", "视觉小说": "视觉小说", "文字冒险": "视觉小说", "乙女": "乙女", "乙女向": "乙女",
    "开放世界": "开放世界", "沙盒": "沙盒", "恐怖": "恐怖", "生存恐怖": "生存恐怖", "像素": "像素", "像素风": "像素",
    "银河城": "类银河恶魔城", "类银河战士恶魔城": "类银河恶魔城", "metroidvania": "类银河恶魔城", "魂类": "魂系", "类魂": "魂系",
    "魂like": "魂系", "souls-like": "魂系", "roguelike": "肉鸽", "roguelite": "肉鸽", "肉鸽": "肉鸽", "治愈": "治愈",
    "百合": "百合", "推理": "推理侦探", "悬疑": "悬疑", "科幻": "科幻", "奇幻": "奇幻", "赛博朋克": "赛博朋克", "末世": "末世",
    "潜行": "潜行", "平台跳跃": "平台跳跃", "横版": "横版", "横版过关": "平台跳跃", "清版": "清版动作", "弹幕": "弹幕射击",
    "回合制": "回合制", "战棋": "战棋策略", "卡牌": "卡牌", "dbg": "卡组构筑", "塔防": "塔防", "种田": "治愈种田",
    "养成": "养成", "恋爱": "恋爱", "剧情": "剧情丰富", "神作": "", "高难度": "高难度", "多结局": "多结局", "mmorpg": "MMORPG",
    "moba": "MOBA", "联机": "联机合作", "多人": "联机合作", "狩猎": "狩猎", "怪物收集": "怪物收集", "无双": "割草无双",
    "割草": "割草无双", "二次元": "二次元", "美少女": "二次元", "机甲": "机甲", "武侠": "武侠功夫", "仙侠": "仙侠",
}

# Tags that describe the platform / business model rather than the game itself
_NOISE = re.compile(r"^(\d{4}|ns|switch|ps[1-5]|psp|psv|3ds|nds|gba|gbc|gb|fc|sfc|n64|wii|wiiu|xbox|pc|steam|任天堂|nintendo|sony|"
                    r"汉化|中文|日文|英文|中文化|官中|单机|多平台|移植|dlc|demo|体验版)$", re.I)


def _map_steam(tags: dict[str, Any] | list[Any] | None) -> list[dict[str, Any]]:
    if not isinstance(tags, dict) or not tags:
        return []
    items = sorted(((str(k), int(v or 0)) for k, v in tags.items()), key=lambda kv: -kv[1])
    top = max(1, items[0][1])
    out: list[dict[str, Any]] = []
    for i, (raw, votes) in enumerate(items[:20]):
        zh = STEAM_TAG_MAP.get(raw.strip().lower())
        if not zh:
            continue
        share = votes / top
        # Steam lists tags by vote count: also give a small rank bonus to the very first ones
        out.append({"tag": zh, "w": round(min(1.0, share + max(0, 0.15 - i * 0.02)), 3), "src": "steam", "raw": raw})
    return out


def _map_bgm(tags: list[Any] | None) -> list[dict[str, Any]]:
    if not isinstance(tags, list) or not tags:
        return []
    items = [(str(t.get("name") or ""), int(t.get("count") or 0)) for t in tags if isinstance(t, dict)]
    items = [it for it in items if it[0] and not _NOISE.match(it[0].strip())]
    if not items:
        return []
    items.sort(key=lambda kv: -kv[1])
    mapped = [(BGM_TAG_MAP.get(raw.strip().lower()), raw, cnt) for raw, cnt in items[:30]]
    mapped = [m for m in mapped if m[0]]
    if not mapped:
        return []
    # Share relative to the strongest *genre* tag (franchise / company tags like 任天堂 / 塞尔达 dominate raw counts)
    top = max(1, mapped[0][2])
    out: list[dict[str, Any]] = []
    for zh, raw, cnt in mapped:
        out.append({"tag": zh, "w": round(min(1.0, (cnt / top) ** 0.6), 3), "src": "bangumi", "raw": raw})
    return out


def build_auto_tags(steam_tags: Any = None, bgm_tags: Any = None) -> list[dict[str, Any]]:
    """Merge sources into one ranked list (Steam votes weigh more: far larger, multilingual sample)."""
    merged: dict[str, dict[str, Any]] = {}
    for rec in _map_steam(steam_tags):
        cur = merged.get(rec["tag"])
        if not cur or rec["w"] > cur["w"]:
            merged[rec["tag"]] = dict(rec)
    has_steam = bool(merged)
    for rec in _map_bgm(bgm_tags):
        w = rec["w"] * (0.8 if has_steam else 1.0)
        cur = merged.get(rec["tag"])
        if cur:
            cur["w"] = round(min(1.0, cur["w"] + w * 0.25), 3)  # corroborated by a second community
            cur["src"] = cur["src"] if "bangumi" in cur["src"] else cur["src"] + "+bangumi"
        else:
            merged[rec["tag"]] = {**rec, "w": round(w, 3)}
    return sorted(merged.values(), key=lambda r: -r["w"])


# Broad parent tags are dropped when a more specific child is present (e.g. 动作 when ARPG / 魂系 exist)
_PARENT = {
    "动作": {"ARPG", "魂系", "高速动作", "砍杀", "清版动作", "动作冒险", "类银河恶魔城", "格斗", "割草无双",
             "FPS", "TPS", "刷宝射击", "弹幕射击", "俯视射击", "竞技射击", "英雄射击", "复古射击", "平台跳跃", "肉鸽"},
    "角色扮演": {"JRPG", "ARPG", "CRPG", "队伍RPG", "MMORPG", "战棋策略"},
    "冒险": {"动作冒险", "点击解谜", "视觉小说", "步行模拟"},
    "策略": {"战棋策略", "回合策略", "即时战略", "大战略", "4X策略", "塔防"},
    "射击": {"FPS", "TPS", "刷宝射击", "弹幕射击", "俯视射击", "竞技射击", "英雄射击", "复古射击"},
    "模拟": {"模拟经营", "生活模拟", "治愈种田", "城市建造", "殖民模拟", "太空模拟"},
    "肉鸽": set(), "恐怖": {"生存恐怖", "心理恐怖"}, "治愈": set(), "生存": {"开放世界生存"},
    "平台跳跃": {"硬核跳跃", "3D平台跳跃"}, "卡牌": {"卡牌肉鸽", "卡组构筑"},
}


def pick_display_tags(auto: list[dict[str, Any]], limit: int = 5, min_w: float = 0.3) -> list[str]:
    tags = [r["tag"] for r in auto if r.get("w", 0) >= min_w]
    present = set(tags)
    out: list[str] = []
    for t in tags:
        if t in _PARENT and present & _PARENT[t]:
            continue
        if t == "独立游戏" and len(tags) > 3:
            continue  # too generic to be one of the few headline tags
        if t not in out:
            out.append(t)
        if len(out) >= limit:
            break
    return out


def apply_auto_tags(game_id: int, auto: list[dict[str, Any]]) -> bool:
    """Store raw auto tags; fill visible tags only when the user/AI hasn't curated them yet."""
    if not auto:
        return False
    g = db.get_game(game_id) or {}
    src = str(g.get("tag_source") or "")
    if src in ("manual", "ai") or (not src and (g.get("custom_tags") or [])):
        # Keep curated tags (legacy rows with tags but no source were AI/manual-made) - just refresh the reference data
        db.update_game_tags(game_id, auto_tags=auto, tag_source=src or "ai")
        return False
    disp = pick_display_tags(auto)
    if disp:
        db.update_game_tags(game_id, custom_tags=disp, auto_tags=auto, tag_source="auto")
    else:
        db.update_game_tags(game_id, auto_tags=auto)
    return bool(disp)


def format_for_prompt(g: dict[str, Any], limit: int = 10) -> str:
    auto = g.get("auto_tags") or []
    if not auto:
        return "无"
    return "、".join(f"{r['tag']}({int(round(float(r.get('w', 0)) * 100))}%)" for r in auto[:limit])
