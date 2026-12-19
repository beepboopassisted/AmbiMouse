# Remap Buttons: the swapper's Back / Forward (both event orders, held, gone, paused, unchecked) and tilt (once
# per swipe, decided by the mouse in use, behind a pending click), Swipe Up / Down (Win + Tab / Win + D from a
# checked mouse's own keyboard part: both orders of the Win's hook and raw input, waiting, real keyboards, repeats,
# expire, flush), the Keys setting, the tray's hooks / raw input / SendInput for them (keyboard INPUTs), the
# FastInput stub's mask, and the Remap Buttons dialog (recording through its hook procedure called directly: no real
# keys pressed; test mode, fake mice).
import ctypes
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings, startup, tray  # noqa: E402
from src.swapper import BACK, FORWARD, LEFT, RIGHT, SCROLL_LEFT, SCROLL_RIGHT, SIDE, TILT, Swapper  # noqa: E402
from src.swapper import EAT_MS, MASK_KEY, SWIPE_DOWN, SWIPE_MS, SWIPE_UP, WIN_REPEAT_MS  # noqa: E402

A, B = "HID\\MOUSE_A\\1", "HID\\MOUSE_B\\1"
CTRL = 0xA2 | 0x1D << 8
WIN = 0x5B | 0x5B << 8 | 1 << 16
ARROW = 0x25 | 0x4B << 8 | 1 << 16   # (Left, extended)
F5 = 0x74 | 0x3F << 8
TAB = 0x09 | 0x0F << 8
DKEY = 0x44 | 0x20 << 8
K = (CTRL, WIN, ARROW)
TAP_K = [(K, True), (K, False)]
TAP_F5 = [((F5,), True), ((F5,), False)]
WIN_OFF = [((MASK_KEY,), True), ((MASK_KEY,), False), ((WIN,), False)]   # (Start kept shut, Win let go)
MINE, NOT_A_MOUSE = frozenset({A}), frozenset()   # (the mice of a keyboard's device)


class SwapperKeysTest(unittest.TestCase):
    def setUp(self):
        self.s = Swapper(timeout_ms=150)
        self.s.inverted = {A}
        self.s.keys = {BACK: K}

    def test_raw_first_presses_the_keys(self):
        s = self.s
        self.assertTrue(s.side_active)
        self.assertFalse(s.tilt_active)
        s.raw(A, BACK, True, 0)
        self.assertEqual(s.hook(BACK, True, 1, can_pass=True), (True, [(K, True)]))
        s.raw(A, BACK, False, 5)
        self.assertEqual(s.hook(BACK, False, 6, can_pass=True), (True, [(K, False)]))
        self.assertEqual(s.held, [])

    def test_hook_first_waits_for_its_raw_input(self):
        s = self.s
        self.assertEqual(s.hook(BACK, True, 0), (True, []))
        self.assertEqual(s.raw(A, BACK, True, 1), [(K, True)])
        self.assertEqual(s.hook(BACK, False, 2), (True, []))
        self.assertEqual(s.raw(A, BACK, False, 3), [(K, False)])

    def test_only_swapped_mice_and_sides_with_keys(self):
        s = self.s
        s.raw(B, BACK, True, 0)                                      # (B unchecked: passes untouched)
        self.assertEqual(s.hook(BACK, True, 1, can_pass=True), (False, []))
        s.raw(B, BACK, False, 2)
        self.assertEqual(s.hook(BACK, False, 3, can_pass=True), (False, []))
        s.raw(A, FORWARD, True, 4)                                   # (Forward has no keys)
        self.assertEqual(s.hook(FORWARD, True, 5, can_pass=True), (False, []))
        s.raw(A, FORWARD, False, 6)
        s.hook(FORWARD, False, 7, can_pass=True)
        self.assertEqual(s.hook(BACK, True, 8), (True, []))          # hook first, then B: the button itself again
        self.assertEqual(s.raw(B, BACK, True, 9), [(BACK, True)])

    def test_nothing_checked_nothing_remapped(self):
        s = self.s
        s.inverted = set()
        self.assertFalse(s.side_active)
        s.raw(A, BACK, True, 0)
        self.assertEqual(s.hook(BACK, True, 1), (False, []))

    def test_swap_and_keys_together(self):
        s = self.s
        s.raw(A, LEFT, True, 0)
        self.assertEqual(s.hook(LEFT, True, 1), (True, [(RIGHT, True)]))
        s.raw(A, BACK, True, 2)
        self.assertEqual(s.hook(BACK, True, 3), (True, [(K, True)]))

    def test_each_side_its_own_keys(self):
        s = self.s
        s.keys = {BACK: K, FORWARD: (F5,)}
        self.assertEqual(s.raw(A, FORWARD, True, 0), [])
        self.assertEqual(s.hook(FORWARD, True, 1), (True, [((F5,), True)]))
        self.assertEqual(s.raw(A, BACK, True, 2), [])
        self.assertEqual(s.hook(BACK, True, 3), (True, [(K, True)]))

    def test_paused_or_no_keys_passes(self):
        s = self.s
        s.paused = True
        self.assertFalse(s.side_active)
        s.raw(A, BACK, True, 0)
        self.assertEqual(s.hook(BACK, True, 1), (False, []))
        s.paused, s.keys = False, {SCROLL_LEFT: K}                    # (keys for the tilt only)
        self.assertFalse(s.side_active)
        s.raw(A, BACK, True, 2)
        self.assertEqual(s.hook(BACK, True, 3), (False, []))

    def test_up_lets_go_what_the_down_pressed(self):
        s = self.s
        s.raw(A, BACK, True, 0)
        self.assertEqual(s.hook(BACK, True, 1), (True, [(K, True)]))
        s.keys, s.paused, s.inverted = {BACK: (F5,)}, True, set()    # (changed, paused and unchecked mid-press)
        self.assertTrue(s.busy(SIDE))
        s.raw(A, BACK, False, 2)
        self.assertEqual(s.hook(BACK, False, 3), (True, [(K, False)]))
        self.assertFalse(s.busy(SIDE))

    def test_expire_guesses_the_last_mouse(self):
        s = self.s
        s.moved(A)
        self.assertEqual(s.hook(BACK, True, 0), (True, []))
        self.assertEqual(s.expire(200), [(K, True)])
        self.assertEqual(s.hook(BACK, False, 210), (True, []))
        self.assertEqual(s.expire(400), [(K, False)])

    def test_gone_mouse_and_exit_let_the_keys_go(self):
        s = self.s
        s.raw(A, BACK, True, 0)
        s.hook(BACK, True, 1)
        self.assertEqual(s.release_absent({B}), [(K, False)])
        s.raw(A, BACK, True, 2)
        s.hook(BACK, True, 3)
        self.assertEqual(s.flush(), [(K, False)])

    def test_busy(self):
        s = self.s
        self.assertFalse(s.busy(SIDE))
        s.hook(BACK, True, 0)
        self.assertTrue(s.busy(SIDE))                                # (pending)
        self.assertFalse(s.busy((LEFT, RIGHT)))

    def test_do_nothing(self):
        # () = Do Nothing: the button is taken and nothing is pressed (its up too), either order
        s = self.s
        s.keys = {BACK: ()}
        self.assertTrue(s.side_active)
        s.raw(A, BACK, True, 0)
        self.assertEqual(s.hook(BACK, True, 1, can_pass=True), (True, []))
        self.assertTrue(s.busy(SIDE))                                # (held: its up is taken too)
        s.raw(A, BACK, False, 2)
        self.assertEqual(s.hook(BACK, False, 3, can_pass=True), (True, []))
        self.assertEqual(s.hook(BACK, True, 4), (True, []))
        self.assertEqual(s.raw(A, BACK, True, 5), [])
        self.assertEqual(s.flush(), [])                              # (nothing to let go)
        s.raw(A, BACK, True, 6)
        s.hook(BACK, True, 7)
        self.assertEqual(s.release_absent({B}), [])
        self.assertEqual(s.held, [])
        s.raw(A, BACK, True, 8)                                      # (keys set mid-press: its up lets go nothing)
        s.hook(BACK, True, 9)
        s.keys = {BACK: K}
        s.raw(A, BACK, False, 10)
        self.assertEqual(s.hook(BACK, False, 11), (True, []))
        s.raw(B, BACK, True, 12)                                     # (an unchecked mouse: its own button)
        self.assertEqual(s.hook(BACK, True, 13, can_pass=True), (False, []))


