# Invert Scrolling: the swapper's wheel (both event orders), the tray's hook / raw input / SendInput for it,
# the ScrollInverted setting, and the Invert Scrolling dialog (test mode, fake mice).
import ctypes
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings, startup, tray  # noqa: E402
from src.swapper import LEFT, RIGHT, WHEEL, Swapper  # noqa: E402

A, B = "HID\\MOUSE_A\\1", "HID\\MOUSE_B\\1"


def wheel(s, device, delta, t=0, raw_first=False):
    # One notch: hook then its raw input (or raw first); what gets sent (None = passed through). The tray hands
    # a wheel's raw input over as a move (its mouse = the one in use); the hook decides at once, never waiting.
    if raw_first:
        s.moved(device)
    swallow, now = s.hook(WHEEL, delta, t)
    if not raw_first:
        s.moved(device)
    return now if swallow else [None]


class SwapperWheelTest(unittest.TestCase):
    def setUp(self):
        self.s = Swapper(timeout_ms=150)
        self.s.inverted = {A, B}
        self.s.scroll = {B}

    def test_raw_first_decided_by_its_own_mouse(self):
        self.s.moved(A)
        self.assertEqual(wheel(self.s, B, 120, raw_first=True), [(WHEEL, -120)])
        self.assertEqual(wheel(self.s, B, -240, raw_first=True), [(WHEEL, 240)])
        self.assertEqual(wheel(self.s, A, 120, raw_first=True), [None])   # swapped, not picked: untouched
        self.assertFalse(self.s.pending or self.s.early)

    def test_hook_first_decided_at_once_by_the_mouse_in_use(self):
        self.s.moved(B)
        self.assertEqual(self.s.hook(WHEEL, 120, 0), (True, [(WHEEL, -120)]))   # never held back
        self.assertEqual(self.s.pending, [])
        self.s.moved(A)
        self.assertEqual(self.s.hook(WHEEL, 120, 0), (False, []))
        self.s.last_device = None
        self.assertEqual(self.s.hook(WHEEL, 120, 0), (False, []))              # (unknown: untouched)

    def test_a_late_raw_input_names_the_next_notch(self):
        # hook first, then its raw input: that raw input (the same mouse, still scrolling) decides the next notch
        self.s.moved(A)
        self.assertEqual(wheel(self.s, B, 120), [None])           # the first notch went by the mouse in use
        self.assertEqual(wheel(self.s, B, 120), [(WHEEL, -120)])  # then B's own raw input counts
        self.assertEqual(self.s.early, [])

    def test_a_wheel_raw_input_never_waits_in_early(self):
        self.assertEqual(self.s.raw(B, WHEEL, 120, 0), [])
        self.assertEqual((self.s.early, self.s.last_device), ([], B))

    def test_picked_but_not_swapped_or_paused_scrolls_normally(self):
        self.s.inverted = {A}
        self.assertFalse(self.s.wheel_active)
        self.assertEqual(wheel(self.s, B, 120), [None])           # nothing to do: passes through
        self.s.inverted = {A, B}
        self.s.paused = True
        self.assertEqual(wheel(self.s, B, 120), [None])

    def test_wheel_waits_behind_a_pending_click_in_order(self):
        self.s.scroll = set()
        self.assertEqual(self.s.hook(LEFT, True, 0), (True, []))
        self.assertEqual(self.s.hook(WHEEL, 120, 0), (True, []))   # (a click is pending: kept in order)
        out = self.s.raw(A, LEFT, True, 0) + self.s.raw(A, WHEEL, 120, 0)
        self.assertEqual(out, [(RIGHT, True), (WHEEL, 120)])

    def test_a_wheel_behind_a_pending_click_is_guessed_or_flushed(self):
        self.s.moved(B)
        self.s.hook(LEFT, True, 0)
        self.assertEqual(self.s.hook(WHEEL, 120, 0), (True, []))
        self.assertEqual(self.s.expire(100), [])
        self.assertEqual(self.s.expire(150), [(RIGHT, True), (WHEEL, -120)])   # (guessed: B, in order)
        self.s.hook(LEFT, False, 200)
        self.s.hook(WHEEL, -120, 200)
        self.assertEqual(self.s.flush()[-1], (WHEEL, 120))

    def test_wheel_never_touches_held_buttons(self):
        self.s.hook(LEFT, True, 0)
        self.s.raw(B, LEFT, True, 0)
        self.assertEqual(wheel(self.s, B, 120), [(WHEEL, -120)])
        self.assertEqual(len(self.s.held), 1)
        self.assertEqual(self.s.hook(LEFT, False, 0)[0], True)
        self.assertEqual(self.s.raw(B, LEFT, False, 0), [(RIGHT, False)])
        self.assertEqual(self.s.held, [])

    def test_a_zero_wheel_delta_is_not_a_button_up(self):
        # (release_absent counts pending ups: a wheel of delta 0 must not count as one)
        self.s.hook(LEFT, True, 0)
        self.s.raw(B, LEFT, True, 0)
        self.s.hook(WHEEL, 0, 0)
        self.assertEqual(self.s.release_absent({A}), [(RIGHT, False)])
        self.assertEqual(self.s.held, [])


