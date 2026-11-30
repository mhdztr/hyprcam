"""Person segmentation backed by MediaPipe's selfie segmenter."""

from __future__ import annotations

from importlib import resources
from typing import Any

import cv2
import numpy as np

_MODEL = resources.files("hyprcam").joinpath("models/selfie_segmenter.tflite")


class PersonSegmenter:
    """Return a soft person mask for a BGR frame, or ``None`` if unavailable."""

    def __init__(self) -> None:
        self._segmenter: Any | None = None
        self._mediapipe: Any | None = None
        self._failed = False

    def _ensure_segmenter(self) -> bool:
        if self._failed:
            return False
        if self._segmenter is not None:
            return True
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions
            from mediapipe.tasks.python.vision import (
                ImageSegmenter,
                ImageSegmenterOptions,
                RunningMode,
            )

            options = ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_buffer=_MODEL.read_bytes()),
                running_mode=RunningMode.IMAGE,
                output_category_mask=True,
            )
            self._mediapipe = mp
            self._segmenter = ImageSegmenter.create_from_options(options)
            return True
        except Exception:
            self._failed = True
            return False

    def mask(self, frame: Any) -> np.ndarray | None:
        """Return ``1`` for the person and ``0`` for the background."""
        if not self._ensure_segmenter():
            return None
        assert self._mediapipe is not None and self._segmenter is not None
        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = self._mediapipe.Image(image_format=self._mediapipe.ImageFormat.SRGB, data=rgb)
            result = self._segmenter.segment(image)
            category = result.category_mask.numpy_view().squeeze(-1)
            # The selfie model uses 0 for the person and 255 for background.
            foreground = category == 0 if category.max() > 1 else category == 1
            mask: np.ndarray = np.asarray(foreground, dtype=np.float32)
            return mask
        except Exception:
            self._failed = True
            return None

    def close(self) -> None:
        """Release the underlying MediaPipe segmenter, if it was created."""
        if self._segmenter is not None:
            self._segmenter.close()
            self._segmenter = None
