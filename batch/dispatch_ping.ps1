# GitHub schedule 대체: 5분마다 schedule-ping workflow_dispatch
$ErrorActionPreference = "Stop"
$raw = "protocol=https`nhost=github.com`n`n" | git credential-manager-core get 2>$null
$env:GH_TOKEN = (($raw | Select-String '^password=').ToString() -replace '^password=','')
gh workflow run schedule-ping.yml -R mathansang/finance-proposal
$ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path "$env:TEMP\finance-schedule-dispatch.log" -Value "$ts dispatched"
