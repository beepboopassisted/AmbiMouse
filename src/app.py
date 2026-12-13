import sys

from . import native as n


def _box(text):
    n.user32.MessageBoxW(None, text, "AmbiMouse", 0x10)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if sys.version_info < (3, 10):
        _box("AmbiMouse needs Python 3.10 or newer.")
        return 1
    try:  # (everything inside: an error before the tray exists is shown too, pythonw has no console)
        # per-monitor DPI aware (sharp Settings dialog); -4 = DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        n.user32.SetProcessDpiAwarenessContext(-4)
        from . import tray
        if argv[:1] == ["--quit"]:
            return 0 if tray.quit_running() else 1
        if argv:
            _box("Usage: AmbiMouse.pyw [--quit]")
            return 1
        return tray.main()
    except Exception:
        import traceback
        _box("AmbiMouse stopped:\n\n" + traceback.format_exc())
        return 1
