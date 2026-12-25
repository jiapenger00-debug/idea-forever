# List msedgewebview2.exe processes with their command lines (to see which user data folder they use).

$procs = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'msedgewebview2.exe' }
if (-not $procs) { 'no msedgewebview2.exe running'; exit 0 }
foreach ($p in $procs) {
    $cmd = $p.CommandLine
    if ($cmd.Length -gt 220) { $cmd = $cmd.Substring(0, 220) + '...' }
    "pid=$($p.ProcessId) parent=$($p.ParentProcessId) cmd=$cmd"
}
