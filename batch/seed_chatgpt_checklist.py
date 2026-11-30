"""6년 cutoff 적용 + 누락 기관/검증된 공고 시드 + KB 재검색 + 목록 대조."""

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

from batch.history import (  # noqa: E402
    HISTORY_YEARS,
    _cutoff,
    build_history_payload,
    merge_history_hits,
)
from survey import (  # noqa: E402
    HEADERS,
    TARGET_KEYWORDS_DISPLAY,
    _is_target,
    _parse_date,
    g2b_notice_url,
)

DOCS = PROPOSAL_ROOT / "docs"
RESULTS = PROPOSAL_ROOT / "webapp" / "data" / "results.json"
S = requests.Session()
S.headers.update(HEADERS)

NEW_ORGS = [
    ("수협은행", "https://suhyup.co.kr/bbs/suhyup/23/artclList.do", "수협은행", True),
    ("신한카드", "https://www.shinhancard.com", "신한카드", False),
    ("KB국민카드", "https://card.kbcard.com/SVC/DVIEW/HSEMCXCRSCTC0001", "KB국민카드", False),
    ("KDB캐피탈", "https://www.kdbcap.co.kr", "KDB캐피탈", True),
    ("우리금융지주", "https://www.woorifg.com", "우리금융지주", False),
    ("서민금융진흥원", "https://www.kinfa.or.kr", "서민금융진흥원", True),
    ("우정사업조달센터", "https://www.g2b.go.kr", "우정사업조달센터", True),
]


def _row(company: str, title: str, announce: str, deadline: str, link: str) -> dict[str, Any]:
    return {
        "company": company,
        "title": title[:200],
        "announce_date": announce,
        "deadline": deadline or "-",
        "link": link,
        "hit": True,
    }


def _g2b(no: str) -> str:
    return g2b_notice_url(no, "000")


# 공개 원문으로 날짜·번호 확인된 건만
SEEDS: list[tuple[str, str, str, str, str]] = [
    (
        "서민금융진흥원",
        "시장리스크 관리시스템 ASP 도입 용역",
        "2026-05-06",
        "2026-05-20",
        _g2b("R26BK01504922"),
    ),
    (
        "서민금융진흥원",
        "시장리스크 관리시스템 ASP 도입 용역 (재공고)",
        "2026-05-19",
        "2026-06-02",
        "https://www.bidpro.co.kr/n0_ipchal/konggo/svc/konggo_view.asp?num=3104148",
    ),
    (
        "우정사업조달센터",
        "우체국금융 시장리스크 산출방식 체계 및 부가적 관리지표 개선 연구용역",
        "2026-07-28",
        "2026-08-11",
        _g2b("R26BK01655019"),
    ),
    (
        "한국주택금융공사",
        "시장리스크 측정시스템 고도화",
        "2025-07-02",
        "2025-07-25",
        _g2b("R25BK00883418"),
    ),
    (
        "한국주택금융공사",
        "시장리스크 측정시스템 고도화 용역 감리",
        "2025-07-09",
        "2025-07-24",
        "https://www.hf.go.kr/ko/sub05/sub05_06.do",
    ),
    (
        "수협은행",
        "리스크관리 고도화 프로젝트",
        "2024-07-08",
        "2024-07-18",
        "https://biz.suhyup-bank.com/ib20/mnu/CBM00970?boardGroup=0&boardTable=0&num=5701",
    ),
    (
        "수협은행",
        "리스크관리 고도화 프로젝트 (재공고)",
        "2024-07-19",
        "2024-08-01",
        "https://biz.suhyup-bank.com/ib20/mnu/CBM00970?boardGroup=0&boardTable=0&num=5713",
    ),
    (
        "KB금융그룹·KB국민은행",
        "[IT감리] 바젤3 시장리스크 위험가중자산 산출 프로세스 구축 감리용역 구매를 위한 제안요청 공고",
        "2021-06-08",
        "-",
        "https://omoney.kbstar.com/quics?page=C018592",
    ),
    (
        "수협은행",
        "신용리스크 내부등급법 승인 프로젝트 사업 업체 선정",
        "2021-08-11",
        "2021-09-01",
        "https://www.suhyup-bank.com/ib20/mnu/PBM01055?boardGroup=0&boardTable=0&num=4419",
    ),
]


def ensure_orgs_in_results() -> None:
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    existing = {r.get("company") for r in data.get("rows") or []}
    max_no = 0
    for r in data.get("rows") or []:
        try:
            max_no = max(max_no, int(str(r.get("no") or "0").split("-")[0]))
        except ValueError:
            pass
    added = 0
    for company, url, org_key, prefer in NEW_ORGS:
        if company in existing:
            continue
        max_no += 1
        added += 1
        row = {
            "no": str(max_no),
            "company": company,
            "public_list": "Y" if prefer else "N",
            "title": "공고 없음",
            "announce_date": "-",
            "deadline": "-",
            "budget": "-",
            "note": "조사대상 신규 추가 (6년 이력 보강)",
            "link": url,
            "source": "board",
            "hit": False,
            "list_link": url,
            "official_link": url,
            "org_key": org_key,
        }
        if prefer:
            row["prefer_g2b"] = True
        data["rows"].append(row)
    RESULTS.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"results.json orgs added={added} total_rows={len(data['rows'])}")


