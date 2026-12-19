# TrayApp input arming (hook + raw input only while needed), the raw-input fast path, and the
# swapper with two mice at once. The hook / raw input / tray icon APIs are stubbed: nothing is
# installed for real, no icon shows.
import ctypes
import os
import sys
import tempfile
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings, startup, tray  # noqa: E402
from src.swapper import BACK, LEFT, RIGHT, Swapper  # noqa: E402

A, B = "HID\\MOUSE_A\\1", "HID\\MOUSE_B\\1"
X64 = sys.maxsize > 2 ** 32 and "AMD64" in sys.version


def addr(f):
    return ctypes.cast(f, ctypes.c_void_p).value


def window_proc(hwnd):
    u = ctypes.WinDLL("user32")
    u.GetWindowLongPtrW.restype = ctypes.c_void_p
    u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return u.GetWindowLongPtrW(hwnd, n.GWLP_WNDPROC)


def sent_flags(log):
    return lambda count, arr, size: log.extend(arr[i].mi.dwFlags for i in range(count)) or count


class Fakes:
    def __init__(self, hook_ok=True):
        self.hooked, self.unhooked, self.raw_flags, self.posted, self.procs = [], [], [], [], []
        self.hook_ok = hook_ok

    def set_hook(self, kind, proc, hinst, tid):
        self.hooked.append(kind)
        self.procs.append(addr(proc))
        return 4242 if self.hook_ok else None

    def unhook(self, h):
        self.unhooked.append(h)
        return 1

    def register(self, rid, count, size):
        self.raw_flags.append(rid._obj.dwFlags)
        return 1

    def post(self, hwnd, msg, wp, lp):
        self.posted.append(msg)
        return 1


class TrayInputTest(unittest.TestCase):
    def make_app(self, inverted=(), attached=(A, B), hook_ok=True, fast=False, start_menu=False, clicks=True):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = Fakes(hook_ok)
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW", self.f.set_hook),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", self.f.unhook),
            mock.patch.object(n.user32, "RegisterRawInputDevices", self.f.register),
            mock.patch.object(n, "attached_ids", lambda: set(attached), create=True),
            mock.patch.object(startup, "refresh", lambda: None),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        if inverted:
            settings.save(set(inverted), False)
            settings.forget()
        if fast:
            settings.set("FastInput", True)
            settings.forget()
        if start_menu:
            settings.set("StartMenu", True)
            settings.forget()
        if not clicks:
            settings.set("InvertClicks", False)
            settings.forget()
        self.app = tray.TrayApp()
        return self.app

    def tearDown(self):
        app = getattr(self, "app", None)
        if app is not None:
            with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None), \
                    mock.patch.object(n.user32, "SendInput", lambda *a: 0):
                n.user32.DestroyWindow(app.hwnd)
            n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
            n.user32.UnregisterClassW(tray.CLASS, app.hinst)
        for p in reversed(getattr(self, "patches", [])):
            p.stop()
        settings.forget()
        if hasattr(self, "tmp"):
            self.tmp.cleanup()

    def test_idle_installs_nothing(self):
        self.make_app()
        self.assertEqual(self.f.hooked, [])
        self.assertEqual(self.f.raw_flags, [])

    def test_tick_installs_untick_removes(self):
        app = self.make_app()
        app._toggle_mouse(A)
        self.assertEqual(self.f.hooked, [n.WH_MOUSE_LL])
        self.assertEqual(self.f.raw_flags, [n.RIDEV_INPUTSINK | n.RIDEV_DEVNOTIFY])
        app._toggle_mouse(A)
        self.assertEqual(self.f.unhooked, [4242])
        self.assertEqual(self.f.raw_flags[-1], n.RIDEV_REMOVE)
        self.assertIsNone(app.hook)

    def test_leftover_early_entry_does_not_keep_the_hook(self):
        app = self.make_app(inverted=[A])
        self.assertTrue(app.hook)
        app.swapper.inverted = set()
        app.swapper.early.append((LEFT, True, B, 0.0, None))   # a click's raw input the hook took no more
        app._sync_input()
        self.assertIsNone(app.hook)
        self.assertEqual(len(app.swapper.early), 0)

    def test_swapped_mouse_swaps_even_if_not_listed(self):
        # (Remote Desktop to console, slow reconnect: no device message; a ticked mouse always counts)
        self.make_app(inverted=[A], attached=[B])
        self.assertEqual(self.f.hooked, [n.WH_MOUSE_LL])

    def test_device_change_with_nothing_held_does_nothing(self):
        app = self.make_app(inverted=[A])
        timers = []
        with mock.patch.object(n.user32, "SetTimer", lambda h, i, ms, f: timers.append(i) or 1):
            app._on_message(app.hwnd, n.WM_DEVICECHANGE, n.DBT_DEVNODES_CHANGED, 0)
        self.assertEqual(timers, [])
        self.assertTrue(app.hook)

    def test_hook_failure_undoes_raw_and_tells(self):
        app = self.make_app(hook_ok=False)
        with mock.patch.object(n.user32, "PostMessageW", self.f.post):
            app._toggle_mouse(A)                            # must not raise
        self.assertIsNone(app.hook)
        self.assertEqual(self.f.raw_flags, [n.RIDEV_INPUTSINK | n.RIDEV_DEVNOTIFY, n.RIDEV_REMOVE])
        self.assertIn(tray.WM_INPUT_FAILED, self.f.posted)
        self.assertIn(A, app.swapper.inverted)              # the tick stays

    def test_move_after_another_mouse_clicked_updates_last_device(self):
        app = self.make_app(inverted=[A])
        app.ids.update({1: A, 2: B})
        events = {10: (1, 0), 11: (2, n.RI_MOUSE_LEFT_DOWN), 12: (1, 0)}

        def fake(lp, cmd, rawref, sizeref, hs):
            h, flags = events[lp]
            r = app._raw
            r.header.dwType, r.header.hDevice = 0, h
            r.mouse.usButtonFlags, r.mouse.ulExtraInformation = flags, 0
            return tray.RAW_SIZE

        with mock.patch.object(n.user32, "GetRawInputData", fake), mock.patch.object(n.user32, "SendInput", lambda *a: 0):
            for lp in (10, 11, 12):
                app._on_raw(lp)
        self.assertEqual(app.swapper.last_device, A)

    def test_raw_device_change_forgets_last_handle(self):
        app = self.make_app(inverted=[A])
        app._lh.value = app._last_h = 1
        app._on_message(app.hwnd, n.WM_INPUT_DEVICE_CHANGE, 1, 0)
        self.assertIsNone(app._last_h)
        self.assertIsNone(app._lh.value)

    def test_injected_moves_stay_fast(self):
        # hDevice 0 (injected) never evicts the last mouse's handle: its moves and that mouse's next ones stay fast
        app = self.make_app(inverted=[A])
        self.assertIsNone(app._fast)                        # FastInput off: no stubs built
        app.ids[1] = A
        events = {10: (1, 0), 11: (0, 0), 12: (0, 0), 13: (1, 0)}
        looked = []
        real = app._device

        def fake(lp, cmd, rawref, sizeref, hs):
            h, flags = events[lp]
            r = app._raw
            r.header.dwType, r.header.hDevice = 0, h
            r.mouse.usButtonFlags, r.mouse.ulExtraInformation = flags, 0
            return tray.RAW_SIZE

        with mock.patch.object(n.user32, "GetRawInputData", fake), \
                mock.patch.object(app, "_device", lambda h: looked.append(h) or real(h)):
            app._on_raw(10)
            self.assertEqual(app._lh.value, 1)
            app._on_raw(11)
            app._on_raw(12)
            self.assertEqual(app._last_h, 1)
            self.assertEqual(app._lh.value, 1)
            app._on_raw(13)
        self.assertEqual(looked, [1])
        self.assertEqual(app.swapper.last_device, A)

    def test_shutdown_failure_still_quits_and_lets_go(self):
        # (1) a raise in _shutdown: the held button is still let go and the message loop still ends
        app = self.make_app(inverted=[A])
        app.swapper.hook(LEFT, True, 0)
        app.swapper.raw(A, LEFT, True, 0)                   # A's left down sent as right, held
        quits, flags = [], []
        with mock.patch.object(app, "_free_fast", side_effect=RuntimeError("boom")), \
                mock.patch.object(n.user32, "PostQuitMessage", quits.append), \
                mock.patch.object(n.user32, "SendInput", sent_flags(flags)):
            app._on_message(app.hwnd, n.WM_DESTROY, 0, 0)
        self.assertEqual(quits, [0])
        self.assertEqual(flags, [n.MOUSEEVENTF_RIGHTUP])
        self.assertIn("boom", app.error)

    def test_thunks_error_starts_with_python_callbacks(self):
        # (2) native.thunks raising: TrayApp still starts, Python callbacks, FastInput stored as off
        with mock.patch.object(n, "thunks", side_effect=RuntimeError("no stubs")):
            app = self.make_app(inverted=[A], fast=True)
        self.assertIs(app._fast, False)
        self.assertIs(app._hookproc, app._py[0])
        self.assertEqual(self.f.procs, [addr(app._py[0])])
        settings.forget()
        self.assertIs(settings.get("FastInput"), False)

    def test_start_menu_ensured_only_while_on(self):
        from src import shortcut
        for on in (False, True):
            with self.subTest(on=on), mock.patch.object(startup, "can_manage", lambda: True), \
                    mock.patch.object(shortcut, "ensure") as ensure:
                self.make_app(start_menu=on)
                self.assertEqual(ensure.call_count, int(on))
                self.tearDown()
                self.app, self.patches = None, []
                del self.tmp


