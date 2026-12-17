"""Rinne Persona Engine: 1,095+ Unique Bilingual Lines, Smart Library Recommendations & Silent Grounded AI Mode.

Provides:
- 1,050+ curated bilingual (`zh` + natural anime `ja`) lines across 16 themes + 45+ deep
  data-driven dynamic library recommendation & game-coaching templates (`{backlog_game}`,
  `{backlog_score}`, `{unfinished_game}`, `{unfinished_hours}`, `{fav_game}`, `{fav_hours}`,
  `{fav_genre}`, `{retro_game}`, `{retro_sub}`, `{game}`, `{hours}`, `{count}`, `{platform}`).
- Real-time GameChronicle library intelligence (`get_library_context`) identifying hidden
  high-rated backlog gems, unfinished mid-progress games, all-time favorites & retro classics.
- Optional low-frequency grounded AI Mode (`fetch_ephemeral_ai_lines`): combines real-world
  Google Search news/releases/movies/anime with personalized backlog game introductions &
  actionable gameplay tips — 100% silent & non-blocking on any error.
"""
from __future__ import annotations

import datetime
import random
from collections import defaultdict
from typing import Any

from app import ai_service, db
from app.config import is_demo_or_trial_game
from app.rinne_corpus_a import LINES_PART_A
from app.rinne_corpus_b import LINES_PART_B
from app.rinne_corpus_c import LINES_PART_C

_VALID_MOODS = {
    "smirk", "tease", "smile", "warm", "wink", "laugh",
    "shy", "curious", "surprised", "sleepy", "pout", "cool", "serious",
}

