# The Check For Updates dialog (Settings' button): asks GitHub for the latest release (update.fetch, on a
# thread of its own: the dialog never freezes) and says what it found. A newer release: the button enabled.
# The same version: "You are on the latest", the button greyed. This version newer than the latest
# release: it can't be a real one (corrupt), the button enabled. No answer: why, the button greyed.
# The button is "Update Now" (selfupdate: download, check, unpack, swap the files after the app quits,
# start it again) where this copy can update itself, else "Download Latest" (the zip opened in the
# browser: a git clone, a folder it can't write); Update Now failing makes it "Download Now" (the same zip: the
# user reinstalls from it), in that dialog only. Close is the default (Enter, Esc). Owned by Settings.
import ctypes
import threading
from ctypes import wintypes as w

from . import native as n
from . import update
from .settings_window import (BS_DEFPUSHBUTTON, COLOR_BTNFACE, ICC_LINK_CLASS, IDCANCEL, IDOK, LM_GETIDEALSIZE,
                              NM_CLICK, NM_RETURN, REPO_URL, SS_CENTER, SW_SHOW, SWP_NOACTIVATE, SWP_NOSIZE,
                              SWP_NOZORDER, WM_CTLCOLORBTN, WM_CTLCOLORSTATIC, WM_ERASEBKGND, WM_NCDESTROY, WM_NOTIFY,
                              WM_SETFONT, WM_SETICON, WS_CAPTION, WS_CHILD, WS_DISABLED, WS_EX_CLIENTEDGE,
                              WS_EX_DLGMODALFRAME, WS_SYSMENU, WS_TABSTOP, WS_VISIBLE, _ICC, _MONITORINFO, _NMHDR,
                              _SIZE, _font, _visual_styles, comctl32, MONITOR_DEFAULTTONEAREST)

CLASS = "AmbiMouse.Update"
TITLE = "Check For Updates"
ID_LINK, ID_ICON, ID_TEXT, ID_DOWNLOAD = 301, 302, 303, 304   # ID_DOWNLOAD: Update Now (or Download Latest)
WM_APP_CHECKED = n.WM_APP + 40   # the check's thread is done (its result is on the window)
WM_APP_PREPARED = n.WM_APP + 41  # Update Now's download and checks are done (or failed)
WM_APP_LOG = n.WM_APP + 42  # Update Now's download logged a line (Job.lines)
# Update Now's log box (user's: a scrollable log of exactly what the update does, so a failed one can be debugged):
# a read-only multi-line EDIT under the text, the dialog grown by its height once Update Now starts
ID_LOG, LOG_H = 305, 170
ES_MULTILINE, ES_AUTOVSCROLL, ES_READONLY, WS_VSCROLL, SWP_NOMOVE = 0x0004, 0x0040, 0x0800, 0x00200000, 0x0002
EM_SETSEL, EM_REPLACESEL, EM_SETLIMITTEXT = 0x00B1, 0x00C2, 0x00C5
WIDTH = 400
DOWNLOAD_W = 120
SS_ICON, SS_NOPREFIX, STM_SETICON = 0x3, 0x80, 0x170
IDI_INFORMATION, IDI_WARNING = 32516, 32515
DT_WORDBREAK, DT_CALCRECT, DT_NOPREFIX = 0x10, 0x400, 0x800

CHECKING = "Checking GitHub for the latest version..."
NEWER = "A newer version is available: {0}\n\nYou have {1}."
SAME = "You are on the latest: {0}"
OLDER = ("Your version ({0}) is newer than the latest version ({1}).  Your version is corrupt.  "
         "Download the latest and replace this one.")
FAILED = "Couldn't check for updates: {0}"
DOWNLOADING = "Downloading and checking {0}..."
RESTARTING = "Restarting to finish the update to {0}..."
# (user's: Update Now failing makes the button Download Now, in that dialog only)
UPDATE_FAILED = "Update failed. Something is wrong. Download Now gets a new zip: reinstall AmbiMouse from it."
DOWNLOAD_NOW = "Download Now"

u, k, g = n.user32, n.kernel32, n.gdi32
n._sig(u.LoadIconW, w.HICON, w.HINSTANCE, ctypes.c_void_p)   # (GetDC, ReleaseDC, DrawTextW: settings_window)