class SwapperTiltTest(unittest.TestCase):
    def setUp(self):
        self.s = Swapper(timeout_ms=150)
        self.s.inverted = {A}
        self.s.keys = {SCROLL_LEFT: K, SCROLL_RIGHT: (F5,)}
        self.s.moved(A)

    def test_a_swipe_each_way_presses_its_keys_once(self):
        s = self.s
        self.assertTrue(s.tilt_active)
        self.assertFalse(s.side_active)
        self.assertEqual(s.hook(TILT, -120, 0), (True, TAP_K))      # (left: < 0)
        self.assertEqual(s.hook(TILT, 120, 1000), (True, TAP_F5))
        self.assertEqual(s.hook(TILT, 240, 2000), (True, TAP_F5))   # (once, however far)
        self.assertEqual(s.held, [])

    def test_the_rest_of_a_swipe_is_swallowed_either_way(self):
        # a two-finger swipe or a held tilt: tilts at most SWIPE_MS apart; only a pause starts the next swipe
        s = self.s
        got = [s.hook(TILT, d, i * SWIPE_MS) for i, d in enumerate((-120, -120, 120, -40))]
        self.assertEqual(got, [(True, TAP_K)] + [(True, [])] * 3)
        self.assertEqual(s.hook(TILT, 120, 4 * SWIPE_MS + 1), (True, TAP_F5))
        self.assertEqual(s.hook(TILT, -120, 4 * SWIPE_MS + 2), (True, []))

    def test_finer_deltas_add_up_and_the_other_way_or_a_pause_starts_anew(self):
        s = self.s
        self.assertEqual([s.hook(TILT, 40, t) for t in (0, 10, 20)], [(True, []), (True, []), (True, TAP_F5)])
        self.assertEqual(s.hook(TILT, 100, 1000), (True, []))       # (the next swipe)
        self.assertEqual(s.hook(TILT, -60, 1010), (True, []))       # (the 100 right is dropped)
        self.assertEqual(s.hook(TILT, -60, 1020), (True, TAP_K))
        self.assertEqual(s.hook(TILT, 0, 1030), (False, []))
        self.assertEqual(s.hook(TILT, 100, 2000), (True, []))
        self.assertEqual(s.hook(TILT, 100, 2001 + SWIPE_MS), (True, []))   # (a pause drops the 100 before it)
        self.assertEqual(s.hook(TILT, 20, 2002 + SWIPE_MS), (True, TAP_F5))

    def test_other_mouse_paused_unchecked_or_no_keys_passes(self):
        s = self.s
        s.moved(B)
        self.assertEqual(s.hook(TILT, -120, 0), (False, []))
        s.moved(A)
        s.paused = True
        self.assertFalse(s.tilt_active)
        self.assertEqual(s.hook(TILT, -120, 1), (False, []))
        s.paused, s.keys = False, {SCROLL_LEFT: K}
        self.assertEqual(s.hook(TILT, 120, 2), (False, []))          # (right has no keys)
        s.inverted = set()
        self.assertFalse(s.tilt_active)
        self.assertEqual(s.hook(TILT, -120, 3), (False, []))

    def test_do_nothing(self):
        s = self.s
        s.keys = {SCROLL_LEFT: ()}
        self.assertTrue(s.tilt_active)
        self.assertEqual([s.hook(TILT, -60, t) for t in (0, 10, 20)], [(True, [])] * 3)   # (swallowed, nothing)
        self.assertEqual(s.hook(TILT, 120, 1000), (False, []))      # (Scroll Right: not remapped)
        s.hook(LEFT, True, 2000)                                     # (behind a pending click: dropped there too)
        s.hook(TILT, -120, 2001)
        self.assertEqual(s.raw(A, LEFT, True, 2002), [(RIGHT, True)])

    def test_behind_a_pending_click(self):
        s = self.s
        s.keys = {SCROLL_LEFT: K}
        self.assertEqual(s.hook(LEFT, True, 1000), (True, []))
        self.assertEqual(s.hook(TILT, -120, 1001), (True, []))       # (queued: order kept)
        self.assertEqual(s.hook(TILT, 120, 1002), (True, []))        # (right: no keys, sent again as it is)
        self.assertEqual(s.raw(A, LEFT, True, 1003), [(RIGHT, True)] + TAP_K + [(TILT, 120)])
        s.hook(LEFT, False, 1004)
        s.hook(TILT, -120, 1005)                                     # (by its own tick: still that swipe)
        self.assertEqual(s.expire(1200), [(RIGHT, False)])           # (by the last mouse)
        s.hook(LEFT, True, 2000)
        s.hook(TILT, -120, 2001)                                     # (the next swipe)
        self.assertEqual(s.expire(2200), [(RIGHT, True)] + TAP_K)
        s.hook(LEFT, False, 3000)
        s.hook(TILT, -120, 3001)
        self.assertEqual(s.flush(), [(RIGHT, False)] + TAP_K)
        s.hook(LEFT, True, 4000)
        s.hook(TILT, -120, 4001)
        s.raw(A, LEFT, False, 4002)                                  # (the down's raw input lost: the up's first)
        self.assertEqual(s.hook(LEFT, False, 4003), (True, [(RIGHT, True)] + TAP_K + [(RIGHT, False)]))


