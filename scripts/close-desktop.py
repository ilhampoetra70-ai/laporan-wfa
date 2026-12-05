"""Test helper: request normal window close for one explicitly supplied test process."""
import ctypes
from ctypes import wintypes
import json
import sys

target = int(sys.argv[1])
user = ctypes.WinDLL('user32', use_last_error=True)
callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
found = []
@callback_type
def visit(hwnd, _):
    owner = wintypes.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    title = ctypes.create_unicode_buffer(256)
    user.GetWindowTextW(hwnd, title, 256)
    if owner.value == target and title.value == 'Laporan WFA':
        found.append(int(hwnd))
        if '--show' in sys.argv:
            user.ShowWindow(hwnd, 4)  # Show without activating/focusing the test window.
        else:
            user.PostMessageW(hwnd, 0x10, 0, 0)
        return False
    return True
user.EnumWindows(visit, 0)
print(json.dumps({'requested_pid': target, 'windows': found}))
raise SystemExit(0 if found else 2)
