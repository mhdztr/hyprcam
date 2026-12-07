"""Background replacement and segmentation blur for camera frames."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .config import Config
from .segmentation import PersonSegmenter

DEFAULT_COLOR = (0, 0, 0)  # BGR
SEGMENT_EVERY = 3


def parse_color(value: str, fallback: tuple[int, int, int] = DEFAULT_COLOR) -> tuple[int, int, int]:
    """Parse ``#RRGGBB`` or ``#RGB`` into OpenCV's BGR byte order."""
    text = value.strip()
    if not text.startswith("#"):
        return fallback
    digits = text[1:]
    if len(digits) == 3:
        digits = "".join(character * 2 for character in digits)
    if len(digits) != 6:
        return fallback
    try:
        red = int(digits[0:2], 16)
        green = int(digits[2:4], 16)
        blue = int(digits[4:6], 16)
    except ValueError:
        return fallback
    return blue, green, red


class BackgroundProcessor:
    """Stateful background effects; reuses masks and loaded background images."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._segmenter = PersonSegmenter()
        self._mask: Any = None
        self._grabcut_mask: Any = None
        self._background_model = np.zeros((1, 65), dtype=np.float64)
        self._foreground_model = np.zeros((1, 65), dtype=np.float64)
        self._image: Any = None
        self._image_key = ""
        self._frame_index = 0

    def update_config(self, config: Config) -> None:
        """Swap settings, clearing caches when the background mode changes."""
        if (
            config.background_mode != self.config.background_mode
            or config.background_image != self.config.background_image
        ):
            self.reset()
        self.config = config

    def reset(self) -> None:
        """Drop cached segmentation and image data."""
        self._mask = None
        self._grabcut_mask = None
        self._image = None
        self._image_key = ""
        self._frame_index = 0
        self._background_model[:] = 0
        self._foreground_model[:] = 0

    def apply(self, frame: Any) -> Any:
        """Apply the configured background mode to a BGR/BGRA frame."""
        mode = self.config.background_mode
        if mode == "off":
            return frame
        bgr = frame if frame.shape[2] == 3 else cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        if mode == "chroma":
            return self._chroma(bgr)
        if mode == "blur":
            return self._blur(bgr)
        if mode == "replace":
            return self._replace(bgr)
        return bgr

    def _composite(self, foreground: Any, alpha: Any, background: Any) -> Any:
        result = foreground.astype(np.float32) * alpha + background.astype(np.float32) * (
            1.0 - alpha
        )
        return np.clip(result, 0, 255).astype(np.uint8)

    def _feather(self, mask: Any) -> Any:
        softness = self.config.edge_softness
        if not softness:
            return mask
        size = softness * 2 + 1
        return cv2.GaussianBlur(mask, (size, size), 0)

    def _background_source(self, shape: tuple[int, ...]) -> Any:
        height, width = shape[:2]
        path = self.config.background_image.strip()
        if path:
            image = self._load_image(path)
            if image is not None:
                return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
        source = np.zeros((height, width, 3), dtype=np.uint8)
        source[:] = parse_color(self.config.background_color, DEFAULT_COLOR)
        return source

    def _load_image(self, path: str) -> Any:
        resolved = str(Path(path).expanduser())
        if resolved != self._image_key or self._image is None:
            self._image = cv2.imread(resolved, cv2.IMREAD_COLOR)
            self._image_key = resolved
        return self._image

    def _chroma(self, bgr: Any) -> Any:
        target = np.array(parse_color(self.config.key_color, (0, 255, 0)), dtype=np.int32)
        difference = bgr.astype(np.int32) - target
        distance_squared = (difference * difference).sum(axis=2)
        tolerance = self.config.key_tolerance * 255 // 100
        foreground = (distance_squared > tolerance * tolerance).astype(np.float32)
        alpha = self._feather(foreground)[:, :, None]
        return self._composite(bgr, alpha, self._background_source(bgr.shape))

    def _person_mask(self, bgr: Any) -> Any:
        mask = self._segmenter.mask(bgr)
        if mask is not None:
            self._mask = mask
            return mask
        return self._grabcut_person_mask(bgr)

    def _grabcut_person_mask(self, bgr: Any) -> Any:
        height, width = bgr.shape[:2]
        small_width = max(80, width // 4)
        small_height = max(60, height // 4)
        small = cv2.resize(bgr, (small_width, small_height), interpolation=cv2.INTER_AREA)

        if self._grabcut_mask is None or self._grabcut_mask.shape != (small_height, small_width):
            mask = np.full((small_height, small_width), cv2.GC_PR_BGD, dtype=np.uint8)
            rect = (
                int(small_width * 0.15),
                int(small_height * 0.1),
                int(small_width * 0.7),
                int(small_height * 0.85),
            )
            mode = cv2.GC_INIT_WITH_RECT
        else:
            mask = self._grabcut_mask
            rect = None
            mode = cv2.GC_INIT_WITH_MASK

        try:
            cv2.grabCut(
                small,
                mask,
                rect,
                self._background_model,
                self._foreground_model,
                1,
                mode,
            )
        except cv2.error:
            self._grabcut_mask = None
            return np.zeros((height, width), dtype=np.float32)
        self._grabcut_mask = mask
        foreground = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1.0, 0.0).astype(
            np.float32
        )
        return cv2.resize(foreground, (width, height), interpolation=cv2.INTER_LINEAR)

    def _blur(self, bgr: Any) -> Any:
        strength = self.config.blur_strength
        if not strength:
            return bgr

        self._frame_index += 1
        if self._mask is None or self._frame_index % SEGMENT_EVERY == 1:
            foreground = self._person_mask(bgr)
        else:
            foreground = self._mask
        alpha = self._feather(foreground)[:, :, None]
        background = cv2.GaussianBlur(bgr, (0, 0), max(1.0, strength / 2.0))
        return self._composite(bgr, alpha, background)

    def _replace(self, bgr: Any) -> Any:
        self._frame_index += 1
        if self._mask is None or self._frame_index % SEGMENT_EVERY == 1:
            foreground = self._person_mask(bgr)
        else:
            foreground = self._mask
        alpha = self._feather(foreground)[:, :, None]
        background = self._background_source(bgr.shape)
        return self._composite(bgr, alpha, background)