class SwapperSwipeTest(unittest.TestCase):
    # a touchpad mouse's swipe up / down = Win + Tab / Win + D from its own keyboard part (measured: Win's hook
    # first, its raw input just after; the second key's down has no raw input)
    def setUp(self):
        self.s = Swapper(timeout_ms=150)
        self.s.inverted = {A}
        self.s.keys = {SWIPE_UP: K, SWIPE_DOWN: (F5,)}

    def clean(self):
        s = self.s
        self.assertEqual((s.kwin, s.kearly, s.kpending, s.keat), (None, None, [], {}))

    def test_raw_before_the_second_key(self):
        s = self.s
        self.assertTrue(s.swipe_active)
        self.assertFalse(s.side_active or s.tilt_active)
        self.assertEqual(s.key_hook(WIN, True, 0), (False, []))       # Win passes: its keyboard isn't known yet
        self.assertEqual(s.key_raw(MINE, 0x5B, 1), [])                 # its raw input: the checked mouse's part
        self.assertEqual(s.key_hook(TAB, True, 2), (True, WIN_OFF + TAP_K))
        self.assertEqual(s.key_hook(WIN, False, 3), (False, []))       # (passes: an extra up does nothing)
        self.assertEqual(s.key_hook(TAB, False, 4), (True, []))
        self.clean()

    def test_second_key_before_the_raw_waits(self):
        s = self.s
        s.key_hook(WIN, True, 0)
        self.assertEqual(s.key_hook(DKEY, True, 1), (True, []))       # waits for the Win's keyboard
        self.assertEqual(s.key_hook(WIN, False, 2), (True, []))       # (behind it, in order)
        self.assertEqual(s.key_raw(MINE, 0x5B, 3), WIN_OFF + TAP_F5 + [((WIN,), False)])   # (its up: sent again)
        self.assertEqual(s.key_hook(DKEY, False, 4), (True, []))
        self.clean()

    def test_raw_first(self):
        s = self.s
        self.assertEqual(s.key_raw(MINE, 0x5B, 0), [])
        s.key_hook(WIN, True, 1)
        self.assertEqual(s.key_hook(TAB, True, 2), (True, WIN_OFF + TAP_K))
        s.key_hook(TAB, False, 3)
        s.key_hook(WIN, False, 4)
        s.key_raw(MINE, 0x5B, 10)                                       # (too old by its Win's hook: not used)
        s.key_hook(WIN, True, 10 + 151)
        self.assertEqual(s.key_hook(TAB, True, 162), (True, []))       # (waits for its own)

    def test_two_swipes_in_a_row(self):
        s = self.s
        for t, key, taps in ((0, TAB, TAP_K), (20, DKEY, TAP_F5)):
            s.key_hook(WIN, True, t)
            s.key_raw(MINE, 0x5B, t + 1)
            self.assertEqual(s.key_hook(key, True, t + 2), (True, WIN_OFF + taps))
            self.assertEqual(s.key_hook(WIN, False, t + 3), (False, []))
            self.assertEqual(s.key_hook(key, False, t + 4), (True, []))
        self.clean()

    def test_a_real_keyboard_is_untouched(self):
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_raw(NOT_A_MOUSE, 0x5B, 1)
        self.assertEqual([s.key_hook(k, d, 2 + i) for i, (k, d) in enumerate(((TAB, True), (TAB, False), (WIN, False)))],
                         [(False, [])] * 3)
        s.key_hook(WIN, True, 10)                                       # waiting, then sent again as they were
        self.assertEqual(s.key_hook(TAB, True, 11), (True, []))
        self.assertEqual(s.key_hook(WIN, False, 12), (True, []))
        self.assertEqual(s.key_raw(NOT_A_MOUSE, 0x5B, 13), [((TAB,), True), ((WIN,), False)])
        self.assertEqual(s.key_hook(TAB, False, 14), (False, []))
        s.key_hook(WIN, True, 20)
        s.key_raw(frozenset({B}), 0x5B, 21)                             # (an unchecked mouse's part)
        self.assertEqual(s.key_hook(TAB, True, 22), (False, []))

    def test_paused_no_keys_or_nothing_checked_never_waits(self):
        s = self.s
        s.key_hook(WIN, True, 0)                                        # (its raw input not read: would wait)
        s.paused = True
        self.assertFalse(s.swipe_active)
        self.assertEqual(s.key_hook(TAB, True, 1), (False, []))
        s.paused, s.keys = False, {SWIPE_UP: K}
        self.assertEqual(s.key_hook(DKEY, True, 2), (False, []))       # (Swipe Down: no keys)
        s.inverted = set()
        self.assertEqual(s.key_hook(TAB, True, 3), (False, []))
        s.inverted, s.keys = {A}, {BACK: K}
        self.assertFalse(s.swipe_active)
        self.assertEqual(s.kpending, [])

    def test_other_keys_and_keys_without_win_pass(self):
        s = self.s
        self.assertEqual(s.key_hook(TAB, True, 0), (False, []))       # (Tab, D typed alone)
        self.assertEqual(s.key_hook(DKEY, True, 1), (False, []))
        s.key_hook(WIN, True, 2)
        s.key_raw(MINE, 0x5B, 3)
        self.assertEqual(s.key_hook(0x4C | 0x26 << 8, True, 4), (False, []))   # (Win + L: not a swipe)
        self.assertEqual(s.key_hook(TAB, False, 5), (False, []))       # (an up never swallowed for nothing)
        self.assertEqual(s.key_hook(WIN, False, 6), (False, []))

    def test_win_raw_never_read(self):
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_hook(TAB, True, 1)
        self.assertEqual(s.expire(100), [])
        self.assertEqual(s.expire(151), [((TAB,), True)])               # (not a mouse's: sent again)
        self.assertEqual(s.key_hook(TAB, False, 160), (False, []))
        self.assertEqual(s.key_hook(TAB, True, 170), (False, []))      # (that Win: no more waiting)
        s.key_hook(WIN, False, 180)
        s.key_hook(WIN, True, 300)
        self.assertEqual(s.key_hook(TAB, True, 300 + 151), (False, []))   # (its raw input is late: never waits)

    def test_flush_sends_the_waiting_keys_again(self):
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_hook(TAB, True, 1)
        s.key_hook(TAB, False, 2)
        s.key_hook(WIN, False, 3)
        s.key_hook(WIN, True, 4)                                        # (a second Win press: waits again)
        s.key_hook(TAB, True, 5)
        self.assertEqual(s.flush(), [((TAB,), True), ((TAB,), False), ((WIN,), False), ((WIN,), True), ((TAB,), True)])
        self.clean()

    def test_a_win_up_never_seen(self):
        # Win + L: its up comes on the lock screen (no hook there). A Win down long after the last one is a new press
        # (its own keyboard read again); repeats keep the press
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_raw(NOT_A_MOUSE, 0x5B, 1)
        for t in (500, 533, 566):
            self.assertEqual(s.key_hook(WIN, True, t), (False, []))  # (repeats)
        self.assertEqual(s.kwin[1], NOT_A_MOUSE)
        self.assertEqual(s.key_hook(TAB, True, 570), (False, []))
        s.key_hook(TAB, False, 580)
        s.key_hook(WIN, True, 566 + WIN_REPEAT_MS + 1)                # (after unlocking: a touchpad mouse's swipe)
        s.key_raw(MINE, 0x5B, 566 + WIN_REPEAT_MS + 2)
        self.assertEqual(s.key_hook(TAB, True, 566 + WIN_REPEAT_MS + 3), (True, WIN_OFF + TAP_K))

    def test_raw_first_after_an_up_never_seen(self):
        # the press left over from Win + L doesn't take the next press's raw input (read before its hook)
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_raw(NOT_A_MOUSE, 0x5B, 1)
        t = 1 + WIN_REPEAT_MS + 1
        self.assertEqual(s.key_raw(MINE, 0x5B, t), [])                 # (a touchpad mouse's swipe, raw first)
        s.key_hook(WIN, True, t + 1)
        self.assertEqual(s.key_hook(TAB, True, t + 2), (True, WIN_OFF + TAP_K))
        s.key_hook(TAB, False, t + 3)
        s.key_hook(WIN, False, t + 4)
        s.key_hook(WIN, True, t + 100)                                  # (another Win key's raw while one is held:
        self.assertEqual(s.key_raw(MINE, 0x5C, t + 101), [])           # not kept for later)
        self.assertIsNone(s.kearly)

    def test_a_swallowed_win_press_never_waits(self):
        # a key swallowed by the hook gets no raw input (measured), so a Win press that waited behind other keys is
        # never named: not a mouse's, its Tab not held back
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_hook(TAB, True, 1)                                        # (waits)
        s.key_hook(TAB, False, 2)
        s.key_hook(WIN, False, 3)
        s.key_hook(WIN, True, 4)                                        # (a second Win press behind them)
        s.key_hook(TAB, True, 5)
        self.assertEqual(s.key_raw(MINE, 0x5B, 6), WIN_OFF + TAP_K + [((WIN,), False), ((WIN,), True), ((TAB,), True)])
        self.assertEqual(s.kpending, [])
        self.assertEqual(s.kwin[1], NOT_A_MOUSE)
        s.key_hook(WIN, True, 100)                                       # (key_unread: only a press still waiting)
        s.key_unread()
        self.assertEqual(s.kwin[1], NOT_A_MOUSE)
        s.key_hook(WIN, False, 101)
        s.key_hook(WIN, True, 102)
        s.key_raw(MINE, 0x5B, 103)
        s.key_unread()
        self.assertEqual(s.kwin[1], MINE)

    def test_a_held_second_key(self):
        # its repeats stay swallowed as long as they keep coming, past EAT_MS too
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_raw(MINE, 0x5B, 1)
        s.key_hook(DKEY, True, 2)
        s.key_hook(WIN, False, 3)
        self.assertEqual({s.key_hook(DKEY, True, t)[0] for t in range(500, 3000, 33)}, {True})
        self.assertEqual(s.key_hook(DKEY, False, 3001), (True, []))
        self.assertEqual(s.key_hook(DKEY, True, 3500), (False, []))   # (typed later: passes)
        self.clean()

    def test_repeats_and_a_lost_up(self):
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_raw(MINE, 0x5B, 1)
        s.key_hook(TAB, True, 2)
        self.assertEqual(s.key_hook(TAB, True, 3), (True, []))         # (repeats of what it took)
        self.assertEqual(s.key_hook(WIN, True, 4), (True, []))
        self.assertEqual(s.key_hook(TAB, False, 5), (True, []))
        self.assertEqual(s.key_hook(WIN, True, 6 + EAT_MS), (False, []))   # (the Win's up lost: a new press passes)
        self.assertEqual(s.keat, {})

    def test_key_reset(self):
        s = self.s
        s.key_hook(WIN, True, 0)
        s.key_hook(TAB, True, 1)
        s.key_reset()
        self.clean()

    def test_do_nothing(self):
        # () = Do Nothing: the swipe is taken (no Task View) and only Win let go (Start kept shut)
        s = self.s
        s.keys = {SWIPE_UP: ()}
        self.assertTrue(s.swipe_active)
        s.key_hook(WIN, True, 0)
        s.key_raw(MINE, 0x5B, 1)
        self.assertEqual(s.key_hook(TAB, True, 2), (True, WIN_OFF))
        self.assertEqual([s.key_hook(WIN, False, 3), s.key_hook(TAB, False, 4)], [(False, []), (True, [])])
        s.key_hook(WIN, True, 10)
        s.key_raw(MINE, 0x5B, 11)
        self.assertEqual(s.key_hook(DKEY, True, 12), (False, []))   # (Swipe Down: not remapped)


