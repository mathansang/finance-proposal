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

    total = len(CASES) + len(outcomes)
    print(f"done: {total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
