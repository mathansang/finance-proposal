"""공개 색인에서 확인된 2023~2025 목표분야 공고를 history에 시드."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

PROPOSAL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROPOSAL_ROOT / "webapp"))
sys.path.insert(0, str(PROPOSAL_ROOT))

from batch.history import build_history_payload, merge_history_hits  # noqa: E402
from survey import g2b_notice_url  # noqa: E402

DOCS = PROPOSAL_ROOT / "docs"

# (company, title, announce, deadline, bid_no or link)
SEEDS: list[tuple[str, str, str, str, str]] = [
    # --- HF MBS 신용평가 (공개 색인·결과페이지 확인분) ---
    ("한국주택금융공사", "KHFC MBS 2022년 6월 발행분 신용평가사 선정", "2022-05-10", "2022-05-18", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "한국주택금융공사 국내 신용평가등급 취득을 위한 신용평가 계약-1", "2022-05-06", "2022-05-17", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "한국주택금융공사 국내 신용평가등급 취득을 위한 신용평가 계약-2", "2022-05-06", "2022-05-17", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 1월 발행분 신용평가사 선정", "2022-12-06", "2022-12-14", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 2월 발행분 신용평가사 선정", "2023-01-06", "2023-01-16", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 3월 발행분 신용평가사 선정(재공고)", "2023-02-14", "2023-02-22", "https://www.kjebi.com/search/smart/bid-result/detail/20230220925-000-0-000"),
    ("한국주택금융공사", "KHFC MBS 4월 발행분 신용평가사 선정", "2023-03-07", "2023-03-15", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 5월 발행분 신용평가사 선정", "2023-04-11", "2023-04-19", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 6월 발행분 신용평가사 선정", "2023-05-09", "2023-05-17", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 6월 발행분 신용평가사 선정(재공고)", "2023-05-17", "2023-05-23", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 10월 발행분 신용평가사 선정", "2023-09-12", "2023-09-20", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2023년 11월 발행분 신용평가사 선정", "2023-10-16", "2023-10-24", "https://www.hf.go.kr/ko/sub05/sub05_06.do"),
    ("한국주택금융공사", "KHFC MBS 2024년 7월 발행분 신용평가사 선정(재공고)", "2024-06-20", "2024-06-26", "https://www.kjebi.com/search/smart/bid-result/detail/20240628528-001-0-000"),
    ("한국주택금융공사", "KHFC MBS 2025년 3월 발행분 신용평가사 선정(재공고)", "2025-02-17", "2025-02-24", "R25BK00650034"),
    ("한국주택금융공사", "KHFC MBS 2025년 4월 발행분 신용평가사 선정", "2025-04-09", "2025-04-15", "R25BK00776446"),
    ("한국주택금융공사", "KHFC MBS 2025년 11월 발행분 신용평가사 선정(재공고)", "2025-10-21", "2025-10-27", "R25BK01104754"),
    # --- 산업은행 등 ---
    ("한국산업은행", "한국산업은행 위험회피회계 및 FVO 적용 대상 원·외화 산금채 가격평가기관 선정", "2024-10-31", "2024-11-12", "https://www.bidpro.co.kr/n0_ipchal/konggo/svc/konggo_view.asp?num=2737576"),
    ("한국수출입은행", "신용평가모형 개편 컨설팅 및 시스템 개발 용역", "2026-04-21", "2026-06-08", "R26BK01479844"),
]


def to_row(company: str, title: str, announce: str, deadline: str, ref: str) -> dict:
    link = ref
    if ref.startswith("R") and len(ref) >= 12:
        link = g2b_notice_url(ref, "000")
    return {
        "company": company,
        "title": title,
        "announce_date": announce,
        "deadline": deadline,
        "link": link,
        "hit": True,
    }


def main() -> None:
    rows = [to_row(*s) for s in SEEDS]
    store = merge_history_hits(rows, today=date.today())
    payload = build_history_payload(store)
    (DOCS / "history-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    years: dict[str, int] = {}
    for it in store.get("items") or []:
        y = str(it.get("announce_date") or "")[:4]
        years[y] = years.get(y, 0) + 1
    print(f"count={store.get('count')} added={store.get('added')} by_year={dict(sorted(years.items()))}")


if __name__ == "__main__":
    main()
