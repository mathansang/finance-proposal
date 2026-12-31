"""FX and hedging notice extraction regression tests."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import survey  # noqa: E402
from survey import _is_target  # noqa: E402


CASES = [
    ("외환(FX) 리스크 관리 및 헤지 정책 고도화 컨설팅", True),
    ("환율 변동에 따른 외화위험 관리체계 구축", True),
    ("일반 사무용품 구매", False),
]


def main() -> int:
    failed = 0
    for title, expected in CASES:
        actual = _is_target(title)
        if actual != expected:
            failed += 1
            print(f"[FAIL] expected={expected} actual={actual}: {title}")
        else:
            print(f"[OK] {title}")

    base_row = {
        "no": "56",
        "company": "삼성중공업",
        "public_list": "Y",
        "source": "board",
        "link": "https://www.modoobid.co.kr/bid/org/삼성중공업",
        "org_key": "삼성중공업",
    }
    outcomes = [
        ([], "공고 없음 (총 0건)"),
        ([{"error": "network unavailable", "title": "", "posted": None}], "공고 조회 실패 (모두입찰)"),
    ]
    for fetch_result, expected_title in outcomes:
        with (
            patch.object(survey, "load_data", return_value={"rows": [base_row]}),
            patch.object(survey, "save_data"),
            patch.object(survey, "fetch_modoobid", return_value=fetch_result),
        ):
            result = survey.refresh_survey()["rows"][0]
        if result["title"] != expected_title:
            failed += 1
            print(f"[FAIL] expected={expected_title} actual={result['title']}")
        else:
            print(f"[OK] {result['title']}")

    company = "삼성중공업"
    official_url = survey.CORPORATE_PROCUREMENT_SOURCES[company]["url"]
    fallback_row = {
        "no": "56",
        "company": company,
        "public_list": "Y",
        "source": "board",
        "link": "https://www.modoobid.co.kr/bid/org/삼성중공업",
        "org_key": company,
    }
    with (
        patch.object(survey, "load_data", return_value={"rows": [fallback_row]}),
        patch.object(survey, "save_data"),
        patch.object(survey, "fetch_modoobid", return_value=[]) as fetch_secondary,
    ):
        result = survey.refresh_survey()["rows"][0]
    if (
        result.get("procurement_status") != "login_required"
        or result.get("official_link") != official_url
        or "로그인" not in result["note"]
        or result.get("source") != "modoobid"
        or fetch_secondary.call_count != 1
    ):
        failed += 1
        print(f"[FAIL] login-only source fallback metadata: {result}")
    else:
        print("[OK] login-only official portal is linked and ModooBid remains fallback")

    official_notice = {
        "title": "외환 리스크 관리체계 고도화 컨설팅",
        "posted": survey.date.today().isoformat(),
        "link": "https://official.example/notice/1",
        "source": "official",
    }
    with (
        patch.object(survey, "load_data", return_value={"rows": [fallback_row]}),
        patch.object(survey, "save_data"),
        patch.object(survey, "fetch_modoobid") as fetch_secondary,
        patch.object(survey, "enrich_hit_deadline"),
        patch.dict(
            survey.OFFICIAL_BOARDS,
            {company: {"url": "https://official.example/notices", "fetcher": "test"}},
        ),
        patch.dict(survey.FETCHER_MAP, {"test": lambda: [official_notice]}),
    ):
        result = survey.refresh_survey()["rows"][0]
    if (
        result.get("title") != official_notice["title"]
        or result.get("source") != "official"
        or fetch_secondary.called
    ):
        failed += 1
        print(f"[FAIL] official target notice precedence: {result}")
    else:
        print("[OK] official target notice suppresses ModooBid fallback")

    fallback_notice = {
        "title": "환율 리스크 관리 컨설팅",
        "posted": survey.date.today().isoformat(),
        "link": "https://www.modoobid.co.kr/bid/test/1",
    }
    with (
        patch.object(survey, "load_data", return_value={"rows": [fallback_row]}),
        patch.object(survey, "save_data"),
        patch.object(survey, "fetch_modoobid", return_value=[fallback_notice]) as fetch_secondary,
        patch.object(survey, "enrich_hit_deadline"),
        patch.dict(
            survey.OFFICIAL_BOARDS,
            {company: {"url": "https://official.example/notices", "fetcher": "test"}},
        ),
        patch.dict(
            survey.FETCHER_MAP,
            {
                "test": lambda: [
                    {
                        "title": "사무용 비품 구매",
                        "posted": survey.date.today().isoformat(),
                        "link": "https://official.example/notices/1",
                    }
                ]
            },
        ),
    ):
        result = survey.refresh_survey()["rows"][0]
    if (
        result.get("title") != fallback_notice["title"]
        or result.get("source") != "modoobid"
        or not fetch_secondary.called
        or "모두입찰(보조)" not in result["note"]
    ):
        failed += 1
        print(f"[FAIL] official miss falls back to ModooBid: {result}")
    else:
        print("[OK] official miss falls back to ModooBid")

    target_companies = {
        row["company"]
        for row in survey.load_data()["rows"]
        if int(str(row["no"]).split("-")[0]) >= 56
    }
    if target_companies != set(survey.CORPORATE_PROCUREMENT_SOURCES):
        failed += 1
        print(
            "[FAIL] corporate procurement source registry mismatch: "
            f"missing={sorted(target_companies - set(survey.CORPORATE_PROCUREMENT_SOURCES))}, "
            f"extra={sorted(set(survey.CORPORATE_PROCUREMENT_SOURCES) - target_companies)}"
        )
    else:
        print("[OK] all 26 corporate targets have explicit access status")

    total = len(CASES) + len(outcomes) + 4
    print(f"done: {total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
