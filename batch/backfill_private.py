"""은행·증권·보험 공식 게시판 키워드/페이징 수집 → history 병합."""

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
    _cutoff,
    build_history_payload,
    merge_history_hits,
)
from survey import (  # noqa: E402
    HEADERS,
    TARGET_KEYWORDS,
    TARGET_KEYWORDS_DISPLAY,
    _is_target,
    _parse_date,
    fetch_kfb_notices,
    fetch_lssec_notices,
    fetch_modoobid,
    fetch_nextsec_notices,
    fetch_shinhan_notices,
    filter_period,
    upgrade_target_notices_to_g2b,
)

DOCS = PROPOSAL_ROOT / "docs"
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

# 게시판 검색용 추가 키워드 (표시용과 별개)
SEARCH_KWS = list(
    dict.fromkeys(
        [
            *TARGET_KEYWORDS_DISPLAY,
            "리스크",
            "바젤",
            "시장리스크",
            "신용리스크",
            "운영리스크",
            "위험가중",
            "내부등급",
            "RWA",
            "IFRS9",
            "IFRS17",
            "킥스",
            "지급여력",
            "헤지",
            "시가평가",
            "채권평가",
            "MBS",
        ]
    )
)


def _iso(d: date | None) -> str:
    return d.isoformat() if d else "-"


def _row(company: str, title: str, announce: str, deadline: str, link: str) -> dict[str, Any]:
    return {
        "company": company,
        "title": title.strip()[:200],
        "announce_date": announce,
        "deadline": deadline or "-",
        "link": link,
        "hit": True,
    }


def _parse_board_date(text: str) -> date | None:
    return _parse_date(text.replace(".", "-"))


# ---------- KB국민은행 ----------
def collect_kb(start: date, end: date) -> list[dict[str, Any]]:
    company = "KB금융그룹·KB국민은행"
    url = "https://omoney.kbstar.com/quics?page=C018592&CC=b031439:b031439"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    print(f"[KB] keywords={len(SEARCH_KWS)}")
    for kw in SEARCH_KWS:
        for page in range(1, 8):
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
                r = SESSION.post(url, data=payload, timeout=30)
                r.raise_for_status()
            except Exception as e:  # noqa: BLE001
                print(f"  KB ERR {kw} p{page}: {e}")
                break
            soup = BeautifulSoup(r.text, "lxml")
            found = 0
            for tr in soup.find_all("tr"):
                a = tr.find("a", href=True)
                if not a:
                    continue
                title = " ".join(a.get_text().split()).strip()
                title = title.strip("「」[]")
                text = " ".join(tr.get_text(" ", strip=True).split())
                ad = _parse_board_date(text)
                if not title or not ad:
                    continue
                if ad < start or ad > end:
                    continue
                if not _is_target(title):
                    continue
                href = a.get("href") or ""
                link = urljoin("https://omoney.kbstar.com/", href) if href.startswith("quics") else (
                    f"https://omoney.kbstar.com/quics?page=C018592&boardId=648&compId=b031439&{href.lstrip('?')}"
                    if href.startswith("?")
                    else "https://omoney.kbstar.com/quics?page=C018592"
                )
                # articleId from href if present
                m = re.search(r"articleId=(\d+)", href)
                if m:
                    link = (
                        "https://omoney.kbstar.com/quics?page=C018592&boardId=648"
                        f"&compId=b031439&articleId={m.group(1)}&bbsMode=view"
                    )
                key = f"{ad}|{title}"
                if key in seen:
                    continue
                seen.add(key)
                rows.append(_row(company, title, ad.isoformat(), "-", link))
                found += 1
            if found == 0 and page > 1:
                break
            time.sleep(0.15)
        print(f"  KB kw={kw!r} total_so_far={len(rows)}")
    return rows


# ---------- 우리FIS ----------
def collect_woori(start: date, end: date) -> list[dict[str, Any]]:
    company = "우리금융그룹·우리은행"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    print("[우리FIS]")
    for page in range(1, 60):
        url = f"https://www.woorifis.com/kor/company/announceList?pageIndex={page}"
        try:
            r = SESSION.get(url, timeout=30)
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            print("  ERR", e)
            break
        soup = BeautifulSoup(r.text, "lxml")
        page_items = 0
        oldest: date | None = None
        for tr in soup.find_all("tr"):
            a = tr.find("a", href=True)
            if not a:
                continue
            title = " ".join(a.get_text().split()).strip().strip("\"“”")
            text = " ".join(tr.get_text(" ", strip=True).split())
            ad = _parse_board_date(text)
            if not title or not ad:
                continue
            page_items += 1
            oldest = ad if oldest is None else min(oldest, ad)
            if ad < start or ad > end:
                continue
            if not _is_target(title):
                continue
            link = urljoin("https://www.woorifis.com", a["href"])
            key = f"{ad}|{title}"
            if key in seen:
                continue
            seen.add(key)
            rows.append(_row(company, title, ad.isoformat(), "-", link))
        print(f"  page={page} items={page_items} hits={len(rows)} oldest={oldest}")
        if not page_items or (oldest and oldest < start):
            break
        time.sleep(0.12)
    return rows