def held(s):
    return [tuple(h[:3]) for h in s.held]


class GoneMiceTest(TrayInputTest):
    # Pass 2/3: mice that are gone, the menu, folder switches, failure boxes.
    test_idle_installs_nothing = test_tick_installs_untick_removes = None
    test_leftover_early_entry_does_not_keep_the_hook = test_swapped_mouse_swaps_even_if_not_listed = None
    test_device_change_with_nothing_held_does_nothing = test_hook_failure_undoes_raw_and_tells = None
    test_move_after_another_mouse_clicked_updates_last_device = test_raw_device_change_forgets_last_handle = None
    test_injected_moves_stay_fast = None

    def menu(self, app, listed, during=None):
        from src import menu_keep, mice
        seen = {}

        def track(owner, menu, x, y, flags, toggles, on_toggle):
            seen["toggles"] = toggles
            if during:
                during()
            return 0

        def build(listed, *args):
            seen["listed"], seen["args"] = list(listed), args
            return 1
        with mock.patch.object(mice, "list_mice", lambda: listed), mock.patch.object(menu_keep, "track", track), \
                mock.patch.object(mice, "absent_labels",
                                  lambda insts: [(i, "Gone Mouse (Not Connected)") for i in insts]), \
                mock.patch.object(tray, "build_menu", build), \
                mock.patch.object(n.user32, "DestroyMenu", lambda m: 1):
            app._menu()
        return seen

    def test_menu_lists_a_swapped_mouse_that_is_not_connected(self):
        app = self.make_app(inverted=[A], attached=[B])
        seen = self.menu(app, [(B, "Travel Mouse")])
        self.assertEqual(seen["listed"], [(B, "Travel Mouse"), (A, "Gone Mouse (Not Connected)")])
        self.assertEqual(len(seen["toggles"]), 2)            # so it can be unticked
        self.assertTrue(app.hook)
        self.assertFalse(seen["args"][-1])                  # a mouse is attached: no "No Mice" line

    def test_no_attached_mouse_keeps_the_no_mice_line(self):
        app = self.make_app(inverted=[A], attached=[])
        seen = self.menu(app, [])
        self.assertEqual(seen["listed"], [(A, "Gone Mouse (Not Connected)")])
        self.assertIs(seen["args"][-1], True)              # none_attached

    def test_menu_uses_the_last_list_when_it_cant_be_read(self):
        app = self.make_app(inverted=[A])
        self.menu(app, [(A, "Desk Mouse"), (B, "Travel Mouse")])
        seen = self.menu(app, None)
        self.assertEqual(seen["listed"], [(A, "Desk Mouse"), (B, "Travel Mouse")])

    def test_device_change_with_unreadable_list_keeps_holding(self):
        app = self.make_app(inverted=[A])
        app.swapper.held.append([A, LEFT, RIGHT, A])
        with mock.patch.object(n, "attached_ids", lambda: None), mock.patch.object(tray, "send", lambda e: None):
            app._devices_changed()
        self.assertEqual(held(app.swapper), [(A, LEFT, RIGHT)])

    def test_mouse_gone_while_held_releases_after_the_outbox(self):
        app = self.make_app(inverted=[A])
        app.swapper.held.append([A, LEFT, RIGHT, A])
        app.outbox = [(RIGHT, True)]                        # its down, resolved in the hook, not sent yet
        app.swapper.inverted = set()
        sent = []
        with mock.patch.object(tray, "send", sent.extend), mock.patch.object(n, "attached_ids", lambda: {B}):
            app._devices_changed()
        self.assertEqual(sent, [(RIGHT, True), (RIGHT, False)])
        self.assertEqual(app.swapper.held, [])
        self.assertIsNone(app.hook)

    def test_recheck_only_while_held(self):
        app = self.make_app(inverted=[A])
        app.swapper.held.append([A, LEFT, RIGHT, A])
        timers = []
        with mock.patch.object(n.user32, "SetTimer", lambda h, i, ms, f: timers.append(i) or 1), \
                mock.patch.object(tray, "send", lambda e: None):
            app._on_message(app.hwnd, n.WM_DEVICECHANGE, n.DBT_DEVNODES_CHANGED, 0)   # still listed
            self.assertEqual(timers, [tray.RECHECK_TIMER])
            with mock.patch.object(n, "attached_ids", lambda: {B}):
                app._on_message(app.hwnd, n.WM_TIMER, tray.RECHECK_TIMER, 0)
        self.assertEqual(app.swapper.held, [])

    def test_folder_switch_arms(self):
        C = "HID\\MOUSE_C\\1"
        app = self.make_app()
        with mock.patch.object(settings, "load", lambda: ({C}, False)):
            app.folder_changed(True)
        self.assertTrue(app.hook)

    def test_failure_told_once_and_again_after_the_menu(self):
        app = self.make_app(hook_ok=False)
        app.swapper.inverted = {A}
        with mock.patch.object(n.user32, "PostMessageW", self.f.post):
            for _ in range(3):
                app._sync_input()
            self.assertEqual(self.f.posted.count(tray.WM_INPUT_FAILED), 1)
            self.menu(app, [(A, "Desk Mouse")])              # opening the menu retries and may tell again
        self.assertEqual(self.f.posted.count(tray.WM_INPUT_FAILED), 2)

    def test_failure_box_waits_for_the_menu(self):
        app = self.make_app()
        boxes = []
        with mock.patch.object(n.user32, "MessageBoxW", lambda *a: boxes.append(a) or 1):
            app._tracking = True
            app._on_message(app.hwnd, tray.WM_INPUT_FAILED, 5, 0)
            self.assertEqual(boxes, [])
            self.assertEqual(app._owed_box, 5)
            app._tracking = False
        self.assertIn("Open the menu to retry", tray.INPUT_FAILED_TEXT)

    def test_owed_box_posted_after_the_menu(self):
        app = self.make_app()
        posted = []
        with mock.patch.object(n.user32, "PostMessageW", lambda h, m, wp, lp: posted.append((m, wp)) or 1), \
                mock.patch.object(n.user32, "MessageBoxW", lambda *a: self.fail("box over the menu")):
            self.menu(app, [(A, "Desk Mouse")], lambda: app._on_message(app.hwnd, tray.WM_INPUT_FAILED, 6, 0))
        self.assertIn((tray.WM_INPUT_FAILED, 6), posted)
        self.assertIsNone(app._owed_box)

    def test_boxes_never_stack(self):
        app = self.make_app()
        posted, depth = [], [0, 0]

        def box(*a):   # the menu opened from this box's modal loop retried and failed again
            depth[0] += 1
            depth[1] = max(depth)
            if depth[0] == 1:
                app._on_message(app.hwnd, tray.WM_INPUT_FAILED, 7, 0)
            depth[0] -= 1
            return 1
        with mock.patch.object(n.user32, "MessageBoxW", box), \
                mock.patch.object(n.user32, "PostMessageW", lambda h, m, wp, lp: posted.append((m, wp)) or 1):
            app._on_message(app.hwnd, tray.WM_INPUT_FAILED, 5, 0)
        self.assertEqual(depth[1], 1)
        self.assertEqual(posted, [(tray.WM_INPUT_FAILED, 7)])   # shown after the first one closed
        self.assertIsNone(app._owed_box)

    def fake_raw(self, app, events):
        def fake(lp, cmd, rawref, sizeref, hs):
            h, flags = events[lp]
            r = app._raw
            r.header.dwType, r.header.hDevice = 0, h
            r.mouse.usButtonFlags, r.mouse.ulExtraInformation = flags, 0
            return tray.RAW_SIZE
        return mock.patch.object(n.user32, "GetRawInputData", fake)

    def test_failed_move_read_is_retried(self):
        from src import mice
        app = self.make_app(inverted=[A])
        paths = ["", "HID#MOUSE_A#1"]
        with self.fake_raw(app, {1: (9, 0), 2: (9, 0)}), mock.patch.object(mice, "device_path", lambda h: paths.pop(0)):
            app._on_raw(1)                                  # path not readable yet
            app._on_raw(2)                                  # the next move from it reads it again
        self.assertEqual(app.swapper.last_device, A)

    def test_two_buttons_in_one_input_use_the_mouse_before(self):
        app = self.make_app(inverted=[A])
        app.ids[2] = B
        s = app.swapper
        s.last_device = A                                   # swapped A in use
        s.held.append([B, LEFT, LEFT, B])                   # B drags with its left
        t = tray.now_ms()
        s.pending = [(LEFT, False, t), (LEFT, True, t), (RIGHT, True, t)]   # B's left up, A's left (raw lost), B's right
        sent = []
        with self.fake_raw(app, {1: (2, n.RI_MOUSE_LEFT_UP | n.RI_MOUSE_RIGHT_DOWN)}), \
                mock.patch.object(tray, "send", sent.extend):
            app._on_raw(1)                                  # one WM_INPUT: B's left up + right down
        self.assertEqual(sent, [(LEFT, False), (RIGHT, True), (RIGHT, True)])   # A's left guessed as A: right

    def test_failed_device_lookup_not_cached(self):
        app = self.make_app()
        from src import mice
        with mock.patch.object(mice, "device_path", lambda h: ""):
            self.assertIsNone(app._device(9))
        with mock.patch.object(mice, "device_path", lambda h: "HID#MOUSE_A#1"):
            self.assertEqual(app._device(9), A)


