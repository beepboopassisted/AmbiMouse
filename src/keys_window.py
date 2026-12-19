# The Remap Buttons dialog (Settings' button): what Back, Forward, the wheel tilted left / right and a swipe up / down
# press instead on the mice checked in the tray menu (not paused). Record, then press the keys together (Ctrl, Alt,
# Shift, Win and any other keys): Back / Forward hold them while held and let go when they come up; a swipe left /
# right (a tilt, a touchpad mouse's two-finger swipe) presses and lets go once; a swipe up / down (the Win + Tab /
# Win + D a touchpad mouse's own keyboard part sends) too. Do Nothing = taken, nothing pressed (turned off). Clear =
# the button itself again. Each change applies and is saved at once. Close is the default (Enter, Esc). Owned by
# Settings.
# Recording: a low-level keyboard hook on this thread, only while recording: every key pressed is taken from
# every program (Win, Alt, Esc do nothing else); the keys held when the first one comes up are the keys. Their
# ups are taken too, then the hook goes. The hook only posts WM_RECORDED (its work runs in the dialog).
import ctypes
from ctypes import wintypes as w

from . import native as n
from .settings_window import (BS_DEFPUSHBUTTON, COLOR_BTNFACE, IDCANCEL, IDOK, MONITOR_DEFAULTTONEAREST, SW_SHOW,
                              SWP_NOACTIVATE, SWP_NOZORDER, WM_CTLCOLORBTN, WM_CTLCOLORSTATIC, WM_ERASEBKGND,
                              WM_NCDESTROY, WM_SETFONT, WM_SETICON, WS_CAPTION, WS_CHILD, WS_DISABLED,
                              WS_EX_CLIENTEDGE, WS_EX_DLGMODALFRAME, WS_SYSMENU, WS_TABSTOP, WS_VISIBLE,
                              _MONITORINFO, _font, _visual_styles)

CLASS = "AmbiMouse.Keys"
TITLE = "Remap Buttons"
TEXT = ("On the mice checked in the tray menu, these press keys instead, like Ctrl\u00a0+\u00a0Win\u00a0+\u00a0Left. "
        "Click Record, then press the keys together. Do Nothing turns one off.")   # (the example kept on one line)
SIDES = ("Back", "Forward", "Scroll Left", "Scroll Right", "Swipe Up", "Swipe Down")   # (swapper's names)
NOT_SET = "Not remapped"
NOTHING = "Does nothing"
PRESS = "Press the keys..."
RECORD, CANCEL, DO_NOTHING, CLEAR = "Record", "Cancel", "Do Nothing", "Clear"
ID_TEXT = 501
ID_LABEL, ID_KEYS, ID_RECORD, ID_CLEAR, ID_NOTHING = 510, 520, 530, 540, 550   # (+ the side's index in SIDES)
WIDTH = 540
LABEL_W, BTN_W, ROW = 84, 72, 34
MAX_KEYS = 8   # (settings.MAX_KEYS)
WM_RECORDED = n.WM_APP + 50   # (posted by the recording hook, lParam = its serial) wParam 0: keys in; 1: all up
WH_KEYBOARD_LL = n.WH_KEYBOARD_LL
WM_KEYDOWN, WM_SYSKEYDOWN = 0x100, 0x104
ES_READONLY, ES_AUTOHSCROLL, SS_NOPREFIX = 0x800, 0x80, 0x80
DT_WORDBREAK, DT_CALCRECT, DT_NOPREFIX = 0x10, 0x400, 0x800
# modifiers first, in this order (then the other keys as pressed), shown by these names
MODS = {0x11: (0, "Ctrl"), 0xA2: (0, "Ctrl"), 0xA3: (0, "Ctrl"), 0x12: (1, "Alt"), 0xA4: (1, "Alt"),
        0xA5: (1, "Alt"), 0x10: (2, "Shift"), 0xA0: (2, "Shift"), 0xA1: (2, "Shift"), 0x5B: (3, "Win"),
        0x5C: (3, "Win")}
