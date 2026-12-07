"""기존 fetcher / 모두입찰 상태 점검."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "webapp"))

from survey import (  # noqa: E402
    fetch_fss_notices,
    fetch_kb_notices,
    fetch_kfb_notices,
    fetch_kobc_notices,
    fetch_lssec_notices,
    fetch_modoobid,
    fetch_nextsec_notices,
    fetch_shinhan_notices,
    filter_period,
    period_last_month,
)

start, end = period_last_month()
print("period", start, end)

for name, fn in [
    ("shinhan", fetch_shinhan_notices),
    ("kb", fetch_kb_notices),
    ("fss", fetch_fss_notices),
    ("kfb", fetch_kfb_notices),
    ("kobc", fetch_kobc_notices),
    ("lssec", fetch_lssec_notices),
    ("nextsec", fetch_nextsec_notices),
]:
    items = fn()
    err = sum(1 for i in items if i.get("error"))
    filt = filter_period(items, start, end)
    sample = ""
    if filt:
        sample = str(filt[0].get("title") or "")[:50]
    elif items:
        sample = str(items[0])[:80]
    print(f"{name:8} raw={len(items):3} err={err} period={len(filt):3} | {sample}")

orgs = [
    "중소기업은행",
    "한국산업은행",
    "한국수출입은행",
    "금융위원회",
    "한국은행",
    "금융결제원",
    "한국주택금융공사",
    "예금보험공사",
    "한국자산관리공사",
    "신용보증기금",
    "수협은행",
    "서민금융진흥원",
    "(주)한국거래소",
    "한국예탁결제원",
    "기술보증기금",
    "한국교직원공제회",
    "우정사업조달센터",
    "KDB캐피탈",
]
for org in orgs:
    items = fetch_modoobid(org)
    err = sum(1 for i in items if i.get("error"))
    filt = filter_period(items, start, end)
    print(f"modoobid {org:14} raw={len(items):3} err={err} period={len(filt):3}")
    if err:
        print("  ERR", items[0])
    for it in filt[:2]:
        print("  ", it.get("posted"), str(it.get("title"))[:60])
