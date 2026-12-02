# Poll until a schedule-triggered run appears. Exit 0 when found.
$ErrorActionPreference = "Stop"
function Get-Token {
  $raw = "protocol=https`nhost=github.com`n`n" | git credential-manager-core get 2>$null
  ($raw | Select-String '^password=').ToString() -replace '^password=',''
}
$env:GH_TOKEN = Get-Token
$deadline = (Get-Date).AddMinutes(90)
while ((Get-Date) -lt $deadline) {
  $now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  $fire = gh api "repos/mathansang/cron-fire-test/actions/runs?event=schedule&per_page=1" | ConvertFrom-Json
  $ping = gh api "repos/mathansang/finance-proposal/actions/runs?event=schedule&per_page=1" | ConvertFrom-Json
  $fireAt = $null
  $pingAt = $null
  if ($fire.workflow_runs.Count -gt 0) { $fireAt = $fire.workflow_runs[0].created_at }
  if ($ping.workflow_runs.Count -gt 0) { $pingAt = $ping.workflow_runs[0].created_at }
  Write-Host "[$now] cron-fire-test schedule=$fireAt | finance-proposal newest_schedule=$pingAt"
  if ($fireAt -and ([datetime]$fireAt -gt [datetime]"2026-12-02T04:00:00Z")) {
    Write-Host "SUCCESS: cron-fire-test schedule fired at $fireAt"
    exit 0
  }
  if ($pingAt -and ([datetime]$pingAt -gt [datetime]"2026-12-02T04:00:00Z")) {
    Write-Host "SUCCESS: finance-proposal schedule fired at $pingAt"
    exit 0
  }
  Start-Sleep -Seconds 120
}
Write-Host "TIMEOUT: no schedule event"
exit 1
