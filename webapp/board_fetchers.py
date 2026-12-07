"""기관 공식 게시판 전수 수집기 (키워드 미필터).

survey.refresh_survey 가 period filter / 목표분야 hit 판정을 한다.
"""

from __future__ import annotations

import re
import time
from datetime import date, timedelta
from typing import Any, Callable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

# 일반 공지·채용 혼합 게시판에서 입찰성만 남길 때
_BID_HINT = re.compile(
    r"(입찰|제안요청|제안\s*공고|RFP|재공고|구매\s*공고|용역\s*(계약|선정|공고)|"
    r"사업자\s*선정|협력사\s*선정|업체\s*선정|모집\s*공고|입찰공고)",
    re.I,
)


def _parse_date(text: str) -> date | None:
    m = re.search(r"(20\d{2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _item(title: str, posted: date, link: str) -> dict[str, Any]:
    return {
        "title": title[:200],
        "posted": posted.isoformat(),
        "link": link,
        "source": "official",
    }


def _err(exc: Exception) -> list[dict[str, Any]]:
    return [{"error": str(exc), "title": "", "posted": None}]


def _get(url: str, **kwargs: Any) -> requests.Response:
    return requests.get(url, headers=HEADERS, timeout=25, **kwargs)


def _post(url: str, data: dict[str, Any] | None = None, **kwargs: Any) -> requests.Response:
    return requests.post(url, headers=HEADERS, data=data or {}, timeout=25, **kwargs)


def _looks_bid(title: str) -> bool:
    return bool(_BID_HINT.search(title))


def _paginate_until(
    fetch_page: Callable[[int], list[tuple[str, date, str]]],
    *,
    max_pages: int = 12,
    oldest_keep: date | None = None,
) -> list[dict[str, Any]]:
    """페이지 함수 → (title, date, link) 목록. 오래된 날짜면 중단."""
    if oldest_keep is None:
        # 최근 1개월 + 여유
        today = date.today()
        y, m, d = today.year, today.month, today.day
        if m == 1:
            oldest_keep = date(y - 1, 12, d) - timedelta(days=7)
        else:
            from calendar import monthrange

            oldest_keep = date(y, m - 1, min(d, monthrange(y, m - 1)[1])) - timedelta(days=7)

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        try:
            rows = fetch_page(page)
        except requests.RequestException as e:
            if not items:
                return _err(e)
            break
        if not rows:
            break
        page_oldest: date | None = None
        added = 0
        for title, posted, link in rows:
            title = " ".join(title.split()).strip()
            if len(title) < 4:
                continue
            page_oldest = posted if page_oldest is None else min(page_oldest, posted)
            key = f"{posted.isoformat()}|{title}"
            if key in seen:
                continue
            seen.add(key)
            items.append(_item(title, posted, link))
            added += 1
        if added == 0:
            break
        if page_oldest and page_oldest < oldest_keep:
            break
        time.sleep(0.08)
    return items


# ----- 개별 기관 -----


def fetch_woori_notices() -> list[dict[str, Any]]:
    list_url = "https://www.woorifis.com/kor/company/announceList"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"pageIndex": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.select("table.list_tbl01 tbody tr"):
            a = tr.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            link = urljoin("https://www.woorifis.com", a["href"])
            out.append((title, d, link))
        return out

    return _paginate_until(page)


def fetch_nh_notices(*, securities_only: bool = False) -> list[dict[str, Any]]:
    """농협 전자조달 입찰. securities_only면 제목에 (증권) 포함만."""

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(
            "https://www.nonghyup.com/ecenter/bid/bidList.do",
            params={"pageIndex": n},
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.find_all("tr"):
            a = tr.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if securities_only and "(증권)" not in title and "증권)" not in title:
                continue
            if not securities_only and False:
                pass
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            href = a.get("href") or ""
            link = (
                urljoin("https://www.nonghyup.com", href)
                if href not in ("#", "#none", "")
                else "https://www.nonghyup.com/ecenter/bid/bidList.do"
            )
            out.append((title, d, link))
        return out

    return _paginate_until(page, max_pages=20)


def fetch_mirae_notices() -> list[dict[str, Any]]:
    list_url = (
        "https://securities.miraeasset.com/bbs/board/message/list.do?categoryId=1959"
    )

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"curPage": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.select("table.bbs_linetype2 tbody tr"):
            a = tr.find("a", href=True) or tr.find("a", id=re.compile(r"^bbsTitle"))
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if "입찰" not in title and "공고" not in title:
                continue
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            m = re.search(r"view\(['\"]?(\d+)", str(a.get("href") or "") + str(a.get("onclick") or ""))
            link = list_url
            if m:
                link = (
                    "https://securities.miraeasset.com/bbs/board/message/"
                    f"view.do?messageId={m.group(1)}&categoryId=1959"
                )
            out.append((title, d, link))
        return out

    return _paginate_until(page)


def fetch_shinhansec_notices() -> list[dict[str, Any]]:
    list_url = (
        "https://bbs2.shinhansec.com/board/message/list.do"
        "?boardName=itbusiness&gubun=new_ir"
    )

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"curPage": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.select("table.tblList01 tbody tr") or soup.find_all("tr"):
            a = tr.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, list_url))
        return out

    return _paginate_until(page)


