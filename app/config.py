"""Configuration & paths for GameChronicle (all stored under F:\\GameChronicle)."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
COVERS_DIR = DATA_DIR / "covers"
EXPORTS_DIR = DATA_DIR / "exports"
WEB_DIR = BASE_DIR / "web"
DB_PATH = DATA_DIR / "chronicle.db"

for _d in (DATA_DIR, SCREENSHOTS_DIR, COVERS_DIR, EXPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

HOST = "127.0.0.1"
PORT = 18765

DEFAULT_SETTINGS = {
    # Profile for Replay Strip
    "user_nickname": "玩家",
    "user_avatar": "",
    # Capture defaults
    "default_capture_interval": 20,          # seconds (user requested 20s default!)
    "dedup_threshold": 6,                    # dHash hamming distance <= 6 considered duplicate (0-64)
    "capture_max_width": 1280,               # resize auto-captures to max width 1280px
    "capture_webp_quality": 78,
    "keep_highlight_lossless": False,        # True=PNG for manual highlights, False=high-quality WebP(92)
    "auto_capture_enabled": True,
    "auto_summarize_on_exit": True,
    "min_session_seconds": 60,               # ignore accidental <60s launches
    "idle_pause_seconds": 300,               # pause auto-capture if game not foreground for 5 min
    "highlight_hotkey": "Ctrl+Alt+S",        # Win32 RegisterHotKey
    "steam_screenshots_dir": "",             # auto-detected if empty
    # Custom storage paths (empty = use default F:\GameChronicle\data\...)
    "custom_screenshots_dir": "",
    "custom_exports_dir": "",
    # AI Settings (Dual-tier: Vision summarizer + Flagship essay writer)
    "ai_provider_type": "gemini",            # "gemini" or "openai"
    "ai_api_key": "",
    "ai_base_url": "https://generativelanguage.googleapis.com",
    "ai_proxy": "",                          # e.g. http://127.0.0.1:7890
    "ai_vision_model": "gemini-4-hydrogen",
    "ai_vision_thinking_level": "MEDIUM",    # "" (model default) / MINIMAL / LOW / MEDIUM / HIGH / XHIGH
    "ai_writer_provider_type": "",           # empty = inherit ai_provider_type
    "ai_writer_api_key": "",                 # empty = inherit ai_api_key
    "ai_writer_base_url": "",                # empty = inherit ai_base_url
    "ai_writer_model": "gemini-4-neon",
    "ai_writer_thinking_level": "HIGH",      # "" (model default) / MINIMAL / LOW / MEDIUM / HIGH / XHIGH
    "ai_pack_2x2_grid": True,                # pack 4 process frames into 1 2x2 grid image (4x cheaper, sends ALL frames!)
    "ai_max_grid_images": 40,                # up to 40 grids = 160 process frames + all highlights!
    "ai_send_all_frames": True,              # try to include all deduped frames up to max_grid_images*4
    "ai_max_raw_images": 40,                 # when 2x2 grid is OFF, max raw images per call
    "ai_timeout_seconds": 180,
}

GENRE_PRESETS = [
    "角色扮演",
    "动作冒险",
    "开放世界",
    "模拟经营",
    "策略战棋",
    "复古掌机",
    "竞速体育",
    "刷宝射击",
    "肉鸽卡牌",
    "独立解谜",
]

PLATFORM_PRESETS = [
    "Steam",
    "Epic Games",
    "GOG",
    "Xbox / XGP",
    "Ubisoft",
    "EA App",
    "Battle.net",
    "WeGame",
    "Windows",
    "模拟器",
    "Switch / NS2",
    "PlayStation",
    "Xbox 主机",
    "掌机实机",
]

STATUS_LABELS = {
    "playing": "在玩",
    "completed": "已通关",
    "perfect": "全成就",
    "paused": "搁置",
    "dropped": "弃坑",
    "wishlist": "计划玩",
}
