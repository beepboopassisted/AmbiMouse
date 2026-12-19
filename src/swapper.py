LEFT = "L"
RIGHT = "R"
WHEEL = "W"      # the vertical wheel: its `down` is the delta (one event, nothing held)
TILT = "T"       # the horizontal wheel (tilt): its `down` is the delta (> 0 right), one event, nothing held
# what Remap Buttons can give keys (pressed instead on a swapped mouse): the side buttons (XBUTTON1 / XBUTTON2),
# the wheel tilted left / right (a touchpad mouse's two-finger swipe left / right: the same events)
BACK, FORWARD = "Back", "Forward"
SCROLL_LEFT, SCROLL_RIGHT = "Scroll Left", "Scroll Right"
# a touchpad mouse's swipes up / down: its own keyboard part sends Windows' shortcuts for them, Win + Tab (Task View)
# and Win + D (show desktop); only those from a checked mouse's keyboard part are remapped
SWIPE_UP, SWIPE_DOWN = "Swipe Up", "Swipe Down"
OTHER = {LEFT: RIGHT, RIGHT: LEFT}
SIDE = (BACK, FORWARD)
TILTS = (SCROLL_LEFT, SCROLL_RIGHT)
SWIPES = (SWIPE_UP, SWIPE_DOWN)
NOTCH = 120      # WHEEL_DELTA: a swipe presses its keys once it has tilted this far one way (finer deltas add up)
SWIPE_MS = 300   # tilts at most this far apart are one swipe (a two-finger swipe, a held tilt): one press
NOW = object()   # raw(before=NOW): the device before is last_device now
WIN_KEYS = (0x5B, 0x5C)                    # VK_LWIN, VK_RWIN
SWIPE_KEYS = {0x09: SWIPE_UP, 0x44: SWIPE_DOWN}   # the key pressed with Win: Tab, D
MASK_KEY = 0xE8   # an unassigned key pressed before a held Win is let go: Win down and up alone would open Start
WAIT = object()   # the Win key's keyboard isn't known yet (its raw input not read)
EAT_MS = 1000     # a swallowed key's repeats and up are swallowed when they come within this
# a Win down this long after the last one (first or repeat) is a new press: its up was never seen (Win+L: it
# came on the lock screen, where no hook runs). Repeats come every ~30 ms after Windows' repeat delay (at most 1 s)
WIN_REPEAT_MS = 1500