def fetch_hanaw_notices() -> list[dict[str, Any]]:
    list_url = "https://www.hanaw.com/corebbs5/bidAnnuce/list/list.cmd"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(
            list_url,
            params={"curPage": n, "startDate": "00000000", "endDate": "99999999"},
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for li in soup.select("div.list ul li"):
            a = li.find("a", href=True)
            if not a or "view.cmd" not in (a.get("href") or ""):
                continue
            title = a.get_text(" ", strip=True)
            title = re.sub(r"^\[(입찰|제안|재공고)[^\]]*\]\s*", "", title).strip()
            date_el = li.select_one("em.date")
            text = (date_el.get_text(" ", strip=True) if date_el else "") + " " + li.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, urljoin("https://www.hanaw.com", a["href"])))
        return out

    return _paginate_until(page)


def fetch_meritzsec_notices() -> list[dict[str, Any]]:
    list_url = (
        "https://home.imeritz.com/bbs/BbsList.go?bbsGrpId=bascGrp&bbsId=bidding"
    )

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"pageNum": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.find_all("tr"):
            a = tr.find("a", href=True)
            if not a or "BbsRead" not in (a.get("href") or ""):
                continue
            title = re.sub(r"^\[입찰공고\]\s*", "", a.get_text(" ", strip=True)).strip()
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, urljoin("https://home.imeritz.com", a["href"])))
        return out

    return _paginate_until(page)


def fetch_kbsec_notices() -> list[dict[str, Any]]:
    list_url = "https://bbs.kbsec.com/BBS/45"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _post(list_url, data={"pageNo": str(n)})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for li in soup.select("ul.list-body > li.list-item") or soup.find_all("li"):
            a = li.find("a", href=True) or li.find("a")
            if not a:
                continue
            title = a.get_text(" ", strip=True).strip("「」")
            text = li.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d or len(title) < 6:
                continue
            out.append((title, d, list_url))
        return out

    return _paginate_until(page)


