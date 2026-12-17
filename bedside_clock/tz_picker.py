"""Region → City timezone scroller state (no pygame dependency)."""

from __future__ import annotations

from dataclasses import dataclass

from bedside_clock.timezone import display_city, regions_and_cities, split_zone


@dataclass
class TimezonePicker:
    width: int
    height: int
    zones_by_region: dict[str, list[str]]
    current: str
    # "local" = OS timezone; "home" = travel home zone (app-only).
    target: str = "local"
    row_height: int = 40
    header_h: int = 56
    footer_h: int = 48
    phase: str = "region"  # region | city | applying | done | error
    region: str | None = None
    scroll: float = 0.0
    message: str = ""
    selected_zone: str | None = None
    _drag_y: float | None = None
    _drag_scroll: float = 0.0
    _moved: bool = False
    _tap_slop: float = 12.0

    @classmethod
    def from_zones(
        cls,
        width: int,
        height: int,
        zones: list[str],
        current: str,
        target: str = "local",
    ) -> "TimezonePicker":
        return cls(
            width=width,
            height=height,
            zones_by_region=regions_and_cities(zones),
            current=current,
            target=target,
        )

    @property
    def regions(self) -> list[str]:
        return list(self.zones_by_region.keys())

    @property
    def items(self) -> list[str]:
        if self.phase == "city" and self.region:
            return self.zones_by_region.get(self.region, [])
        return self.regions

    @property
    def list_top(self) -> int:
        return self.header_h

    @property
    def list_bottom(self) -> int:
        return self.height - self.footer_h

    @property
    def list_height(self) -> int:
        return max(1, self.list_bottom - self.list_top)

    def max_scroll(self) -> float:
        content = len(self.items) * self.row_height
        return float(max(0, content - self.list_height))

    def clamp_scroll(self) -> None:
        self.scroll = max(0.0, min(self.scroll, self.max_scroll()))

    def item_at_y(self, y: float) -> int | None:
        if y < self.list_top or y >= self.list_bottom:
            return None
        index = int((y - self.list_top + self.scroll) // self.row_height)
        if 0 <= index < len(self.items):
            return index
        return None

    def label_for(self, item: str) -> str:
        if self.phase == "city":
            _, city = split_zone(item)
            return display_city(city)
        return item

    def title(self) -> str:
        home = self.target == "home"
        if self.phase == "city" and self.region:
            return self.region
        if self.phase == "applying":
            return "Setting…"
        if self.phase == "done":
            return "Home timezone set" if home else "Timezone set"
        if self.phase == "error":
            return "Home timezone failed" if home else "Timezone failed"
        return "Home timezone" if home else "Timezone"

    def footer_left(self) -> str:
        if self.phase == "city":
            return "Back"
        return "Cancel"

    def in_footer(self, x: float, y: float) -> bool:
        return y >= self.list_bottom

    def on_down(self, x: float, y: float) -> None:
        if self.phase in ("applying", "done", "error"):
            return
        self._drag_y = y
        self._drag_scroll = self.scroll
        self._moved = False

    def on_move(self, x: float, y: float) -> None:
        if self._drag_y is None or self.phase in ("applying", "done", "error"):
            return
        dy = y - self._drag_y
        if abs(dy) > self._tap_slop:
            self._moved = True
        self.scroll = self._drag_scroll - dy
        self.clamp_scroll()

    def on_up(self, x: float, y: float) -> str | None:
        """Handle release. Returns an action: cancel|back|select|dismiss|None."""
        if self.phase == "applying":
            return None
        if self.phase in ("done", "error"):
            self._drag_y = None
            return "dismiss"

        moved = self._moved
        self._drag_y = None
        self._moved = False

        if self.in_footer(x, y) and not moved:
            if self.phase == "city":
                self.phase = "region"
                self.region = None
                self.scroll = 0.0
                return "back"
            return "cancel"

        if moved:
            return None

        index = self.item_at_y(y)
        if index is None:
            return None
        item = self.items[index]
        if self.phase == "region":
            self.region = item
            self.phase = "city"
            self.scroll = 0.0
            # Prefer scrolling so the current city is visible when possible.
            zones = self.zones_by_region.get(item, [])
            if self.current in zones:
                idx = zones.index(self.current)
                self.scroll = float(idx * self.row_height)
                self.clamp_scroll()
            return "select"
        # city
        self.selected_zone = item
        self.phase = "applying"
        self.message = item
        return "apply"

    def mark_done(self, zone: str) -> None:
        self.current = zone
        self.selected_zone = zone
        self.phase = "done"
        self.message = zone

    def mark_error(self, err: str) -> None:
        self.phase = "error"
        self.message = err or "set failed"
