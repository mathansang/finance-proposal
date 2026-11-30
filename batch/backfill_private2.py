"""하나증권 검색·농협지주·추가 시드 보완 수집."""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

PROPOSAL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROPOSAL_ROOT / "webapp"))
sys.path.insert(0, str(PROPOSAL_ROOT))

from batch.history import _cutoff, build_history_payload, merge_history_hits  # noqa: E402
from survey import HEADERS, TARGET_KEYWORDS_DISPLAY, _is_target, _parse_date  # noqa: E402

DOCS = PROPOSAL_ROOT / "docs"
S = requests.Session()
S.headers.update(HEADERS)

SEARCH_KWS = list(
    dict.fromkeys([*TARGET_KEYWORDS_DISPLAY, "리스크", "바젤", "파생", "신용리스크", "시장리스크", "ALM", "IFRS"])
)


def _row(company: str, title: str, announce: str, link: str) -> dict[str, Any]:
    return {
        "company": company,
        "title": title[:200],
        "announce_date": announce,
        "deadline": "-",
        "link": link,
        "hit": True,
    }


def _parse_d(text: str) -> date | None:
    return _parse_date(text.replace(".", "-"))


def collect_hanaw(start: date, end: date) -> list[dict[str, Any]]:
    company = "하나증권"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    print("[하나증권 search]")
    for kw in SEARCH_KWS:
        for page in range(1, 6):
            r = S.get(
                "https://www.hanaw.com/corebbs5/bidAnnuce/list/list.cmd",
                params={
                    "curPage": page,
                    "startDate": "00000000",
                    "endDate": "99999999",
                    "srchWord": kw,
                    "searchStr": kw,
                    "searchType": "title",
                },
                timeout=30,
            )
            soup = BeautifulSoup(r.text, "lxml")
            n = 0
            for a in soup.find_all("a", href=True):
                if "view.cmd" not in a["href"]:
                    continue
                title = " ".join(a.get_text().split()).strip()
                title = re.sub(r"^\[(입찰|제안|재공고)[^\]]*\]\s*", "", title)
                title = re.sub(r"^\[재공고\]\s*", "", title)
                li = a.find_parent("li")
                text = " ".join((li or a).get_text(" ", strip=True).split())
                ad = _parse_d(text)
                n += 1
                if not title or not ad or ad < start or ad > end:
                    continue
                if not _is_target(title):
                    continue
                key = f"{ad}|{title}"
                if key in seen:
                    continue
                seen.add(key)
                rows.append(_row(company, title, ad.isoformat(), urljoin("https://www.hanaw.com", a["href"])))
            if n == 0:
                break
            time.sleep(0.1)
        print(f"  kw={kw!r} total={len(rows)}")
    return rows


def collect_nhfg(start: date, end: date) -> list[dict[str, Any]]:
    company = "NH농협금융·NH농협은행"
    url = "https://www.nhfngroup.com/user/indexSub.do?codyMenuSeq=1102093359&siteId=nhfngroup"
    rows: list[dict[str, Any]] = []
    r = S.get(url, timeout=30)
    soup = BeautifulSoup(r.text, "lxml")
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=True)
        if not a:
            continue
        title = " ".join(a.get_text().split()).strip()
        text = " ".join(tr.get_text(" ", strip=True).split())
        ad = _parse_d(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), urljoin("https://www.nhfngroup.com", a["href"])))
    print(f"[NHFG] hits={len(rows)}")
    for x in rows:
        print(" ", x["announce_date"], x["title"][:60])
    return rows


def collect_shinhansec(start: date, end: date) -> list[dict[str, Any]]:
    company = "신한투자증권"
    url = "https://bbs2.shinhansec.com/board/message/list.do?boardName=itbusiness&gubun=new_ir"
    rows: list[dict[str, Any]] = []
    try:
        r = S.get(url, timeout=30)
        soup = BeautifulSoup(r.text, "lxml")
    except Exception as e:  # noqa: BLE001
        print("[신한투자] ERR", e)
        return rows
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip()
        parent = a.find_parent("tr") or a.find_parent("li")
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_d(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), url))
    print(f"[신한투자] hits={len(rows)}")
    return rows


def collect_kiwoom(start: date, end: date) -> list[dict[str, Any]]:
    company = "키움증권"
    url = "https://www3.kiwoom.com/h/ir/info/VAnnounceInfoView"
    rows: list[dict[str, Any]] = []
    try:
        r = S.get(url, timeout=30)
        soup = BeautifulSoup(r.text, "lxml")
    except Exception as e:  # noqa: BLE001
        print("[키움] ERR", e)
        return rows
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip()
        parent = a.find_parent("tr") or a.find_parent("li")
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_d(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), url))
    print(f"[키움] hits={len(rows)}")
    return rows


def main() -> None:
    end = date.today()
    start = _cutoff(end)
    all_rows: list[dict[str, Any]] = []
    for fn in (collect_hanaw, collect_nhfg, collect_shinhansec, collect_kiwoom):
        all_rows.extend(fn(start, end))
    store = merge_history_hits(all_rows, today=end)
    payload = build_history_payload(store)
    (DOCS / "history-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    years: dict[str, int] = {}
    by_co: dict[str, int] = {}
    for it in store.get("items") or []:
        years[str(it.get("announce_date") or "")[:4]] = years.get(str(it.get("announce_date") or "")[:4], 0) + 1
        by_co[str(it.get("company") or "")] = by_co.get(str(it.get("company") or ""), 0) + 1
    print(f"count={store.get('count')} added={store.get('added')}")
    print("by_year", dict(sorted(years.items())))
    print("by_company", sorted(by_co.items(), key=lambda x: -x[1])[:25])


if __name__ == "__main__":
    main()