class DeviceListTest(unittest.TestCase):
    def test_list_changed_between_calls_is_retried(self):
        calls = []

        def fake(arr, count, size):
            calls.append(arr)
            if arr is None:
                count._obj.value = 1
                return 0
            if len([c for c in calls if c is not None]) == 1:
                return 0xFFFFFFFF                           # ERROR_INSUFFICIENT_BUFFER: a device arrived
            arr[0].hDevice, arr[0].dwType = 7, n.RIM_TYPEMOUSE
            return 1

        with mock.patch.object(n.user32, "GetRawInputDeviceList", fake):
            self.assertEqual(n.mouse_handles(), [7])

    def test_unreadable_list_is_none_not_empty(self):
        with mock.patch.object(n.user32, "GetRawInputDeviceList", lambda arr, count, size: 0xFFFFFFFF):
            self.assertIsNone(n.mouse_handles())
            self.assertIsNone(n.attached_ids())


class UpResolutionTest(unittest.TestCase):
    def test_up_of_an_untouched_down_stays_physical(self):
        s = Swapper()
        s.inverted = {A}
        s.paused = True
        s.hook(LEFT, True, 0)                               # B down while paused: passes through
        s.paused = False
        s.hook(LEFT, True, 0)
        self.assertEqual(s.raw(A, LEFT, True), [(RIGHT, True)])
        s.hook(LEFT, False, 0)
        self.assertEqual(s.raw(B, LEFT, False), [(LEFT, False)])   # B's up: not A's right button
        self.assertEqual(held(s), [(A, LEFT, RIGHT)])

    def test_guessed_down_found_by_the_real_up(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.moved(A)
        s.hook(LEFT, True, 0)
        self.assertEqual(s.expire(200), [(RIGHT, True)])   # no raw input: guessed A
        s.hook(LEFT, False, 300)
        self.assertEqual(s.raw(B, LEFT, False, 300), [(RIGHT, False)])
        self.assertEqual(s.held, [])

    def test_guessed_up_takes_the_guessed_mouses_down(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)                                # A's real down (oldest)
        s.moved(B)
        s.hook(LEFT, True, 0)
        s.expire(200)                                       # B's down: guessed
        s.hook(LEFT, False, 300)
        self.assertEqual(s.expire(500), [(LEFT, False)])   # a guessed up (B): B's guessed down, not A's
        self.assertEqual(held(s), [(A, LEFT, RIGHT)])

    def test_guessed_up_takes_its_mouses_real_down(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(B, LEFT, True)                                # unswapped B drags (oldest)
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)                                # swapped A presses
        s.hook(LEFT, False, 100)                            # A's up, its raw input lost
        self.assertEqual(s.expire(300), [(RIGHT, False)])  # A's right let go, B's drag goes on
        self.assertEqual(held(s), [(B, LEFT, LEFT)])

    def test_guessed_up_of_an_unheld_mouse_takes_the_oldest(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)
        s.hook(LEFT, True, 0)
        s.raw(B, LEFT, True)
        s.moved("HID\\MOUSE_C\\1")
        s.hook(LEFT, False, 100)
        self.assertEqual(s.expire(300), [(RIGHT, False)])
        self.assertEqual(held(s), [(B, LEFT, LEFT)])

    def test_down_again_after_a_lost_up_replaces_the_old_down(self):
        s = Swapper()
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        self.assertEqual(s.raw(A, LEFT, True), [(RIGHT, True)])   # its up gets lost
        s.inverted = set()                                  # unticked meanwhile
        s.hook(LEFT, True, 0)
        self.assertEqual(s.raw(A, LEFT, True), [(RIGHT, False), (LEFT, True)])   # the old right let go first
        s.hook(LEFT, False, 0)
        self.assertEqual(s.raw(A, LEFT, False), [(LEFT, False)])
        self.assertEqual(s.held, [])

    def test_down_again_same_button_sent_once(self):
        s = Swapper()
        s.inverted = {A}
        for _ in range(2):                                  # the first up got lost
            s.hook(LEFT, True, 0)
            self.assertEqual(s.raw(A, LEFT, True), [(RIGHT, True)])
        s.hook(LEFT, False, 0)
        self.assertEqual(s.raw(A, LEFT, False), [(RIGHT, False)])
        self.assertEqual(s.held, [])                        # nothing keeps the hook

    def test_up_of_an_unreadable_device_releases_its_swapped_down(self):
        s = Swapper()
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)
        s.hook(LEFT, False, 0)
        self.assertEqual(s.raw(None, LEFT, False), [(RIGHT, False)])   # device unread: a guess
        self.assertEqual(s.held, [])

    def test_two_guessed_downs_both_released(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.moved(A)
        s.hook(LEFT, True, 0)
        s.expire(200)
        s.moved(B)
        s.hook(LEFT, True, 300)
        s.expire(500)
        self.assertEqual(held(s), [(None, LEFT, RIGHT), (None, LEFT, LEFT)])
        out = []
        for t in (600, 900):
            s.hook(LEFT, False, t)
            out += s.expire(t + 200)
        self.assertEqual(out, [(LEFT, False), (RIGHT, False)])   # B (last seen) first, then A's
        self.assertEqual(s.held, [])

    def test_gone_mouse_guessed_down_is_released(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.moved(A)
        s.hook(LEFT, True, 0)
        s.expire(200)                                       # guessed A
        self.assertEqual(s.release_absent({B}), [(RIGHT, False)])
        self.assertEqual(s.held, [])
        self.assertFalse(s._holds(LEFT))

    def test_gone_mouse_swallowed_up_is_dropped(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(B, LEFT, True)                                # B (unswapped) dragging
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)                                # A holds a swapped left
        s.hook(LEFT, False, 100)                            # A's up swallowed; A disconnects
        self.assertEqual(s.release_absent({B}), [(RIGHT, False)])
        self.assertEqual(s.expire(400), [])                 # nothing left to cut B's drag short
        self.assertEqual(held(s), [(B, LEFT, LEFT)])

    def test_gone_mouse_leaves_another_mouses_pending_up(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)                                # A holds a swapped left
        s.hook(LEFT, True, 0)
        s.raw(B, LEFT, True)                                # B (unswapped) dragging
        s.hook(LEFT, False, 100)                            # B lets go (raw input not here yet); A disconnects
        self.assertEqual(s.release_absent({B}), [(RIGHT, False)])
        self.assertEqual(s.raw(B, LEFT, False, 101), [(LEFT, False)])   # B's up still lets B's left go
        self.assertEqual(s.held, [])

    def test_gone_mouse_up_without_other_holders_stays_physical_for_others(self):
        C = "HID\\MOUSE_C\\1"
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.hook(LEFT, True, 0)
        s.raw(A, LEFT, True)
        s.hook(LEFT, False, 100)                            # someone's up; A disconnects
        self.assertEqual(s.release_absent({B, C}), [(RIGHT, False)])
        self.assertEqual(s.raw(C, LEFT, False, 101), [(LEFT, False)])   # C's own up: its physical left
        self.assertEqual(s.held, [])

    def test_older_pending_uses_the_mouse_before(self):
        s = Swapper(timeout_ms=150)
        s.inverted = {A}
        s.moved(B)                                          # unswapped B was in use
        s.hook(LEFT, True, 0)                               # B's left (hook first)
        s.raw(A, RIGHT, True, 1)                            # swapped A's right arrives raw-first
        out = s.hook(RIGHT, True, 1)[1]
        self.assertEqual(out, [(LEFT, True), (LEFT, True)])  # B's left stays left; A's right becomes left


class FastInputCheckboxTest(unittest.TestCase):
    def test_checkbox_stores_and_applies(self):
        from src import settings_window as sw
        applied, works = [], [True]
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            win = sw.SettingsWindow.show(0, None, lambda on: applied.append(on) or on and works[0])
            try:
                self.assertIn(sw.ID_FAST, sw.IN_BOX)                # in the Advanced box
                self.assertFalse(win.checked(sw.ID_FAST))            # off by default
                for on in (True, False):
                    win._check(sw.ID_FAST, on)                       # as the click leaves it
                    win._on_message(n.WM_COMMAND, sw.ID_FAST, 0)
                    settings.forget()
                    self.assertIs(settings.get("FastInput"), on)
                self.assertEqual(applied, [True, False])
                works[0] = False                                     # (3) the stubs can't be used
                win._check(sw.ID_FAST, True)
                win._on_message(n.WM_COMMAND, sw.ID_FAST, 0)
                self.assertFalse(win.checked(sw.ID_FAST))            # shows what took effect
                settings.forget()
                self.assertIs(settings.get("FastInput"), False)      # and stores it
            finally:
                sw.SettingsWindow.close_open()
                settings.forget()


class StartupCheckboxTest(unittest.TestCase):
    def test_write_failure_unticks_and_tells(self):
        from src import settings_window as sw
        told = []
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}), \
                mock.patch.object(startup, "can_manage", lambda: True), \
                mock.patch.object(startup, "enabled", lambda: False), \
                mock.patch.object(startup, "set_enabled", side_effect=OSError(5, "Access is denied")), \
                mock.patch.object(sw, "message_box", lambda o, t, f: told.append(t)):
            settings.forget()
            win = sw.SettingsWindow.show()
            try:
                win._check(sw.ID_STARTUP, True)             # as the click leaves it
                win._on_message(n.WM_COMMAND, sw.ID_STARTUP, 0)
                self.assertFalse(win.checked(sw.ID_STARTUP))
                self.assertEqual(len(told), 1)
                self.assertIn("Access is denied", told[0])
            finally:
                sw.SettingsWindow.close_open()
                settings.forget()


