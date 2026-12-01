"""마감·일정 파싱 회귀 테스트: python -m webapp.test_deadline_parse"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from survey import parse_deadline_from_text  # noqa: E402


CASES: list[tuple[str, str | None]] = [
    # 넥스트증권 추진일정
    (
        "4. 추진일정\n"
        " - 2026. 11. 24(화): 입찰공고\n"
        " - 2026. 11. 27(금): 제안서 제출/ 입찰 마감(15시)\n"
        " * 상기 일정은 당사의 사정에 따라 변경될 수 있습니다.",
        "2026-11-27",
    ),
    # 키워드 → 날짜
    ("입찰 마감: 2026년 11월 30일(월) 17시", "2026-11-30"),
    ("마감일 2026-11-26", "2026-11-26"),
    ("마감일시: 2026.11.04.(수) 18:00", "2026-11-04"),
    ("투찰마감일 2026/12/01", "2026-12-01"),
    ("제출기한 : 2026. 12. 05", "2026-12-05"),
    # 날짜 → 키워드 (한글)
    ("2026년 11월 27일(금): 제안서 제출", "2026-11-27"),
    # ~까지
    ("제안서는 2026년 11월 27일까지 제출", "2026-11-27"),
    ("접수기간: 2026.11.24 ~ 2026.11.27 17:00까지", "2026-11-27"),
    # 개찰만
    ("개찰일: 2026-12-02", "2026-12-02"),
    # 마감 우선 (개찰보다)
    (
        "입찰마감일 2026.11.27\n개찰일 2026.11.28",
        "2026-11-27",
    ),
    # 이전글 노이즈 무시
    (
        "추진일정\n- 2026.11.27(금): 입찰 마감\n이전글\n- 2026.11.23(월): 제안서 제출/ 입찰 마감(15시)",
        "2026-11-27",
    ),
    # 공고 줄만 있으면 None
    ("- 2026. 11. 24(화): 입찰공고", None),
    # 빈 마감 라벨
    ("마감일 —\n개찰일 2026-11-30", "2026-11-30"),
]


def main() -> int:
    failed = 0
    for i, (text, expect) in enumerate(CASES, 1):
        got = parse_deadline_from_text(text)
        ok = got == expect
        if not ok:
            failed += 1
            print(f"[FAIL] #{i}: expect={expect!r} got={got!r}\n  text={text!r}")
        else:
            print(f"[OK]   #{i}: {got}")
    print(f"done: {len(CASES) - failed}/{len(CASES)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
