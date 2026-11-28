import os
import winreg

KEY = r"Software\AmbiMouse"
VALUE_NAME = "DataFolder"
DIR_NAME = "AmbiMouse"
DATA_ENV = "AMBIMOUSE_DATA"
SETTINGS_FILE = "settings.json"
FILES = (SETTINGS_FILE,)       # what a move copies, replaces and deletes; other files are never touched
STAGED = ".moving"             # a file copied by move_to, until every copy is made
BACKUP = ".replaced"           # a file of the new folder that move_to replaces, until the move is done
_variable = None


def _var_re():
    global _variable
    if _variable is None:
        import re
        _variable = re.compile(r"%[^%\\/]+%")
    return _variable

_in_use = None                 # the folder this run uses
unreachable = None             # the chosen folder this run could not reach at start (default used)


def is_test_mode():
    return bool(os.environ.get(DATA_ENV))


def default_folder():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), DIR_NAME)


def _full_path(folder):
    return bool(folder) and bool(os.path.splitdrive(folder)[0]) and os.path.isabs(folder)


def chosen_folder():
    if is_test_mode():
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            value = winreg.QueryValueEx(key, VALUE_NAME)[0]
    except OSError:
        return None
    return value if isinstance(value, str) and _full_path(value) else None


def current():
    return os.environ.get(DATA_ENV) or _in_use or chosen_folder() or default_folder()


def settle():
    global _in_use, unreachable
    test = os.environ.get(DATA_ENV)
    if test:
        os.makedirs(test, exist_ok=True)
        return test
    if _in_use is not None:
        return _in_use
    folder = chosen_folder() or default_folder()
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        if same(folder, default_folder()):
            raise
        unreachable = folder
        folder = default_folder()
        os.makedirs(folder, exist_ok=True)
    _in_use = folder
    return folder


SHOWN_VARIABLES = ("LOCALAPPDATA", "APPDATA", "USERPROFILE")  # the longest one holding the folder wins


def expand(text):
    if "%" not in text:
        return text.strip()
    return _var_re().sub(lambda m: os.environ.get(m.group(0)[1:-1], m.group(0)), text.strip())


def shown(folder):
    norm = os.path.normpath(folder)
    best = None   # the longest (most specific) variable folder that holds it
    for var in SHOWN_VARIABLES:
        base = os.environ.get(var)
        if not base:
            continue
        base = os.path.normpath(base)
        nb = os.path.normcase(base)
        inside = os.path.normcase(norm) == nb or os.path.normcase(norm).startswith(nb.rstrip("\\") + "\\")
        if inside and (best is None or len(base) > len(best[1])):
            best = (var, base)
    if best is None:
        return norm
    var, base = best
    return f"%{var}%" + norm[len(base):]


def same(a, b):
    return os.path.normcase(os.path.normpath(expand(a))) == os.path.normcase(os.path.normpath(expand(b)))


def same_on_disk(a, b):
    if same(a, b):
        return True
    try:
        return os.path.samefile(os.path.normpath(expand(a)), os.path.normpath(expand(b)))
    except (OSError, ValueError):
        return False


def is_default(folder=None):
    return same(folder or current(), default_folder())


def default_in_use():
    return is_default() and (is_test_mode() or chosen_folder() is None)


class _Ctx:   # what json's C scanner reads (json.JSONDecoder() defaults)
    strict, object_hook, object_pairs_hook, parse_float, parse_int, parse_constant = True, None, None, float, int, float


_scan = None


def _loads(text):
    # json.loads without importing json + re (~5 ms at start): json's own C scanner; json itself when that fails
    global _scan
    try:
        if _scan is None:
            from _json import make_scanner
            _scan = make_scanner(_Ctx)
        ws = " \t\n\r"
        data, end = _scan(text, len(text) - len(text.lstrip(ws)))
        if not text[end:].strip(ws):
            return data
    except Exception:  # noqa: BLE001 - json.loads below gives the real result or error
        pass
    import json
    return json.loads(text)


