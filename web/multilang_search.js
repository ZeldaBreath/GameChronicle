/* ============================================================================
   GameChronicle · Multi-Language Game Search (中 / 英 / 日 / 简称 / 简繁 / 罗马数字)
   - Instant client-side normalization: full-width -> half-width, Traditional -> Simplified,
     Katakana -> Hiragana, Roman <-> Arabic numerals, punctuation-insensitive matching
   - 180+ curated CN / EN / JP / nickname franchise & subtitle synonym groups
   - Searches name, en_name, aliases[], editions[], sub_platform, process_names, genres, custom_tags
   - Optional AI cross-language query expansion cache when local search hits 0 results
   ============================================================================ */
(() => {
  // Common Traditional -> Simplified Chinese characters found in game titles
  const T2S_FROM = "異聞錄傳說龍惡戰劍聖國夢島時風門雙靈紅藍銀鐵鋼機無極終紀歷險遊戲亂鬥彈頭馬歐薩達爾貝瑪麗亞奧凱傑萊華亰響櫻澤邊號開關飛車園樹樂聲實體體驗萬與為對從來後裡這個們動會寶點電腦網絡線際畫圖書語誌數學習師獵殺滅壞護衛軍隊團聯盟襲擊爭奪勝敗獎賞遠長廣強輕靜嶺峽灣鎮鄉莊宮廟橋境編輯總選擇決競技賽艦砲槍鎧裝準備飾藥劑術藝氣勢運緣輝耀閃雷雲霧霜凍熾燒燼巖礦鑽環鏈鎖鑰櫃庫倉廳館樓閣軒臺壇塚窟淵獄煉賢鬼獸鳳鶴鷹獅豹鹿駒驢駝豬貓鳥魚鯨鯊龜蟲蝶蟻蠍蟹蝦螺";
  const T2S_TO   = "异闻录传说龙恶战剑圣国梦岛时风门双灵红蓝银铁钢机无极终纪历险游戏乱斗弹头马欧萨达尔贝玛丽亚奥凯杰莱华京响樱泽边号开关飞车园树乐声实体体验万与为对从来后里这个们动会宝点电脑网络线际画图书语志数学习师猎杀灭坏护卫军队团联盟袭击争夺胜败奖赏远长广强轻静岭峡湾镇乡庄宫庙桥境编辑总选择决竞技赛舰炮枪铠装准备饰药剂术艺气势运缘辉耀闪雷云雾霜冻炽烧烬岩矿钻环链锁钥柜库仓厅馆楼阁轩台坛冢窟渊狱炼贤鬼兽凤鹤鹰狮豹鹿驹驴驼猪猫鸟鱼鲸鲨龟虫蝶蚁蝎蟹虾螺";
  const T2S = new Map();
  for (let i = 0; i < Math.min(T2S_FROM.length, T2S_TO.length); i++) T2S.set(T2S_FROM[i], T2S_TO[i]);

  // Curated CN / EN / JP / Nickname synonym groups (every entry in a group expands to all others)
  const GROUPS = [
    ["蝙蝠侠", "batman", "バットマン"],
    ["阿卡姆骑士", "阿甘骑士", "arkham knight", "アーカムナイト"],
    ["阿卡姆之城", "阿甘之城", "arkham city", "アーカムシティ"],
    ["阿卡姆疯人院", "阿甘疯人院", "arkham asylum", "アーカムアサイラム"],
    ["阿卡姆起源", "阿甘起源", "arkham origins", "アーカムビギンズ"],
    ["阿卡姆", "阿甘", "arkham", "アーカム"],
    ["塞尔达", "塞尔达传说", "zelda", "legend of zelda", "ゼルダ", "ゼルダの伝説"],
    ["旷野之息", "荒野之息", "野炊", "breath of the wild", "botw", "ブレスオブザワイルド"],
    ["王国之泪", "王泪", "tears of the kingdom", "totk", "ティアーズオブザキングダム"],
    ["时之笛", "ocarina of time", "時のオカリナ"],
    ["织梦岛", "梦见岛", "links awakening", "夢をみる島"],
    ["艾尔登法环", "老头环", "法环", "elden ring", "エルデンリング"],
    ["黑暗之魂", "黑魂", "dark souls", "ダークソウル"],
    ["恶魔之魂", "恶魂", "demons souls", "デモンズソウル"],
    ["血源", "血源诅咒", "bloodborne", "ブラッドボーン"],
    ["只狼", "sekiro", "隻狼"],
    ["装甲核心", "机战佣兵", "armored core", "アーマードコア"],
    ["生化危机", "恶灵古堡", "生化", "resident evil", "biohazard", "バイオハザード"],
    ["怪物猎人", "怪猎", "猛汉", "monster hunter", "モンスターハンター"],
    ["怪物猎人崛起", "怪猎崛起", "monster hunter rise", "mhr", "ライズ"],
    ["怪物猎人世界", "怪猎世界", "monster hunter world", "mhw", "ワールド"],
    ["怪物猎人荒野", "怪猎荒野", "monster hunter wilds", "ワイルズ"],
    ["最终幻想", "太空战士", "final fantasy", "ファイナルファンタジー"],
    ["勇者斗恶龙", "dragon quest", "ドラゴンクエスト"],
    ["女神异闻录", "persona", "ペルソナ"],
    ["女神异闻录5", "p5", "p5r", "persona 5", "ペルソナ5"],
    ["女神异闻录4", "p4", "p4g", "persona 4", "ペルソナ4"],
    ["女神异闻录3", "p3", "p3r", "persona 3", "ペルソナ3"],
    ["真女神转生", "shin megami tensei", "smt", "真女神転生"],
    ["暗喻幻想", "metaphor", "メタファー"],
    ["如龙", "人中之龙", "yakuza", "like a dragon", "龍が如く"],
    ["鬼泣", "恶魔猎人", "devil may cry", "dmc", "デビルメイクライ"],
    ["合金装备", "潜龙谍影", "metal gear", "mgs", "メタルギア"],
    ["寂静岭", "silent hill", "サイレントヒル"],
    ["恐龙危机", "dino crisis", "ディノクライシス"],
    ["恶魔城", "castlevania", "悪魔城ドラキュラ"],
    ["银河战士", "密特罗德", "metroid", "メトロイド"],
    ["马里奥", "马力欧", "超级马里奥", "mario", "super mario", "マリオ", "スーパーマリオ"],
    ["马里奥赛车", "马力欧卡丁车", "马车", "mario kart", "マリオカート"],
    ["纸片马里奥", "纸片马力欧", "paper mario", "ペーパーマリオ"],
    ["宝可梦", "口袋妖怪", "神奇宝贝", "精灵宝可梦", "pokemon", "pokémon", "ポケットモンスター", "ポケモン"],
    ["动物森友会", "动森", "动物之森", "animal crossing", "どうぶつの森"],
    ["火焰纹章", "火焰之纹章", "火纹", "fire emblem", "ファイアーエムブレム"],
    ["异度神剑", "异度之刃", "xenoblade", "ゼノブレイド"],
    ["斯普拉遁", "喷射战士", "喷喷", "splatoon", "スプラトゥーン"],
    ["星之卡比", "卡比", "kirby", "星のカービィ"],
    ["皮克敏", "pikmin", "ピクミン"],
    ["大乱斗", "任天堂明星大乱斗", "smash bros", "スマブラ"],
    ["洛克人", "mega man", "megaman", "rockman", "ロックマン"],
    ["街头霸王", "街霸", "street fighter", "ストリートファイター"],
    ["拳皇", "格斗之王", "king of fighters", "kof", "キングオブファイターズ"],
    ["铁拳", "tekken", "鉄拳"],
    ["罪恶装备", "guilty gear", "ギルティギア"],
    ["苍翼默示录", "blazblue", "ブレイブルー"],
    ["逆转裁判", "ace attorney", "phoenix wright", "逆転裁判"],
    ["弹丸论破", "danganronpa", "ダンガンロンパ"],
    ["命运石之门", "steins gate", "シュタインズゲート"],
    ["尼尔", "尼尔机械纪元", "nier", "ニーア"],
    ["猎天使魔女", "贝优妮塔", "bayonetta", "ベヨネッタ"],
    ["龙之信条", "dragons dogma", "ドラゴンズドグマ"],
    ["八方旅人", "歧路旅人", "octopath traveler", "オクトパストラベラー"],
    ["圣兽之王", "unicorn overlord", "ユニコーンオーバーロード"],
    ["十三机兵", "13 sentinels", "十三機兵"],
    ["英雄传说", "轨迹", "空之轨迹", "闪之轨迹", "黎之轨迹", "trails", "legend of heroes", "英雄伝説"],
    ["传说系列", "破晓传说", "狂战传说", "绯夜传说", "tales of", "テイルズ"],
    ["伊苏", "ys", "イース"],
    ["炼金工房", "莱莎", "atelier", "アトリエ"],
    ["王国之心", "kingdom hearts", "キングダムハーツ"],
    ["巫师", "猎魔人", "白狼", "witcher", "ウィッチャー"],
    ["赛博朋克", "2077", "cyberpunk", "サイバーパンク"],
    ["侠盗猎车手", "给他爱", "grand theft auto", "gta"],
    ["荒野大镖客", "大表哥", "red dead redemption", "rdr"],
    ["上古卷轴", "老滚", "elder scrolls", "skyrim", "天际", "滚5", "スカイリム"],
    ["辐射", "异尘余生", "fallout", "フォールアウト"],
    ["星空", "starfield", "スターフィールド"],
    ["毁灭战士", "doom", "ドゥーム"],
    ["德军总部", "重返德军总部", "wolfenstein", "ウルフェンシュタイン"],
    ["耻辱", "冤罪杀机", "dishonored"],
    ["掠食", "prey"],
    ["刺客信条", "assassins creed", "アサシンクリード"],
    ["刺客信条影", "assassins creed shadows"],
    ["孤岛惊魂", "极地战嚎", "far cry", "ファークライ"],
    ["看门狗", "watch dogs", "ウォッチドッグス"],
    ["幽灵行动", "ghost recon"],
    ["全境封锁", "the division", "division"],
    ["细胞分裂", "splinter cell"],
    ["波斯王子", "prince of persia"],
    ["雷曼", "rayman"],
    ["战神", "god of war", "ゴッドオブウォー"],
    ["最后生还者", "美国末日", "美末", "last of us", "tlou", "ラストオブアス"],
    ["神秘海域", "神海", "uncharted", "アンチャーテッド"],
    ["对马岛之魂", "对马岛", "ghost of tsushima", "ゴーストオブツシマ"],
    ["地平线", "horizon", "ホライゾン"],
    ["蜘蛛侠", "漫威蜘蛛侠", "spider-man", "spiderman", "スパイダーマン"],
    ["底特律", "底特律变人", "detroit become human"],
    ["死亡搁浅", "death stranding", "デスストランディング"],
    ["血污", "赤痕", "bloodstained", "ブラッドステインド"],
    ["空洞骑士", "空洞", "hollow knight", "ホロウナイト"],
    ["丝之歌", "silksong"],
    ["蔚蓝", "celeste", "セレステ"],
    ["哈迪斯", "黑帝斯", "hades", "ハデス"],
    ["死亡细胞", "dead cells"],
    ["杀戮尖塔", "尖塔", "slay the spire"],
    ["以撒的结合", "以撒", "binding of isaac", "isaac"],
    ["星露谷物语", "星露谷", "stardew valley", "スターデューバレー"],
    ["泰拉瑞亚", "terraria", "テラリア"],
    ["我的世界", "minecraft", "マインクラフト"],
    ["饥荒", "dont starve"],
    ["缺氧", "oxygen not included"],
    ["环世界", "边缘世界", "rimworld"],
    ["异星工厂", "factorio"],
    ["戴森球", "dyson sphere"],
    ["城市天际线", "cities skylines"],
    ["极乐迪斯科", "disco elysium"],
    ["博德之门", "柏德之门", "baldurs gate", "バルダーズゲート"],
    ["神界原罪", "神界", "divinity original sin", "divinity"],
    ["暗黑破坏神", "暗黑", "diablo", "ディアブロ"],
    ["火炬之光", "torchlight"],
    ["恐怖黎明", "grim dawn"],
    ["流放之路", "path of exile", "poe"],
    ["吸血鬼幸存者", "vampire survivors"],
    ["光环", "最后一战", "halo", "ヘイロー"],
    ["战争机器", "gears of war", "gears"],
    ["极限竞速", "地平线赛车", "forza"],
    ["古墓丽影", "劳拉", "tomb raider", "トゥームレイダー"],
    ["杀手", "刺客任务", "hitman", "ヒットマン"],
    ["无主之地", "borderlands", "ボーダーランズ"],
    ["生化奇兵", "bioshock", "バイオショック"],
    ["地铁", "战栗深隧", "metro", "メトロ"],
    ["潜行者", "stalker", "s.t.a.l.k.e.r"],
    ["半条命", "半衰期", "half-life", "halflife"],
    ["传送门", "portal"],
    ["求生之路", "恶灵势力", "left 4 dead", "l4d"],
    ["反恐精英", "cs", "cs2", "csgo", "counter-strike"],
    ["英雄联盟", "lol", "league of legends"],
    ["无畏契约", "瓦罗兰特", "valorant"],
    ["守望先锋", "ow", "overwatch", "オーバーウォッチ"],
    ["魔兽世界", "wow", "world of warcraft"],
    ["星际争霸", "starcraft"],
    ["绝地求生", "吃鸡", "pubg", "battlegrounds"],
    ["堡垒之夜", "fortnite", "フォートナイト"],
    ["永劫无间", "naraka"],
    ["原神", "genshin", "genshin impact", "げんしん"],
    ["崩坏星穹铁道", "星铁", "崩铁", "honkai star rail", "崩壊スターレイル"],
    ["绝区零", "zenless zone zero", "zzz", "ゼンレスゾーンゼロ"],
    ["鸣潮", "wuthering waves", "鳴潮"],
    ["黑神话", "黑神话悟空", "黑猴", "black myth", "wukong"],
    ["影之刃零", "phantom blade zero"],
    ["生灵重塑", "reanimal"],
    ["银松镇", "silver pines"],
    ["仁王", "nioh"],
    ["卧龙", "wo long"],
    ["剑星", "星刃", "stellar blade"],
    ["匹诺曹的谎言", "lies of p"],
    ["双人成行", "it takes two"],
    ["双影奇境", "split fiction"],
    ["胡闹厨房", "分手厨房", "煮糊了", "overcooked"],
    ["人类一败涂地", "human fall flat"],
    ["糖豆人", "fall guys"],
    ["文明", "席德梅尔", "civilization", "civ"],
    ["群星", "stellaris"],
    ["十字军之王", "王国风云", "crusader kings"],
    ["欧陆风云", "europa universalis"],
    ["钢铁雄心", "hearts of iron"],
    ["全面战争", "全战", "total war"],
    ["帝国时代", "age of empires", "aoe"],
    ["幽浮", "xcom"],
    ["深海迷航", "美丽水世界", "subnautica"],
    ["星际拓荒", "outer wilds"],
    ["奥日", "精灵与萤火意志", "ori"],
    ["茶杯头", "cuphead"],
    ["传说之下", "undertale", "アンダーテイル"],
    ["地狱边境", "limbo"],
    ["小小梦魇", "little nightmares"],
    ["心灵杀手", "alan wake"],
    ["控制", "control"],
    ["瘟疫传说", "plague tale"],
    ["合金弹头", "越南大战", "metal slug", "メタルスラッグ"],
    ["魂斗罗", "contra", "魂斗羅"],
    ["忍者龙剑传", "忍龙", "ninja gaiden"],
    ["鬼武者", "onimusha"],
    ["大神", "okami", "大神"],
    ["初音未来", "初音", "hatsune miku", "project diva", "初音ミク"],
    ["太鼓达人", "taiko no tatsujin", "太鼓の達人"],
    ["索尼克", "音速小子", "sonic", "ソニック"],
    ["乐高", "lego", "レゴ"],
    ["暗影狂奔", "shadowrun"],
    ["影子战术", "shadow tactics"],
    ["逃脱者", "the escapists", "escapists"],
    ["无光之海", "sunless sea"],
    ["浮岛物语", "forager"],
    ["铁锈战争", "rusted warfare"],
    ["京都幻都", "kyoto xanadu", "京都ザナドゥ"],
    ["游戏天国", "game tengoku", "ゲーム天国"],
    ["月华剑士", "last blade", "月華の剣士"],
    ["渡神纪", "immortals fenyx rising"],
    ["消逝的光芒", "dying light"],
    ["死亡空间", "dead space"],
    ["木卫四协议", "callisto protocol"],
    ["质量效应", "mass effect"],
    ["龙腾世纪", "dragon age"],
    ["泰坦陨落", "titanfall"],
    ["极品飞车", "need for speed", "nfs"],
    ["战地", "battlefield"],
    ["使命召唤", "cod", "call of duty"],
    ["荣誉勋章", "medal of honor"],
    ["死亡岛", "dead island"],
    ["正当防卫", "just cause"],
    ["黑道圣徒", "saints row"],
    ["四海兄弟", "黑手党", "mafia"],
    ["热血无赖", "睡狗", "sleeping dogs"],
    ["看火人", "firewatch"],
    ["奇异人生", "life is strange"],
    ["漫漫长夜", "the long dark"],
    ["森林", "森林之子", "the forest", "sons of the forest"],
    ["英灵神殿", "valheim"],
    ["帕鲁", "幻兽帕鲁", "palworld", "パルワールド"],
    ["潜水员戴夫", "dave the diver"],
    ["小丑牌", "balatro"],
    ["吸血鬼", "vampire"],
    // Common subtitle / modifier words (helps compose multi-word CN<->EN searches)
    ["骑士", "knight", "ナイト"],
    ["起源", "origins", "origin", "オリジン"],
    ["重制", "重制版", "remake", "リメイク"],
    ["复刻", "高清", "remaster", "remastered", "リマスター"],
    ["终极版", "决定版", "definitive", "ultimate"],
    ["年度版", "goty", "game of the year"],
    ["合集", "典藏", "collection", "anniversary", "周年"],
    ["暗影", "阴影", "影子", "shadow", "shadows"],
    ["崛起", "rise"],
    ["永恒", "eternal"],
    ["觉醒", "awakening"],
    ["无限", "infinite"],
    ["零", "zero", "0"],
  ];

  // Normalize text: lowercase, full-width -> half-width, Trad -> Simp, Katakana -> Hiragana
  function norm(str) {
    let s = String(str || "");
    let out = "";
    for (let i = 0; i < s.length; i++) {
      let code = s.charCodeAt(i);
      // Full-width ASCII (FF01..FF5E) -> ASCII (21..7E)
      if (code >= 0xff01 && code <= 0xff5e) code -= 0xfee0;
      else if (code === 0x3000) code = 0x20;
      // Katakana (30A1..30F6) -> Hiragana (3041..3096)
      else if (code >= 0x30a1 && code <= 0x30f6) code -= 0x60;
      let ch = String.fromCharCode(code).toLowerCase();
      ch = T2S.get(ch) || ch;
      out += ch;
    }
    return out;
  }

  function compact(str) {
    return norm(str).replace(/[\s™®©:：·'’"`.,!?()\[\]【】（）\-_/\\&+]+/g, "");
  }

  const ROMAN_MAP = {
    ii: "2", iii: "3", iv: "4", v: "5", vi: "6", vii: "7", viii: "8", ix: "9", x: "10",
    xi: "11", xii: "12", xiii: "13", xiv: "14", xv: "15", xvi: "16",
  };
  const ARABIC_TO_ROMAN = Object.fromEntries(Object.entries(ROMAN_MAP).map(([r, a]) => [a, r]));

  function withNumerals(s) {
    const set = new Set([s]);
    const r2a = s.replace(/\b(xvi|xv|xiv|xiii|xii|xi|x|ix|viii|vii|vi|v|iv|iii|ii)\b/g, (m) => ROMAN_MAP[m] || m);
    if (r2a !== s) set.add(r2a);
    const a2r = s.replace(/\b(1[0-6]|[2-9])\b/g, (m) => ARABIC_TO_ROMAN[m] || m);
    if (a2r !== s) set.add(a2r);
    // Also handle trailing digits glued to CJK like "生化7" / "女神异闻录5" -> "7" / "5"
    return Array.from(set);
  }

  // Pre-build normalized group index sorted by term length DESC (longest phrase matches first)
  const NORM_GROUPS = GROUPS.map((grp) => {
    const terms = [];
    const compacts = [];
    for (const raw of grp) {
      const n = norm(raw).trim();
      const c = compact(raw);
      if (n) terms.push(n);
      if (c) compacts.push(c);
    }
    return { terms, compacts };
  });
  const TERM_ENTRIES = [];
  for (let gi = 0; gi < NORM_GROUPS.length; gi++) {
    for (const c of NORM_GROUPS[gi].compacts) {
      if (c.length >= 2) TERM_ENTRIES.push({ key: c, gi });
    }
  }
  TERM_ENTRIES.sort((a, b) => b.key.length - a.key.length);

  // Cache per-query expansion & per-game normalized haystack
  const _aiExpandCache = new Map(); // norm(q) -> [expanded terms]
  const _expandCache = new Map();

  function _expandSingleToken(tok) {
    const nTok = norm(tok).trim();
    const cTok = compact(nTok);
    if (!cTok) return [];
    const cached = _expandCache.get(cTok);
    if (cached) return cached;

    const alts = new Set();
    for (const v of withNumerals(nTok)) {
      alts.add(v);
      const cv = compact(v);
      if (cv) alts.add(cv);
    }

    // 1. Direct & substring phrase matches in our CN/EN/JP synonym groups
    const matchedGroups = new Set();
    let residual = cTok;
    for (const ent of TERM_ENTRIES) {
      if (ent.key === cTok) {
        matchedGroups.add(ent.gi);
      } else if (ent.key.length >= 2 && cTok.includes(ent.key)) {
        matchedGroups.add(ent.gi);
        residual = residual.replace(ent.key, " ");
      } else if (cTok.length >= 2 && ent.key.includes(cTok)) {
        // e.g. user typed "阿卡姆" or "塞尔达" -> matches full group containing it
        matchedGroups.add(ent.gi);
      }
    }

    // If the whole token is covered by 1 or more matched groups, build both union & combo expansions
    const matchedList = Array.from(matchedGroups);
    const hasLeftoverDigits = residual.match(/\d+/g) || [];
    if (matchedList.length === 1) {
      for (const c of NORM_GROUPS[matchedList[0]].compacts) {
        alts.add(c);
        for (const d of hasLeftoverDigits) {
          alts.add(c + d);
          if (ARABIC_TO_ROMAN[d]) alts.add(c + ARABIC_TO_ROMAN[d]);
        }
      }
    } else if (matchedList.length > 1) {
      // e.g. "阿卡姆骑士" matched "阿卡姆骑士" (exact!) OR "阿卡姆" + "骑士"
      // Check if an EXACT group matched first
      const exactGi = matchedList.find((gi) => NORM_GROUPS[gi].compacts.includes(cTok));
      if (exactGi !== undefined) {
        for (const c of NORM_GROUPS[exactGi].compacts) alts.add(c);
      } else {
        // Require the strongest matched groups' compacts as multi-clause or direct union
        for (const gi of matchedList) {
          // Only pull in groups whose key was actually inside cTok (avoid over-broad reverse matches)
          if (NORM_GROUPS[gi].compacts.some((k) => k.length >= 2 && cTok.includes(k))) {
            for (const c of NORM_GROUPS[gi].compacts) alts.add(c);
          }
        }
      }
    }

    // Add AI-cached expansions if present
    const aiTerms = _aiExpandCache.get(cTok);
    if (aiTerms) {
      for (const t of aiTerms) {
        const ct = compact(t);
        if (ct) alts.add(ct);
      }
    }

    const res = Array.from(alts).filter(Boolean);
    if (_expandCache.size > 400) _expandCache.clear();
    _expandCache.set(cTok, res);
    return res;
  }

  const _hayCache = new WeakMap();
  const _planCache = new Map();
  const _shortWordReCache = new Map();

  function _escapeRe(s) {
    return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function _matchesTerm(hay, term) {
    if (!term) return false;
    // Short pure-ASCII acronyms (<=3 chars like "ow", "ys", "cs", "ori", "p5") require word boundaries on hay.n
    // so "ow" doesn't falsely match "shadow" / "hollow" / "windows"!
    if (term.length <= 3 && /^[a-z0-9]+$/.test(term)) {
      let re = _shortWordReCache.get(term);
      if (!re) {
        re = new RegExp(`(?:^|\\s)${_escapeRe(term)}(?:$|\\s)`);
        if (_shortWordReCache.size > 300) _shortWordReCache.clear();
        _shortWordReCache.set(term, re);
      }
      return re.test(hay.n);
    }
    return hay.c.includes(term) || hay.n.includes(term);
  }

  function buildGameHaystack(g) {
    if (g && typeof g === "object") {
      const fp = `${g.name || ""}|${g.en_name || ""}|${(g.aliases || []).length}|${(g.custom_tags || []).length}|${(g.editions || []).length}|${g.sub_platform || ""}`;
      const hit = _hayCache.get(g);
      if (hit && hit.fp === fp) return hit.hay;
      const edTxt = (g.editions || []).map((e) => `${e.edition_label || ""} ${e.sub_platform || ""} ${e.emulator_name || ""}`).join(" ");
      const raw = [
        g.name || "",
        g.en_name || "",
        (g.aliases || []).join(" "),
        g.sub_platform || "",
        edTxt,
        (g.process_names || []).join(" "),
        (g.genres || []).join(" "),
        (g.custom_tags || []).join(" "),
      ].join(" ");
      const n = norm(raw);
      const c = compact(raw);
      const nNums = withNumerals(n).join(" ");
      const hay = { n: nNums, c: compact(nNums) + " " + c };
      _hayCache.set(g, { fp, hay });
      return hay;
    }
    const n = norm(String(g || ""));
    const nNums = withNumerals(n).join(" ");
    return { n: nNums, c: compact(nNums) };
  }

  function _getQueryPlan(rawQuery) {
    const q = String(rawQuery || "").trim();
    if (!q) return null;
    const hit = _planCache.get(q);
    if (hit) return hit;

    const nq = norm(q);
    const cq = compact(q);
    const aiWhole = (_aiExpandCache.get(cq) || []).map((t) => compact(t)).filter(Boolean);
    const parts = nq.split(/\s+/).filter(Boolean);
    const plan = { nq, cq, aiWhole, parts: null, exactAlts: null, compoundClauses: null, prefixGroups: null };

    if (parts.length > 1) {
      plan.parts = parts.map((tok) => _expandSingleToken(tok));
    } else {
      const exactEntry = TERM_ENTRIES.find((e) => e.key === cq);
      if (exactEntry) {
        plan.exactAlts = NORM_GROUPS[exactEntry.gi].compacts;
      } else {
        let rem = cq;
        let matchedAnyGroup = false;
        const clauses = [];
        for (const ent of TERM_ENTRIES) {
          if (ent.key.length >= 2 && rem.includes(ent.key)) {
            clauses.push(NORM_GROUPS[ent.gi].compacts);
            rem = rem.replace(ent.key, " ");
            matchedAnyGroup = true;
          }
        }
        const leftTokens = rem.trim().split(/\s+/).filter(Boolean);
        for (const lt of leftTokens) {
          const nums = withNumerals(lt).map(compact).filter(Boolean);
          clauses.push(nums.length ? nums : [lt]);
        }
        if (matchedAnyGroup) {
          plan.compoundClauses = clauses;
        } else if (cq.length >= 2) {
          const pGroups = [];
          for (const ent of TERM_ENTRIES) {
            if (ent.key.includes(cq)) pGroups.push(NORM_GROUPS[ent.gi].compacts);
          }
          if (pGroups.length) plan.prefixGroups = pGroups;
        }
      }
    }
    if (_planCache.size > 128) _planCache.clear();
    _planCache.set(q, plan);
    return plan;
  }

  window.gcMatchGameQuery = (g, rawQuery) => {
    const plan = _getQueryPlan(rawQuery);
    if (!plan) return true;
    const hay = buildGameHaystack(g);
    const { nq, cq, aiWhole } = plan;

    // Fast path: direct match (respecting short-ASCII word boundary for <=3 char acronyms)
    if (cq && cq.length <= 3 && /^[a-z0-9]+$/.test(cq)) {
      if (_matchesTerm(hay, cq)) return true;
    } else if (hay.n.includes(nq) || (cq && hay.c.includes(cq))) {
      return true;
    }

    if (aiWhole.length && aiWhole.some((ct) => _matchesTerm(hay, ct))) return true;

    if (plan.parts) {
      return plan.parts.every((alts) => alts.some((a) => _matchesTerm(hay, a)));
    }
    if (plan.exactAlts) {
      return plan.exactAlts.some((c) => _matchesTerm(hay, c));
    }
    if (plan.compoundClauses) {
      return plan.compoundClauses.length > 0 && plan.compoundClauses.every((alts) => alts.some((a) => _matchesTerm(hay, a)));
    }
    if (plan.prefixGroups) {
      return plan.prefixGroups.some((compacts) => compacts.some((c) => _matchesTerm(hay, c)));
    }
    return false;
  };

  window.gcMatchTextQuery = (text, rawQuery) => {
    return window.gcMatchGameQuery({ name: String(text || "") }, rawQuery);
  };

  // Optional AI cross-language expansion button (for obscure titles not yet in aliases or dict)
  window.gcAiExpandSearch = async (rawQuery) => {
    const q = String(rawQuery || "").trim();
    if (!q) return;
    const cq = compact(q);
    try {
      if (typeof toast === "function") toast(`正在用 AI 跨语言查找「${q}」...`);
      const res = await api(`/api/games/search-expand?q=${encodeURIComponent(q)}`);
      const terms = (res && res.terms) || [];
      if (terms.length) {
        _aiExpandCache.set(cq, terms);
        _expandCache.delete(cq);
        _planCache.clear();
        if (typeof renderGamesGrid === "function") renderGamesGrid();
        if (typeof toast === "function") toast(`AI 已扩展多语言关键词：${terms.slice(0, 5).join(" / ")}`);
      } else if (typeof toast === "function") {
        toast("未找到更多多语言对应名称", true);
      }
    } catch (e) {
      if (typeof toast === "function") toast("AI 搜索扩展失败：" + e.message, true);
    }
  };
})();
