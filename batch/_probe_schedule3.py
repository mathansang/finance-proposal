"""Retarget crons and poll with line-buffered output."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

TOKEN = os.environ["GH_TOKEN"]
H = {
    "User-Agent": "cursor-schedule-probe",
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "Content-Type": "application/json",
    "X-GitHub-Api-Version": "2022-11-28",
}


def log(*a):
    print(*a, flush=True)


def req(url: str, method: str = "GET", data=None):
    body = None if data is None else json.dumps(data).encode()
    r = urllib.request.Request(url, data=body, headers=H, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:800]


def put_workflow(repo: str, path: str, message: str, content: str) -> None:
    _, cur = req(f"https://api.github.com/repos/{repo}/contents/{path}")
    payload = {
        "message": message,
        "content": base64.b64encode(content.encode()).decode(),
        "branch": "main",
    }
    if isinstance(cur, dict) and "sha" in cur:
        payload["sha"] = cur["sha"]
    code, put = req(
        f"https://api.github.com/repos/{repo}/contents/{path}",
        "PUT",
        payload,
    )
    sha = ""
    if isinstance(put, dict) and "commit" in put:
        sha = put["commit"]["sha"][:7]
    log("put", repo, path, code, sha)


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc)
    # hit next :37 and also every 15 min
    cron_hour = f"37 * * * *"
    soon = now + dt.timedelta(minutes=2)
    cron_soon = f"{soon.minute} {soon.hour} * * *"
    log("now", now.isoformat(), "cron_soon", cron_soon, "cron_hour", cron_hour)

    fire = f"""name: fire
on:
  schedule:
    - cron: '{cron_soon}'
    - cron: '{cron_hour}'
    - cron: '*/15 * * * *'
  workflow_dispatch:
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: echo fired ${{{{ github.event_name }}}} ${{{{ github.event.schedule }}}} $(date -u +%Y-%m-%dT%H:%M:%SZ)
"""
    put_workflow("mathansang/cron-fire-test", ".github/workflows/fire.yml", f"retarget {cron_soon}", fire)

    # disable+enable fire
    _, wfs = req("https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows")
    for w in wfs.get("workflows", []):
        wid = w["id"]
        log("disable", w["name"], req(
            f"https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows/{wid}/disable", "PUT"
        )[0])
        time.sleep(1)
        log("enable", w["name"], req(
            f"https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows/{wid}/enable", "PUT"
        )[0])

    cutoff = now.isoformat().replace("+00:00", "Z")
    deadline = now + dt.timedelta(hours=2)
    repos = [
        "mathansang/cron-fire-test",
        "mathansang/cron-probe-071736",
        "mathansang/finance-proposal",
    ]
    log("poll until", deadline.isoformat(), "cutoff", cutoff)
    while dt.datetime.now(dt.timezone.utc) < deadline:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S")
        hit = False
        for repo in repos:
            _, runs = req(
                f"https://api.github.com/repos/{repo}/actions/runs?per_page=20&event=schedule"
            )
            recent = [r for r in runs.get("workflow_runs", []) if r.get("created_at", "") >= cutoff]
            log(f"[{stamp}] {repo} total={runs.get('total_count')} recent={len(recent)}")
            for r in recent:
                log("HIT", repo, r["created_at"], r["name"], r.get("conclusion"), (r.get("actor") or {}).get("login"))
                hit = True
        if hit:
            log("SCHEDULE_DELIVERED")
            return
        time.sleep(60)
    log("NO_SCHEDULE_IN_2H")
    raise SystemExit(2)


if __name__ == "__main__":
    main()
