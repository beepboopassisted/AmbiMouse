import ctypes
import os
import sys
import time
from ctypes import wintypes as w

from . import console, datafolder, settings, startup
from . import native as n
from .swapper import LEFT, RIGHT, WHEEL, Swapper

_sw = None   # the settings_window module, loaded when Settings first opens


def _settings_window():
    global _sw
    if _sw is None:
        from . import settings_window as _sw_mod
        _sw = _sw_mod
    return _sw

CLASS = "AmbiMouse.Main"
ICLASS = "AmbiMouse.Input"          # the input thread's window: raw input, timers, the hook's WM_SEND
MUTEX = "AmbiMouse_SingleInstance"
MARK = 0xA3B1A3B1                   # dwExtraInfo of our own SendInput events (raw input keeps 32 bits)
WM_TRAY = n.WM_APP + 1
WM_SEND = n.WM_APP + 2              # the hook resolved events (given to the Sender, or sent from the window)
WM_UNREACHABLE = n.WM_APP + 3       # the chosen settings folder can't be reached: told once after start
WM_INPUT_FAILED = n.WM_APP + 4      # the hook or raw input couldn't be set up (wParam = error): told
WM_TEST_COMMAND = n.WM_APP + 5      # test mode only: a menu command by ID (wParam), as if picked in the tray menu
WM_UPDATE_FAILED = n.WM_APP + 6     # the last Update Now failed: told once after start
WM_CALL = n.WM_APP + 7              # (sent to the input window) run TrayApp._call on the input thread
WM_LOOP = n.WM_APP + 8              # (posted to the input window) its message loop changes (Machine-code Input)
WM_CONSOLE_CLOSED = n.WM_APP + 9    # (posted by the console's watcher thread) Show Console closed from its own window
UPDATE_NOTE = os.path.join(".update", "updateFailed.txt")   # (in the data folder: selfupdate.STAGE)
UPDATE_FAILED_TEXT = "The last update failed: {0}"
UPDATE_KEPT_TEXT = "Files that couldn't be put back are in:\n{0}"
UPDATE_LOG_TEXT = "The update's log:\n{0}"   # (user's: to debug a failed update)
INPUT_FAILED_TEXT = "AmbiMouse can't swap buttons right now (error {0}). Open the menu to retry."
UNREACHABLE_TEXT = "The settings folder can't be found:\n{0}\n\nThe default folder is used for now."
EXPIRE_TIMER = 1
RECHECK_TIMER, RECHECK_MS = 2, 1000   # held buttons of a gone mouse checked again after a device change
EXPIRE_TICK_MS = 50
ID_PAUSE, ID_SETTINGS, ID_EXIT, ID_MOUSE = 1, 2, 3, 1000

HOOK_MSGS = {n.WM_LBUTTONDOWN: (LEFT, True), n.WM_LBUTTONUP: (LEFT, False),
             n.WM_RBUTTONDOWN: (RIGHT, True), n.WM_RBUTTONUP: (RIGHT, False), n.WM_MOUSEWHEEL: (WHEEL, None)}
RAW_FLAGS = ((n.RI_MOUSE_LEFT_DOWN, LEFT, True), (n.RI_MOUSE_LEFT_UP, LEFT, False),
             (n.RI_MOUSE_RIGHT_DOWN, RIGHT, True), (n.RI_MOUSE_RIGHT_UP, RIGHT, False))
RAW_SIZE = ctypes.sizeof(n.RAWINPUT)
SEND_FLAGS = {(LEFT, True): n.MOUSEEVENTF_LEFTDOWN, (LEFT, False): n.MOUSEEVENTF_LEFTUP,
              (RIGHT, True): n.MOUSEEVENTF_RIGHTDOWN, (RIGHT, False): n.MOUSEEVENTF_RIGHTUP}


def now_ms():
    return time.monotonic() * 1000.0


sender = None   # the Sender while the app runs (main); None = sent at once on the calling thread (tests)


def send(events):
    if sender is not None:
        sender.put(events)
    else:
        send_input(events)


