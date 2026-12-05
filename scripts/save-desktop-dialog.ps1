param([Parameter(Mandatory=$true)][int]$TargetProcessId,
      [Parameter(Mandatory=$true)][string]$Destination)
# UI acceptance helper. Only controls belonging to the supplied test process are touched.
$ErrorActionPreference = 'Stop'
Add-Type @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class OwnedSaveDialog {
    private delegate bool EnumProc(IntPtr window, IntPtr parameter);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc callback, IntPtr parameter);
    [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent, EnumProc callback, IntPtr parameter);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr window, StringBuilder name, int maximum);
    [DllImport("user32.dll")] private static extern int GetDlgCtrlID(IntPtr window);
    [DllImport("user32.dll")] private static extern IntPtr GetDlgItem(IntPtr window, int control);
    [DllImport("user32.dll", CharSet=CharSet.Unicode, EntryPoint="SendMessageW")] private static extern IntPtr SetText(IntPtr window, uint message, IntPtr parameter, string text);
    [DllImport("user32.dll", EntryPoint="PostMessageW")] private static extern bool PostMessage(IntPtr window, uint message, IntPtr first, IntPtr second);
    private static IntPtr FindEdit(IntPtr dialog) {
        IntPtr filename = IntPtr.Zero;
        EnumChildWindows(dialog, (window, parameter) => {
            var name = new StringBuilder(256); GetClassName(window, name, 256);
            if (name.ToString() == "Edit" && GetDlgCtrlID(window) == 1001) { filename = window; return false; }
            return true;
        }, IntPtr.Zero);
        return filename;
    }
    public static IntPtr FindReady(uint process) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((window, parameter) => {
            uint owner; GetWindowThreadProcessId(window, out owner);
            var name = new StringBuilder(256); GetClassName(window, name, 256);
            if (owner == process && name.ToString() == "#32770") {
                if (FindEdit(window) != IntPtr.Zero && GetDlgItem(window, 1) != IntPtr.Zero) {
                    found = window;
                    return false;
                }
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }
    public static bool Save(IntPtr dialog, string destination) {
        IntPtr filename = FindEdit(dialog);
        IntPtr save = GetDlgItem(dialog, 1);
        if (filename == IntPtr.Zero || save == IntPtr.Zero) return false;
        SetText(filename, 12, IntPtr.Zero, destination);
        return PostMessage(save, 245, IntPtr.Zero, IntPtr.Zero);
    }
}
'@
$dialog = $null
for ($attempt = 0; $attempt -lt 150; $attempt++) {
    $handle = [OwnedSaveDialog]::FindReady($TargetProcessId)
    if ($handle -ne [IntPtr]::Zero) { $dialog = $handle; break }
    Start-Sleep -Milliseconds 200
}
if ($null -eq $dialog) {
    throw 'Save dialog not found for the owned test process.'
}
Start-Sleep -Milliseconds 200
$saved = $false
for ($retry = 0; $retry -lt 3; $retry++) {
    if ([OwnedSaveDialog]::Save($dialog, $Destination)) { $saved = $true; break }
    Start-Sleep -Milliseconds 200
}
if (-not $saved) {
    throw 'Save dialog controls were not found.'
}
Write-Output 'NATIVE_SAVE_DIALOG_OK'