class Swapper:
    def __init__(self, timeout_ms=150):
        self.timeout_ms = timeout_ms
        self.inverted = set()      # device ids of the mice checked in the tray menu: their buttons swapped (`clicks`)
        # Invert Mouse Clicks (Settings; user's): the checked mice's left / right buttons swapped; off: their clicks
        # pass untouched, only Remap Buttons and Invert Scrolling act on them
        self.clicks = True
        self.scroll = set()        # device ids whose wheel is also reversed while their buttons are swapped
        # {BACK / FORWARD / SCROLL_LEFT / SCROLL_RIGHT / SWIPE_UP / SWIPE_DOWN: keys}: pressed instead on a swapped
        # mouse (a tuple of key codes, pressed in order while the button is down and let go in reverse when it comes
        # up; a swipe presses and lets go once; () = Do Nothing: taken, nothing pressed)
        self.keys = {}
        # the keyboard hook's state (Swipe Up / Down): the Win key held [key code, the mice of its keyboard
        # (frozenset; WAIT = not read yet), tick, tick of its last down (repeats)]; a Win down's raw input that came
        # before its hook (vk, mice, tick);
        # keys swallowed until the Win's keyboard is known (code, down, tick), in order; {vk: [tick of its last
        # down, its up swallowed too]} of a swipe's keys: their repeats are swallowed (the Win's up passes: Windows
        # already has it up and an extra up does nothing, so a Win never sticks if our injected up is lost)
        self.kwin = None
        self.kearly = None
        self.kpending = []
        self.keat = {}
        self._tilt_sum = 0         # this swipe's tilt so far (one way); None = its keys pressed, the rest swallowed
        self._tilt_at = 0          # tick of the last remapped tilt
        self.paused = False
        self.last_device = None    # last device seen in raw input
        self.pending = []     # (button, down, tick_ms) swallowed by the hook
        self.early = []       # (button, down, device, tick_ms, device seen before it) raw before its hook
        # downs still held, oldest first: [device (None = only guessed), button, sent, guessed device];
        # sent None = a gone mouse's up still pending (that up then sends nothing)
        self.held = []

    @property
    def picked(self):   # a mouse checked, not paused: Remap Buttons and Invert Scrolling act on the checked mice
        return not self.paused and bool(self.inverted)

    @property
    def active(self):   # the checked mice's left / right clicks swapped (Invert Mouse Clicks)
        return self.clicks and self.picked

    @property
    def wheel_active(self):
        return not self.paused and not self.inverted.isdisjoint(self.scroll)

    @property
    def side_active(self):   # Back / Forward have keys and a mouse is checked
        return self.picked and (BACK in self.keys or FORWARD in self.keys)

    @property
    def tilt_active(self):
        return self.picked and (SCROLL_LEFT in self.keys or SCROLL_RIGHT in self.keys)

    @property
    def swipe_active(self):   # Swipe Up / Down have keys and a mouse is checked: the keyboard is watched
        return self.picked and (SWIPE_UP in self.keys or SWIPE_DOWN in self.keys)

    def key_hook(self, code, down, tick):
        # the keyboard hook (keys not injected; code = vk | scan << 8 | extended << 16) -> (swallow, events). Win
        # passes untouched: its keyboard is known only from its raw input, just after. Tab / D while it is held: a
        # swipe when that keyboard is a checked mouse's own part and the swipe has keys (swallowed: Start kept shut
        # with MASK_KEY, Win let go, the keys pressed and let go); not known yet: they wait for it, in order
        vk = code & 0xFF
        if self.kpending:
            self.kpending.append((code, down, tick))
            return True, []
        eat = self.keat
        e = eat.get(vk)
        if e is not None:
            if tick - e[0] > EAT_MS:   # (its up was lost: this is a new press)
                del eat[vk]
            elif down:   # (a repeat, held: swallowed as long as they keep coming)
                e[0] = tick
                return True, []
            else:
                del eat[vk]
                if e[1]:
                    return True, []
        win = self.kwin
        if vk in WIN_KEYS:
            if not down:
                if win is not None and win[0] & 0xFF == vk:
                    self.kwin = None
            elif win is None or win[0] & 0xFF != vk or tick - win[3] > WIN_REPEAT_MS:
                e = self.kearly
                mice = e[1] if e is not None and e[0] == vk and 0 <= tick - e[2] <= self.timeout_ms else WAIT
                self.kearly = None
                self.kwin = [code, mice, tick, tick]
            else:   # (a repeat keeps it)
                win[3] = tick
            return False, []
        side = SWIPE_KEYS.get(vk)
        if side is None or not down or win is None or not self.active or side not in self.keys:
            return False, []
        if win[1] is WAIT:
            if tick - win[2] > self.timeout_ms:   # (its raw input never came: not a mouse's)
                win[1] = frozenset()
                return False, []
            self.kpending.append((code, down, tick))
            return True, []
        if self.inverted.isdisjoint(win[1]):
            return False, []
        keys = self.keys[side]
        self.kwin = None
        eat[vk], eat[win[0] & 0xFF] = [tick, True], [tick, False]
        return True, [((MASK_KEY,), True), ((MASK_KEY,), False), ((win[0],), False)] + \
            ([(keys, True), (keys, False)] if keys else [])

    def key_raw(self, mice, vk, tick):
        # a Win down's raw input names its keyboard: mice = the mice of that device (a mouse's own keyboard part).
        # Not the press waiting for it (none, or one left over from an up never seen): kept for its hook (kearly)
        win = self.kwin
        if win is not None and tick - win[3] <= WIN_REPEAT_MS:
            if win[1] is WAIT and win[0] & 0xFF == vk:
                win[1] = mice
                return self._key_replay()
            return []   # (a repeat's, or another Win key's while one is held)
        self.kearly = (vk, mice, tick)
        return []

    def key_unread(self):
        # the Win down just seen was swallowed (it waited, or went out behind keys sent first): a swallowed key gets
        # no raw input (measured), so its keyboard is never named; not a mouse's (nothing waits for it)
        win = self.kwin
        if win is not None and win[1] is WAIT:
            win[1] = frozenset()

    def _key_replay(self):
        # the keys that waited, decided again in order (a key not taken is sent again as it was)
        out = []
        pend, self.kpending = self.kpending, []
        for code, down, tick in pend:
            swallow, got = self.key_hook(code, down, tick)
            if not swallow and down and code & 0xFF in WIN_KEYS:
                self.key_unread()
            out += got if swallow else [((code,), down)]
        return out

    def key_expire(self, tick):
        # the Win's raw input never came: not a mouse's (what waited is sent again)
        if not self.kpending or tick - self.kpending[0][2] < self.timeout_ms:
            return []
        return self._key_unknown()

    def _key_unknown(self):
        win = self.kwin
        if win is not None and win[1] is WAIT:
            win[1] = frozenset()
        return self._key_replay()

    def key_reset(self):   # (the keyboard hook removed)
        self.kwin = self.kearly = None
        self.kpending = []
        self.keat = {}

    def _holds(self, button):
        return any(h[1] == button for h in self.held)

    def busy(self, buttons):   # a button of these held or pending (its up must still be taken)
        return any(h[1] in buttons for h in self.held) or any(p[0] in buttons for p in self.pending)

    def hook(self, button, down, tick, can_pass=False):
        # can_pass: nothing of ours is still waiting to be sent, so letting this event through keeps the order
        if button == WHEEL and not self.pending:
            return self._wheel_now(down)
        if button == TILT and not self.pending:
            return self._tilt_now(down, tick)
        self._prune(tick)
        e = self._take_early(button, down)
        if not (self.pending or (self.active if button in OTHER else self.side_active) or self._holds(button)):
            return False, []
        if e is None:
            self.pending.append((button, down, tick))
            return True, []
        device, before = e
        out = []
        for b, d, t in self.pending:   # (older: the mouse before)
            out += self._resolve(b, d, before, True, t)
        self.pending.clear()
        out += self._resolve(button, down, device)
        self._drop_gone()
        if can_pass and out == [(button, down)]:   # sent as it is: passed through untouched, no copy sent
            return False, []
        return True, out

    def _wheel_now(self, delta):
        # the wheel is decided at once, never held back: its mouse = the last one seen in raw input (its own
        # wheel raw input counts like a move, so the mouse being used). Only a swapped mouse picked in Invert
        # Scrolling is reversed (swallowed, sent reversed); every other wheel passes untouched
        device = self.last_device
        if not self.paused and device in self.scroll and device in self.inverted:
            return True, [(WHEEL, -delta)]
        return False, []

    def _tilt_now(self, delta, tick):
        # as the wheel: decided at once by the mouse in use (a tilt's raw input is a move to us)
        out = self._tilt(self.last_device, delta, tick)
        return (False, []) if out is None else (True, out)

    def _tilt(self, device, delta, tick):
        # a swapped mouse's tilt with keys: those keys pressed and let go once per swipe (tilts at most SWIPE_MS
        # apart), when it has come a notch one way; the rest of that swipe swallowed, either way (None = not
        # remapped: passes untouched)
        if self.paused or not delta or device not in self.inverted:
            return None
        keys = self.keys.get(SCROLL_RIGHT if delta > 0 else SCROLL_LEFT)
        if keys is None:
            return None
        total = self._tilt_sum if tick - self._tilt_at <= SWIPE_MS else 0   # (after a pause: the next swipe)
        self._tilt_at = tick
        if total is None:
            return []
        total = total + delta if (total > 0) == (delta > 0) else delta   # (the other way: anew)
        if -NOTCH < total < NOTCH:
            self._tilt_sum = total
            return []
        self._tilt_sum = None
        return [(keys, True), (keys, False)] if keys else []   # (Do Nothing: swallowed)

    def raw(self, device, button, down, tick=0, before=NOW):
        # before: the device seen before this WM_INPUT (one WM_INPUT can carry several buttons)
        if before is NOW:
            before = self.last_device
        if device is not None:
            self.last_device = device
        for i, (b, d, _) in enumerate(self.pending):
            if b == button and (d == down or b == WHEEL):
                out = []
                for _ in range(i):
                    b, d, t = self.pending.pop(0)
                    out += self._resolve(b, d, before, True, t)
                self.pending.pop(0)
                if device is None:   # (unreadable device: a guess)
                    out += self._resolve(button, down, before, True)
                else:
                    out += self._resolve(button, down, device)
                while self.pending and self.pending[0][0] in (WHEEL, TILT):   # (a wheel behind it: by the mouse in use)
                    b, d, t = self.pending.pop(0)
                    out += self._resolve(b, d, self.last_device, True, t)
                self._drop_gone()
                return out
        if device is not None and button != WHEEL:   # hook not seen yet: it will match this (a wheel never waits)
            self._prune(tick)
            self.early.append((button, down, device, tick, before))
        return []

    def _take_early(self, button, down):
        for i, (b, d, device, _, before) in enumerate(self.early):
            if b == button and (d == down or b == WHEEL):
                for _ in range(i + 1):
                    self.early.pop(0)
                return device, before
        return None

    def _prune(self, tick):
        while self.early and (tick - self.early[0][3] > self.timeout_ms or len(self.early) > 16):
            self.early.pop(0)

    def moved(self, device):
        if device is not None:
            self.last_device = device

    def expire(self, tick):
        out = []
        while self.pending and tick - self.pending[0][2] >= self.timeout_ms:
            b, d, t = self.pending.pop(0)
            out += self._resolve(b, d, self.last_device, True, t)
        self._drop_gone()
        return out + self.key_expire(tick)

    def flush(self):
        out = []
        for b, d, t in self.pending:
            out += self._resolve(b, d, self.last_device, True, t)
        self.pending.clear()
        self.early.clear()
        out += [(h[2], False) for h in self.held if h[2]]
        self.held.clear()
        while self.kpending:   # (keys that waited: sent again as they were)
            out += self._key_unknown()
        self.key_reset()
        return out

    def release_absent(self, present):
        # downs held by mice that are gone (unplugged, battery, out of range): let go. A swallowed up of
        # that button still pending may be theirs: a marker [device, button, None, device] takes it when it
        # resolves to that mouse (raw or guess), so it can't release another mouse's button
        out = []
        held = self.held
        for h in list(held):
            dev = h[0] if h[0] is not None else h[3]
            if h[2] is not None and dev is not None and dev not in present:
                held.remove(h)
                if h[2]:   # (Do Nothing pressed nothing)
                    out.append((h[2], False))
                ups = sum(1 for p in self.pending if p[0] == h[1] and p[1] is False)
                if ups > sum(1 for g in held if g[1] == h[1] and g[2] is None):
                    held.append([dev, h[1], None, dev])
        return out

    def _drop_gone(self):
        # markers of gone mice whose button has no pending up left
        held = self.held
        if held and any(h[2] is None for h in held):
            ups = {p[0] for p in self.pending if not p[1] and p[0] != WHEEL and p[0] != TILT}
            held[:] = [h for h in held if h[2] is not None or h[1] in ups]

    def _resolve(self, button, down, device, guessed=False, tick=0):
        # guessed: the device is only a guess (no raw input matched this event); such a down is held
        # as device None, so the real up of any mouse can still find it. tick: the event's own (a tilt's swipe)
        if button == WHEEL:   # (the hook's delta, reversed for a swapped mouse picked in Invert Scrolling)
            flip = not self.paused and device in self.inverted and device in self.scroll
            return [(WHEEL, -down if flip else down)]
        if button == TILT:    # (its keys, else the tilt itself again)
            out = self._tilt(device, down, tick)
            return [(TILT, down)] if out is None else out
        held = self.held
        if down:
            if button in OTHER:
                sent = OTHER[button] if self.clicks and not self.paused and device in self.inverted else button
            else:   # (Back / Forward: their keys on a swapped mouse (() = Do Nothing), else the button itself)
                sent = self.keys.get(button, button) if not self.paused and device in self.inverted else button
            out = []
            if not guessed:   # a down still held on this mouse lost its up: drop it (let go if it differs)
                h = next((h for h in held if h[0] == device and h[1] == button and h[2] is not None), None)
                if h is not None:
                    held.remove(h)
                    if h[2] != sent and h[2]:
                        out.append((h[2], False))
            held.append([None if guessed else device, button, sent, device])
            if sent:   # (Do Nothing: held, nothing pressed)
                out.append((sent, True))
            return out
        if guessed:   # the guessed mouse's down, else the oldest down of that button
            h = device is not None and next(
                (h for h in held if h[1] == button and (h[0] == device or h[3] == device)), None) or \
                next((h for h in held if h[1] == button), None)
        else:         # its own down, else a guessed one, else its down passed through untouched
            h = next((h for h in held if h[1] == button and h[0] == device), None) or \
                next((h for h in held if h[1] == button and h[0] is None), None)
        if h is None:
            return [(button, False)]
        held.remove(h)
        return [(h[2], False)] if h[2] else []   # (a gone mouse's marker, Do Nothing: nothing to let go)
