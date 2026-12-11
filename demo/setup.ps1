<#
.SYNOPSIS
Install the application and isolated WorkSwarm environments (internet required).
.DESCRIPTION
Requires Python 3.11-3.13. Finds python on PATH or a compatible py launcher
installation. Use -Python 'C:\path\python.exe' to choose explicitly.
-AppOnly installs application dependencies; author workflow tasks need the full
installation. See docs/workswarm-integration.md for runtime isolation.
.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
#>
param([switch]$AppOnly, [string]$Python)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$taskCandidates=@()
if ($Python) {
    $taskCandidates+=@{Executable=$Python; Arguments=@()}
} else {
    $taskCommand=Get-Command python -ErrorAction SilentlyContinue
    if ($taskCommand) { $taskCandidates+=@{Executable=$taskCommand.Source; Arguments=@()} }
    $taskLauncher=Get-Command py -ErrorAction SilentlyContinue
    if ($taskLauncher) {
        foreach ($taskVersion in @('-3.13','-3.12','-3.11')) {
            $taskCandidates+=@{Executable=$taskLauncher.Source; Arguments=@($taskVersion)}
        }
    }
}
$taskBase=$null
$taskArgs=@()
foreach ($taskCandidate in $taskCandidates) {
    try {
        $taskArguments=$taskCandidate.Arguments
        # Version gate by exit code only: parsing stdout would round-trip a path
        # through an encoding the console chooses, which breaks non-ASCII paths.
        & $taskCandidate.Executable @taskArguments -c "import sys; sys.exit(1) if not (3,11)<=sys.version_info[:2]<(3,14) else None" 2>$null
        if ($LASTEXITCODE -eq 0) { $taskBase=$taskCandidate.Executable; $taskArgs=$taskArguments; break }
    } catch { continue }
}
if (-not $taskBase) { throw 'Python 3.11-3.13 not found. Install Python, or run .\setup.ps1 -Python C:\path\python.exe.' }
$taskAppVenv=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $taskAppVenv)) {
    & $taskBase @taskArgs -m venv (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Application virtual environment creation failed. Check Python and directory permissions, then rerun setup.ps1.' }
}
& $taskAppVenv -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Application dependency installation failed.' }
if (-not $AppOnly) {
    $taskSwarmVenv=Join-Path $PSScriptRoot '.workswarm-venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $taskSwarmVenv)) {
        & $taskBase @taskArgs -m venv (Join-Path $PSScriptRoot '.workswarm-venv')
        if ($LASTEXITCODE -ne 0) { throw 'WorkSwarm virtual environment creation failed. Check Python and directory permissions, then rerun setup.ps1.' }
    }
    & $taskSwarmVenv -m pip install -r (Join-Path $PSScriptRoot 'requirements-workswarm.txt')
    if ($LASTEXITCODE -ne 0) { throw 'WorkSwarm dependency installation failed.' }
    & $taskAppVenv -B -X utf8 (Join-Path $PSScriptRoot 'tools/check_environment.py') --require-workswarm
    if ($LASTEXITCODE -ne 0) { throw 'Environment verification failed; see the diagnostic output above.' }
} else {
    & $taskAppVenv -B -X utf8 (Join-Path $PSScriptRoot 'tools/check_environment.py') --skip-workswarm
    if ($LASTEXITCODE -ne 0) { throw 'Application environment verification failed.' }
    Write-Output 'Application-only install: author workflow tasks require .\setup.ps1 without -AppOnly.'
}
Write-Output 'Installation complete. Run .\start.ps1, then open http://127.0.0.1:8770'
