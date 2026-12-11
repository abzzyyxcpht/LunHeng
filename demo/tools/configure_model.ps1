$ErrorActionPreference = 'Stop'
if (-not $env:LOCALAPPDATA) { throw 'LOCALAPPDATA is required on Windows.' }
$credentialDirectory = Join-Path $env:LOCALAPPDATA 'LunHeng'
$credentialPath = Join-Path $credentialDirectory 'minimax-v2.key'
$secureKey = Read-Host 'MiniMax API key (input is hidden)' -AsSecureString
try {
    if ($secureKey.Length -eq 0) { throw 'The API key must not be empty.' }
    [IO.Directory]::CreateDirectory($credentialDirectory) | Out-Null
    $encryptedKey = ConvertFrom-SecureString -SecureString $secureKey
    [IO.File]::WriteAllText($credentialPath, $encryptedKey, (New-Object Text.UTF8Encoding($false)))
    $credentialAcl = New-Object Security.AccessControl.FileSecurity
    $currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $credentialAcl.SetOwner($currentUser)
    $credentialAcl.SetAccessRuleProtection($true, $false)
    $credentialRule = New-Object Security.AccessControl.FileSystemAccessRule($currentUser, 'FullControl', 'Allow')
    $credentialAcl.AddAccessRule($credentialRule)
    Set-Acl -LiteralPath $credentialPath -AclObject $credentialAcl
    Write-Host 'Saved user-bound Windows DPAPI credential. The key is not in the project.'
    Write-Host 'LUNHENG_API_KEY, if set, takes precedence over this saved credential.'
} finally {
    $secureKey.Dispose()
    $encryptedKey = $null
}