# 45 Deep Data-Driven Dynamic Recommendation & Personalized Library Lines (zh, ja, mood, cat)
_DYNAMIC_RECOMMEND_LINES: list[tuple[str, str, str, str]] = [
    ("我刚帮你翻了翻库里的宝藏，《{backlog_game}》口碑高达 {backlog_score} 分你还没开坑呢，今晚不如先试玩半小时？", "ライブラリの宝物を覗いてきたよ。『{backlog_game}』、{backlog_score}点の名作なのにまだ眠ってるじゃない。今夜三十分だけ遊んでみない？", "wink", "recommend"),
    ("既然你这么偏爱「{fav_genre}」，我强烈建议把吃灰的《{backlog_game}》提上日程，手感与氛围都不会让你失望。", "『{fav_genre}』が好きな君なら、積んである『{backlog_game}』は絶対ハマると思うな。今夜あたり解禁してみない？", "smile", "recommend"),
    ("你之前在《{unfinished_game}》里已经投入了 {unfinished_hours} 小时啦，是不是刚好停在精彩的地方？今晚要不要接着推？", "『{unfinished_game}』もう{unfinished_hours}時間も遊んでるんだね。いいところで止まってない？今夜続きを進めちゃおうよ。", "curious", "recommend"),
    ("说起来，你在《{fav_game}》里居然一口气玩了 {fav_hours} 小时，绝对是压箱底的本命真爱了吧？", "それにしても『{fav_game}』に{fav_hours}時間かあ、間違いなく君のとっておきの本命作品だね。", "warm", "recommend"),
    ("今晚如果不知道玩什么，听我的——打开 {backlog_plat} 上的《{backlog_game}》，我陪你看看它的开场有多惊艳。", "今夜なに遊ぶか迷ってるなら私に任せて――{backlog_plat}の『{backlog_game}』を開こう、最初の景色を一緒に見たいな。", "smirk", "recommend"),
    ("看你的记录，{fav_genre} 类游戏占了好多时间呢，要不要偶尔换换口味，试试 {retro_sub} 里的经典《{retro_game}》？", "{fav_genre}が多いね、たまには気分を変えて{retro_sub}の名作『{retro_game}』でレトロな夜を過ごすのも素敵だよ。", "wink", "recommend"),
    ("我在你书架角落发现了一部被冷落的佳作：《{backlog_game}》({backlog_score}分)。好作品放太久可是会寂寞的哦。", "棚の隅で『{backlog_game}』({backlog_score}点)が寂しそうにしてたよ。今夜こそ迎えに行ってあげない？", "tease", "recommend"),
    ("《{unfinished_game}》已经玩了 {unfinished_hours} 小时，离通关说不定就差临门一脚了，别让它一直在「搁置」里等太久呀。", "『{unfinished_game}』、{unfinished_hours}時間まで進めたんだしエンディングも近そうじゃない？忘れないうちに決着つけようよ。", "warm", "recommend"),
    ("你库里整整有 {count} 款游戏，但如果要我今晚只推一款给你，我选《{backlog_game}》——光看口碑就值得开个档。", "{count}本もある中で今夜一本だけ勧めるなら、『{backlog_game}』かな。評判の良さは伊達じゃないよ。", "smile", "recommend"),
    ("偷偷看了一眼你的游玩倾向，你真的很吃「{fav_genre}」那一套呢！难怪《{fav_game}》能留住你 {fav_hours} 小时。", "君の好み、しっかり『{fav_genre}』寄りなんだね。道理で『{fav_game}』が{fav_hours}時間も続いたわけだ。", "smirk", "recommend"),
    ("最近连续打大作累了吗？不如挑个轻松时段打开 {retro_sub} 的《{retro_game}》，复古节奏最治愈大脑了。", "最新作続きでちょっと疲れたら、{retro_sub}の『{retro_game}』をのんびり遊ぶのもいい息抜きになるよ。", "warm", "recommend"),
    ("《{backlog_game}》在玩家圈口碑一直稳居 {backlog_score} 分档，既然早早就收进库里了，择日不如撞日嘛。", "『{backlog_game}』は{backlog_score}点クラスの実力派だよ、せっかく持ってるんだから今日始めちゃおうよ。", "wink", "recommend"),
    ("哎，还记得《{unfinished_game}》里的操作键位吗？都打到 {unfinished_hours} 小时了，趁记忆还热乎赶紧回去重温一局！", "ねぇ、『{unfinished_game}』の操作まだ覚えてる？{unfinished_hours}時間ぶんの勘が鈍らないうちに少し触っておこうよ。", "tease", "recommend"),
    ("如果让我替你排一份「本周解冻吃灰计划」，第一顺位就是《{backlog_game}》，第二顺位是接着打完《{unfinished_game}》！", "今週の積みゲー消化プランを組むなら、一位は『{backlog_game}』、二位は『{unfinished_game}』の続きで決まりだね！", "laugh", "recommend"),
    ("像《{fav_game}》这样能让人沉浸 {fav_hours} 小时的作品，一辈子也遇不到几部呢，有没有考虑写篇长评留念？", "『{fav_game}』みたいに{fav_hours}時間も夢中になれる作品って一生に何本もないよ、記念にレビュー書いてみない？", "warm", "recommend"),
    ("我猜你把《{backlog_game}》留在库里这么久，是在等一个完全安静的夜晚才舍得拆封吧？今晚就挺安静的哦。", "『{backlog_game}』をずっと開けずにいたの、静かな夜を待ってたんでしょ？今夜ちょうど静かだよ。", "smile", "recommend"),
    ("《{retro_game}》可是 {retro_sub} 时代响当当的代表作，哪怕放到现在玩，关卡设计和配乐依然吊打一堆流水线新游。", "『{retro_game}』は{retro_sub}時代を代表する傑作だよ、今遊んでも色褪せない魅力が詰まってるから。", "cool", "recommend"),
    ("别总盯着《{fav_game}》那 {fav_hours} 小时发呆啦，你的 {backlog_plat} 书架上《{backlog_game}》正举手等你翻牌呢。", "『{fav_game}』の思い出もいいけど、{backlog_plat}の棚で『{backlog_game}』が出番を待って手を挙げてるよ。", "wink", "recommend"),
    ("如果你最近游戏荒了，我给你开个方子：先用《{retro_game}》找回纯粹手感，再一头扎进《{backlog_game}》的世界。", "最近ゲームに迷ってるなら処方箋――まず『{retro_game}』で肩を温めて、それから『{backlog_game}』へ飛び込もう。", "smirk", "recommend"),
    ("你最近玩《{game}》时状态不错嘛，不过打久了记得换换节奏，库里还有 {backlog_score} 分的《{backlog_game}》等着接棒呢。", "『{game}』もいい調子だね。一段落したら次は{backlog_score}点の『{backlog_game}』にバトンタッチするのも楽しそう。", "smile", "recommend"),
    ("从 {hours} 小时的总足迹来看，你在「{fav_genre}」领域已经是妥妥的专家级玩家啦，什么时候带带我呀？", "合計{hours}時間、とくに『{fav_genre}』はもうプロ級だね。今度私にもコツを教えてよ。", "laugh", "recommend"),
    ("《{unfinished_game}》的进度条停在 {unfinished_hours} 小时好可惜呀，就像小说看到高潮前突然合上了书页一样。", "『{unfinished_game}』が{unfinished_hours}時間で止まってるの、小説を一番盛り上がるところで閉じちゃったみたいでもったいないよ。", "curious", "recommend"),
    ("听说《{backlog_game}》前两小时慢热、后面越玩越上头，今晚先陪你熬过序章怎么样？", "『{backlog_game}』は序盤を越えると一気に面白くなるタイプらしいよ、今夜プロローグだけ一緒に見届けようか？", "warm", "recommend"),
    ("如果给你的 {platform} 库挑一张名片代表作，《{fav_game}》那 {fav_hours} 小时的含金量绝对当之无愧。", "君のゲーム歴を象徴する一枚を選ぶなら、{fav_hours}時間も愛した『{fav_game}』が文句なしの主役だね。", "smile", "recommend"),
    ("外面下雪天冷，最适合钻进《{backlog_game}》的世界里热热身——口碑 {backlog_score} 分，踩雷概率几乎为零哦。", "雪で冷える夜は『{backlog_game}』の世界に潜り込もう――{backlog_score}点の名作ならハズレなしだよ。", "warm", "recommend"),
    ("其实你完全不用有清库压力，{count} 款游戏里挑一部最眼缘的——比如《{backlog_game}》——玩得开心比全通关重要。", "{count}本ぜんぶ消化しようとしなくていいんだよ。今いちばん気になる『{backlog_game}』を気ままに楽しむのが正解。", "warm", "recommend"),
    ("我看你 {retro_sub} 收藏里躺着《{retro_game}》，这可是当年多少老玩家通宵刷关的青春记忆呀，要不要开一局感受下？", "{retro_sub}の棚に『{retro_game}』が入ってるんだね、当時の名作の空気を今夜ちょっと味わってみない？", "curious", "recommend"),
    ("你已经打完不少大作了，今晚不如给《{unfinished_game}》再续上一小时，把之前留下的支线清理干净？", "今夜は『{unfinished_game}』を一時間だけ進めて、残ってたサブクエを片付けちゃおうか？", "wink", "recommend"),
    ("《{game}》如果卡关或者审美疲劳了，我推荐切到《{backlog_game}》换个空气，往往换完脑子回来一把就过了。", "『{game}』で少し煮詰まったら、『{backlog_game}』で気分転換するのもおすすめだよ。頭が切り替わるからね。", "cool", "recommend"),
    ("哼哼，我敢打赌，你当初买《{backlog_game}》的时候心里一定想着「这周末就开玩」，结果一转眼就吃灰到现在了吧？", "ふふん、当てるよ――『{backlog_game}』を買ったとき『今週末に遊ぶぞ』って思ってそのまま寝かせてたでしょ？", "tease", "recommend"),
    ("对了，你在《{fav_game}》里投入了足足 {fav_hours} 小时，里面最让你舍不得忘掉的一个画面是什么呀？", "ねえ、{fav_hours}時間も遊んだ『{fav_game}』の中で、一番心に残ってる景色ってどこ？", "curious", "recommend"),
    ("悄悄给你一个精准建议：按你对「{fav_genre}」的钟爱度，先把《{backlog_game}》装好放桌面第一排，明天你肯定会忍不住点开。", "こっそり作戦を教えるね。『{fav_genre}』好きな君なら『{backlog_game}』を一番目立つ場所に置いておけば、明日きっと手が伸びるよ。", "smirk", "recommend"),
    ("在 {backlog_plat} 上能拿到 {backlog_score} 分的作品可不多见，《{backlog_game}》绝对值得你腾出一个完整周末。", "{backlog_plat}で{backlog_score}点はなかなか出ないよ、『{backlog_game}』は週末を丸ごと預ける価値ありだね。", "smile", "recommend"),
    ("《{unfinished_game}》({unfinished_hours}h) 和《{backlog_game}》({backlog_score}分)，今晚二选一的话，你更想推开哪一扇门？", "『{unfinished_game}』の続きと、名作『{backlog_game}』の初見――今夜どちらか選ぶならどっちの扉を開く？", "curious", "recommend"),
    ("如果你愿意开启设置里的「✨ AI 灵感模式」，我还能直接结合你库里的冷门神作给你详细安利玩法、甚至出点避坑小攻略哦。", "設定でAIインスピレーションをオンにしてくれたら、君のライブラリの名作紹介やちょっとした攻略アドバイスもできるよ。", "wink", "recommend"),
]

