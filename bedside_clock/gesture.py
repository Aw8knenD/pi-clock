"""Hidden gestures: corner hold+taps, and center long-press."""

from __future__ import annotations

from dataclasses import dataclass

CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")


def center_rect(size: int, width: int, height: int) -> tuple[int, int, int, int]:
    """Return (x0, y0, x1, y1) of a square hot zone centered on the display."""
    side = max(40, min(size, width, height))
    x0 = (width - side) // 2
    y0 = (height - side) // 2
    return x0, y0, x0 + side, y0 + side


class ZonePress:
    """Press a rectangular hot zone: short tap or long-press on release."""

    IDLE = "idle"
    PRESSING = "pressing"
    HELD = "held"

    def __init__(self, rect: tuple[int, int, int, int], hold_seconds: float = 1.5) -> None:
        self.rect = rect
        self.hold_seconds = float(hold_seconds)
        self.slack = 24
        self._reset()

    def _reset(self) -> None:
        self.state = self.IDLE
        self.press_start = 0.0

    def in_zone(self, x: float, y: float, slack: int = 0) -> bool:
        x0, y0, x1, y1 = self.rect
        return x0 - slack <= x < x1 + slack and y0 - slack <= y < y1 + slack

    def tick(self, t: float) -> None:
        if self.state == self.PRESSING and t - self.press_start >= self.hold_seconds:
            self.state = self.HELD

    def on_down(self, x: float, y: float, t: float) -> None:
        self.tick(t)
        if self.state == self.IDLE and self.in_zone(x, y):
            self.state = self.PRESSING
            self.press_start = t

    def on_move(self, x: float, y: float, t: float) -> None:
        self.tick(t)
        if self.state in (self.PRESSING, self.HELD) and not self.in_zone(x, y, self.slack):
            self._reset()

    def on_up(self, t: float) -> str | None:
        """Return ``\"tap\"``, ``\"hold\"``, or None."""
        self.tick(t)
        if self.state == self.HELD:
            self._reset()
            return "hold"
        if self.state == self.PRESSING:
            self._reset()
            return "tap"
        self._reset()
        return None

    def progress(self, t: float) -> float:
        if self.state == self.PRESSING:
            return min(1.0, (t - self.press_start) / self.hold_seconds)
        if self.state == self.HELD:
            return 1.0
        return 0.0


class CenterLongPress(ZonePress):
    """Hold the screen center, then release to fire (no tap sequence)."""

    def __init__(self, width: int, height: int, size: int = 140, hold_seconds: float = 1.5) -> None:
        super().__init__(center_rect(size, width, height), hold_seconds=hold_seconds)

    def on_up(self, t: float) -> bool:  # type: ignore[override]
        """Return True when a completed long-press is released."""
        return super().on_up(t) == "hold"


class CornerPress(ZonePress):
    """Short tap or long-press in a named corner."""

    def __init__(
        self,
        corner: str,
        width: int,
        height: int,
        size: int = 90,
        hold_seconds: float = 1.5,
    ) -> None:
        super().__init__(corner_rect(corner, size, width, height), hold_seconds=hold_seconds)



@dataclass(frozen=True)
class GestureConfig:
    corner: str = "bottom_right"
    corner_size: int = 90
    hold_seconds: float = 1.5
    tap_window_seconds: float = 3.0
    taps: int = 3
    # Extra margin so a finger drifting slightly during the hold still counts.
    slack: int = 20

    @classmethod
    def from_dict(cls, raw: dict) -> "GestureConfig":
        corner = str(raw.get("corner", cls.corner))
        if corner not in CORNERS:
            raise ValueError(f"gesture.corner must be one of {CORNERS}, got {corner!r}")
        return cls(
            corner=corner,
            corner_size=int(raw.get("corner_size", cls.corner_size)),
            hold_seconds=float(raw.get("hold_seconds", cls.hold_seconds)),
            tap_window_seconds=float(raw.get("tap_window_seconds", cls.tap_window_seconds)),
            taps=max(1, int(raw.get("taps", cls.taps))),
        )


def corner_rect(corner: str, size: int, width: int, height: int) -> tuple[int, int, int, int]:
    """Return (x0, y0, x1, y1) of the hot corner in logical coordinates."""
    left = corner.endswith("left")
    top = corner.startswith("top")
    x0 = 0 if left else width - size
    y0 = 0 if top else height - size
    return x0, y0, x0 + size, y0 + size


class CornerGesture:
    IDLE = "idle"
    PRESSING = "pressing"
    HELD = "held"
    ARMED = "armed"

    def __init__(self, cfg: GestureConfig, width: int, height: int) -> None:
        self.cfg = cfg
        self.rect = corner_rect(cfg.corner, cfg.corner_size, width, height)
        self._reset()

    def _reset(self) -> None:
        self.state = self.IDLE
        self.press_start = 0.0
        self.deadline = 0.0
        self.taps = 0

    def in_corner(self, x: float, y: float, slack: int = 0) -> bool:
        x0, y0, x1, y1 = self.rect
        return x0 - slack <= x < x1 + slack and y0 - slack <= y < y1 + slack

    def tick(self, t: float) -> None:
        if self.state == self.PRESSING and t - self.press_start >= self.cfg.hold_seconds:
            self.state = self.HELD
        elif self.state == self.ARMED and t > self.deadline:
            self._reset()

    def on_down(self, x: float, y: float, t: float) -> bool:
        """Return True when the gesture completes."""
        self.tick(t)
        if self.state == self.IDLE:
            if self.in_corner(x, y):
                self.state = self.PRESSING
                self.press_start = t
        elif self.state == self.ARMED:
            if not self.in_corner(x, y, self.cfg.slack):
                self._reset()
                return False
            self.taps += 1
            if self.taps >= self.cfg.taps:
                self._reset()
                return True
        return False

    def on_move(self, x: float, y: float, t: float) -> None:
        self.tick(t)
        if self.state in (self.PRESSING, self.HELD) and not self.in_corner(x, y, self.cfg.slack):
            self._reset()

    def on_up(self, t: float) -> None:
        self.tick(t)
        if self.state == self.PRESSING:
            self._reset()
        elif self.state == self.HELD:
            self.state = self.ARMED
            self.deadline = t + self.cfg.tap_window_seconds
            self.taps = 0

    def progress(self, t: float) -> float:
        """Hold progress 0..1 while pressing; 1 once held/armed."""
        if self.state == self.PRESSING:
            return min(1.0, (t - self.press_start) / self.cfg.hold_seconds)
        if self.state in (self.HELD, self.ARMED):
            return 1.0
        return 0.0
