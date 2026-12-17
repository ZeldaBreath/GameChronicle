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
import re
import sys
import threading
import time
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

# 35 Deep Data-Driven Dynamic Recommendation & Personalized Library Lines (zh, ja, mood, cat)
_DYNAMIC_RECOMMEND_LINES: list[tuple[str, str, str, str]] = [
    ("我刚才帮你翻了下游戏库，《{backlog_game}》评分都有 {backlog_score} 分了你还没开玩呢，今晚要不先试半小时？", "さっきライブラリを覗いてみたんだけど、『{backlog_game}』って{backlog_score}点もあるのにまだ遊んでないんだね。今夜、三十分だけ試してみない？", "wink", "recommend"),
    ("你平时这么喜欢「{fav_genre}」，一直放着的《{backlog_game}》真该玩玩看了，手感和氛围大概率很合你胃口。", "『{fav_genre}』が好きなんだし、ずっと置きっぱなしの『{backlog_game}』も絶対ハマると思うよ。今夜あたり始めてみない？", "smile", "recommend"),
    ("你《{unfinished_game}》都已经玩了 {unfinished_hours} 小时了，是不是正好停在最精彩的地方？今晚要不要接着打一会儿？", "『{unfinished_game}』、もう{unfinished_hours}時間も遊んでるんだね。ちょうど面白くなるところで止まってない？今夜、続きやってみようか。", "curious", "recommend"),
    ("说起来，你在《{fav_game}》里居然玩了整整 {fav_hours} 小时，看来是真的特别喜欢这款吧。", "それにしても『{fav_game}』を{fav_hours}時間も遊んでるなんて、よっぽどお気に入りなんだね。", "warm", "recommend"),
    ("今晚要是还没想好要玩什么，就听我的吧，打开 {backlog_plat} 上的《{backlog_game}》，我陪你一起把开头玩过去。", "今夜なに遊ぶか迷ってるなら、私に任せてよ。{backlog_plat}の『{backlog_game}』を開いて、とりあえず最初だけ一緒に遊んでみよう。", "smirk", "recommend"),
    ("看你的记录，{fav_genre} 游戏玩得挺多的嘛，偶尔也换换口味？打开 {retro_sub} 玩玩《{retro_game}》也挺不错的。", "{fav_genre}ばっかり遊んでるね。たまには気分転換に、{retro_sub}の『{retro_game}』みたいな懐かしの名作を遊ぶのもいいんじゃない？", "wink", "recommend"),
    ("我在你库里翻到一个放了好久的高分游戏，{backlog_score} 分的《{backlog_game}》。这么好的游戏一直晾在那儿，多可惜呀。", "ライブラリの隅っこに、{backlog_score}点の『{backlog_game}』がずっと置きっぱなしだったよ。そろそろ遊んであげなよ。", "tease", "recommend"),
    ("《{unfinished_game}》都玩到 {unfinished_hours} 小时了，说不定离通关就差那么一点，趁着还记得剧情赶紧打完吧。", "『{unfinished_game}』、もう{unfinished_hours}時間まで進めたならクリアも近そうじゃない？ストーリー覚えてるうちに最後までやっちゃおうよ。", "warm", "recommend"),
    ("你库里居然存着 {count} 款游戏，不过今晚让我只挑一个推荐的话，我选《{backlog_game}》，口碑这么稳肯定不会出错。", "{count}本もある中で今夜一本だけ選ぶなら、『{backlog_game}』かな。みんな評価高いし、外さないと思うよ。", "smile", "recommend"),
    ("我刚才偷偷瞄了眼你的记录，你是真的超爱「{fav_genre}」啊，难怪《{fav_game}》能让你玩上 {fav_hours} 小时。", "さっき履歴ちらっと見ちゃったけど、ほんとに『{fav_genre}』好きなんだね。そりゃ『{fav_game}』も{fav_hours}時間やっちゃうわけだ。", "smirk", "recommend"),
    ("最近连着玩大作有点累了吧？抽空打开 {retro_sub} 玩玩《{retro_game}》，节奏轻快不费脑子，正好放松一下。", "最近大作ばっかりでちょっと疲れた？そういう時は、{retro_sub}の『{retro_game}』でのんびり遊ぶといい息抜きになるよ。", "warm", "recommend"),
    ("《{backlog_game}》可是有 {backlog_score} 分的好评呢，反正都买在库里了，别挑日子了，今晚就打开玩玩看吧。", "『{backlog_game}』って{backlog_score}点もあるんだよ？せっかく持ってるんだし、思い切って今夜始めてみない？", "wink", "recommend"),
    ("你还记得《{unfinished_game}》的按键怎么按吗？都玩了 {unfinished_hours} 小时了，趁着还没忘光，回去打一局找找手感？", "ねえ、『{unfinished_game}』の操作、まだ覚えてる？せっかく{unfinished_hours}時間分覚えたんだし、忘れないうちにちょっと触っとこうよ。", "tease", "recommend"),
    ("要是让我帮你排一下这周的游玩计划，第一个肯定是先开《{backlog_game}》，接着就把《{unfinished_game}》剩下的部分补完。", "今週のゲーム予定を私が決めてあげるなら、まず『{backlog_game}』を始めて、そのあと『{unfinished_game}』の続きを片付けるコースだね。", "laugh", "recommend"),
    ("像《{fav_game}》这样能让你一口气玩 {fav_hours} 小时的游戏，一辈子也碰不上几个吧，要不要写段感想留个纪念？", "『{fav_game}』みたいに{fav_hours}時間も夢中になれるゲームって、そうそう出会えないよね。記念に感想でも書いとく？", "warm", "recommend"),
    ("我猜你把《{backlog_game}》留了这么久，是在等一个没人打扰的安静晚上吧。巧了，今晚就挺安静的。", "『{backlog_game}』をずっと取っておいたのって、ゆっくり遊べる静かな夜を待ってたんでしょ？今夜、ちょうどいい感じに静かだよ。", "smile", "recommend"),
    ("《{retro_game}》在 {retro_sub} 那个年代可是响当当的代表作，哪怕放到现在玩，关卡设计和音乐也照样比不少新游戏耐打。", "『{retro_game}』って{retro_sub}時代を代表する名作だよね。今遊び直してもステージ構成とか音楽とか、全然古臭くないんだよ。", "cool", "recommend"),
    ("别光盯着《{fav_game}》那 {fav_hours} 小时的记录发呆了，你 {backlog_plat} 上还有《{backlog_game}》等着你玩呢。", "『{fav_game}』の思い出に浸るのもいいけど、{backlog_plat}にある『{backlog_game}』もそろそろ遊んであげなよ。", "wink", "recommend"),
    ("最近要是实在不知道玩什么，听我的准没错，先拿《{retro_game}》热热手，然后再去开《{backlog_game}》。", "最近なに遊ぶか迷ってるなら、まずは『{retro_game}』で軽くウォーミングアップして、その流れで『{backlog_game}』いっちゃおうよ。", "smirk", "recommend"),
    ("你最近玩《{game}》挺顺手的嘛，等打完这段可以换换节奏，库里还有 {backlog_score} 分的《{backlog_game}》等着接班呢。", "『{game}』いい調子だね。ひと段落したら、次は{backlog_score}点の『{backlog_game}』にバトンタッチするのも楽しそうだよ。", "smile", "recommend"),
    ("你都玩了整整 {hours} 小时了，「{fav_genre}」这种类型对你来说早就是小菜一碟了吧，改天也教教我呗？", "もう合計{hours}時間も遊んでるんだし、『{fav_genre}』はすっかりベテランだよね。今度私にもコツ教えてよ。", "laugh", "recommend"),
    ("《{unfinished_game}》停在 {unfinished_hours} 小时真的有点可惜，就跟小说刚看到最精彩的地方突然合上一样，你不心痒吗？", "『{unfinished_game}』が{unfinished_hours}時間で止まってるの、小説の一番面白いところで閉じちゃったみたいで気にならない？", "curious", "recommend"),
    ("听说《{backlog_game}》前面有点慢热，撑过去之后就特别好玩，今晚我陪你一起把开头打完怎么样？", "『{backlog_game}』って、序盤を乗り越えると一気に面白くなるらしいよ。今夜とりあえずプロローグだけ一緒にやってみない？", "warm", "recommend"),
    ("要是给你的 {platform} 游戏库挑一个最有代表性的，《{fav_game}》那 {fav_hours} 小时的时长摆在这儿，肯定就是它了。", "君のゲーム歴で一番の代表作を選ぶなら、やっぱり{fav_hours}時間も遊んだ『{fav_game}』で決まりだよね。", "smile", "recommend"),
    ("外面下着雪怪冷的，正适合窝在屋里玩《{backlog_game}》呢，{backlog_score} 分的好评，玩起来肯定不会让你失望。", "外は雪で寒いし、今夜はあったかい部屋で『{backlog_game}』でもやろうよ。{backlog_score}点もあるんだし、ハズレはないって。", "warm", "recommend"),
    ("其实你根本不用想着把 {count} 款游戏全清完，挑个眼下最想玩的，比如《{backlog_game}》，玩得开心比赶着通关重要多了。", "{count}本ぜんぶ消化しようとしなくていいんだよ。今いちばん気になる『{backlog_game}』をマイペースに遊ぶのが一番。", "warm", "recommend"),
    ("我看到你 {retro_sub} 里还存着《{retro_game}》呢，当年多少人熬夜通宵就为了它，今晚要不要开一局重温一下？", "{retro_sub}の中に『{retro_game}』が入ってるんだね。昔みんな夜更かしして遊んだ名作だよ、今夜ちょっとやってみない？", "curious", "recommend"),
    ("你都已经通关过那么多大作了，今晚要不再分一小时给《{unfinished_game}》，把之前漏掉的支线顺手清一清？", "今夜は『{unfinished_game}』を一時間くらい進めて、やり残してた寄り道でものんびり片付けようか。", "wink", "recommend"),
    ("要是《{game}》正好卡关或者玩累了，可以先换《{backlog_game}》透透气，脑子放轻松了，回头说不定一把就过了。", "『{game}』でちょっと詰まったり疲れたりしたら、『{backlog_game}』で気分転換するのもアリだよ。頭が切り替わると意外とあっさり抜けられたりするしね。", "cool", "recommend"),
    ("让我猜猜，你当初买《{backlog_game}》的时候，肯定想着那个周末就开玩，结果一转眼放到现在了吧？", "当ててあげようか。『{backlog_game}』を買ったとき、次の週末に始めようって思ってたのに、気づいたらそのままになっちゃったんでしょ？", "tease", "recommend"),
    ("说起来，《{fav_game}》你都玩了 {fav_hours} 小时了，里面最让你记到现在的是哪个画面啊？", "ねえ、{fav_hours}時間も遊んだ『{fav_game}』の中で、一番覚えてるシーンってどこ？", "curious", "recommend"),
    ("偷偷给你出个主意，就凭你这么喜欢「{fav_genre}」，你先把《{backlog_game}》装好放在最显眼的地方，明天肯定忍不住点开。", "こっそり作戦を教えてあげるね。『{fav_genre}』好きなんだし、『{backlog_game}』を一番目立つとこに置いとけば、明日きっと手が伸びるよ。", "smirk", "recommend"),
    ("在 {backlog_plat} 上能拿到 {backlog_score} 分的游戏可不多见，《{backlog_game}》绝对值得你专门腾出一个周末来好好玩。", "{backlog_plat}で{backlog_score}点ってなかなかないよ。『{backlog_game}』は週末まるごと使う価値ありだね。", "smile", "recommend"),
    ("已经玩了 {unfinished_hours} 小时的《{unfinished_game}》，还是评分 {backlog_score} 分的《{backlog_game}》，今晚二选一的话，你更想玩哪个？", "{unfinished_hours}時間進めた『{unfinished_game}』の続きと、{backlog_score}点の『{backlog_game}』を新しく始めるの、今夜どっちにする？", "curious", "recommend"),
    ("窗外下雪这么安静，正好适合挑个你爱的「{fav_genre}」慢慢玩，比如库里那款《{backlog_game}》，今晚我陪你一起开玩吧。", "外の雪も静かだし、好きな『{fav_genre}』をのんびり遊ぶのにちょうどいい夜だね。ライブラリにある『{backlog_game}』、今夜一緒に始めない？", "smile", "recommend"),
]

