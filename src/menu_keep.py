import ctypes
from ctypes import wintypes as w

from . import native as n

u, k = n.user32, n.kernel32
WH_MSGFILTER = -1
MSGF_MENU = 2
WM_KEYDOWN = 0x0100
VK_RETURN = 0x0D
MF_BYCOMMAND, MF_HILITE, MF_UNCHECKED = 0x0, 0x80, 0x0
MENU_CLASS = "#32768"
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

P = ctypes.POINTER
n._sig(u.MenuItemFromPoint, ctypes.c_int, w.HWND, w.HMENU, w.POINT)
n._sig(u.GetMenuItemID, w.UINT, w.HMENU, ctypes.c_int)
n._sig(u.GetMenuState, w.UINT, w.HMENU, w.UINT, w.UINT)
n._sig(u.CheckMenuItem, w.DWORD, w.HMENU, w.UINT, w.UINT)
n._sig(u.ClientToScreen, w.BOOL, w.HWND, P(w.POINT))
n._sig(u.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
n._sig(u.EnumThreadWindows, w.BOOL, w.DWORD, ENUMPROC, w.LPARAM)
n._sig(k.GetCurrentThreadId, w.DWORD)


def _class(hwnd):
    buf = ctypes.create_unicode_buffer(32)
    u.GetClassNameW(hwnd, buf, 32)
    return buf.value


def _menu_windows():
    found = []

    def cb(h, _):
        if _class(h) == MENU_CLASS:
            found.append(h)
        return True
    u.EnumThreadWindows(k.GetCurrentThreadId(), ENUMPROC(cb), 0)
    return found


def _point(msg):
    pt = w.POINT(ctypes.c_short(msg.lParam & 0xFFFF).value, ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value)
    u.ClientToScreen(msg.hWnd, ctypes.byref(pt))
    return pt


def track(owner, menu, x, y, flags, toggles, on_toggle):
    def flip(item_id):
        on = on_toggle(item_id)
        u.CheckMenuItem(menu, item_id, MF_BYCOMMAND | (n.MF_CHECKED if on else MF_UNCHECKED))
        for h in _menu_windows():
            u.InvalidateRect(h, None, True)

    def proc(code, wparam, lparam):
        try:
            if code == MSGF_MENU:
                msg = w.MSG.from_address(lparam)
                if msg.message in (n.WM_LBUTTONUP, n.WM_RBUTTONUP) and _class(msg.hWnd) == MENU_CLASS:
                    index = u.MenuItemFromPoint(None, menu, _point(msg))
                    item_id = u.GetMenuItemID(menu, index) if index >= 0 else 0
                    if item_id in toggles:
                        flip(item_id)
                        return 1
                elif msg.message == WM_KEYDOWN and msg.wParam == VK_RETURN:
                    for item_id in toggles:
                        if u.GetMenuState(menu, item_id, MF_BYCOMMAND) & MF_HILITE:
                            flip(item_id)
                            return 1
        except Exception:  # noqa: BLE001 - the menu works as a plain menu then
            pass
        return u.CallNextHookEx(None, code, wparam, lparam)

    hook_proc = n.HOOKPROC(proc)   # (a MessageProc has the same signature)
    hook = u.SetWindowsHookExW(WH_MSGFILTER, hook_proc, None, k.GetCurrentThreadId())
    try:
        return u.TrackPopupMenu(menu, flags | n.TPM_RETURNCMD, x, y, 0, owner, None)
    finally:
        if hook:
            u.UnhookWindowsHookEx(hook)