def collect_kb(start: date, end: date) -> list[dict[str, Any]]:
    company = "KB금융그룹·KB국민은행"
    url = "https://omoney.kbstar.com/quics?page=C018592&CC=b031439:b031439"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    kws = list(dict.fromkeys([*TARGET_KEYWORDS_DISPLAY, "리스크", "바젤", "시장리스크", "ALM", "신용평가"]))
    print(f"[KB 6y] kws={len(kws)}")
    for kw in kws:
        for page in range(1, 10):
            payload = {
                "listPage": "quics?page=C018592",
                "boardId": "648",
                "compId": "b031439",
                "bbsMode": "list",
                "viewPage": str(page),
                "searchCondition": "title",
                "searchStr": kw,
            }
            try:
                r = S.post(url, data=payload, timeout=30)
                r.raise_for_status()
            except Exception as e:  # noqa: BLE001
                print(" KB ERR", kw, e)
                break
            soup = BeautifulSoup(r.text, "lxml")
            found = 0
            for tr in soup.find_all("tr"):
                a = tr.find("a", href=True)
                if not a:
                    continue
                title = " ".join(a.get_text().split()).strip().strip("「」[]")
                text = " ".join(tr.get_text(" ", strip=True).split())
                ad = _parse_date(text.replace(".", "-"))
                if not title or not ad or ad < start or ad > end:
                    continue
                if not _is_target(title):
                    continue
                href = a.get("href") or ""
                m = re.search(r"articleId=(\d+)", href)
                link = (
                    "https://omoney.kbstar.com/quics?page=C018592&boardId=648"
                    f"&compId=b031439&articleId={m.group(1)}&bbsMode=view"
                    if m
                    else "https://omoney.kbstar.com/quics?page=C018592"
                )
                key = f"{ad}|{title}"
                if key in seen:
                    continue
                seen.add(key)
                rows.append(_row(company, title, ad.isoformat(), "-", link))
                found += 1
            if found == 0 and page > 1:
                break
            time.sleep(0.12)
    print(f" KB hits={len(rows)}")
    return rows


def check_list(items: list[dict[str, Any]]) -> None:
    checks = [
        (2026, "산업은행", "BIS"),
        (2026, "산업은행", "위험회피"),
        (2026, "IBK기업", "여신포트폴리오"),
        (2026, "수출입", "신용평가모형"),
        (2026, "IBK연금", "K-ICS"),
        (2026, "iM라이프", "K-ICS"),
        (2026, "서민", "시장리스크"),
        (2026, "우정", "시장리스크"),
        (2025, "주택금융", "시장리스크"),
        (2024, "수협", "리스크관리"),
        (2022, "농협", "금리"),
        (2022, "신한카드", "ALM"),
        # ChatGPT 표는 2022였으나 공개 공고는 2021-08-11
        (2021, "수협", "내부등급"),
        (2021, "KB", "시장리스크"),
        # FRTB = 바젤3 시장리스크 산출 (KB 감리 등)
        (2021, "", "바젤3시장리스크"),
        (2021, "신한", "ALM"),
        (2021, "우리금융", "신용리스크"),
        (2021, "하나", "RWA"),
        (2021, "KDB캐피탈", "신용평가"),
        (2021, "국민카드", "ALM"),
    ]

    def norm(s: str) -> str:
        return re.sub(r"[\s·･∙•\(\)\-_/]+", "", str(s).lower())

    print("\n=== ChatGPT 목록 재대조 ===")
    ok = miss = 0
    for year, org, kw in checks:
        hits = []
        for it in items:
            y = str(it.get("announce_date") or "")[:4]
            blob = norm(f"{it.get('company','')} {it.get('title','')}")
            if org and norm(org) not in blob:
                continue
            if kw and norm(kw) not in blob:
                # FRTB 별칭
                if kw == "바젤3시장리스크" and ("frtb" in blob or ("바젤3" in blob and "시장리스크" in blob)):
                    pass
                elif kw == "내부등급" and ("irb" in blob or "내부등급법" in blob):
                    pass
                else:
                    continue
            try:
                ydiff = abs(int(year) - int(y or "0"))
            except ValueError:
                ydiff = 99
            score = 2 if ydiff == 0 else (1 if ydiff <= 1 else 0)
            if score == 0:
                continue
            hits.append((score, y, it.get("company"), (it.get("title") or "")[:55]))
        hits.sort(reverse=True)
        if hits:
            pick = hits[0]
            mark = "✓" if pick[0] >= 2 else "△"
            print(f"{mark} {year} {org or '—'}/{kw}: {pick[1]} {pick[2]} | {pick[3]}")
            if pick[0] >= 2:
                ok += 1
            else:
                miss += 1
        else:
            print(f"✗ {year} {org or '—'}/{kw}: 없음")
            miss += 1
    print(f"summary matched≈{ok} missing≈{miss}")


def main() -> None:
    print(f"HISTORY_YEARS={HISTORY_YEARS}")
    ensure_orgs_in_results()
    end = date.today()
    start = _cutoff(end)
    print(f"window {start} ~ {end}")

    rows = [_row(*s) for s in SEEDS]
    rows.extend(collect_kb(start, end))

    store = merge_history_hits(rows, today=end)
    payload = build_history_payload(store)
    (DOCS / "history-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # history.html template refresh
    src = PROPOSAL_ROOT / "batch" / "templates" / "history.html"
    if src.is_file():
        (DOCS / "history.html").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    years: dict[str, int] = {}
    for it in store.get("items") or []:
        years[str(it.get("announce_date") or "")[:4]] = years.get(str(it.get("announce_date") or "")[:4], 0) + 1
    print(f"history count={store.get('count')} added={store.get('added')} by_year={dict(sorted(years.items()))}")
    check_list(store.get("items") or [])


if __name__ == "__main__":
    main()