class Sender:
    # SendInput on its own thread: SendInput returns only once Windows has run the event through every low-level
    # hook, ours too, so the hook's thread never waits in it (it stalled the hook and the window: lagging scrolls,
    # clicks held for seconds). One queue: events go out in the order they were resolved. Started on first use
    def __init__(self):
        import _thread
        self._thread = _thread
        self._lock = _thread.allocate_lock()
        self._wake = _thread.allocate_lock()   # held while the thread may wait; released once per wait
        self._wake.acquire()
        self._done = None      # held while the thread runs
        self.count = 0         # events given and not yet through SendInput (0: a click can pass untouched)
        self._queue = []
        self._waiting = False
        self._closed = False

    def put(self, events):
        if not events:
            return
        with self._lock:
            if not self._closed:
                self._queue += events
                self.count += len(events)
                if self._done is None:
                    self._done = self._thread.allocate_lock()
                    self._done.acquire()
                    self._thread.start_new_thread(self._run, ())
                elif self._waiting:
                    self._waiting = False
                    self._wake.release()
                return
        send_input(events)   # (closed: nobody left to send them)

    def close(self, timeout=2.0):
        # what is queued still goes out (held buttons let go before the process ends)
        with self._lock:
            self._closed = True
            done = self._done
            if self._waiting:
                self._waiting = False
                self._wake.release()
        if done is not None and done.acquire(timeout=timeout):
            done.release()

    def _run(self):
        try:
            try:
                n.kernel32.SetThreadPriority(n.kernel32.GetCurrentThread(), n.THREAD_PRIORITY_HIGHEST)
            except Exception:
                pass
            lock = self._lock
            while True:
                with lock:
                    batch, self._queue = self._queue, []
                    if not batch:
                        if self._closed:
                            return
                        self._waiting = True
                if batch:
                    try:
                        send_input(batch)
                    except Exception:   # (never fatal: the next events still go out)
                        pass
                    with lock:   # (SendInput returned: they went through the hooks, ahead of what comes next)
                        self.count -= len(batch)
                else:
                    self._wake.acquire()
        finally:
            self._done.release()


def send_input(events):
    if not events:
        return
    arr = (n.INPUT * len(events))()
    for i, key in enumerate(events):
        arr[i].type = n.INPUT_MOUSE
        if key[0] == WHEEL:   # (WHEEL, delta)
            arr[i].mi.dwFlags = n.MOUSEEVENTF_WHEEL
            arr[i].mi.mouseData = key[1] & 0xFFFFFFFF
        else:
            arr[i].mi.dwFlags = SEND_FLAGS[key]
        arr[i].mi.dwExtraInfo = MARK
    n.user32.SendInput(len(events), arr, ctypes.sizeof(n.INPUT))


# 32x32 BGRA: mouse, blue left button, orange right (gray when paused); zlib-compressed
ICON_PIXELS = {False: b'x\xdac`\x18z\xc0\\S\xfe?6<P\xf6\xd2\xc3\x1d0\xb3\xbf5Y\xc31L\x8c{\xdeW8\xa6\x85\x1b\xb0\xd9\x8d\xcb~j\xbb\x01\x97\xdd\xf8\xec\xa7\xa6\x1bp\xd9M\xc8~\x98\x1bh\xe5wb\xed\xa7\xc4\r\xa3\xf6\xe3\xb6\x9b\x18\xfb)M\x03\x83\xc1~j`J\xec\x7f\xfd\xfc)Ex\xd4\xfeQ\xfbG\xed\x1f\xb5\x9f\x92\xf2\x8f\x12\xbbG\xed\xa7\xbc\r4\x10qOi\x18\xd0\xa2\r<\x10v\x93\xea\x06z\xf4\x81\x06\xa2\xff5\x18\xfa\x9f\xb4\x00\x00s.3"',
               True: b'x\xdac`\x18z\xc0\\S\xfe?6<P\xf6\xd2\xc3\x1d0\xb3\xd7/\x9e\x03\xc70\xb1\x86\xa2l8\xa6\x85\x1b\xb0\xd9\x8d\xcb~j\xbb\x01\x97\xdd\xf8\xec\xa7\xa6\x1bp\xd9M\xc8~\x98\x1bh\xe5wb\xed\xa7\xc4\r\xa3\xf6\xe3\xb6\x9b\x18\xfb)M\x03\x83\xc1~j`J\xec\x7f\xfd\xfc)Ex\xd4\xfeQ\xfbG\xed\x1f\xb5\x9f\x92\xf2\x8f\x12\xbbG\xed\xa7\xbc\r4\x10qOi\x18\xd0\xa2\r<\x10v\x93\xea\x06z\xf4\x81\x06\xa2\xff5\x18\xfa\x9f\xb4\x00\x00\xf3\xfd1\xf6'}