class TwoMiceAtOnceTest(unittest.TestCase):
    def test_same_button_on_both_mice(self):
        s = Swapper()
        s.inverted = {A}
        out = []
        for dev, down in ((A, True), (B, True), (B, False), (A, False)):
            s.hook(LEFT, down, 0)
            out += s.raw(dev, LEFT, down)
        self.assertEqual(out, [(RIGHT, True), (LEFT, True), (LEFT, False), (RIGHT, False)])
        self.assertEqual(s.held, [])


class IconPixelsTest(unittest.TestCase):
    # The stored icon pixels are exactly what the old pixel-by-pixel drawing made.

    @staticmethod
    def drawn(paused):
        size = 32
        left = (0x9C, 0xA3, 0xAF) if paused else (0x3B, 0x82, 0xF6)
        right = (0x6B, 0x72, 0x80) if paused else (0xF5, 0x9E, 0x0B)
        body, edge = (0xE5, 0xE7, 0xEB), (0x1F, 0x29, 0x37)

        def inside(px, py, x0, y0, x1, y1, r):
            dx = max(x0 + r - px, 0, px - (x1 - r))
            dy = max(y0 + r - py, 0, py - (y1 - r))
            return dx * dx + dy * dy <= r * r

        pixels = bytearray(size * size * 4)
        for y in range(size):
            for x in range(size):
                px, py = x + 0.5, y + 0.5
                if not inside(px, py, 7, 1, 25, 31, 9):
                    continue
                if not inside(px, py, 8.5, 2.5, 23.5, 29.5, 7.5) or 15 <= x <= 16 and y < 13 or y == 12:
                    c = edge
                elif y < 12:
                    c = left if x < 15 else right
                else:
                    c = body
                i = (y * size + x) * 4
                pixels[i:i + 4] = bytes((c[2], c[1], c[0], 255))
        return bytes(pixels)

    def test_same_as_drawn(self):
        import zlib
        for paused in (False, True):
            self.assertEqual(zlib.decompress(tray.ICON_PIXELS[paused]), self.drawn(paused))

    def test_bitmap_failure_raises(self):
        copied = []
        with mock.patch.object(n.gdi32, "CreateDIBSection", lambda *a: 0), \
                mock.patch.object(tray.ctypes, "memmove", lambda *a: copied.append(a)):
            with self.assertRaises(OSError):
                tray.make_icon(False)
        self.assertEqual(copied, [])                        # never copied to a NULL bitmap

    def test_makes_an_icon(self):
        for paused in (False, True):
            icon = tray.make_icon(paused)
            self.assertTrue(icon)
            n.user32.DestroyIcon(icon)


class FakeCfgmgr:
    # devnodes 1.. in names order; only FriendlyName is set; no parents
    def __init__(self, names):
        self.names, self.flags = dict(names), []

    def CM_Locate_DevNodeW(self, node, inst, flags):
        self.flags.append(flags)
        if inst not in self.names:
            return 13                                       # CR_NO_SUCH_DEVNODE
        node._obj.value = list(self.names).index(inst) + 1
        return 0

    def CM_Get_DevNode_PropertyW(self, devinst, key, typ, buf, size, flags):
        if key._obj.pid != 14:
            return 1
        name = list(self.names.values())[devinst - 1]
        ctypes.memmove(buf, ctypes.create_unicode_buffer(name), (len(name) + 1) * 2)
        return 0

    def CM_Get_Parent(self, parent, cur, flags):
        return 1