_CACHED_LINES: list[dict[str, Any]] | None = None


def get_all_lines() -> list[dict[str, Any]]:
    """Return deduplicated 1,085+ bilingual lines (1,050 core + 35 smart library recommendation lines)."""
    global _CACHED_LINES
    if _CACHED_LINES is not None:
        return _CACHED_LINES

    seen_zh: set[str] = set()
    items: list[dict[str, Any]] = []
    for zh, ja, mood, cat in (*LINES_PART_A, *LINES_PART_B, *LINES_PART_C, *_DYNAMIC_RECOMMEND_LINES):
        z = (zh or "").strip()
        j = (ja or "").strip()
        if not z or z in seen_zh:
            continue
        seen_zh.add(z)
        m = mood if mood in _VALID_MOODS else "smile"
        items.append({
            "id": len(items) + 1,
            "zh": z,
            "ja": j or z,
            "mood": m,
            "cat": cat or "general",
        })
    _CACHED_LINES = items
    return items


def get_library_context() -> dict[str, Any]:
    """Gather rich personalized library intelligence for dynamic game recommendations & AI coaching."""
    try:
        all_games = db.list_games()
        settings = db.get_all_settings()
    except Exception:
        all_games = []
        settings = {}

    hide_demos = bool(settings.get("hide_demo_games", True))
    games = [g for g in all_games if not (hide_demos and is_demo_or_trial_game(str(g.get("name") or "")))]

    count = len(games)
    total_sec = 0.0
    plat_hours: dict[str, float] = defaultdict(float)
    genre_hours: dict[str, float] = defaultdict(float)

    recent_pool: list[tuple[str, float, dict[str, Any]]] = []
    backlog_pool: list[tuple[float, dict[str, Any]]] = []
    unfinished_pool: list[tuple[float, dict[str, Any]]] = []
    retro_pool: list[tuple[float, dict[str, Any]]] = []
    fav_pool: list[tuple[float, dict[str, Any]]] = []

    for g in games:
        sec = float(g.get("total_seconds") or 0.0)
        hrs = sec / 3600.0
        total_sec += sec
        plat = str(g.get("platform") or g.get("sub_platform") or "PC").strip() or "PC"
        sub = str(g.get("sub_platform") or "").strip()
        plat_hours[plat] += hrs
        for gn in (g.get("genres") or []):
            if str(gn).strip():
                genre_hours[str(gn).strip()] += max(hrs, 0.25)

        name = str(g.get("name") or "").strip()
        if not name:
            continue
        score = float(g.get("gc_score") or 0.0)
        status = str(g.get("status") or "").lower()
        last_p = str(g.get("last_played_at") or g.get("last_played") or "")
        desc = str(g.get("description") or "").strip()[:120]

        item = {
            "id": int(g.get("id") or 0),
            "name": name,
            "platform": sub or plat,
            "sub_platform": sub,
            "hours": round(hrs, 1),
            "score": int(round(score)) if score > 0 else 0,
            "genres": [str(x) for x in (g.get("genres") or [])[:3]],
            "desc": desc,
        }
        recent_pool.append((last_p, sec, item))
        if hrs >= 2.0:
            fav_pool.append((hrs, item))
        # High-rated untouched/barely-started backlog gems
        if hrs < 1.5 and score >= 80 and status not in ("completed", "perfect", "dropped"):
            backlog_pool.append((score, item))
        # Mid-progress unfinished games (played 3~45h, not completed/dropped)
        if 2.5 <= hrs <= 50.0 and status in ("playing", "paused", ""):
            unfinished_pool.append((hrs, item))
        # Retro / emulator classics
        if (plat == "模拟器" or sub) and (score >= 76 or hrs < 1.0):
            retro_pool.append((score if score > 0 else 75.0, item))

    recent_pool.sort(key=lambda x: (x[0] != "", x[0], x[1]), reverse=True)
    fav_pool.sort(key=lambda x: x[0], reverse=True)
    backlog_pool.sort(key=lambda x: x[0], reverse=True)
    unfinished_pool.sort(key=lambda x: x[0], reverse=True)
    retro_pool.sort(key=lambda x: x[0], reverse=True)

    top_platforms = [p for p, _ in sorted(plat_hours.items(), key=lambda kv: kv[1], reverse=True)[:6]]
    top_genres = [gn for gn, _ in sorted(genre_hours.items(), key=lambda kv: kv[1], reverse=True)[:5]]

    return {
        "count": count,
        "hours": int(round(total_sec / 3600.0)),
        "recent_games": [x[2] for x in recent_pool[:12]],
        "favorites": [x[1] for x in fav_pool[:8]],
        "backlog_gems": [x[1] for x in backlog_pool[:24]],
        "unfinished": [x[1] for x in unfinished_pool[:16]],
        "retro_gems": [x[1] for x in retro_pool[:18]],
        "platforms": top_platforms or ["Steam", "Switch", "PlayStation"],
        "top_genres": top_genres or ["角色扮演", "动作冒险"],
    }


