# Generate a test speech clip with the built-in Windows speech synthesizer.
# The speech text lives in tts_text.txt (UTF-8) so this script stays pure ASCII,
# which keeps Windows PowerShell 5.1 from misreading the file.
#
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\make_tts_sample.ps1

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech

$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root 'data\tts_test.wav'
$dir = Split-Path -Parent $out
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }

$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$all = $voice.GetInstalledVoices()
$zh = $all | Where-Object { $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1

if ($zh) {
    $voice.SelectVoice($zh.VoiceInfo.Name)
    $text = (Get-Content -Path (Join-Path $PSScriptRoot 'tts_text.txt') -Raw -Encoding UTF8).Trim()
    $lang = 'zh'
    $voiceName = $zh.VoiceInfo.Name
} else {
    $text = 'I have an idea about recording ideas with my voice.'
    $lang = 'en'
    $voiceName = 'default'
}

$voice.SetOutputToWaveFile($out)
$voice.Speak($text)
$voice.Dispose()

"voices=$($all.Count) voice=$voiceName lang=$lang out=$out"
