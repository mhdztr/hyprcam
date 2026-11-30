"""OpenCV V4L2 capture running in a Qt worker thread."""

from __future__ import annotations

import time
from typing import Any

import cv2
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .background import BackgroundProcessor
from .config import Config
from .effects import apply_effects

FALLBACK_FORMATS = ("MJPG", "YUYV", "YUY2")
IDLE_FPS = 5
MAX_FAILURES = 10
RECONNECT_DELAY_MS = 500
STATS_INTERVAL = 1.0


def fourcc(code: str) -> int:
    """Pack a four-character pixel-format code the way OpenCV's FOURCC does."""
    return sum(ord(character) << (8 * index) for index, character in enumerate(code))


def open_capture(config: Config) -> tuple[Any, str]:
    """Open a V4L2 capture, trying the requested format before the fallbacks."""
    candidates = list(dict.fromkeys((config.pixel_format, *FALLBACK_FORMATS)))
    last_error = ""
    for code in candidates:
        capture = cv2.VideoCapture(config.device, cv2.CAP_V4L2)
        capture.set(cv2.CAP_PROP_FOURCC, fourcc(code))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)
        capture.set(cv2.CAP_PROP_FPS, config.fps)
        if capture.isOpened():
            return capture, code
        last_error = f" (tried {code})"
        capture.release()
    raise RuntimeError(f"Could not open {config.device} with OpenCV/V4L2{last_error}")


def frame_to_qimage(frame: Any, mirror: bool) -> QImage:
    """Convert an OpenCV BGR frame to an owned RGB QImage in one copy."""
    height, width, channels = frame.shape
    if channels == 4:
        # OpenCV's BGRA bytes match Qt's ARGB32 layout on little-endian hosts.
        image = QImage(frame.data, width, height, frame.strides[0], QImage.Format.Format_ARGB32)
    else:
        image = QImage(frame.data, width, height, frame.strides[0], QImage.Format.Format_BGR888)
    return image.mirrored(True, False) if mirror else image.copy()


class CameraThread(QThread):
    """Capture frames, apply effects and emit them as QImages until stopped."""

    frame_ready = Signal(QImage)
    error = Signal(str)
    status = Signal(str)
    stats = Signal(float, int, int)  # FPS, dropped frames, reconnects
    format_selected = Signal(str)

    def __init__(self, config: Config, parent: Any | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.background = BackgroundProcessor(config)
        self.active = True

    def update_config(self, config: Config) -> None:
        """Swap in live settings without restarting the capture."""
        self.config = config
        self.background.update_config(config)

    def set_active(self, active: bool) -> None:
        """Throttle capture when the window is hidden or minimized."""
        self.active = active

    def run(self) -> None:
        """Open the camera and emit frames until interruption or failure."""
        try:
            capture, selected_format = open_capture(self.config)
        except Exception as exc:
            self.error.emit(str(exc))
            return

        self.format_selected.emit(selected_format)
        failures = 0
        dropped = 0
        reconnects = 0
        emitted = 0
        stats_started = time.monotonic()
        next_read = stats_started
        try:
            while not self.isInterruptionRequested():
                now = time.monotonic()
                idle = not self.active
                target_fps = IDLE_FPS if idle else max(1, self.config.fps)
                if now < next_read:
                    self.msleep(max(1, int((next_read - now) * 1000)))
                    continue
                next_read = now + 1.0 / target_fps

                ok, frame = capture.read()
                if not ok or frame is None:
                    failures += 1
                    dropped += 1
                    if failures >= MAX_FAILURES:
                        self.status.emit("Camera disconnected; trying to reconnect")
                        capture.release()
                        self.msleep(RECONNECT_DELAY_MS)
                        try:
                            capture, selected_format = open_capture(self.config)
                            self.format_selected.emit(selected_format)
                            failures = 0
                            reconnects += 1
                            self.status.emit(f"Camera reconnected (attempt {reconnects})")
                        except Exception as exc:
                            self.error.emit(f"Reconnect failed: {exc}")
                            self.msleep(1000)
                        next_read = time.monotonic()
                    else:
                        self.msleep(40)
                        next_read = time.monotonic()
                    continue

                failures = 0
                if idle:
                    dropped += 1
                    continue
                try:
                    processed = self.background.apply(frame)
                    image = frame_to_qimage(
                        apply_effects(processed, self.config), self.config.mirror
                    )
                except Exception as exc:
                    self.error.emit(f"Could not process camera frame: {exc}")
                    break
                self.frame_ready.emit(image)
                emitted += 1

                now = time.monotonic()
                if now - stats_started >= STATS_INTERVAL:
                    self.stats.emit(emitted / (now - stats_started), dropped, reconnects)
                    stats_started = now
                    emitted = 0
        finally:
            capture.release()

    def stop(self) -> None:
        """Ask the thread to stop and wait for it to finish."""
        if not self.isRunning():
            return
        self.requestInterruption()
        if not self.wait(2000):
            self.terminate()
            self.wait(1000)