def read_file(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        data = _loads((raw[3:] if raw[:3] == b"\xef\xbb\xbf" else raw).decode("utf-8"))   # (utf-8-sig: no codec import)
    except RecursionError:   # (nested too deep)
        raise ValueError("Damaged") from None
    if not isinstance(data, dict):
        raise ValueError("not a settings object")
    return data


def has_data(folder):
    folder = os.path.normpath(expand(folder))
    for name in FILES:
        path = os.path.join(folder, name)
        try:
            read_file(path)
            return True
        except FileNotFoundError:
            continue
        except ValueError:
            continue
        except OSError:
            if os.path.lexists(path):
                return True
    return False


def unreadable_in(folder):
    folder = os.path.normpath(expand(folder))
    bad = []
    for name in FILES:
        try:
            read_file(os.path.join(folder, name))
        except ValueError:
            bad.append((name, "Damaged"))
        except OSError:
            pass
    return bad


def problem(folder):
    folder = expand(folder)
    if "%" in folder and _var_re().search(folder):
        return "Unknown variable in the folder."
    if not _full_path(folder):
        return "Enter a full folder path (for example D:\\AmbiMouse)."
    if os.path.exists(folder) and not os.path.isdir(folder):
        return "That is a file, not a folder."
    return None


def _store(folder):
    if folder is None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0,
                                winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
                subkeys, values, _ = winreg.QueryInfoKey(key)
        except OSError:
            return
        if subkeys == 0 and values == 0:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
            except OSError:
                pass
        return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, folder)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _made_levels(folder):
    levels, cur = [], os.path.normpath(folder)
    while cur and not os.path.exists(cur):
        levels.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return levels


def move_to(new, switch=None, keep_new=False):
    global _in_use, unreachable
    if is_test_mode():
        raise OSError("not in test mode")
    reason = problem(new)
    if reason:
        raise OSError(reason)
    new = os.path.normpath(expand(new))
    old = current()
    old_works = os.path.isdir(old)
    if same_on_disk(old, new):
        # nothing to move; the choice is still made (Default after a fall-back forgets the chosen one)
        _store(None if same(new, default_folder()) else new)
        if same(new, default_folder()):
            unreachable = None
        return new
    made = _made_levels(new)
    staged, replaced, removed, placed = [], [], [], []
    junk = {name for name, _ in unreadable_in(old)} if old_works else set()
    probe = os.path.join(new, ".ambimouse-write-test")
    import shutil
    try:
        os.makedirs(new, exist_ok=True)
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        for name in FILES:
            src = os.path.join(old, name)
            if not keep_new and old_works and name not in junk and os.path.isfile(src):
                staged.append(name)
                shutil.copy2(src, os.path.join(new, name + STAGED))
        for name in FILES:  # the new folder's own files are kept aside until the move is done
            dst = os.path.join(new, name)
            if not keep_new and os.path.isfile(dst):
                os.replace(dst, dst + BACKUP)
                (replaced if name in staged else removed).append(name)
        for name in staged:
            dst = os.path.join(new, name)
            os.replace(dst + STAGED, dst)
            placed.append(name)
        _store(None if same(new, default_folder()) else new)
    except OSError:
        for name in staged:
            _remove(os.path.join(new, name + STAGED))
        for name in placed:
            if name not in replaced:
                _remove(os.path.join(new, name))
        for name in replaced + removed:
            try:
                os.replace(os.path.join(new, name) + BACKUP, os.path.join(new, name))
            except OSError:
                pass
        _remove(probe)
        for level in made:  # deepest first; a folder that isn't empty stays
            try:
                os.rmdir(level)
            except OSError:
                break
        raise
    for name in replaced + removed:
        _remove(os.path.join(new, name + BACKUP))
    _in_use = new
    unreachable = None
    if switch is not None:
        try:
            switch(new)
        except Exception:  # noqa: BLE001 - the move stands: the folder has changed by then
            pass
    if old_works:
        for name in FILES:
            if name in junk:
                continue
            _remove(os.path.join(old, name))
            _remove(os.path.join(old, name + ".tmp"))
        try:
            if os.path.isdir(old) and not os.listdir(old):
                os.rmdir(old)
        except OSError:
            pass
    return new
