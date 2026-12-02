"""Add fire2 oneshot and long-poll for any schedule event."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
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
REPOS = [
    "mathansang/cron-fire-test",
    "mathansang/cron-probe-071736",
    "mathansang/finance-proposal",
]


def req(url: str, method: str = "GET", data=None):
    body = None if data is None else json.dumps(data).encode()
    r = urllib.request.Request(url, data=body, headers=H, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:800]


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc)
    target = now + dt.timedelta(minutes=3)
    cron = f"{target.minute} {target.hour} * * *"
    print("oneshot_cron", cron, "target", target.isoformat())

    yml = f"""name: fire2
on:
  schedule:
    - cron: '{cron}'
  workflow_dispatch:
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: 'echo FIRE2 ${{{{ github.event_name }}}}'
"""
    code, put = req(
        "https://api.github.com/repos/mathansang/cron-fire-test/contents/.github/workflows/fire2.yml",
        "PUT",
        {
            "message": f"add fire2 oneshot {cron}",
            "content": base64.b64encode(yml.encode()).decode(),
            "branch": "main",
        },
    )
    print("add_fire2", code, put if code >= 400 else (put.get("commit") or {}).get("sha", "")[:7])

    # disable/enable all workflows on cron-fire-test
    _, wfs = req("https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows")
    for w in wfs.get("workflows", []):
        wid = w["id"]
        print("disable", w["name"], req(
            f"https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows/{wid}/disable",
            "PUT",
        )[0])
        time.sleep(1)
        print("enable", w["name"], req(
            f"https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows/{wid}/enable",
            "PUT",
        )[0])

    # Also retarget private probe
    _, cur = req(
        "https://api.github.com/repos/mathansang/cron-probe-071736/contents/.github/workflows/oneshot.yml"
    )
    if isinstance(cur, dict) and "sha" in cur:
        yml2 = f"""name: oneshot
on:
  schedule:
    - cron: '{cron}'
  workflow_dispatch:
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: echo fired ${{{{ github.event_name }}}}
"""
        code, _ = req(
            "https://api.github.com/repos/mathansang/cron-probe-071736/contents/.github/workflows/oneshot.yml",
            "PUT",
            {
                "message": f"retarget oneshot {cron}",
                "content": base64.b64encode(yml2.encode()).decode(),
                "sha": cur["sha"],
                "branch": "main",
            },
        )
        print("retarget private", code)

    # Long poll: 45 minutes (account historically had multi-hour delay on daily)
    deadline = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=45)
    cutoff = now.isoformat().replace("+00:00", "Z")
    print("poll_until", deadline.isoformat(), "cutoff", cutoff)
    while dt.datetime.now(dt.timezone.utc) < deadline:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S")
        hit = False
        for repo in REPOS:
            _, runs = req(f"https://api.github.com/repos/{repo}/actions/runs?per_page=10&event=schedule")
            recent = [
                r
                for r in runs.get("workflow_runs", [])
                if r.get("created_at", "") >= cutoff
            ]
            print(f"[{stamp}] {repo} schedule_total={runs.get('total_count')} recent_since_cutoff={len(recent)}")
            for r in recent:
                print("  HIT", r["created_at"], r["name"], r.get("conclusion"), (r.get("actor") or {}).get("login"))
                hit = True
        if hit:
            print("SCHEDULE_DELIVERED")
            return
        time.sleep(45)
    print("NO_SCHEDULE_IN_45M")
    raise SystemExit(2)


if __name__ == "__main__":
    main()