class SettingsScrollTest(unittest.TestCase):
    def test_stored_upper_case_and_only_when_set(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            try:
                self.assertEqual(settings.get("ScrollInverted"), [])
                settings.set("ScrollInverted", {"hid\\x\\1"})
                with open(settings.path(), encoding="utf-8") as f:
                    self.assertEqual(json.load(f), {"ScrollInverted": ["HID\\X\\1"]})
                with open(settings.path(), "w", encoding="utf-8") as f:
                    json.dump({"ScrollInverted": "nope", "Inverted": ["a"]}, f)
                settings.forget()
                self.assertEqual(settings.get("ScrollInverted"), [])     # (not a list: default)
                settings.set("ScrollInverted", set())
                with open(settings.path(), encoding="utf-8") as f:
                    self.assertEqual(json.load(f), {"Inverted": ["A"]})
            finally:
                settings.forget()


class TrayWheelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sent = []
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW", lambda *a: 4242),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: 1),
            mock.patch.object(n.user32, "RegisterRawInputDevices", lambda *a: 1),
            mock.patch.object(n.user32, "SendInput", self.send_input),
            mock.patch.object(startup, "refresh", lambda: None),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        settings.save({A, B}, False)
        settings.set("ScrollInverted", {B})
        settings.forget()
        self.app = tray.TrayApp()
        self.app.ids.update({11: A, 22: B})

    def tearDown(self):
        with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None):
            n.user32.DestroyWindow(self.app.hwnd)
        n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        n.user32.UnregisterClassW(tray.CLASS, self.app.hinst)
        for p in reversed(self.patches):
            p.stop()
        settings.forget()
        self.tmp.cleanup()

    def send_input(self, count, arr, size):
        self.sent += [(arr[i].mi.dwFlags, arr[i].mi.mouseData, arr[i].mi.dwExtraInfo) for i in range(count)]
        return count

    def hook(self, delta, flags=0):
        ll = (ctypes.c_uint32 * 6)()   # MSLLHOOKSTRUCT: pt, mouseData, flags, time, dwExtraInfo
        ll[2] = (delta & 0xFFFF) << 16
        ll[3] = flags
        with mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0):
            return self.app._on_hook(0, n.WM_MOUSEWHEEL, ctypes.addressof(ll))

    def raw(self, handle, delta, extra=0):
        def get(lp, cmd, buf, size, hsize):
            r = self.app._raw
            r.header.dwType, r.header.hDevice = 0, handle
            r.mouse.usButtonFlags, r.mouse.usButtonData = n.RI_MOUSE_WHEEL, delta & 0xFFFF
            r.mouse.ulExtraInformation = extra
            return ctypes.sizeof(n.RAWINPUT)
        with mock.patch.object(n.user32, "GetRawInputData", get):
            self.app._on_raw(1)

    def test_loaded_from_settings(self):
        self.assertEqual(self.app.swapper.scroll, {B})
        self.assertTrue(self.app.swapper.wheel_active)

    def test_picked_mouse_reversed_at_once(self):
        self.app.swapper.moved(B)
        self.assertEqual(self.hook(120), 1)                       # swallowed and decided at once
        self.app._on_message(self.app.hwnd, tray.WM_SEND, 0, 0)
        self.assertEqual(self.sent, [(n.MOUSEEVENTF_WHEEL, (-120) & 0xFFFFFFFF, tray.MARK)])
        self.assertEqual(self.app.swapper.pending, [])
        self.sent.clear()
        self.raw(22, 120)                                         # its raw input after: sends nothing
        self.assertEqual(self.sent, [])
        self.raw(11, -120)                                        # raw first (A): the hook lets it through
        self.assertEqual(self.hook(-120), 0)
        self.app._on_message(self.app.hwnd, tray.WM_SEND, 0, 0)
        self.assertEqual(self.sent, [])

    def test_wheel_nobody_needs_counts_as_a_move(self):
        self.app.set_scroll(B, False)
        self.app.swapper.moved(A)
        self.raw(22, 120)
        self.assertEqual(self.app.swapper.last_device, B)          # (the mouse in use)
        self.assertEqual(self.app.swapper.early, [])

    def test_our_own_and_injected_wheels_pass(self):
        self.assertEqual(self.hook(120, flags=n.LLMHF_INJECTED), 0)
        self.raw(0, 120)                                          # (hDevice 0: injected)
        self.raw(22, 120, extra=tray.MARK)                        # (ours)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.app.swapper.early, [])

    def test_nothing_picked_wheel_untouched(self):
        self.app.set_scroll(B, False)
        self.assertEqual(self.hook(120), 0)
        self.raw(22, 120)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.app.swapper.early, [])

    def test_set_scroll_saves(self):
        self.assertTrue(self.app.set_scroll(A, True))
        settings.forget()
        self.assertEqual(settings.get("ScrollInverted"), [A, B])
        self.assertFalse(self.app.set_scroll(A, False))
        self.assertEqual(self.app.swapper.scroll, {B})

    def test_scroll_mice_lists_attached_and_picked_absent(self):
        from src import mice
        with mock.patch.object(mice, "list_mice", lambda: [(A, "Desk Mouse")]), \
                mock.patch.object(mice, "absent_labels", lambda ids: [(d, "Mouse (Not Connected)") for d in ids]):
            listed, empty = self.app.scroll_mice()
        self.assertEqual(listed, [(A, "Desk Mouse", False), (B, "Mouse (Not Connected)", True)])
        self.assertIsNone(empty)
        with mock.patch.object(mice, "list_mice", lambda: []), \
                mock.patch.object(mice, "absent_labels", lambda ids: []), \
                mock.patch.object(n.user32, "GetSystemMetrics", lambda i: 0):
            self.assertEqual(self.app.scroll_mice()[1], "No Mice Found")