def fetch_lotteins_notices() -> list[dict[str, Any]]:
    list_url = "https://www.lotteins.co.kr/web/C/D/cdl0220.jsp"

    def page(n: int) -> list[tuple[str, date, str]]:
        # 첫 페이지만 확실히 동작; page>1 은 goPage POST 시도
        if n == 1:
            resp = _get(list_url)
        else:
            resp = _post(list_url, data={"page": str(n), "currentPage": str(n)})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.select("table.new_tb_default02 tbody tr") or soup.find_all("tr"):
            a = tr.find("a", href=True) or tr.find("a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d or len(title) < 6:
                continue
            m = re.search(r"goViewPage\([\"']?(\d+)", str(a.get("href") or "") + str(a.get("onclick") or ""))
            link = list_url
            if m:
                link = f"{list_url}?seq={m.group(1)}"
            out.append((title, d, link))
        return out

    return _paginate_until(page, max_pages=5)


def fetch_ibki_notices() -> list[dict[str, Any]]:
    list_url = (
        "https://www.ibki.co.kr/process/HP_PBANO_MGMT_PEL_LIST?pbano_sctn_cod=0006"
    )

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"pagenum": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.select("table.tbl_list tbody tr") or soup.find_all("tr"):
            a = tr.find("a", href=True) or tr.find("a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, list_url))
        return out

    return _paginate_until(page)


def fetch_dbins_notices() -> list[dict[str, Any]]:
    """DB손보 공지 — 입찰성 제목만."""
    list_url = "https://idbins.com/pc/bizxpress/contentTemplet/cmy/pr/an/list.jsp"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"pageNum": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for a in soup.select("a.product") or soup.find_all("a", href=True):
            title = a.get_text(" ", strip=True)
            if not _looks_bid(title):
                continue
            parent = a.find_parent(["tr", "li", "div"])
            text = " ".join((parent or a).get_text(" ", strip=True).split())
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, urljoin("https://idbins.com", a.get("href") or list_url)))
        return out

    return _paginate_until(page)


def fetch_suhyup_notices() -> list[dict[str, Any]]:
    list_url = "https://suhyup.co.kr/bbs/suhyup/23/artclList.do"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _post(list_url, data={"page": str(n)})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.select("table.board-link-list tbody tr") or soup.find_all("tr"):
            a = tr.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            title = re.sub(r"\s*새글\s*$", "", title).strip()
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, urljoin("https://suhyup.co.kr", a["href"])))
        return out

    return _paginate_until(page)


def fetch_kbinsure_notices() -> list[dict[str, Any]]:
    """KB손보 구매포탈 로그인 화면의 공개 입찰 목록(최신만)."""
    url = "https://sp.kbinsure.co.kr/splogin.jsp"
    try:
        resp = _get(url)
        resp.raise_for_status()
    except requests.RequestException as e:
        return _err(e)
    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a.get("href") or ""
        if "openBidItem" not in href and "openBidItem" not in (a.get("onclick") or ""):
            continue
        title = a.get_text(" ", strip=True)
        title = re.sub(r"\s*20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*$", "", title).strip()
        parent = a.find_parent(["li", "tr", "div"])
        text = " ".join((parent or a).get_text(" ", strip=True).split())
        d = _parse_date(text.replace(".", "-").replace("/", "-"))
        if not d or len(title) < 4:
            continue
        key = f"{d}|{title}"
        if key in seen:
            continue
        seen.add(key)
        items.append(_item(title, d, url))
    return items


