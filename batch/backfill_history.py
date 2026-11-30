"""5년 초기 이력: 모두입찰·공식게시판·아카이브에서 목표분야 hit 수집 후 history_hits.json 병합."""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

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
    OFFICIAL_BOARDS,
    _is_target,
    fetch_fss_notices,
    fetch_kfb_notices,
    fetch_kobc_notices,
    fetch_lssec_notices,
    fetch_modoobid,
    fetch_nextsec_notices,
    fetch_shinhan_notices,
    filter_period,
    load_data,
    upgrade_target_notices_to_g2b,
)


ARCHIVE_DIR = PROPOSAL_ROOT / "docs" / "archive"
DOCS_DIR = PROPOSAL_ROOT / "docs"


def _org_company_map() -> dict[str, str]:
    """modoobid org_key → 화면 기관명."""
    mapping: dict[str, str] = {}
    for company, cfg in OFFICIAL_BOARDS.items():
        ok = cfg.get("org_key")
        if ok:
            mapping[str(ok)] = company
    # results에 남은 org_key/org_keys도 반영
    try:
        data = load_data()
    except Exception:  # noqa: BLE001
        data = {}
    for row in data.get("rows") or []:
        company = str(row.get("company") or "").strip()
        if not company:
            continue
        for k in [row.get("org_key"), *(row.get("org_keys") or [])]:
            if k:
                mapping.setdefault(str(k), company)
    return mapping


def _all_org_keys(mapping: dict[str, str]) -> list[str]:
    keys = set(mapping.keys())
    # 은행·증권 등 공개목록 추가 시도명
    extras = [
        "KB국민은행",
        "신한은행",
        "하나은행",
        "우리은행",
        "농협은행",
        "중소기업은행",
        "한국산업은행",
        "한국수출입은행",
        "미래에셋증권",
        "한국투자증권",
        "NH투자증권",
        "삼성증권",
        "KB증권",
        "신한투자증권",
        "하나증권",
        "키움증권",
        "메리츠증권",
        "IBK투자증권",
        "삼성생명",
        "한화생명",
        "교보생명",
        "신한라이프",
        "삼성화재",
        "현대해상",
        "DB손해보험",
        "KB손해보험",
        "한화손해보험",
        "메리츠화재",
        "롯데손해보험",
    ]
    keys.update(extras)
    return sorted(keys)


def _notice_to_row(company: str, notice: dict[str, Any]) -> dict[str, Any]:
    return {
        "company": company,
        "title": str(notice.get("title") or "").strip(),
        "announce_date": str(notice.get("posted") or notice.get("announce_date") or "-"),
        "deadline": str(notice.get("deadline") or "-"),
        "link": str(notice.get("link") or "").strip(),
        "hit": True,
    }


def collect_modoobid(start: date, end: date) -> list[dict[str, Any]]:
    mapping = _org_company_map()
    org_keys = _all_org_keys(mapping)
    rows: list[dict[str, Any]] = []
    print(f"[modoobid] orgs={len(org_keys)}")
    for i, org in enumerate(org_keys, 1):
        company = mapping.get(org, org)
        raw = fetch_modoobid(org)
        if raw and raw[0].get("error"):
            print(f"  {i}/{len(org_keys)} {org}: ERR {raw[0].get('error')}")
            continue
        period = filter_period(raw, start, end)
        hits = [n for n in period if _is_target(str(n.get("title") or ""))]
        hits = upgrade_target_notices_to_g2b(hits)
        for n in hits:
            rows.append(_notice_to_row(company, n))
        dates = sorted({n.get("posted") for n in period if n.get("posted")})
        print(
            f"  {i}/{len(org_keys)} {org}: raw={len(raw)} in5y={len(period)} "
            f"hits={len(hits)} range={dates[0] if dates else '-'}~{dates[-1] if dates else '-'}"
        )
        time.sleep(0.25)
    return rows


def collect_official(start: date, end: date) -> list[dict[str, Any]]:
    fetchers = [
        ("금융감독원", fetch_fss_notices),
        ("한국해양진흥공사", fetch_kobc_notices),
        ("은행연합회", fetch_kfb_notices),
        ("넥스트증권", fetch_nextsec_notices),
        ("LS증권", fetch_lssec_notices),
        ("신한금융그룹·신한은행", fetch_shinhan_notices),
    ]
    rows: list[dict[str, Any]] = []
    print("[official]")
    for company, fn in fetchers:
        try:
            raw = fn()
        except Exception as e:  # noqa: BLE001
            print(f"  {company}: ERR {e}")
            continue
        period = filter_period(raw, start, end)
        hits = [n for n in period if _is_target(str(n.get("title") or ""))]
        hits = upgrade_target_notices_to_g2b(hits)
        for n in hits:
            rows.append(_notice_to_row(company, n))
        dates = sorted({n.get("posted") for n in period if n.get("posted")})
        print(
            f"  {company}: raw={len(raw)} in5y={len(period)} hits={len(hits)} "
            f"range={dates[0] if dates else '-'}~{dates[-1] if dates else '-'}"
        )
    return rows


