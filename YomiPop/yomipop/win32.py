"""使っている Win32 API（ctypes）。

64 ビットでポインターやハンドルが切り詰められないように、すべての関数に argtypes / restype を付けて宣言する。
標準ライブラリ以外は使わない（pywin32 などの拡張モジュールは署名がなく、スマート アプリ コントロールに止められることがあるため）。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HRESULT = ctypes.c_long
COLORREF = wt.DWORD

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
shcore = ctypes.WinDLL("shcore")
ole32 = ctypes.WinDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")
winmm = ctypes.WinDLL("winmm")


def _fn(dll, name, restype, *argtypes):
    func = getattr(dll, name)
    func.restype = restype
    func.argtypes = argtypes
    return func


# ----------------------------------------------------------------------
# 構造体
# ----------------------------------------------------------------------

class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("message", wt.UINT), ("wParam", wt.WPARAM), ("lParam", wt.LPARAM),
                ("time", wt.DWORD), ("pt", POINT), ("lPrivate", wt.DWORD)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", wt.HDC), ("fErase", wt.BOOL), ("rcPaint", RECT), ("fRestore", wt.BOOL),
                ("fIncUpdate", wt.BOOL), ("rgbReserved", ctypes.c_byte * 32)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wt.DWORD)]


class MARGINS(ctypes.Structure):
    _fields_ = [("cxLeftWidth", ctypes.c_int), ("cxRightWidth", ctypes.c_int),
                ("cyTopHeight", ctypes.c_int), ("cyBottomHeight", ctypes.c_int)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("dwFlags", wt.DWORD), ("hwndTrack", wt.HWND), ("dwHoverTime", wt.DWORD)]


class MINMAXINFO(ctypes.Structure):
    _fields_ = [("ptReserved", POINT), ("ptMaxSize", POINT), ("ptMaxPosition", POINT),
                ("ptMinTrackSize", POINT), ("ptMaxTrackSize", POINT)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> "GUID":
        import uuid
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", wt.HICON)]


class TEXTMETRICW(ctypes.Structure):
    _fields_ = [("tmHeight", wt.LONG), ("tmAscent", wt.LONG), ("tmDescent", wt.LONG),
                ("tmInternalLeading", wt.LONG), ("tmExternalLeading", wt.LONG), ("tmAveCharWidth", wt.LONG),
                ("tmMaxCharWidth", wt.LONG), ("tmWeight", wt.LONG), ("tmOverhang", wt.LONG),
                ("tmDigitizedAspectX", wt.LONG), ("tmDigitizedAspectY", wt.LONG), ("tmFirstChar", wt.WCHAR),
                ("tmLastChar", wt.WCHAR), ("tmDefaultChar", wt.WCHAR), ("tmBreakChar", wt.WCHAR),
                ("tmItalic", wt.BYTE), ("tmUnderlined", wt.BYTE), ("tmStruckOut", wt.BYTE),
                ("tmPitchAndFamily", wt.BYTE), ("tmCharSet", wt.BYTE)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


# ----------------------------------------------------------------------
# 定数
# ----------------------------------------------------------------------

WM_NULL = 0x0000
WM_CREATE = 0x0001
WM_DESTROY = 0x0002
WM_SIZE = 0x0005
WM_PAINT = 0x000F
WM_CLOSE = 0x0010
WM_QUIT = 0x0012
WM_ERASEBKGND = 0x0014
WM_SETTINGCHANGE = 0x001A
WM_SETCURSOR = 0x0020
WM_MOUSEACTIVATE = 0x0021
WM_GETMINMAXINFO = 0x0024
WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_NCACTIVATE = 0x0086
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_TIMER = 0x0113
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_MOUSEHWHEEL = 0x020E
WM_CAPTURECHANGED = 0x0215
WM_MOUSELEAVE = 0x02A3
WM_DPICHANGED = 0x02E0
WM_THEMECHANGED = 0x031A
WM_DISPLAYCHANGE = 0x007E
WM_CONTEXTMENU = 0x007B
WM_APP = 0x8000

WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

CS_DROPSHADOW = 0x00020000

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1

MA_NOACTIVATE = 3
HTCLIENT = 1
IDC_ARROW = 32512
IDC_HAND = 32649
TME_LEAVE = 0x00000002

PM_NOREMOVE = 0x0000
PM_REMOVE = 0x0001

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
LLMHF_INJECTED = 0x01
LLKHF_INJECTED = 0x10

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_ESCAPE = 0x1B
VK_INSERT = 0x2D
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000

MONITOR_DEFAULTTOPRIMARY = 1
MONITOR_DEFAULTTONEAREST = 2
MDT_EFFECTIVE_DPI = 0
SM_CXSMICON = 49
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

TRANSPARENT = 1
CLEARTYPE_QUALITY = 5
DEFAULT_CHARSET = 1
FW_NORMAL = 400
FW_BOLD = 700
NULL_PEN = 8
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0

DWMWA_TRANSITIONS_FORCEDISABLED = 3
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2

NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIM_SETVERSION = 4
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIF_INFO = 0x10
NIF_SHOWTIP = 0x80
NIIF_INFO = 0x01
NIIF_WARNING = 0x02
NOTIFYICON_VERSION_4 = 4
NIN_SELECT = 0x0400
NIN_KEYSELECT = 0x0401

MF_STRING = 0x0000
MF_GRAYED = 0x0001
MF_CHECKED = 0x0008
MF_SEPARATOR = 0x0800
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010

ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0
INFINITE = 0xFFFFFFFF
EVENT_MODIFY_STATE = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

COINIT_APARTMENTTHREADED = 0x2
CLSCTX_SERVER = 0x15

# ----------------------------------------------------------------------
# user32
# ----------------------------------------------------------------------

GetMessageW = _fn(user32, "GetMessageW", wt.BOOL, ctypes.POINTER(MSG), wt.HWND, wt.UINT, wt.UINT)
PeekMessageW = _fn(user32, "PeekMessageW", wt.BOOL, ctypes.POINTER(MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT)
TranslateMessage = _fn(user32, "TranslateMessage", wt.BOOL, ctypes.POINTER(MSG))
DispatchMessageW = _fn(user32, "DispatchMessageW", LRESULT, ctypes.POINTER(MSG))
PostMessageW = _fn(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
PostThreadMessageW = _fn(user32, "PostThreadMessageW", wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
PostQuitMessage = _fn(user32, "PostQuitMessage", None, ctypes.c_int)
DefWindowProcW = _fn(user32, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
RegisterClassExW = _fn(user32, "RegisterClassExW", wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
CreateWindowExW = _fn(user32, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU,
                      wt.HINSTANCE, wt.LPVOID)
DestroyWindow = _fn(user32, "DestroyWindow", wt.BOOL, wt.HWND)
ShowWindow = _fn(user32, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
SetWindowPos = _fn(user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                   ctypes.c_int, ctypes.c_int, wt.UINT)
GetWindowRect = _fn(user32, "GetWindowRect", wt.BOOL, wt.HWND, ctypes.POINTER(RECT))
GetClientRect = _fn(user32, "GetClientRect", wt.BOOL, wt.HWND, ctypes.POINTER(RECT))
InvalidateRect = _fn(user32, "InvalidateRect", wt.BOOL, wt.HWND, ctypes.c_void_p, wt.BOOL)
UpdateWindow = _fn(user32, "UpdateWindow", wt.BOOL, wt.HWND)
BeginPaint = _fn(user32, "BeginPaint", wt.HDC, wt.HWND, ctypes.POINTER(PAINTSTRUCT))
EndPaint = _fn(user32, "EndPaint", wt.BOOL, wt.HWND, ctypes.POINTER(PAINTSTRUCT))
GetDC = _fn(user32, "GetDC", wt.HDC, wt.HWND)
ReleaseDC = _fn(user32, "ReleaseDC", ctypes.c_int, wt.HWND, wt.HDC)
FillRect = _fn(user32, "FillRect", ctypes.c_int, wt.HDC, ctypes.POINTER(RECT), wt.HBRUSH)
SetTimer = _fn(user32, "SetTimer", ULONG_PTR, wt.HWND, ULONG_PTR, wt.UINT, ctypes.c_void_p)
KillTimer = _fn(user32, "KillTimer", wt.BOOL, wt.HWND, ULONG_PTR)
LoadCursorW = _fn(user32, "LoadCursorW", wt.HANDLE, wt.HINSTANCE, ctypes.c_void_p)
SetCursor = _fn(user32, "SetCursor", wt.HANDLE, wt.HANDLE)
SetCapture = _fn(user32, "SetCapture", wt.HWND, wt.HWND)
ReleaseCapture = _fn(user32, "ReleaseCapture", wt.BOOL)
GetCapture = _fn(user32, "GetCapture", wt.HWND)
TrackMouseEvent = _fn(user32, "TrackMouseEvent", wt.BOOL, ctypes.POINTER(TRACKMOUSEEVENT))
GetCursorPos = _fn(user32, "GetCursorPos", wt.BOOL, ctypes.POINTER(POINT))
SetWindowsHookExW = _fn(user32, "SetWindowsHookExW", wt.HANDLE, ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
UnhookWindowsHookEx = _fn(user32, "UnhookWindowsHookEx", wt.BOOL, wt.HANDLE)
CallNextHookEx = _fn(user32, "CallNextHookEx", LRESULT, wt.HANDLE, ctypes.c_int, wt.WPARAM, wt.LPARAM)
GetAsyncKeyState = _fn(user32, "GetAsyncKeyState", wt.SHORT, ctypes.c_int)
SendInput = _fn(user32, "SendInput", wt.UINT, wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
MapVirtualKeyW = _fn(user32, "MapVirtualKeyW", wt.UINT, wt.UINT, wt.UINT)
GetForegroundWindow = _fn(user32, "GetForegroundWindow", wt.HWND)
SetForegroundWindow = _fn(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
GetClassNameW = _fn(user32, "GetClassNameW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
GetWindowThreadProcessId = _fn(user32, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
MonitorFromPoint = _fn(user32, "MonitorFromPoint", wt.HANDLE, POINT, wt.DWORD)
GetMonitorInfoW = _fn(user32, "GetMonitorInfoW", wt.BOOL, wt.HANDLE, ctypes.POINTER(MONITORINFO))
GetSystemMetrics = _fn(user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
GetSystemMetricsForDpi = _fn(user32, "GetSystemMetricsForDpi", ctypes.c_int, ctypes.c_int, wt.UINT)
SetProcessDpiAwarenessContext = _fn(user32, "SetProcessDpiAwarenessContext", wt.BOOL, wt.HANDLE)
SetWinEventHook = _fn(user32, "SetWinEventHook", wt.HANDLE, wt.DWORD, wt.DWORD, wt.HMODULE, WINEVENTPROC,
                      wt.DWORD, wt.DWORD, wt.DWORD)
UnhookWinEvent = _fn(user32, "UnhookWinEvent", wt.BOOL, wt.HANDLE)
OpenClipboard = _fn(user32, "OpenClipboard", wt.BOOL, wt.HWND)
CloseClipboard = _fn(user32, "CloseClipboard", wt.BOOL)
EmptyClipboard = _fn(user32, "EmptyClipboard", wt.BOOL)
EnumClipboardFormats = _fn(user32, "EnumClipboardFormats", wt.UINT, wt.UINT)
GetClipboardData = _fn(user32, "GetClipboardData", wt.HANDLE, wt.UINT)
SetClipboardData = _fn(user32, "SetClipboardData", wt.HANDLE, wt.UINT, wt.HANDLE)
GetClipboardSequenceNumber = _fn(user32, "GetClipboardSequenceNumber", wt.DWORD)
RegisterClipboardFormatW = _fn(user32, "RegisterClipboardFormatW", wt.UINT, wt.LPCWSTR)
GetClipboardFormatNameW = _fn(user32, "GetClipboardFormatNameW", ctypes.c_int, wt.UINT, wt.LPWSTR, ctypes.c_int)
CreatePopupMenu = _fn(user32, "CreatePopupMenu", wt.HMENU)
AppendMenuW = _fn(user32, "AppendMenuW", wt.BOOL, wt.HMENU, wt.UINT, ULONG_PTR, wt.LPCWSTR)
TrackPopupMenuEx = _fn(user32, "TrackPopupMenuEx", ctypes.c_int, wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int,
                       wt.HWND, ctypes.c_void_p)
DestroyMenu = _fn(user32, "DestroyMenu", wt.BOOL, wt.HMENU)
LoadImageW = _fn(user32, "LoadImageW", wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int,
                 ctypes.c_int, wt.UINT)
DestroyIcon = _fn(user32, "DestroyIcon", wt.BOOL, wt.HICON)
RegisterWindowMessageW = _fn(user32, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR)

# ----------------------------------------------------------------------
# kernel32
# ----------------------------------------------------------------------

GetCurrentThreadId = _fn(kernel32, "GetCurrentThreadId", wt.DWORD)
GetModuleHandleW = _fn(kernel32, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
OpenProcess = _fn(kernel32, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
QueryFullProcessImageNameW = _fn(kernel32, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD,
                                 wt.LPWSTR, ctypes.POINTER(wt.DWORD))
CloseHandle = _fn(kernel32, "CloseHandle", wt.BOOL, wt.HANDLE)
GlobalAlloc = _fn(kernel32, "GlobalAlloc", wt.HANDLE, wt.UINT, ctypes.c_size_t)
GlobalLock = _fn(kernel32, "GlobalLock", ctypes.c_void_p, wt.HANDLE)
GlobalUnlock = _fn(kernel32, "GlobalUnlock", wt.BOOL, wt.HANDLE)
GlobalSize = _fn(kernel32, "GlobalSize", ctypes.c_size_t, wt.HANDLE)
GlobalFree = _fn(kernel32, "GlobalFree", wt.HANDLE, wt.HANDLE)
CreateMutexW = _fn(kernel32, "CreateMutexW", wt.HANDLE, wt.LPVOID, wt.BOOL, wt.LPCWSTR)
CreateEventW = _fn(kernel32, "CreateEventW", wt.HANDLE, wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR)
OpenEventW = _fn(kernel32, "OpenEventW", wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR)
SetEvent = _fn(kernel32, "SetEvent", wt.BOOL, wt.HANDLE)
WaitForMultipleObjects = _fn(kernel32, "WaitForMultipleObjects", wt.DWORD, wt.DWORD, ctypes.POINTER(wt.HANDLE),
                             wt.BOOL, wt.DWORD)

# ----------------------------------------------------------------------
# gdi32
# ----------------------------------------------------------------------

CreateCompatibleDC = _fn(gdi32, "CreateCompatibleDC", wt.HDC, wt.HDC)
DeleteDC = _fn(gdi32, "DeleteDC", wt.BOOL, wt.HDC)
CreateCompatibleBitmap = _fn(gdi32, "CreateCompatibleBitmap", wt.HBITMAP, wt.HDC, ctypes.c_int, ctypes.c_int)
CreateDIBSection = _fn(gdi32, "CreateDIBSection", wt.HBITMAP, wt.HDC, ctypes.POINTER(BITMAPINFOHEADER), wt.UINT,
                       ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD)
SelectObject = _fn(gdi32, "SelectObject", wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
DeleteObject = _fn(gdi32, "DeleteObject", wt.BOOL, wt.HGDIOBJ)
GetStockObject = _fn(gdi32, "GetStockObject", wt.HGDIOBJ, ctypes.c_int)
BitBlt = _fn(gdi32, "BitBlt", wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC,
             ctypes.c_int, ctypes.c_int, wt.DWORD)
GdiFlush = _fn(gdi32, "GdiFlush", wt.BOOL)
CreateFontW = _fn(gdi32, "CreateFontW", wt.HFONT, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                  ctypes.c_int, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD,
                  wt.LPCWSTR)
SetTextColor = _fn(gdi32, "SetTextColor", COLORREF, wt.HDC, COLORREF)
SetBkMode = _fn(gdi32, "SetBkMode", ctypes.c_int, wt.HDC, ctypes.c_int)
ExtTextOutW = _fn(gdi32, "ExtTextOutW", wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, wt.UINT, ctypes.c_void_p,
                  wt.LPCWSTR, wt.UINT, ctypes.c_void_p)
GetTextExtentExPointW = _fn(gdi32, "GetTextExtentExPointW", wt.BOOL, wt.HDC, wt.LPCWSTR, ctypes.c_int,
                            ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(SIZE))
GetTextMetricsW = _fn(gdi32, "GetTextMetricsW", wt.BOOL, wt.HDC, ctypes.POINTER(TEXTMETRICW))
CreateSolidBrush = _fn(gdi32, "CreateSolidBrush", wt.HBRUSH, COLORREF)
RoundRect = _fn(gdi32, "RoundRect", wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int)
IntersectClipRect = _fn(gdi32, "IntersectClipRect", ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, ctypes.c_int)
SaveDC = _fn(gdi32, "SaveDC", ctypes.c_int, wt.HDC)
RestoreDC = _fn(gdi32, "RestoreDC", wt.BOOL, wt.HDC, ctypes.c_int)

# ----------------------------------------------------------------------
# そのほか
# ----------------------------------------------------------------------

DwmSetWindowAttribute = _fn(dwmapi, "DwmSetWindowAttribute", HRESULT, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)
DwmExtendFrameIntoClientArea = _fn(dwmapi, "DwmExtendFrameIntoClientArea", HRESULT, wt.HWND,
                                   ctypes.POINTER(MARGINS))
GetDpiForMonitor = _fn(shcore, "GetDpiForMonitor", HRESULT, wt.HANDLE, ctypes.c_int, ctypes.POINTER(wt.UINT),
                       ctypes.POINTER(wt.UINT))
Shell_NotifyIconW = _fn(shell32, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
CoInitializeEx = _fn(ole32, "CoInitializeEx", HRESULT, wt.LPVOID, wt.DWORD)
CoUninitialize = _fn(ole32, "CoUninitialize", None)
CLSIDFromProgID = _fn(ole32, "CLSIDFromProgID", HRESULT, wt.LPCWSTR, ctypes.POINTER(GUID))
CoCreateInstance = _fn(ole32, "CoCreateInstance", HRESULT, ctypes.POINTER(GUID), ctypes.c_void_p, wt.DWORD,
                       ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
SysAllocString = _fn(oleaut32, "SysAllocString", ctypes.c_void_p, wt.LPCWSTR)
SysFreeString = _fn(oleaut32, "SysFreeString", None, ctypes.c_void_p)
SysStringLen = _fn(oleaut32, "SysStringLen", wt.UINT, ctypes.c_void_p)
timeBeginPeriod = _fn(winmm, "timeBeginPeriod", wt.UINT, wt.UINT)
timeEndPeriod = _fn(winmm, "timeEndPeriod", wt.UINT, wt.UINT)


# ----------------------------------------------------------------------
# 小さな道具
# ----------------------------------------------------------------------

def rgb(color: tuple[int, int, int]) -> int:
    """(r, g, b) を GDI の COLORREF（0x00BBGGRR）に。"""
    r, g, b = color
    return r | (g << 8) | (b << 16)


def utf16_len(text: str) -> int:
    """Win32 に渡すときの長さ（UTF-16 の単位数。絵文字などは 2）。"""
    return len(text) + sum(1 for c in text if ord(c) > 0xFFFF)


def is_down(vk: int) -> bool:
    return bool(GetAsyncKeyState(vk) & 0x8000)


def class_name(hwnd) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    return buffer.value if GetClassNameW(hwnd, buffer, 256) > 0 else ""


def process_name(hwnd) -> str:
    """ウィンドウを作ったプロセスの exe 名（chrome.exe など）。管理者権限のプロセスでも取れる。"""
    pid = wt.DWORD()
    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if not QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value.rsplit("\\", 1)[-1]
    finally:
        CloseHandle(process)


class MonitorArea:
    """マウスの位置にあるディスプレイの作業領域（タスクバーを除いた範囲、物理ピクセル）と拡大率（125% → 1.25）。"""

    def __init__(self, work: RECT, scale: float):
        self.work = work
        self.scale = scale


def monitor_at(x: int, y: int) -> MonitorArea:
    monitor = MonitorFromPoint(POINT(x, y), MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if monitor and GetMonitorInfoW(monitor, ctypes.byref(info)):
        work = info.rcWork
    else:
        work = RECT(0, 0, GetSystemMetrics(0), GetSystemMetrics(1))
    scale = 1.0
    dpi_x, dpi_y = wt.UINT(), wt.UINT()
    if monitor and GetDpiForMonitor(monitor, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
        scale = dpi_x.value / 96.0 if dpi_x.value else 1.0
    return MonitorArea(work, scale)


def small_icon_size() -> int:
    """トレイの小アイコンの一辺（100% なら 16、150% なら 24）。メインディスプレイの「現在の」DPI で計算する。"""
    primary = MonitorFromPoint(POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
    dpi_x, dpi_y = wt.UINT(), wt.UINT()
    if primary and GetDpiForMonitor(primary, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
        return max(16, GetSystemMetricsForDpi(SM_CXSMICON, dpi_x.value))
    return max(16, GetSystemMetrics(SM_CXSMICON))


def set_dwm_int(hwnd, attribute: int, value: int) -> bool:
    v = ctypes.c_int(value)
    return DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(v), ctypes.sizeof(v)) == 0


def set_menu_dark_mode(dark: bool) -> None:
    """トレイのメニューをダーク / ライトにする（uxtheme の非公開の序数エクスポート。Win10 1903 以降のみ）。"""
    try:
        uxtheme = ctypes.WinDLL("uxtheme")
        set_preferred_app_mode = uxtheme[135]
        set_preferred_app_mode.restype = ctypes.c_int
        set_preferred_app_mode.argtypes = [ctypes.c_int]
        flush_menu_themes = uxtheme[136]
        flush_menu_themes.restype = None
        flush_menu_themes.argtypes = []
        set_preferred_app_mode(2 if dark else 3)    # ForceDark / ForceLight
        flush_menu_themes()
    except (OSError, AttributeError):
        pass
