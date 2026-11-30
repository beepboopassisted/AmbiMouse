LEFT = "L"
RIGHT = "R"
WHEEL = "W"      # the vertical wheel: its `down` is the delta (one event, nothing held)
OTHER = {LEFT: RIGHT, RIGHT: LEFT}
NOW = object()   # raw(before=NOW): the device before is last_device now


class Swapper:
    def __init__(self, timeout_ms=150):
        self.timeout_ms = timeout_ms
        self.inverted = set()      # device ids whose buttons are swapped
        self.scroll = set()        # device ids whose wheel is also reversed while their buttons are swapped
        self.paused = False
        self.last_device = None    # last device seen in raw input
        self.pending = []     # (button, down, tick_ms) swallowed by the hook
        self.early = []       # (button, down, device, tick_ms, device seen before it) raw before its hook
        # downs still held, oldest first: [device (None = only guessed), button, sent, guessed device];
        # sent None = a gone mouse's up still pending (that up then sends nothing)
        self.held = []

    @property
    def active(self):
        return not self.paused and bool(self.inverted)

    @property
    def wheel_active(self):
        return not self.paused and not self.inverted.isdisjoint(self.scroll)

    def _holds(self, button):
        return any(h[1] == button for h in self.held)

    def hook(self, button, down, tick, can_pass=False):
        # can_pass: nothing of ours is still waiting to be sent, so letting this event through keeps the order
        if button == WHEEL and not self.pending:
            return self._wheel_now(down)
        self._prune(tick)
        e = self._take_early(button, down)
        if not (self.pending or self.active or self._holds(button)):
            return False, []
        if e is None:
            self.pending.append((button, down, tick))
            return True, []
        device, before = e
        out = []
        for b, d, _ in self.pending:   # (older: the mouse before)
            out += self._resolve(b, d, before, True)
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
                    out += self._resolve(*self.pending.pop(0)[:2], before, True)
                self.pending.pop(0)
                if device is None:   # (unreadable device: a guess)
                    out += self._resolve(button, down, before, True)
                else:
                    out += self._resolve(button, down, device)
                while self.pending and self.pending[0][0] == WHEEL:   # (a wheel behind it: by the mouse in use)
                    out += self._resolve(WHEEL, self.pending.pop(0)[1], self.last_device, True)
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
            b, d, _ = self.pending.pop(0)
            out += self._resolve(b, d, self.last_device, True)
        self._drop_gone()
        return out

    def flush(self):
        out = []
        for b, d, _ in self.pending:
            out += self._resolve(b, d, self.last_device, True)
        self.pending.clear()
        self.early.clear()
        out += [(h[2], False) for h in self.held if h[2] is not None]
        self.held.clear()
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
                out.append((h[2], False))
                ups = sum(1 for p in self.pending if p[0] == h[1] and p[1] is False)
                if ups > sum(1 for g in held if g[1] == h[1] and g[2] is None):
                    held.append([dev, h[1], None, dev])
        return out

    def _drop_gone(self):
        # markers of gone mice whose button has no pending up left
        held = self.held
        if held and any(h[2] is None for h in held):
            ups = {p[0] for p in self.pending if not p[1] and p[0] != WHEEL}
            held[:] = [h for h in held if h[2] is not None or h[1] in ups]

    def _resolve(self, button, down, device, guessed=False):
        # guessed: the device is only a guess (no raw input matched this event); such a down is held
        # as device None, so the real up of any mouse can still find it
        if button == WHEEL:   # (the hook's delta, reversed for a swapped mouse picked in Invert Scrolling)
            flip = not self.paused and device in self.inverted and device in self.scroll
            return [(WHEEL, -down if flip else down)]
        held = self.held
        if down:
            swap = not self.paused and device in self.inverted
            sent = OTHER[button] if swap else button
            out = []
            if not guessed:   # a down still held on this mouse lost its up: drop it (let go if it differs)
                h = next((h for h in held if h[0] == device and h[1] == button and h[2] is not None), None)
                if h is not None:
                    held.remove(h)
                    if h[2] != sent:
                        out.append((h[2], False))
            held.append([None if guessed else device, button, sent, device])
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
        return [] if h[2] is None else [(h[2], False)]