class FakeScroll:
    def __init__(self, mice, empty=None):
        self.mice, self.empty, self.calls = mice, empty, []

    def scroll_mice(self):
        return list(self.mice), self.empty

    def set_scroll(self, dev, on):
        self.calls.append((dev, on))
        return on and dev != "REFUSED"


class ScrollWindowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name})
        self.env.start()
        settings.forget()
        from src import scroll_window, settings_window
        self.sw, self.scw = settings_window, scroll_window

    def tearDown(self):
        self.sw.SettingsWindow.close_open()
        self.scw.ScrollWindow.close_open()
        self.pump()
        self.env.stop()
        settings.forget()
        self.tmp.cleanup()

    @staticmethod
    def pump():
        msg = n.w.MSG() if hasattr(n, "w") else ctypes.wintypes.MSG()
        while n.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            n.user32.TranslateMessage(ctypes.byref(msg))
            n.user32.DispatchMessageW(ctypes.byref(msg))

    def text(self, h):
        buf = ctypes.create_unicode_buffer(256)
        n.user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        n.user32.GetWindowTextW(h, buf, 256)
        return buf.value

    def test_settings_button_opens_it_owned_and_routed(self):
        fake = FakeScroll([(A, "Desk & Den", False), (B, "Travel Mouse", True)])
        win = self.sw.SettingsWindow.show(0, scroll=fake)
        self.assertEqual(self.text(win.controls[self.sw.ID_SCROLL]), "Invert Scrolling...")
        n.user32.SendMessageW(win.hwnd, n.WM_COMMAND, self.sw.ID_SCROLL, 0)
        pop = self.scw.ScrollWindow.current
        self.assertIsNotNone(pop)
        n.user32.GetWindow.restype = ctypes.c_void_p
        n.user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.assertEqual(n.user32.GetWindow(pop.hwnd, 4), win.hwnd)     # GW_OWNER
        self.assertEqual(self.text(pop.controls[self.scw.ID_TEXT]), self.scw.TEXT)
        self.assertEqual(self.text(pop.controls[self.scw.ID_MOUSE]), "Desk && Den")   # (& shown, not an accelerator)
        self.assertEqual([pop.checked(self.scw.ID_MOUSE + i) for i in range(2)], [False, True])
        self.assertNotIn(self.scw.ID_EMPTY, pop.controls)
        asked = []   # keys reach it first (Tab, Space, Enter, Esc), then Settings
        with mock.patch.object(n.user32, "IsDialogMessageW", lambda h, m: asked.append(h) or h == pop.hwnd):
            self.assertTrue(self.sw.SettingsWindow.dialog_message(ctypes.wintypes.MSG()))
        self.assertEqual(asked, [pop.hwnd])
        self.sw.SettingsWindow.close_open()                                  # (closes it too)
        self.assertIsNone(self.scw.ScrollWindow.current)

    def test_clicks_apply_and_show_what_was_stored(self):
        fake = FakeScroll([(A, "Desk Mouse", False), ("REFUSED", "Odd Mouse", False)])
        pop = self.scw.ScrollWindow.show(0, None, fake)
        BM_CLICK = 0xF5
        n.user32.SendMessageW(pop.controls[self.scw.ID_MOUSE], BM_CLICK, 0, 0)
        n.user32.SendMessageW(pop.controls[self.scw.ID_MOUSE + 1], BM_CLICK, 0, 0)
        self.assertEqual(fake.calls, [(A, True), ("REFUSED", True)])
        self.assertTrue(pop.checked(self.scw.ID_MOUSE))
        self.assertFalse(pop.checked(self.scw.ID_MOUSE + 1))               # (not stored: unticked)
        fake.mice = [(A, "Desk Mouse", False), ("REFUSED", "Odd Mouse", True)]
        pop.refresh()
        self.assertEqual([pop.checked(self.scw.ID_MOUSE + i) for i in range(2)], [False, True])
        n.user32.SendMessageW(pop.hwnd, n.WM_COMMAND, self.sw.IDCANCEL, 0)   # Esc
        self.assertIsNone(self.scw.ScrollWindow.current)

    def test_no_mice_line(self):
        pop = self.scw.ScrollWindow.show(0, None, FakeScroll([], "No Mice Over Remote Desktop"))
        h = pop.controls[self.scw.ID_EMPTY]
        self.assertEqual(self.text(h), "No Mice Over Remote Desktop")
        n.user32.IsWindowEnabled.argtypes = [ctypes.c_void_p]
        self.assertFalse(n.user32.IsWindowEnabled(h))                        # greyed
        self.assertEqual([c for c in pop.controls if c >= self.scw.ID_MOUSE], [])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(sys.maxsize > 2 ** 32 and "AMD64" in sys.version, "x64 machine code")