# ---------- 농협 입찰 ----------
def collect_nh(start: date, end: date) -> list[dict[str, Any]]:
    company = "NH농협금융·NH농협은행"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    print("[농협입찰]")
    for page in range(1, 120):
        url = f"https://www.nonghyup.com/ecenter/bid/bidList.do?pageIndex={page}"
        try:
            r = SESSION.get(url, timeout=30)
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            print("  ERR", e)
            break
        soup = BeautifulSoup(r.text, "lxml")
        page_items = 0
        oldest: date | None = None
        for tr in soup.find_all("tr"):
            a = tr.find("a", href=True)
            if not a:
                continue
            title = " ".join(a.get_text().split()).strip()
            text = " ".join(tr.get_text(" ", strip=True).split())
            ad = _parse_board_date(text)
            if not title or not ad:
                continue
            page_items += 1
            oldest = ad if oldest is None else min(oldest, ad)
            if ad < start or ad > end:
                continue
            if not _is_target(title):
                continue
            link = urljoin("https://www.nonghyup.com", a["href"]) if a["href"] not in ("#", "#none") else url
            key = f"{ad}|{title}"
            if key in seen:
                continue
            seen.add(key)
            rows.append(_row(company, title, ad.isoformat(), "-", link))
        if page % 10 == 0 or page_items == 0:
            print(f"  page={page} items={page_items} hits={len(rows)} oldest={oldest}")
        if not page_items or (oldest and oldest < start):
            break
        time.sleep(0.1)
    return rows


# ---------- NH금융지주 ----------
def collect_nhfg(start: date, end: date) -> list[dict[str, Any]]:
    company = "NH농협금융·NH농협은행"
    url = "https://www.nhfngroup.com/user/indexSub.do?codyMenuSeq=1102093359&siteId=nhfngroup"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[NHFG] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=True)
        if not a:
            continue
        title = " ".join(a.get_text().split()).strip()
        text = " ".join(tr.get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        link = urljoin("https://www.nhfngroup.com", a["href"])
        rows.append(_row(company, title, ad.isoformat(), "-", link))
    print(f"[NHFG] hits={len(rows)}")
    return rows


# ---------- 하나증권 ----------
def collect_hanaw(start: date, end: date) -> list[dict[str, Any]]:
    company = "하나증권"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    print("[하나증권]")
    for page in range(1, 40):
        try:
            r = SESSION.get(
                "https://www.hanaw.com/corebbs5/bidAnnuce/list/list.cmd",
                params={"curPage": page, "startDate": "00000000", "endDate": "99999999"},
                timeout=30,
            )
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            print("  ERR", e)
            break
        soup = BeautifulSoup(r.text, "lxml")
        # list rows often in table/li; date near title
        page_n = 0
        for a in soup.find_all("a", href=True):
            if "view.cmd" not in a["href"]:
                continue
            title = " ".join(a.get_text().split()).strip()
            title = re.sub(r"^\[(입찰|제안|재공고)[^\]]*\]\s*", "", title)
            title = re.sub(r"^\[재공고\]\s*", "", title)
            parent = a.find_parent(["tr", "li", "div"])
            text = " ".join((parent or a).get_text(" ", strip=True).split())
            ad = _parse_board_date(text)
            page_n += 1
            if not title or len(title) < 4:
                continue
            if not _is_target(title):
                continue
            # 날짜 없으면 스킵하지 말고 page 메타에서 — 없으면 제외
            if not ad:
                continue
            if ad < start or ad > end:
                continue
            link = urljoin("https://www.hanaw.com", a["href"])
            key = f"{ad}|{title}"
            if key in seen:
                continue
            seen.add(key)
            rows.append(_row(company, title, ad.isoformat(), "-", link))
        print(f"  page={page} links={page_n} hits={len(rows)}")
        if page_n == 0:
            break
        time.sleep(0.12)
    return rows


# ---------- 메리츠증권 ----------
def collect_meritz(start: date, end: date) -> list[dict[str, Any]]:
    company = "메리츠증권"
    url = "https://home.imeritz.com/bbs/BbsList.go?bbsGrpId=bascGrp&bbsId=bidding"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[메리츠] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for a in soup.find_all("a", href=True):
        if "BbsRead" not in a["href"]:
            continue
        title = " ".join(a.get_text().split()).strip()
        title = re.sub(r"^\[입찰공고\]\s*", "", title)
        parent = a.find_parent(["tr", "li", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), "-", urljoin("https://home.imeritz.com", a["href"])))
    print(f"[메리츠] hits={len(rows)}")
    return rows