class KeysSettingTest(unittest.TestCase):
    def test_clean_keys(self):
        raw = {"Back": [CTRL, WIN], "Forward": [F5], "Scroll Left": (CTRL,), "Scroll Right": [F5, -1],
               "Swipe Up": [F5], "Swipe Down": [CTRL, ARROW], "Swipe": [F5], "Other": [F5], A: {"Back": [F5]}}
        self.assertEqual(settings.clean_keys(raw), {"Back": [CTRL, WIN], "Forward": [F5], "Scroll Left": [CTRL],
                                                    "Swipe Up": [F5], "Swipe Down": [CTRL, ARROW]})
        self.assertEqual(settings.clean_keys({"Back": [], "Swipe Up": ()}), {"Back": [], "Swipe Up": []})   # (Do Nothing)
        for bad in ([0], [0xFF], [1 << 17], [True], ["A"], [F5] * 9, F5, {"x": 1}, None, ""):
            self.assertEqual(settings.clean_keys({"Back": bad}), {}, bad)

    def test_stored_only_when_set(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            try:
                self.assertEqual(settings.get("Keys"), {})
                settings.set("Keys", {"Scroll Right": K})
                with open(settings.path(), encoding="utf-8") as f:
                    self.assertEqual(json.load(f), {"Keys": {"Scroll Right": list(K)}})
                settings.forget()
                self.assertEqual(settings.get("Keys"), {"Scroll Right": list(K)})
                settings.set("Keys", {})
                self.assertFalse(os.path.exists(settings.path()))     # (all defaults: no file)
                self.assertEqual(settings.DEFAULTS["Keys"], {})
            finally:
                settings.forget()


class SendInputTest(unittest.TestCase):
    def test_keys_and_buttons_in_one_call(self):
        calls = []

        def send(count, arr, size):
            row = []
            for i in range(count):
                a = arr[i]
                row.append((a.type, a.ki.wVk, a.ki.wScan, a.ki.dwFlags, a.ki.dwExtraInfo) if a.type else
                           (a.type, a.mi.dwFlags, a.mi.mouseData, a.mi.dwExtraInfo))
            calls.append((row, size))
            return count
        with mock.patch.object(n.user32, "SendInput", send):
            tray.send_input([(LEFT, True), ((CTRL, ARROW), True), ((CTRL, ARROW), False), (FORWARD, False),
                             (BACK, True), (TILT, -120)])
        m, kb = n.INPUT_MOUSE, n.INPUT_KEYBOARD
        self.assertEqual(calls, [([(m, n.MOUSEEVENTF_LEFTDOWN, 0, tray.MARK),
                                   (kb, 0xA2, 0x1D, 0, tray.MARK), (kb, 0x25, 0x4B, n.KEYEVENTF_EXTENDEDKEY, tray.MARK),
                                   (kb, 0x25, 0x4B, n.KEYEVENTF_EXTENDEDKEY | n.KEYEVENTF_KEYUP, tray.MARK),
                                   (kb, 0xA2, 0x1D, n.KEYEVENTF_KEYUP, tray.MARK),
                                   (m, n.MOUSEEVENTF_XUP, 2, tray.MARK), (m, n.MOUSEEVENTF_XDOWN, 1, tray.MARK),
                                   (m, n.MOUSEEVENTF_HWHEEL, (-120) & 0xFFFFFFFF, tray.MARK)], 40)])
        self.assertEqual(ctypes.sizeof(n.INPUT), 40 if sys.maxsize > 2 ** 32 else 28)


class TrayKeysTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sent, self.hooked, self.unhooked = [], [], []
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW", lambda *a: self.hooked.append(a[1]) or 4242),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: self.unhooked.append(h) or 1),
            mock.patch.object(n.user32, "RegisterRawInputDevices", lambda *a: 1),
            mock.patch.object(n.user32, "SendInput", self.send_input),
            mock.patch.object(startup, "refresh", lambda: None),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        settings.save({A}, False)
        settings.set("Keys", {"Back": K})
        settings.forget()
        self.app = tray.TrayApp()
        self.app.ids.update({11: A, 22: B})

    def tearDown(self):
        with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None):
            n.user32.DestroyWindow(self.app.hwnd)
        n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        n.user32.UnregisterClassW(tray.CLASS, self.app.hinst)
        for p in reversed(self.patches):
            p.stop()
        settings.forget()
        self.tmp.cleanup()

    def send_input(self, count, arr, size):
        for i in range(count):
            a = arr[i]
            self.sent.append(("key", a.ki.wVk, bool(a.ki.dwFlags & n.KEYEVENTF_KEYUP), a.ki.dwExtraInfo) if a.type else
                             ("mouse", a.mi.dwFlags, a.mi.mouseData, a.mi.dwExtraInfo))
        return count

    def hook(self, wp, data=0, flags=0):
        ll = (ctypes.c_uint32 * 6)()   # MSLLHOOKSTRUCT: pt, mouseData, flags, time, dwExtraInfo
        ll[2] = (data & 0xFFFF) << 16
        ll[3] = flags
        with mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0):
            return self.app._on_hook(0, wp, ctypes.addressof(ll))

    def raw(self, handle, flags, extra=0):
        def get(lp, cmd, buf, size, hsize):
            r = self.app._raw
            r.header.dwType, r.header.hDevice = 0, handle
            r.mouse.usButtonFlags, r.mouse.usButtonData = flags, 0
            r.mouse.ulExtraInformation = extra
            return ctypes.sizeof(n.RAWINPUT)
        with mock.patch.object(n.user32, "GetRawInputData", get):
            self.app._on_raw(1)

    def flush(self):
        self.app._on_message(self.app.hwnd, tray.WM_SEND, 0, 0)

    def press(self, handle, xb, raw_first=True):
        down, up = (n.RI_MOUSE_BUTTON_4_DOWN, n.RI_MOUSE_BUTTON_4_UP) if xb == 1 else \
            (n.RI_MOUSE_BUTTON_5_DOWN, n.RI_MOUSE_BUTTON_5_UP)
        got = []
        for wp, flag in ((n.WM_XBUTTONDOWN, down), (n.WM_XBUTTONUP, up)):
            if raw_first:
                self.raw(handle, flag)
                got.append(self.hook(wp, xb))
            else:
                got.append(self.hook(wp, xb))
                self.raw(handle, flag)
            self.flush()
        return got

    def tilt(self, handle, delta):
        self.raw(handle, n.RI_MOUSE_HWHEEL)   # (its raw input first: a move to us, naming the mouse in use)
        got = self.hook(n.WM_MOUSEHWHEEL, delta)
        self.flush()
        return got

    KEYS_DOWN = [("key", 0xA2, False, tray.MARK), ("key", 0x5B, False, tray.MARK), ("key", 0x25, False, tray.MARK)]
    KEYS_UP = [("key", 0x25, True, tray.MARK), ("key", 0x5B, True, tray.MARK), ("key", 0xA2, True, tray.MARK)]
    LR = {n.WM_LBUTTONDOWN, n.WM_LBUTTONUP, n.WM_RBUTTONDOWN, n.WM_RBUTTONUP}
    X = {n.WM_XBUTTONDOWN, n.WM_XBUTTONUP}

    def test_taken_only_while_they_have_keys(self):
        app = self.app
        self.assertEqual(app.swapper.keys, {BACK: K})
        self.assertEqual(app.hook, 4242)
        self.assertEqual(set(app._msgs), self.LR | self.X)            # (no wheel, no tilt)
        self.assertEqual(app._bmask, tray.RAW_LR | tray.RAW_SIDE)
        self.assertFalse(app._resync)
        app.set_keys(SCROLL_RIGHT, (F5,))
        self.assertEqual(set(app._msgs), self.LR | self.X | {n.WM_MOUSEHWHEEL})
        app.set_keys(BACK, None)
        self.assertEqual(set(app._msgs), self.LR | {n.WM_MOUSEHWHEEL})
        self.assertEqual(app._bmask, tray.RAW_LR)

    def test_back_presses_the_keys_either_order(self):
        for raw_first in (True, False):
            self.sent.clear()
            self.assertEqual(self.press(11, 1, raw_first), [1, 1])    # swallowed
            self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP, raw_first)

    def test_unchecked_mouse_and_forward_untouched(self):
        self.assertEqual(self.press(22, 1), [0, 0])                  # (B unchecked: passed untouched, nothing sent)
        self.assertEqual(self.press(11, 2), [0, 0])                  # (Forward: no keys)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.press(22, 1, raw_first=False), [1, 1])  # hook first: the button itself again
        self.assertEqual(self.sent, [("mouse", n.MOUSEEVENTF_XDOWN, 1, tray.MARK), ("mouse", n.MOUSEEVENTF_XUP, 1, tray.MARK)])
        self.assertEqual(self.hook(n.WM_XBUTTONDOWN, 0), 0)          # (no XBUTTON named: passed)
        self.assertEqual(self.hook(n.WM_XBUTTONDOWN, 1, flags=n.LLMHF_INJECTED), 0)
        self.raw(11, n.RI_MOUSE_BUTTON_4_DOWN, extra=tray.MARK)      # (ours)
        self.raw(0, n.RI_MOUSE_BUTTON_4_DOWN)                        # (hDevice 0: injected)
        self.assertEqual(self.app.swapper.early, [])

    def test_forward_and_the_tilt_separately(self):
        app = self.app
        self.assertEqual(app.set_keys(FORWARD, (F5,), "F5"), (F5,))
        self.press(11, 2)
        self.assertEqual(self.sent, [("key", 0x74, False, tray.MARK), ("key", 0x74, True, tray.MARK)])
        self.sent.clear()
        self.assertEqual(self.tilt(11, -120), 0)                     # (Scroll Left: no keys yet, not even taken)
        app.set_keys(SCROLL_LEFT, K)
        self.assertEqual(self.tilt(11, -120), 1)
        self.assertEqual(self.tilt(11, -120), 1)                     # (the same swipe: swallowed, pressed once)
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)
        self.sent.clear()
        self.assertEqual(self.tilt(22, -120), 0)                     # (B unchecked: its tilt passes)
        self.assertEqual(self.tilt(11, 120), 0)                      # (Scroll Right: no keys)
        self.assertEqual(self.hook(n.WM_MOUSEHWHEEL, -120, flags=n.LLMHF_INJECTED), 0)
        self.assertEqual(self.sent, [])
        self.assertEqual(app.swapper.early, [])
        self.assertEqual(app.swapper.last_device, A)                 # (11 again: the last raw input was A's)

    def test_pause_and_unchecking(self):
        app = self.app
        before = len(self.unhooked)
        app._command(tray.ID_PAUSE, [])
        self.assertIsNone(app.hook)
        self.assertEqual(self.unhooked[before:], [4242])
        self.assertEqual(app._msgs, {})
        self.assertEqual(self.hook(n.WM_XBUTTONDOWN, 1), 0)
        app._command(tray.ID_PAUSE, [])
        self.assertEqual(app.hook, 4242)
        app._toggle_mouse(A)                                          # (nothing checked: nothing remapped)
        self.assertIsNone(app.hook)
        self.assertEqual(app.swapper.keys, {BACK: K})

    def test_unchecked_mid_press_still_lets_go(self):
        app = self.app
        self.raw(11, n.RI_MOUSE_BUTTON_4_DOWN)
        self.assertEqual(self.hook(n.WM_XBUTTONDOWN, 1), 1)
        self.flush()
        app._toggle_mouse(A)
        self.assertEqual(app.hook, 4242)                              # (its up must still be taken)
        self.assertEqual(set(app._msgs), self.X)
        self.assertTrue(app._resync)
        self.raw(11, n.RI_MOUSE_BUTTON_4_UP)
        self.assertEqual(self.hook(n.WM_XBUTTONUP, 1), 1)
        self.flush()
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)
        self.assertIsNone(app.hook)                                   # (then nothing left to do)
        self.assertEqual(app._msgs, {})

    def test_cleared_mid_press_still_lets_go(self):
        app = self.app
        self.raw(11, n.RI_MOUSE_BUTTON_4_DOWN)
        self.hook(n.WM_XBUTTONDOWN, 1)
        self.flush()
        self.assertIsNone(app.set_keys(BACK, None))
        self.assertIn(n.WM_XBUTTONUP, app._msgs)                     # (its up still taken)
        self.raw(11, n.RI_MOUSE_BUTTON_4_UP)
        self.assertEqual(self.hook(n.WM_XBUTTONUP, 1), 1)
        self.flush()
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)
        self.assertNotIn(n.WM_XBUTTONUP, app._msgs)                  # (then Back / Forward left alone)
        self.assertEqual(app._bmask, tray.RAW_LR)
        self.assertEqual(app.hook, 4242)                              # (A still swapped)

    def test_gone_mouse_and_exit_let_the_keys_go(self):
        app = self.app
        self.raw(11, n.RI_MOUSE_BUTTON_4_DOWN)
        self.hook(n.WM_XBUTTONDOWN, 1)
        self.flush()
        with mock.patch.object(n, "attached_ids", lambda: {B}):
            app._devices_changed()
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)
        self.sent.clear()
        self.raw(11, n.RI_MOUSE_BUTTON_4_DOWN)
        self.hook(n.WM_XBUTTONDOWN, 1)
        self.flush()
        app._input_shutdown()
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)

    def test_set_keys_saves(self):
        app = self.app
        self.assertEqual(app.set_keys(SCROLL_RIGHT, [F5]), (F5,))
        settings.forget()
        self.assertEqual(settings.get("Keys"), {"Back": list(K), "Scroll Right": [F5]})
        self.assertEqual(app.get_keys(), {BACK: K, SCROLL_RIGHT: (F5,)})
        app.set_keys(BACK, None)
        app.set_keys(SCROLL_RIGHT, None)
        self.assertEqual(app.swapper.keys, {})
        with open(settings.path(), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"Inverted": [A]})

    def test_folder_switch_loads_its_keys(self):
        app = self.app
        app._reload(({B}, False), set(), {FORWARD: (F5,)}, True)
        self.assertEqual(app.swapper.keys, {FORWARD: (F5,)})
        self.assertEqual(set(app._msgs), self.LR | self.X)
        app._reload((set(), False), set(), {FORWARD: (F5,)}, True)
        self.assertIsNone(app.hook)                                   # (keys but nothing checked: idle)

    def test_do_nothing(self):
        app = self.app
        self.assertEqual(app.set_keys(BACK, (), "Does nothing"), ())
        self.assertIn(n.WM_XBUTTONDOWN, app._msgs)                   # (still taken)
        self.assertEqual(self.press(11, 1), [1, 1])
        self.assertEqual(self.press(11, 1, raw_first=False), [1, 1])
        self.assertEqual(self.sent, [])                               # (nothing pressed)
        settings.forget()
        self.assertEqual(settings.get("Keys"), {"Back": []})
        self.assertEqual(app.get_keys(), {BACK: ()})

    def test_swap_and_keys_together(self):
        self.raw(11, n.RI_MOUSE_LEFT_DOWN)
        self.assertEqual(self.hook(n.WM_LBUTTONDOWN), 1)
        self.flush()
        self.assertEqual(self.sent, [("mouse", n.MOUSEEVENTF_RIGHTDOWN, 0, tray.MARK)])
        self.raw(11, n.RI_MOUSE_LEFT_UP)
        self.hook(n.WM_LBUTTONUP)
        self.flush()
        self.sent.clear()
        self.press(11, 1)
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)