class FastWheelTest(TrayWheelTest):
    # Machine-code Input on: the hook stub hands the wheel to Python only while a reversal can happen.

    WHEEL_BIT = n.stub_bit(n.WM_MOUSEWHEEL)

    def setUp(self):
        self.calls = []
        real = n.stub_mask
        self.stub = mock.patch.object(n, "stub_mask", lambda mem, m: self.calls.append(m) or real(mem, m))
        self.stub.start()
        super().setUp()
        settings.set("FastInput", True)
        self.app._apply_fast()

    def tearDown(self):
        super().tearDown()
        self.stub.stop()

    def test_stub_wheel_follows_the_picks(self):
        app = self.app
        wheel = lambda: bool(app._stub_mask & self.WHEEL_BIT)  # noqa: E731
        self.assertTrue(app._fast)
        self.assertEqual(self.calls, [])                         # (built with the mask it needs)
        self.assertTrue(wheel())                                 # (B swapped and picked)
        app.set_scroll(B, False)
        self.assertFalse(wheel())
        app.set_scroll(A, True)
        self.assertTrue(wheel())
        app._command(tray.ID_PAUSE, [])
        self.assertEqual(app._stub_mask, 0)                      # paused: nothing to Python
        app._command(tray.ID_PAUSE, [])
        self.assertTrue(wheel())
        self.assertEqual([bool(m & self.WHEEL_BIT) for m in self.calls], [False, True, False, True])   # (only changes)
        self.assertEqual(app._stub_mask, app._mask)

    def test_stub_wheel_failing_to_turn_on_falls_back_to_python(self):
        app = self.app
        app.set_scroll(B, False)
        with mock.patch.object(n, "stub_mask", lambda mem, m: False):
            app.set_scroll(B, True)
        self.assertIs(app._hookproc, app._py[0])                  # the Python callbacks took over
        self.assertFalse(settings.get("FastInput"))
        self.app.swapper.moved(B)
        self.assertEqual(self.hook(120), 1)                       # and the wheel is still reversed