# ---------- 미래에셋 ----------
def collect_mirae(start: date, end: date) -> list[dict[str, Any]]:
    company = "미래에셋증권"
    url = "https://securities.miraeasset.com/bbs/board/message/list.do?categoryId=1959"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[미래] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip()
        if "입찰" not in title and "공고" not in title:
            continue
        parent = a.find_parent(["tr", "li", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), "-", url))
    print(f"[미래] hits={len(rows)}")
    return rows


# ---------- KB증권 ----------
def collect_kbsec(start: date, end: date) -> list[dict[str, Any]]:
    company = "KB증권"
    url = "https://bbs.kbsec.com/BBS/45"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[KB증권] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip().strip("「」")
        if len(title) < 6:
            continue
        parent = a.find_parent(["tr", "li", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), "-", url))
    print(f"[KB증권] hits={len(rows)}")
    return rows


# ---------- 롯데손보 / IBK연금 / DB손보 ----------
def collect_lotteins(start: date, end: date) -> list[dict[str, Any]]:
    company = "롯데손해보험"
    url = "https://www.lotteins.co.kr/web/C/D/cdl0220.jsp"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[롯데손보] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip()
        parent = a.find_parent(["tr", "li", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), "-", url))
    print(f"[롯데손보] hits={len(rows)}")
    return rows


