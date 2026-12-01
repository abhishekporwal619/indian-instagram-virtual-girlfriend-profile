"""Tests for browser_publish service (docs/ARCHITECTURE.md section 8)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.services.browser_publish import (
    BrowserPublisher,
    CalibrationPoint,
    CalibrationSession,
    DEFAULT_CALIBRATION,
    publisher,
)


class TestCalibrationPoint:
    def test_to_dict(self):
        pt = CalibrationPoint("test", 0.25, 0.75, "desc")
        d = pt.to_dict()
        assert d == {"name": "test", "x_frac": 0.25, "y_frac": 0.75, "description": "desc"}

    def test_from_dict(self):
        d = {"name": "test", "x_frac": 0.25, "y_frac": 0.75, "description": "desc"}
        pt = CalibrationPoint.from_dict(d)
        assert pt.name == "test"
        assert pt.x_frac == 0.25
        assert pt.y_frac == 0.75
        assert pt.description == "desc"

    def test_from_dict_minimal(self):
        d = {"name": "test", "x_frac": 0.5, "y_frac": 0.5}
        pt = CalibrationPoint.from_dict(d)
        assert pt.description == ""


class TestBrowserPublisher:
    def test_default_calibration_loaded(self):
        """DEFAULT_CALIBRATION should have all required points."""
        required = [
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
        ]
        for name in required:
            assert name in DEFAULT_CALIBRATION
            pt = DEFAULT_CALIBRATION[name]
            assert 0 <= pt.x_frac <= 1
            assert 0 <= pt.y_frac <= 1

    def test_frac_to_screen_none_when_no_window(self):
        pub = BrowserPublisher()
        pub.window = None
        assert pub.frac_to_screen(0.5, 0.5) is None

    @patch("app.services.browser_publish.gw")
    def test_find_window_sets_window(self, mock_gw):
        mock_win = MagicMock()
        mock_win.title = "Instagram - Creator Studio"
        mock_win.visible = True
        mock_win.left = 100
        mock_win.top = 100
        mock_win.width = 1280
        mock_win.height = 720
        mock_gw.getAllWindows.return_value = [mock_win]

        pub = BrowserPublisher()
        result = pub.find_window("instagram")

        assert result is mock_win
        assert pub.window is mock_win

    @patch("app.services.browser_publish.gw")
    def test_find_window_returns_none_if_not_found(self, mock_gw):
        mock_win = MagicMock()
        mock_win.title = "Chrome Browser"
        mock_win.visible = True
        mock_gw.getAllWindows.return_value = [mock_win]

        pub = BrowserPublisher()
        result = pub.find_window("instagram")

        assert result is None

    @patch("app.services.browser_publish.gw")
    def test_find_window_ignores_invisible(self, mock_gw):
        mock_win = MagicMock()
        mock_win.title = "Instagram"
        mock_win.visible = False
        mock_gw.getAllWindows.return_value = [mock_win]

        pub = BrowserPublisher()
        result = pub.find_window("instagram")

        assert result is None

    @patch("app.services.browser_publish.pyautogui")
    @patch("app.services.browser_publish.gw")
    def test_click_calls_pyautogui(self, mock_gw, mock_pyautogui):
        mock_win = MagicMock()
        mock_win.left = 0
        mock_win.top = 0
        mock_win.width = 1000
        mock_win.height = 800
        mock_win.visible = True
        mock_win.title = "Instagram"
        mock_gw.getAllWindows.return_value = [mock_win]

        pub = BrowserPublisher()
        pub.find_window("instagram")

        # create_button is at (0.5, 0.1) -> (500, 80)
        result = pub.click("create_button", delay=0.0)

        assert result is True
        mock_pyautogui.moveTo.assert_called_with(500, 80, duration=0.15)
        mock_pyautogui.click.assert_called_once()

    def test_click_returns_false_for_unknown_point(self):
        pub = BrowserPublisher()
        pub.window = MagicMock()
        pub.window.left = 0
        pub.window.top = 0
        pub.window.width = 1000
        pub.window.height = 800

        result = pub.click("nonexistent")
        assert result is False

    @patch("app.services.browser_publish.pyautogui")
    def test_type_text_calls_pyautogui(self, mock_pyautogui):
        pub = BrowserPublisher()
        pub.type_text("hello")
        mock_pyautogui.write.assert_called_with("hello", interval=0.01)

    @patch("app.services.browser_publish.pyautogui")
    def test_press_key_calls_pyautogui(self, mock_pyautogui):
        pub = BrowserPublisher()
        pub.press_key("enter")
        mock_pyautogui.press.assert_called_with("enter")

    @patch("app.services.browser_publish.pyautogui")
    def test_hotkey_calls_pyautogui(self, mock_pyautogui):
        pub = BrowserPublisher()
        pub.hotkey("ctrl", "a")
        mock_pyautogui.hotkey.assert_called_with("ctrl", "a")


class TestCalibrationPersistence:
    """Test calibration load/save round-trip."""

    def test_save_and_load_roundtrip(self, tmp_path: Path):
        cal_file = tmp_path / "cal.json"
        # Mock the path
        pub = BrowserPublisher()
        pub.calibration_path = cal_file

        # Modify a point
        pub.calibration["create_button"] = CalibrationPoint("create_button", 0.123, 0.456, "test")
        pub._save_calibration()

        # Load into new publisher
        pub2 = BrowserPublisher()
        pub2.calibration_path = cal_file
        pub2._load_calibration()

        pt = pub2.calibration["create_button"]
        assert pt.x_frac == 0.123
        assert pt.y_frac == 0.456
        assert pt.description == "test"

    def test_update_calibration_partial(self, tmp_path: Path):
        cal_file = tmp_path / "cal.json"
        pub = BrowserPublisher()
        pub.calibration_path = cal_file

        pub.update_calibration({"create_button": {"x_frac": 0.9, "y_frac": 0.1}})

        pt = pub.calibration["create_button"]
        assert pt.x_frac == 0.9
        assert pt.y_frac == 0.1
        # Description preserved
        assert pt.description == DEFAULT_CALIBRATION["create_button"].description


class TestCalibrationSession:
    @patch("app.services.browser_publish.mouse.Listener")
    @patch("app.services.browser_publish.keyboard.Listener")
    def test_wait_for_click_records_point(self, mock_kb, mock_mouse):
        pub = BrowserPublisher()
        pub.window = MagicMock()
        pub.window.left = 0
        pub.window.top = 0
        pub.window.width = 1000
        pub.window.height = 1000

        session = CalibrationSession(pub)
        session.current_name = "create_button"

        # Call _wait_for_click which creates the Listener
        session._wait_for_click()

        # Get the on_click callback from the Listener constructor call
        on_click = mock_mouse.call_args[1]["on_click"]
        # Click at (500, 500) -> (0.5, 0.5)
        on_click(500, 500, MagicMock(), True)

        assert "create_button" in session.points
        pt = session.points["create_button"]
        assert pt.x_frac == 0.5
        assert pt.y_frac == 0.5


class TestPublisherSingleton:
    def test_singleton_exists(self):
        assert publisher is not None
        assert isinstance(publisher, BrowserPublisher)


# Dry-run tests for publish_reel (no actual browser interaction)
class TestPublishReelDryRun:
    @patch("app.services.browser_publish.get_settings")
    def test_publish_reel_dry_run_returns_ok(self, mock_settings):
        mock_settings.return_value.dry_run = True
        mock_settings.return_value.assets_dir = "/fake/assets"

        pub = BrowserPublisher()
        # find_window should not be called in dry_run
        ok, msg = pub.publish_reel(
            video_path="/fake/video.mp4",
            caption="Test caption",
            window_title="Instagram",
        )

        assert ok is True
        assert msg == "dry-run ok"