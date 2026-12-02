"""목표분야 hit·전체 공고 누적 이력 (파일 기반, 일일 append, 6년 보관)."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


PROPOSAL_ROOT = Path(__file__).resolve().parent.parent
HISTORY_PATH = PROPOSAL_ROOT / "webapp" / "data" / "history_hits.json"
ALL_NOTICES_PATH = PROPOSAL_ROOT / "webapp" / "data" / "all_notices.json"
HISTORY_YEARS = 6


def _parse_date(text: str) -> date | None:
    m = re.search(r"(20\d{2})[-./](\d{1,2})[-./](\d{1,2})", str(text or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _title_dedupe_key(title: str) -> str:
    t = str(title or "").strip()
    t = re.sub(r"\s*[\(\[【]?\s*재공고\s*[\)\]】]?", " ", t)
    t = re.sub(r"\s*[\(\[【]?\s*재입찰\s*[\)\]】]?", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _item_key(company: str, title: str, announce_date: str) -> str:
    return "|".join(
        [
            str(company or "").strip(),
            _title_dedupe_key(title),
            str(announce_date or "").strip(),
        ]
    )


def matched_display_keywords(title: str) -> list[str]:
    """UI 표기 키워드 중 제목에 매칭되는 목록 (복수)."""
    try:
        from survey import TARGET_KEYWORDS, TARGET_KEYWORDS_DISPLAY
    except Exception:  # noqa: BLE001
        return []

    alias = {
        "KICS": "K-ICS",
        "스트레스 테스트": "스트레스테스트",
        "리스크맵": "리스크관리",
        "Risk-Map": "리스크관리",
        "Risk Map": "리스크관리",
        "위험가중자산": "RWA",
    }
    found: list[str] = []
    seen: set[str] = set()
    t = str(title or "")
    tu = t.upper()
    tn = re.sub(r"[\s·･∙•]+", "", tu)
    for k in TARGET_KEYWORDS:
        ku = k.upper()
        kn = re.sub(r"[\s·･∙•]+", "", ku)
        hit = False
        if len(ku) <= 3 and ku.isascii() and ku.isalpha():
            if re.search(rf"(?<![A-Z0-9]){re.escape(ku)}(?![A-Z0-9])", tu):
                hit = True
        elif ku in tu or k in t or kn in tn:
            hit = True
        if not hit:
            continue
        display = alias.get(k, k)
        if display not in TARGET_KEYWORDS_DISPLAY:
            # 동의어만 있는 경우 표기용으로 매핑
            display = alias.get(k, k)
        if display not in TARGET_KEYWORDS_DISPLAY:
            continue
        if display in seen:
            continue
        seen.add(display)
        found.append(display)
    return found


def load_history(path: Path | None = None) -> dict[str, Any]:
    p = path or HISTORY_PATH
    if not p.is_file():
        return {"updated_at": None, "items": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"updated_at": None, "items": []}
    if not isinstance(data, dict):
        return {"updated_at": None, "items": []}
    items = data.get("items")
    if not isinstance(items, list):
        items = []
    return {"updated_at": data.get("updated_at"), "items": items}


def save_history(data: dict[str, Any], path: Path | None = None) -> Path:
    p = path or HISTORY_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def _cutoff(today: date | None = None) -> date:
    end = today or date.today()
    try:
        return end.replace(year=end.year - HISTORY_YEARS)
    except ValueError:
        # 2/29 등
        return end - timedelta(days=365 * HISTORY_YEARS + 2)


def _normalize_hit_row(row: dict[str, Any], seen_on: str) -> dict[str, Any] | None:
    if not row.get("hit"):
        return None
    title = str(row.get("title") or "").strip()
    company = str(row.get("company") or "").strip()
    if not title or not company:
        return None
    if title.startswith("공고 없음"):
        return None
    ad = _parse_date(str(row.get("announce_date") or ""))
    announce = ad.isoformat() if ad else str(row.get("announce_date") or "").strip() or "-"
    keywords = matched_display_keywords(title)
    return {
        "id": _item_key(company, title, announce),
        "company": company,
        "title": title,
        "announce_date": announce,
        "deadline": str(row.get("deadline") or "-"),
        "link": str(row.get("link") or "").strip(),
        "keywords": keywords,
        "first_seen": seen_on,
        "last_seen": seen_on,
    }


def merge_history_hits(
    rows: list[dict[str, Any]],
    *,
    today: date | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    """
    오늘 조사 hit를 이력 파일에 append.
    - 동일 id면 링크/마감/키워드만 갱신 (재조회 전체 대체 아님)
    - announce_date 기준 6년 이전 항목 제거
    """
    end = today or date.today()
    seen_on = end.isoformat()
    store = load_history(path)
    by_id: dict[str, dict[str, Any]] = {}
    for raw in store.get("items") or []:
        if not isinstance(raw, dict):
            continue
        iid = str(raw.get("id") or "").strip()
        if not iid:
            company = str(raw.get("company") or "")
            title = str(raw.get("title") or "")
            announce = str(raw.get("announce_date") or "")
            iid = _item_key(company, title, announce)
            raw = {**raw, "id": iid}
        # 목표 키워드 목록 변경 시 제목 기준으로 재매칭
        raw = {
            **raw,
            "keywords": matched_display_keywords(str(raw.get("title") or "")),
        }
        by_id[iid] = raw

    added = 0
    updated = 0
    for row in rows or []:
        item = _normalize_hit_row(row, seen_on)
        if not item:
            continue
        iid = item["id"]
        prev = by_id.get(iid)
        if not prev:
            by_id[iid] = item
            added += 1
            continue
        merged = dict(prev)
        merged["last_seen"] = seen_on
        if item.get("link"):
            merged["link"] = item["link"]
        if item.get("deadline") and item["deadline"] not in ("-", ""):
            merged["deadline"] = item["deadline"]
        if item.get("keywords"):
            merged["keywords"] = item["keywords"]
        if not merged.get("first_seen"):
            merged["first_seen"] = prev.get("first_seen") or seen_on
        by_id[iid] = merged
        updated += 1

    cutoff = _cutoff(end)
    kept: list[dict[str, Any]] = []
    for item in by_id.values():
        ad = _parse_date(str(item.get("announce_date") or ""))
        fs = _parse_date(str(item.get("first_seen") or ""))
        ref = ad or fs
        if ref and ref < cutoff:
            continue
        kept.append(item)

    kept.sort(
        key=lambda r: (
            _parse_date(str(r.get("announce_date") or "")) or date.min,
            str(r.get("company") or ""),
            str(r.get("title") or ""),
        ),
        reverse=True,
    )

    out = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "window_years": HISTORY_YEARS,
        "cutoff_date": cutoff.isoformat(),
        "added": added,
        "updated": updated,
        "count": len(kept),
        "items": kept,
    }
    save_history(out, path)
    return out


def build_history_payload(history: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        from survey import TARGET_KEYWORDS_DISPLAY

        keywords = list(TARGET_KEYWORDS_DISPLAY)
    except Exception:  # noqa: BLE001
        keywords = []

    data = history if history is not None else load_history()
    items = data.get("items") or []
    return {
        "title": f"목표분야 과거 공고 ({HISTORY_YEARS}년)",
        "window_years": data.get("window_years") or HISTORY_YEARS,
        "cutoff_date": data.get("cutoff_date") or _cutoff().isoformat(),
        "updated_at": data.get("updated_at"),
        "count": len(items),
        "target_keywords": keywords,
        "items": items,
    }


def load_all_notices(path: Path | None = None) -> dict[str, Any]:
    p = path or ALL_NOTICES_PATH
    if not p.is_file():
        return {"updated_at": None, "items": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"updated_at": None, "items": []}
    if not isinstance(data, dict):
        return {"updated_at": None, "items": []}
    items = data.get("items")
    if not isinstance(items, list):
        items = []
    return {"updated_at": data.get("updated_at"), "items": items}


def save_all_notices(data: dict[str, Any], path: Path | None = None) -> Path:
    p = path or ALL_NOTICES_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def _normalize_all_notice_row(row: dict[str, Any], seen_on: str) -> dict[str, Any] | None:
    title = str(row.get("title") or "").strip()
    company = str(row.get("company") or "").strip()
    if not title or not company:
        return None
    if title.startswith("공고 없음"):
        return None
    ad = _parse_date(str(row.get("announce_date") or ""))
    announce = ad.isoformat() if ad else str(row.get("announce_date") or "").strip() or "-"
    return {
        "id": _item_key(company, title, announce),
        "company": company,
        "title": title,
        "announce_date": announce,
        "deadline": str(row.get("deadline") or "-"),
        "link": str(row.get("link") or "").strip(),
        "hit": bool(row.get("hit")),
        "first_seen": seen_on,
        "last_seen": seen_on,
    }


def merge_all_notices(
    rows: list[dict[str, Any]],
    *,
    today: date | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    """
    추출 전 전체 공고를 누적 저장.
    - 동일 id(기관+제목+공고일)면 링크/마감/hit만 갱신
    - 신규만 추가 (중복 없음)
    - announce_date 기준 6년 이전 항목 제거
    """
    end = today or date.today()
    seen_on = end.isoformat()
    store = load_all_notices(path)
    by_id: dict[str, dict[str, Any]] = {}
    for raw in store.get("items") or []:
        if not isinstance(raw, dict):
            continue
        iid = str(raw.get("id") or "").strip()
        if not iid:
            company = str(raw.get("company") or "")
            title = str(raw.get("title") or "")
            announce = str(raw.get("announce_date") or "")
            iid = _item_key(company, title, announce)
            raw = {**raw, "id": iid}
        by_id[iid] = raw

    added = 0
    updated = 0
    for row in rows or []:
        item = _normalize_all_notice_row(row, seen_on)
        if not item:
            continue
        iid = item["id"]
        prev = by_id.get(iid)
        if not prev:
            by_id[iid] = item
            added += 1
            continue
        merged = dict(prev)
        merged["last_seen"] = seen_on
        merged["hit"] = bool(item.get("hit"))
        if item.get("link"):
            merged["link"] = item["link"]
        if item.get("deadline") and item["deadline"] not in ("-", ""):
            merged["deadline"] = item["deadline"]
        if not merged.get("first_seen"):
            merged["first_seen"] = prev.get("first_seen") or seen_on
        by_id[iid] = merged
        updated += 1

    cutoff = _cutoff(end)
    kept: list[dict[str, Any]] = []
    for item in by_id.values():
        ad = _parse_date(str(item.get("announce_date") or ""))
        fs = _parse_date(str(item.get("first_seen") or ""))
        ref = ad or fs
        if ref and ref < cutoff:
            continue
        kept.append(item)

    kept.sort(
        key=lambda r: (
            _parse_date(str(r.get("announce_date") or "")) or date.min,
            str(r.get("company") or ""),
            str(r.get("title") or ""),
        ),
        reverse=True,
    )

    out = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "window_years": HISTORY_YEARS,
        "cutoff_date": cutoff.isoformat(),
        "added": added,
        "updated": updated,
        "count": len(kept),
        "items": kept,
    }
    save_all_notices(out, path)
    return out
