"""신규 board_fetchers 스모크 테스트."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "webapp"))

from board_fetchers import FETCHER_MAP  # noqa: E402
from survey import filter_period, period_last_month  # noqa: E402

start, end = period_last_month()
print("period", start, end)
for name, fn in FETCHER_MAP.items():
    try:
        raw = fn()
    except Exception as e:  # noqa: BLE001
        print(f"{name:12} EXC {e}")
        continue
    err = sum(1 for i in raw if i.get("error"))
    filt = filter_period(raw, start, end)
    sample = ""
    if filt:
        sample = f"{filt[0].get('posted')} {str(filt[0].get('title'))[:50]}"
    elif raw and not err:
        sample = f"(period외) {raw[0].get('posted')} {str(raw[0].get('title'))[:40]}"
    elif err:
        sample = str(raw[0].get("error"))[:80]
    print(f"{name:12} raw={len(raw):3} err={err} period={len(filt):3} | {sample}")
