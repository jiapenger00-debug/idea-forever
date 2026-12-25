# Play a wav file through the default output device (for end-to-end mic tests).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\play_wav.ps1 [relative path]

param([string]$Relative = 'data\tts_test.wav')

$path = Join-Path (Split-Path -Parent $PSScriptRoot) $Relative
if (-not (Test-Path $path)) { "not found: $path"; exit 1 }

$player = New-Object System.Media.SoundPlayer $path
$player.PlaySync()
$player.Dispose()
"played $path"
