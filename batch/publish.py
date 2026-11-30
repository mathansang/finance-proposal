"""변경분 commit(data_agents) + Pages 배포(finance-proposal)."""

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


def _git_root(start: Path) -> Path | None:
    r = _run(["git", "rev-parse", "--show-toplevel"], start)
    if r.returncode != 0:
        return None
    top = (r.stdout or "").strip()
    return Path(top) if top else None


def has_remote(repo: Path | None = None, name: str = "origin") -> bool:
    root = repo or _git_root(PROPOSAL_ROOT) or AGENTS_ROOT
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


def _commit_to_agents(
    *,
    message: str,
) -> dict[str, str | bool]:
    """proposal 산출물/소스를 data_agents 저장소에 스테이징·커밋."""
    root = _git_root(PROPOSAL_ROOT) or AGENTS_ROOT
    if not (root / ".git").exists() and _run(["git", "rev-parse", "--git-dir"], root).returncode != 0:
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": f"git 저장소가 아닙니다: {root}",
        }

    # Pages 산출물 + Vue 템플릿 + 배치가 갱신하는 데이터 (data_agents 기준 경로)
    paths = [
        "proposal/docs",
        "proposal/batch/templates",
        "proposal/batch/history.py",
        "proposal/results.md",
        "proposal/webapp/data/results.json",
        "proposal/webapp/data/history_hits.json",
        "proposal/webapp/survey.py",
        "proposal/batch/seed_chatgpt_checklist.py",
    ]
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
        "detail": "data_agents 커밋 완료",
    }


def _push_agents() -> dict[str, str | bool]:
    root = _git_root(PROPOSAL_ROOT) or AGENTS_ROOT
    if not has_remote(root):
        return {
            "ok": True,
            "committed": True,
            "pushed": False,
            "detail": (
                "origin remote가 없습니다. "
                "`git remote add origin <data_agents url>` 후 다시 --push 하세요."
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
                "detail": "data_agents push 완료",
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


def publish_docs(
    *,
    repo: Path | None = None,  # 호환용 (무시: 항상 data_agents 루트 사용)
    push: bool = True,
    message: str | None = None,
) -> dict[str, str | bool]:
    """
    1) page 업데이트 시각 stamp
    2) proposal 변경을 data_agents에 커밋
    3) push=True 이면 data_agents origin push + finance-proposal Pages 배포

    Returns:
        ok, committed, pushed, detail
    """
    del repo  # API 호환
    msg = message or "docs: update finance bid survey (daily batch)"

    try:
        meta = _load_deploy_pages().stamp_page_meta()
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "committed": False,
            "pushed": False,
            "detail": f"page meta stamp 실패: {e}",
        }

    commit_result = _commit_to_agents(message=msg)
    if not commit_result["ok"]:
        return commit_result

    if not push:
        if commit_result["committed"]:
            commit_result["detail"] = (
                f"커밋 완료 (--push 미사용); page_updated_at={meta.get('page_updated_at')}"
            )
        return commit_result

    parts: list[str] = []
    if commit_result["committed"]:
        parts.append(str(commit_result["detail"]))
    elif commit_result["detail"]:
        parts.append(str(commit_result["detail"]))
    parts.append(f"page_updated_at={meta.get('page_updated_at')}")

    agents_push = _push_agents()
    parts.append(str(agents_push["detail"]))
    if not agents_push["ok"]:
        return {
            "ok": False,
            "committed": bool(commit_result["committed"]),
            "pushed": False,
            "detail": " | ".join(parts),
        }

    # 이미 stamp·commit 했으므로 배포 시 재stamp 하지 않음
    pages = _deploy_pages(message=f"pages: {msg}", stamp=False)
    parts.append(str(pages["detail"]))
    return {
        "ok": bool(pages["ok"]),
        "committed": bool(commit_result["committed"]),
        "pushed": bool(agents_push.get("pushed") or pages.get("pushed")),
        "detail": " | ".join(parts),
    }
