param([switch]$Apply, [switch]$SkipReleaseReport)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$taskRoot=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskWorkspace=(Resolve-Path -LiteralPath (Join-Path $taskRoot '..')).Path
if ((Split-Path -Leaf $taskRoot) -ne 'demo') { throw 'Cleanup is restricted to the development demo workspace.' }
if (((Get-Item -LiteralPath $taskRoot -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse workspace rejected.' }

# Only generated work is disposable. Preserve all assets, evidence and user data.
$taskTargets=[Collections.Generic.List[string]]::new()
foreach ($taskRelative in @('build','logs','.pytest_cache')) { $taskTargets.Add((Join-Path $taskRoot $taskRelative)) }
$taskDraft=(-join [char]0x6280,[char]0x672F,[char]0x62A5,[char]0x544A)+'.html'
$taskTargets.Add((Join-Path $taskRoot ('output/'+$taskDraft)))
$taskTargets.Add((Join-Path $taskWorkspace '_render_demo'))

# Discover source caches without following links or entering dependency environments.
foreach ($taskRelative in @('prototype','tools')) {
    $taskScan=Join-Path $taskRoot $taskRelative
    if (-not (Test-Path -LiteralPath $taskScan)) { continue }
    $taskStack=[Collections.Generic.Stack[string]]::new()
    $taskStack.Push($taskScan)
    while ($taskStack.Count -gt 0) {
        $taskScan=$taskStack.Pop()
        $taskItem=Get-Item -LiteralPath $taskScan -Force
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
        if ($taskItem.Name -in @('__pycache__','.pytest_cache')) {
            $taskTargets.Add($taskItem.FullName)
            continue
        }
        foreach ($taskChild in @(Get-ChildItem -LiteralPath $taskScan -Directory -Force)) { $taskStack.Push($taskChild.FullName) }
    }
}

# Validate the whole plan before deletion; a late unsafe target rejects all work.
$taskPrefix=$taskRoot.TrimEnd([IO.Path]::DirectorySeparatorChar)+[IO.Path]::DirectorySeparatorChar
$taskEntries=[Collections.Generic.List[object]]::new()
$taskTotal=[long]0
foreach ($taskTarget in @($taskTargets | Select-Object -Unique)) {
    $taskAbsolute=[IO.Path]::GetFullPath($taskTarget)
    $taskIsDemo=$taskAbsolute.StartsWith($taskPrefix,[StringComparison]::OrdinalIgnoreCase)
    $taskIsRoot=(Split-Path -Parent $taskAbsolute) -eq $taskWorkspace -and (Split-Path -Leaf $taskAbsolute) -eq '_render_demo'
    if (-not ($taskIsDemo -or $taskIsRoot)) { throw "Out-of-scope cleanup target: $taskAbsolute" }
    if (-not (Test-Path -LiteralPath $taskAbsolute)) { continue }
    $taskAncestor=$taskAbsolute
    while ($taskAncestor -ne $taskWorkspace) {
        if (((Get-Item -LiteralPath $taskAncestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Reparse target rejected: $taskAncestor" }
        $taskAncestor=Split-Path -Parent $taskAncestor
    }
    $taskBytes=[long]0
    $taskFiles=0
    $taskStack=[Collections.Generic.Stack[string]]::new()
    $taskStack.Push($taskAbsolute)
    while ($taskStack.Count -gt 0) {
        $taskCurrent=$taskStack.Pop()
        $taskItem=Get-Item -LiteralPath $taskCurrent -Force
        if (($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Nested reparse target rejected.' }
        if ($taskItem.PSIsContainer) {
            foreach ($taskChild in @(Get-ChildItem -LiteralPath $taskItem.FullName -Force)) { $taskStack.Push($taskChild.FullName) }
        } else { $taskBytes+=[long]$taskItem.Length; $taskFiles++ }
    }
    $taskEntries.Add(@{path=$taskAbsolute.Substring($taskWorkspace.Length+1);absolute=$taskAbsolute;bytes=$taskBytes;files=$taskFiles})
    $taskTotal+=$taskBytes
}
if ($Apply) {
    foreach ($taskEntry in $taskEntries) { Remove-Item -LiteralPath $taskEntry.absolute -Recurse -Force }
}
$taskPublic=@($taskEntries | ForEach-Object { @{path=$_.path;bytes=$_.bytes;files=$_.files} })
$taskReport=@{
    checked_at_utc=[DateTime]::UtcNow.ToString('o');applied=[bool]$Apply;bytes=$taskTotal;targets=$taskPublic
    preserved='V5, source, all evidence and assets, deliverables, archives, user .local data, app .venv and _wsenv runtime.'
}
if ($Apply -and -not $SkipReleaseReport) {
    $taskEvidence=Join-Path $taskRoot 'evidence/release'
    New-Item -ItemType Directory -Path $taskEvidence -Force | Out-Null
    $taskReport | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $taskEvidence 'cleanup_report.json') -Encoding UTF8
}
Write-Output ($taskReport | ConvertTo-Json -Depth 8)
