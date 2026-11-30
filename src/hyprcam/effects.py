"""Lightweight CPU image effects applied before display."""

from __future__ import annotations

from typing import Any

import cv2

from .config import Config


def apply_effects(frame: Any, config: Config) -> Any:
    """Return ``frame`` with the configured image adjustments applied.

    Calling this with default settings returns the original frame unchanged, so
    the common case adds no copies or pixel work.
    """
    neutral = (
        config.brightness == 0
        and config.contrast == 100
        and config.saturation == 100
        and config.sharpness == 0
    )
    if neutral:
        return frame

    result = frame
    if result.shape[2] == 4:
        # The HSV operations below need three channels. Qt already ignores the
        # alpha channel when displaying camera frames.
        result = cv2.cvtColor(result, cv2.COLOR_BGRA2BGR)

    if config.sharpness:
        strength = config.sharpness / 100.0
        blurred = cv2.GaussianBlur(result, (0, 0), 1.0)
        result = cv2.addWeighted(result, 1.0 + strength, blurred, -strength, 0)

    if config.contrast != 100:
        result = cv2.multiply(result, config.contrast / 100.0)
    if config.brightness != 0:
        # cv2.add saturates at zero; convertScaleAbs would turn dark values
        # into bright ones when a negative offset is used.
        result = cv2.add(result, config.brightness)

    if config.saturation != 100:
        hsv = cv2.cvtColor(result, cv2.COLOR_BGR2HSV)
        hsv[:, :, 1] = cv2.convertScaleAbs(hsv[:, :, 1], alpha=config.saturation / 100.0)
        result = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    return result