def fetch_kdic_notices() -> list[dict[str, Any]]:
    list_url = "https://www.kdic.or.kr/di/pbcr/selectPbcrNtcList.do"

    def page(n: int) -> list[tuple[str, date, str]]:
        # curPage POST는 1페이지가 아닌 결과로 밀리는 경우가 있어 GET 우선
        if n == 1:
            resp = _get(list_url)
        else:
            resp = _get(list_url, params={"curPage": n, "pageIndex": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.find_all("tr"):
            a = tr.find("a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if not _looks_bid(title):
                continue
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            blob = str(a.get("href") or "") + str(a.get("onclick") or "") + text
            m = re.search(r"detailView\((\d+)\)", blob)
            link = list_url
            if m:
                link = f"https://www.kdic.or.kr/di/pbcr/selectPbcrNtcView.do?ntcSn={m.group(1)}"
            out.append((title, d, link))
        return out

    return _paginate_until(page, max_pages=3)


def fetch_kamco_notices() -> list[dict[str, Any]]:
    list_url = "https://www.kamco.or.kr/portal/bbs/list.do?mId=0701020000&ptIdx=480"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _post(list_url, data={"page": str(n)})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for tr in soup.find_all("tr"):
            a = tr.find("a", href=True) or tr.find("a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if len(title) < 6:
                continue
            text = tr.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, list_url))
        return out

    return _paginate_until(page)


def fetch_ibksystem_notices() -> list[dict[str, Any]]:
    list_url = "https://www.ibksystem.co.kr/board?brdId=BRD002"
    try:
        resp = _get(list_url)
        resp.raise_for_status()
    except requests.RequestException as e:
        return _err(e)
    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    rows = soup.select("div.bbs-list-row") or soup.find_all("tr")
    for row in rows:
        a = row.find("a", href=True)
        if not a:
            continue
        title = a.get_text(" ", strip=True)
        text = row.get_text(" ", strip=True)
        d = _parse_date(text.replace(".", "-"))
        if not d or len(title) < 4:
            continue
        key = f"{d}|{title}"
        if key in seen:
            continue
        seen.add(key)
        items.append(_item(title, d, urljoin("https://www.ibksystem.co.kr", a["href"])))
    return items


def fetch_fsc_notices() -> list[dict[str, Any]]:
    """금융위 알림 — 입찰성만."""
    list_url = "https://www.fsc.go.kr/no010104"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"curPage": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for li in soup.select("ul > li"):
            a = li.find("a", href=True)
            day = li.select_one("div.day")
            if not a or not day:
                continue
            title = a.get_text(" ", strip=True)
            if not _looks_bid(title):
                continue
            d = _parse_date(day.get_text(" ", strip=True).replace(".", "-"))
            if not d:
                continue
            out.append((title, d, urljoin("https://www.fsc.go.kr", a["href"])))
        return out

    return _paginate_until(page)


def fetch_ktcu_notices() -> list[dict[str, Any]]:
    list_url = "https://www.ktcu.or.kr/IN/IPW-INE-100201"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _post(list_url, data={"curPage": str(n)})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for li in soup.select("div.report-news li") or soup.select("li"):
            tit = li.select_one(".tit") or li.find(["a", "button", "span"])
            date_el = li.select_one(".date")
            if not tit:
                continue
            title = tit.get_text(" ", strip=True)
            text = (date_el.get_text(" ", strip=True) if date_el else "") + " " + li.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d or len(title) < 4:
                continue
            out.append((title, d, list_url))
        return out

    return _paginate_until(page)


def fetch_hana_notices() -> list[dict[str, Any]]:
    """하나은행 새소식 — 입찰성만. www.kebhana.com 사용."""
    list_url = "https://www.kebhana.com/cont/news/news01/index.jsp"

    def page(n: int) -> list[tuple[str, date, str]]:
        resp = _get(list_url, params={"pageno": n})
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        out: list[tuple[str, date, str]] = []
        for li in soup.select("ul.news_list > li") or soup.find_all("li"):
            a = li.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if not _looks_bid(title):
                continue
            text = li.get_text(" ", strip=True)
            d = _parse_date(text.replace(".", "-"))
            if not d:
                continue
            out.append((title, d, urljoin("https://www.kebhana.com", a["href"])))
        return out

    return _paginate_until(page)


FETCHER_MAP: dict[str, Callable[[], list[dict[str, Any]]]] = {
    "woori": fetch_woori_notices,
    "nh": lambda: fetch_nh_notices(securities_only=False),
    "nhsec": lambda: fetch_nh_notices(securities_only=True),
    "mirae": fetch_mirae_notices,
    "shinhansec": fetch_shinhansec_notices,
    "hanaw": fetch_hanaw_notices,
    "meritzsec": fetch_meritzsec_notices,
    "kbsec": fetch_kbsec_notices,
    "lotteins": fetch_lotteins_notices,
    "ibki": fetch_ibki_notices,
    "dbins": fetch_dbins_notices,
    "suhyup": fetch_suhyup_notices,
    "kbinsure": fetch_kbinsure_notices,
    "kdic": fetch_kdic_notices,
    "kamco": fetch_kamco_notices,
    "ibksystem": fetch_ibksystem_notices,
    "fsc": fetch_fsc_notices,
    "ktcu": fetch_ktcu_notices,
    "hana": fetch_hana_notices,
}
