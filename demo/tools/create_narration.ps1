param([Parameter(Mandatory=$true)][string]$SceneFile,[Parameter(Mandatory=$true)][string]$OutputDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$taskScenes = Get-Content -LiteralPath $SceneFile -Raw -Encoding UTF8 | ConvertFrom-Json
$taskSpeech = New-Object System.Speech.Synthesis.SpeechSynthesizer
$taskSpeech.SelectVoice('Microsoft Huihui Desktop')
$taskSpeech.Rate = 0
$taskSpeech.Volume = 100
[System.IO.Directory]::CreateDirectory($OutputDir) | Out-Null
foreach ($taskScene in $taskScenes) {
  $taskAudioPath = Join-Path $OutputDir ($taskScene.id + '.wav')
  $taskSpeech.SetOutputToWaveFile($taskAudioPath)
  $taskSpeech.Speak($taskScene.text)
  $taskSpeech.SetOutputToNull()
}
$taskSpeech.Dispose()
Write-Output 'Narration files created.'
