"""Developer CLI to pre-bake Rinne's fixed 1,000-line bilingual static voice pack (Opus/OGG).

Usage:
    .venv\\Scripts\\python.exe scripts/bake_rinne_voice_pack.py --langs zh ja
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

from app import rinne_voice_baker


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-bake Rinne's 1,000-line bilingual static voice pack")
    parser.add_argument("--langs", nargs="+", default=["zh", "ja"], choices=["zh", "ja"])
    args = parser.parse_args()

    hw = rinne_voice_baker.detect_hardware_tier(force=True)
    print(f"Hardware: {hw['tier_label']} | ready={hw['ready']} | model_downloaded={hw['model_downloaded']}", flush=True)
    if not hw["ready"]:
        print("ERROR: Local GPU clone environment is not ready.", file=sys.stderr)
        sys.exit(1)

    t0 = time.perf_counter()

    def _cb(pct: int, detail: str) -> None:
        bar = "█" * (pct // 5) + "░" * (20 - pct // 5)
        print(f"[{bar}] {pct:3d}% | {detail}", flush=True)

    res = rinne_voice_baker.baker.bake_static_voice_pack(langs=args.langs, progress_cb=_cb)
    dt = time.perf_counter() - t0
    print(f"DONE in {dt/60:.1f} min: {res}", flush=True)


if __name__ == "__main__":
    main()
