"""Corner gesture state machine and touch scaling (no display required)."""

from __future__ import annotations

import os
import unittest

from bedside_clock.gesture import CornerGesture, GestureConfig, corner_rect
from bedside_clock.touch_linux import scale_touch

W, H = 480, 320
CORNER = (470, 310)  # inside bottom_right
OUTSIDE = (240, 160)


def make() -> CornerGesture:
    return CornerGesture(GestureConfig(), W, H)


def hold_and_release(g: CornerGesture, t0: float = 0.0) -> float:
    g.on_down(*CORNER, t0)
    g.tick(t0 + 1.6)
    g.on_up(t0 + 1.7)
    return t0 + 1.7


class GestureTests(unittest.TestCase):
    def test_corner_rect(self) -> None:
        self.assertEqual(corner_rect("bottom_right", 90, W, H), (390, 230, 480, 320))
        self.assertEqual(corner_rect("top_left", 90, W, H), (0, 0, 90, 90))

    def test_full_sequence_triggers(self) -> None:
        g = make()
        t = hold_and_release(g)
        self.assertEqual(g.state, g.ARMED)
        self.assertFalse(g.on_down(*CORNER, t + 0.3))
        g.on_up(t + 0.4)
        self.assertFalse(g.on_down(*CORNER, t + 0.7))
        g.on_up(t + 0.8)
        self.assertTrue(g.on_down(*CORNER, t + 1.1))
        self.assertEqual(g.state, g.IDLE)

    def test_short_press_does_not_arm(self) -> None:
        g = make()
        g.on_down(*CORNER, 0.0)
        g.on_up(0.5)
        self.assertEqual(g.state, g.IDLE)

    def test_tap_outside_cancels(self) -> None:
        g = make()
        t = hold_and_release(g)
        g.on_down(*CORNER, t + 0.2)
        g.on_up(t + 0.3)
        self.assertFalse(g.on_down(*OUTSIDE, t + 0.5))
        self.assertEqual(g.state, g.IDLE)

    def test_window_timeout_cancels(self) -> None:
        g = make()
        t = hold_and_release(g)
        g.tick(t + 3.5)
        self.assertEqual(g.state, g.IDLE)
        self.assertFalse(g.on_down(*CORNER, t + 3.6))

    def test_dragging_out_of_corner_cancels_hold(self) -> None:
        g = make()
        g.on_down(*CORNER, 0.0)
        g.on_move(*OUTSIDE, 0.5)
        self.assertEqual(g.state, g.IDLE)

    def test_hold_counts_even_if_tick_missed(self) -> None:
        g = make()
        g.on_down(*CORNER, 0.0)
        g.on_up(2.0)
        self.assertEqual(g.state, g.ARMED)

    def test_progress(self) -> None:
        g = make()
        g.on_down(*CORNER, 0.0)
        self.assertAlmostEqual(g.progress(0.75), 0.5)


class ScaleTouchTests(unittest.TestCase):
    def test_identity(self) -> None:
        self.assertEqual(scale_touch(0, 0, (0, 319), (0, 479), 320, 480), (0, 0))
        self.assertEqual(scale_touch(319, 479, (0, 319), (0, 479), 320, 480), (319, 479))

    def test_invert_and_swap(self) -> None:
        x, y = scale_touch(0, 0, (0, 319), (0, 479), 320, 480, invert_x=True)
        self.assertEqual((x, y), (319, 0))
        x, y = scale_touch(479, 0, (0, 479), (0, 319), 320, 480, swap_xy=True)
        self.assertEqual((x, y), (0, 479))


class Rgb565Tests(unittest.TestCase):
    def test_pack_red(self) -> None:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame

        from bedside_clock.fb1 import surface_to_rgb565

        pygame.init()
        pygame.display.set_mode((1, 1))
        surface = pygame.Surface((320, 480))
        surface.fill((255, 0, 0))
        data = surface_to_rgb565(surface)
        self.assertEqual(len(data), 320 * 480 * 2)
        self.assertEqual(data[:2], (0xF800).to_bytes(2, "little"))
        pygame.quit()


if __name__ == "__main__":
    unittest.main()