class MiceNamesTest(unittest.TestCase):
    def test_absent_labels_numbered_from_phantom_nodes(self):
        from src import mice
        C = "HID\\MOUSE_C\\1"
        cfg = FakeCfgmgr({A: "Desk Mouse", B: "Desk Mouse"})
        with mock.patch.object(mice, "cfgmgr32", cfg):
            self.assertEqual(mice.absent_labels([A, B, C]), [
                (A, "Desk Mouse (Not Connected)"), (B, "Desk Mouse 2 (Not Connected)"), (C, "Mouse (Not Connected)")])
        self.assertEqual(cfg.flags, [1, 1, 1])              # CM_LOCATE_DEVNODE_PHANTOM

    def test_describe_attached(self):
        from src import mice
        cfg = FakeCfgmgr({A: "Travel Mouse"})
        with mock.patch.object(mice, "cfgmgr32", cfg):
            self.assertEqual(mice.describe(A), "Travel Mouse")
            self.assertEqual(mice.describe(B), "")
        self.assertEqual(cfg.flags, [0, 0])


@unittest.skipUnless(sys.maxsize > 2 ** 32 and "AMD64" in sys.version, "x64 stubs only")
class ThunkTest(unittest.TestCase):
    # native.thunks: moves skip Python; every other message reaches the Python callbacks unchanged.

    def setUp(self):
        self.calls = []
        self.got = {"ret": 48, "type": 0, "h": 5, "flags": 0}
        self.raw, self.size, self.last = n.RAWINPUT(), ctypes.c_uint(), ctypes.c_void_p(5)
        log = self.calls.append

        def get(hraw, cmd, buf, size, hsize):
            log(("get", hraw, cmd, buf == ctypes.addressof(self.raw), size.contents.value, hsize))
            g = self.got
            self.raw.header.dwType, self.raw.header.hDevice, self.raw.mouse.usButtonFlags = g["type"], g["h"], g["flags"]
            if g["type"] == n.RIM_TYPEKEYBOARD:
                self.raw.keyboard.VKey, self.raw.keyboard.Flags = g.get("vkey", 0), g.get("kflags", 0)
            return g["ret"]

        self.procs = [n.HOOKPROC(lambda c, wp, lp: log(("py", c, wp, lp)) or 7),
                      n.WNDPROC(lambda h, m, wp, lp: log(("proc", h, m, wp, lp)) or 13),
                      ctypes.WINFUNCTYPE(n.LRESULT, ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)(
                          lambda h, c, wp, lp: log(("next", h, c, wp, lp)) or 9),
                      ctypes.WINFUNCTYPE(ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
                                         ctypes.POINTER(ctypes.c_uint), ctypes.c_uint)(get),
                      n.WNDPROC(lambda h, m, wp, lp: log(("dwp", h, m, wp, lp)) or 11),
                      n.HOOKPROC(lambda c, wp, lp: log(("kpy", c, wp, lp)) or 5)]
        hook, proc, nxt, get_, dwp, kpy = self.procs
        self.kpend = ctypes.c_int(0)
        self.hook, self.proc, self.mem, self.khook = n.thunks(hook, proc, self.raw, self.size, self.last, nxt, get_, dwp,
                                                              khook=kpy, kpend=self.kpend)
        self.addCleanup(n.free_thunks, self.mem)
        self.ll = (ctypes.c_uint32 * 6)()   # MSLLHOOKSTRUCT (flags at 12) / KBDLLHOOKSTRUCT (vkCode 0, flags 8)
        self.lp = ctypes.addressof(self.ll)

    def get_call(self, lp=0x4444):
        return ("get", lp, n.RID_INPUT, True, ctypes.sizeof(n.RAWINPUT), ctypes.sizeof(n.RAWINPUTHEADER))

    def take(self):
        calls, self.calls[:] = list(self.calls), []
        return calls

    TAKEN = (n.WM_LBUTTONDOWN, n.WM_LBUTTONUP, n.WM_RBUTTONDOWN, n.WM_RBUTTONUP, n.WM_MOUSEWHEEL, n.WM_XBUTTONDOWN,
             n.WM_XBUTTONUP, n.WM_MOUSEHWHEEL)   # (STUB_ALL, as built by default)
    OTHERS = (0x200, 0x203, 0x206, 0x207, 0x208, 0x209, 0x20D, 0x1FF, 0x214, 0x20F, 0x220, 0x221, 0x0, 0xFFFFFFFF,
              0x7FFFFFFF)   # (moves, double clicks, middle, tilt, out of range)

    def test_hook_moves_go_straight_on(self):
        lp = self.lp
        for wp in self.OTHERS:
            self.assertEqual(self.hook(-1, wp, 0x123456789ABC), 9, hex(wp))   # (lParam never read)
            self.assertEqual(self.take(), [("next", None, -1, wp, 0x123456789ABC)], hex(wp))
            self.assertEqual(self.hook(0, wp, lp), 9, hex(wp))
            self.assertEqual(self.take(), [("next", None, 0, wp, lp)], hex(wp))
        for wp in self.TAKEN:   # (buttons, the wheel, Back / Forward, the tilt reach Python with nCode 0, not injected)
            self.assertEqual(self.hook(0, wp, lp), 7)
            self.assertEqual(self.take(), [("py", 0, wp, lp)])
        self.assertEqual(n.STUB_ALL, sum(map(n.stub_bit, self.TAKEN)))

    def test_hook_injected_and_other_codes_go_straight_on(self):
        # what Python would only pass on: injected events (our own resent clicks / notches, other software's) and
        # nCode != 0 (lParam not read then)
        lp = self.lp
        for flags in (n.LLMHF_INJECTED, n.LLMHF_LOWER_IL_INJECTED, 3, 3 | 0x10):
            self.ll[3] = flags
            for wp in self.TAKEN:
                self.assertEqual(self.hook(0, wp, lp), 9, (flags, hex(wp)))
                self.assertEqual(self.take(), [("next", None, 0, wp, lp)])
        self.ll[3] = 0x10   # (other flag bits: still Python)
        self.assertEqual(self.hook(0, n.WM_LBUTTONDOWN, lp), 7)
        for code in (1, -1):
            for wp in self.TAKEN:
                self.assertEqual(self.hook(code, wp, 0x123456789ABC), 9)
                self.assertEqual(self.take()[-1], ("next", None, code, wp, 0x123456789ABC))

    def test_keyboard_hook_stub(self):
        # Swipe Up / Down: Win, Tab and D (nCode 0, not injected) reach Python; any key while keys wait; the rest
        # goes straight on
        kb, lp, kh = self.ll, self.lp, self.khook
        for vk in (0x5B, 0x5C, 0x09, 0x44):
            kb[0] = vk
            for wp in (0x100, 0x101, 0x104, 0x105):
                self.assertEqual(kh(0, wp, lp), 5)
                self.assertEqual(self.take(), [("kpy", 0, wp, lp)])
        for vk in (0x41, 0x5A, 0x5D, 0x08, 0x0A, 0x43, 0x45, 0xE8, 0x15B, 0x10009):
            kb[0] = vk
            self.assertEqual(kh(0, 0x100, lp), 9, hex(vk))
            self.assertEqual(self.take(), [("next", None, 0, 0x100, lp)])
        self.kpend.value = 1   # (keys waiting: every key, in order)
        self.assertEqual(kh(0, 0x101, lp), 5)
        self.assertEqual(self.take(), [("kpy", 0, 0x101, lp)])
        kb[0] = 0x5B
        for flags in (n.LLKHF_INJECTED, n.LLKHF_LOWER_IL_INJECTED, 0x12 | 0x81):
            kb[2] = flags
            self.assertEqual(kh(0, 0x100, lp), 9, flags)
            self.assertEqual(self.take(), [("next", None, 0, 0x100, lp)])
        kb[2] = n.LLKHF_EXTENDED | n.LLKHF_UP   # (other flags: still Python)
        self.assertEqual(kh(0, 0x101, lp), 5)
        for code in (1, -1):
            self.assertEqual(kh(code, 0x100, 0x123456789ABC), 9)
        self.assertEqual(self.take()[-2:], [("next", None, 1, 0x100, 0x123456789ABC),
                                            ("next", None, -1, 0x100, 0x123456789ABC)])

    def test_hook_mask(self):
        # stub_mask: exactly the messages whose bit is set reach Python, the others go straight on; the page RX again
        lp = self.lp
        for taken in ((), (n.WM_MOUSEWHEEL,), (n.WM_XBUTTONDOWN, n.WM_XBUTTONUP), (n.WM_MOUSEHWHEEL,),
                      (n.WM_LBUTTONDOWN, n.WM_LBUTTONUP, n.WM_RBUTTONDOWN, n.WM_RBUTTONUP), self.TAKEN):
            self.assertTrue(n.stub_mask(self.mem, sum(map(n.stub_bit, taken))))
            for wp in self.TAKEN + self.OTHERS[:10]:
                py = wp in taken
                self.assertEqual(self.hook(0, wp, lp), 7 if py else 9, (taken, hex(wp)))
                self.assertEqual(self.take(), [("py", 0, wp, lp) if py else ("next", None, 0, wp, lp)], (taken, wp))
        mbi = (ctypes.c_byte * 48)()
        k = ctypes.WinDLL("kernel32")
        k.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        k.VirtualQuery(self.mem, mbi, 48)
        self.assertEqual(int.from_bytes(bytes(mbi)[36:40], "little"), 0x20)   # PAGE_EXECUTE_READ again
        with mock.patch.object(n.kernel32, "VirtualProtect", lambda *a: 0):
            self.assertFalse(n.stub_mask(self.mem, 0))                   # (couldn't: unchanged)
        self.assertEqual(self.hook(0, n.WM_MOUSEWHEEL, lp), 7)

    def test_built_with_a_mask(self):
        hook, _proc, mem, khook = n.thunks(*self.procs[:2], self.raw, self.size, self.last, *self.procs[2:4],
                                           self.procs[4], mask=n.stub_bit(n.WM_XBUTTONUP))
        self.addCleanup(n.free_thunks, mem)
        lp = self.lp
        self.assertEqual(hook(0, n.WM_XBUTTONUP, lp), 7)
        self.assertEqual(hook(0, n.WM_LBUTTONDOWN, lp), 9)
        self.assertEqual(self.take(), [("py", 0, n.WM_XBUTTONUP, lp), ("next", None, 0, n.WM_LBUTTONDOWN, lp)])
        self.ll[0] = 0x5B   # (no keyboard hook given: the keyboard stub only passes keys on)
        self.assertEqual(khook(0, 0x100, lp), 9)
        self.assertEqual(self.take(), [("next", None, 0, 0x100, lp)])

    def test_wndproc_known_move_skips_python(self):
        for flags in (0, 0x10, 0x400, 0x10 | 0x400 | 0x800):   # (move, middle down, wheel: no L/R flag)
            self.got["flags"] = flags
            self.assertEqual(self.proc(0x77, n.WM_INPUT, 1, 0x4444), 11, flags)
            self.assertEqual(self.take(), [self.get_call(), ("dwp", 0x77, n.WM_INPUT, 1, 0x4444)], flags)

    def test_wndproc_everything_else_reaches_python(self):
        self.assertEqual(self.proc(0x77, n.WM_CLOSE, 3, -2), 13)
        self.assertEqual(self.take(), [("proc", 0x77, n.WM_CLOSE, 3, -2)])
        cases = [{"h": 6}, {"flags": n.RI_MOUSE_LEFT_DOWN}, {"flags": n.RI_MOUSE_RIGHT_UP}, {"ret": 0},
                 {"ret": 0xFFFFFFFF}, {"type": 2}, {"type": 3}, {"flags": n.RI_MOUSE_LEFT_UP | 0x400},
                 {"flags": n.RI_MOUSE_BUTTON_4_DOWN}, {"flags": n.RI_MOUSE_BUTTON_4_UP},
                 {"flags": n.RI_MOUSE_BUTTON_5_DOWN}, {"flags": n.RI_MOUSE_BUTTON_5_UP | 0x400}]
        for change in cases:
            self.got.update(change)
            self.assertEqual(self.proc(0x77, n.WM_INPUT, 0, 0x4444), 13, change)
            self.assertEqual(self.take(), [self.get_call(), ("proc", 0x77, n.WM_INPUT, 0, 0x4444)], change)
            self.got.update(ret=48, type=0, h=5, flags=0)
        self.got["h"] = 0   # (6) hDevice 0 (injected) moves: DefWindowProcW whatever the last handle is
        for last in (None, 5):
            self.last.value = last
            self.assertEqual(self.proc(0x77, n.WM_INPUT, 0, 0x4444), 11, last)
            self.assertEqual(self.take(), [self.get_call(), ("dwp", 0x77, n.WM_INPUT, 0, 0x4444)], last)
        self.got["flags"] = n.RI_MOUSE_LEFT_DOWN   # (its buttons still reach Python)
        self.assertEqual(self.proc(0x77, n.WM_INPUT, 0, 0x4444), 13)
        self.assertEqual(self.take(), [self.get_call(), ("proc", 0x77, n.WM_INPUT, 0, 0x4444)])

    def test_wndproc_keyboard(self):
        # (Swipe Up / Down) a keyboard's raw input reaches Python only for a Win down (it names the Win's keyboard)
        self.got.update(type=n.RIM_TYPEKEYBOARD, h=7, flags=0)
        for vkey, kflags, py in ((0x5B, 0, True), (0x5C, 0, True), (0x5B, 2, True), (0x5B, n.RI_KEY_BREAK, False),
                                 (0x5C, 3, False), (0x5A, 0, False), (0x5D, 0, False), (0x09, 0, False),
                                 (0x44, 0, False), (0, 0, False), (0xFF, 0, False)):
            self.got.update(vkey=vkey, kflags=kflags)
            self.assertEqual(self.proc(0x77, n.WM_INPUT, 0, 0x4444), 13 if py else 11, (vkey, kflags))
            self.assertEqual(self.take(), [self.get_call(), ("proc" if py else "dwp", 0x77, n.WM_INPUT, 0, 0x4444)])
        self.got.update(vkey=0x5B, kflags=0, ret=0)   # (unreadable: Python)
        self.assertEqual(self.proc(0x77, n.WM_INPUT, 0, 0x4444), 13)

    def unwind(self, pc):
        # RtlVirtualUnwind as an exception or a debugger does, on a fake stack: the caller is 0x1111 at [rsp]
        # (no frame yet / any more) or 0x2222 at [rsp + 0x48] (inside the WndProc stub's frame)
        k = ctypes.WinDLL("kernel32")
        k.RtlLookupFunctionEntry.restype = ctypes.c_void_p
        k.RtlLookupFunctionEntry.argtypes = [ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64), ctypes.c_void_p]
        k.RtlVirtualUnwind.restype = ctypes.c_void_p
        k.RtlVirtualUnwind.argtypes = [ctypes.c_uint32, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(ctypes.c_uint64), ctypes.c_void_p]
        stack = (ctypes.c_uint64 * 16)()
        stack[0], stack[9] = 0x1111, 0x2222
        base = ctypes.c_uint64()
        entry = k.RtlLookupFunctionEntry(pc, ctypes.byref(base), None)
        if not entry:
            return stack[0]   # (no entry = leaf: the return address is at [rsp])
        store = ctypes.create_string_buffer(1232 + 16)   # CONTEXT (16-aligned): Rsp at 0x98, Rip at 0xF8
        ctx = (ctypes.addressof(store) + 15) & ~15
        ctypes.c_uint64.from_address(ctx + 0x98).value = ctypes.addressof(stack)
        ctypes.c_uint64.from_address(ctx + 0xF8).value = pc
        k.RtlVirtualUnwind(0, base.value, pc, entry, ctx, ctypes.byref(ctypes.c_void_p()),
                           ctypes.byref(ctypes.c_uint64()), None)
        return ctypes.c_uint64.from_address(ctx + 0xF8).value

    def test_wndproc_frame_unwinds(self):
        for off, caller in ((0, 0x1111), (80, 0x1111), (100, 0x1111), (104, 0x2222), (180, 0x2222), (230, 0x2222),
                            (277, 0x2222), (307, 0x2222), (311, 0x1111), (336, 0x1111), (408, 0x1111)):
            self.assertEqual(self.unwind(self.mem + off), caller, off)   # (180: return address of GetRawInputData)
        self.assertEqual(n.WNDPROC_AT, 80)

    def test_protect_failure_frees_the_memory(self):
        freed, real = [], n.kernel32.VirtualFree
        with mock.patch.object(n.kernel32, "VirtualProtect", lambda *a: 0), \
                mock.patch.object(n.kernel32, "VirtualFree", lambda *a: freed.append(a) or real(*a)):
            self.assertIsNone(n.thunks(*self.procs[:2], self.raw, self.size, self.last))
        self.assertEqual(len(freed), 1)
        self.assertEqual(freed[0][1:], (0, 0x8000))

    def test_function_table_failure_frees_the_memory(self):
        # (7) VirtualProtect works, RtlAddFunctionTable fails: None, the page released once
        freed, real = [], n.kernel32.VirtualFree
        with mock.patch.object(n.kernel32, "RtlAddFunctionTable", lambda *a: 0), \
                mock.patch.object(n.kernel32, "VirtualFree", lambda *a: freed.append(a) or real(*a)):
            self.assertIsNone(n.thunks(*self.procs[:2], self.raw, self.size, self.last))
        self.assertEqual(len(freed), 1)
        self.assertEqual(freed[0][1:], (0, 0x8000))

    def test_fast_input_switches_at_once(self):
        u = ctypes.WinDLL("user32")
        u.GetWindowLongPtrW.restype = ctypes.c_void_p
        u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        hooked, unhooked = [], []
        addr = lambda f: ctypes.cast(f, ctypes.c_void_p).value  # noqa: E731
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}), \
                mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1), \
                mock.patch.object(n.user32, "SetWindowsHookExW", lambda k, p, h, t: hooked.append(addr(p)) or 4242), \
                mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: unhooked.append(h) or 1), \
                mock.patch.object(n.user32, "RegisterRawInputDevices", lambda *a: 1), \
                mock.patch.object(startup, "refresh", lambda: None):
            settings.forget()
            settings.save({A}, False)
            settings.forget()
            app = tray.TrayApp()
            try:
                py_hook, py_proc = map(addr, app._py)
                self.assertIsNone(app._fast)                          # off by default: nothing built
                self.assertEqual(hooked, [py_hook])
                self.assertEqual(u.GetWindowLongPtrW(app.hwnd, n.GWLP_WNDPROC), py_proc)
                app.set_fast(True)
                mem = app._fast[2]
                self.assertEqual(hooked, [py_hook, mem])                # hook re-installed with the stub
                self.assertEqual(unhooked, [4242])
                self.assertEqual(u.GetWindowLongPtrW(app.hwnd, n.GWLP_WNDPROC), mem + n.WNDPROC_AT)
                app._lh.value = app._last_h = 5
                u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
                u.SendMessageW.restype = ctypes.c_ssize_t
                with mock.patch.object(app, "_on_raw", lambda lp: self.calls.append(lp)):
                    u.SendMessageW(app.hwnd, n.WM_INPUT, 0, 0)   # (unreadable handle: through Python)
                self.assertEqual(self.calls, [0])
                app.set_fast(False)
                self.assertEqual(hooked, [py_hook, mem, py_hook])
                self.assertEqual(u.GetWindowLongPtrW(app.hwnd, n.GWLP_WNDPROC), py_proc)
                app.set_fast(True)
                self.assertEqual(app._fast[2], mem)                     # built once
                self.assertEqual(hooked[-1], mem)
            finally:
                with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None), \
                        mock.patch.object(n.user32, "SendInput", lambda *a: 0):
                    n.user32.DestroyWindow(app.hwnd)
                n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
                n.user32.UnregisterClassW(tray.CLASS, app.hinst)
                settings.forget()
        self.assertIs(app._fast, False)                                 # freed at exit
        self.assertIs(app._hookproc, app._py[0])


