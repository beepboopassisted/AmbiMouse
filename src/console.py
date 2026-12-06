# "Show Console" (Settings > Advanced; setting ShowConsole, off by default): a console window with what AmbiMouse
# does (start, swaps, Pause, settings, errors). As DisplayDesktop's: NEVER attached to this process (closing an
# attached console ends its process at once, possibly with a button held down); a separate viewer process
# (python.exe) prints what it reads from a pipe:
# - closing the console window (or Ctrl+C in it) ends only the viewer; the app keeps running and the setting turns
#   off (a thread waits on the viewer's process and calls `on_closed`: no polling, nothing runs while idle);
# - the app never waits for the viewer: lines go to a queue that a background thread writes to the pipe;
# - the last HISTORY_LINES lines are kept, so a console opened later starts with recent history;
# - when the app exits, the viewer says so and stays open until Enter is pressed (errors stay readable).
# Loads nothing extra at start (no collections, subprocess, queue, threading): those come with the first viewer
import _thread
import os
import sys
import time

from . import datafolder, settings, startup

HISTORY_LINES = 500
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000
TITLE = "AmbiMouse console"
FAIL_TEXT = "The console could not be opened (python.exe was not found)."

# Runs in the viewer process: prints the raw UTF-8 it reads from stdin (the pipe) to its own console. A trailing
# NUL = the app closes the console on purpose (turned off): go away at once. End of the pipe without it = the app
# exited: say so and wait for Enter (argv[2] == "wait"; not in test mode, whose viewer has no window)
VIEWER_CODE = r"""
import ctypes, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
title, codepage = k["SetConsoleTitleW"], k["SetConsoleOutputCP"]
title.argtypes, title.restype = [ctypes.c_wchar_p], ctypes.c_int
codepage.argtypes, codepage.restype = [ctypes.c_uint], ctypes.c_int
title(sys.argv[1])
codepage(65001)
quiet = False
try:
    out = open("CONOUT$", "wb", buffering=0)
    while True:
        b = sys.stdin.buffer.read1(65536)
        if not b:
            break
        if b.endswith(b"\x00"):
            out.write(b[:-1])
            quiet = True
            break
        out.write(b)
    if not quiet and sys.argv[2] == "wait":
        out.write(b"\n[AmbiMouse has exited. Press Enter to close this window.]\n")
        open("CONIN$").readline()
except (KeyboardInterrupt, OSError):
    pass
"""

_lock = _thread.allocate_lock()
_history = []        # the last HISTORY_LINES lines
_viewer = None
_partial = {"out": "", "err": ""}
on_closed = None     # called (on the viewer's watcher thread) once the console window was closed by the user


def set_enabled(on):
    # Show Console: opens or closes the console and stores the choice; returns whether it is open now (False when
    # asked to open but python.exe wasn't found: the setting is then left as it was)
    if on:
        if not open_console():
            return False
        settings.set("ShowConsole", True)
        return True
    close_console()
    settings.set("ShowConsole", False)
    return False


def log(message):
    # one timestamped line; never raises, never blocks (the hook's thread may call it)
    try:
        line = f"[{time.strftime('%H:%M:%S')}] {message}"
        with _lock:
            _history.append(line)
            if len(_history) > HISTORY_LINES:
                del _history[0]
            v = _viewer
        if v is not None:
            v.send(line + "\n")
    except Exception:
        pass


class _Tee:
    # sys.stdout / sys.stderr: complete lines go to the log, everything still to the original stream if any
    def __init__(self, original, key):
        self._original = original
        self._key = key

    def write(self, s):
        if self._original is not None:
            try:
                self._original.write(s)
            except Exception:
                pass
        try:
            text = _partial[self._key] + s
            *lines, _partial[self._key] = text.split("\n")
            for line in lines:
                log(line.rstrip("\r"))
        except Exception:
            pass
        return len(s)

    def flush(self):
        if self._original is not None:
            try:
                self._original.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def capture_output():
    # at app start: print() and error tracebacks go to the log too
    if not isinstance(sys.stdout, _Tee):
        sys.stdout = _Tee(sys.stdout, "out")
    if not isinstance(sys.stderr, _Tee):
        sys.stderr = _Tee(sys.stderr, "err")