NAMES = {0xA6: "Browser Back", 0xA7: "Browser Forward", 0xA8: "Browser Refresh", 0xAC: "Browser Home",
         0xAD: "Mute", 0xAE: "Volume Down", 0xAF: "Volume Up", 0xB0: "Next Track", 0xB1: "Previous Track",
         0xB2: "Stop Media", 0xB3: "Play / Pause"}   # (keys GetKeyNameTextW has no name for)

u, k, g = n.user32, n.kernel32, n.gdi32   # (GetDC, ReleaseDC, DrawTextW, EnableWindow... declared in settings_window)
n._sig(u.GetKeyNameTextW, ctypes.c_int, w.LONG, w.LPWSTR, ctypes.c_int)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", w.DWORD), ("scanCode", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


def ordered(keys):   # modifiers first (Ctrl, Alt, Shift, Win), then the other keys as pressed
    return tuple(sorted(keys, key=lambda c: MODS.get(c & 0xFF, (4,))[0]))


def key_name(code):   # code = virtual key | scan code << 8 | extended << 16
    vk = code & 0xFF
    if vk in MODS:
        return MODS[vk][1]
    scan = (code >> 8) & 0xFF
    if scan and vk not in NAMES:
        buf = ctypes.create_unicode_buffer(64)
        if u.GetKeyNameTextW(scan << 16 | (code >> 16 & 1) << 24, buf, 64) > 0:
            return buf.value
    return NAMES.get(vk) or (f"F{vk - 0x6F}" if 0x70 <= vk <= 0x87 else f"Key {vk}")   # (F13-F24: no layout name)


def describe(keys):   # None = not remapped, () = Do Nothing
    return NOT_SET if keys is None else " + ".join(map(key_name, keys)) if keys else NOTHING


class Recorder:
    serial = 0

    def __init__(self, hwnd):
        Recorder.serial += 1
        self.n = Recorder.serial
        self.hwnd = hwnd
        self.keys = []      # key codes as pressed
        self.down = set()   # virtual keys taken down (their ups are taken too)
        self.done = False   # the first one came up: the keys are in
        self.proc = n.HOOKPROC(self._on_key)
        self.hook = u.SetWindowsHookExW(WH_KEYBOARD_LL, self.proc, k.GetModuleHandleW(None), 0)
        if not self.hook:
            raise ctypes.WinError(ctypes.get_last_error())

    def stop(self):
        if self.hook:
            u.UnhookWindowsHookEx(self.hook)
            self.hook = None

    def _on_key(self, code, wp, lp):
        if code == 0 and self.hook:
            try:
                kb = KBDLLHOOKSTRUCT.from_address(lp)
                vk = kb.vkCode & 0xFF
                if wp in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    if not self.done:
                        if vk not in self.down and 0 < vk < 0xFF and len(self.keys) < MAX_KEYS:
                            self.keys.append(vk | (kb.scanCode & 0xFF) << 8 | (kb.flags & 1) << 16)
                        self.down.add(vk)
                        return 1
                    if vk in self.down:   # (a recorded key repeating while held)
                        return 1
                elif vk in self.down:     # (an up whose down was taken: never one Windows saw go down)
                    self.down.discard(vk)
                    if not self.done:
                        self.done = True
                        u.PostMessageW(self.hwnd, WM_RECORDED, 0, self.n)
                    if not self.down:
                        u.PostMessageW(self.hwnd, WM_RECORDED, 1, self.n)
                    return 1
            except Exception:
                pass
        return u.CallNextHookEx(None, code, wp, lp)