class NoDeviceButtonTest(unittest.TestCase):
    # (user) button raw input with no device (hDevice 0: other software's injected clicks) never matches a
    # pending click and never enters `early`; such a physical click resolves via the expire fallback.
    make_app = TrayInputTest.make_app
    tearDown = TrayInputTest.tearDown
    fast = False

    def raw(self, app, h, flags):
        sent = []

        def fake(lp, cmd, rawref, sizeref, hs):
            r = app._raw
            r.header.dwType, r.header.hDevice = 0, h
            r.mouse.usButtonFlags, r.mouse.ulExtraInformation = flags, 0
            return tray.RAW_SIZE
        with mock.patch.object(n.user32, "GetRawInputData", fake), mock.patch.object(tray, "send", sent.extend):
            if self.fast:   # through the WndProc stub (its own read of handle 1 fails: Python reads it again)
                u = ctypes.WinDLL("user32")
                u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
                u.SendMessageW.restype = ctypes.c_ssize_t
                self.assertEqual(window_proc(app.hwnd), app._fast[2] + n.WNDPROC_AT)
                u.SendMessageW(app.hwnd, n.WM_INPUT, 0, 1)
            else:
                app._on_message(app.hwnd, n.WM_INPUT, 0, 1)
        return sent

    def app_with_a(self):
        app = self.make_app(inverted=[A], fast=self.fast)
        app.ids[1] = A
        return app

    def test_injected_raw_does_not_take_the_pending_match(self):
        # (a) a physical left down pending + an injected left down raw: still pending; its own raw resolves it
        app = self.app_with_a()
        s = app.swapper
        s.hook(LEFT, True, tray.now_ms())
        self.assertEqual(self.raw(app, 0, n.RI_MOUSE_LEFT_DOWN), [])
        self.assertEqual(len(s.pending), 1)
        self.assertEqual(self.raw(app, 1, n.RI_MOUSE_LEFT_DOWN), [(RIGHT, True)])   # A is swapped
        self.assertEqual(s.pending, [])
        self.assertEqual(held(s), [(A, LEFT, RIGHT)])

    def test_injected_raw_alone_leaves_no_early(self):
        # (b) no early entry: the next physical click's hook waits for its own raw input
        app = self.app_with_a()
        s = app.swapper
        self.assertEqual(self.raw(app, 0, n.RI_MOUSE_LEFT_DOWN | n.RI_MOUSE_RIGHT_UP), [])
        self.assertEqual(s.early, [])
        self.assertEqual(s.hook(LEFT, True, tray.now_ms()), (True, []))
        self.assertEqual(len(s.pending), 1)

    def test_click_without_device_expires_with_the_last_device(self):
        # (c) a physical click whose raw input has no device: resolved by the 150 ms fallback, device seen last
        app = self.app_with_a()
        s = app.swapper
        s.last_device = A
        t = tray.now_ms()
        s.hook(LEFT, True, t)
        self.assertEqual(self.raw(app, 0, n.RI_MOUSE_LEFT_DOWN), [])
        sent = []
        with mock.patch.object(tray, "send", sent.extend), mock.patch.object(tray, "now_ms", lambda: t + 149):
            app._on_timer()
        self.assertEqual(sent, [])                          # not yet
        with mock.patch.object(tray, "send", sent.extend), mock.patch.object(tray, "now_ms", lambda: t + 150):
            app._on_timer()
        self.assertEqual(sent, [(RIGHT, True)])
        self.assertEqual(s.pending, [])


