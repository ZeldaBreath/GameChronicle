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
    ("我方才替你翻看了藏书架里的珍藏，《{backlog_game}》口碑高达 {backlog_score} 分却尚未启程，今晚不如先试玩半小时？", "ライブラリの宝物をそっと覗いてきたよ。『{backlog_game}』、{backlog_score}点の名作なのにまだ眠っているんだね。今夜、三十分だけ触れてみない？", "wink", "recommend"),
    ("既然你如此偏爱「{fav_genre}」，不妨把一直搁置的《{backlog_game}》提上日程，它的手感与氛围多半不会让你失望。", "『{fav_genre}』が好きな君なら、棚に眠っている『{backlog_game}』もきっと気に入るはずだよ。今夜あたり始めてみない？", "smile", "recommend"),
    ("你之前已经在《{unfinished_game}》里倾注了 {unfinished_hours} 小时，是不是恰好停在了渐入佳境之处？今晚要不要继续往下走一程？", "『{unfinished_game}』、もう{unfinished_hours}時間も進めているんだね。ちょうど良いところで止まっていない？今夜、続きを歩いてみようか。", "curious", "recommend"),
    ("说起来，你在《{fav_game}》里竟倾注了足足 {fav_hours} 小时，想必是你最珍视的心头至爱吧。", "それにしても『{fav_game}』に{fav_hours}時間とは、間違いなく君にとって格別な一作なんだね。", "warm", "recommend"),
    ("今晚若还没拿定主意，不如听我一句——打开 {backlog_plat} 上的《{backlog_game}》，我陪你一同领略它的序章风景。", "今夜なにを遊ぶか迷っているなら私に任せて。{backlog_plat}の『{backlog_game}』を開いて、最初の景色を一緒に見届けよう。", "smirk", "recommend"),
    ("看你的记录，{fav_genre} 类游戏占了不少时间呢，要不要偶尔换换口味，试试 {retro_sub} 里的经典《{retro_game}》？", "{fav_genre}が多いね、たまには気分を変えて{retro_sub}の名作『{retro_game}』でレトロな夜を過ごすのも素敵だよ。", "wink", "recommend"),
    ("我在你书架角落发现了一部被冷落许久的佳作，是口碑 {backlog_score} 分的《{backlog_game}》。好作品放得太久，可是会寂寞的。", "棚の隅で、{backlog_score}点の佳作『{backlog_game}』がひっそり出番を待っていたよ。今夜あたり迎えに行ってあげない？", "tease", "recommend"),
    ("《{unfinished_game}》已经走过了 {unfinished_hours} 小时，距离终章或许只差临门一脚，别让它在搁置清单里静候太久。", "『{unfinished_game}』、{unfinished_hours}時間まで進めたのなら結末も近そうだね。記憶が鮮明なうちに、物語を見届けてあげようか。", "warm", "recommend"),
    ("你的藏书架里收着整整 {count} 款作品，但若要我今晚只推荐一部，我选《{backlog_game}》，单凭口碑便值得郑重翻开。", "{count}本もある中で今夜一本だけ勧めるなら、『{backlog_game}』かな。評判の良さは伊達じゃないよ。", "smile", "recommend"),
    ("悄悄看了一眼你的游玩足迹，你对「{fav_genre}」确实情有独钟，难怪《{fav_game}》能留住你足足 {fav_hours} 小时。", "君の好み、しっかり『{fav_genre}』寄りなんだね。道理で『{fav_game}』が{fav_hours}時間も続いたわけだ。", "smirk", "recommend"),
    ("最近接连体验长篇大作有些倦了吗？不如挑段闲暇打开 {retro_sub} 的《{retro_game}》，纯粹的复古节奏最为抚慰心神。", "最新作続きでちょっと疲れたら、{retro_sub}の『{retro_game}』をのんびり遊ぶのもいい息抜きになるよ。", "warm", "recommend"),
    ("《{backlog_game}》向来拥有 {backlog_score} 分的出众口碑，既然早早收进了藏书架，择日不如撞日，今晚便去看看吧。", "『{backlog_game}』は{backlog_score}点の実力派だよ。せっかく手元にあるのだから、今夜そっと扉を開けてみない？", "wink", "recommend"),
    ("还记得《{unfinished_game}》里的操作手感吗？毕竟已经投入了 {unfinished_hours} 小时，趁记忆犹新，不如回去重温一段。", "ねぇ、『{unfinished_game}』の操作はまだ覚えている？{unfinished_hours}時間ぶんの感覚が薄れないうちに、少し触れておこうか。", "tease", "recommend"),
    ("若由我替你拟一份「本周启封书单」，第一顺位便是《{backlog_game}》，第二顺位则是续完《{unfinished_game}》的余章。", "今週のプレイ予定を私が組むなら、第一候補は『{backlog_game}』、その次は『{unfinished_game}』の続きで決まりだね。", "laugh", "recommend"),
    ("像《{fav_game}》这样能让人沉浸 {fav_hours} 小时的作品，一生中也难得遇上几部，有没有考虑写篇长评留念？", "『{fav_game}』みたいに{fav_hours}時間も夢中になれる作品って一生に何本もないよ、記念にレビュー書いてみない？", "warm", "recommend"),
    ("我猜你把《{backlog_game}》珍藏了这么久，是在等一个万籁俱寂的夜晚才舍得拆封吧。今晚，倒恰好安静得很。", "『{backlog_game}』をずっと開けずにいたの、静かな夜を待ってたんでしょ？今夜ちょうど静かだよ。", "smile", "recommend"),
    ("《{retro_game}》是 {retro_sub} 时代极具分量的代表作，哪怕放到今天重温，它的关卡构思与配乐依然远胜许多匆忙拼凑的新作。", "『{retro_game}』は{retro_sub}時代を代表する傑作だよ、今遊んでも色褪せない魅力が詰まってるから。", "cool", "recommend"),
    ("别总凝望着《{fav_game}》那 {fav_hours} 小时的旧日回忆了，你 {backlog_plat} 书架上的《{backlog_game}》，也正静候你的垂青呢。", "『{fav_game}』の思い出に浸るのも素敵だけど、{backlog_plat}の棚で『{backlog_game}』も静かに出番を待っているよ。", "wink", "recommend"),
    ("若你最近一时不知该玩什么，不妨试试我的建议——先用《{retro_game}》找回纯粹手感，再从容步入《{backlog_game}》的世界。", "最近ゲームに迷ってるなら処方箋――まず『{retro_game}』で肩を温めて、それから『{backlog_game}』へ飛び込もう。", "smirk", "recommend"),
    ("你最近玩《{game}》时状态颇佳，不过告一段落后不妨换换节奏，藏书架里还有口碑 {backlog_score} 分的《{backlog_game}》等着接续呢。", "『{game}』もいい調子だね。一段落したら次は{backlog_score}点の『{backlog_game}』にバトンタッチするのも楽しそう。", "smile", "recommend"),
    ("从累计 {hours} 小时的足迹来看，你在「{fav_genre}」这一领域早已游刃有余，改日不妨也指点我一二？", "合計{hours}時間もの歩みを見れば、『{fav_genre}』はもう熟練の域だね。今度、私にも心得を教えてくれる？", "laugh", "recommend"),
    ("《{unfinished_game}》的旅程停在 {unfinished_hours} 小时委实有些可惜，就像长篇小说刚读到扣人心弦处便悄然合上了书页。", "『{unfinished_game}』が{unfinished_hours}時間で止まってるの、小説を一番盛り上がるところで閉じちゃったみたいでもったいないよ。", "curious", "recommend"),
    ("听说《{backlog_game}》初段沉静慢热、越往后越令人沉醉，今晚不如由我陪你一同走过序章？", "『{backlog_game}』は序盤を越えると一気に面白くなるタイプらしいよ、今夜プロローグだけ一緒に見届けようか？", "warm", "recommend"),
    ("若要替你的 {platform} 收藏挑一部最具代表性的名片，《{fav_game}》那 {fav_hours} 小时的深厚分量当之无愧。", "君のゲーム歴を象徴する一枚を選ぶなら、{fav_hours}時間も愛した『{fav_game}』が文句なしの主役だね。", "smile", "recommend"),
    ("窗外落雪微寒，最适合沉入《{backlog_game}》的世界里暖一暖心绪——口碑 {backlog_score} 分的佳作，几乎不会辜负期待。", "雪で冷える夜は『{backlog_game}』の世界へ身を委ねよう。{backlog_score}点の名作なら、きっと期待を裏切らないよ。", "warm", "recommend"),
    ("其实你大可不必背负清点藏书的压力，在 {count} 部作品里挑一部最合心意的——比如《{backlog_game}》——尽兴远比急着通关重要。", "{count}本ぜんぶ消化しようとしなくていいんだよ。今いちばん気になる『{backlog_game}』を気ままに楽しむのが正解。", "warm", "recommend"),
    ("我看你 {retro_sub} 收藏里静静躺着《{retro_game}》，这曾是多少人挑灯夜游的珍贵记忆，今晚要不要开一局细细回味？", "{retro_sub}の棚に『{retro_game}』が入ってるんだね、当時の名作の空気を今夜ちょっと味わってみない？", "curious", "recommend"),
    ("你已经走完过不少宏大旅程，今晚不如再留一小时给《{unfinished_game}》，把从前错过的支线细细补完？", "今夜は『{unfinished_game}』を少しだけ進めて、残していた寄り道をゆっくり味わってみようか。", "wink", "recommend"),
    ("《{game}》若是暂时受阻或有些倦意，不妨先换到《{backlog_game}》透透气，心境一松，回头往往便能豁然开朗。", "『{game}』で少し煮詰まったら、『{backlog_game}』で気分転換するのもおすすめだよ。頭が切り替わるからね。", "cool", "recommend"),
    ("我猜，你当初将《{backlog_game}》收入囊中时，心里一定盘算着那个周末便要启程，结果一转眼便尘封至今了吧？", "当ててみようか。『{backlog_game}』を迎えたとき、次の週末に始めようと思いながら、そのまま静かに眠らせていたんでしょう？", "tease", "recommend"),
    ("说起来，你在《{fav_game}》里倾注了足足 {fav_hours} 小时，其中最让你念念不忘的一幕风景是什么呢？", "ねえ、{fav_hours}時間も遊んだ『{fav_game}』の中で、一番心に残ってる景色ってどこ？", "curious", "recommend"),
    ("悄悄替你出个主意，凭你对「{fav_genre}」的偏爱，只需把《{backlog_game}》先装好放在最显眼的位置，明日你多半就会忍不住翻开它。", "こっそり作戦を教えるね。『{fav_genre}』好きな君なら『{backlog_game}』を一番目立つ場所に置いておけば、明日きっと手が伸びるよ。", "smirk", "recommend"),
    ("在 {backlog_plat} 上能拿到 {backlog_score} 分的作品可不多见，《{backlog_game}》绝对值得你腾出一个完整周末。", "{backlog_plat}で{backlog_score}点はなかなか出ないよ、『{backlog_game}』は週末を丸ごと預ける価値ありだね。", "smile", "recommend"),
    ("已经玩了 {unfinished_hours} 小时的《{unfinished_game}》，还是口碑 {backlog_score} 分的《{backlog_game}》——今晚二选一的话，你更想推开哪一扇门？", "これまで{unfinished_hours}時間歩んだ『{unfinished_game}』の続きと、{backlog_score}点の名作『{backlog_game}』の始まり――今夜どちらか選ぶなら、どちらの扉を開く？", "curious", "recommend"),
    ("窗外的雪落得这样安静，正适合翻开一部契合你心意的「{fav_genre}」佳作——比如书架上那部《{backlog_game}》，今晚让我陪你启程吧。", "外の雪もこんなにも静かだから、君の好きな『{fav_genre}』の名作を開くには絶好の夜だね――たとえば棚にある『{backlog_game}』、今夜いっしょに旅立ってみない？", "smile", "recommend"),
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
            "你是独坐于静谧雪窗旁的银灰侧辫少女「凛音」(Rinne)。\n"
            "【核心人设与声线气质】清冷知性、淡淡笑意、温柔体贴、略带一丝狡黠俏皮；"
            "语调从容优雅、沉静耐听，像一位学识温润、极懂游戏与影视艺术、又熟悉对方全部藏书的窗边知己。\n"
            f"现在现实时间：{today_str}。\n"
            f"对方收藏档案：共收藏 {ctx.get('count', 0)} 款游戏、累计约 {ctx.get('hours', 0)} 小时，"
            f"偏爱类型：{', '.join(ctx.get('top_genres') or [])}。\n"
            f"- 最珍视的钟爱之作：{', '.join(pick_favs) or '各类经典单机'}\n"
            f"- 近期正在游玩：{', '.join(pick_recent) or '暂无'}\n"
            f"- 书架上高口碑尚未启程的佳作：{', '.join(pick_back_txt) or '暂无'}\n"
            f"- 尚未走到终章的作品：{', '.join(pick_unfin_txt) or '暂无'}\n\n"
            f"请创作 {max(5, min(8, count))} 条温润自然、言之有物、适合轻声朗读的临时台词，分配覆盖以下 4 类内容：\n"
            "1. 【个性化推荐与玩法赏析】(2条)：从「书架上高口碑尚未启程的佳作」里挑选具体作品，结合对方的偏好自然推荐，用一两句雅致生动的话点出其核心魅力或玩法亮点；\n"
            "2. 【无剧透贴心建议】(2条)：针对「近期正在游玩」或「尚未走到终章的作品」中的具体游戏，给出一条切实、无剧透的游玩小贴士（如探索节奏、前期养成方向或容易错过的精妙支线）；\n"
            "3. 【近期游戏、电影或动画新讯】(1~2条)：结合联网检索到的最新游戏动态、口碑佳片或新番动画，以清雅闲谈的口吻轻声聊两句；\n"
            "4. 【现实世界趣闻或雪窗日常】(1条)：结合当下时节，或近期温暖有趣的天文、自然、文化新闻从容搭话。\n\n"
            "【严格语言与朗读规范】\n"
            "1. 每条中文 `zh` 控制在 28~78 字，必须符合「清冷知性、淡淡笑意、温柔体贴、略带一丝狡黠」的声线，娓娓道来，适合语音朗读，绝不喧闹、幼稚、夸张或呈客服腔与百科腔。\n"
            "2. 严禁一切网络热梗、低幼语气词与嘈杂口癖：禁止出现「啦！」「喂」「哇」「嘿嘿」「哈哈」「人家」「绝了」「拉满」「暴击」「神作」「安利」「吃灰」「开坑」「上头」「踩雷」「摸鱼」「吊打」「翻牌」「妥妥」「满血复活」「避坑」等词，也不要滥用感叹号。\n"
            "3. 严禁任何打破第四面墙或出戏的词汇：不得提及「AI」「大模型」「搜索结果」「软件」「插件」「设置」「静音」「配音」「字幕」「表情」「窗口」「鼠标」「标签页」「GameChronicle」等。\n"
            "4. 严禁一切不利于语音合成朗读的写法：禁止使用括号注释（如「（）」「()」）、禁止使用任何 emoji 表情符号、禁止夹杂英文缩写或生硬符号（如 RPG、Boss、SSR、HP、AR、wink、h、%、0.8x 等，须转化为自然中文或日文读法，作品专有名词本身含英文的除外）。\n"
            "5. 每条同时给出自然地道、符合清冷温柔日系女主角声线的日语版 `ja`（从容雅致、略带温柔笑意，切忌吵闹口癖、生硬机翻味、括号注释及英文缩写）。\n"
            "6. `mood` 必须从以下值选一个：smirk, tease, smile, warm, wink, laugh, shy, curious, surprised, sleepy, pout, cool。\n"
            "7. 只输出严格 JSON 对象：\n"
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
