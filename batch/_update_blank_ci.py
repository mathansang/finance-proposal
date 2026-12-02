import base64
import json
import os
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
    with urllib.request.urlopen(r) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw else {}


path = ".github/workflows/blank.yml"
cur = req(f"https://api.github.com/repos/mathansang/cron-fire-test/contents/{path}")
yml = """name: CI

on:
  schedule:
    # GitHub 최소 간격은 5분 (1분 cron 미지원)
    - cron: '*/5 * * * *'
  workflow_dispatch:
  push:
    branches: [ "main" ]
  pull_request:
    branches: [ "main" ]

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run a one-line script
        run: echo "Hello, world! event=${{ github.event_name }} at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
      - name: Run a multi-line script
        run: |
          echo Add other actions to build,
          echo test, and deploy your project.
"""
put = req(
    f"https://api.github.com/repos/mathansang/cron-fire-test/contents/{path}",
    "PUT",
    {
        "message": "ci: schedule every 5 min (GitHub min; 1 min unsupported)",
        "content": base64.b64encode(yml.encode()).decode(),
        "sha": cur["sha"],
        "branch": "main",
    },
)
print("commit", put["commit"]["sha"][:7], put["commit"]["author"])
print("first3", yml.encode()[:3].hex())
for w in req("https://api.github.com/repos/mathansang/cron-fire-test/actions/workflows").get(
    "workflows", []
):
    print(w["name"], w["state"], w["path"])