def make_icon(paused):
    import zlib
    size = 32
    pixels = zlib.decompress(ICON_PIXELS[paused])
    bmi = n.BITMAPINFOHEADER(ctypes.sizeof(n.BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    color = n.gdi32.CreateDIBSection(None, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    if not color or not bits.value:
        err = ctypes.get_last_error()
        if color:
            n.gdi32.DeleteObject(color)
        raise ctypes.WinError(err or 8)   # (8 = not enough memory)
    ctypes.memmove(bits, pixels, len(pixels))
    mask = n.gdi32.CreateBitmap(size, size, 1, 1, None)
    icon = n.user32.CreateIconIndirect(ctypes.byref(n.ICONINFO(True, 0, 0, mask, color)))
    err = ctypes.get_last_error()
    n.gdi32.DeleteObject(color)
    if mask:
        n.gdi32.DeleteObject(mask)
    if not icon:
        raise ctypes.WinError(err or 8)
    return icon


def build_menu(listed, inverted, paused, last_device, remote, none_attached=None):
    # none_attached: no mouse attached (listed may still hold swapped ones not connected)
    menu = n.user32.CreatePopupMenu()
    if not listed if none_attached is None else none_attached:
        n.user32.AppendMenuW(menu, n.MF_STRING | n.MF_GRAYED, 0,
                             "No Mice Over Remote Desktop" if remote else "No Mice Found")
    for i, (dev, label) in enumerate(listed):
        n.user32.AppendMenuW(menu, n.MF_STRING | (n.MF_CHECKED if dev in inverted else 0), ID_MOUSE + i, label)
        if dev == last_device:
            n.user32.SetMenuDefaultItem(menu, ID_MOUSE + i, 0)
    n.user32.AppendMenuW(menu, n.MF_SEPARATOR, 0, None)
    n.user32.AppendMenuW(menu, n.MF_STRING | (n.MF_CHECKED if paused else 0), ID_PAUSE, "Pause")
    n.user32.AppendMenuW(menu, n.MF_STRING, ID_SETTINGS, "Settings")
    n.user32.AppendMenuW(menu, n.MF_SEPARATOR, 0, None)
    n.user32.AppendMenuW(menu, n.MF_STRING, ID_EXIT, "Exit")
    return menu


class TrayApp:
    # input_thread (the app): the hook, raw input, their timers, the FastInput stubs and the resends live on a
    # thread of their own with their own window (`ihwnd`), so nothing the tray thread waits on (menu, Settings,
    # boxes, COM / text services) can hold up clicks. The tray thread changes input state only through `_in`
    # (SendMessage: it waits for the input thread; the input thread only ever POSTS to the tray thread, so they
    # can't deadlock). Without it (tests): one thread, ihwnd = hwnd
    def __init__(self, input_thread=False):
        self.swapper = Swapper()
        self.swapper.inverted, self.swapper.paused = settings.load()
        self.swapper.scroll = settings.set_of(settings.get("ScrollInverted"))
        self._input_failed = False   # (the warning box shows once until the menu is opened again)
        self._tracking = False       # the tray menu is open (a warning box waits until it closes)
        self._owed_box = None        # error of a warning box that waited for the menu or another box
        self._box_open = False       # a warning box is open (its modal loop still runs our messages)
        self._last_listed = []       # the last mouse list read (used when the list can't be read)
        self.ids = {}                # raw input handle -> device id (None = unreadable)
        self.timer_on = False
        self.outbox = []             # resolved in the hook, waiting for WM_SEND
        self.icons = {False: make_icon(False)}   # (the paused one is drawn when first needed)
        self.hook = None
        self.error = None
        self.hinst = n.kernel32.GetModuleHandleW(None)
        self._last_h = None          # raw input handle of the last move seen (moves from it return at once)
        self._lh = ctypes.c_void_p()  # the same for the FastInput stub (always written with _last_h)
        self._raw = n.RAWINPUT()
        self._rsize = w.UINT()
        self._rargs = (ctypes.byref(self._raw), ctypes.byref(self._rsize), ctypes.sizeof(n.RAWINPUTHEADER))
        self._wndproc = n.WNDPROC(self._on_message)
        self._msgs = {k: v for k, v in HOOK_MSGS.items() if k != n.WM_MOUSEWHEEL}   # the hook's: the wheel only
        # while it can be reversed (a swapped mouse picked, not paused; kept by _sync_input)
        self._on_hook = self._make_hook()
        self._hookproc = n.HOOKPROC(self._on_hook)
        self._py = self._hookproc, self._wndproc   # the Python callbacks (the FastInput stubs jump to them)
        self._fast = None            # FastInput: (HOOKPROC, WNDPROC, region) of the native stubs, built on first use
        self._fast_due = None        # FastInput switch asked while a click was in progress: made at the next idle point
        self._stub_wheel = True      # the FastInput hook stub sends the wheel to Python (as built)
        # set before CreateWindowExW: the window gets messages while being created
        self.taskbar_created = n.user32.RegisterWindowMessageW("TaskbarCreated")
        self.hwnd = self.ihwnd = None
        self._ithread = None         # the input thread's id (None: one thread)
        self._call = self._called = None
        self._ierr = 0
        self._loop = None            # the input thread's message loop: native (Machine-code Input) or None = Python
        self._loop_fn = self._loop_mem = None   # the native loop, built on first use (mem False = failed)
        wc = n.WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=self.hinst, lpszClassName=CLASS)
        n.user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = n.user32.CreateWindowExW(0, CLASS, "AmbiMouse", 0, 0, 0, 0, 0, None, None, self.hinst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        if input_thread:
            self._start_input()
        else:
            self.ihwnd = self.hwnd
        self._in(self._apply_fast)
        self._in(self._sync_input)
        self._icon(n.NIM_ADD)
        try:
            startup.refresh()
        except OSError:
            pass
        if settings.get("StartMenu") and startup.can_manage():
            from . import shortcut
            shortcut.ensure()
        if datafolder.unreachable:
            n.user32.PostMessageW(self.hwnd, WM_UNREACHABLE, 0, 0)
        if os.path.isfile(os.path.join(datafolder.current(), UPDATE_NOTE)):   # (selfupdate only loaded then)
            n.user32.PostMessageW(self.hwnd, WM_UPDATE_FAILED, 0, 0)
        hwnd = self.hwnd
        console.on_closed = lambda: n.user32.PostMessageW(hwnd, WM_CONSOLE_CLOSED, 0, 0)
        from . import __version__
        v = sys.version_info
        console.log(f"AmbiMouse {__version__} started (PID {os.getpid()}, Python {v.major}.{v.minor}.{v.micro}).")
        s = self.swapper
        console.log(f"Swapped: {', '.join(sorted(s.inverted)) or 'none'}{' (Paused)' if s.paused else ''}; "
                    f"Machine-code Input: {'on' if self._fast else 'off'}.")
        if settings.get("ShowConsole"):
            console.open_console()

    # ---- input thread ----
    def _start_input(self):
        import _thread
        ready, self._idone = _thread.allocate_lock(), _thread.allocate_lock()
        ready.acquire()
        self._idone.acquire()
        wc = n.WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=self.hinst, lpszClassName=ICLASS)
        n.user32.RegisterClassW(ctypes.byref(wc))
        _thread.start_new_thread(self._input_main, (ready,))
        ready.acquire()
        if not self.ihwnd:
            raise ctypes.WinError(self._ierr or 1)

    def _input_main(self, ready):
        try:
            try:
                n.kernel32.SetThreadPriority(n.kernel32.GetCurrentThread(), n.THREAD_PRIORITY_HIGHEST)
            except Exception:   # (never fatal)
                pass
            self._ithread = n.kernel32.GetCurrentThreadId()
            self.ihwnd = n.user32.CreateWindowExW(0, ICLASS, "AmbiMouse Input", 0, 0, 0, 0, 0, None, None,
                                                  self.hinst, None)
            self._ierr = ctypes.get_last_error()
        finally:
            ready.release()
        try:
            if self.ihwnd:
                msg = w.MSG()
                ref, addr = ctypes.byref(msg), ctypes.addressof(msg)
                get, dispatch = n.user32.GetMessageW, n.user32.DispatchMessageW
                running = True
                while running:   # (WM_LOOP ends the loop in use: the other one starts)
                    loop = self._loop
                    if loop is not None:
                        running = loop(addr) == 1
                        continue
                    while True:
                        if get(ref, None, 0, 0) <= 0:
                            running = False
                            break
                        if msg.message == WM_LOOP:
                            break
                        dispatch(ref)
        finally:
            try:
                if self._loop_mem:   # (the loop has returned: nothing runs in it)
                    n.free_loop(self._loop_mem)
                    self._loop_mem = False
            finally:
                self._idone.release()

    def _use_loop(self, on):
        # (input thread) Machine-code Input also runs the input thread's message loop natively; any failure →
        # the Python loop (never retried). The loop in use ends at WM_LOOP and the wanted one starts
        if self._ithread is None:
            return
        if on and self._loop_mem is None:
            built = None
            try:
                built = n.message_loop(WM_LOOP)
            except Exception:
                pass
            self._loop_fn, self._loop_mem = built or (None, False)
        want = self._loop_fn if on else None
        if want is not self._loop:
            self._loop = want
            n.user32.PostMessageW(self.ihwnd, WM_LOOP, 0, 0)

    def _in(self, fn, *args):
        # fn on the input thread (the tray thread waits for it); at once when already there or with one thread
        if self._ithread is None or n.kernel32.GetCurrentThreadId() == self._ithread:
            return fn(*args)
        self._call, self._called = (fn, args), None
        n.user32.SendMessageW(self.ihwnd, WM_CALL, 0, 0)
        done, self._called = self._called, None
        if done is None:   # (the input thread is gone)
            return None
        if done[0]:
            return done[1]
        raise done[1]

    def _stop_input(self):
        # (threaded) its window destroyed on its own thread, which then ends; waited for (held buttons sent)
        if self._ithread is not None and self.ihwnd:
            self._in(n.user32.DestroyWindow, self.ihwnd)
            if self._idone.acquire(timeout=2.0):
                self._idone.release()

    # ---- input ----
    def _sync_input(self):
        # hook + raw input only while there is work (`early` alone is no work: it is only a hint)
        s = self.swapper
        busy = s.pending or s.held or self.outbox
        if self._fast_due is not None and not busy:
            self.set_fast(self._fast_due)
        wheel = s.wheel_active
        if wheel != (n.WM_MOUSEWHEEL in self._msgs):   # (the hook sees the wheel only while it can be reversed)
            if wheel:
                self._msgs[n.WM_MOUSEWHEEL] = HOOK_MSGS[n.WM_MOUSEWHEEL]
            else:
                del self._msgs[n.WM_MOUSEWHEEL]
        if self._fast and self._stub_wheel != wheel:
            self._set_stub_wheel(wheel)
        need = s.active or busy
        if need and not self.hook:
            rid = n.RAWINPUTDEVICE(1, 2, n.RIDEV_INPUTSINK | n.RIDEV_DEVNOTIFY, self.ihwnd)
            if not n.user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
                self._tell_input_failed(ctypes.get_last_error())
                return
            if self._hook_on():
                self._input_failed = False
        elif not need and self.hook:
            n.user32.UnhookWindowsHookEx(self.hook)
            self.hook = None
            self._remove_raw()

    def _set_stub_wheel(self, on):
        # FastInput: the hook stub's wheel test (one byte; the page made writable only for that moment). Failing
        # to turn it on would leave reversed scrolling to nothing: then the Python callbacks take over
        if n.stub_wheel(self._fast[2], on):
            self._stub_wheel = on
        elif on:
            self.set_fast(False)
            settings.set("FastInput", False)

    def _hook_on(self):
        self.hook = n.user32.SetWindowsHookExW(n.WH_MOUSE_LL, self._hookproc, self.hinst, 0)
        if self.hook:
            return True
        err = ctypes.get_last_error()
        self._remove_raw()
        self._tell_input_failed(err)
        return False

    def set_fast(self, on):
        # FastInput: the native stubs (x64; built on first use) or the Python callbacks; returns whether the
        # stubs are (or, once the click in progress is done, will be) in use
        if on and self._fast is None:
            try:
                self._fast = n.thunks(*self._py, self._raw, self._rsize, self._lh) or False
            except Exception:
                self._fast = False
            self._stub_wheel = True
            if self._fast and not self.swapper.wheel_active:
                self._set_stub_wheel(False)
        fast = bool(on and self._fast)
        s = self.swapper
        if self.hook and (s.pending or s.held or self.outbox):
            self._fast_due = fast   # (re-hooking mid-click could lose its up: switched at the next idle point)
            return fast
        self._fast_due = None
        self._use_loop(fast)
        procs = self._fast[:2] if fast else self._py
        if procs[0] is self._hookproc:
            return fast
        self._hookproc, self._wndproc = procs
        n.user32.SetWindowLongPtrW(self.ihwnd, n.GWLP_WNDPROC, procs[1])
        if self.hook:   # (removed first: both installed at once would see an event twice)
            n.user32.UnhookWindowsHookEx(self.hook)
            self._hook_on()
        return fast

    def _apply_fast(self):
        # the stored FastInput is what took effect
        if self.set_fast(settings.get("FastInput")) != settings.get("FastInput"):
            settings.set("FastInput", False)

    def _free_fast(self):
        # (window proc back to Python and the hook removed first: nothing can call the stubs any more;
        # a window proc that couldn't be restored keeps its page)
        if self._fast:
            self.set_fast(False)
            if n.user32.GetWindowLongPtrW(self.ihwnd, n.GWLP_WNDPROC) == ctypes.cast(self._py[1], ctypes.c_void_p).value:
                n.free_thunks(self._fast[2])
        self._fast = False

    def _tell_input_failed(self, err):
        console.log(f"Swapping can't be set up right now (error {err}).")
        if not self._input_failed:
            self._input_failed = True
            n.user32.PostMessageW(self.hwnd, WM_INPUT_FAILED, err, 0)

    def _remove_raw(self):
        rid = n.RAWINPUTDEVICE(1, 2, n.RIDEV_REMOVE, None)
        n.user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid))
        self.ids.clear()
        self._lh.value = self._last_h = None
        self.swapper.early.clear()

    def _make_hook(self):
        msgs, nxt, flags_at = self._msgs, n.user32.CallNextHookEx, ctypes.c_uint32.from_address
        data_at = ctypes.c_int32.from_address
        s, post, clock = self.swapper, n.user32.PostMessageW, time.monotonic
        wheel_now = self.swapper._wheel_now
        injected = n.LLMHF_INJECTED | n.LLMHF_LOWER_IL_INJECTED
        put = sender.put if sender is not None else None   # (straight to the sender thread: no wait for WM_SEND)
        snd = sender

        def hook(code, wparam, lparam):
            if wparam in msgs and code == 0:
                try:
                    if not flags_at(lparam + 12).value & injected:   # MSLLHOOKSTRUCT.flags
                        button, down = msgs[wparam]
                        if down is None:   # (the wheel: its delta, the high word of MSLLHOOKSTRUCT.mouseData)
                            down = data_at(lparam + 8).value >> 16
                            # decided at once (no clock needed) unless a click before it is still pending
                            swallow, out = s.hook(button, down, clock() * 1000.0) if s.pending else wheel_now(down)
                        else:   # (a click of an unswapped mouse passes untouched when nothing of ours is ahead)
                            swallow, out = s.hook(button, down, clock() * 1000.0,
                                                  not self.outbox and (snd is None or not snd.count))
                            if not swallow and not s.active:
                                post(self.ihwnd, WM_SEND, 0, 0)   # (the window then drops what isn't needed)
                        if out:
                            if put is not None:
                                put(out)
                            else:
                                self.outbox += out
                            post(self.ihwnd, WM_SEND, 0, 0)   # (the window then checks what input is needed)
                        if s.pending:
                            self._arm_timer()
                        if swallow:
                            return 1
                except Exception:
                    self._fail()
            return nxt(None, code, wparam, lparam)
        return hook

    def _device(self, handle):
        if handle not in self.ids:
            from . import mice
            path = mice.device_path(handle)
            if not path:
                return None   # (not cached: read again at its next event)
            self.ids[handle] = mice.instance_id(path)
        return self.ids[handle]

    def _on_raw(self, lparam):
        raw = self._raw
        self._rsize.value = RAW_SIZE
        got = n.user32.GetRawInputData(lparam, n.RID_INPUT, *self._rargs)
        if got == 0 or got == 0xFFFFFFFF or raw.header.dwType:   # (RIM_TYPEMOUSE = 0)
            return
        m = raw.mouse
        flags = m.usButtonFlags & 0xF
        h = raw.header.hDevice
        if not flags:   # (a move, or the wheel: its mouse is the last one seen, which decides the wheel)
            if h != self._last_h and m.ulExtraInformation != MARK:
                if not h:   # (hDevice 0 = injected, never readable: the last handle stays; the stub skips it)
                    return
                device = self._device(h)
                if device is not None:   # (unread: tried again at the next move)
                    self._lh.value = self._last_h = h
                    self.swapper.moved(device)
            return
        if m.ulExtraInformation == MARK or not h:   # (user) hDevice 0 (others' injected clicks): never matched
            return
        device = self._device(h)
        if device is not None:   # (raw() makes this device the last one: the next move from another must count)
            self._lh.value = self._last_h = h
        s = self.swapper
        out = self._take_outbox()
        tick = now_ms()
        before = s.last_device   # (the same for every button of this WM_INPUT)
        for bit, button, down in RAW_FLAGS:
            if flags & bit:
                out += s.raw(device, button, down, tick, before)
        send(out)
        if not s.active or self._fast_due is not None:
            self._sync_input()

    def _devices_changed(self):
        # a mouse holding a button went away: let its buttons go (outbox first: events in order)
        s = self.swapper
        if not s.held:
            return
        present = n.attached_ids()
        if present is not None:   # (unknown: keep holding)
            gone = s.release_absent(present)
            if gone:
                console.log("A mouse went away with a button held: let go.")
            send(self._take_outbox() + gone)
        self._sync_input()

    def _devices_changed_soon(self):
        # checked now and again RECHECK_MS later (the broadcast can come before the list changes)
        if self.swapper.held:
            self._devices_changed()
            n.user32.SetTimer(self.ihwnd, RECHECK_TIMER, RECHECK_MS, None)

    def _take_outbox(self):
        out, self.outbox = self.outbox, []
        return out

    def _arm_timer(self):
        if not self.timer_on:
            n.user32.SetTimer(self.ihwnd, EXPIRE_TIMER, EXPIRE_TICK_MS, None)
            self.timer_on = True

    def _on_timer(self):
        send(self._take_outbox() + self.swapper.expire(now_ms()))
        if not self.swapper.pending:
            n.user32.KillTimer(self.ihwnd, EXPIRE_TIMER)
            self.timer_on = False
            self._sync_input()

    # ---- tray ----
    def _icon(self, action):
        nid = n.NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(nid)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = n.NIF_MESSAGE | n.NIF_ICON | n.NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        p = self.swapper.paused
        nid.hIcon = self.icons.get(p) or self.icons.setdefault(p, make_icon(p))
        nid.szTip = "AmbiMouse (Paused)" if self.swapper.paused else "AmbiMouse"
        n.shell32.Shell_NotifyIconW(action, ctypes.byref(nid))

    def _menu(self):
        from . import menu_keep, mice
        s = self.swapper
        attached = mice.list_mice()
        if attached is None:   # (the device list couldn't be read: the last list read)
            attached = self._last_listed
        else:
            self._last_listed = attached
            self._in(self._release_absent, {dev for dev, _ in attached})
        ids = {dev for dev, _ in attached}
        # swapped mice not connected stay listed, so they can be unticked
        listed = attached + mice.absent_labels(sorted(s.inverted - ids))
        self._input_failed = False   # (opening the menu retries, and may tell again)
        self._in(self._sync_input)
        menu = build_menu(listed, s.inverted, s.paused, s.last_device,
                          bool(n.user32.GetSystemMetrics(n.SM_REMOTESESSION)), not attached)
        self._tracking = True
        try:
            pt = w.POINT()
            n.user32.GetCursorPos(ctypes.byref(pt))
            n.user32.SetForegroundWindow(self.hwnd)
            toggles = {ID_MOUSE + i for i in range(len(listed))}
            cmd = menu_keep.track(self.hwnd, menu, pt.x, pt.y, n.TPM_RIGHTBUTTON | n.TPM_NONOTIFY, toggles,
                                  lambda item_id: self._toggle_mouse(listed[item_id - ID_MOUSE][0]))
            n.user32.PostMessageW(self.hwnd, n.WM_NULL, 0, 0)
        finally:
            self._tracking = False
            n.user32.DestroyMenu(menu)
        self._post_owed_box()   # (a warning that came while the menu was open)
        self._command(cmd, listed)

    def _post_owed_box(self):
        if self._owed_box is not None and not self._box_open:
            n.user32.PostMessageW(self.hwnd, WM_INPUT_FAILED, self._owed_box, 0)
            self._owed_box = None

    def _box(self, text):
        # one warning box at a time: one that comes while it is open waits for it
        self._box_open = True
        try:
            n.user32.MessageBoxW(None, text, "AmbiMouse", 0x30)
        finally:
            self._box_open = False
        if not self._tracking:
            self._post_owed_box()

    def _tell_update_failed(self):   # the last Update Now failed (the helper's updateFailed.txt): told once, then removed
        from . import selfupdate
        found = selfupdate.take_failure()
        if found:
            why, kept, log = found
            self._box(UPDATE_FAILED_TEXT.format(why) + ("\n\n" + UPDATE_KEPT_TEXT.format(kept) if kept else "")
                      + ("\n\n" + UPDATE_LOG_TEXT.format(log) if log else ""))

    def scroll_mice(self):
        # for Invert Scrolling: (mice listed as in the tray menu, plus picked ones not connected; the no-mice
        # line or None)
        from . import mice
        s = self.swapper
        attached = mice.list_mice()
        if attached is None:
            attached = self._last_listed
        ids = {dev for dev, _ in attached}
        listed = attached + mice.absent_labels(sorted((s.inverted | s.scroll) - ids))
        empty = None
        if not attached:
            empty = "No Mice Over Remote Desktop" if n.user32.GetSystemMetrics(n.SM_REMOTESESSION) else "No Mice Found"
        return [(dev, label, dev in s.scroll) for dev, label in listed], empty

    def set_scroll(self, dev, on):
        s = self.swapper
        self._in(self._set_scroll, dev, on)
        settings.set("ScrollInverted", s.scroll)
        console.log(f"Invert Scrolling {dev}: {'on' if dev in s.scroll else 'off'}.")
        return dev in s.scroll

    def _set_scroll(self, dev, on):
        s = self.swapper
        s.scroll = (s.scroll | {dev}) if on else (s.scroll - {dev})
        self._sync_input()

    def _toggle_mouse(self, dev):
        s = self.swapper
        self._in(self._toggle, dev)
        settings.save(s.inverted, s.paused)
        console.log(f"{dev}: {'swapped' if dev in s.inverted else 'not swapped'}.")
        return dev in s.inverted

    def _toggle(self, dev):
        self.swapper.inverted ^= {dev}
        self._sync_input()

    def _release_absent(self, present):
        send(self._take_outbox() + self.swapper.release_absent(present))

    def _pause(self):
        self.swapper.paused = not self.swapper.paused
        self._sync_input()

    def set_fast_now(self, on):   # (Settings' Machine-code Input checkbox: on the input thread)
        now = self._in(self.set_fast, on)
        console.log(f"Machine-code Input: {'on' if now else 'off'}{'' if now == on else ' (could not be set up)'}.")
        return now

    def _command(self, cmd, listed):
        s = self.swapper
        if cmd >= ID_MOUSE and cmd - ID_MOUSE < len(listed):
            self._toggle_mouse(listed[cmd - ID_MOUSE][0])   # (only if the filter missed it)
            return
        elif cmd == ID_PAUSE:
            self._in(self._pause)
            self._icon(n.NIM_MODIFY)
            console.log("Paused." if s.paused else "Swapping again (Pause off).")
        elif cmd == ID_SETTINGS:
            _settings_window().SettingsWindow.show(self.icons[False], self.folder_changed, self.set_fast_now, self)
            return
        elif cmd == ID_EXIT:
            n.user32.DestroyWindow(self.hwnd)
            return
        else:
            return
        settings.save(s.inverted, s.paused)

    def folder_changed(self, keep_new):
        console.log(f"Settings folder: {datafolder.current()} ({'its own settings' if keep_new else 'settings moved there'}).")
        if keep_new:
            settings.forget()
            loaded = settings.load(), settings.set_of(settings.get("ScrollInverted"))
            self._in(self._reload, *loaded)
            self._icon(n.NIM_MODIFY)
            from . import shortcut   # (loaded: the Settings dialog is open)
            shortcut.set_enabled(bool(settings.get("StartMenu")))
            show = bool(settings.get("ShowConsole"))   # (that folder's Show Console)
            if console.is_open() != show and console.set_enabled(show) != show:
                settings.set("ShowConsole", False)
        else:
            settings.write()

    def _reload(self, loaded, scroll):
        self.swapper.inverted, self.swapper.paused = loaded
        self.swapper.scroll = scroll
        self._apply_fast()
        self._sync_input()

    # ---- window ----
    def _on_message(self, hwnd, msg, wparam, lparam):
        try:
            if hwnd == self.ihwnd:   # the input window (with one thread, also the tray window)
                if msg == n.WM_INPUT:
                    self._on_raw(lparam)
                elif msg == n.WM_INPUT_DEVICE_CHANGE:
                    self.ids.clear()
                    self._lh.value = self._last_h = None
                elif msg == n.WM_DEVICECHANGE and wparam == n.DBT_DEVNODES_CHANGED:
                    self._devices_changed_soon()
                elif msg == n.WM_TIMER and wparam == RECHECK_TIMER:
                    n.user32.KillTimer(hwnd, RECHECK_TIMER)
                    self._devices_changed()
                    return 0
                elif msg == WM_SEND:
                    send(self._take_outbox())
                    if not self.swapper.active or self._fast_due is not None:
                        self._sync_input()
                    return 0
                elif msg == n.WM_TIMER and wparam == EXPIRE_TIMER:
                    self._on_timer()
                    return 0
                elif msg == WM_CALL and self._call is not None:
                    (fn, args), self._call = self._call, None
                    try:
                        self._called = (True, fn(*args))
                    except Exception as exc:   # (raised again on the tray thread)
                        self._called = (False, exc)
                    return 0
                elif msg == n.WM_DESTROY and hwnd != self.hwnd:   # (the input thread's own window: it ends)
                    n.user32.PostQuitMessage(0)
                    return 0
            if hwnd == self.hwnd:    # the tray window
                if msg == WM_INPUT_FAILED:
                    if self._tracking or self._box_open:   # (never over the open menu or box: shown after it)
                        self._owed_box = wparam
                    else:
                        self._box(INPUT_FAILED_TEXT.format(wparam))
                    return 0
                elif msg == WM_UNREACHABLE:
                    self._box(UNREACHABLE_TEXT.format(datafolder.unreachable or ""))
                    return 0
                elif msg == WM_UPDATE_FAILED:
                    self._tell_update_failed()
                    return 0
                elif msg == WM_CONSOLE_CLOSED:
                    if console.closed_by_user():   # (closed from its own window: the setting turns off)
                        settings.set("ShowConsole", False)
                        if _sw is not None and _sw.SettingsWindow.current is not None:
                            _sw.SettingsWindow.current.refresh_options()
                    return 0
                elif msg == WM_TEST_COMMAND and datafolder.is_test_mode():
                    # a tray menu command by ID, posted by tests (no menu to click). Test mode only: otherwise any
                    # program could open Settings or quit the app
                    self._command(wparam, [])
                    return 0
                elif msg == WM_TRAY:
                    if lparam & 0xFFFF in (n.WM_LBUTTONUP, n.WM_RBUTTONUP):
                        self._menu()
                    return 0
                elif msg == self.taskbar_created:
                    self._icon(n.NIM_ADD)
                elif msg == n.WM_CLOSE or msg == n.WM_ENDSESSION and wparam:
                    n.user32.DestroyWindow(hwnd)
                    return 0
                elif msg == n.WM_DESTROY:
                    try:
                        self._shutdown()
                    finally:
                        n.user32.PostQuitMessage(0)
                    return 0
        except Exception:
            self._fail()
        return n.user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _shutdown(self):
        try:
            if _sw is not None:
                _sw.SettingsWindow.close_open()
        finally:
            try:
                self._in(self._input_shutdown)
            finally:
                try:
                    self._stop_input()
                finally:
                    try:
                        self._icon(n.NIM_DELETE)
                    finally:
                        console.log("AmbiMouse exited.")
                        console.close_console(app_exiting=True)

    def _input_shutdown(self):
        try:
            if self.hook:
                n.user32.UnhookWindowsHookEx(self.hook)
                self.hook = None
            self._free_fast()
        finally:
            send(self._take_outbox() + self.swapper.flush())   # (held buttons let go whatever failed)

    def _fail(self):
        if self.error is None:
            import traceback
            self.error = traceback.format_exc()
            console.log("Error:\n" + self.error.rstrip())
            n.user32.PostMessageW(self.hwnd, n.WM_CLOSE, 0, 0)

    def run(self):
        msg = w.MSG()
        ref = ctypes.byref(msg)
        get, translate, dispatch = n.user32.GetMessageW, n.user32.TranslateMessage, n.user32.DispatchMessageW
        while get(ref, None, 0, 0) > 0:
            if _sw is not None and _sw.SettingsWindow.current is not None and _sw.SettingsWindow.dialog_message(msg):
                continue
            if 0x100 <= msg.message <= 0x109:   # (keyboard messages only: WM_CHAR for typing)
                translate(ref)
            dispatch(ref)
        for icon in self.icons.values():
            n.user32.DestroyIcon(icon)
        if self.error:
            raise RuntimeError(self.error)


def main():
    mutex = n.kernel32.CreateMutexW(None, False, MUTEX)
    if ctypes.get_last_error() == n.ERROR_ALREADY_EXISTS:
        return 0
    n.keep_responsive()   # (never throttled; the input thread sets its own high priority)
    console.capture_output()   # (print and tracebacks reach Show Console's log)
    global sender
    sender = Sender()
    try:
        app = TrayApp(input_thread=True)
        app.run()
    finally:
        sender.close()
    del mutex
    return 0


def quit_running():
    hwnd = n.user32.FindWindowW(CLASS, None)
    if not hwnd:
        return False
    n.user32.PostMessageW(hwnd, n.WM_CLOSE, 0, 0)
    return True
