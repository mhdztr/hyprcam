from __future__ import annotations

import numpy as np

from hyprcam.config import Config
from hyprcam.effects import apply_effects


def test_default_effects_are_a_noop() -> None:
    frame = np.full((4, 4, 3), 64, dtype=np.uint8)
    assert apply_effects(frame, Config()) is frame


def test_brightness_and_contrast_scale_pixels() -> None:
    frame = np.full((4, 4, 3), 64, dtype=np.uint8)
    brighter = apply_effects(frame, Config(brightness=32))
    assert (brighter == 96).all()
    contrasty = apply_effects(frame, Config(contrast=200))
    assert (contrasty == 128).all()


def test_negative_brightness_clamps_instead_of_appearing_positive() -> None:
    frame = np.zeros((4, 4, 3), dtype=np.uint8)
    result = apply_effects(frame, Config(brightness=-100))
    assert (result == 0).all()


def test_saturation_changes_color_intensity() -> None:
    frame = np.zeros((2, 2, 3), dtype=np.uint8)
    frame[:, :, 0] = 200  # BGR red channel
    frame[:, :, 1] = 50
    frame[:, :, 2] = 50
    result = apply_effects(frame, Config(saturation=200))
    # Boosting saturation pushes the weaker channels down while V stays 200.
    assert (result[:, :, 0] == 200).all()
    assert (result[:, :, 1] < frame[:, :, 1]).all()
    assert (result[:, :, 2] < frame[:, :, 2]).all()


def test_sharpness_changes_edges() -> None:
    frame = np.full((4, 4, 3), 100, dtype=np.uint8)
    frame[:, 2:, :] = 200
    result = apply_effects(frame, Config(sharpness=100))
    assert not np.array_equal(result, frame)


def test_four_channel_input_is_converted_for_effects() -> None:
    frame = np.full((2, 2, 4), 64, dtype=np.uint8)
    result = apply_effects(frame, Config(brightness=10))
    assert result.shape == (2, 2, 3)
    assert (result == 74).all()
