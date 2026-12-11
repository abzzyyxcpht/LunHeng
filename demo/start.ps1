<#
.SYNOPSIS
Start the local demo after .\setup.ps1. Keep this window open.
.DESCRIPTION
-RulesOnly permits the basic structured rules demo without third-party packages.
PDF import and author workflow tasks still require their installed dependencies.
For full runtime diagnostics: .venv/Scripts/python.exe -B -X utf8 tools/check_environment.py --require-workswarm
.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -RulesOnly
#>
param([int]$Port=8770,[switch]$RulesOnly)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$taskLocal=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
$taskPython=$null
$taskPrefix=@()
if (Test-Path -LiteralPath $taskLocal) {
    $taskPython=$taskLocal
} elseif ($RulesOnly) {
    $taskCommand=Get-Command python -ErrorAction SilentlyContinue
    if ($taskCommand) {
        $taskPython=$taskCommand.Source
    } else {
        $taskLauncher=Get-Command py -ErrorAction SilentlyContinue
        if (-not $taskLauncher) { throw 'Python not found. Install Python 3.11-3.13, then run .\setup.ps1.' }
        # Run through the launcher itself: resolving sys.executable would
        # round-trip a path through stdout, whose encoding is not ours to choose.
        $taskPython=$taskLauncher.Source
        $taskPrefix=@('-3')
    }
} else {
    throw 'Application environment missing. Run .\setup.ps1 first, or use .\start.ps1 -RulesOnly for basic rules.'
}
if (-not $RulesOnly) {
    & $taskPython @taskPrefix -B -X utf8 (Join-Path $PSScriptRoot 'tools/check_environment.py') --skip-workswarm
    if ($LASTEXITCODE -ne 0) { throw 'Application environment check failed. Run .\setup.ps1 to repair it.' }
}
$taskEngine=if($RulesOnly){'offline-rules'}else{'openjiuwen-workflow'}
Write-Output "LunHeng DEMO: http://127.0.0.1:$Port"
Write-Output 'Keep this window open. Model requests require explicit consent.'
& $taskPython @taskPrefix -B -X utf8 (Join-Path $PSScriptRoot 'prototype/server.py') --port $Port --engine $taskEngine
exit $LASTEXITCODE
