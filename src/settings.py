import os

from . import datafolder

DEFAULTS = {"Inverted": [], "ScrollInverted": [], "Paused": False, "ShowAdvanced": False, "FastInput": False, "StartMenu": False,
            "ShowConsole": False}
_data = None


def path():
    return os.path.join(datafolder.settle(), datafolder.SETTINGS_FILE)


def _clean(raw):
    data = dict(DEFAULTS)
    for name in ("Inverted", "ScrollInverted"):
        ids = raw.get(name)
        if isinstance(ids, list):
            data[name] = sorted({str(x).upper() for x in ids})
    for name in ("Paused", "ShowAdvanced", "FastInput", "StartMenu", "ShowConsole"):
        if isinstance(raw.get(name), bool):
            data[name] = raw[name]
    return data


def _load():
    global _data
    if _data is None:
        try:
            _data = _clean(datafolder.read_file(path()))
        except (OSError, ValueError):
            _data = dict(DEFAULTS)
    return _data


def forget():
    global _data
    _data = None


def get(name):
    return _load()[name]


def set(name, value):  # noqa: A001 - settings.set like DisplayDesktop's
    _load()[name] = sorted(set_of(value)) if name in ("Inverted", "ScrollInverted") else value
    write()


def write():
    data = _load()
    stored = {k: v for k, v in data.items() if v != DEFAULTS[k]}
    try:
        p = path()
        if not stored:
            if os.path.exists(p):
                os.remove(p)
            return
        import json
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(stored, f, indent=2)
        os.replace(tmp, p)
    except OSError:
        pass


def load():
    return set_of(get("Inverted")), get("Paused")


def set_of(items):
    return {str(x).upper() for x in items}


def save(inverted, paused):
    data = _load()
    data["Inverted"] = sorted(set_of(inverted))
    data["Paused"] = paused
    write()