_lock = threading.Lock()   # (UpdateWindow.job: shared by the download's thread and the dialog)


class Job:
    # Update Now's download (selfupdate.prepare on a thread): one per app (UpdateWindow.job) until a dialog takes its
    # result; `owner` = the dialog showing it. Closed during the download, a reopened dialog's Update Now follows it
    # (AlloCalc's code review: the thread went on unwatched and a second prepare worked on the same update folder at
    # once); ended with no dialog showing it: its update folder removed (nobody to restart)
    # `lines`: its log so far (selfupdate.prepare's `log`, on its thread; each posted as WM_APP_LOG)
    __slots__ = ("latest", "result", "done", "owner", "lines")

    def __init__(self, latest, owner):
        self.latest, self.result, self.done, self.owner, self.lines = latest, None, False, owner, []


def _drop(result):
    if not isinstance(result, BaseException):
        import shutil
        shutil.rmtree(result, ignore_errors=True)


def stamp(text):   # a log line the dialog adds itself (as selfupdate._Log writes them)
    import time
    return f"{time.strftime('%H:%M:%S')}  {text}"


def _job_line(job, line):   # (the download's thread) a log line kept, the dialog showing it told
    with _lock:
        job.lines.append(line)
        hwnd = (job.owner.hwnd or 0) if job.owner is not None else 0
    if hwnd:
        u.PostMessageW(hwnd, WM_APP_LOG, 0, 0)


def _download(job, prepare, how):   # (its own thread) the result posted to the dialog showing it, or (none) dropped
    try:
        from . import selfupdate
        result = (prepare or selfupdate.prepare)(job.latest, how=how, log=lambda line: _job_line(job, line))
    except Exception as exc:   # shown; nothing was changed
        result = exc
        _job_line(job, stamp(f"FAILED: {getattr(exc, 'strerror', None) or exc}"))
    with _lock:
        job.result, job.done = result, True
        hwnd = (job.owner.hwnd or 0) if job.owner is not None else 0
        if not hwnd and UpdateWindow.job is job:
            UpdateWindow.job = None
    if hwnd:
        u.PostMessageW(hwnd, WM_APP_PREPARED, 0, 0)   # (closed before it came: _leave drops it)
    else:
        _drop(result)


def _leave(win):   # (a dialog gone) its download is nobody's now; ended already (message never handled): dropped
    job = None
    with _lock:
        if UpdateWindow.job is not None and UpdateWindow.job.owner is win:
            UpdateWindow.job.owner = None
            if UpdateWindow.job.done:
                job, UpdateWindow.job = UpdateWindow.job, None
    if job is not None:
        _drop(job.result)


def outcome(current, result):   # (text, Download Latest enabled, a warning) for a check's result or exception
    if isinstance(result, BaseException):
        why = getattr(result, "strerror", None) or getattr(result, "reason", None) or result   # (no "[Errno n]")
        return FAILED.format(why), False, True
    try:
        how = update.compare(current, result.version)
    except ValueError as exc:
        return FAILED.format(exc), False, True
    if how == update.NEWER:
        return NEWER.format(result.version, current), True, False
    if how == update.SAME:
        return SAME.format(current), False, False
    return OLDER.format(current, result.version), True, True