def collect_ibki(start: date, end: date) -> list[dict[str, Any]]:
    company = "IBK연금보험"
    url = "https://www.ibki.co.kr/process/HP_PBANO_MGMT_PEL_LIST?pbano_sctn_cod=0006"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[IBKI] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip()
        parent = a.find_parent(["tr", "li", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not title or not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        rows.append(_row(company, title, ad.isoformat(), "-", url))
    print(f"[IBKI] hits={len(rows)}")
    return rows


def collect_dbins(start: date, end: date) -> list[dict[str, Any]]:
    company = "DB손해보험"
    url = "https://idbins.com/pc/bizxpress/contentTemplet/cmy/pr/an/list.jsp"
    rows: list[dict[str, Any]] = []
    try:
        r = SESSION.get(url, timeout=30)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        print("[DB손보] ERR", e)
        return rows
    soup = BeautifulSoup(r.text, "lxml")
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split()).strip()
        if "입찰" not in title and "공고" not in title:
            continue
        parent = a.find_parent(["tr", "li", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        ad = _parse_board_date(text)
        if not ad or ad < start or ad > end:
            continue
        if not _is_target(title):
            continue
        link = urljoin("https://idbins.com", a["href"])
        rows.append(_row(company, title, ad.isoformat(), "-", link))
    print(f"[DB손보] hits={len(rows)}")
    return rows


# ---------- 하나은행 새소식 (kebhana) ----------
def collect_hana(start: date, end: date) -> list[dict[str, Any]]:
    company = "하나금융그룹·하나은행"
    rows: list[dict[str, Any]] = []
    # 목록이 JS일 수 있어 키워드 웹검색으로 확인된 건 + 목록 시도
    seeds = [
        (
            "바젤III PSMOR 대응 운영리스크 관리 체계 개선 개발을 위한 제안 공고",
            "2025-08-12",
            "https://www.kebhana.com/cont/news/news01/news0101/1510278_118324.jsp",
        ),
    ]
    for title, announce, link in seeds:
        ad = _parse_date(announce)
        if not ad or ad < start or ad > end:
            continue
        if _is_target(title):
            rows.append(_row(company, title, ad.isoformat(), "-", link))
    # 목록 페이지 시도
    for url in [
        "https://www.kebhana.com/cont/news/news01/index.jsp",
        "https://www.kebhana.com/cont/news/news01/news0101/index.jsp",
    ]:
        try:
            r = SESSION.get(url, timeout=25)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            for a in soup.find_all("a", href=True):
                title = " ".join(a.get_text().split()).strip()
                if len(title) < 8:
                    continue
                parent = a.find_parent(["tr", "li", "div"])
                text = " ".join((parent or a).get_text(" ", strip=True).split())
                ad = _parse_board_date(text)
                if not ad or ad < start or ad > end:
                    continue
                if not _is_target(title):
                    continue
                rows.append(_row(company, title, ad.isoformat(), "-", urljoin("https://www.kebhana.com", a["href"])))
        except Exception:  # noqa: BLE001
            continue
    print(f"[하나은행] hits={len(rows)}")
    return rows


# ---------- 모두입찰 공공기관 + 기존 fetcher ----------
PUBLIC_ORGS = [
    ("IBK기업은행", "중소기업은행"),
    ("한국산업은행", "한국산업은행"),
    ("한국수출입은행", "한국수출입은행"),
    ("금융감독원", "금융감독원"),
    ("금융위원회", "금융위원회"),
    ("한국은행", "한국은행"),
    ("한국거래소", "(주)한국거래소"),
    ("한국거래소", "(주)한국거래소 서울사옥"),
    ("금융결제원", "금융결제원"),
    ("한국예탁결제원", "한국예탁결제원"),
    ("예금보험공사", "예금보험공사"),
    ("한국자산관리공사", "한국자산관리공사"),
    ("한국주택금융공사", "한국주택금융공사"),
    ("신용보증기금", "신용보증기금"),
    ("기술보증기금", "기술보증기금"),
    ("한국해양진흥공사", "한국해양진흥공사"),
    ("한국교직원공제회", "한국교직원공제회"),
    ("은행연합회", "전국은행연합회"),
]


def collect_modoobid_public(start: date, end: date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    print("[modoobid public]")
    for company, org in PUBLIC_ORGS:
        raw = fetch_modoobid(org)
        if raw and raw[0].get("error"):
            print(f"  {org}: ERR")
            continue
        period = filter_period(raw, start, end)
        hits = upgrade_target_notices_to_g2b([n for n in period if _is_target(str(n.get("title") or ""))])
        for n in hits:
            rows.append(
                _row(
                    company,
                    str(n.get("title") or ""),
                    str(n.get("posted") or "-"),
                    str(n.get("deadline") or "-"),
                    str(n.get("link") or ""),
                )
            )
        print(f"  {org}: in5y={len(period)} hits={len(hits)}")
        time.sleep(0.2)
    return rows


def collect_official_fetchers(start: date, end: date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for company, fn in [
        ("신한금융그룹·신한은행", fetch_shinhan_notices),
        ("은행연합회", fetch_kfb_notices),
        ("넥스트증권", fetch_nextsec_notices),
        ("LS증권", fetch_lssec_notices),
    ]:
        try:
            raw = fn()
        except Exception as e:  # noqa: BLE001
            print(company, "ERR", e)
            continue
        period = filter_period(raw, start, end)
        hits = upgrade_target_notices_to_g2b([n for n in period if _is_target(str(n.get("title") or ""))])
        for n in hits:
            rows.append(
                _row(
                    company,
                    str(n.get("title") or ""),
                    str(n.get("posted") or "-"),
                    "-",
                    str(n.get("link") or ""),
                )
            )
        print(f"[fetcher {company}] hits={len(hits)}")
    return rows


def main() -> None:
    end = date.today()
    start = _cutoff(end)
    print(f"window {start} ~ {end}")
    all_rows: list[dict[str, Any]] = []
    collectors = [
        collect_kb,
        collect_woori,
        collect_nh,
        collect_nhfg,
        collect_hanaw,
        collect_meritz,
        collect_mirae,
        collect_kbsec,
        collect_lotteins,
        collect_ibki,
        collect_dbins,
        collect_hana,
        collect_modoobid_public,
        collect_official_fetchers,
    ]
    for fn in collectors:
        try:
            got = fn(start, end)
            print(f" -> {fn.__name__}: {len(got)}")
            all_rows.extend(got)
        except Exception as e:  # noqa: BLE001
            print(f"FAIL {fn.__name__}: {e}")

    print(f"\ncollected={len(all_rows)}")
    store = merge_history_hits(all_rows, today=end)
    payload = build_history_payload(store)
    (DOCS / "history-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    years: dict[str, int] = {}
    by_co: dict[str, int] = {}
    for it in store.get("items") or []:
        y = str(it.get("announce_date") or "")[:4]
        years[y] = years.get(y, 0) + 1
        c = str(it.get("company") or "")
        by_co[c] = by_co.get(c, 0) + 1
    print(f"history count={store.get('count')} added={store.get('added')}")
    print("by_year", dict(sorted(years.items())))
    print("by_company top:", sorted(by_co.items(), key=lambda x: -x[1])[:20])


if __name__ == "__main__":
    main()