@unittest.skipUnless(X64, "x64 stubs only")
class NoDeviceButtonFastTest(NoDeviceButtonTest):
    # The same with FastInput on: hDevice-0 buttons go from the stub to Python, which ignores them.
    fast = True


@unittest.skipUnless(X64, "x64 stubs only")
class FastSwitchTest(unittest.TestCase):
    make_app = TrayInputTest.make_app
    tearDown = TrayInputTest.tearDown

    def raw_event(self, app, h, flags):
        def fake(lp, cmd, rawref, sizeref, hs):
            r = app._raw
            r.header.dwType, r.header.hDevice = 0, h
            r.mouse.usButtonFlags, r.mouse.ulExtraInformation = flags, 0
            return tray.RAW_SIZE
        with mock.patch.object(n.user32, "GetRawInputData", fake), mock.patch.object(n.user32, "SendInput", lambda *a: 0):
            app._on_raw(1)

    def test_switch_waits_for_the_click_in_progress(self):
        # (5) FastInput toggled while a button is held: switched after its up, not mid-click
        app = self.make_app(inverted=[A])
        app.ids[1] = A
        py_hook, py_proc = map(addr, app._py)
        app.swapper.hook(LEFT, True, tray.now_ms())
        self.raw_event(app, 1, n.RI_MOUSE_LEFT_DOWN)              # held
        self.assertTrue(app.swapper.held)
        fast = app.set_fast(True)
        self.assertEqual(self.f.procs, [py_hook])                  # not re-hooked yet
        self.assertEqual(window_proc(app.hwnd), py_proc)
        self.assertIs(fast, True)                                  # (in use once the click is done)
        app.swapper.hook(LEFT, False, tray.now_ms())
        self.raw_event(app, 1, n.RI_MOUSE_LEFT_UP)                # the up: idle again
        self.assertFalse(app.swapper.held)
        mem = app._fast[2]
        self.assertEqual(self.f.procs, [py_hook, mem])             # switched now
        self.assertEqual(self.f.unhooked, [4242])
        self.assertEqual(window_proc(app.hwnd), mem + n.WNDPROC_AT)
        self.assertIsNone(app._fast_due)

    def test_unrestored_window_proc_keeps_the_stubs(self):
        # (4) SetWindowLongPtrW failing at exit: the stub page is not freed under the window
        app = self.make_app(fast=True)
        mem = app._fast[2]
        self.assertEqual(window_proc(app.hwnd), mem + n.WNDPROC_AT)
        freed = []
        with mock.patch.object(n.user32, "SetWindowLongPtrW", lambda *a: 0), \
                mock.patch.object(n, "free_thunks", freed.append):
            app._free_fast()
        self.assertEqual(freed, [])
        self.assertIs(app._fast, False)
        with mock.patch.object(n, "free_thunks", freed.append):   # (restored: freed)
            app._fast = (None, None, mem)
            app._hookproc = None
            app._free_fast()
        self.assertEqual(freed, [mem])

    def test_folder_with_fast_input_switches_to_the_stubs(self):
        # (8) a folder switch to settings with FastInput on: stubs built, window proc and hook switched, box ticked
        from src import settings_window as sw
        app = self.make_app(inverted=[A])
        win = sw.SettingsWindow.show(0, app.folder_changed, app.set_fast)
        try:
            self.assertFalse(win.checked(sw.ID_FAST))
            settings.set("FastInput", True)                        # (the new folder's settings)
            app.folder_changed(True)
            mem = app._fast[2]
            self.assertEqual(window_proc(app.hwnd), mem + n.WNDPROC_AT)
            self.assertEqual(self.f.procs[-1], mem)
            self.assertEqual(self.f.unhooked, [4242])
            win.refresh_options()
            self.assertTrue(win.checked(sw.ID_FAST))
        finally:
            sw.SettingsWindow.close_open()


