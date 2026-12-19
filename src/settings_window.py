import ctypes
import os
from ctypes import wintypes as w

from . import __version__, console, datafolder, settings, shortcut, startup
from . import native as n

REPO_URL = "https://github.com/beepboopassisted/AmbiMouse"
CLASS = "AmbiMouse.Settings"
TITLE = "AmbiMouse Settings"
CAPTION = "AmbiMouse"
ID_LINK, ID_STARTUP, ID_ADVANCED, ID_START_MENU = 101, 102, 103, 104
ID_FOLDER_LABEL, ID_FOLDER, ID_BROWSE, ID_DEFAULT, ID_APPLY, ID_FAST = 108, 109, 110, 111, 112, 113
ID_FAST_HELP = 116       # the ? after Machine-code Input: what it does (FAST_HELP)
ID_CONSOLE = 118         # Show Console (the Advanced box's last row; setting ShowConsole): console.py
IN_BOX = (ID_FOLDER_LABEL, ID_FOLDER, ID_BROWSE, ID_DEFAULT, ID_APPLY, ID_FAST, ID_FAST_HELP, ID_CONSOLE)
IDOK, IDCANCEL, IDYES, IDNO = 1, 2, 6, 7
ID_UPDATE = 114          # Check For Updates (bottom row, left; Close on its right): update_window
UPDATE_W = 128
ID_SCROLL = 115          # Invert Scrolling... (first row, right-aligned): scroll_window
ID_RULE_ADVANCED = 117   # the line above Show Advanced (as DisplayDesktop's), in the middle of OPTIONS_GAP
ID_KEYS = 119            # Remap Buttons... (second row, right-aligned, under Invert Scrolling): keys_window
ID_CLICKS = 120          # Invert Mouse Clicks (third row; setting InvertClicks): the tray app's set_clicks
SS_ETCHEDHORZ = 0x10
SCROLL_W = 128
WS_CHILD, WS_VISIBLE, WS_TABSTOP, WS_DISABLED = 0x40000000, 0x10000000, 0x00010000, 0x08000000
WS_CAPTION, WS_SYSMENU, WS_EX_DLGMODALFRAME, WS_EX_CLIENTEDGE = 0x00C00000, 0x00080000, 0x1, 0x200
BS_DEFPUSHBUTTON, BS_AUTOCHECKBOX = 0x1, 0x3
ES_AUTOHSCROLL, EN_CHANGE = 0x80, 0x300
BM_GETCHECK, BM_SETCHECK = 0xF0, 0xF1
WM_SETFONT, WM_SETICON, WM_NOTIFY, WM_ERASEBKGND = 0x30, 0x80, 0x4E, 0x14
WM_CTLCOLORBTN, WM_CTLCOLORSTATIC = 0x135, 0x138
NM_CLICK, NM_RETURN = 0xFFFFFFFE, 0xFFFFFFFC
LM_GETIDEALSIZE = 0x0701
SS_CENTER = 0x1
ICC_LINK_CLASS = 0x8000
COLOR_BTNFACE = 15
SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x4, 0x10
SW_HIDE, SW_SHOWNA, SW_SHOW = 0, 8, 5
WM_NCDESTROY = 0x82
WM_ACTIVATE = 0x0006
MONITOR_DEFAULTTONEAREST = 2
MB_OK, MB_YESNO, MB_YESNOCANCEL = 0x0, 0x4, 0x3
MB_ICONWARNING, MB_ICONQUESTION, MB_DEFBUTTON2, MB_DEFBUTTON3 = 0x30, 0x20, 0x100, 0x200
MB_USERICON = 0x80
IDI_INFORMATION = 32516
WH_CBT, HCBT_ACTIVATE = 5, 5
DWMWA_TRANSITIONS_FORCEDISABLED = 3
BCM_GETIDEALSIZE = 0x1601
BIF_RETURNONLYFSDIRS, BIF_NEWDIALOGSTYLE = 0x1, 0x40
COINIT_APARTMENTTHREADED, RPC_E_CHANGED_MODE = 0x2, -2147417850

# layout units: 96-DPI pixels
WIDTH = 340
OPTION_ROWS = 3          # checkboxes above Show Advanced: Start With Windows, Add To Start Menu, Invert Mouse Clicks
RULE_EXTRA = 6           # the gap widened for the line above Show Advanced (DisplayDesktop's RULE_EXTRA)
OPTIONS_GAP = 8 + RULE_EXTRA  # from the last option row to Show Advanced (the line in its middle)
BOX_GAP = 32             # from the top of the Show Advanced row to the box
FAST_H = 24              # the Machine-code Input checkbox (one row)
CONSOLE_H = 24           # the Show Console checkbox (one row, 28 below Machine-code Input's)
GROUP_HEIGHT = 14 + 54 + 28 + 10 + FAST_H + 4 + CONSOLE_H + 14   # margin, folder (label, box), Default/Apply,
# Machine-code Input, Show Console, margin
BROWSE_W = 36
BOX_BORDER_PX = 1
BOX_BORDER = 0x1818A0    # COLORREF of rgb(160, 24, 24): a deep red
ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
FOLDER_GLYPH = "\ue838"  # FolderOpen
HELP_GLYPH = "\ue9ce"    # Unknown (a ? in a circle)
HELP_W = 24
FAST_TITLE = "Machine-code Input"
FAST_HELP = ("Handles mouse moves and normal scrolling entirely in a few hundred bytes of x64 machine code, "
             "without Python. Clicks and reversed scrolling still use Python.\n\n"
             "Uses about 40% less CPU while a mouse is swapped; no difference otherwise.\n\n"
             "Experimental: falls back to Python if the machine code can't be set up or Windows isn't 64-bit. "
             "Turning it off removes the code.")

