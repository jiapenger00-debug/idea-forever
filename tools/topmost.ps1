# Temporarily make a window topmost (or release it) by handle.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\topmost.ps1 4131462 on|off

param(
    [Parameter(Mandatory = $true)][string]$Handle,
    [Parameter(Mandatory = $true)][ValidateSet('on', 'off')][string]$Mode
)

$code = @'
using System;
using System.Runtime.InteropServices;
public class WinTop {
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}
'@
Add-Type -TypeDefinition $code

if ($Handle -like '0x*') { $hwnd = [IntPtr]([Convert]::ToInt64($Handle.Substring(2), 16)) }
else { $hwnd = [IntPtr]([Convert]::ToInt64($Handle, 10)) }
$SWP_NOMOVE = 0x0002
$SWP_NOSIZE = 0x0001
$SWP_SHOWWINDOW = 0x0040

if ($Mode -eq 'on') {
    [WinTop]::ShowWindow($hwnd, 9) | Out-Null
    [WinTop]::SetWindowPos($hwnd, [IntPtr](-1), 0, 0, 0, 0, $SWP_NOMOVE -bor $SWP_NOSIZE -bor $SWP_SHOWWINDOW) | Out-Null
} else {
    [WinTop]::SetWindowPos($hwnd, [IntPtr](-2), 0, 0, 0, 0, $SWP_NOMOVE -bor $SWP_NOSIZE -bor $SWP_SHOWWINDOW) | Out-Null
}
"$Mode $Handle"
