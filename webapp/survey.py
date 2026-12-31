"""최근 1개월 입찰공고 재조회.

수집 우선순위:
1) 기관·계열·정부 공식 게시판
2) 모두입찰 등 중계 사이트 (보조)
"""

from __future__ import annotations

import json
import re
import threading
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

from board_fetchers import FETCHER_MAP

DATA_PATH = Path(__file__).parent / "data" / "results.json"
RESULTS_MD = Path(__file__).parent.parent / "results.md"

# 중계·보조 수집 채널
AGGREGATOR_HOSTS = (
    "modoobid.co.kr",
    "00data.kr",
    "narais.com",
    "bidpro.co.kr",
    "sankun.com",
    "jodaln.com",
)

# 공식 입찰·공고 목록 URL (홈페이지 금지). prefer_g2b면 중계 hit→나라장터 승격.
OFFICIAL_BOARDS: dict[str, dict[str, Any]] = {
    # 은행·지주
    "KB금융그룹·KB국민은행": {
        "url": "https://omoney.kbstar.com/quics?page=C018592",
        "fetcher": "kb",
    },
    "신한금융그룹·신한은행": {
        "url": "https://www.shinhangroup.com/kr/pr/notice",
        "fetcher": "shinhan",
    },
    "하나금융그룹·하나은행": {
        "url": "https://www.kebhana.com/cont/news/news01/index.jsp",
        "fetcher": "hana",
    },
    "우리금융그룹·우리은행": {
        "url": "https://www.woorifis.com/kor/company/announceList",
        "fetcher": "woori",
    },
    "NH농협금융·NH농협은행": {
        "url": "https://www.nonghyup.com/ecenter/bid/bidList.do",
        "fetcher": "nh",
    },
    "IBK기업은행": {
        "url": "https://www.ibk.co.kr/cyber/noticeListCyber.ibk?pageId=IR03010400",
        "org_key": "중소기업은행",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국산업은행": {
        "url": "https://www.alio.go.kr/item/itemOrganList.do?apbaId=C0210&reportFormRootNo=B1030",
        "org_key": "한국산업은행",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국수출입은행": {
        "url": "https://www.alio.go.kr/item/itemOrganList.do?apbaId=C0223&reportFormRootNo=B1030",
        "org_key": "한국수출입은행",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    # 증권
    "미래에셋증권": {
        "url": "https://securities.miraeasset.com/bbs/board/message/list.do?categoryId=1959",
        "fetcher": "mirae",
    },
    "한국투자증권": {
        "url": "https://securities.koreainvestment.com/main/customer/notice/Notice.jsp",
    },
    "NH투자증권": {
        "url": "https://www.nonghyup.com/ecenter/bid/bidList.do",
        "fetcher": "nhsec",
    },
    "삼성증권": {
        "url": "https://www.samsungsecurities.co.kr/kor/invest/notice.do",
    },
    "KB증권": {
        "url": "https://bbs.kbsec.com/BBS/45",
        "fetcher": "kbsec",
    },
    "신한투자증권": {
        "url": "https://bbs2.shinhansec.com/board/message/list.do?boardName=itbusiness&gubun=new_ir",
        "fetcher": "shinhansec",
    },
    "하나증권": {
        "url": "https://www.hanaw.com/corebbs5/bidAnnuce/list/list.cmd",
        "fetcher": "hanaw",
    },
    "키움증권": {
        "url": "https://www3.kiwoom.com/h/ir/info/VAnnounceInfoView",
    },
    "메리츠증권": {
        "url": "https://home.imeritz.com/bbs/BbsList.go?bbsGrpId=bascGrp&bbsId=bidding",
        "fetcher": "meritzsec",
    },
    "IBK투자증권": {
        "url": "https://www.ibksystem.co.kr/board?brdId=BRD002",
        "fetcher": "ibksystem",
    },
    "넥스트증권": {
        "url": "https://next-securities.com/content/Getcontent.do?content=4000503",
        "fetcher": "nextsec",
    },
    "LS증권": {
        "url": "https://ir.ls-sec.co.kr/companykor/overview/bidInfo.jsp",
        "fetcher": "lssec",
    },
    # 생명
    "삼성생명": {
        "url": "https://nepass.samsunglife.com/login",
    },
    "한화생명": {
        "url": "https://gaps.hanwhalife.com/cmm/form/login",
    },
    "교보생명": {
        "url": "https://keps.kyobo.co.kr:447/epro/spLogin.do",
    },
    "신한라이프": {
        "url": "https://www.shinhanlife.co.kr/hp/cdhi0510.do",
    },
    "KB라이프": {
        "url": "https://www.kblife.co.kr/customer-common/managementPublicNoticeOffice.do",
    },
    "iM라이프": {
        "url": "https://www.imlifeins.co.kr",
    },
    "IBK연금보험": {
        "url": "https://www.ibki.co.kr/process/HP_PBANO_MGMT_PEL_LIST?pbano_sctn_cod=0006",
        "fetcher": "ibki",
        "prefer_g2b": True,
    },
    # 카드·캐피탈·상호금융·공공금융
    "수협은행": {
        "url": "https://suhyup.co.kr/bbs/suhyup/23/artclList.do",
        "org_key": "수협은행",
        "fetcher": "suhyup",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "신한카드": {
        "url": "https://www.shinhancard.com",
        "org_key": "신한카드",
    },
    "KB국민카드": {
        "url": "https://card.kbcard.com/SVC/DVIEW/HSEMCXCRSCTC0001",
        "org_key": "KB국민카드",
    },
    "KDB캐피탈": {
        "url": "https://www.kdbcap.co.kr",
        "org_key": "KDB캐피탈",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "우리금융지주": {
        "url": "https://www.woorifg.com",
        "org_key": "우리금융지주",
    },
    "서민금융진흥원": {
        "url": "https://www.kinfa.or.kr",
        "org_key": "서민금융진흥원",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "우정사업조달센터": {
        "url": "https://www.g2b.go.kr",
        "org_key": "우정사업조달센터",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    # 손해
    "삼성화재": {
        "url": "https://www.samsungfire.com/vh/page/VH.HPIF0100.do",
    },
    "DB손해보험": {
        "url": "https://idbins.com/pc/bizxpress/contentTemplet/cmy/pr/an/list.jsp",
        "fetcher": "dbins",
    },
    "현대해상": {
        "url": "https://www.hi.co.kr/serviceAction.do?menuId=200000",
    },
    "KB손해보험": {
        "url": "https://sp.kbinsure.co.kr/splogin.jsp",
        "fetcher": "kbinsure",
    },
    "메리츠화재": {
        "url": "https://www.meritzfire.com/footer/notice.do",
    },
    "한화손해보험": {
        "url": "https://www.hwgeneralins.com/intro/ir/general-list.do",
    },
    "롯데손해보험": {
        "url": "https://www.lotteins.co.kr/web/C/D/cdl0220.jsp",
        "fetcher": "lotteins",
    },
    # 공공·유관
    "금융감독원": {
        "url": "https://www.fss.or.kr/fss/bbs/B0000191/list.do?menuNo=200222",
        "fetcher": "fss",
        "org_key": "금융감독원",
        "g2b_direct": True,
    },
    "금융위원회": {
        "url": "https://www.fsc.go.kr/no010104",
        "org_key": "금융위원회",
        "fetcher": "fsc",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국은행": {
        "url": "https://www.bok.or.kr/portal/bbs/B0000235/list.do?menuNo=200786",
        "org_key": "한국은행",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국거래소": {
        "url": "https://info.krx.co.kr/board/KRX06040000T3/bbs",
        "org_key": "(주)한국거래소",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "금융결제원": {
        "url": "https://www.kftc.or.kr/notice/bidAll",
        "org_key": "금융결제원",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국예탁결제원": {
        "url": "https://www.ksd.or.kr/ko/about-ksd/ksd-news/bid-notice",
        "org_key": "한국예탁결제원",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "예금보험공사": {
        "url": "https://www.kdic.or.kr/di/pbcr/selectPbcrNtcList.do",
        "org_key": "예금보험공사",
        "fetcher": "kdic",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국자산관리공사": {
        "url": "https://www.kamco.or.kr/portal/bbs/list.do?mId=0701020000&ptIdx=480",
        "org_key": "한국자산관리공사",
        "fetcher": "kamco",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국주택금융공사": {
        "url": "https://www.hf.go.kr/ko/sub05/sub05_06.do",
        "org_key": "한국주택금융공사",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "신용보증기금": {
        "url": "https://www.alio.go.kr/item/itemOrganList.do?apbaId=C0091&reportFormRootNo=B1030",
        "org_key": "신용보증기금",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "기술보증기금": {
        "url": "https://www.alio.go.kr/item/itemOrganList.do?apbaId=C0038&reportFormRootNo=B1030",
        "org_key": "기술보증기금",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국해양진흥공사": {
        "url": "https://www.kobc.or.kr/ebz/kor/bbs/list.do?mId=0603000000&ptIdx=264",
        "org_key": "한국해양진흥공사",
        "fetcher": "kobc",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "한국교직원공제회": {
        "url": "https://www.ktcu.or.kr/IN/IPW-INE-100201",
        "org_key": "한국교직원공제회",
        "fetcher": "ktcu",
        "prefer_g2b": True,
        "g2b_direct": True,
    },
    "은행연합회": {
        "url": "https://www.kfb.or.kr/news/info_notice.php",
        "fetcher": "kfb",
        "org_key": "전국은행연합회",
    },
}

BID_NO_RE = re.compile(r"(R\d{2}[A-Z]{2}\d{5,})(?:-(\d{3}))?")


def is_aggregator_url(url: str | None) -> bool:
    u = (url or "").lower()
    return any(h in u for h in AGGREGATOR_HOSTS)


def g2b_notice_url(bid_no: str, bid_ord: str | None = None) -> str:
    """나라장터 입찰공고 상세 딥링크."""
    no = (bid_no or "").strip()
    ord_ = (bid_ord or "000").strip() or "000"
    return (
        "https://www.g2b.go.kr/link/PNPE027_01/single/"
        f"?bidPbancNo={no}&bidPbancOrd={ord_}"
    )


def parse_bid_no(text: str) -> tuple[str, str] | None:
    m = BID_NO_RE.search(text or "")
    if not m:
        return None
    return m.group(1), (m.group(2) or "000")


def extract_bid_no_from_page(url: str) -> tuple[str, str] | None:
    """중계 상세에서 나라장터 공고번호 추출."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except requests.RequestException:
        return None
    return parse_bid_no(resp.text)


def upgrade_notice_to_g2b(notice: dict[str, Any]) -> dict[str, Any]:
    """중계 링크를 나라장터 원문으로 승격. 마감은 중계에서 먼저 확보."""
    link = str(notice.get("link") or "").strip()
    if not is_aggregator_url(link):
        return notice
    if notice.get("bid_no"):
        bid = str(notice["bid_no"])
        ord_ = str(notice.get("bid_ord") or "000")
        out = {**notice, "link": g2b_notice_url(bid, ord_), "source": "g2b"}
        return out

    # 마감·공고번호는 중계 상세에서
    deadline = notice.get("deadline")
    if not deadline or deadline == "-":
        found = fetch_deadline_for_notice(notice)
        if found:
            deadline = found

    parsed = extract_bid_no_from_page(link)
    if not parsed:
        if deadline:
            return {**notice, "deadline": deadline}
        return notice

    bid, ord_ = parsed
    out = {
        **notice,
        "bid_no": bid,
        "bid_ord": ord_,
        "link": g2b_notice_url(bid, ord_),
        "source": "g2b",
        "aggregator_link": link,
    }
    if deadline:
        out["deadline"] = deadline
    return out


def upgrade_notices_to_g2b(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """중계 링크를 나라장터 원문 링크로 교체 (전체 공고, 목표분야 여부와 무관)."""
    out: list[dict[str, Any]] = []
    for n in notices:
        if is_aggregator_url(n.get("link")):
            out.append(upgrade_notice_to_g2b(n))
        else:
            out.append(n)
    return out


def upgrade_target_notices_to_g2b(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """하위호환: 전체 공고에 나라장터 승격 적용."""
    return upgrade_notices_to_g2b(notices)


# 페이지 '목표분야 판별'에 노출하는 기준 키워드와 동일하게 유지
TARGET_KEYWORDS = [
    "시장리스크", "FRTB", "RWA", "위험가중자산", "ALM", "K-ICS", "KICS", "IFRS", "RMS", "리스크관리",
    "리스크맵", "Risk-Map", "Risk Map",
    "외환", "FX", "환율", "환리스크", "통화위험", "외화위험",
    "외환헤지", "환헤지", "헤지정책", "헤지 전략",
    "헤지회계", "위험회피", "FVO", "파생", "공정가치", "가격평가",
    "산금채", "자기자본비율", "자본규제",
    "신용리스크", "신용평가", "IRB", "PD", "LGD", "EAD",
    "부도율", "여신포트폴리오", "스트레스테스트", "스트레스 테스트",
]

# UI 표기용 (검색 동의어 KICS·스트레스 테스트 공백형은 숨김)
TARGET_KEYWORDS_DISPLAY = [
    "시장리스크", "FRTB", "RWA", "ALM", "K-ICS", "IFRS", "RMS", "리스크관리",
    "외환", "FX", "환율", "환리스크", "통화위험", "외화위험",
    "외환헤지", "환헤지", "헤지정책", "헤지 전략",
    "헤지회계", "위험회피", "FVO", "파생", "공정가치", "가격평가",
    "산금채", "자기자본비율", "자본규제",
    "신용리스크", "신용평가", "IRB", "PD", "LGD", "EAD",
    "부도율", "여신포트폴리오", "스트레스테스트",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

_lock = threading.Lock()
_state: dict[str, Any] = {
    "status": "idle",
    "message": "",
    "progress": 0,
    "total": 0,
}


def get_refresh_state() -> dict[str, Any]:
    with _lock:
        return dict(_state)


def _set_state(**kwargs: Any) -> None:
    with _lock:
        _state.update(kwargs)


def load_data() -> dict[str, Any]:
    with DATA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def save_data(data: dict[str, Any]) -> None:
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    with DATA_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    write_results_md(data)


def period_last_month(today: date | None = None) -> tuple[date, date]:
    """기준일로부터 정확히 1개월 전 ~ 기준일."""
    from calendar import monthrange

    end = today or date.today()
    y, m, d = end.year, end.month, end.day
    if m == 1:
        start = date(y - 1, 12, min(d, monthrange(y - 1, 12)[1]))
    else:
        start = date(y, m - 1, min(d, monthrange(y, m - 1)[1]))
    return start, end


def _parse_date(text: str) -> date | None:
    # 2026-11-27 / 2026.11.27 / 2026. 11. 27 (점·하이픈 뒤 공백 허용)
    m = re.search(r"(20\d{2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _norm_kw_text(text: str) -> str:
    """공백·중점 제거해 '리스크 관리' ↔ '리스크관리' 매칭."""
    return re.sub(r"[\s·･∙•]+", "", str(text or ""))


def _is_target(title: str) -> bool:
    t = title.upper()
    tn = _norm_kw_text(t)
    title_n = _norm_kw_text(title)
    for k in TARGET_KEYWORDS:
        ku = k.upper()
        kn = _norm_kw_text(ku)
        # 짧은 영문 약어(PD/LGD 등)는 단어 경계로 매칭 (PDF 오탐 방지)
        if len(ku) <= 3 and ku.isascii() and ku.isalpha():
            if re.search(rf"(?<![A-Z0-9]){re.escape(ku)}(?![A-Z0-9])", t):
                return True
        elif ku in t or k in title or kn in tn or kn in title_n:
            return True
    return False


def fetch_modoobid(org_name: str) -> list[dict[str, Any]]:
    """기관 공개목록에서 개별 공고 상세 URL(/bid/…)을 추출."""
    import time as _time

    list_url = f"https://www.modoobid.co.kr/bid/org/{quote(org_name)}"
    last_err: Exception | None = None
    resp = None
    for attempt in range(4):
        try:
            resp = requests.get(list_url, headers=HEADERS, timeout=25)
            if resp.status_code == 429:
                _time.sleep(1.5 * (attempt + 1))
                continue
            resp.raise_for_status()
            break
        except requests.RequestException as e:
            last_err = e
            _time.sleep(1.0 * (attempt + 1))
            resp = None
    else:
        return [{"error": str(last_err or "modoobid 429"), "title": "", "posted": None}]
    if resp is None:
        return [{"error": str(last_err or "modoobid 실패"), "title": "", "posted": None}]

    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = str(a.get("href") or "").strip()
        if not re.match(r"^/bid/[A-Za-z0-9]+/\d{4}", href):
            continue
        detail = urljoin("https://www.modoobid.co.kr", href)
        if detail in seen:
            continue
        text = " ".join((a.get_text() or "").split())
        m_title = re.search(r"(?:물품|용역|공사)\s+(.+?)(?:\s+전국|\s+서울|\s+부산|\s+게시\s+20)", text)
        if m_title:
            title = m_title.group(1).strip()
        else:
            title = re.sub(r"^(물품|용역|공사)\s+", "", text).strip()
            title = re.split(r"\s+전국|\s+서울|\s+부산|\s+게시\s+20", title)[0].strip()
        if len(title) < 4:
            continue
        posted = None
        m_date = re.search(r"게시\s+(20\d{2}-\d{2}-\d{2})", text)
        if m_date:
            posted = m_date.group(1)
        seen.add(detail)
        items.append({
            "title": title[:200],
            "posted": posted,
            "link": detail,
        })

    _time.sleep(0.35)
    return items


def fetch_g2b_notices(org_name: str, start: date, end: date) -> list[dict[str, Any]]:
    """나라장터 공개 입찰공고 화면의 검색 요청을 직접 호출한다 (API 키 불필요)."""
    endpoint = "https://www.g2b.go.kr/pn/pnp/pnpe/BidPbac/selectBidPbacScrollTypeList.do"
    session = requests.Session()
    try:
        session.get("https://www.g2b.go.kr/", headers=HEADERS, timeout=25).raise_for_status()
    except requests.RequestException as exc:
        return [{"error": f"나라장터 접속 실패: {exc}", "title": "", "posted": None}]

    headers = {
        **HEADERS,
        "Accept": "application/json",
        "Content-Type": "application/json;charset=UTF-8",
        "Origin": "https://www.g2b.go.kr",
        "Referer": "https://www.g2b.go.kr/",
        "menu-info": '{"menuNo":"01175","menuCangVal":"PNPE001_01",'
        '"bsneClsfCd":"%EC%97%85130026","scrnNo":"00941"}',
    }
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + timedelta(days=6), end)
        start_index = 1
        seen_pages: set[tuple[tuple[str, str], ...]] = set()
        while start_index <= 2001:
            query = {
                "untyBidPbancNo": "", "bidPbancNo": "", "bidPbancOrd": "",
                "prcmBsneUntyNoOrd": "",
                "prcmBsneSeCd": "0000 조070001 조070002 조070003 조070004 조070005 민079999",
                "bidPbancNm": "", "pbancPstgDt": "", "ldocNoVal": "",
                "bidPrspPrce": "", "ctrtDmndRcptNo": "", "dmstcOvrsSeCd": "",
                "pbancKndCd": "공440002", "ctrtTyCd": "", "bidCtrtMthdCd": "",
                "scsbdMthdCd": "", "fromBidDt": chunk_start.strftime("%Y%m%d"),
                "toBidDt": chunk_end.strftime("%Y%m%d"), "minBidPrspPrce": "",
                "maxBidPrspPrce": "", "bsneAllYn": "Y", "frcpYn": "Y",
                "rsrvYn": "Y", "laseYn": "Y", "untyGrpGb": "", "dmstNm": org_name,
                "pbancPicNm": "", "odnLmtLgdngCd": "", "odnLmtLgdngNm": "",
                "intpCd": "", "intpNm": "", "dtlsPrnmNo": "", "dtlsPrnmNm": "",
                "slprRcptDdlnYn": "", "lcrtTyCd": "", "isMas": "", "isElpdt": "",
                "oderInstUntyGrpNo": "", "esdacYn": "", "infoSysCd": "정010029",
                "contxtSeCd": "콘010006", "bidDateType": "R", "brcoOrgnCd": "",
                "deptOrgnCd": "", "isShop": "", "srchTy": "0", "cangParmVal": "",
                "currentPage": "", "recordCountPerPage": "100",
                "startIndex": start_index, "endIndex": start_index + 99,
            }
            try:
                response = session.post(
                    endpoint,
                    json={"dlBidPbancLstM": query},
                    headers=headers,
                    timeout=15,
                )
                response.raise_for_status()
                payload = response.json()
                if payload.get("ErrorCode") not in (None, 0, "0"):
                    raise ValueError(payload.get("ErrorMsg") or "나라장터 검색 오류")
            except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
                return [{"error": f"나라장터 검색 실패: {exc}", "title": "", "posted": None}]
            rows = payload.get("result") or []
            page_signature = tuple(
                (str(raw.get("bidPbancNo") or ""), str(raw.get("bidPbancNm") or ""))
                for raw in rows
            )
            if page_signature in seen_pages:
                break
            seen_pages.add(page_signature)
            for raw in rows:
                bid_no = str(raw.get("bidPbancNo") or raw.get("untyBidPbancNo") or "").strip()
                bid_ord = str(raw.get("bidPbancOrd") or "000").strip().zfill(3)
                title = str(raw.get("bidPbancNm") or "").strip()
                if not title:
                    continue
                agency = " ".join(str(raw.get(k) or "").strip() for k in (
                    "dmstNm", "dminstNm", "dminsttNm", "ntceInsttNm", "ntceInstNm",
                    "oderInstNm", "orderInsttNm", "insttNm",
                ))
                norm_org = re.sub(r"[\s()·㈜주식회사]+", "", org_name).lower()
                norm_agency = re.sub(r"[\s()·㈜주식회사]+", "", agency).lower()
                if norm_org and (
                    not norm_agency
                    or (norm_org not in norm_agency and norm_agency not in norm_org)
                ):
                    continue
                posted_raw = str(raw.get("pbancPstgDt") or raw.get("bidNtceDt") or "")
                identity = (bid_no, bid_ord) if bid_no else (title, posted_raw)
                if identity in seen:
                    continue
                seen.add(identity)
                posted = posted_raw[:10].replace(".", "-") if posted_raw else None
                items.append({
                    "title": title,
                    "posted": posted,
                    "deadline": str(raw.get("bidClseDt") or raw.get("bidEndDt") or "").replace(".", "-") or None,
                    "bid_no": bid_no,
                    "bid_ord": bid_ord,
                    "link": g2b_notice_url(bid_no, bid_ord) if bid_no else endpoint,
                    "source": "g2b",
                })
            if len(rows) < 100:
                break
            start_index += 100
        chunk_start = chunk_end + timedelta(days=1)
    return items


def fetch_fss_notices() -> list[dict[str, Any]]:
    """금융감독원 공식 공개입찰 게시판."""
    list_url = "https://www.fss.or.kr/fss/bbs/B0000191/list.do?menuNo=200222"
    try:
        resp = requests.get(list_url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as e:
        return [{"error": str(e), "title": "", "posted": None}]

    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=True)
        if not a:
            continue
        text = " ".join(tr.get_text(" ", strip=True).split())
        m_date = re.search(r"(20\d{2}-\d{2}-\d{2})", text)
        if not m_date:
            continue
        title = " ".join((a.get_text() or "").split()).strip()
        title = re.sub(r"^\[?입찰\s*재공고\]?\s*", "", title)
        title = re.sub(r"^[\(\[]?입찰공고[\)\]]?\s*", "", title)
        title = title.strip()
        if len(title) < 4:
            continue
        href = str(a.get("href") or "").strip()
        detail = urljoin("https://www.fss.or.kr", href)
        if detail in seen:
            continue
        seen.add(detail)
        items.append({
            "title": title[:200],
            "posted": m_date.group(1),
            "link": detail,
            "source": "official",
        })
    return items


def fetch_kobc_notices() -> list[dict[str, Any]]:
    """한국해양진흥공사 공식 입찰공고 게시판."""
    list_url = "https://www.kobc.or.kr/ebz/kor/bbs/list.do?mId=0603000000&ptIdx=264"
    try:
        resp = requests.get(list_url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as e:
        return [{"error": str(e), "title": "", "posted": None}]

    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tr in soup.find_all("tr"):
        text = " ".join(tr.get_text(" ", strip=True).split())
        m_date = re.search(r"(20\d{2}-\d{2}-\d{2})", text)
        if not m_date:
            continue
        a = tr.find("a", href=True)
        title = " ".join(((a.get_text() if a else "") or "").split()).strip()
        if not title:
            # 번호 제거 후 제목 추정
            title = re.sub(r"^\d+\s+", "", text)
            title = re.sub(r"\s+관리자\s+20\d{2}-\d{2}-\d{2}.*$", "", title).strip()
        title = re.sub(r"^\[(?:입찰공고|사전규격|조달물자[^\]]*)\]\s*", "", title).strip()
        if len(title) < 4:
            continue
        href = str((a.get("href") if a else "") or "").strip()
        if href and href not in ("#", "javascript:;") and not href.startswith("javascript:"):
            detail = urljoin(list_url, href)
        else:
            detail = list_url
        key = f"{title}|{m_date.group(1)}"
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "title": title[:200],
            "posted": m_date.group(1),
            "link": detail,
            "source": "official",
        })
    return items


def fetch_lssec_notices() -> list[dict[str, Any]]:
    """LS증권 IR 입찰공고 (목록 + 상세 작성일)."""
    list_url = "https://ir.ls-sec.co.kr/companykor/overview/bidInfo.jsp"
    try:
        resp = requests.get(list_url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as e:
        return [{"error": str(e), "title": "", "posted": None}]

    soup = BeautifulSoup(resp.text, "lxml")
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = str(a.get("href") or "").strip()
        if "view.jsp" not in href or "board_seq=" not in href:
            continue
        title = " ".join((a.get_text() or "").split()).strip()
        title = re.sub(r'^"+|"+$', "", title)
        title = re.sub(r"\s*(?:재)?입찰공고\s*$", "", title).strip(' "')
        if len(title) < 4:
            continue
        detail = urljoin(list_url, href)
        if detail in seen:
            continue
        seen.add(detail)
        candidates.append((title, detail))
        if len(candidates) >= 15:
            break

    items: list[dict[str, Any]] = []
    for title, detail in candidates:
        posted = None
        try:
            dresp = requests.get(detail, headers=HEADERS, timeout=15)
            dresp.raise_for_status()
            m_date = re.search(
                r"(20\d{2})[./-](\d{1,2})[./-](\d{1,2})",
                BeautifulSoup(dresp.text, "lxml").get_text(" ", strip=True),
            )
            if m_date:
                posted = (
                    f"{m_date.group(1)}-"
                    f"{int(m_date.group(2)):02d}-"
                    f"{int(m_date.group(3)):02d}"
                )
        except requests.RequestException:
            posted = None
        items.append({
            "title": title[:200],
            "posted": posted,
            "link": detail,
            "source": "official",
        })
    return items


def fetch_nextsec_notices() -> list[dict[str, Any]]:
    """넥스트증권 고객센터 사업 공고."""
    list_url = "https://next-securities.com/content/Getcontent.do?content=4000503"
    try:
        resp = requests.get(list_url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as e:
        return [{"error": str(e), "title": "", "posted": None}]

    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=True)
        if not a:
            continue
        text = " ".join(tr.get_text(" ", strip=True).split())
        m_date = re.search(r"(20\d{2})[./-](\d{1,2})[./-](\d{1,2})", text)
        if not m_date:
            continue
        posted = (
            f"{m_date.group(1)}-"
            f"{int(m_date.group(2)):02d}-"
            f"{int(m_date.group(3)):02d}"
        )
        title = " ".join((a.get_text() or "").split()).strip()
        title = re.sub(r"^\[(?:재)?공고\]\s*", "", title).strip()
        if len(title) < 4:
            continue
        href = str(a.get("href") or "").strip()
        detail = urljoin("https://next-securities.com", href) if href else list_url
        key = f"{title}|{posted}"
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "title": title[:200],
            "posted": posted,
            "link": detail,
            "source": "official",
        })
    return items


def fetch_kfb_notices() -> list[dict[str, Any]]:
    """은행연합회(전국은행연합회) 공지·입찰 게시판."""
    list_url = "https://www.kfb.or.kr/news/info_notice.php"
    try:
        resp = requests.get(list_url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as e:
        return [{"error": str(e), "title": "", "posted": None}]

    soup = BeautifulSoup(resp.text, "lxml")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=True)
        if not a:
            continue
        text = " ".join(tr.get_text(" ", strip=True).split())
        m_date = re.search(r"(20\d{2})[./-](\d{1,2})[./-](\d{1,2})", text)
        if not m_date:
            continue
        posted = (
            f"{m_date.group(1)}-"
            f"{int(m_date.group(2)):02d}-"
            f"{int(m_date.group(3)):02d}"
        )
        title = " ".join((a.get_text() or "").split()).strip()
        title = re.sub(r"^\[(?:재)?입찰공고\]\s*", "", title).strip()
        if len(title) < 4:
            continue
        href = str(a.get("href") or "")
        m_idx = re.search(r"readRun\((\d+)\)", href, re.I)
        if m_idx:
            detail = f"https://www.kfb.or.kr/news/info_notice_view.php?idx={m_idx.group(1)}"
        else:
            detail = list_url
        key = f"{title}|{posted}"
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "title": title[:200],
            "posted": posted,
            "link": detail,
            "source": "official",
        })
    return items


def fetch_kb_notices() -> list[dict[str, Any]]:
    """KB국민은행 공지사항(omoney) 목록 — 페이지 순회, 키워드 미필터(전수)."""
    post_url = "https://omoney.kbstar.com/quics?page=C018592&CC=b031439:b031439"
    list_base = "https://omoney.kbstar.com/quics?page=C018592"
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    # 최근 1개월 커버용 (10건/페이지). 오래된 날짜가 나오면 중단.
    oldest_keep = period_last_month()[0] - timedelta(days=7)

    for page in range(1, 12):
        payload = {
            "listPage": "quics?page=C018592",
            "boardId": "648",
            "compId": "b031439",
            "bbsMode": "list",
            "viewPage": str(page),
            "searchCondition": "title",
            "searchStr": "",
        }
        try:
            resp = requests.post(post_url, headers=HEADERS, data=payload, timeout=25)
            resp.raise_for_status()
        except requests.RequestException as e:
            if not items:
                return [{"error": str(e), "title": "", "posted": None}]
            break

        soup = BeautifulSoup(resp.text, "lxml")
        table = soup.select_one("table.tbl_list")
        rows = (table.find_all("tr") if table else [])[1:]
        if not rows:
            break

        page_oldest: date | None = None
        page_added = 0
        for tr in rows:
            tds = tr.find_all("td")
            if len(tds) < 3:
                continue
            a = tds[1].find("a", href=True)
            if not a:
                continue
            title = " ".join((a.get_text() or "").split()).strip()
            if len(title) < 4:
                continue
            date_text = " ".join(tds[2].get_text(" ", strip=True).split())
            posted_d = _parse_date(date_text.replace(".", "-"))
            if not posted_d:
                continue
            if page_oldest is None or posted_d < page_oldest:
                page_oldest = posted_d
            href = str(a.get("href") or "").strip()
            m = re.search(r"articleId=(\d+)", href)
            if m:
                link = (
                    f"{list_base}&boardId=648&compId=b031439"
                    f"&articleId={m.group(1)}&bbsMode=view"
                )
            elif href.startswith("quics"):
                link = urljoin("https://omoney.kbstar.com/", href)
            else:
                link = list_base
            key = f"{posted_d.isoformat()}|{title}"
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "title": title[:200],
                "posted": posted_d.isoformat(),
                "link": link,
                "source": "official",
            })
            page_added += 1

        if page_added == 0:
            break
        if page_oldest and page_oldest < oldest_keep:
            break

    return items


def fetch_shinhan_notices() -> list[dict[str, Any]]:
    """신한금융그룹 PR 공지 API → 상세(boardNo) 링크."""
    api = "https://www.shinhangroup.com/api/v1/pr/notice/list"
    headers = {
        **HEADERS,
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.shinhangroup.com",
        "Referer": "https://www.shinhangroup.com/kr/pr/notice",
    }
    items: list[dict[str, Any]] = []
    try:
        resp = requests.post(
            api,
            headers=headers,
            data={
                "pageType": "FRONT",
                "lang": "KOR",
                "current": 1,
                "searchText": "",
            },
            timeout=25,
        )
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError) as e:
        return [{"error": str(e), "title": "", "posted": None}]

    rows = ((payload or {}).get("result") or {}).get("list") or []
    for row in rows:
        title = str(row.get("title") or "").strip()
        board_no = row.get("boardNo")
        if not title or board_no is None:
            continue
        # 사이트 상세는 POST only → Pages 리다이렉트로 연결
        link = f"redirect-shinhan.html?boardNo={board_no}"
        base_dt = str(row.get("baseDt") or "").replace(".", "-")
        posted = None
        d = _parse_date(base_dt)
        if d:
            posted = d.isoformat()
        items.append({
            "title": re.sub(r"^\[입찰안내\]\s*", "", title).strip(),
            "posted": posted,
            "link": link,
            "board_no": board_no,
            "source": "official",
        })
    return items


def merge_notices_prefer_official(
    official: list[dict[str, Any]],
    secondary: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """공식 공고를 우선하고, 없는 제목만 보조(모두입찰)로 채움."""
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n in official + secondary:
        if n.get("error"):
            continue
        key = _title_dedupe_key(str(n.get("title") or ""))
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(n)
    return merged


def filter_period(items: list[dict[str, Any]], start: date, end: date) -> list[dict[str, Any]]:
    out = []
    for it in items:
        if it.get("error"):
            continue
        p = it.get("posted")
        if not p:
            continue
        d = _parse_date(p) if isinstance(p, str) else p
        if d and start <= d <= end:
            out.append({**it, "posted": d.isoformat()})
    return out


def _fmt_ymd(y: str | int, m: str | int, d: str | int) -> str:
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def _fmt_deadline(ymd: str, hour: str | int | None = None, minute: str | int | None = None) -> str:
    # 화면에는 날짜만 표기 (시각 파싱 인자는 호환용으로 유지)
    _ = (hour, minute)
    return ymd


# 마감·제출 계열 (점수 높을수록 우선). 개찰은 최후 수단.
_DUE_KEYWORD_SCORES: list[tuple[str, int]] = [
    (r"투찰\s*마감(?:일(?:시)?)?", 100),
    (r"입찰\s*마감(?:일(?:시)?)?", 100),
    (r"접수\s*마감(?:일(?:시)?)?", 95),
    (r"제안서?\s*제출(?:\s*마감)?", 95),
    (r"제출\s*기한", 95),
    (r"제출\s*마감(?:일(?:시)?)?", 95),
    (r"마감\s*일(?:시)?", 90),
    (r"마감\s*시한", 90),
    (r"마감", 70),
    (r"개찰\s*일(?:시)?", 40),
    (r"개찰", 35),
]


def _deadline_body_text(text: str) -> str:
    """이전글/다음글·목록 등 본문 밖 노이즈를 잘라낸다."""
    cut = re.split(
        r"(?:^|\n)\s*(?:이전\s*글|다음\s*글|이전글|다음글|목록\s*보기|게시글\s*목록)\b",
        text,
        maxsplit=1,
    )[0]
    return cut


def _deadline_keyword_score(fragment: str) -> int:
    best = 0
    for pat, score in _DUE_KEYWORD_SCORES:
        if re.search(pat, fragment):
            best = max(best, score)
    return best


def _ymd_from_match_groups(y: str, m: str, d: str) -> str | None:
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def parse_deadline_from_text(text: str) -> str | None:
    """상세 본문/텍스트에서 마감·제출기한·개찰일 추출.

    지원 예:
    - 마감일 2026-11-26 / 마감일시: 2026.11.27 15:00
    - 입찰 마감: 2026년 11월 27일(금) 15시
    - 2026. 11. 27(금): 제안서 제출/ 입찰 마감(15시)
    - 2026년 11월 27일까지 접수 / ~ 2026.11.27. 17:00까지
    """
    if not text:
        return None

    body = _deadline_body_text(text)
    compact = re.sub(r"[ \t]+", " ", body)
    lines = [ln.strip() for ln in re.split(r"[\n\r]+", compact) if ln.strip()]
    # 줄이 과도하게 길면(한 줄 HTML) 문장 단위로도 쪼갠다
    if len(lines) <= 2 and len(compact) > 240:
        lines = [p.strip() for p in re.split(r"(?<=[.\u3002])\s+|\s*[;/|]\s*", compact) if p.strip()]

    candidates: list[tuple[int, str]] = []  # (score, ymd)

    def add(ymd: str | None, score: int) -> None:
        if not ymd or score <= 0:
            return
        candidates.append((score, ymd))

    # 1) 라벨 뒤 자유 텍스트 날짜: 마감일|마감일시|제출기한 …
    label = re.compile(
        r"(?P<label>투찰\s*마감(?:일(?:시)?)?|입찰\s*마감(?:일(?:시)?)?|접수\s*마감(?:일(?:시)?)?|"
        r"제안서?\s*제출(?:\s*마감)?|제출\s*기한|제출\s*마감(?:일(?:시)?)?|"
        r"마감\s*일(?:시)?|마감\s*시한|마감일|개찰\s*일(?:시)?|개찰일)"
        r"\s*(?:\||:|：|=)?\s*(?P<raw>[^\n|]{1,40})"
    )
    for m in label.finditer(compact):
        score = _deadline_keyword_score(m.group("label"))
        raw = m.group("raw").strip()
        if re.fullmatch(r"[-—–−ㅡ]+", raw) or raw in ("없음", "해당없음", "미정"):
            continue
        d = _parse_date(raw)
        if d:
            add(d.isoformat(), score + 5)

    # 2) 키워드 → 한글 년월일
    kw_kor = re.compile(
        r"(?P<kw>투찰\s*마감(?:일(?:시)?)?|입찰\s*마감(?:일(?:시)?)?|접수\s*마감(?:일(?:시)?)?|"
        r"제안서?\s*제출(?:\s*마감)?|제출\s*기한|제출\s*마감(?:일(?:시)?)?|"
        r"마감\s*일(?:시)?|마감\s*시한|마감|개찰\s*일(?:시)?|개찰)"
        r"\s*[:：]?\s*"
        r"(20\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"
    )
    for m in kw_kor.finditer(compact):
        add(_ymd_from_match_groups(m.group(2), m.group(3), m.group(4)), _deadline_keyword_score(m.group("kw")))

    # 3) 키워드 → 점/하이픈 날짜
    kw_dot = re.compile(
        r"(?P<kw>투찰\s*마감(?:일(?:시)?)?|입찰\s*마감(?:일(?:시)?)?|접수\s*마감(?:일(?:시)?)?|"
        r"제안서?\s*제출(?:\s*마감)?|제출\s*기한|제출\s*마감(?:일(?:시)?)?|"
        r"마감\s*일(?:시)?|마감\s*시한|마감|개찰\s*일(?:시)?|개찰)"
        r"\s*[:：]?\s*"
        r"(20\d{2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})"
    )
    for m in kw_dot.finditer(compact):
        add(_ymd_from_match_groups(m.group(2), m.group(3), m.group(4)), _deadline_keyword_score(m.group("kw")))

    # 4) 날짜 먼저 + 마감/제출 키워드 (추진일정 불릿)
    #    2026. 11. 27(금): 제안서 제출/ 입찰 마감(15시)
    #    2026년 11월 27일(금) 제안서 제출
    date_then_due_dot = re.compile(
        r"(20\d{2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})"
        r"(?:[.\s]*\([^)]*\))?\s*[:：]?\s*"
        r"(?P<rest>.{0,100})"
    )
    date_then_due_kor = re.compile(
        r"(20\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"
        r"(?:\s*\([^)]*\))?\s*[:：]?\s*"
        r"(?P<rest>.{0,100})"
    )
    for ln in lines:
        # 공고만 있는 줄은 제외
        if re.search(r"입찰\s*공고|공고일|게시일", ln) and not re.search(
            r"마감|제출|기한|개찰|접수", ln
        ):
            continue
        for rx in (date_then_due_dot, date_then_due_kor):
            m = rx.search(ln)
            if not m:
                continue
            score = _deadline_keyword_score(m.group("rest"))
            if score <= 0:
                continue
            add(_ymd_from_match_groups(m.group(1), m.group(2), m.group(3)), score)

    # 5) '~ 날짜 까지' / '날짜까지 접수·제출'
    until_pat = re.compile(
        r"(?:~|-|～)?\s*"
        r"(?:(?P<y1>20\d{2})\s*[./-]\s*(?P<m1>\d{1,2})\s*[./-]\s*(?P<d1>\d{1,2})"
        r"|(?P<y2>20\d{2})\s*년\s*(?P<m2>\d{1,2})\s*월\s*(?P<d2>\d{1,2})\s*일)"
        r"(?:[.\s]*\([^)]*\))?\s*"
        r"(?:(?P<h>\d{1,2})\s*[:：시]\s*(?P<min>\d{1,2})?\s*분?)?\s*"
        r"까지(?:\s*(?:접수|제출|마감|투찰|입찰))?"
    )
    for m in until_pat.finditer(compact):
        y = m.group("y1") or m.group("y2")
        mo = m.group("m1") or m.group("m2")
        d = m.group("d1") or m.group("d2")
        # 주변에 마감 맥락이 있으면 가산
        start = max(0, m.start() - 30)
        end = min(len(compact), m.end() + 20)
        ctx = compact[start:end]
        score = 60 + min(30, _deadline_keyword_score(ctx))
        add(_ymd_from_match_groups(y, mo, d), score)

    # 6) 기간 끝날짜: 마감/접수 맥락의 2026.11.24 ~ 2026.11.27
    range_pat = re.compile(
        r"(20\d{2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})\s*"
        r"(?:~|-|～|부터)\s*"
        r"(20\d{2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})"
    )
    for m in range_pat.finditer(compact):
        start = max(0, m.start() - 40)
        end = min(len(compact), m.end() + 40)
        ctx = compact[start:end]
        score = _deadline_keyword_score(ctx)
        if score <= 0 and not re.search(r"접수|제출|기간|일정", ctx):
            continue
        add(_ymd_from_match_groups(m.group(4), m.group(5), m.group(6)), max(score, 55))

    if not candidates:
        return None

    # 개찰만 있으면 쓰되, 마감·제출 후보가 있으면 개찰 제외
    strong = [c for c in candidates if c[0] >= 70]
    pool = strong or candidates
    # 동점 시 더 늦은 날짜(통상 마감) 우선
    pool.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return pool[0][1]


def normalize_deadline(value: Any) -> str:
    """표시용: '개찰 ' / '(마감)' / 시각 제거, 날짜만 남김."""
    text = str(value or "").strip()
    if not text or text in ("-", "확인 불가"):
        return "-"
    text = re.sub(r"^개찰\s*", "", text)
    text = re.sub(r"\s*\(마감\)\s*$", "", text)
    text = text.strip()
    d = _parse_date(text)
    if d:
        return d.isoformat()
    return text or "-"


def fetch_deadline_for_notice(notice_or_row: dict[str, Any]) -> str | None:
    """hit 상세 페이지에서 마감일 조회."""
    link = str(notice_or_row.get("link") or "").strip()
    board_no = notice_or_row.get("board_no")
    if board_no is None:
        m = re.search(r"boardNo=(\d+)", link)
        if m:
            board_no = m.group(1)

    try:
        if board_no is not None or "redirect-shinhan" in link or "shinhangroup.com" in link:
            if board_no is None:
                return None
            resp = requests.post(
                "https://www.shinhangroup.com/kr/pr/notice/detail",
                headers={
                    **HEADERS,
                    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                    "Referer": "https://www.shinhangroup.com/kr/pr/notice",
                    "Origin": "https://www.shinhangroup.com",
                },
                data={"boardNo": str(board_no), "searchText": ""},
                timeout=25,
            )
            resp.raise_for_status()
            text = BeautifulSoup(resp.text, "lxml").get_text("\n", strip=True)
            return parse_deadline_from_text(text)

        if not link.startswith("http"):
            return None

        resp = requests.get(link, headers=HEADERS, timeout=25)
        resp.raise_for_status()
        text = BeautifulSoup(resp.text, "lxml").get_text("\n", strip=True)
        return parse_deadline_from_text(text)
    except (requests.RequestException, ValueError):
        return None


def enrich_hit_deadline(row: dict[str, Any]) -> dict[str, Any]:
    """기존 마감이 비어 있으면 상세에서 채움. 표기는 날짜만."""
    cur = normalize_deadline(row.get("deadline"))
    row["deadline"] = cur
    if cur != "-":
        return row
    found = fetch_deadline_for_notice(row)
    if found:
        row["deadline"] = normalize_deadline(found)
    return row


def _title_dedupe_key(title: str) -> str:
    """재공고·재입찰 표기 제거 후 동일 사업 판별 키."""
    t = str(title or "").strip()
    t = re.sub(r"\s*[\(\[【]?\s*재공고\s*[\)\]】]?", " ", t)
    t = re.sub(r"\s*[\(\[【]?\s*재입찰\s*[\)\]】]?", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def keep_latest_notices(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """동일 사업(제목 키)은 공고일 최신 1건만 유지."""
    best: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for n in notices:
        key = _title_dedupe_key(str(n.get("title") or ""))
        if not key:
            continue
        posted = _parse_date(str(n.get("posted") or "")) or date.min
        if key not in best:
            best[key] = n
            order.append(key)
            continue
        prev = best[key]
        prev_posted = _parse_date(str(prev.get("posted") or "")) or date.min
        if posted > prev_posted:
            best[key] = n
        elif posted == prev_posted:
            # 동일일이면 재공고/재입찰 표기가 있는 쪽 우선
            cur_t = str(n.get("title") or "")
            prev_t = str(prev.get("title") or "")
            if ("재공고" in cur_t or "재입찰" in cur_t) and not (
                "재공고" in prev_t or "재입찰" in prev_t
            ):
                best[key] = n
    return [best[k] for k in order]


def _notice_to_row(
    base: dict[str, Any],
    notice: dict[str, Any],
    *,
    no: str,
    total: int,
    period_note: str,
    enrich_deadline: bool,
) -> dict[str, Any]:
    title = str(notice.get("title") or "").strip()
    is_hit = _is_target(title)
    row = deepcopy(base)
    row["no"] = no
    row["title"] = title
    row["announce_date"] = notice.get("posted") or "-"
    row["deadline"] = notice.get("deadline") or "-"
    row["budget"] = "-"
    row["list_link"] = base.get("link") or ""
    row["link"] = notice.get("link") or base.get("link") or ""
    if notice.get("board_no") is not None:
        row["board_no"] = notice.get("board_no")
    if notice.get("bid_no"):
        row["bid_no"] = notice.get("bid_no")
        row["bid_ord"] = notice.get("bid_ord") or "000"
    if notice.get("source"):
        row["source"] = notice.get("source")
    row["hit"] = is_hit
    if is_hit:
        row["note"] = f"조회기간 내 공개목록 총 {total}건 중 목표분야 해당 ({period_note})"
        if enrich_deadline:
            enrich_hit_deadline(row)
    else:
        row["note"] = f"조회기간 내 공개목록 총 {total}건 중 목표분야 미해당 ({period_note})"
    return row


def build_rows_for_company(
    base: dict[str, Any],
    notices: list[dict[str, Any]],
    start: date,
    end: date,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """기간 내 공고 → (결과 rows, 추출 전 전체 공고 rows)."""
    hits = keep_latest_notices(
        [n for n in notices if _is_target(n.get("title", ""))]
    )
    total = len(notices)
    period_note = f"{start.isoformat()}~{end.isoformat()}"
    base_no = str(base["no"]).split("-")[0]

    # 추출 전 전체 목록 (키워드 필터 없이 기간 내 공고 전부)
    all_rows: list[dict[str, Any]] = []
    for i, n in enumerate(notices):
        title = str(n.get("title") or "").strip()
        if not title:
            continue
        no = base_no if i == 0 else f"{base_no}-{i}"
        all_rows.append(
            _notice_to_row(
                base,
                n,
                no=no,
                total=total,
                period_note=period_note,
                enrich_deadline=False,
            )
        )

    if hits:
        rows = []
        for i, h in enumerate(hits):
            no = base_no if i == 0 else f"{base_no}-{i}"
            row = _notice_to_row(
                base,
                h,
                no=no,
                total=total,
                period_note=period_note,
                enrich_deadline=True,
            )
            rows.append(row)
        return rows, all_rows

    row = deepcopy(base)
    row["no"] = base_no
    row["hit"] = False
    row["list_link"] = base.get("link") or ""
    if base.get("public_list") == "N":
        row["title"] = ""
        row["note"] = ""
        row["announce_date"] = "-"
        row["deadline"] = "-"
        row["budget"] = "-"
    else:
        row["title"] = f"공고 없음 (총 {total}건)"
        row["announce_date"] = "-"
        row["deadline"] = "-"
        row["budget"] = "-"
        row["note"] = f"조회기간 내 공개목록 전수 {total}건, 목표분야 미해당 ({period_note})"
    return [row], all_rows


def refresh_survey() -> dict[str, Any]:
    data = load_data()
    start, end = period_last_month()
    _set_state(status="running", message="최근 1개월 조회 시작", progress=0, total=0)

    # 회사 단위로 묶기 (산은 7 / 7-1 등)
    companies: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for row in data["rows"]:
        key = row["company"]
        if key not in companies:
            companies[key] = deepcopy(row)
            companies[key]["no"] = str(row["no"]).split("-")[0]
            order.append(key)

    _set_state(total=len(order))
    new_rows: list[dict[str, Any]] = []
    all_notices: list[dict[str, Any]] = []

    for idx, company in enumerate(order, start=1):
        base = companies[company]
        _set_state(progress=idx, message=f"조회 중: {company} ({idx}/{len(order)})")

        official_cfg = OFFICIAL_BOARDS.get(company) or {}
        official_url = str(official_cfg.get("url") or "").strip()
        base_link = str(base.get("link") or "").strip()
        if not official_url and base_link and not is_aggregator_url(base_link):
            official_url = base_link

        if base.get("public_list") == "N":
            row = deepcopy(base)
            row["title"] = ""
            row["note"] = ""
            row["announce_date"] = "-"
            row["deadline"] = "-"
            row["budget"] = "-"
            row["hit"] = False
            if official_url:
                row["link"] = official_url
                row["list_link"] = official_url
                row["official_link"] = official_url
            new_rows.append(row)
            continue

        org_keys = base.get("org_keys") or [base.get("org_key")]
        org_keys = [k for k in org_keys if k]
        if official_cfg.get("org_key") and official_cfg["org_key"] not in org_keys:
            org_keys.append(official_cfg["org_key"])

        official_notices: list[dict[str, Any]] = []
        secondary_notices: list[dict[str, Any]] = []
        secondary_errors: list[str] = []
        channels: list[str] = []

        # 1) 공식·계열·정부 게시판 우선
        fetcher = official_cfg.get("fetcher")
        prefer_g2b = bool(official_cfg.get("prefer_g2b"))
        g2b_error: str | None = None
        if official_cfg.get("g2b_direct") and org_keys:
            g2b_rows = fetch_g2b_notices(str(org_keys[0]), start, end)
            g2b_error_rows = [n for n in g2b_rows if n.get("error")]
            g2b_error = "; ".join(str(n["error"]) for n in g2b_error_rows) or None
            official_notices.extend(filter_period([n for n in g2b_rows if not n.get("error")], start, end))
            if not g2b_error:
                channels.append("나라장터(직접)")
        if fetcher == "shinhan" or "신한금융" in company or "shinhangroup.com/kr/pr/notice" in base_link:
            official_notices.extend(filter_period(fetch_shinhan_notices(), start, end))
            official_url = official_url or "https://www.shinhangroup.com/kr/pr/notice"
            channels.append("공식(신한)")
        elif fetcher == "kb" or "omoney.kbstar.com" in base_link:
            official_notices.extend(filter_period(fetch_kb_notices(), start, end))
            official_url = official_url or "https://omoney.kbstar.com/quics?page=C018592"
            channels.append("공식(KB)")
        elif fetcher == "fss":
            official_notices.extend(filter_period(fetch_fss_notices(), start, end))
            channels.append("공식(금감원)")
        elif fetcher == "kobc":
            official_notices.extend(filter_period(fetch_kobc_notices(), start, end))
            channels.append("공식(해양진흥)")
        elif fetcher == "kfb":
            official_notices.extend(filter_period(fetch_kfb_notices(), start, end))
            channels.append("공식(은행연합회)")
        elif fetcher == "nextsec":
            official_notices.extend(filter_period(fetch_nextsec_notices(), start, end))
            channels.append("공식(넥스트증권)")
        elif fetcher == "lssec":
            official_notices.extend(filter_period(fetch_lssec_notices(), start, end))
            channels.append("공식(LS증권)")
        elif fetcher in FETCHER_MAP:
            official_notices.extend(filter_period(FETCHER_MAP[str(fetcher)](), start, end))
            channels.append(f"공식({fetcher})")
        elif base.get("source") == "board" and not is_aggregator_url(base_link):
            channels.append("공식게시판")

        # 2) 모두입찰 등 중계는 후순위
        #    - 순수 공식게시판(은행·증권 등 수동 유지)은 중계로 덮지 않음
        #    - 공식 fetcher hit가 있으면 중계 생략, 없을 때만 보조 수집
        #    - org_key/prefer_g2b 있으면 공식 미연동이어도 중계 허용
        official_has_target = any(
            _is_target(str(n.get("title") or "")) for n in official_notices
        )
        pure_board = (
            base.get("source") == "board"
            and not is_aggregator_url(base_link)
            and not fetcher
            and not org_keys
            and not prefer_g2b
        )
        use_secondary = bool(org_keys) and not pure_board and not official_has_target

        if use_secondary:
            for k in org_keys:
                fetched = fetch_modoobid(k)
                secondary_errors.extend(
                    str(n["error"]) for n in fetched if n.get("error")
                )
                secondary_notices.extend(filter_period(fetched, start, end))
            if secondary_notices:
                channels.append("모두입찰(보조)")
                # 공공기관: 중계 공고 전부 → 나라장터 원문 링크로 승격
                if prefer_g2b:
                    secondary_notices = upgrade_notices_to_g2b(secondary_notices)
                    if any(n.get("source") == "g2b" for n in secondary_notices):
                        channels.append("나라장터(원문)")

        if official_notices or secondary_notices:
            notices = merge_notices_prefer_official(official_notices, secondary_notices)
            built, raw_notices = build_rows_for_company(base, notices, start, end)
            list_link = ("https://www.g2b.go.kr" if "나라장터(직접)" in channels else None) or official_url or (
                f"https://www.modoobid.co.kr/bid/org/{quote(org_keys[0])}" if org_keys else base_link
            )
            channel_note = " · ".join(channels) if channels else "수집"

            def _annotate(row: dict[str, Any], *, force_list_link: bool = False) -> None:
                row["list_link"] = list_link
                if force_list_link or (
                    not row.get("hit") and str(row.get("title") or "").startswith("공고 없음")
                ):
                    row["link"] = list_link
                    if is_aggregator_url(row.get("link")) and official_url:
                        row["link"] = official_url
                # 필터·전체 동일: prefer_g2b면 중계 링크를 나라장터로 승격
                title = str(row.get("title") or "")
                if (
                    prefer_g2b
                    and not title.startswith("공고 없음")
                    and is_aggregator_url(row.get("link"))
                ):
                    upgraded = upgrade_notice_to_g2b(row)
                    row["link"] = upgraded.get("link") or row["link"]
                    if upgraded.get("deadline") and upgraded["deadline"] != "-":
                        row["deadline"] = normalize_deadline(upgraded["deadline"])
                    if upgraded.get("bid_no"):
                        row["bid_no"] = upgraded["bid_no"]
                        row["bid_ord"] = upgraded.get("bid_ord") or "000"
                    if upgraded.get("source"):
                        row["source"] = upgraded["source"]
                row["note"] = (row.get("note") or "") + f" · 수집우선: {channel_note}"
                if official_url:
                    row["official_link"] = official_url

            for row in built:
                _annotate(row)
            for row in raw_notices:
                _annotate(row)
            new_rows.extend(built)
            all_notices.extend(raw_notices)
            continue

        if use_secondary and secondary_errors:
            row = deepcopy(base)
            row["title"] = "공고 조회 실패 (나라장터·모두입찰)" if g2b_error else "공고 조회 실패 (모두입찰)"
            row["hit"] = False
            row["note"] = "공개목록 조회 실패: " + "; ".join(dict.fromkeys(secondary_errors))
            if g2b_error:
                row["note"] += f"; 나라장터 직접 조회 실패: {g2b_error}"
            row["list_link"] = (
                f"https://www.modoobid.co.kr/bid/org/{quote(org_keys[0])}"
                if org_keys
                else base_link
            )
            row["link"] = row["list_link"]
            new_rows.append(row)
            continue

        if use_secondary:
            row = deepcopy(base)
            row["title"] = "공고 없음 (총 0건)"
            row["hit"] = False
            row["note"] = (
                f"조회기간 내 공개목록 0건 ({start}~{end}) · 수집우선: 모두입찰(보조)"
            )
            if g2b_error:
                row["note"] += f" · 나라장터 직접 조회 실패: {g2b_error}"
            row["list_link"] = (
                f"https://www.modoobid.co.kr/bid/org/{quote(org_keys[0])}"
                if org_keys
                else base_link
            )
            row["link"] = row["list_link"]
            new_rows.append(row)
            continue

        # 공식 자동수집 미연동 게시판: 기존 집계 유지 (중계로 대체하지 않음)
        row = deepcopy(base)
        if official_url:
            row["list_link"] = official_url
            row["official_link"] = official_url
            if not row.get("hit"):
                row["link"] = official_url
        # 중계·공공일감이면 나라장터 원문으로 승격 (hit 여부와 무관)
        if is_aggregator_url(row.get("link")) and str(row.get("title") or "").strip() and not str(row.get("title") or "").startswith("공고 없음"):
            upgraded = upgrade_notice_to_g2b(row)
            row["link"] = upgraded.get("link") or row["link"]
            if upgraded.get("deadline") and upgraded["deadline"] != "-":
                row["deadline"] = normalize_deadline(upgraded["deadline"])
            if upgraded.get("bid_no"):
                row["bid_no"] = upgraded["bid_no"]
                row["bid_ord"] = upgraded.get("bid_ord") or "000"
            if upgraded.get("source"):
                row["source"] = upgraded["source"]
        if row.get("hit"):
            ad = _parse_date(row.get("announce_date") or "")
            if ad and not (start <= ad <= end):
                row["hit"] = False
                row["title"] = "공고 없음 (총 확인필요)"
                row["announce_date"] = "-"
                row["deadline"] = "-"
                row["budget"] = "-"
                row["note"] = (
                    f"공식 게시판 자동전수 제한. 조회기간 {start}~{end} "
                    f"(이전 hit 공고일이 기간 외)"
                )
            else:
                row["note"] = (row.get("note") or "") + f" · 조회기간 {start}~{end} · 수집우선: 공식게시판"
                enrich_hit_deadline(row)
        else:
            m = re.search(r"총\s*(\d+)건", row.get("title") or "")
            total = m.group(1) if m else "?"
            if row.get("title", "").startswith("공고 없음"):
                row["title"] = f"공고 없음 (총 {total}건)" if total != "?" else row["title"]
            row["note"] = (
                f"공식 게시판(수동전수 기준 유지). "
                f"중계사이트 미사용. 조회기간 {start}~{end}"
            )
        new_rows.append(row)

    data["period_start"] = start.isoformat()
    data["period_end"] = end.isoformat()
    data["survey_date"] = end.isoformat()
    data["last_refresh"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    data["rows"] = new_rows
    data["all_notices"] = sorted(
        all_notices,
        key=lambda r: str(r.get("announce_date") or ""),
        reverse=True,
    )
    data["status"] = "idle"
    data["message"] = f"갱신 완료 ({start} ~ {end})"
    save_data(data)
    _set_state(status="idle", message=data["message"], progress=len(order), total=len(order))
    return data


def start_refresh_async() -> bool:
    st = get_refresh_state()
    if st.get("status") == "running":
        return False

    def worker() -> None:
        try:
            refresh_survey()
        except Exception as e:  # noqa: BLE001
            _set_state(status="error", message=f"갱신 실패: {e}")

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return True


def write_results_md(data: dict[str, Any]) -> None:
    lines = [
        f"**조회기간:** {data['period_start']} ~ {data['period_end']} (기본 1개월)  ",
        f"**조사기준일:** {data['survey_date']}  ",
        "",
        "※ `공고 없음 (총 N건)` = 조회기간 내 공개목록 N건 확인, 목표분야 미해당.  ",
        "※ `공개목록` = 로그인 없이 열람 가능한 입찰·공고 목록 (Y/N). **N이면 사업명·내용 공란.**",
        "",
        "| 번호 | 회사명 | 공개목록 | 사업명 | 공고일 | 마감일 | 예산 | 내용 | 링크 |",
        "|---:|---|:---:|---|---|---|---|---|---|",
    ]
    for r in data["rows"]:
        lines.append(
            f"| {r.get('no','')} | {r.get('company','')} | {r.get('public_list','')} | "
            f"{r.get('title','')} | {r.get('announce_date','-')} | {r.get('deadline','-')} | "
            f"{r.get('budget','-')} | {r.get('note','')} | {r.get('link','')} |"
        )
    RESULTS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