STARTUP_FAIL = "Start With Windows could not be changed.\n\n{0}"
MSG = {
    "moveConfirm": "Move saved settings?\n\nYour settings move to:\n{0}",
    "defaultConfirm": "Use the default folder?\n\nYour settings move back to:\n{0}",
    "useFolderData": "Use the settings in that folder?\n\n{0}\n\nYour settings are taken from there.",
    "bothHaveData": "Both folders have settings. Keep the ones in this folder?\n\n{0}\n\n"
                    "Yes: keep that folder's settings.\nNo: keep your current settings (they replace those).\n"
                    "Cancel: change nothing.",
    "moveFail": "The settings could not be moved.\n\n{0}",
    "badFolder": "Some files in this folder can't be read, so it isn't used. Choose another folder.\n\n{0}\n\n{1}",
}


class _MSGBOXPARAMSW(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("hwndOwner", w.HWND), ("hInstance", w.HINSTANCE), ("lpszText", w.LPCWSTR),
                ("lpszCaption", w.LPCWSTR), ("dwStyle", w.DWORD), ("lpszIcon", ctypes.c_void_p),
                ("dwContextHelpId", ctypes.c_size_t), ("lpfnMsgBoxCallback", ctypes.c_void_p),
                ("dwLanguageId", w.DWORD)]


class _NMHDR(ctypes.Structure):
    _fields_ = [("hwndFrom", w.HWND), ("idFrom", ctypes.c_size_t), ("code", w.UINT)]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", w.LONG), ("cy", w.LONG)]


class _ICC(ctypes.Structure):
    _fields_ = [("dwSize", w.DWORD), ("dwICC", w.DWORD)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]


class _ACTCTXW(ctypes.Structure):
    _fields_ = [("cbSize", w.ULONG), ("dwFlags", w.DWORD), ("lpSource", w.LPCWSTR),
                ("wProcessorArchitecture", w.USHORT), ("wLangId", w.USHORT),
                ("lpAssemblyDirectory", w.LPCWSTR), ("lpResourceName", ctypes.c_void_p),
                ("lpApplicationName", w.LPCWSTR), ("hModule", w.HMODULE)]


class _BROWSEINFOW(ctypes.Structure):
    _fields_ = [("hwndOwner", w.HWND), ("pidlRoot", ctypes.c_void_p), ("pszDisplayName", w.LPWSTR),
                ("lpszTitle", w.LPCWSTR), ("ulFlags", w.UINT), ("lpfn", ctypes.c_void_p),
                ("lParam", w.LPARAM), ("iImage", ctypes.c_int)]


