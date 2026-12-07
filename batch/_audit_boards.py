"""기관별 수집 경로·누락 감사 스크립트."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "webapp"))

from survey import (  # noqa: E402
    HEADERS,
    OFFICIAL_BOARDS,
    fetch_modoobid,
    filter_period,
    is_aggregator_url,
    period_last_month,
    _parse_date,
)

DATA = json.loads((ROOT / "webapp" / "data" / "results.json").read_text(encoding="utf-8"))
start, end = period_last_month()


def classify(row: dict) -> str:
    company = row["company"]
    cfg = OFFICIAL_BOARDS.get(company) or {}
    fetcher = cfg.get("fetcher")
    source = row.get("source")
    base_link = str(row.get("link") or "")
    note = str(row.get("note") or "")
    public = row.get("public_list")
    if public == "N":
        return "비공개로그인"
    if fetcher:
        return f"fetcher:{fetcher}"
    if source == "board" and not is_aggregator_url(base_link) and not fetcher:
        return "수동전수(미연동)"
    if cfg.get("prefer_g2b") or cfg.get("org_key"):
        return "중계/나라장터"
    if "수동전수" in note:
        return "수동전수(미연동)"
    return f"기타({source})"


def probe_html_list(url: str, max_rows: int = 15) -> dict:
    out = {"ok": False, "status": None, "titles": [], "error": None, "hint": ""}
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        out["status"] = r.status_code
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:120]
        return out
    text = r.text
    soup = BeautifulSoup(text, "lxml")
    # login walls
    low = text.lower()
    if any(x in low for x in ("login", "로그인이", "아이디", "password", "splogin", "epro")):
        if "입찰" not in text and "공고" not in text:
            out["hint"] = "로그인벽 가능"
    dated = []
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=True)
        if not a:
            continue
        title = " ".join(a.get_text().split()).strip()
        if len(title) < 4:
            continue
        blob = " ".join(tr.get_text(" ", strip=True).split())
        d = _parse_date(blob.replace(".", "-"))
        if d:
            dated.append((d.isoformat(), title[:80]))
    # also look for list-like anchors with nearby dates
    if not dated:
        for a in soup.find_all("a", href=True):
            title = " ".join(a.get_text().split()).strip()
            if len(title) < 8:
                continue
            parent = a.find_parent(["li", "div", "tr", "td"])
            blob = " ".join((parent.get_text(" ", strip=True) if parent else title).split())
            d = _parse_date(blob.replace(".", "-"))
            if d:
                dated.append((d.isoformat(), title[:80]))
    # dedupe keep order
    seen = set()
    for item in dated:
        if item in seen:
            continue
        seen.add(item)
        out["titles"].append(item)
        if len(out["titles"]) >= max_rows:
            break
    out["ok"] = True
    if not out["titles"]:
        out["hint"] = out["hint"] or "목록파싱실패/동적페이지"
    return out


def main() -> None:
    by_all = Counter(r.get("company") for r in (DATA.get("all_notices") or []))
    print(f"period {start} ~ {end}  refresh={DATA.get('last_refresh')}")
    print(f"rows={len(DATA['rows'])} all_notices={len(DATA.get('all_notices') or [])}")
    print("=" * 120)

    buckets: dict[str, list] = {}
    for row in DATA["rows"]:
        kind = classify(row)
        buckets.setdefault(kind, []).append(row)

    for kind, rows in sorted(buckets.items(), key=lambda x: (-len(x[1]), x[0])):
        print(f"\n## {kind} ({len(rows)})")
        for row in rows:
            c = row["company"]
            title = str(row.get("title") or "")[:50]
            n = by_all.get(c, 0)
            hit = "HIT" if row.get("hit") else "-"
            print(f"  [{hit}] all={n:3d}  {c}  | {title}")

    # Probe 수동전수 boards
    manual = buckets.get("수동전수(미연동)", [])
    print("\n" + "=" * 120)
    print(f"PROBE 수동전수 미연동 {len(manual)}곳 (기간내 목록 존재 여부)")
    print("=" * 120)
    for row in manual:
        company = row["company"]
        cfg = OFFICIAL_BOARDS.get(company) or {}
        url = str(cfg.get("url") or row.get("official_link") or row.get("link") or "")
        print(f"\n--- {company}")
        print(f"    url: {url}")
        if not url or url.rstrip("/").endswith((".co.kr", ".com", ".or.kr", ".go.kr")) and url.count("/") <= 3:
            # homepage-ish
            pass
        info = probe_html_list(url)
        if info["error"]:
            print(f"    FAIL {info['status']} {info['error']} {info['hint']}")
            continue
        in_period = [t for t in info["titles"] if start.isoformat() <= t[0] <= end.isoformat()]
        print(f"    ok status={info['status']} parsed={len(info['titles'])} in_period~{len(in_period)} {info['hint']}")
        for d, t in info["titles"][:8]:
            mark = "*" if start.isoformat() <= d <= end.isoformat() else " "
            print(f"    {mark} {d} {t}")

    # Probe 중계 orgs with 0 all_notices
    secondary = []
    for kind, rows in buckets.items():
        if kind.startswith("중계") or kind.startswith("기타"):
            secondary.extend(rows)
    print("\n" + "=" * 120)
    print("PROBE 중계/기타 중 all_notices=0 또는 공고없음")
    print("=" * 120)
    for row in secondary:
        company = row["company"]
        n = by_all.get(company, 0)
        title = str(row.get("title") or "")
        if n > 0 and not title.startswith("공고 없음"):
            continue
        cfg = OFFICIAL_BOARDS.get(company) or {}
        org = cfg.get("org_key") or (row.get("org_keys") or [None])[0] or row.get("org_key")
        url = cfg.get("url") or row.get("link")
        print(f"\n--- {company} all={n} title={title[:40]} org_key={org}")
        print(f"    url={url}")
        if org:
            items = filter_period(fetch_modoobid(str(org)), start, end)
            print(f"    modoobid period={len(items)}")
            for it in items[:5]:
                print(f"      {it.get('posted')} {str(it.get('title'))[:70]}")
        if url and "login" not in str(url).lower():
            info = probe_html_list(str(url))
            if info["error"]:
                print(f"    board FAIL {info['error']}")
            else:
                in_period = [t for t in info["titles"] if start.isoformat() <= t[0] <= end.isoformat()]
                print(f"    board parsed={len(info['titles'])} in_period~{len(in_period)} {info['hint']}")
                for d, t in info["titles"][:5]:
                    print(f"      {d} {t}")


if __name__ == "__main__":
    main()
