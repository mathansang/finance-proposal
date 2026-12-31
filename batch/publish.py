"""docs/ 변경분 git commit/push.

- data_agents monorepo: data_agents에 커밋/푸시 후 finance-proposal 미러 배포
- finance-proposal 단독(미러본): 이 저장소 origin에 직접 커밋/푸시 (Pages /docs)
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path


PROPOSAL_ROOT = Path(__file__).resolve().parent.parent
AGENTS_ROOT = PROPOSAL_ROOT.parent


def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _git_toplevel(start: Path) -> Path | None:
    r = _run(["git", "rev-parse", "--show-toplevel"], start)
    if r.returncode != 0:
        return None
    top = (r.stdout or "").strip()
    return Path(top) if top else None


def is_monorepo() -> bool:
    """data_agents 레이아웃이면 True (scripts/deploy_pages.py + proposal/)."""
    return (AGENTS_ROOT / "scripts" / "deploy_pages.py").is_file() and (
        AGENTS_ROOT / "proposal"
    ).is_dir()


def has_remote(repo: Path | None = None, name: str = "origin") -> bool:
    root = repo or _git_toplevel(PROPOSAL_ROOT) or PROPOSAL_ROOT
    r = _run(["git", "remote", "get-url", name], root)
    return r.returncode == 0 and bool((r.stdout or "").strip())


def _load_deploy_pages():
    path = AGENTS_ROOT / "scripts" / "deploy_pages.py"
    spec = importlib.util.spec_from_file_location("deploy_pages", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"deploy_pages 로드 실패: {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stamp_page_meta_standalone() -> dict[str, str]:
    """finance-proposal 단독 실행 시 report 메타로 data.json stamp."""
    # batch 패키지 경로
    if str(PROPOSAL_ROOT) not in sys.path:
        sys.path.insert(0, str(PROPOSAL_ROOT))
    from batch.report import _page_build_meta  # noqa: WPS433

    import json

    data_path = PROPOSAL_ROOT / "docs" / "data.json"
    meta = _page_build_meta(PROPOSAL_ROOT)
    payload = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("docs/data.json 형식 오류")
    payload.update(meta)
    data_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return meta


def _commit_paths(
    *,
    root: Path,
    paths: list[str],
    message: str,
) -> dict[str, str | bool]:
    if _run(["git", "rev-parse", "--git-dir"], root).returncode != 0:
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": f"git 저장소가 아닙니다: {root}",
        }

    add = _run(["git", "add", "--", *paths], root)
    if add.returncode != 0:
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": (add.stderr or add.stdout or "git add 실패").strip(),
        }

    status = _run(["git", "status", "--porcelain", "--", *paths], root)
    if not (status.stdout or "").strip():
        return {
            "ok": True,
            "committed": False,
            "pushed": False,
            "detail": "커밋할 변경 없음",
        }

    commit = _run(["git", "commit", "-m", message], root)
    if commit.returncode != 0:
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": (commit.stderr or commit.stdout or "git commit 실패").strip(),
        }

    return {
        "ok": True,
        "committed": True,
        "pushed": False,
        "detail": "커밋 완료",
    }


def _push_origin(root: Path) -> dict[str, str | bool]:
    if not has_remote(root):
        return {
            "ok": True,
            "committed": True,
            "pushed": False,
            "detail": (
                "origin remote가 없습니다. "
                "`git remote add origin <url>` 후 다시 --push 하세요."
            ),
        }

    detail = "git push 실패"
    for attempt in range(2):
        _run(["git", "pull", "--rebase", "--autostash", "origin", "HEAD"], root)
        branch = (_run(["git", "rev-parse", "--abbrev-ref", "HEAD"], root).stdout or "").strip()
        if not branch or branch == "HEAD":
            branch = "main"
        pushed = _run(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], root)
        if pushed.returncode == 0:
            return {
                "ok": True,
                "committed": True,
                "pushed": True,
                "detail": "origin push 완료",
            }
        detail = (pushed.stderr or pushed.stdout or "git push 실패").strip()
        if attempt == 0 and (
            "fetch first" in detail
            or "non-fast-forward" in detail
            or "rejected" in detail
        ):
            continue
        break

    return {
        "ok": False,
        "committed": True,
        "pushed": False,
        "detail": detail,
    }


def _deploy_pages(*, message: str | None = None, stamp: bool = False) -> dict[str, str | bool]:
    script = AGENTS_ROOT / "scripts" / "deploy_pages.py"
    if not script.is_file():
        return {
            "ok": False,
            "pushed": False,
            "detail": f"배포 스크립트 없음: {script}",
        }
    cmd = [sys.executable, str(script)]
    if message:
        cmd.extend(["--message", message])
    if not stamp:
        cmd.append("--no-stamp")
    r = subprocess.run(
        cmd,
        cwd=str(AGENTS_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    return {
        "ok": r.returncode == 0,
        "pushed": r.returncode == 0 and "push 완료" in out,
        "detail": out or ("deploy_pages 실패" if r.returncode else "deploy_pages 완료"),
    }


def _publish_standalone(*, push: bool, message: str) -> dict[str, str | bool]:
    """finance-proposal(또는 proposal 단독 git)에서 실행."""
    root = _git_toplevel(PROPOSAL_ROOT) or PROPOSAL_ROOT
    try:
        meta = _stamp_page_meta_standalone()
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": f"page meta stamp 실패: {e}",
        }

    paths = [
        "docs",
        "batch/templates",
        "batch/README.md",
        "batch/history.py",
        "batch/publish.py",
        "batch/report.py",
        "prompt.md",
        "results.md",
        "webapp/data/results.json",
        "webapp/data/history_hits.json",
        "webapp/data/all_notices.json",
        "webapp/survey.py",
        "webapp/templates/index.html",
        "webapp/static/css/style.css",
        "webapp/static/js/app.js",
        "webapp/test_target_keywords.py",
        "batch/seed_chatgpt_checklist.py",
        ".github/workflows/daily-survey.yml",
    ]
    commit_result = _commit_paths(root=root, paths=paths, message=message)
    if not commit_result["ok"]:
        return commit_result

    detail_parts = [
        str(commit_result["detail"]),
        f"page_updated_at={meta.get('page_updated_at')}",
    ]
    if not push:
        return {
            "ok": True,
            "committed": bool(commit_result["committed"]),
            "pushed": False,
            "detail": " | ".join(detail_parts) + " (--push 미사용)",
        }

    pushed = _push_origin(root)
    detail_parts.append(str(pushed["detail"]))
    return {
        "ok": bool(pushed["ok"]),
        "committed": bool(commit_result["committed"]),
        "pushed": bool(pushed.get("pushed")),
        "detail": " | ".join(detail_parts),
    }


def _publish_monorepo(*, push: bool, message: str) -> dict[str, str | bool]:
    """data_agents/proposal 에서 실행."""
    try:
        meta = _load_deploy_pages().stamp_page_meta()
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": f"page meta stamp 실패: {e}",
        }

    root = _git_toplevel(PROPOSAL_ROOT) or AGENTS_ROOT
    paths = [
        "proposal/docs",
        "proposal/batch/templates",
        "proposal/batch/README.md",
        "proposal/batch/history.py",
        "proposal/batch/publish.py",
        "proposal/batch/report.py",
        "proposal/prompt.md",
        "proposal/results.md",
        "proposal/webapp/data/results.json",
        "proposal/webapp/data/history_hits.json",
        "proposal/webapp/data/all_notices.json",
        "proposal/webapp/survey.py",
        "proposal/webapp/templates/index.html",
        "proposal/webapp/static/css/style.css",
        "proposal/webapp/static/js/app.js",
        "proposal/webapp/test_target_keywords.py",
        "proposal/batch/seed_chatgpt_checklist.py",
        "proposal/.github/workflows/daily-survey.yml",
    ]
    commit_result = _commit_paths(root=root, paths=paths, message=message)
    if not commit_result["ok"]:
        return commit_result

    parts = [
        str(commit_result["detail"]),
        f"page_updated_at={meta.get('page_updated_at')}",
    ]
    if not push:
        return {
            "ok": True,
            "committed": bool(commit_result["committed"]),
            "pushed": False,
            "detail": " | ".join(parts) + " (--push 미사용)",
        }

    agents_push = _push_origin(root)
    parts.append(str(agents_push["detail"]))
    if not agents_push["ok"]:
        return {
            "ok": False,
            "committed": bool(commit_result["committed"]),
            "pushed": False,
            "detail": " | ".join(parts),
        }

    pages = _deploy_pages(message=f"pages: {message}", stamp=False)
    parts.append(str(pages["detail"]))
    return {
        "ok": bool(pages["ok"]),
        "committed": bool(commit_result["committed"]),
        "pushed": bool(agents_push.get("pushed") or pages.get("pushed")),
        "detail": " | ".join(parts),
    }


def publish_docs(
    *,
    repo: Path | None = None,
    push: bool = True,
    message: str | None = None,
) -> dict[str, str | bool]:
    """
    docs/ 등 변경을 커밋하고, push=True면 origin(및 monorepo면 Pages 미러)에 반영.

    Returns:
        ok, committed, pushed, detail
    """
    del repo  # API 호환
    msg = message or "docs: update finance bid survey (daily batch)"
    if is_monorepo():
        return _publish_monorepo(push=push, message=msg)
    return _publish_standalone(push=push, message=msg)