u, k, g = n.user32, n.kernel32, n.gdi32
comctl32 = ctypes.WinDLL("comctl32")
ole32 = shortcut.ole32
P = ctypes.POINTER
n._sig(u.MessageBoxIndirectW, ctypes.c_int, P(_MSGBOXPARAMSW))
n._sig(u.SetWindowPos, w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT)
n._sig(u.ShowWindow, w.BOOL, w.HWND, ctypes.c_int)
n._sig(u.SetFocus, w.HWND, w.HWND)
n._sig(u.GetFocus, w.HWND)
n._sig(u.IsWindowEnabled, w.BOOL, w.HWND)
n._sig(u.EnableWindow, w.BOOL, w.HWND, w.BOOL)
n._sig(u.SetWindowTextW, w.BOOL, w.HWND, w.LPCWSTR)
n._sig(u.GetWindowTextW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
n._sig(u.GetWindowRect, w.BOOL, w.HWND, P(w.RECT))
n._sig(u.GetClientRect, w.BOOL, w.HWND, P(w.RECT))
n._sig(u.FillRect, ctypes.c_int, w.HDC, P(w.RECT), w.HBRUSH)
n._sig(u.GetDpiForWindow, w.UINT, w.HWND)
n._sig(u.MonitorFromPoint, w.HANDLE, w.POINT, w.DWORD)
n._sig(u.GetMonitorInfoW, w.BOOL, w.HANDLE, P(_MONITORINFO))
n._sig(u.AdjustWindowRectExForDpi, w.BOOL, P(w.RECT), w.DWORD, w.BOOL, w.DWORD, w.UINT)
n._sig(u.GetSysColor, w.DWORD, ctypes.c_int)
n._sig(u.GetSysColorBrush, w.HBRUSH, ctypes.c_int)
n._sig(u.IsDialogMessageW, w.BOOL, w.HWND, P(w.MSG))
n._sig(u.GetDC, w.HDC, w.HWND)
n._sig(u.ReleaseDC, ctypes.c_int, w.HWND, w.HDC)
n._sig(u.DrawTextW, ctypes.c_int, w.HDC, w.LPCWSTR, ctypes.c_int, P(w.RECT), w.UINT)
n._sig(g.CreateFontW, w.HFONT, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.DWORD,
       w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.LPCWSTR)
n._sig(g.CreateSolidBrush, w.HBRUSH, w.DWORD)
n._sig(g.SetBkColor, w.DWORD, w.HDC, w.DWORD)
n._sig(g.CreateCompatibleDC, w.HDC, w.HDC)
n._sig(g.DeleteDC, w.BOOL, w.HDC)
n._sig(g.SelectObject, w.HGDIOBJ, w.HDC, w.HGDIOBJ)
n._sig(g.GetTextFaceW, ctypes.c_int, w.HDC, ctypes.c_int, w.LPWSTR)
n._sig(k.CreateActCtxW, w.HANDLE, P(_ACTCTXW))
n._sig(k.ActivateActCtx, w.BOOL, w.HANDLE, P(ctypes.c_size_t))
n._sig(k.DeactivateActCtx, w.BOOL, w.DWORD, ctypes.c_size_t)
n._sig(comctl32.InitCommonControlsEx, w.BOOL, P(_ICC))
n._sig(n.shell32.ShellExecuteW, w.HINSTANCE, w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int)
n._sig(n.shell32.SHBrowseForFolderW, ctypes.c_void_p, P(_BROWSEINFOW))
n._sig(n.shell32.SHGetPathFromIDListW, w.BOOL, ctypes.c_void_p, w.LPWSTR)
n._sig(ole32.CoTaskMemFree, None, ctypes.c_void_p)

_actctx = None
_icon_face = None
_update = None   # update_window, once Check For Updates was clicked
_scroll = None   # scroll_window, once Invert Scrolling was clicked
_keys = None     # keys_window, once Remap Buttons was clicked


def _visual_styles():
    global _actctx
    if _actctx is None:
        sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        ctx = _ACTCTXW(ctypes.sizeof(_ACTCTXW), 0x8, os.path.join(sys32, "shell32.dll"), 0, 0, None,
                       ctypes.c_void_p(124), None, None)
        h = k.CreateActCtxW(ctypes.byref(ctx))
        _actctx = 0 if h in (None, 0, -1, ctypes.c_void_p(-1).value) else h
    return _actctx


def icon_face():
    global _icon_face
    if _icon_face is None:
        _icon_face = ""
        dc = g.CreateCompatibleDC(None)
        try:
            for face in ICON_FONTS:
                f = g.CreateFontW(-16, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, face)
                old = g.SelectObject(dc, f)
                buf = ctypes.create_unicode_buffer(64)
                g.GetTextFaceW(dc, 64, buf)
                g.SelectObject(dc, old)
                g.DeleteObject(f)
                if buf.value.lower() == face.lower():
                    _icon_face = face
                    break
        finally:
            g.DeleteDC(dc)
    return _icon_face


def _font(dpi, bold=False, face="Segoe UI", pt=9.0):
    return g.CreateFontW(-round(pt * dpi / 72), 0, 0, 0, 700 if bold else 400, 0, 0, 0, 1, 0, 0, 5, 0, face)


def message_box(owner, text, flags):
    return u.MessageBoxW(owner, text, CAPTION, flags)


_dwm = None


def _no_transitions(hwnd):
    global _dwm
    if _dwm is None:
        _dwm = ctypes.WinDLL("dwmapi")
        n._sig(_dwm.DwmSetWindowAttribute, ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)
    on = w.BOOL(1)
    return _dwm.DwmSetWindowAttribute(hwnd, DWMWA_TRANSITIONS_FORCEDISABLED, ctypes.byref(on), ctypes.sizeof(on))


def info_box(owner, text, title):
    # the information icon WITHOUT its sound: Windows plays one for MB_ICONINFORMATION, none for MB_USERICON
    # (the same system icon; measured on the speakers). Shown at once: Windows' fade-and-zoom opening of a box
    # bigger than Settings read as a flicker, so a CBT hook of this thread turns it off as the box is activated
    # (before it shows)
    done = []

    def cbt(code, wp, lp):
        if code == HCBT_ACTIVATE and not done:
            done.append(wp)
            try:
                _no_transitions(wp)
            except Exception:   # (never fatal: the box opens with the animation)
                pass
        return u.CallNextHookEx(None, code, wp, lp)
    proc = n.HOOKPROC(cbt)
    hook = u.SetWindowsHookExW(WH_CBT, proc, None, n.kernel32.GetCurrentThreadId())
    try:
        p = _MSGBOXPARAMSW(ctypes.sizeof(_MSGBOXPARAMSW), owner, None, text, title, MB_OK | MB_USERICON,
                           IDI_INFORMATION, 0, None, 0)
        return u.MessageBoxIndirectW(ctypes.byref(p))
    finally:
        if hook:
            u.UnhookWindowsHookEx(hook)


def pick_folder(owner, title):
    hr = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    owned = hr >= 0
    if hr < 0 and hr != RPC_E_CHANGED_MODE:
        return None
    try:
        name = ctypes.create_unicode_buffer(260)
        info = _BROWSEINFOW(owner, None, ctypes.cast(name, w.LPWSTR), title,
                            BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE, None, 0, 0)
        pidl = n.shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return None
        try:
            path = ctypes.create_unicode_buffer(32768)
            return path.value if n.shell32.SHGetPathFromIDListW(pidl, path) and path.value else None
        finally:
            ole32.CoTaskMemFree(pidl)
    finally:
        if owned:
            ole32.CoUninitialize()


def choose_data(target, owner=None):
    old = datafolder.current()
    shown = datafolder.shown(datafolder.expand(target))
    theirs = not datafolder.same_on_disk(target, old) and datafolder.has_data(target)
    returning = bool(datafolder.unreachable) and datafolder.same_on_disk(target, datafolder.unreachable)
    if theirs and (returning or not datafolder.has_data(old)):
        answer = message_box(owner, MSG["useFolderData"].format(shown), MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2)
        return True if answer == IDYES else None
    if theirs:
        answer = message_box(owner, MSG["bothHaveData"].format(shown),
                             MB_YESNOCANCEL | MB_ICONQUESTION | MB_DEFBUTTON3)
        return {IDYES: True, IDNO: False}.get(answer)
    key = "defaultConfirm" if datafolder.same(target, datafolder.default_folder()) else "moveConfirm"
    answer = message_box(owner, MSG[key].format(shown), MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2)
    return False if answer == IDYES else None


def move_folder(target, on_folder=None, owner=None):
    reason = datafolder.problem(target)
    if reason:
        message_box(owner, MSG["moveFail"].format(reason), MB_OK | MB_ICONWARNING)
        return False
    bad = datafolder.unreadable_in(target)
    if bad:
        rows = "\n".join(f"{name}: {why}" for name, why in bad)
        message_box(owner, MSG["badFolder"].format(datafolder.expand(target), rows), MB_OK | MB_ICONWARNING)
        return False
    keep_new = choose_data(target, owner)
    if keep_new is None:
        return False
    switch = (lambda _new: on_folder(keep_new)) if on_folder else None
    try:
        datafolder.move_to(target, switch, keep_new=keep_new)
    except OSError as exc:
        message_box(owner, MSG["moveFail"].format(exc.strerror or str(exc)), MB_OK | MB_ICONWARNING)
        return False
    return True


def start_menu_style(on):   # greyed while off with no windowless Python to start (on: clickable to turn off)
    if on:
        return 0
    try:
        shortcut.target()
        return 0
    except OSError:
        return WS_DISABLED


class SettingsWindow:
    current = None
    _wndproc = None

    @classmethod
    def show(cls, icon=0, on_folder=None, on_fast=None, scroll=None):
        # scroll: the tray app (scroll_mice / set_scroll) for Invert Scrolling, (get_keys / set_keys) for Remap Buttons
        if cls.current is not None and cls.current.hwnd:
            u.ShowWindow(cls.current.hwnd, SW_SHOW)
            u.SetForegroundWindow(cls.current.hwnd)
            return cls.current
        cls.current = cls(icon, on_folder, on_fast, scroll)
        return cls.current

    @classmethod
    def close_open(cls):
        if cls.current is not None and cls.current.hwnd:
            u.DestroyWindow(cls.current.hwnd)

    @classmethod
    def dialog_message(cls, msg):
        for mod, cls_name in ((_update, "UpdateWindow"), (_scroll, "ScrollWindow"), (_keys, "KeysWindow")):   # (owned by Settings)
            sub = mod and getattr(mod, cls_name).current
            if sub is not None and sub.hwnd and u.IsDialogMessageW(sub.hwnd, ctypes.byref(msg)):
                return True
        cur = cls.current
        return bool(cur is not None and cur.hwnd and u.IsDialogMessageW(cur.hwnd, ctypes.byref(msg)))

    def check_for_updates(self, fetch=None, can_update=None):   # the update dialog (its modules load now)
        global _update
        from . import update_window
        _update = update_window
        try:
            return update_window.UpdateWindow.show(self.icon, self.hwnd, fetch, can_update)
        except OSError:
            return None

    def invert_scrolling(self):   # the Invert Scrolling dialog (its module loads now)
        global _scroll
        from . import scroll_window
        _scroll = scroll_window
        try:
            return scroll_window.ScrollWindow.show(self.icon, self.hwnd, self.scroll)
        except OSError:
            return None

    def remap_buttons(self):   # the Remap Buttons dialog (its module loads now)
        global _keys
        from . import keys_window
        _keys = keys_window
        try:
            return keys_window.KeysWindow.show(self.icon, self.hwnd, self.scroll)
        except OSError:
            return None

    def __init__(self, icon=0, on_folder=None, on_fast=None, scroll=None):
        self.hwnd = None
        self.controls = {}
        self.fonts = []
        self.brush = 0
        self.box = None          # the Advanced box (client pixels) while shown
        self.box_at = None
        self.on_folder = on_folder
        self.on_fast = on_fast
        self.scroll = scroll
        self.icon = icon   # (also the update dialog's)
        SettingsWindow.current = self   # (its messages are routed from creation on)
        hinst = k.GetModuleHandleW(None)
        if SettingsWindow._wndproc is None:
            SettingsWindow._wndproc = n.WNDPROC(SettingsWindow._dispatch)
            wc = n.WNDCLASSW(lpfnWndProc=SettingsWindow._wndproc, hInstance=hinst, lpszClassName=CLASS,
                             hbrBackground=COLOR_BTNFACE + 1)
            u.RegisterClassW(ctypes.byref(wc))
        self.style, self.ex = WS_CAPTION | WS_SYSMENU, WS_EX_DLGMODALFRAME
        self.hwnd = u.CreateWindowExW(self.ex, CLASS, TITLE, self.style, 0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        if icon:
            u.SendMessageW(self.hwnd, WM_SETICON, 0, icon)
            u.SendMessageW(self.hwnd, WM_SETICON, 1, icon)
        dpi = self.dpi = u.GetDpiForWindow(self.hwnd) or 96
        s = self.s

        # client size (with or without the Advanced box), centered in the work area under the mouse
        advanced = bool(settings.get("ShowAdvanced"))
        cw, ch = s(WIDTH), self._client_height(advanced)
        ow, oh = self._outer(cw, ch)
        pt = w.POINT()
        u.GetCursorPos(ctypes.byref(pt))
        mi = _MONITORINFO(ctypes.sizeof(_MONITORINFO))
        u.GetMonitorInfoW(u.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
        wa = self.work = mi.rcWork
        u.SetWindowPos(self.hwnd, None, (wa.left + wa.right - ow) // 2, (wa.top + wa.bottom - oh) // 2, ow, oh,
                       SWP_NOZORDER | SWP_NOACTIVATE)

        font, bold = _font(dpi), _font(dpi, bold=True)
        face = icon_face()
        glyphs = _font(dpi, face=face, pt=10.5) if face else 0
        self.fonts = [f for f in (font, bold, glyphs) if f]
        manage = 0 if startup.can_manage() else WS_DISABLED
        cookie = ctypes.c_size_t()
        ctx = _visual_styles()
        active = bool(ctx) and k.ActivateActCtx(ctx, ctypes.byref(cookie))
        try:
            comctl32.InitCommonControlsEx(ctypes.byref(_ICC(ctypes.sizeof(_ICC), ICC_LINK_CLASS)))
            version = f"AmbiMouse {__version__}"
            try:
                self._add("SysLink", f'<a href="{REPO_URL}">{version}</a>', WS_TABSTOP, ID_LINK,
                          s(16), s(16), cw - s(32), s(20), bold)
                # centered: SysLink has no centering style, so it is sized to its text and moved
                size = _SIZE()
                u.SendMessageW(self.controls[ID_LINK], LM_GETIDEALSIZE, cw - s(32), ctypes.addressof(size))
                lw = min(cw - s(32), size.cx) if size.cx > 0 else cw - s(32)
                u.SetWindowPos(self.controls[ID_LINK], None, (cw - lw) // 2, s(16), lw, s(20),
                               SWP_NOZORDER | SWP_NOACTIVATE)
            except OSError:
                self._add("STATIC", version, SS_CENTER, ID_LINK, s(16), s(16), cw - s(32), s(20), bold)
            self._add("BUTTON", "Start With Windows", WS_TABSTOP | BS_AUTOCHECKBOX | manage, ID_STARTUP,
                      s(16), s(42), cw - s(32 + SCROLL_W + 8), s(24), font)
            self._check(ID_STARTUP, startup.enabled())
            # Invert Scrolling: on the first row, right-aligned (centered on the checkbox)
            self._add("BUTTON", "Invert Scrolling...", WS_TABSTOP, ID_SCROLL,
                      cw - s(16 + SCROLL_W), s(42 - 2), s(SCROLL_W), s(28), font)
            menu_on = bool(settings.get("StartMenu"))
            self._add("BUTTON", "Add To Start Menu", WS_TABSTOP | BS_AUTOCHECKBOX | manage | start_menu_style(menu_on),
                      ID_START_MENU, s(16), s(42 + 28), cw - s(32 + SCROLL_W + 8), s(24), font)
            self._check(ID_START_MENU, menu_on)
            # Remap Buttons: on the second row, right-aligned (under Invert Scrolling)
            self._add("BUTTON", "Remap Buttons...", WS_TABSTOP, ID_KEYS,
                      cw - s(16 + SCROLL_W), s(42 + 28 - 2), s(SCROLL_W), s(28), font)
            # Invert Mouse Clicks (user's: so a checked mouse can get its swipes remapped without its clicks
            # swapped): the third row, the whole width
            self._add("BUTTON", "Invert Mouse Clicks", WS_TABSTOP | BS_AUTOCHECKBOX, ID_CLICKS,
                      s(16), s(42 + 56), cw - s(32), s(24), font)
            self._check(ID_CLICKS, settings.get("InvertClicks"))
            gy = 42 + 28 * OPTION_ROWS + OPTIONS_GAP
            # a line in the middle of the gap between the last option (24 high in its 28) and Show Advanced
            above = s(42 + 28 * (OPTION_ROWS - 1) + 24)   # (the bottom of the last option row's checkbox)
            self._add("STATIC", "", SS_ETCHEDHORZ, ID_RULE_ADVANCED, s(16), above + (s(gy) - above - 2) // 2,
                      cw - s(32), 2, font)
            self._add("BUTTON", "Show Advanced", WS_TABSTOP | BS_AUTOCHECKBOX, ID_ADVANCED,
                      s(16), s(gy), cw - s(32), s(24), font)
            self._check(ID_ADVANCED, advanced)
            # the Advanced box (painted in WM_ERASEBKGND): Settings Folder, Browse, Default, Apply
            by = gy + BOX_GAP
            self.box_at = (s(12), s(by), cw - s(12), s(by + GROUP_HEIGHT))
            left, right = s(24), cw - s(24)
            fy = by + 14
            self._add("STATIC", "Settings Folder", 0, ID_FOLDER_LABEL, left, s(fy), right - left, s(18), font)
            self._add("EDIT", datafolder.shown(datafolder.current()), WS_TABSTOP | ES_AUTOHSCROLL | manage,
                      ID_FOLDER, left, s(fy + 20), right - left - s(BROWSE_W + 8), s(24), font, ex=WS_EX_CLIENTEDGE)
            self._add("BUTTON", FOLDER_GLYPH if face else "...", WS_TABSTOP | manage, ID_BROWSE,
                      right - s(BROWSE_W), s(fy + 18), s(BROWSE_W), s(28), glyphs or font)
            self._add("BUTTON", "Default", WS_TABSTOP, ID_DEFAULT,
                      right - s(88 + 8 + 88), s(fy + 54), s(88), s(28), font)
            self._add("BUTTON", "Apply", WS_TABSTOP, ID_APPLY, right - s(88), s(fy + 54), s(88), s(28), font)
            self.update_folder_buttons()
            fast_y = fy + 54 + 28 + 10
            self._add("BUTTON", "Machine-code Input (Faster && Experimental)", WS_TABSTOP | BS_AUTOCHECKBOX,
                      ID_FAST, left, s(fast_y), right - left - s(HELP_W + 4), s(FAST_H), font)
            self._check(ID_FAST, settings.get("FastInput"))
            # the ? right after the checkbox's text (the checkbox narrowed to its text)
            size = _SIZE()
            u.SendMessageW(self.controls[ID_FAST], BCM_GETIDEALSIZE, 0, ctypes.addressof(size))
            fw = min(size.cx, right - left - s(HELP_W + 4)) if size.cx > 0 else right - left - s(HELP_W + 4)
            u.SetWindowPos(self.controls[ID_FAST], None, left, s(fast_y), fw, s(FAST_H), SWP_NOZORDER | SWP_NOACTIVATE)
            self._add("BUTTON", HELP_GLYPH if face else "?", WS_TABSTOP, ID_FAST_HELP,
                      left + fw + s(4), s(fast_y), s(HELP_W), s(HELP_W), glyphs or font)
            # Show Console (the last row): a log of what AmbiMouse does, in a console window of its own
            self._add("BUTTON", "Show Console", WS_TABSTOP | BS_AUTOCHECKBOX, ID_CONSOLE,
                      left, s(fast_y + FAST_H + 4), right - left, s(CONSOLE_H), font)
            self._check(ID_CONSOLE, console.is_open())
            # Check For Updates (left) and Close (right) on the bottom row
            self._add("BUTTON", "Check For Updates", WS_TABSTOP, ID_UPDATE,
                      s(16), ch - s(14 + 28), s(UPDATE_W), s(28), font)
            self._add("BUTTON", "Close", WS_TABSTOP | BS_DEFPUSHBUTTON, IDOK,
                      cw - s(16 + 88), ch - s(14 + 28), s(88), s(28), font)
        finally:
            if active:
                k.DeactivateActCtx(0, cookie.value)
        self._show_advanced(advanced, resize=False)
        u.ShowWindow(self.hwnd, SW_SHOW)
        u.SetForegroundWindow(self.hwnd)
        u.SetFocus(self.controls[IDOK])

    def s(self, v):
        return round(v * self.dpi / 96)

    def _add(self, cls, text, style, cid, x, y, cw, ch, font, ex=0):
        h = u.CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, cw, ch, self.hwnd, cid,
                              k.GetModuleHandleW(None), None)
        if not h:
            raise ctypes.WinError(ctypes.get_last_error())
        u.SendMessageW(h, WM_SETFONT, font, 1)
        self.controls[cid] = h

    def _check(self, cid, on):
        u.SendMessageW(self.controls[cid], BM_SETCHECK, 1 if on else 0, 0)

    def checked(self, cid):
        return u.SendMessageW(self.controls[cid], BM_GETCHECK, 0, 0) == 1

    # ---- Show Advanced ----
    def _client_height(self, advanced):
        top = 42 + 28 * OPTION_ROWS + OPTIONS_GAP
        return self.s(top + (BOX_GAP + GROUP_HEIGHT if advanced else 24) + 14 + 28 + 14)

    def _outer(self, cw, ch):
        r = w.RECT(0, 0, cw, ch)
        u.AdjustWindowRectExForDpi(ctypes.byref(r), self.style, False, self.ex, self.dpi)
        return r.right - r.left, r.bottom - r.top

    def _show_advanced(self, on, resize=True):
        self.box = self.box_at if on else None
        for cid in IN_BOX:
            if cid in self.controls:
                u.ShowWindow(self.controls[cid], SW_SHOWNA if on else SW_HIDE)
        if not resize:
            return
        rc = w.RECT()
        u.GetClientRect(self.hwnd, ctypes.byref(rc))
        cw, ch = rc.right, self._client_height(on)
        ow, oh = self._outer(cw, ch)
        wr = w.RECT()
        u.GetWindowRect(self.hwnd, ctypes.byref(wr))
        y = max(self.work.top, min(wr.top, self.work.bottom - oh))
        u.SetWindowPos(self.hwnd, None, wr.left, y, ow, oh, SWP_NOZORDER | SWP_NOACTIVATE)
        u.SetWindowPos(self.controls[IDOK], None, cw - self.s(16 + 88), ch - self.s(14 + 28), 0, 0,
                       SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOSIZE)
        if ID_UPDATE in self.controls:
            u.SetWindowPos(self.controls[ID_UPDATE], None, self.s(16), ch - self.s(14 + 28), 0, 0,
                           SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOSIZE)
        u.InvalidateRect(self.hwnd, None, True)

    # ---- Settings Folder ----
    def folder_text(self):
        buf = ctypes.create_unicode_buffer(32768)
        u.GetWindowTextW(self.controls[ID_FOLDER], buf, 32768)
        return buf.value.strip()

    def update_folder_buttons(self):
        if not all(c in self.controls for c in (ID_FOLDER, ID_DEFAULT, ID_APPLY)):
            return  # (still being created: the edit box sends EN_CHANGE as it is made)
        manage = startup.can_manage()
        typed = self.folder_text()
        u.EnableWindow(self.controls[ID_APPLY],
                       manage and bool(typed) and not datafolder.same(typed, datafolder.current()))
        u.EnableWindow(self.controls[ID_DEFAULT], manage and not datafolder.default_in_use())

    def _browse(self):
        picked = pick_folder(self.hwnd, "Settings Folder")
        if picked:
            u.SetWindowTextW(self.controls[ID_FOLDER], datafolder.shown(picked))  # (EN_CHANGE updates buttons)

    def _move_folder(self, target):
        if not move_folder(target, self.on_folder, self.hwnd):
            return
        if self.hwnd:
            u.SetWindowTextW(self.controls[ID_FOLDER], datafolder.shown(datafolder.current()))
            self.update_folder_buttons()
            self.refresh_options()

    def refresh_options(self):
        self._check(ID_STARTUP, startup.enabled())
        self._check(ID_START_MENU, settings.get("StartMenu"))
        self._check(ID_CLICKS, settings.get("InvertClicks"))
        self._check(ID_FAST, settings.get("FastInput"))
        self._check(ID_CONSOLE, console.is_open())
        for sub in (_scroll and _scroll.ScrollWindow.current, _keys and _keys.KeysWindow.current):
            if sub is not None and sub.hwnd:
                sub.refresh()
        advanced = bool(settings.get("ShowAdvanced"))
        if advanced != self.checked(ID_ADVANCED):
            self._check(ID_ADVANCED, advanced)
            self._show_advanced(advanced)

    # ---- messages ----
    @staticmethod
    def _dispatch(hwnd, msg, wp, lp):
        self = SettingsWindow.current
        if self is not None and self.hwnd == hwnd:
            try:
                r = self._on_message(msg, wp, lp)
            except Exception:
                r = None
            if r is not None:
                return r
        return u.DefWindowProcW(hwnd, msg, wp, lp)

    def _on_message(self, msg, wp, lp):
        if msg == WM_NOTIFY:
            hdr = _NMHDR.from_address(lp)
            if hdr.idFrom == ID_LINK and hdr.code in (NM_CLICK, NM_RETURN):
                n.shell32.ShellExecuteW(None, "open", REPO_URL, None, None, 1)
                return 0
            return None
        if msg == n.WM_COMMAND:
            cid, code = wp & 0xFFFF, (wp >> 16) & 0xFFFF
            if cid == IDOK and u.GetFocus() == self.controls.get(ID_FOLDER):
                # Enter in the folder box: Apply (when there is something to apply), never close
                if u.IsWindowEnabled(self.controls[ID_APPLY]):
                    self._move_folder(self.folder_text())
            elif cid in (IDOK, IDCANCEL):
                u.DestroyWindow(self.hwnd)
            elif cid == ID_UPDATE and code == 0:
                self.check_for_updates()
            elif cid == ID_SCROLL and code == 0:
                self.invert_scrolling()
            elif cid == ID_KEYS and code == 0:
                self.remap_buttons()
            elif cid == ID_FOLDER:
                if code == EN_CHANGE:
                    self.update_folder_buttons()
            elif cid == ID_BROWSE:
                self._browse()
            elif cid == ID_APPLY:
                self._move_folder(self.folder_text())
            elif cid == ID_DEFAULT:
                self._move_folder(datafolder.default_folder())
            elif cid == ID_STARTUP and code == 0:   # BN_CLICKED
                try:
                    now = startup.set_enabled(self.checked(ID_STARTUP))
                except OSError as exc:
                    now = startup.enabled()
                    message_box(self.hwnd, STARTUP_FAIL.format(exc.strerror or exc), MB_OK | MB_ICONWARNING)
                self._check(ID_STARTUP, now)
                console.log(f"Start With Windows: {'on' if now else 'off'}.")
            elif cid == ID_START_MENU and code == 0:
                now = shortcut.set_enabled(self.checked(ID_START_MENU))
                self._check(ID_START_MENU, now)
                console.log(f"Add To Start Menu: {'on' if now else 'off'}.")
            elif cid == ID_CLICKS and code == 0:
                on = self.checked(ID_CLICKS)
                setter = getattr(self.scroll, "set_clicks", None)   # (the tray app: applied and stored)
                if setter is not None:
                    on = bool(setter(on))
                else:
                    settings.set("InvertClicks", on)
                self._check(ID_CLICKS, on)
            elif cid == ID_CONSOLE and code == 0:
                on = self.checked(ID_CONSOLE)
                now = console.set_enabled(on)
                self._check(ID_CONSOLE, now)
                if on and not now:
                    message_box(self.hwnd, console.FAIL_TEXT, MB_OK | MB_ICONWARNING)
            elif cid == ID_ADVANCED and code == 0:
                on = self.checked(ID_ADVANCED)
                settings.set("ShowAdvanced", on)
                self._show_advanced(on)
            elif cid == ID_FAST_HELP and code == 0:
                info_box(self.hwnd, FAST_HELP, FAST_TITLE)
            elif cid == ID_FAST and code == 0:
                on = self.checked(ID_FAST)
                if self.on_fast:   # (stored and shown: what took effect)
                    on = bool(self.on_fast(on))
                settings.set("FastInput", on)
                self._check(ID_FAST, on)
            return 0
        if msg == WM_ERASEBKGND:
            rc = w.RECT()
            u.GetClientRect(self.hwnd, ctypes.byref(rc))
            u.FillRect(wp, ctypes.byref(rc), u.GetSysColorBrush(COLOR_BTNFACE))
            if self.box is not None:
                l, t, r, b = self.box
                kpx = max(1, round(BOX_BORDER_PX * self.dpi / 96))
                u.FillRect(wp, ctypes.byref(w.RECT(l, t, r, b)), self._border_brush())
                u.FillRect(wp, ctypes.byref(w.RECT(l + kpx, t + kpx, r - kpx, b - kpx)),
                           u.GetSysColorBrush(COLOR_BTNFACE))
            return 1
        if msg in (WM_CTLCOLORBTN, WM_CTLCOLORSTATIC):
            g.SetBkColor(wp, u.GetSysColor(COLOR_BTNFACE))
            return u.GetSysColorBrush(COLOR_BTNFACE)
        if msg == WM_ACTIVATE and wp & 0xFFFF and ID_CONSOLE in self.controls:
            self._check(ID_CONSOLE, console.is_open())   # (the console may have been closed from its own window)
            return None
        if msg == n.WM_CLOSE:
            u.DestroyWindow(self.hwnd)
            return 0
        if msg == WM_NCDESTROY:   # (after the controls: their fonts can go)
            for f in self.fonts:
                g.DeleteObject(f)
            self.fonts = []
            if self.brush:
                g.DeleteObject(self.brush)
                self.brush = 0
            self.hwnd = None
            if SettingsWindow.current is self:
                SettingsWindow.current = None
            return 0
        return None

    def _border_brush(self):
        if not self.brush:
            self.brush = g.CreateSolidBrush(BOX_BORDER)
        return self.brush
