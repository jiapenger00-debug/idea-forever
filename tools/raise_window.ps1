# Bring a window to the foreground by its handle (decimal or 0x hex).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\raise_window.ps1 4131462

param([Parameter(Mandatory = $true)][string]$Handle)

$code = @'
using System;
using System.Runtime.InteropServices;
public class WinApi {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}
'@
Add-Type -TypeDefinition $code

if ($Handle -like '0x*') { $hwnd = [IntPtr]([Convert]::ToInt64($Handle.Substring(2), 16)) }
else { $hwnd = [IntPtr]([Convert]::ToInt64($Handle, 10)) }
[WinApi]::ShowWindow($hwnd, 9) | Out-Null
[WinApi]::SetForegroundWindow($hwnd) | Out-Null
"raised $Handle"