def _parse_archive_md(path: Path) -> list[dict[str, Any]]:
    """아카이브 MD의 '목표분야 해당 공고' 표만 파싱.

    열: 번호 | 기관 | 사업명 | 예산 | 마감 | 분야 | 참여 방식 | 공고 링크
    (공고일이 없어 마감일이 날짜면 사용, 아니면 파일명의 조사일 사용)
    """
    text = path.read_text(encoding="utf-8", errors="ignore")
    survey = None
    m_file = re.search(r"(20\d{2})(\d{2})(\d{2})", path.stem)
    if m_file:
        try:
            survey = date(int(m_file.group(1)), int(m_file.group(2)), int(m_file.group(3))).isoformat()
        except ValueError:
            survey = None
    m_hdr = re.search(r"조사 기준일[:：]\s*(20\d{2}-\d{2}-\d{2})", text)
    if m_hdr:
        survey = m_hdr.group(1)

    rows: list[dict[str, Any]] = []
    in_hit_table = False
    for line in text.splitlines():
        if "##" in line and "목표분야 해당" in line:
            in_hit_table = True
            continue
        if in_hit_table and line.startswith("##"):
            break
        if not in_hit_table or not line.strip().startswith("|"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) < 5:
            continue
        if cols[0] in ("기관", "번호", "No", "no") or set(cols[0]) <= {"-", ":"}:
            continue
        if all(set(c) <= {"-", ":"} for c in cols):
            continue
        if not re.match(r"^\d+$", cols[0]):
            continue

        company, title = cols[1], cols[2]
        deadline = cols[4] if len(cols) > 4 else "-"
        link_cell = cols[-1]
        m = re.search(r"\[([^\]]*)\]\(([^)]+)\)", link_cell)
        link = m.group(2) if m else link_cell

        title = re.sub(r"\*+", "", title).strip()
        company = company.strip()
        if not company or not title or len(title) < 4:
            continue
        if title.startswith("공고 없음"):
            continue
        if not _is_target(title):
            continue

        # 공고일 추정: 마감이 날짜면 그 근처, 아니면 조사일
        announce = "-"
        if re.match(r"^20\d{2}-\d{2}-\d{2}$", str(deadline)):
            announce = deadline  # 마감만 있을 때 임시; 이미 날짜 있는 동일건과 merge시 별 id
        if survey:
            # 아카이브는 보조 — 공고일 없으면 조사일로 두지 않고 스킵(중복만 링크보강 목적 아님)
            # 이미 본문 수집에 있는 건과 제목 중복되면 merge가 날짜 다른 id로 분열하므로
            # 날짜 확정 불가 건은 제외
            pass
        if not re.match(r"^20\d{2}-\d{2}-\d{2}$", announce):
            continue

        rows.append(
            {
                "company": company,
                "title": title[:200],
                "announce_date": announce,
                "deadline": deadline if re.match(r"^20\d{2}", str(deadline) or "") else "-",
                "link": (link or "").strip(),
                "hit": True,
            }
        )
    return rows


def collect_archives() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not ARCHIVE_DIR.is_dir():
        print("[archive] none")
        return rows
    files = sorted(ARCHIVE_DIR.glob("*.md"))
    print(f"[archive] files={len(files)}")
    for p in files:
        got = _parse_archive_md(p)
        print(f"  {p.name}: hits={len(got)}")
        rows.extend(got)
    return rows


def collect_current_results() -> list[dict[str, Any]]:
    try:
        data = load_data()
    except Exception:  # noqa: BLE001
        return []
    rows = [r for r in (data.get("rows") or []) if r.get("hit")]
    print(f"[results.json] hits={len(rows)}")
    return rows


def write_docs_history() -> Path:
    payload = build_history_payload()
    out = DOCS_DIR / "history-data.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    hist_html = PROPOSAL_ROOT / "batch" / "templates" / "history.html"
    if hist_html.is_file():
        (DOCS_DIR / "history.html").write_text(hist_html.read_text(encoding="utf-8"), encoding="utf-8")
    return out


def main() -> None:
    end = date.today()
    start = _cutoff(end)
    print(f"window {start} ~ {end} ({HISTORY_YEARS}y)")

    all_rows: list[dict[str, Any]] = []
    all_rows.extend(collect_current_results())
    all_rows.extend(collect_official(start, end))
    all_rows.extend(collect_modoobid(start, end))
    all_rows.extend(collect_archives())

    print(f"\ncollected rows={len(all_rows)} (pre-dedupe)")
    store = merge_history_hits(all_rows, today=end)
    docs = write_docs_history()
    print(
        f"history: count={store.get('count')} added={store.get('added')} "
        f"updated={store.get('updated')} -> {docs}"
    )
    # 기간 분포
    years: dict[str, int] = {}
    for it in store.get("items") or []:
        ad = str(it.get("announce_date") or "")[:4]
        years[ad] = years.get(ad, 0) + 1
    print("by year:", dict(sorted(years.items())))


if __name__ == "__main__":
    main()
