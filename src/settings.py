import os

from . import datafolder

# (InvertClicks: Invert Mouse Clicks, on by default)
DEFAULTS = {"Inverted": [], "ScrollInverted": [], "Paused": False, "ShowAdvanced": False, "FastInput": False, "StartMenu": False,
            "ShowConsole": False, "Keys": {}, "InvertClicks": True}
SIDES = ("Back", "Forward", "Scroll Left", "Scroll Right", "Swipe Up", "Swipe Down")   # (swapper's names)
MAX_KEYS = 8   # keys pressed together for one of them
_data = None


def path():
    return os.path.join(datafolder.settle(), datafolder.SETTINGS_FILE)


def _clean(raw):
    data = dict(DEFAULTS)
    for name in ("Inverted", "ScrollInverted"):
        ids = raw.get(name)
        if isinstance(ids, list):
            data[name] = sorted({str(x).upper() for x in ids})
    for name in ("Paused", "ShowAdvanced", "FastInput", "StartMenu", "ShowConsole", "InvertClicks"):
        if isinstance(raw.get(name), bool):
            data[name] = raw[name]
    if isinstance(raw.get("Keys"), dict):
        data["Keys"] = clean_keys(raw["Keys"])
    return data


def clean_keys(raw):
    # {"Back" / "Forward" / "Scroll Left" / "Scroll Right" / "Swipe Up" / "Swipe Down": [key codes]} (pressed
    # instead on the swapped mice; [] = Do Nothing): a key code = virtual key | scan code << 8 | extended << 16
    out = {}
    for side in SIDES:
        ks = raw.get(side)
        if isinstance(ks, (list, tuple)) and len(ks) <= MAX_KEYS and all(
                type(c) is int and 0 < c & 0xFF < 0xFF and 0 <= c < 1 << 17 for c in ks):
            out[side] = list(ks)
    return out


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
    _load()[name] = sorted(set_of(value)) if name in ("Inverted", "ScrollInverted") else \
        clean_keys(value) if name == "Keys" else value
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
