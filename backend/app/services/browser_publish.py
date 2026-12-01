"""Browser automation publishing lane (docs/ARCHITECTURE.md section 8).

Windows-only, pyautogui/pynput/pygetwindow. Targets a logged-in Instagram
Creator Studio / Meta Business Suite tab at a *known, calibrated* resolution.

All coordinates are resolution-relative; they are stored in
data/browser_calibration.json and must be re-calibrated when the window size
or OS DPI changes.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyautogui
import pygetwindow as gw
from pynput import keyboard, mouse

from ..config import get_settings

log = logging.getLogger("studio.browser_publish")

# Fail-safe: dragging to (0,0) aborts
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05


@dataclass(frozen=True)
class CalibrationPoint:
    """A single click target stored as (x_frac, y_frac) of the client rect."""

    name: str
    x_frac: float
    y_frac: float
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "x_frac": self.x_frac,
            "y_frac": self.y_frac,
            "description": self.description,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> CalibrationPoint:
        return CalibrationPoint(
            name=d["name"],
            x_frac=float(d["x_frac"]),
            y_frac=float(d["y_frac"]),
            description=d.get("description", ""),
        )


DEFAULT_CALIBRATION: dict[str, CalibrationPoint] = {
    # These are placeholders — user MUST run calibration before first use
    "create_button": CalibrationPoint(
        "create_button", 0.5, 0.1, "Top 'Create' button in Creator Studio"
    ),
    "reels_tab": CalibrationPoint(
        "reels_tab", 0.5, 0.15, "Reels tab in create dialog"
    ),
    "upload_area": CalibrationPoint(
        "upload_area", 0.5, 0.4, "Drag-drop / browse area for video"
    ),
    "caption_box": CalibrationPoint(
        "caption_box", 0.5, 0.6, "Caption textarea"
    ),
    "location_box": CalibrationPoint(
        "location_box", 0.5, 0.7, "Location input"
    ),
    "audience_dropdown": CalibrationPoint(
        "audience_dropdown", 0.5, 0.75, "Audience/visibility dropdown"
    ),
    "schedule_toggle": CalibrationPoint(
        "schedule_toggle", 0.5, 0.8, "Schedule post toggle"
    ),
    "schedule_datetime": CalibrationPoint(
        "schedule_datetime", 0.5, 0.85, "Date/time picker"
    ),
    "share_button": CalibrationPoint(
        "share_button", 0.5, 0.9, "Final Share/Post button"
    ),
    "close_dialog": CalibrationPoint(
        "close_dialog", 0.95, 0.05, "Close dialog X"
    ),
}


class BrowserPublisher:
    """Drives a real browser window to publish Reels via UI automation."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.calibration_path = (
            Path(self.settings.assets_dir).resolve().parent / "data" / "browser_calibration.json"
        )
        self.calibration: dict[str, CalibrationPoint] = {}
        self.window: gw.Window | None = None
        self._load_calibration()

    # ------------------------------------------------------------------ calibration
    def _load_calibration(self) -> None:
        if self.calibration_path.exists():
            try:
                with self.calibration_path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                self.calibration = {
                    k: CalibrationPoint.from_dict(v) for k, v in data.items()
                }
                log.info("Loaded browser calibration from %s", self.calibration_path)
                return
            except Exception as e:
                log.warning("Failed to load calibration: %s", e)
        self.calibration = DEFAULT_CALIBRATION.copy()
        self._save_calibration()

    def _save_calibration(self) -> None:
        self.calibration_path.parent.mkdir(parents=True, exist_ok=True)
        with self.calibration_path.open("w", encoding="utf-8") as f:
            json.dump(
                {k: v.to_dict() for k, v in self.calibration.items()},
                f,
                indent=2,
            )
        log.info("Saved browser calibration to %s", self.calibration_path)

    def update_calibration(self, points: dict[str, dict[str, float]]) -> None:
        """Update calibration points from a dict of {name: {x_frac, y_frac}}."""
        for name, coords in points.items():
            if name in self.calibration:
                self.calibration[name] = CalibrationPoint(
                    name=name,
                    x_frac=coords["x_frac"],
                    y_frac=coords["y_frac"],
                    description=self.calibration[name].description,
                )
        self._save_calibration()

    def get_calibration(self) -> dict[str, dict[str, Any]]:
        return {k: v.to_dict() for k, v in self.calibration.items()}

    # ------------------------------------------------------------------ window management
    def find_window(self, title_substring: str = "Instagram") -> gw.Window | None:
        """Locate a browser window containing the title substring (case-insensitive)."""
        target = title_substring.lower()
        for w in gw.getAllWindows():
            if w.title and target in w.title.lower() and w.visible:
                self.window = w
                log.info("Found window: %s (%dx%d at %d,%d)", w.title, w.width, w.height, w.left, w.top)
                return w
        log.warning("No visible window matching '%s'", title_substring)
        return None

    def activate(self) -> bool:
        if not self.window:
            return False
        try:
            self.window.activate()
            time.sleep(0.2)
            return True
        except Exception as e:
            log.error("Failed to activate window: %s", e)
            return False

    def get_client_rect(self) -> tuple[int, int, int, int] | None:
        """Return (left, top, width, height) of the window's client area."""
        if not self.window:
            return None
        return (self.window.left, self.window.top, self.window.width, self.window.height)

    def frac_to_screen(self, x_frac: float, y_frac: float) -> tuple[int, int] | None:
        rect = self.get_client_rect()
        if not rect:
            return None
        left, top, width, height = rect
        return (int(left + width * x_frac), int(top + height * y_frac))

    # ------------------------------------------------------------------ low-level actions
    def click(self, name: str, delay: float = 0.3) -> bool:
        """Click a calibrated point by name."""
        pt = self.calibration.get(name)
        if not pt:
            log.error("Calibration point '%s' not found", name)
            return False
        screen = self.frac_to_screen(pt.x_frac, pt.y_frac)
        if not screen:
            return False
        pyautogui.moveTo(*screen, duration=0.15)
        pyautogui.click()
        time.sleep(delay)
        return True

    def type_text(self, text: str, interval: float = 0.01) -> None:
        """Type text at current cursor position."""
        pyautogui.write(text, interval=interval)

    def press_key(self, key: str) -> None:
        pyautogui.press(key)

    def hotkey(self, *keys: str) -> None:
        pyautogui.hotkey(*keys)

    def drag_file(self, file_path: str, target_name: str = "upload_area") -> bool:
        """Drag a file from Explorer to the upload area. Windows only."""
        target = self.frac_to_screen(
            self.calibration[target_name].x_frac, self.calibration[target_name].y_frac
        )
        if not target:
            return False
        # Open file dialog via Ctrl+O, paste path, Enter, then drag to target
        # Simpler: click upload area, Ctrl+O, paste, Enter
        self.click(target_name)
        time.sleep(0.3)
        self.hotkey("ctrl", "o")
        time.sleep(0.5)
        pyautogui.write(file_path, interval=0.01)
        time.sleep(0.2)
        pyautogui.press("enter")
        time.sleep(1.0)
        return True

    # ------------------------------------------------------------------ high-level flow
    def publish_reel(
        self,
        video_path: str,
        caption: str,
        location: str | None = None,
        schedule_at: str | None = None,
        window_title: str = "Instagram",
    ) -> tuple[bool, str]:
        """Full publish flow. Returns (success, message)."""
        if self.settings.dry_run:
            log.info("DRY RUN: would publish %s with caption: %s", video_path, caption[:80])
            return True, "dry-run ok"

        if not self.find_window(window_title):
            return False, f"No browser window matching '{window_title}'"
        if not self.activate():
            return False, "Failed to activate window"

        try:
            # 1. Click Create
            if not self.click("create_button"):
                return False, "Create button click failed"
            time.sleep(1.0)

            # 2. Click Reels tab
            if not self.click("reels_tab"):
                return False, "Reels tab click failed"
            time.sleep(0.5)

            # 3. Upload video
            if not self.drag_file(video_path, "upload_area"):
                return False, "Video upload failed"
            time.sleep(3.0)  # wait for upload/processing

            # 4. Caption
            if not self.click("caption_box"):
                return False, "Caption box click failed"
            self.hotkey("ctrl", "a")
            self.type_text(caption)
            time.sleep(0.3)

            # 5. Location (optional)
            if location:
                if not self.click("location_box"):
                    return False, "Location box click failed"
                self.hotkey("ctrl", "a")
                self.type_text(location)
                time.sleep(0.3)

            # 6. Schedule (optional)
            if schedule_at:
                if not self.click("schedule_toggle"):
                    return False, "Schedule toggle click failed"
                time.sleep(0.3)
                if not self.click("schedule_datetime"):
                    return False, "Datetime picker click failed"
                self.hotkey("ctrl", "a")
                self.type_text(schedule_at)
                time.sleep(0.3)

            # 7. Share
            if not self.click("share_button"):
                return False, "Share button click failed"
            time.sleep(2.0)

            return True, "published"

        except pyautogui.FailSafeException:
            return False, "Failsafe triggered (mouse at 0,0)"
        except Exception as e:
            log.exception("Publish failed")
            return False, f"Exception: {e}"


