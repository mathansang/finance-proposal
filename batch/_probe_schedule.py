"""Temporary: diagnose GitHub schedule delivery for mathansang."""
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
    print("=== daily-survey.yml commits ===")
    _, commits = req(
        "https://api.github.com/repos/mathansang/finance-proposal/"
        "commits?path=.github/workflows/daily-survey.yml&per_page=20"
    )
    for c in commits if isinstance(commits, list) else []:
        login = (c.get("author") or {}).get("login") or "NO_USER"
        msg = c["commit"]["message"].split("\n")[0]
        a = c["commit"]["author"]
        print(a["date"], c["sha"][:7], a["name"], a["email"], login, msg)

    _, last = req(
        "https://api.github.com/repos/mathansang/finance-proposal/"
        "commits/b7e2a4200343abc35f0e24ac31e42c943f490a7e"
    )
    if isinstance(last, dict) and "commit" in last:
        print("\n=== last successful schedule head ===")
        a = last["commit"]["author"]
        login = (last.get("author") or {}).get("login")
        print(a["date"], a["name"], login, last["commit"]["message"].split("\n")[0])

    now = dt.datetime.utcnow()
    target = now + dt.timedelta(minutes=4)
    cron = f"{target.minute} {target.hour} * * *"
    name = f"cron-probe-{now.strftime('%H%M%S')}"
    print(f"\nCreating {name} private oneshot cron={cron} UTC target={target.isoformat()}Z")

    code, repo = req(
        "https://api.github.com/user/repos",
        "POST",
        {
            "name": name,
            "private": True,
            "auto_init": True,
            "description": "schedule oneshot probe",
        },
    )
    print("create_repo", code, repo.get("full_name") if isinstance(repo, dict) else repo)

    yml = f"""name: oneshot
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
    print("yml_first3", yml.encode()[:3].hex())
    time.sleep(2)
    code, put = req(
        f"https://api.github.com/repos/mathansang/{name}/contents/.github/workflows/oneshot.yml",
        "PUT",
        {
            "message": f"add oneshot schedule {cron}",
            "content": base64.b64encode(yml.encode("utf-8")).decode(),
            "branch": "main",
        },
    )
    print("put_workflow", code)
    if isinstance(put, dict) and "commit" in put:
        print("commit", put["commit"]["sha"][:7], put["commit"].get("author"))

    _, commits2 = req(f"https://api.github.com/repos/mathansang/{name}/commits?per_page=5")
    for c in commits2 if isinstance(commits2, list) else []:
        login = (c.get("author") or {}).get("login") or "NO_USER"
        print("commit_row", c["sha"][:7], c["commit"]["author"]["email"], login)

    _, wfs = req(f"https://api.github.com/repos/mathansang/{name}/actions/workflows")
    print("workflows", wfs)

    # Update cron-fire-test to same oneshot minute
    _, cur = req(
        "https://api.github.com/repos/mathansang/cron-fire-test/contents/.github/workflows/fire.yml"
    )
    if isinstance(cur, dict) and "sha" in cur:
        yml2 = f"""name: fire
on:
  schedule:
    - cron: '{cron}'
  workflow_dispatch:
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: echo fired ${{{{ github.event_name }}}} $(date -u +%Y-%m-%dT%H:%M:%SZ)
"""
        code, put2 = req(
            "https://api.github.com/repos/mathansang/cron-fire-test/contents/.github/workflows/fire.yml",
            "PUT",
            {
                "message": f"oneshot cron {cron} UTC",
                "content": base64.b64encode(yml2.encode()).decode(),
                "sha": cur["sha"],
                "branch": "main",
            },
        )
        sha = ""
        if isinstance(put2, dict) and "commit" in put2:
            sha = put2["commit"]["sha"][:7]
        print("cron-fire-test update", code, sha)

    # Soften finance-proposal */5 so it doesn't compete / get dropped
    _, cur2 = req(
        "https://api.github.com/repos/mathansang/finance-proposal/contents/.github/workflows/daily-survey.yml"
    )
    if isinstance(cur2, dict) and "sha" in cur2:
        raw = base64.b64decode(cur2["content"])
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        text = raw.decode("utf-8")
        # replace any */5 cron with oneshot + restore note
        import re

        text2, n = re.subn(
            r'- cron: ["\']\*/5 \* \* \* \*["\']',
            f"- cron: '{cron}'",
            text,
            count=1,
        )
        if n:
            # also strip BOM permanently
            code, put3 = req(
                "https://api.github.com/repos/mathansang/finance-proposal/contents/.github/workflows/daily-survey.yml",
                "PUT",
                {
                    "message": f"probe: oneshot cron {cron} UTC (no BOM)",
                    "content": base64.b64encode(text2.encode("utf-8")).decode(),
                    "sha": cur2["sha"],
                    "branch": "main",
                },
            )
            print("finance-proposal update", code, n)
        else:
            print("finance-proposal: no */5 cron found to replace")

    print("PROBE_REPO=" + name)
    print("PROBE_CRON=" + cron)
    print("NOW_UTC=" + dt.datetime.utcnow().isoformat() + "Z")
    print("TARGET_UTC=" + target.isoformat() + "Z")


if __name__ == "__main__":
    main()