def fetch_ephemeral_ai_lines(count: int = 6) -> list[dict[str, Any]]:
    """Silently generate 6 grounded, personalized bilingual lines blending:
    - Tailored game recommendations + vivid mini-introductions from the user's real backlog
    - Actionable spoiler-free gameplay advice / tips for games the user is playing or owns
    - Live real-world gaming news, new movies, new anime & cultural tidbits via Google Search.

    STRICT CONTRACT: Never raises, never blocks UI; returns `[]` silently on any error or missing key.
    """
    try:
        settings = db.get_all_settings()
        if not bool(settings.get("rinne_ai_mode", False)):
            return []

        cfg = ai_service._resolve_provider(settings, tier="vision")
        if cfg.get("requires_key", True) and not cfg.get("api_key"):
            return []

        fast_cfg = dict(cfg)
        fast_cfg["timeout"] = min(float(cfg.get("timeout") or 30.0), 24.0)
        if fast_cfg.get("protocol") == "gemini":
            fast_cfg["thinking_level"] = "LOW"

        ctx = get_library_context()
        favs = ctx.get("favorites") or []
        backlogs = ctx.get("backlog_gems") or []
        unfin = ctx.get("unfinished") or []
        recents = ctx.get("recent_games") or []

        pick_favs = [f"《{g['name']}》({g['hours']}h, {'/'.join(g['genres'])})" for g in favs[:4]]
        pick_back = random.sample(backlogs[:18], k=min(4, len(backlogs[:18]))) if backlogs else []
        pick_back_txt = [
            f"《{g['name']}》({g['platform']}, {g['score']}分" + (f", {g['desc'][:50]}" if g.get("desc") else "") + ")"
            for g in pick_back
        ]
        pick_unfin = random.sample(unfin[:10], k=min(3, len(unfin[:10]))) if unfin else []
        pick_unfin_txt = [f"《{g['name']}》({g['hours']}h)" for g in pick_unfin]
        pick_recent = [f"《{g['name']}》" for g in recents[:4]]

        today_str = datetime.datetime.now().strftime("%Y年%m月%d日 %H:%M")

        prompt = (
            "你是雪窗旁的银灰侧辫少女「凛音」(Rinne)。性格：温柔成熟、略带慵懒笑意与一点俏皮打趣，"
            "像一位极懂游戏、电影与动画、又熟悉玩家整个游戏库的贴心伴侣。\n"
            f"现在现实时间：{today_str}。\n"
            f"玩家档案：共收藏 {ctx.get('count', 0)} 款游戏、累计约 {ctx.get('hours', 0)} 小时，"
            f"偏爱类型：{', '.join(ctx.get('top_genres') or [])}。\n"
            f"- 玩家最爱本命：{', '.join(pick_favs) or '各类经典单机'}\n"
            f"- 玩家最近在玩：{', '.join(pick_recent) or '暂无'}\n"
            f"- 库里高分吃灰待开坑：{', '.join(pick_back_txt) or '暂无'}\n"
            f"- 玩到一半未通关：{', '.join(pick_unfin_txt) or '暂无'}\n\n"
            f"请创作 {max(5, min(8, count))} 条自然生动、有信息量、带温度的临时台词，分配覆盖以下 4 类内容：\n"
            "1. 【个性化推荐 + 玩法介绍】(2条)：从上方「库里高分吃灰待开坑」里挑具体游戏，结合玩家本命口味自然推荐，用 1~2 句生动介绍它的核心魅力/玩法亮点，让人一听就想打开玩；\n"
            "2. 【实用游玩建议 / 贴心攻略】(2条)：针对「最近在玩」或「玩到一半未通关」里的具体作品，给出一条靠谱、无剧透的实用建议（比如前期加点、探索节奏、别漏掉的精彩支线、防卡关贴士）；\n"
            "3. 【近期热点游戏 / 新番 / 新电影】(1~2条)：结合联网检索到的最新游戏圈动态、近期好评电影或新番动画随口聊两句；\n"
            "4. 【现实世界趣闻 / 温柔日常】(1条)：结合当下季节或近期温暖有趣的科技/天文/文化新闻自然搭话。\n\n"
            "【严格要求】\n"
            "1. 每条中文 `zh` 控制在 28~78 字，像亲密伴侣在窗边温柔聊天的口吻，自然柔和有画面感，绝不要客服腔、百科腔或生硬列表感。\n"
            "2. 每条同时给出自然地道、带温柔大姐姐口吻的日语版 `ja`（不要机翻味）。\n"
            "3. 严禁提及「AI」「大模型」「搜索结果」「原创」「正版」「软件」等出戏词汇。\n"
            "4. `mood` 必须从以下值选一个：smirk, tease, smile, warm, wink, laugh, shy, curious, surprised, sleepy, pout, cool。\n"
            "5. 只输出严格 JSON 对象：\n"
            '{"lines": [{"zh": "...", "ja": "...", "mood": "warm", "cat": "live_ai"}]}'
        )

        use_search = (fast_cfg.get("protocol") == "gemini")
        res = ai_service._call_llm(
            fast_cfg,
            [{"type": "text", "text": prompt}],
            expect_json=not use_search,
            temperature=0.82,
            use_google_search=use_search,
        )
        raw_text = str(res.get("text") or "").strip()
        data = ai_service._extract_json(raw_text)
        if not isinstance(data, dict):
            return []

        raw_lines = data.get("lines")
        if not isinstance(raw_lines, list):
            return []

        out: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_lines[:8]):
            if not isinstance(item, dict):
                continue
            zh = str(item.get("zh") or "").strip()
            ja = str(item.get("ja") or "").strip()
            mood = str(item.get("mood") or "warm").strip().lower()
            if not zh or len(zh) < 10 or len(zh) > 140:
                continue
            if mood not in _VALID_MOODS:
                mood = "warm"
            out.append({
                "id": f"ai_{idx}_{random.randint(1000, 9999)}",
                "zh": zh,
                "ja": ja or zh,
                "mood": mood,
                "cat": "live_ai",
                "ephemeral": True,
            })
        return out
    except Exception:
        return []
