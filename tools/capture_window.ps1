# Capture one window to a PNG with PrintWindow (works even if the window is occluded).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\capture_window.ps1 2752764

param([Parameter(Mandatory = $true)][string]$Handle)

Add-Type -AssemblyName System.Drawing
$code = @'
using System;
using System.Runtime.InteropServices;
public class Shot {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint nFlags);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
}
'@
Add-Type -TypeDefinition $code
[Shot]::SetProcessDPIAware() | Out-Null

if ($Handle -like '0x*') { $hwnd = [IntPtr]([Convert]::ToInt64($Handle.Substring(2), 16)) }
else { $hwnd = [IntPtr]([Convert]::ToInt64($Handle, 10)) }

$rect = New-Object Shot+RECT
[Shot]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$width = $rect.Right - $rect.Left
$height = $rect.Bottom - $rect.Top

$out = Join-Path (Split-Path -Parent $PSScriptRoot) 'data\window_shot.png'
$bitmap = New-Object System.Drawing.Bitmap($width, $height)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$hdc = $graphics.GetHdc()
$ok = [Shot]::PrintWindow($hwnd, $hdc, 2)
$graphics.ReleaseHdc($hdc)
$graphics.Dispose()
$bitmap.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$bitmap.Dispose()
"ok=$ok size=${width}x${height} out=$out"
