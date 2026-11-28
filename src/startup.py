import os
import winreg

from . import native as n

# Start With Windows = "AmbiMouse.lnk" in the user's Startup folder, written by shortcut.py: target AmbiMouse.pyw itself
# (started by the .pyw association; the Startup Apps page lists it as "AmbiMouse.pyw"), or this Python's pythonw.exe by
# full path when no windowless Python opens .pyw files. On = it exists and the Startup Apps page hasn't turned it off.
# The HKCU Run value of older versions is moved to the shortcut at start (an entry turned off stays off). Never anything
# in test mode.
VALUE = "AmbiMouse"
LNK = VALUE + ".lnk"
FLAGS = "-I -S -B"   # isolated, no site, no .pyc (-OO would recompile the stdlib each start: slower)
LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "AmbiMouse.pyw")
CSIDL_STARTUP = 0x0007
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_RUN = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
APPROVED_FOLDER = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
HKCU = winreg.HKEY_CURRENT_USER


def can_manage():
    return not os.environ.get("AMBIMOUSE_DATA")


def path():
    return os.path.join(n.shell_folder(CSIDL_STARTUP), LNK)


def _exists():
    try:
        return os.path.isfile(path())
    except OSError:
        return False


def _value(key, name):
    try:
        with winreg.OpenKey(HKCU, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _delete(key, name):
    try:
        with winreg.OpenKey(HKCU, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:   # (no key or no value)
        pass


def _turned_off(key, name):   # StartupApproved: first byte odd (01 page, 03/07 older) = off; even or no value = on
    v = _value(key, name)
    return isinstance(v, bytes) and len(v) > 0 and v[0] & 1 == 1


def enabled():
    return _exists() and not _turned_off(APPROVED_FOLDER, LNK)


def _drop_run():
    _delete(RUN_KEY, VALUE)
    _delete(APPROVED_RUN, VALUE)


def target():   # (exe, args) of the shortcut: the .pyw when its association starts it, else shortcut.target(); OSError
    from . import shortcut
    if shortcut.pyw_opener():
        return LAUNCHER, ""
    return shortcut.target()


def set_enabled(on):   # the state after; OSError if the shortcut couldn't be written or deleted
    if not can_manage():
        return enabled()
    from . import shortcut
    lnk = path()
    if on:
        try:
            tgt = target()
        except OSError:
            return enabled()   # (no windowless Python: never turned on)
        if not (shortcut.is_current(lnk, tgt) or shortcut.create(lnk, tgt)):
            raise OSError("The Startup folder shortcut could not be written.")
    elif not shortcut.remove(lnk):
        raise OSError("The Startup folder shortcut could not be deleted.")
    _delete(APPROVED_FOLDER, LNK)   # (on: clears an off mark of the Startup Apps page)
    _drop_run()
    return enabled()


def refresh():   # at start: old Run value moved to the shortcut; an outdated shortcut rewritten
    if not can_manage():
        return
    if _value(RUN_KEY, VALUE) is not None and not _turned_off(APPROVED_RUN, VALUE):
        set_enabled(True)   # (the Run value stays when no shortcut can be made)
        return
    _drop_run()
    if _exists():
        from . import shortcut
        lnk = path()
        try:
            tgt = target()
        except OSError:
            return
        if not shortcut.is_current(lnk, tgt):
            shortcut.create(lnk, tgt)