class UpdateWindow:
    current = None
    job = None   # (Update Now's download while no dialog has taken its result: Job)
    _wndproc = None

    @classmethod
    def show(cls, icon=0, owner=None, fetch=None, can_update=None):   # can_update None: selfupdate.mode decides (check thread)
        if cls.current is not None and cls.current.hwnd:
            u.ShowWindow(cls.current.hwnd, SW_SHOW)
            u.SetForegroundWindow(cls.current.hwnd)
            return cls.current
        return cls(icon, owner, fetch or update.fetch, can_update)

    @classmethod
    def close_open(cls):
        if cls.current is not None and cls.current.hwnd:
            u.DestroyWindow(cls.current.hwnd)

    def __init__(self, icon, owner, fetch, can_update):
        from . import __version__
        self.version = __version__
        self.hwnd = None
        self.controls = {}
        self.fonts = []
        self.result = None          # the check's result (update.Latest, or the exception), once done
        self.latest = None          # the release the button gets, once found
        self.prepared_result = None   # Update Now: the update folder, or the exception
        self._logged, self._log_len = 0, 0   # (its download's log lines shown; the log box's length)
        self.fetch = fetch
        # how this copy updates itself (selfupdate FILES / GIT / ELEVATE; None: Download Latest); "?" until the
        # check's thread has found out (the git checks take a moment)
        self._how = "?" if can_update is None else ("files" if can_update else None)
        self.can_update = bool(can_update)
        self.checked = threading.Event()
        self.prepared = threading.Event()
        UpdateWindow.current = self   # (its messages are routed from creation on)
        hinst = k.GetModuleHandleW(None)
        if UpdateWindow._wndproc is None:
            UpdateWindow._wndproc = n.WNDPROC(UpdateWindow._dispatch)
            wc = n.WNDCLASSW(lpfnWndProc=UpdateWindow._wndproc, hInstance=hinst, lpszClassName=CLASS,
                             hbrBackground=COLOR_BTNFACE + 1)
            u.RegisterClassW(ctypes.byref(wc))
        self.style, self.ex = WS_CAPTION | WS_SYSMENU, WS_EX_DLGMODALFRAME
        self.hwnd = u.CreateWindowExW(self.ex, CLASS, TITLE, self.style, 0, 0, 0, 0, owner, None, hinst, None)
        if not self.hwnd:
            UpdateWindow.current = None
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self._build(icon)
        except BaseException:
            u.DestroyWindow(self.hwnd)
            raise
        threading.Thread(target=self._check, args=(self.hwnd,), daemon=True, name="update-check").start()

    def s(self, v):
        return round(v * self.dpi / 96)

    def _build(self, icon):
        if icon:
            u.SendMessageW(self.hwnd, WM_SETICON, 0, icon)
            u.SendMessageW(self.hwnd, WM_SETICON, 1, icon)
        self.dpi = u.GetDpiForWindow(self.hwnd) or 96
        s = self.s
        font, bold = _font(self.dpi), _font(self.dpi, bold=True)
        self.fonts = [font, bold]
        self.font = font
        cw = s(WIDTH)
        tx = s(16 + 32 + 14)
        tw = cw - tx - s(16)
        # (room for the longest thing it can say: the size never changes when the answer comes)
        why = "the network can't be reached right now (no answer)"
        texts = (CHECKING, NEWER.format("99.99.99", self.version), SAME.format(self.version),
                 OLDER.format(self.version, "99.99.99"), FAILED.format(why), DOWNLOADING.format("99.99.99"),
                 RESTARTING.format("99.99.99"), UPDATE_FAILED)
        th = max(max(self._text_height(t, tw) for t in texts), s(32))
        y = s(14) + s(20) + s(12)
        ch = y + th + s(16) + s(28) + s(14)
        self.cw, self.ch = cw, ch   # (the client area: Update Now's log box grows it)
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
            comctl32.InitCommonControlsEx(ctypes.byref(_ICC(ctypes.sizeof(_ICC), ICC_LINK_CLASS)))
            version = f"AmbiMouse {self.version}"
            try:   # the version, bold and centered, as a link to the project page (as in Settings)
                self._add("SysLink", f'<a href="{REPO_URL}">{version}</a>', WS_TABSTOP, ID_LINK,
                          s(16), s(14), cw - s(32), s(20), bold)
                size = _SIZE()
                u.SendMessageW(self.controls[ID_LINK], LM_GETIDEALSIZE, cw - s(32), ctypes.addressof(size))
                lw = min(cw - s(32), size.cx) if size.cx > 0 else cw - s(32)
                u.SetWindowPos(self.controls[ID_LINK], None, (cw - lw) // 2, s(14), lw, s(20),
                               SWP_NOZORDER | SWP_NOACTIVATE)
            except OSError:
                self._add("STATIC", version, SS_CENTER, ID_LINK, s(16), s(14), cw - s(32), s(20), bold)
            self._add("STATIC", "", SS_ICON, ID_ICON, s(16), y, s(32), s(32), font)
            self._set_icon(IDI_INFORMATION)
            self._add("STATIC", CHECKING, SS_NOPREFIX, ID_TEXT, tx, y, tw, th, font)
            by = ch - s(14 + 28)
            self._add("BUTTON", "Update Now", WS_TABSTOP | WS_DISABLED,
                      ID_DOWNLOAD,
                      cw - s(16 + 88 + 8 + DOWNLOAD_W), by, s(DOWNLOAD_W), s(28), font)
            self._add("BUTTON", "Close", WS_TABSTOP | BS_DEFPUSHBUTTON, IDOK, cw - s(16 + 88), by, s(88), s(28), font)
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

    def _add(self, cls, text, style, cid, x, y, cw, ch, font, ex=0):
        h = u.CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, cw, ch, self.hwnd, cid,
                              k.GetModuleHandleW(None), None)
        if not h:
            raise ctypes.WinError(ctypes.get_last_error())
        u.SendMessageW(h, WM_SETFONT, font, 1)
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

    def _set_icon(self, idi):
        u.SendMessageW(self.controls[ID_ICON], STM_SETICON, u.LoadIconW(None, ctypes.c_void_p(idi)), 0)

    def _check(self, hwnd):   # on its own thread: the request, then the result handed to the UI thread
        try:
            self.result = self.fetch()
        except Exception as exc:   # every failure is shown, never raised
            self.result = exc
        if self._how == "?":   # (and how this copy can update itself)
            try:
                from . import selfupdate
                self._how = selfupdate.mode()[0]
            except Exception:   # can't tell: the manual download
                self._how = None
        u.PostMessageW(hwnd, WM_APP_CHECKED, 0, 0)   # (closed meanwhile: posted to nothing)

    def _say(self, text, warn):
        u.SetWindowTextW(self.controls[ID_TEXT], text)
        self._set_icon(IDI_WARNING if warn else IDI_INFORMATION)

    def _show_result(self):
        text, can, warn = outcome(self.version, self.result)
        self.latest = self.result if can else None
        self.can_update = self._how not in (None, "?")
        u.SetWindowTextW(self.controls[ID_DOWNLOAD], "Update Now" if self.can_update else "Download Latest")
        self._say(text, warn)
        u.EnableWindow(self.controls[ID_DOWNLOAD], can)
        self.checked.set()

    def text(self):
        buf = ctypes.create_unicode_buffer(1024)
        u.GetWindowTextW(self.controls[ID_TEXT], buf, 1024)
        return buf.value

    def press(self):   # the button: Update Now, or Download Latest
        if self.latest is None:
            return
        if self.can_update:
            self.update_now()
        else:
            self.download()

    def download(self):   # the newest release's zip, opened in the browser (it downloads it)
        url = self.latest.url if self.latest is not None else ""
        if url.startswith("https://github.com/"):
            n.shell32.ShellExecuteW(None, "open", url, None, None, 1)

    def update_now(self, prepare=None):
        # download, check and unpack on a thread (selfupdate.prepare); the download still running from a dialog
        # closed since: this one follows it (Job)
        with _lock:
            job = UpdateWindow.job
            new = job is None
            if new:
                job = UpdateWindow.job = Job(self.latest, self)
            job.owner = self
        self.latest = job.latest
        u.EnableWindow(self.controls[ID_DOWNLOAD], False)
        self._say(DOWNLOADING.format(job.latest.version), False)
        self.prepared.clear()
        self._open_log()
        self._logged, self._log_len = 0, 0   # (its whole log, also when following one a closed dialog started)
        u.SetWindowTextW(self.controls[ID_LOG], "")
        if new:
            threading.Thread(target=_download, args=(job, prepare, self._how), daemon=True,
                             name="update-download").start()
        else:
            self._show_lines()

    def _open_log(self):   # the log box, once: where the buttons were, the dialog grown by its height, buttons moved
        if ID_LOG in self.controls:
            return
        s = self.s
        top, grow = self.ch - s(14 + 28), s(LOG_H + 12)
        self.ch += grow
        ow, oh = self._outer(self.cw, self.ch)
        u.SetWindowPos(self.hwnd, None, 0, 0, ow, oh, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        for cid, x in ((ID_DOWNLOAD, self.cw - s(16 + 88 + 8 + DOWNLOAD_W)), (IDOK, self.cw - s(16 + 88))):
            u.SetWindowPos(self.controls[cid], None, x, top + grow, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        self._add("EDIT", "", ES_MULTILINE | ES_READONLY | ES_AUTOVSCROLL | WS_VSCROLL | WS_TABSTOP, ID_LOG,
                  s(16), top, self.cw - s(32), s(LOG_H), self.font, ex=WS_EX_CLIENTEDGE)
        u.SendMessageW(self.controls[ID_LOG], EM_SETLIMITTEXT, 1 << 22, 0)

    def _log_lines(self, lines):   # lines at the end of the log box, the newest in view
        if not lines:
            return
        self._open_log()
        text = "".join(line + "\r\n" for line in lines)
        box = self.controls[ID_LOG]
        u.SendMessageW(box, EM_SETSEL, self._log_len, self._log_len)
        buf = ctypes.create_unicode_buffer(text)
        u.SendMessageW(box, EM_REPLACESEL, 0, ctypes.addressof(buf))
        self._log_len += len(text)

    def _log_line(self, line):
        self._log_lines([line])

    def log_text(self):
        if ID_LOG not in self.controls:
            return ""
        buf = ctypes.create_unicode_buffer(1 << 20)
        u.GetWindowTextW(self.controls[ID_LOG], buf, len(buf))
        return buf.value

    def _show_lines(self):   # (WM_APP_LOG) the download's log lines not shown yet, when it is this dialog's
        with _lock:
            job = UpdateWindow.job
            new = job.lines[self._logged:] if job is not None and job.owner is self else []
            self._logged += len(new)
        self._log_lines(new)

    def _take_prepared(self):   # (WM_APP_PREPARED) the download's result, when it is this dialog's
        with _lock:
            job = UpdateWindow.job
            if job is None or job.owner is not self or not job.done:
                return False
            UpdateWindow.job = None
            new = job.lines[self._logged:]
            self._logged += len(new)
        self._log_lines(new)
        self.prepared_result = job.result
        return True

    def _failed(self):   # (user's) Update Now failed: Download Now (the zip: reinstall), in this dialog only
        self.can_update = False
        u.SetWindowTextW(self.controls[ID_DOWNLOAD], DOWNLOAD_NOW)
        self._say(UPDATE_FAILED, True)
        u.EnableWindow(self.controls[ID_DOWNLOAD], True)

    def _on_prepared(self, start=None):
        done = self.prepared_result
        if isinstance(done, BaseException):
            self._failed()
            self.prepared.set()
            return
        self._say(RESTARTING.format(self.latest.version), False)
        self.prepared.set()
        from . import selfupdate
        try:
            # (the app quits; the helper swaps the files and starts it)
            (start or selfupdate.start)(done, hwnd=self.hwnd, log=self._log_line)
        except Exception as exc:  # noqa: BLE001 - shown, never stuck on "Restarting"
            import shutil
            shutil.rmtree(done, ignore_errors=True)
            self._log_line(stamp(f"FAILED: {getattr(exc, 'strerror', None) or exc}; the update folder removed"))
            self._failed()

    @staticmethod
    def _dispatch(hwnd, msg, wp, lp):
        self = UpdateWindow.current
        if self is not None and self.hwnd == hwnd:
            try:
                r = self._on_message(msg, wp, lp)
            except Exception:
                r = None
            if r is not None:
                return r
        return u.DefWindowProcW(hwnd, msg, wp, lp)

    def _on_message(self, msg, wp, lp):
        if msg == WM_APP_CHECKED:
            self._show_result()
            return 0
        if msg == WM_APP_PREPARED:
            if self._take_prepared():
                self._on_prepared()
            return 0
        if msg == WM_APP_LOG:
            self._show_lines()
            return 0
        if msg == WM_NOTIFY:
            hdr = _NMHDR.from_address(lp)
            if hdr.idFrom == ID_LINK and hdr.code in (NM_CLICK, NM_RETURN):
                n.shell32.ShellExecuteW(None, "open", REPO_URL, None, None, 1)
                return 0
            return None
        if msg == n.WM_COMMAND:
            cid = wp & 0xFFFF
            if cid == ID_DOWNLOAD:
                self.press()
            elif cid in (IDOK, IDCANCEL):
                u.DestroyWindow(self.hwnd)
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
            _leave(self)
            for f in self.fonts:
                g.DeleteObject(f)
            self.fonts = []
            self.hwnd = None
            if UpdateWindow.current is self:
                UpdateWindow.current = None
            return 0
        return None