class KeysWindow:
    current = None
    _wndproc = None

    @classmethod
    def show(cls, icon=0, owner=None, tray=None):
        # tray: get_keys() -> {side: keys}; set_keys(side, keys (() = Do Nothing, None = cleared), text) -> the keys
        # in effect (None = not remapped)
        if cls.current is not None and cls.current.hwnd:
            u.ShowWindow(cls.current.hwnd, SW_SHOW)
            u.SetForegroundWindow(cls.current.hwnd)
            return cls.current
        return cls(icon, owner, tray)

    @classmethod
    def close_open(cls):
        if cls.current is not None and cls.current.hwnd:
            u.DestroyWindow(cls.current.hwnd)

    def __init__(self, icon, owner, tray):
        self.hwnd = None
        self.controls = {}
        self.fonts = []
        self.tray = tray
        self.recorder = None   # the recording hook (also while the recorded keys are still held)
        self.side = None       # the side being recorded
        self.keys = tray.get_keys() if tray is not None else {}
        KeysWindow.current = self   # (its messages are routed from creation on)
        hinst = k.GetModuleHandleW(None)
        if KeysWindow._wndproc is None:
            KeysWindow._wndproc = n.WNDPROC(KeysWindow._dispatch)
            wc = n.WNDCLASSW(lpfnWndProc=KeysWindow._wndproc, hInstance=hinst, lpszClassName=CLASS,
                             hbrBackground=COLOR_BTNFACE + 1)
            u.RegisterClassW(ctypes.byref(wc))
        self.style, self.ex = WS_CAPTION | WS_SYSMENU, WS_EX_DLGMODALFRAME
        self.hwnd = u.CreateWindowExW(self.ex, CLASS, TITLE, self.style, 0, 0, 0, 0, owner, None, hinst, None)
        if not self.hwnd:
            KeysWindow.current = None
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
        ky = s(16) + th + s(12)            # the rows: SIDES
        ch = ky + s(ROW) * len(SIDES) + s(8) + s(28) + s(14)
        ow, oh = self._outer(cw, ch)
        pt = w.POINT()
        u.GetCursorPos(ctypes.byref(pt))
        mi = _MONITORINFO(ctypes.sizeof(_MONITORINFO))
        u.GetMonitorInfoW(u.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
        wa = mi.rcWork
        u.SetWindowPos(self.hwnd, None, (wa.left + wa.right - ow) // 2, (wa.top + wa.bottom - oh) // 2, ow, oh,
                       SWP_NOZORDER | SWP_NOACTIVATE)
        x = s(16 + LABEL_W + 8)
        ew = cw - x - s(16) - 3 * s(BTN_W + 8)
        cookie = ctypes.c_size_t()
        ctx = _visual_styles()
        active = bool(ctx) and k.ActivateActCtx(ctx, ctypes.byref(cookie))
        try:
            self._add("STATIC", TEXT, SS_NOPREFIX, ID_TEXT, s(16), s(16), tw, th)
            for i, side in enumerate(SIDES):
                y = ky + s(ROW) * i
                self._add("STATIC", side, SS_NOPREFIX, ID_LABEL + i, s(16), y + s(5), s(LABEL_W), s(20))
                self._add("EDIT", NOT_SET, ES_READONLY | ES_AUTOHSCROLL, ID_KEYS + i, x, y + s(2), ew, s(24),
                          WS_EX_CLIENTEDGE)
                self._add("BUTTON", RECORD, WS_TABSTOP, ID_RECORD + i, x + ew + s(8), y, s(BTN_W), s(28))
                self._add("BUTTON", DO_NOTHING, WS_TABSTOP, ID_NOTHING + i, x + ew + s(16 + BTN_W), y, s(BTN_W),
                          s(28))
                self._add("BUTTON", CLEAR, WS_TABSTOP | WS_DISABLED, ID_CLEAR + i, x + ew + s(24 + 2 * BTN_W), y,
                          s(BTN_W), s(28))
            self._add("BUTTON", "Close", WS_TABSTOP | BS_DEFPUSHBUTTON, IDOK,
                      cw - s(16 + 88), ch - s(14 + 28), s(88), s(28))
        finally:
            if active:
                k.DeactivateActCtx(0, cookie.value)
        self._show_keys()
        u.ShowWindow(self.hwnd, SW_SHOW)
        u.SetForegroundWindow(self.hwnd)
        u.SetFocus(self.controls[IDOK])

    def _outer(self, cw, ch):
        r = w.RECT(0, 0, cw, ch)
        u.AdjustWindowRectExForDpi(ctypes.byref(r), self.style, False, self.ex, self.dpi)
        return r.right - r.left, r.bottom - r.top

    def _add(self, cls, text, style, cid, x, y, cw, ch, ex=0):
        h = u.CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, cw, ch, self.hwnd, cid,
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

    def _show_keys(self):
        # each side's keys (or "Press the keys..." while recorded); while recording only its Cancel and Close work
        recording = self.side is not None
        for i, side in enumerate(SIDES):
            mine = self.side == side
            u.SetWindowTextW(self.controls[ID_KEYS + i], PRESS if mine else describe(self.keys.get(side)))
            u.SetWindowTextW(self.controls[ID_RECORD + i], CANCEL if mine else RECORD)
            u.EnableWindow(self.controls[ID_RECORD + i], mine or not recording)
            u.EnableWindow(self.controls[ID_NOTHING + i], not recording and self.keys.get(side) != ())
            u.EnableWindow(self.controls[ID_CLEAR + i], not recording and side in self.keys)

    def _stop(self):
        if self.recorder is not None:
            self.recorder.stop()
            self.recorder = None

    def record(self, i):
        side = SIDES[i]
        if self.side == side:   # (Cancel)
            self._stop()
            self.side = None
        elif self.side is None:
            self._stop()   # (the last keys may still be held: their ups go on)
            try:
                self.recorder = Recorder(self.hwnd)
            except OSError:
                return
            self.side = side
        self._show_keys()

    def _store(self, side, keys):   # keys: () = Do Nothing, None = cleared
        now = self.tray.set_keys(side, keys, describe(keys)) if self.tray is not None else keys
        self.keys = dict(self.keys)
        if now is not None:
            self.keys[side] = tuple(now)
        else:
            self.keys.pop(side, None)

    def recorded(self, all_up, serial):
        rec = self.recorder
        if rec is None or rec.n != serial:
            return
        if not all_up:   # (the keys are in)
            side, self.side = self.side, None
            keys = ordered(rec.keys)
            if side is not None and keys:
                self._store(side, keys)
            self._show_keys()
        if rec.done and not rec.down:
            self._stop()

    def clear(self, i, keys=None):   # (keys () = Do Nothing)
        if self.side is None:
            self._store(SIDES[i], keys)
            self._show_keys()

    def refresh(self):   # (after a settings folder switch: that folder's keys)
        if self.tray is not None and self.side is None:
            self.keys = self.tray.get_keys()
            self._show_keys()

    @staticmethod
    def _dispatch(hwnd, msg, wp, lp):
        self = KeysWindow.current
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
            elif ID_RECORD <= cid < ID_RECORD + len(SIDES) and code == 0:   # BN_CLICKED
                self.record(cid - ID_RECORD)
            elif ID_CLEAR <= cid < ID_CLEAR + len(SIDES) and code == 0:
                self.clear(cid - ID_CLEAR)
            elif ID_NOTHING <= cid < ID_NOTHING + len(SIDES) and code == 0:
                self.clear(cid - ID_NOTHING, ())
            return 0
        if msg == WM_RECORDED:
            self.recorded(bool(wp), lp)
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
        if msg == WM_NCDESTROY:   # (after the controls: their fonts can go; never a hook left behind)
            self._stop()
            self.side = None
            for f in self.fonts:
                g.DeleteObject(f)
            self.fonts = []
            self.hwnd = None
            if KeysWindow.current is self:
                KeysWindow.current = None
            return 0
        return None
