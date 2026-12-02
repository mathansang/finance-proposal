from __future__ import annotations

import base64
import datetime as dt
import json
import os
import time
import urllib.request

TOKEN = os.environ["GH_TOKEN"]
H = {
    "User-Agent": "c",
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "Content-Type": "application/json",
    "X-GitHub-Api-Version": "2022-11-28",
}


def req(url, method="GET", data=None):
    body = None if data is None else json.dumps(data).encode()
    r = urllib.request.Request(url, data=body, headers=H, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except Exception as e:
        if hasattr(e, "read"):
            return getattr(e, "code", 0), e.read().decode()[:500]
        return 0, str(e)


def main():
    now = dt.datetime.now(dt.timezone.utc)
    soon = now + dt.timedelta(minutes=3)
    cron = f"{soon.minute} {soon.hour} * * *"
    name = "scheduletest1"
    print("create", name, "cron", cron, flush=True)
    req(f"https://api.github.com/repos/mathansang/{name}", "DELETE")
    time.sleep(2)
    code, repo = req(
        "https://api.github.com/user/repos",
        "POST",
        {
            "name": name,
            "private": False,
            "auto_init": True,
            "description": "schedule isolation test",
        },
    )
    print("create_repo", code, flush=True)
    time.sleep(2)
    yml = f"""name: ping
on:
  schedule:
    - cron: '{cron}'
  workflow_dispatch:
jobs:
  p:
    runs-on: ubuntu-latest
    steps:
      - run: echo ok
"""
    code, put = req(
        f"https://api.github.com/repos/mathansang/{name}/contents/.github/workflows/ping.yml",
        "PUT",
        {
            "message": f"schedule {cron}",
            "content": base64.b64encode(yml.encode()).decode(),
            "branch": "main",
        },
    )
    print("put", code, flush=True)
    code, info = req(f"https://api.github.com/repos/mathansang/{name}")
    if isinstance(info, dict):
        print("size", info.get("size"), "private", info.get("private"), flush=True)
    code, wfs = req(f"https://api.github.com/repos/mathansang/{name}/actions/workflows")
    print("wfs", wfs, flush=True)
    print("TARGET", soon.isoformat(), flush=True)

    cutoff = now.isoformat().replace("+00:00", "Z")
    deadline = soon + dt.timedelta(minutes=15)
    while dt.datetime.now(dt.timezone.utc) < deadline:
        _, runs = req(
            f"https://api.github.com/repos/mathansang/{name}/actions/runs?per_page=10"
        )
        sched = [r for r in runs.get("workflow_runs", []) if r.get("event") == "schedule"]
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S")
        print(
            f"[{stamp}] total={runs.get('total_count')} schedule={len(sched)}",
            flush=True,
        )
        if any(r.get("created_at", "") >= cutoff for r in sched):
            print("HIT", sched[0], flush=True)
            return
        time.sleep(30)
    print("NO_HIT", flush=True)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
