from __future__ import annotations

from hyprcam.__main__ import CameraWindow


def test_crop_offset_center_and_bounds() -> None:
    assert CameraWindow._crop_offset(200, 100, 0) == 50
    assert CameraWindow._crop_offset(200, 100, -100) == 0
    assert CameraWindow._crop_offset(200, 100, 100) == 100
    assert CameraWindow._crop_offset(100, 100, 40) == 0
