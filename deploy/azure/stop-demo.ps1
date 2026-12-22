# Azure Automation runbook. Configure DemoContainerAppResourceId on the account.
$ErrorActionPreference = 'Stop'
$appId = Get-AutomationVariable -Name 'DemoContainerAppResourceId'
if ($appId -notmatch '^/subscriptions/[0-9a-f-]{36}/resourceGroups/[^/]+/providers/Microsoft\.App/containerApps/[a-z0-9-]+$') {
    throw 'DemoContainerAppResourceId must be a Container App resource ID.'
}

Disable-AzContextAutosave -Scope Process | Out-Null
Connect-AzAccount -Identity | Out-Null
$result = Invoke-AzRestMethod -Method POST -Path "${appId}/stop?api-version=2025-07-01"
if ($result.StatusCode -notin 200, 202) {
    throw "Container App stop failed with HTTP $($result.StatusCode)."
}
Write-Output "Container App stop accepted with HTTP $($result.StatusCode)."