def _python_exe():
    # python.exe (with a console) of the Python running now, else the first python.exe in a PATH folder with a
    # drive or UNC root (never the current folder or a relative entry; a WindowsApps alias only if it runs)
    own = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "python.exe")
    if os.path.isfile(own):
        return own
    for d in (os.environ.get("PATH") or "").split(os.pathsep):
        drive = os.path.splitdrive(d)[0]
        if not drive or not (drive[1:2] != ":" or os.path.isabs(d)):
            continue
        found = os.path.join(d, "python.exe")
        if os.path.isfile(found) and ("\\windowsapps\\" not in os.path.normcase(found) or _alias_runs(found)):
            return found
    return None


_alias_works = {}   # a WindowsApps python.exe alias: runs a Python or not (asked once a run)


def _alias_runs(path):
    key = os.path.normcase(path)
    if key not in _alias_works:
        import subprocess
        try:
            _alias_works[key] = subprocess.run(
                [path, "-c", ""], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=0.5, creationflags=CREATE_NO_WINDOW).returncode == 0
        except subprocess.TimeoutExpired:
            _alias_works[key] = True   # (still starting: a real Python, cold; the install stub answers at once)
        except (OSError, subprocess.SubprocessError):
            _alias_works[key] = False
    return _alias_works[key]


class _Viewer:
    def __init__(self):
        import queue
        import subprocess
        exe = _python_exe()
        if exe is None:
            raise OSError("python.exe not found")
        test = datafolder.is_test_mode()   # (test runs never pop a window: a console without one)
        self.proc = subprocess.Popen([exe, *startup.FLAGS.split(), "-c", VIEWER_CODE, TITLE, "nowait" if test else "wait"],
                                     stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     close_fds=True, creationflags=CREATE_NO_WINDOW if test else CREATE_NEW_CONSOLE)
        self._queue = queue.SimpleQueue()
        self._closing = False   # closed by the app (turned off, exit): not "closed by the user"
        self._written = _thread.allocate_lock()   # held while the writer thread runs
        self._written.acquire()
        _thread.start_new_thread(self._pump, ())
        _thread.start_new_thread(self._watch, ())

    def send(self, text):
        self._queue.put(text.replace("\x00", "").encode("utf-8", "replace"))

    def _pump(self):
        pipe = self.proc.stdin
        try:
            while True:
                data = self._queue.get()
                if data is None:
                    break
                pipe.write(data)
                pipe.flush()
        except (OSError, ValueError):
            pass   # (the viewer is gone: the app keeps running)
        finally:
            try:
                pipe.close()
            except (OSError, ValueError):
                pass
            self._written.release()

    def _watch(self):
        # waits (blocked, no CPU) until the viewer ends; closed by the user → on_closed
        try:
            self.proc.wait()
        except Exception:
            return
        if not self._closing:
            fn = on_closed
            if fn is not None:
                try:
                    fn()
                except Exception:
                    pass

    def alive(self):
        return self.proc.poll() is None

    def close(self, app_exiting):
        # app_exiting: the viewer shows "AmbiMouse has exited" and waits for Enter; else it closes at once
        self._closing = True
        if not app_exiting:
            self._queue.put(b"\x00")   # (a trailing NUL: close quietly)
        self._queue.put(None)
        if self._written.acquire(timeout=1.0):   # (the last lines out; bounded: never holds the app up)
            self._written.release()
        if not app_exiting and self.alive():
            import subprocess
            try:
                self.proc.wait(1.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()   # (the viewer, never the app)


def is_open():
    with _lock:
        v = _viewer
    return v is not None and v.alive()


def open_console():
    # opens the console with recent history; returns whether it is open
    global _viewer
    if is_open():
        return True
    try:
        v = _Viewer()
    except OSError:
        return False
    with _lock:
        if _history:
            v.send("".join(line + "\n" for line in _history))   # (one write, not one per line)
        _viewer = v
    return True


def close_console(app_exiting=False):
    global _viewer
    with _lock:
        v, _viewer = _viewer, None
    if v is not None:
        v.close(app_exiting)


def closed_by_user():
    # True once if the console was closed from its own window (the setting then turns off)
    global _viewer
    with _lock:
        v = _viewer
        if v is None or v.alive():
            return False
        _viewer = None
    v.close(app_exiting=True)   # (ends its writer thread; the process is already gone)
    return True