@unittest.skipUnless(sys.maxsize > 2 ** 32 and "AMD64" in sys.version, "x64 machine code")
class FastKeysTest(TrayKeysTest):
    # Machine-code Input on: the hook stub hands Python exactly the messages the hook takes

    def setUp(self):
        self.calls = []
        real = n.stub_mask
        self.stub = mock.patch.object(n, "stub_mask", lambda mem, m: self.calls.append(m) or real(mem, m))
        self.stub.start()
        super().setUp()
        settings.set("FastInput", True)
        self.app._apply_fast()

    def tearDown(self):
        super().tearDown()
        self.stub.stop()

    def test_set_keys_saves(self):
        app = self.app
        app.set_keys(SCROLL_RIGHT, [F5])
        settings.forget()
        self.assertEqual(settings.get("Keys"), {"Back": list(K), "Scroll Right": [F5]})

    def test_stub_mask_follows(self):
        app = self.app
        bits = lambda *msgs: sum(map(n.stub_bit, msgs))  # noqa: E731
        lr, side, tilt = bits(*self.LR), bits(*self.X), bits(n.WM_MOUSEHWHEEL)
        self.assertTrue(app._fast)
        self.assertEqual(app._hookproc, app._fast[0])
        self.assertEqual(app._stub_mask, lr | side)                    # built with it: no rewrite
        self.assertEqual(self.calls, [])
        app.set_keys(SCROLL_LEFT, K)
        app._command(tray.ID_PAUSE, [])
        app._command(tray.ID_PAUSE, [])
        app.set_keys(BACK, None)
        app._toggle_mouse(A)
        self.assertEqual(self.calls, [lr | side | tilt, 0, lr | side | tilt, lr | tilt, 0])
        self.assertEqual(app._stub_mask, app._mask)

    def test_stub_mask_failing_to_add_falls_back_to_python(self):
        app = self.app
        with mock.patch.object(n, "stub_mask", lambda mem, m: False):
            app.set_keys(SCROLL_LEFT, K)
        self.assertIs(app._hookproc, app._py[0])
        self.assertFalse(settings.get("FastInput"))
        self.assertEqual(self.tilt(11, -120), 1)                      # (still pressed as keys)
        self.assertEqual(self.sent, self.KEYS_DOWN + self.KEYS_UP)