_CACHED_LINES: list[dict[str, Any]] | None = None
_LIB_CTX_LOCK = threading.Lock()
_LIB_CTX_CACHE: dict[str, Any] | None = None
_LIB_CTX_TS: float = 0.0
_LIB_CTX_TTL: float = 45.0


def invalidate_library_context() -> None:
    """Clear the cached library context (and live voice-expiry DB snapshot) so the next call refreshes immediately."""
    global _LIB_CTX_CACHE, _LIB_CTX_TS
    with _LIB_CTX_LOCK:
        _LIB_CTX_CACHE = None
        _LIB_CTX_TS = 0.0
    baker_mod = sys.modules.get("app.rinne_voice_baker")
    if baker_mod is not None and hasattr(baker_mod, "invalidate_live_db_snapshot"):
        try:
            baker_mod.invalidate_live_db_snapshot()
        except Exception:
            pass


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


def get_library_context(force: bool = False) -> dict[str, Any]:
    """Gather rich personalized library intelligence for dynamic game recommendations & AI coaching.

    Cached for 45 seconds under a thread lock so `/api/rinne/state` responds in < 5 ms instead of
    rescanning 1,700+ games from SQLite on every companion open or page reload.
    """
    global _LIB_CTX_CACHE, _LIB_CTX_TS
    now = time.monotonic()
    if not force:
        with _LIB_CTX_LOCK:
            if _LIB_CTX_CACHE is not None and (now - _LIB_CTX_TS) < _LIB_CTX_TTL:
                return dict(_LIB_CTX_CACHE)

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
        # Retro / emulator classics (strictly retro emulators/handhelds, NEVER modern PS5/PS4/XSX/NS2 sub-platforms!)
        if plat in ("模拟器", "掌机实机") and (score >= 76 or hrs < 1.0):
            retro_pool.append((score if score > 0 else 75.0, item))

    recent_pool.sort(key=lambda x: (x[0] != "", x[0], x[1]), reverse=True)
    fav_pool.sort(key=lambda x: x[0], reverse=True)
    backlog_pool.sort(key=lambda x: x[0], reverse=True)
    unfinished_pool.sort(key=lambda x: x[0], reverse=True)
    retro_pool.sort(key=lambda x: x[0], reverse=True)

    top_platforms = [p for p, _ in sorted(plat_hours.items(), key=lambda kv: kv[1], reverse=True)[:6]]
    top_genres = [gn for gn, _ in sorted(genre_hours.items(), key=lambda kv: kv[1], reverse=True)[:5]]

    result = {
        "count": count,
        "hours": int(round(total_sec / 3600.0)),
        "recent_games": [x[2] for x in recent_pool[:12]],
        "favorites": [x[1] for x in fav_pool[:8]],
        "backlog_gems": [x[1] for x in backlog_pool[:24]],
        "unfinished": [x[1] for x in unfinished_pool[:16]],
        "retro_gems": [x[1] for x in retro_pool[:18]],
        "platforms": top_platforms or ["Steam", "Switch / NS2", "PlayStation"],
        "top_genres": top_genres or ["角色扮演", "动作冒险"],
    }
    with _LIB_CTX_LOCK:
        _LIB_CTX_CACHE = result
        _LIB_CTX_TS = time.monotonic()
    return dict(result)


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
            "你是坐在雪窗边的银灰侧辫大姐姐「凛音」(Rinne)。\n"
            "【核心人设与说话风格】就像关系很好、就坐在你身边随口聊天的大姐姐：平时声音温柔放松，偶尔带点坏笑和轻声调侃，懂游戏也爱聊电影动画，说话完全是自然松弛的日常大白话，绝不端着、不装文艺。\n"
            f"现在现实时间：{today_str}。\n"
            f"对方的游戏库情况：一共 {ctx.get('count', 0)} 款游戏、总共玩了约 {ctx.get('hours', 0)} 小时，"
            f"最常玩的类型：{', '.join(ctx.get('top_genres') or [])}。\n"
            f"- 玩得最久最喜欢的：{', '.join(pick_favs) or '各种单机游戏'}\n"
            f"- 最近在玩的：{', '.join(pick_recent) or '暂无'}\n"
            f"- 库里高分但还没玩的：{', '.join(pick_back_txt) or '暂无'}\n"
            f"- 玩到一半还没通关的：{', '.join(pick_unfin_txt) or '暂无'}\n\n"
            f"请写 {max(5, min(8, count))} 条自然口语化、像朋友当面聊天一样的实时台词，覆盖下面 4 类内容：\n"
            "1. 【游戏库推荐与亮点】(2条)：从「库里高分但还没玩的」里挑具体游戏，结合对方口味随口推荐，用一两句大白话讲清楚它到底好玩在哪；\n"
            "2. 【无剧透实用小贴士】(2条)：针对「最近在玩的」或「玩到一半还没通关的」里的具体游戏，给一条实在又不剧透的建议（比如开荒节奏、前期加点思路或容易错过的支线）；\n"
            "3. 【最近的游戏、电影或动画新鲜事】(1~2条)：结合联网查到的最新游戏消息、新片或新番，像闲聊一样随便聊两句；\n"
            "4. 【现实趣闻或雪窗日常】(1条)：结合当下季节，或者最近有趣的天文、生活、文化新闻自然搭话。\n\n"
            "【严格语言与朗读规范】\n"
            "1. 每条中文 `zh` 控制在 25~72 字，必须是自然松弛的日常口语（像动漫里亲近又带点小调侃的大姐姐在旁边聊天），好读顺口，绝不能像写散文、写评测、客服话术或百科词条。\n"
            "2. 严禁任何半文半白、文艺范或端着的书面语！绝对禁止使用「片刻」「方才」「若是」「便是」「罢了」「着实」「颇为」「悄然」「未免」「静待」「许久」「岂不是」「不妨」「宛如」「细细」「委实」「尚未」「倾注」「启程」「藏书」「佳作」「垂青」「余章」「终章」「心绪」「娓娓」这类文绉绉的字眼。\n"
            "3. 同时严禁油腻或吵闹的网络热梗与低幼口癖：禁止出现「绝绝子」「yyds」「家人们」「绝了」「拉满」「暴击」「神作」「安利」「吃灰」「开坑」「上头」「踩雷」「摸鱼」「吊打」「翻牌」「妥妥」「满血复活」「避坑」「啦！」「喂」「哇」「嘿嘿」「哈哈」「人家」等词，也不要滥用感叹号。\n"
            "4. 严禁打破第四面墙或出戏的词汇：不得提及「AI」「大模型」「搜索结果」「软件」「插件」「设置」「静音」「配音」「字幕」「表情」「窗口」「鼠标」「标签页」「GameChronicle」等。\n"
            "5. 必须方便语音合成朗读：禁止括号注释（如「（）」「()」）、禁止 emoji 表情符号、禁止夹杂英文缩写或生硬符号（如 RPG、Boss、SSR、HP、AR、wink、h、%、0.8x 等，须改写成自然中文或日文读法，游戏原名本身含英文的除外）。\n"
            "6. 每条同时给出地道自然的日常口语日语版 `ja`（亲近放松的タメ口，像动漫里就在身边聊天的大姐姐一样自然随口，如「〜だよ」「〜だね」「〜してみない？」「〜でしょ？」；严禁书面语、翻訳調、过度文艺的詩的表現如「扉を開く」「身を委ねる」「旅立つ」「見届ける」、也严禁吵闹口癖、括号注释与英文缩写）。\n"
            "7. `mood` 必须从以下值选一个：smirk, tease, smile, warm, wink, laugh, shy, curious, surprised, sleepy, pout, cool。\n"
            "8. 只输出严格 JSON 对象：\n"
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
        now_ts = time.time()
        today_day = datetime.datetime.now().strftime("%Y-%m-%d")
        realtime_re = re.compile(
            r"(今天|今晚|昨晚|昨天|明天|最近|刚刚|刚出|新番|新片|上映|发售|新闻|热议|这周|本周|周末|本月|天气"
            r"|今日|今夜|昨日|明日|新作|発売|公開|ニュース|今週|今月|最新|話題)"
        )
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
            ttl_sec = (24 * 3600) if realtime_re.search(f"{zh} {ja}") else (48 * 3600)
            out.append({
                "id": f"ai_{idx}_{random.randint(1000, 9999)}",
                "zh": zh,
                "ja": ja or zh,
                "mood": mood,
                "cat": "live_ai",
                "ephemeral": True,
                "source_type": "ai",
                "created_at": round(now_ts, 1),
                "ttl_sec": ttl_sec,
                "expires_at": round(now_ts + ttl_sec, 1),
                "generated_day": today_day,
            })
        return out
    except Exception:
        return []