# Singleton for API/router
publisher = BrowserPublisher()


# -------------------------------------------------------------------------- calibration UI helpers
class CalibrationSession:
    """Interactive calibration: records mouse clicks relative to the target window."""

    def __init__(self, publisher: BrowserPublisher):
        self.publisher = publisher
        self.points: dict[str, CalibrationPoint] = {}
        self.current_name: str | None = None
        self.listener: mouse.Listener | None = None

    def start(self, window_title: str = "Instagram") -> None:
        if not self.publisher.find_window(window_title):
            raise RuntimeError(f"Window '{window_title}' not found")
        self.publisher.activate()
        print(f"Calibrating against window: {self.publisher.window.title}")
        print("Click each target in order. Press ESC to finish early.")
        for name in [
            "create_button",
            "reels_tab",
            "upload_area",
            "caption_box",
            "location_box",
            "audience_dropdown",
            "schedule_toggle",
            "schedule_datetime",
            "share_button",
            "close_dialog",
        ]:
            self.current_name = name
            desc = self.publisher.calibration[name].description
            print(f"\n→ Click: {name} ({desc})")
            self._wait_for_click()
            if self.current_name is None:  # ESC pressed
                break
        if self.points:
            self.publisher.update_calibration(
                {n: {"x_frac": p.x_frac, "y_frac": p.y_frac} for n, p in self.points.items()}
            )
            print("\nCalibration saved.")
        else:
            print("\nNo points recorded.")

    def _wait_for_click(self) -> None:
        done = False

        def on_click(x: int, y: int, button: mouse.Button, pressed: bool) -> bool | None:
            nonlocal done
            if not pressed or self.current_name is None:
                return True
            rect = self.publisher.get_client_rect()
            if not rect:
                return True
            left, top, width, height = rect
            x_frac = (x - left) / width
            y_frac = (y - top) / height
            if 0 <= x_frac <= 1 and 0 <= y_frac <= 1:
                self.points[self.current_name] = CalibrationPoint(
                    self.current_name, x_frac, y_frac, self.publisher.calibration[self.current_name].description
                )
                print(f"  Recorded: ({x_frac:.4f}, {y_frac:.4f})")
            done = True
            return False  # stop listener

        self.listener = mouse.Listener(on_click=on_click)
        self.listener.start()
        # Also listen for ESC to cancel
        def on_press(key: keyboard.Key | keyboard.KeyCode | None) -> bool | None:
            if key == keyboard.Key.esc:
                self.current_name = None
                return False
            return True
        kb_listener = keyboard.Listener(on_press=on_press)
        kb_listener.start()
        self.listener.join()
        kb_listener.stop()