class TraySwipeTest(unittest.TestCase):
    # the tray's keyboard hook + keyboard raw input (stubbed; the hook procedure called with hand-made
    # KBDLLHOOKSTRUCTs, raw input faked): A checked, Swipe Up = K; keyboard handle 33 = A's own keyboard part, 44 = a
    # real keyboard
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sent, self.unhooked, self.regs, self.kprocs = [], [], [], []
        self.khook_result = 1313
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW",
                              lambda kind, proc, h, t: 4242 if kind == n.WH_MOUSE_LL else
                              self.kprocs.append(ctypes.cast(proc, ctypes.c_void_p).value) or self.khook_result),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: self.unhooked.append(h) or 1),
            mock.patch.object(n.user32, "RegisterRawInputDevices", self.register),
            mock.patch.object(n.user32, "SendInput", self.send_input),
            mock.patch.object(startup, "refresh", lambda: None),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        settings.save({A}, False)
        settings.set("Keys", {"Swipe Up": K})
        settings.forget()
        self.app = tray.TrayApp()
        self.app.kids.update({33: MINE, 44: NOT_A_MOUSE})

    def tearDown(self):
        with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None):
            n.user32.DestroyWindow(self.app.hwnd)
        n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        n.user32.UnregisterClassW(tray.CLASS, self.app.hinst)
        for p in reversed(self.patches):
            p.stop()
        settings.forget()
        self.tmp.cleanup()

    def register(self, rid, count, size):
        r = rid._obj
        self.regs.append((r.usUsage, r.dwFlags, bool(r.hwndTarget)))
        return 1

    def send_input(self, count, arr, size):
        for i in range(count):
            a = arr[i]
            self.sent.append((a.ki.wVk, bool(a.ki.dwFlags & n.KEYEVENTF_KEYUP), a.ki.dwExtraInfo == tray.MARK)
                             if a.type else ("mouse",))
        return count

    def key(self, code, down, injected=False):
        kb = (ctypes.c_uint32 * 6)()   # KBDLLHOOKSTRUCT: vkCode, scanCode, flags, time, dwExtraInfo
        kb[0], kb[1] = code & 0xFF, code >> 8 & 0xFF
        kb[2] = (code >> 16 & 1) | (0 if down else n.LLKHF_UP) | (n.LLKHF_INJECTED if injected else 0)
        with mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0):
            got = self.app._on_khook(0, 0x100 if down else 0x101, ctypes.addressof(kb))
        self.flush()
        return got

    def kraw(self, handle, vk, down=True, extra=0):
        def get(lp, cmd, buf, size, hsize):
            r = self.app._raw
            r.header.dwType, r.header.hDevice = n.RIM_TYPEKEYBOARD, handle
            r.keyboard.VKey, r.keyboard.Flags, r.keyboard.ExtraInformation = vk, 0 if down else n.RI_KEY_BREAK, extra
            return 40
        with mock.patch.object(n.user32, "GetRawInputData", get):
            self.app._on_raw(1)

    def flush(self):
        self.app._on_message(self.app.hwnd, tray.WM_SEND, 0, 0)

    KEYS = [(0xA2, False, True), (0x5B, False, True), (0x25, False, True),
            (0x25, True, True), (0x5B, True, True), (0xA2, True, True)]
    WIN_OFF = [(MASK_KEY, False, True), (MASK_KEY, True, True), (0x5B, True, True)]

    def test_watched_only_while_needed(self):
        app = self.app
        kbd = (6, n.RIDEV_INPUTSINK | n.RIDEV_DEVNOTIFY, True)
        self.assertEqual(app.khook, 1313)
        self.assertIn(kbd, self.regs)
        self.assertIn("src.mice", sys.modules)                         # (loaded now, not at the first Win press)
        app.set_keys(SWIPE_UP, None)
        self.assertIsNone(app.khook)
        self.assertEqual(self.unhooked, [1313])
        self.assertEqual(self.regs[-1], (6, n.RIDEV_REMOVE, False))
        self.assertEqual(app.kids, {})
        self.assertEqual(app.hook, 4242)                                # (A still swapped)
        app.set_keys(SWIPE_DOWN, (F5,))
        self.assertEqual(app.khook, 1313)
        app._command(tray.ID_PAUSE, [])
        self.assertIsNone(app.khook)
        app._command(tray.ID_PAUSE, [])
        self.assertEqual(app.khook, 1313)
        app._toggle_mouse(A)
        self.assertIsNone(app.khook)
        self.assertEqual(self.unhooked.count(1313), 3)

    def test_swipe_up_from_the_mouse(self):
        self.assertEqual(self.key(WIN, True), 0)                       # Win passes
        self.kraw(33, 0x5B)                                             # its raw input: A's own keyboard part
        self.assertEqual(self.key(TAB, True), 1)                       # Tab swallowed: no Task View
        self.assertEqual(self.sent, self.WIN_OFF + self.KEYS)
        self.assertEqual([self.key(WIN, False), self.key(TAB, False)], [0, 1])   # (the Win's up passes)
        self.assertEqual(len(self.sent), 9)

    def test_do_nothing(self):
        self.app.set_keys(SWIPE_UP, ())
        self.assertEqual(self.app.khook, 1313)
        self.key(WIN, True)
        self.kraw(33, 0x5B)
        self.assertEqual([self.key(TAB, True), self.key(WIN, False), self.key(TAB, False)], [1, 0, 1])
        self.assertEqual(self.sent, self.WIN_OFF)                       # (only Win let go: no Start, no Task View)

    def test_tab_before_the_raw_input_waits(self):
        app = self.app
        self.key(WIN, True)
        self.assertEqual(self.key(TAB, True), 1)
        self.assertTrue(app.timer_on)
        self.assertEqual(self.key(WIN, False), 1)
        self.assertEqual(self.sent, [])
        self.kraw(33, 0x5B)
        self.assertEqual(self.sent, self.WIN_OFF + self.KEYS + [(0x5B, True, True)])   # (its up that waited)
        self.assertEqual(self.key(TAB, False), 1)
        app._on_timer()
        self.assertFalse(app.timer_on)                                  # (nothing waits any more)

    def test_a_real_keyboard(self):
        self.key(WIN, True)
        self.kraw(44, 0x5B)
        self.assertEqual([self.key(TAB, True), self.key(TAB, False), self.key(WIN, False)], [0, 0, 0])
        self.assertEqual(self.sent, [])
        self.key(WIN, True)
        self.assertEqual(self.key(TAB, True), 1)                       # (before its Win's raw input: waits)
        self.kraw(44, 0x5B)
        self.assertEqual(self.sent, [(0x09, False, True)])              # then sent again as it was
        self.assertEqual(self.key(TAB, False), 0)

    def test_injected_and_other_keys_pass(self):
        app = self.app
        self.assertEqual(self.key(WIN, True, injected=True), 0)
        self.assertIsNone(app.swapper.kwin)                             # (not followed)
        self.key(WIN, True)
        self.kraw(33, 0x5B, extra=tray.MARK)                            # (ours, hDevice 0, an up: not its keyboard)
        self.kraw(0, 0x5B)
        self.kraw(33, 0x5B, down=False)
        self.kraw(33, 0x41)
        self.assertEqual(self.key(TAB, True, injected=True), 0)
        self.assertEqual(self.key(0x41 | 0x1E << 8, True), 0)          # (a key it doesn't look at)
        self.assertEqual(self.key(TAB, True), 1)                       # (still waiting for the Win's keyboard)
        self.assertEqual(self.key(0x41 | 0x1E << 8, True), 1)          # (behind it: every key, in order)
        self.kraw(33, 0x5B)
        self.assertEqual(self.sent, self.WIN_OFF + self.KEYS + [(0x41, False, True)])

    def test_never_read_sends_them_again(self):
        app = self.app
        self.key(WIN, True)
        self.key(TAB, True)
        with mock.patch.object(tray, "now_ms", lambda: tray.time.monotonic() * 1000.0 + 200):
            app._on_timer()
        self.assertEqual(self.sent, [(0x09, False, True)])
        self.assertFalse(app.timer_on)

    def test_exit_sends_waiting_keys_again(self):
        app = self.app
        self.key(WIN, True)
        self.key(TAB, True)
        app._input_shutdown()
        self.assertEqual(self.sent, [(0x09, False, True)])
        self.assertIsNone(app.khook)
        self.assertEqual(app.swapper.kwin, None)

    def test_a_failing_hook_is_told(self):
        app = self.app
        app.set_keys(SWIPE_UP, None)
        self.khook_result = 0
        posted = []
        with mock.patch.object(n.user32, "PostMessageW", lambda h, m, wp, lp: posted.append(m) or 1):
            app.set_keys(SWIPE_UP, K)
        self.assertIsNone(app.khook)
        self.assertIn(tray.WM_INPUT_FAILED, posted)
        self.assertEqual(self.regs[-1], (6, n.RIDEV_REMOVE, False))     # (its raw input taken back)

    def new_app(self):   # (another TrayApp, e.g. with a Sender: the class keeps the first app's window proc)
        with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None):
            n.user32.DestroyWindow(self.app.hwnd)
        n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        n.user32.UnregisterClassW(tray.CLASS, self.app.hinst)
        self.app = tray.TrayApp()
        self.app.kids.update({33: MINE, 44: NOT_A_MOUSE})
        return self.app

    class FakeSender:   # (as tray.Sender: put -> the events' mark; `sent` reaches it once they went through)
        def __init__(self):
            self.count, self.sent, self.events = 0, 0, []

        def put(self, events):
            if not events:
                return None
            self.events += events
            self.count += len(events)
            return self.sent + self.count

        def done(self, n=None):   # (n events went through SendInput)
            n = self.count if n is None else n
            self.count, self.sent = self.count - n, self.sent + n

    def with_sender(self):
        fake = self.FakeSender()
        p = mock.patch.object(tray, "sender", fake)
        p.start()
        self.addCleanup(p.stop)
        return fake, self.new_app()

    def test_keys_after_a_replay_go_out_behind_it(self):
        # keys that waited go out on the Sender thread: until it has sent them, every key after them is sent behind
        # them (a Win up passing first: Windows would see Win alone, open Start, then a stray Tab)
        fake, app = self.with_sender()
        self.key(WIN, True)
        self.assertEqual(self.key(TAB, True), 1)                       # (waits)
        self.kraw(44, 0x5B)                                             # a real keyboard: Tab given to the Sender
        self.assertEqual(fake.events, [((TAB,), True)])
        self.assertEqual(app._kpend.value, 1)                           # (every key reaches Python meanwhile)
        self.assertEqual(self.key(WIN, False), 1)                      # its Win up goes out behind it
        self.assertEqual(self.key(0x41 | 0x1E << 8, True), 1)          # so does any key
        self.assertEqual(fake.events[1:], [((WIN,), False), ((0x41 | 0x1E << 8,), True)])
        fake.done()                                                     # (sent)
        self.assertEqual(self.key(TAB, False), 0)                      # then keys pass again
        self.assertFalse(app._kflow)
        self.assertEqual(app._kpend.value, 0)
        self.key(WIN, True)
        self.key(TAB, True)
        with mock.patch.object(tray, "now_ms", lambda: tray.time.monotonic() * 1000.0 + 200):
            app._on_timer()                                             # (the Win's raw input never came: the same)
        self.assertEqual(fake.events[-1], ((TAB,), True))
        self.assertEqual(self.key(WIN, False), 1)

    def test_only_until_the_replayed_keys_are_sent(self):
        # the Sender busy with other events later (resent clicks, notches) doesn't hold keys back
        fake, app = self.with_sender()
        self.key(WIN, True)
        self.key(TAB, True)
        self.kraw(44, 0x5B)
        fake.done()                                                     # (the replayed Tab went out)
        fake.put([(LEFT, True), (LEFT, False)])                        # (a swapped mouse's clicks, still queued)
        self.assertEqual(self.key(TAB, False), 0)                      # passes
        self.assertEqual(self.key(WIN, False), 0)
        self.assertEqual(app._kpend.value, 0)

    def test_a_win_press_sent_behind_replayed_keys_never_waits(self):
        # swallowed and sent behind them, it gets no raw input naming its keyboard: not a mouse's, its Tab not held
        fake, app = self.with_sender()
        self.key(WIN, True)
        self.key(TAB, True)
        self.kraw(44, 0x5B)                                             # (the replayed Tab still on the Sender)
        self.assertEqual([self.key(TAB, False), self.key(WIN, False), self.key(WIN, True)], [1, 1, 1])
        self.assertEqual(app.swapper.kwin[1], NOT_A_MOUSE)
        self.assertEqual(self.key(TAB, True), 1)                       # (sent behind too, not waiting)
        self.assertEqual(app.swapper.kpending, [])
        self.assertEqual(fake.events, [((TAB,), True), ((TAB,), False), ((WIN,), False), ((WIN,), True), ((TAB,), True)])
        fake.done()
        self.assertEqual(self.key(TAB, False), 0)

    def test_keyboard_devices(self):
        app = self.app
        from src import mice
        app.kids.clear()
        asked = []
        with mock.patch.object(mice, "device_path", lambda h: {33: "\\\\?\\HID#KBD_A#1#{884b96c3-56ef-11d1-bc8c-00a0c91405dd}"}.get(h, "")), \
                mock.patch.object(mice, "mice_of", lambda inst: asked.append(inst) or MINE):
            self.assertEqual(app._kbd_mice(33), MINE)
            self.assertEqual(app._kbd_mice(33), MINE)                   # (cached)
            self.assertEqual(app._kbd_mice(55), NOT_A_MOUSE)            # (unreadable: not cached)
        self.assertEqual(asked, ["HID\\KBD_A\\1"])
        self.assertEqual(app.kids, {33: MINE})
        app._on_message(app.hwnd, n.WM_INPUT_DEVICE_CHANGE, 1, 0)
        self.assertEqual(app.kids, {})


