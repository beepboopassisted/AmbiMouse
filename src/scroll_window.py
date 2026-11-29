# The Invert Scrolling dialog (Settings' button): a checkbox per mouse (the tray menu's list, plus picked mice
# not connected). A checked mouse's wheel is reversed while its buttons are swapped (checked in the tray
# menu, not paused). Each click applies and is saved at once. Close is the default (Enter, Esc). Owned by Settings.
import ctypes
from ctypes import wintypes as w

from . import native as n
from .settings_window import (BM_GETCHECK, BM_SETCHECK, BS_AUTOCHECKBOX, BS_DEFPUSHBUTTON, COLOR_BTNFACE, IDCANCEL,
                              IDOK, MONITOR_DEFAULTTONEAREST, SW_SHOW, SWP_NOACTIVATE, SWP_NOZORDER, WM_CTLCOLORBTN,
                              WM_CTLCOLORSTATIC, WM_ERASEBKGND, WM_NCDESTROY, WM_SETFONT, WM_SETICON, WS_CAPTION,
                              WS_CHILD, WS_DISABLED, WS_EX_DLGMODALFRAME, WS_SYSMENU, WS_TABSTOP, WS_VISIBLE,
                              _MONITORINFO, _font, _visual_styles)

CLASS = "AmbiMouse.Scroll"
TITLE = "Invert Scrolling"
TEXT = "Optionally reverse the scrolling per mouse while their buttons are swapped."
ID_TEXT, ID_EMPTY, ID_MOUSE = 401, 402, 410
WIDTH = 340
ROW = 28
SS_NOPREFIX = 0x80
DT_WORDBREAK, DT_CALCRECT, DT_NOPREFIX = 0x10, 0x400, 0x800

u, k, g = n.user32, n.kernel32, n.gdi32   # (GetDC, ReleaseDC, DrawTextW declared in settings_window)