class NativeHelpersTest(unittest.TestCase):
    def test_guid_matches_uuid(self):
        text = "540b947e-8b40-45bc-a8a2-6a0b894cbda2"
        self.assertEqual(bytes(n.guid(text)), uuid.UUID(text).bytes_le)

    def test_instance_id(self):
        self.assertEqual(n.instance_id("\\\\?\\HID#VID_AAAA&PID_0001#7&ab&0&0000#{378de44c-56ef-11d1-bc8c-00a0c91405dd}"),
                         "HID\\VID_AAAA&PID_0001\\7&AB&0&0000")
        self.assertEqual(n.instance_id("HID#X#Y"), "HID\\X\\Y")


if __name__ == "__main__":
    unittest.main()


class InvertClicksSwapperTest(unittest.TestCase):
    # (user's: "Add a settings option to invert mouse clicks; so you setup swipes without inverting the mouse click")
    def swapper(self, clicks):
        s = Swapper()
        s.inverted, s.clicks, s.keys = {A}, clicks, {BACK: (0x11, 0x25)}
        return s

    def test_off_a_checked_mouse_s_clicks_pass_untouched(self):
        s = self.swapper(False)
        self.assertFalse(s.active)
        self.assertTrue(s.picked)
        s.raw(A, LEFT, True, 0)
        self.assertEqual(s.hook(LEFT, True, 1), (False, []), "not even taken")
        s.raw(A, LEFT, False, 2)
        self.assertEqual(s.hook(LEFT, False, 3), (False, []))
        on = self.swapper(True)
        on.raw(A, LEFT, True, 0)
        self.assertEqual(on.hook(LEFT, True, 1), (True, [(RIGHT, True)]), "on (the default): swapped as before")

    def test_off_back_still_presses_its_keys(self):
        results = []
        for clicks in (True, False):
            s = self.swapper(clicks)
            self.assertTrue(s.side_active)
            s.raw(A, BACK, True, 0)
            results.append(s.hook(BACK, True, 1))
        self.assertEqual(results[1], results[0])
        self.assertTrue(results[1][0])
        self.assertEqual(results[1][1], [((0x11, 0x25), True)])

    def test_turned_off_mid_click_its_up_lets_go_what_its_down_pressed(self):
        s = self.swapper(True)
        s.raw(A, LEFT, True, 0)
        self.assertEqual(s.hook(LEFT, True, 1), (True, [(RIGHT, True)]))
        s.clicks = False
        s.raw(A, LEFT, False, 2)
        self.assertEqual(s.hook(LEFT, False, 3), (True, [(RIGHT, False)]))


class InvertClicksTrayTest(unittest.TestCase):
    make_app, tearDown = TrayInputTest.make_app, TrayInputTest.tearDown   # (not TrayInputTest's tests again)

    def test_off_the_hook_is_there_only_for_what_still_has_work(self):
        app = self.make_app(inverted=[A])
        self.assertTrue(app.swapper.clicks, "on by default")
        self.assertEqual(app._want, (True, False, False, False))
        self.assertIs(app.set_clicks(False), False)
        settings.forget()
        self.assertIs(settings.get("InvertClicks"), False, "stored")
        self.assertIsNone(app.hook, "a checked mouse with nothing to remap: no hook at all")
        app.set_keys(BACK, (0x11, 0x25))
        self.assertTrue(app.hook)
        self.assertEqual(app._want, (False, False, True, False), "Back / Forward only: clicks never taken")
        self.assertFalse(app._resync)
        self.assertIs(app.set_clicks(True), True)
        self.assertEqual(app._want, (True, False, True, False))

    def test_a_start_reads_it_and_a_folder_switch_too(self):
        app = self.make_app(inverted=[A], clicks=False)
        self.assertIs(app.swapper.clicks, False)
        self.assertIsNone(app.hook)
        app._reload(({A}, False), set(), {}, True)   # (another settings folder's: on)
        self.assertIs(app.swapper.clicks, True)
        self.assertTrue(app.hook)


class InvertClicksCheckboxTest(unittest.TestCase):
    def test_checkbox_shows_and_sets_it(self):
        from src import settings_window as sw
        told = []
        app = mock.Mock(spec=["set_clicks"])
        app.set_clicks.side_effect = lambda on: told.append(on) or on
        rect = ctypes.wintypes.RECT()
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            win = sw.SettingsWindow.show(0, None, None, app)
            try:
                def top(cid):
                    ctypes.windll.user32.GetWindowRect(win.controls[cid], ctypes.byref(rect))
                    return rect.top
                self.assertNotIn(sw.ID_CLICKS, sw.IN_BOX)
                self.assertTrue(top(sw.ID_START_MENU) < top(sw.ID_CLICKS) < top(sw.ID_RULE_ADVANCED),
                                "the third option row, above the line")
                self.assertTrue(win.checked(sw.ID_CLICKS), "on by default")
                win._check(sw.ID_CLICKS, False)                      # as the click leaves it
                win._on_message(n.WM_COMMAND, sw.ID_CLICKS, 0)
                self.assertEqual(told, [False])
                self.assertFalse(win.checked(sw.ID_CLICKS))
            finally:
                sw.SettingsWindow.close_open()
                settings.forget()