@unittest.skipUnless(sys.maxsize > 2 ** 32 and "AMD64" in sys.version, "x64 machine code")
class FastSwipeTest(TraySwipeTest):
    # Machine-code Input on: the keyboard hook is the stub (Win / Tab / D, or every key while some wait, reach Python)
    def setUp(self):
        super().setUp()
        settings.set("FastInput", True)
        self.app._apply_fast()
        self.unhooked.clear()

    def addr(self, f):
        return ctypes.cast(f, ctypes.c_void_p).value

    def test_the_stub_is_hooked_and_switched(self):
        app = self.app
        self.assertIs(app._khookproc, app._fast[3])
        self.assertEqual(self.kprocs[-1], app._fast[2] + n.KHOOK_AT)
        app.set_fast_now(False)
        self.assertEqual(self.unhooked, [4242, 1313])                  # (re-hooked with the Python procedure)
        self.assertEqual(self.kprocs[-1], self.addr(app._kpy))
        app.set_fast_now(True)
        self.assertEqual(self.kprocs[-1], app._fast[2] + n.KHOOK_AT)

    def test_waiting_keys_reach_python_through_the_stub(self):
        app = self.app
        kb = (ctypes.c_uint32 * 6)()
        lp = ctypes.addressof(kb)
        with mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0):
            kb[0], kb[1], kb[2] = 0x5B, 0x5B, n.LLKHF_EXTENDED
            app._fast[3](0, 0x100, lp)                                     # (Win: Python)
            self.assertIsNotNone(app.swapper.kwin)
            kb[0], kb[1], kb[2] = 0x09, 0x0F, 0
            self.assertEqual(app._fast[3](0, 0x100, lp), 1)                # (Tab waits for the Win's keyboard)
            self.assertEqual(app._kpend.value, 1)
            kb[0], kb[1] = 0x41, 0x1E
            self.assertEqual(app._fast[3](0, 0x100, lp), 1)                # (so does any key: in order)
        self.kraw(33, 0x5B)
        self.assertEqual(app._kpend.value, 0)
        self.assertEqual(self.sent, self.WIN_OFF + self.KEYS + [(0x41, False, True)])

    def test_switch_waits_for_waiting_keys(self):
        app = self.app
        self.key(WIN, True)
        self.key(TAB, True)
        self.assertFalse(app.set_fast_now(False))
        self.assertIs(app._khookproc, app._fast[3])                     # (not while keys wait)
        self.assertFalse(app._fast_due)
        self.kraw(33, 0x5B)
        self.assertIs(app._khookproc, app._kpy)                         # (then at once)
        self.assertIsNone(app._fast_due)


class MiceOfTest(unittest.TestCase):
    # mice.mice_of: the mouse collections under the same parent devnode as a keyboard collection (cfgmgr32 faked)
    PARENTS = {"HID\\KBD_A\\1": 100, A: 100, B: 200, "ACPI\\MOUSE\\1": 100, "HID\\KBD_C\\1": None}

    def CM_Locate_DevNodeW(self, node, inst, flags):
        if inst not in self.PARENTS:
            return 13                                                   # CR_NO_SUCH_DEVNODE
        node._obj.value = list(self.PARENTS).index(inst) + 1
        return 0

    def CM_Get_Parent(self, parent, cur, flags):
        p = list(self.PARENTS.values())[cur - 1]
        if p is None:
            return 1
        parent._obj.value = p
        return 0

    def test_mice_of(self):
        from src import mice
        paths = {1: A, 2: B, 3: "ACPI\\MOUSE\\1"}
        with mock.patch.object(mice, "cfgmgr32", self), mock.patch.object(mice, "mouse_handles", lambda: [1, 2, 3]), \
                mock.patch.object(mice, "device_path", lambda h: "\\\\?\\" + paths[h].replace("\\", "#") + "#{x}"):
            self.assertEqual(mice.mice_of("HID\\KBD_A\\1"), frozenset({A}))   # (not B; not an ACPI one)
            self.assertEqual(mice.mice_of("ACPI\\KBD\\1"), frozenset())       # (a laptop's keyboard)
            self.assertEqual(mice.mice_of("HID\\KBD_B\\1"), frozenset())      # (no devnode)
            self.assertEqual(mice.mice_of("HID\\KBD_C\\1"), frozenset())      # (no parent)
            with mock.patch.object(mice, "mouse_handles", lambda: None):
                self.assertIsNone(mice.mice_of("HID\\KBD_A\\1"))              # (unknown: read again later)
            with mock.patch.object(mice, "device_path", lambda h: "" if h == 2 else "\\\\?\\" + paths[h].replace("\\", "#") + "#{x}"):
                self.assertIsNone(mice.mice_of("HID\\KBD_A\\1"))              # (a mouse's path unread: the same)


class FakeTray:
    def __init__(self, keys=None):
        self.keys, self.calls = dict(keys or {}), []

    def get_keys(self):
        return dict(self.keys)

    def set_keys(self, side, keys, text=""):
        self.calls.append((side, keys if keys is None else tuple(keys), text))
        return None if side == "Scroll Right" and self.refuse or keys is None else tuple(keys)

    refuse = False


class KeysWindowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name})
        self.env.start()
        settings.forget()
        from src import keys_window, settings_window
        self.sw, self.kw = settings_window, keys_window
        self.hooks, self.unhooked, self.passed = [], [], []
        self.patches = [
            mock.patch.object(n.user32, "SetWindowsHookExW", lambda kind, proc, h, t: self.hooks.append((kind, proc)) or 777),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: self.unhooked.append(h) or 1),
            mock.patch.object(n.user32, "CallNextHookEx", lambda h, c, wp, lp: self.passed.append(wp) or 0),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.sw.SettingsWindow.close_open()
        self.kw.KeysWindow.close_open()
        self.pump()
        for p in reversed(self.patches):
            p.stop()
        self.env.stop()
        settings.forget()
        self.tmp.cleanup()

    @staticmethod
    def pump():
        msg = ctypes.wintypes.MSG()
        while n.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            n.user32.TranslateMessage(ctypes.byref(msg))
            n.user32.DispatchMessageW(ctypes.byref(msg))

    def text(self, h):
        buf = ctypes.create_unicode_buffer(256)
        n.user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        n.user32.GetWindowTextW(h, buf, 256)
        return buf.value

    def enabled(self, h):
        n.user32.IsWindowEnabled.argtypes = [ctypes.c_void_p]
        return bool(n.user32.IsWindowEnabled(h))

    def click(self, pop, cid):
        n.user32.SendMessageW(pop.controls[cid], 0xF5, 0, 0)   # BM_CLICK

    def key(self, vk, scan, down, ext=0, sys_key=False):
        kb = self.kw.KBDLLHOOKSTRUCT(vk, scan, ext | (0 if down else 0x80), 0, 0)
        wp = (0x104 if sys_key else 0x100) if down else (0x105 if sys_key else 0x101)
        return self.hooks[-1][1](0, wp, ctypes.addressof(kb))

    def fields(self, pop):
        return [self.text(pop.controls[self.kw.ID_KEYS + i]) for i in range(len(self.kw.SIDES))]

    def test_settings_button_opens_it_owned_and_routed(self):
        fake = FakeTray({FORWARD: (F5,), SCROLL_LEFT: K, SWIPE_DOWN: (F5,)})
        win = self.sw.SettingsWindow.show(0, scroll=fake)
        self.assertEqual(self.text(win.controls[self.sw.ID_KEYS]), "Remap Buttons...")
        n.user32.SendMessageW(win.hwnd, n.WM_COMMAND, self.sw.ID_KEYS, 0)
        pop = self.kw.KeysWindow.current
        self.assertIsNotNone(pop)
        n.user32.GetWindow.restype = ctypes.c_void_p
        n.user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.assertEqual(n.user32.GetWindow(pop.hwnd, 4), win.hwnd)     # GW_OWNER
        self.assertEqual(self.text(pop.hwnd), "Remap Buttons")
        self.assertEqual(self.text(pop.controls[self.kw.ID_TEXT]), self.kw.TEXT)
        self.assertEqual([self.text(pop.controls[self.kw.ID_LABEL + i]) for i in range(6)],
                         ["Back", "Forward", "Scroll Left", "Scroll Right", "Swipe Up", "Swipe Down"])
        self.assertEqual(self.fields(pop), ["Not remapped", "F5", "Ctrl + Win + Left", "Not remapped", "Not remapped",
                                            "F5"])
        self.assertEqual([self.enabled(pop.controls[self.kw.ID_CLEAR + i]) for i in range(6)],
                         [False, True, True, False, False, True])
        n.user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        last = ctypes.wintypes.RECT()
        n.user32.GetWindowRect(pop.controls[self.kw.ID_CLEAR + 5], ctypes.byref(last))
        close = ctypes.wintypes.RECT()
        n.user32.GetWindowRect(pop.controls[self.sw.IDOK], ctypes.byref(close))
        self.assertLess(last.bottom, close.top)                              # (all six rows above Close)
        asked = []
        with mock.patch.object(n.user32, "IsDialogMessageW", lambda h, m: asked.append(h) or h == pop.hwnd):
            self.assertTrue(self.sw.SettingsWindow.dialog_message(ctypes.wintypes.MSG()))
        self.assertEqual(asked, [pop.hwnd])                                   # (keys reach it first)
        self.sw.SettingsWindow.close_open()                                  # (closes it too)
        self.assertIsNone(self.kw.KeysWindow.current)

    def test_record_takes_the_keys_held_together(self):
        fake = FakeTray()
        pop = self.kw.KeysWindow.show(0, None, fake)
        self.click(pop, self.kw.ID_RECORD + 4)                               # Swipe Up
        self.assertEqual(self.hooks[-1][0], self.kw.WH_KEYBOARD_LL)
        self.assertEqual(self.fields(pop), ["Not remapped"] * 4 + ["Press the keys...", "Not remapped"])
        self.assertEqual(self.text(pop.controls[self.kw.ID_RECORD + 4]), "Cancel")
        self.assertEqual([self.enabled(pop.controls[self.kw.ID_RECORD + i]) for i in range(6)],
                         [False, False, False, False, True, False])
        self.assertEqual(self.key(0x41, 0x1E, False), 0)                      # (an up whose down it never took)
        self.assertEqual(self.passed, [0x101])
        self.assertEqual(self.key(0x5B, 0x5B, True, ext=1), 1)                # Win, Ctrl, Left: all taken
        self.assertEqual(self.key(0xA2, 0x1D, True, sys_key=True), 1)
        self.assertEqual(self.key(0x25, 0x4B, True, ext=1), 1)
        self.assertEqual(self.key(0x25, 0x4B, True, ext=1), 1)                # (repeating)
        self.assertEqual(self.key(0x25, 0x4B, False, ext=1), 1)               # the first up: the keys are in
        self.pump()
        self.assertEqual(fake.calls, [(SWIPE_UP, K, "Ctrl + Win + Left")])      # (modifiers first)
        self.assertEqual(self.fields(pop)[4], "Ctrl + Win + Left")
        self.assertEqual(self.text(pop.controls[self.kw.ID_RECORD + 4]), "Record")
        self.assertTrue(self.enabled(pop.controls[self.kw.ID_CLEAR + 4]))
        self.assertTrue(self.enabled(pop.controls[self.kw.ID_RECORD]))
        self.assertEqual(self.unhooked, [])                                   # (Ctrl and Win still held)
        self.assertEqual(self.key(0x42, 0x30, True), 0)                       # (a new key after: not taken)
        self.assertEqual(self.key(0xA2, 0x1D, False), 1)
        self.assertEqual(self.key(0x5B, 0x5B, False, ext=1), 1)               # (their ups taken too)
        self.pump()
        self.assertEqual(self.unhooked, [777])                                # then the hook goes
        self.assertIsNone(pop.recorder)
        self.assertEqual(self.passed, [0x101, 0x100])

    def test_cancel_close_and_clear(self):
        fake = FakeTray({BACK: K})
        pop = self.kw.KeysWindow.show(0, None, fake)
        self.click(pop, self.kw.ID_RECORD + 1)
        self.click(pop, self.kw.ID_RECORD + 1)                               # Cancel
        self.assertEqual(self.unhooked, [777])
        self.assertEqual(self.fields(pop)[:2], ["Ctrl + Win + Left", "Not remapped"])
        self.click(pop, self.kw.ID_RECORD + 1)
        self.key(0x74, 0x3F, True)
        self.click(pop, self.kw.ID_RECORD + 1)                               # (Cancel after a key: nothing stored)
        self.pump()
        self.assertEqual(fake.calls, [])
        self.click(pop, self.kw.ID_CLEAR)
        self.assertEqual(fake.calls, [(BACK, None, "Not remapped")])
        self.assertEqual(self.fields(pop)[0], "Not remapped")
        self.assertFalse(self.enabled(pop.controls[self.kw.ID_CLEAR]))
        self.click(pop, self.kw.ID_RECORD + 3)
        n.user32.SendMessageW(pop.hwnd, n.WM_COMMAND, self.sw.IDCANCEL, 0)   # Esc (a click: keys are taken)
        self.assertIsNone(self.kw.KeysWindow.current)
        self.assertEqual(self.unhooked, [777, 777, 777])                     # (closing never leaves the hook)

    def test_do_nothing_and_clear(self):
        fake = FakeTray({BACK: K})
        pop = self.kw.KeysWindow.show(0, None, fake)
        self.assertEqual(self.text(pop.controls[self.kw.ID_NOTHING + 4]), "Do Nothing")
        self.click(pop, self.kw.ID_NOTHING + 4)                              # Swipe Up: turned off
        self.assertEqual(fake.calls, [(SWIPE_UP, (), "Does nothing")])
        self.assertEqual(self.fields(pop)[4], "Does nothing")
        self.assertFalse(self.enabled(pop.controls[self.kw.ID_NOTHING + 4]))
        self.assertTrue(self.enabled(pop.controls[self.kw.ID_CLEAR + 4]))
        self.click(pop, self.kw.ID_NOTHING)                                  # (Back: from keys to nothing)
        self.assertEqual(self.fields(pop)[0], "Does nothing")
        self.click(pop, self.kw.ID_CLEAR + 4)
        self.assertEqual(fake.calls[-1], (SWIPE_UP, None, "Not remapped"))
        self.assertEqual(self.fields(pop)[4], "Not remapped")
        self.assertTrue(self.enabled(pop.controls[self.kw.ID_NOTHING + 4]))
        self.assertFalse(self.enabled(pop.controls[self.kw.ID_CLEAR + 4]))
        self.click(pop, self.kw.ID_RECORD + 2)                               # (recording: none of them)
        self.assertEqual([self.enabled(pop.controls[self.kw.ID_NOTHING + i]) for i in range(6)], [False] * 6)
        self.click(pop, self.kw.ID_NOTHING + 3)
        self.assertEqual(len(fake.calls), 3)

    def test_refused_and_refresh(self):
        fake = FakeTray()
        fake.refuse = True
        pop = self.kw.KeysWindow.show(0, None, fake)
        self.click(pop, self.kw.ID_RECORD + 3)
        self.key(0x74, 0x3F, True)
        self.key(0x74, 0x3F, False)
        self.pump()
        self.assertEqual(self.fields(pop)[3], "Not remapped")                # (shown: what is in effect)
        fake.keys = {FORWARD: (F5,)}
        pop.refresh()
        self.assertEqual(self.fields(pop), ["Not remapped", "F5"] + ["Not remapped"] * 4)

    def test_names(self):
        kw = self.kw
        self.assertEqual(kw.describe(kw.ordered((ARROW, 0xA0 | 0x2A << 8, WIN, 0xA5 | 0x38 << 8 | 1 << 16, CTRL))),
                         "Ctrl + Alt + Shift + Win + Left")
        self.assertEqual(kw.describe(None), "Not remapped")
        self.assertEqual(kw.describe(()), "Does nothing")
        self.assertEqual(kw.key_name(0xA6 | 0x6A << 8 | 1 << 16), "Browser Back")
        self.assertEqual(kw.key_name(0xE9), "Key 233")
        self.assertEqual(kw.key_name(0x7C | 0x64 << 8), "F13")
        self.assertEqual(kw.key_name(0x87), "F24")


class RealHookTest(unittest.TestCase):
    def test_recording_hook_installs_and_goes(self):
        from src import keys_window
        hwnd = n.user32.CreateWindowExW(0, "STATIC", "", 0, 0, 0, 0, 0, None, None, None, None)
        try:
            rec = keys_window.Recorder(hwnd)
            self.assertTrue(rec.hook)
            rec.stop()
            self.assertIsNone(rec.hook)
            rec.stop()   # (twice: nothing)
        finally:
            n.user32.DestroyWindow(hwnd)

    def test_swipes_keyboard_hook_and_raw_input_install_and_go(self):
        # the tray's real WH_KEYBOARD_LL + keyboard raw input (the mouse hook and its raw input stubbed); no key pressed
        real_hook, real_reg = n.user32.SetWindowsHookExW, n.user32.RegisterRawInputDevices
        regs = []

        def reg(rid, count, size):
            if rid._obj.usUsage != 6:
                return 1
            ok = real_reg(rid, count, size)
            regs.append((rid._obj.dwFlags, ok))
            return ok
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}), \
                mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1), \
                mock.patch.object(startup, "refresh", lambda: None), \
                mock.patch.object(n.user32, "SetWindowsHookExW",
                                  lambda kind, proc, h, t: 4242 if kind == n.WH_MOUSE_LL else real_hook(kind, proc, h, t)), \
                mock.patch.object(n.user32, "RegisterRawInputDevices", reg):
            settings.forget()
            settings.save({A}, False)
            settings.set("Keys", {"Swipe Down": [F5]})
            settings.forget()
            app = tray.TrayApp()
            try:
                self.assertTrue(app.khook)
                app.set_keys(SWIPE_DOWN, None)                                # (the real hook removed)
                self.assertIsNone(app.khook)
                self.assertEqual(regs, [(n.RIDEV_INPUTSINK | n.RIDEV_DEVNOTIFY, 1), (n.RIDEV_REMOVE, 1)])
            finally:
                with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None), \
                        mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: 1):
                    n.user32.DestroyWindow(app.hwnd)
                n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
                n.user32.UnregisterClassW(tray.CLASS, app.hinst)
                settings.forget()


if __name__ == "__main__":
    unittest.main()