class ScrollWindow:
    current = None
    _wndproc = None

    @classmethod
    def show(cls, icon=0, owner=None, scroll=None):
        # scroll: scroll_mice() -> ([(device, label, checked)], no-mice line or None); set_scroll(device, on) -> on
        if cls.current is not None and cls.current.hwnd:
            u.ShowWindow(cls.current.hwnd, SW_SHOW)
            u.SetForegroundWindow(cls.current.hwnd)
            return cls.current
        return cls(icon, owner, scroll)

    @classmethod
    def close_open(cls):
        if cls.current is not None and cls.current.hwnd:
            u.DestroyWindow(cls.current.hwnd)

    def __init__(self, icon, owner, scroll):
        self.hwnd = None
        self.controls = {}
        self.fonts = []
        self.scroll = scroll
        self.mice, self.empty = scroll.scroll_mice() if scroll is not None else ([], "No Mice Found")
        ScrollWindow.current = self   # (its messages are routed from creation on)
        hinst = k.GetModuleHandleW(None)
        if ScrollWindow._wndproc is None:
            ScrollWindow._wndproc = n.WNDPROC(ScrollWindow._dispatch)
            wc = n.WNDCLASSW(lpfnWndProc=ScrollWindow._wndproc, hInstance=hinst, lpszClassName=CLASS,
                             hbrBackground=COLOR_BTNFACE + 1)
            u.RegisterClassW(ctypes.byref(wc))
        self.style, self.ex = WS_CAPTION | WS_SYSMENU, WS_EX_DLGMODALFRAME
        self.hwnd = u.CreateWindowExW(self.ex, CLASS, TITLE, self.style, 0, 0, 0, 0, owner, None, hinst, None)
        if not self.hwnd:
            ScrollWindow.current = None
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self._build(icon)
        except BaseException:
            u.DestroyWindow(self.hwnd)
            raise

    def s(self, v):
        return round(v * self.dpi / 96)

    def _build(self, icon):
        if icon:
            u.SendMessageW(self.hwnd, WM_SETICON, 0, icon)
            u.SendMessageW(self.hwnd, WM_SETICON, 1, icon)
        self.dpi = u.GetDpiForWindow(self.hwnd) or 96
        s = self.s
        font = self.font = _font(self.dpi)
        self.fonts = [font]
        cw = s(WIDTH)
        tw = cw - s(32)
        th = self._text_height(TEXT, tw)
        y = s(16) + th + s(10)
        rows = len(self.mice) + (1 if self.empty else 0)
        ch = y + s(ROW) * max(rows, 1) + s(12) + s(28) + s(14)
        ow, oh = self._outer(cw, ch)
        pt = w.POINT()
        u.GetCursorPos(ctypes.byref(pt))
        mi = _MONITORINFO(ctypes.sizeof(_MONITORINFO))
        u.GetMonitorInfoW(u.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
        wa = mi.rcWork
        u.SetWindowPos(self.hwnd, None, (wa.left + wa.right - ow) // 2, (wa.top + wa.bottom - oh) // 2, ow, oh,
                       SWP_NOZORDER | SWP_NOACTIVATE)
        cookie = ctypes.c_size_t()
        ctx = _visual_styles()
        active = bool(ctx) and k.ActivateActCtx(ctx, ctypes.byref(cookie))
        try:
            self._add("STATIC", TEXT, SS_NOPREFIX, ID_TEXT, s(16), s(16), tw, th)
            if self.empty:   # (greyed, as in the tray menu)
                self._add("STATIC", self.empty, SS_NOPREFIX | WS_DISABLED, ID_EMPTY, s(16), y + s(4), tw, s(20))
                y += s(ROW)
            for i, (_dev, label, on) in enumerate(self.mice):
                self._add("BUTTON", label.replace("&", "&&"), WS_TABSTOP | BS_AUTOCHECKBOX, ID_MOUSE + i,
                          s(16), y + s(ROW) * i, tw, s(24))
                self._check(ID_MOUSE + i, on)
            self._add("BUTTON", "Close", WS_TABSTOP | BS_DEFPUSHBUTTON, IDOK,
                      cw - s(16 + 88), ch - s(14 + 28), s(88), s(28))
        finally:
            if active:
                k.DeactivateActCtx(0, cookie.value)
        u.ShowWindow(self.hwnd, SW_SHOW)
        u.SetForegroundWindow(self.hwnd)
        u.SetFocus(self.controls[IDOK])

    def _outer(self, cw, ch):
        r = w.RECT(0, 0, cw, ch)
        u.AdjustWindowRectExForDpi(ctypes.byref(r), self.style, False, self.ex, self.dpi)
        return r.right - r.left, r.bottom - r.top

    def _add(self, cls, text, style, cid, x, y, cw, ch):
        h = u.CreateWindowExW(0, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, cw, ch, self.hwnd, cid,
                              k.GetModuleHandleW(None), None)
        if not h:
            raise ctypes.WinError(ctypes.get_last_error())
        u.SendMessageW(h, WM_SETFONT, self.font, 1)
        self.controls[cid] = h

    def _text_height(self, text, width):
        dc = u.GetDC(None)
        old = g.SelectObject(dc, self.font)
        try:
            rc = w.RECT(0, 0, width, 0)
            u.DrawTextW(dc, text, -1, ctypes.byref(rc), DT_WORDBREAK | DT_CALCRECT | DT_NOPREFIX)
            return rc.bottom - rc.top
        finally:
            g.SelectObject(dc, old)
            u.ReleaseDC(None, dc)

    def _check(self, cid, on):
        u.SendMessageW(self.controls[cid], BM_SETCHECK, 1 if on else 0, 0)

    def checked(self, cid):
        return u.SendMessageW(self.controls[cid], BM_GETCHECK, 0, 0) == 1

    def refresh(self):   # (after a settings folder switch: that folder's picks)
        if self.scroll is None:
            return
        picked = {dev for dev, _label, on in self.scroll.scroll_mice()[0] if on}
        for i, (dev, _label, _on) in enumerate(self.mice):
            self._check(ID_MOUSE + i, dev in picked)

    def toggle(self, i):
        dev = self.mice[i][0]
        on = self.checked(ID_MOUSE + i)
        if self.scroll is not None:   # (shown: what was stored)
            on = bool(self.scroll.set_scroll(dev, on))
        self._check(ID_MOUSE + i, on)

    @staticmethod
    def _dispatch(hwnd, msg, wp, lp):
        self = ScrollWindow.current
        if self is not None and self.hwnd == hwnd:
            try:
                r = self._on_message(msg, wp, lp)
            except Exception:
                r = None
            if r is not None:
                return r
        return u.DefWindowProcW(hwnd, msg, wp, lp)

    def _on_message(self, msg, wp, lp):
        if msg == n.WM_COMMAND:
            cid, code = wp & 0xFFFF, (wp >> 16) & 0xFFFF
            if cid in (IDOK, IDCANCEL):
                u.DestroyWindow(self.hwnd)
            elif ID_MOUSE <= cid < ID_MOUSE + len(self.mice) and code == 0:   # BN_CLICKED
                self.toggle(cid - ID_MOUSE)
            return 0
        if msg == WM_ERASEBKGND:
            rc = w.RECT()
            u.GetClientRect(self.hwnd, ctypes.byref(rc))
            u.FillRect(wp, ctypes.byref(rc), u.GetSysColorBrush(COLOR_BTNFACE))
            return 1
        if msg in (WM_CTLCOLORBTN, WM_CTLCOLORSTATIC):
            g.SetBkColor(wp, u.GetSysColor(COLOR_BTNFACE))
            return u.GetSysColorBrush(COLOR_BTNFACE)
        if msg == n.WM_CLOSE:
            u.DestroyWindow(self.hwnd)
            return 0
        if msg == WM_NCDESTROY:   # (after the controls: their fonts can go)
            for f in self.fonts:
                g.DeleteObject(f)
            self.fonts = []
            self.hwnd = None
            if ScrollWindow.current is self:
                ScrollWindow.current = None
            return 0
        return None
