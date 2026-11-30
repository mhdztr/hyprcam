from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from hyprcam.background import BackgroundProcessor, parse_color
from hyprcam.config import Config

PORTRAIT = Path(__file__).parent / "fixtures" / "portrait.jpg"


def test_parse_color_returns_bgr_bytes() -> None:
    assert parse_color("#112233") == (0x33, 0x22, 0x11)
    assert parse_color("#0f0") == (0, 255, 0)
    assert parse_color("nope", (1, 2, 3)) == (1, 2, 3)


def test_off_mode_is_a_noop() -> None:
    frame = np.zeros((4, 4, 3), dtype=np.uint8)
    assert BackgroundProcessor(Config()).apply(frame) is frame


def test_chroma_key_replaces_background_with_solid_color() -> None:
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    frame[:, :, 1] = 255  # green background in BGR
    frame[2:6, 2:6] = (0, 0, 255)  # red subject
    config = Config(
        background_mode="chroma",
        key_color="#00FF00",
        key_tolerance=10,
        background_color="#0000FF",
        edge_softness=0,
    )
    result = BackgroundProcessor(config).apply(frame)
    assert (result[0, 0] == (255, 0, 0)).all()  # blue replacement
    assert (result[3, 3] == (0, 0, 255)).all()  # subject untouched


def test_chroma_key_can_use_an_image(tmp_path) -> None:
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    frame[:, :, 1] = 255
    path = tmp_path / "background.png"
    cv2.imwrite(str(path), np.full((4, 4, 3), (10, 20, 30), dtype=np.uint8))
    config = Config(
        background_mode="chroma",
        key_color="#00FF00",
        key_tolerance=10,
        background_image=str(path),
        edge_softness=0,
    )
    result = BackgroundProcessor(config).apply(frame)
    assert (result[0, 0] == (10, 20, 30)).all()


def test_blur_mode_keeps_frame_shape_and_type() -> None:
    frame = np.full((60, 80, 3), 100, dtype=np.uint8)
    frame[:, 40:, :] = 200
    config = Config(background_mode="blur", blur_strength=20, edge_softness=2)
    result = BackgroundProcessor(config).apply(frame)
    assert result.shape == frame.shape
    assert result.dtype == frame.dtype


def test_person_mask_falls_back_without_crashing_on_uniform_frame(monkeypatch) -> None:
    frame = np.zeros((60, 80, 3), dtype=np.uint8)
    monkeypatch.setattr("hyprcam.segmentation.PersonSegmenter.mask", lambda self, bgr: None)
    processor = BackgroundProcessor(Config(background_mode="blur"))
    mask = processor._person_mask(frame)
    assert mask.shape == frame.shape[:2]
    assert (mask == 0).all()


def test_person_mask_covers_face_and_body_but_not_corners() -> None:
    frame = cv2.imread(str(PORTRAIT))
    assert frame is not None
    processor = BackgroundProcessor(Config(background_mode="blur"))
    mask = processor._person_mask(frame)
    height, width = mask.shape
    assert mask[height // 3, width // 2] > 0.9  # face
    assert mask[height // 2, width // 2] > 0.9  # torso
    assert mask[10, 10] < 0.1  # background corner


def test_blur_mode_replaces_segmented_background_with_image(tmp_path) -> None:
    frame = cv2.imread(str(PORTRAIT))
    assert frame is not None
    image_path = tmp_path / "background.png"
    cv2.imwrite(str(image_path), np.full((8, 8, 3), (20, 40, 60), dtype=np.uint8))
    config = Config(
        background_mode="blur",
        background_image=str(image_path),
        edge_softness=0,
    )
    result = BackgroundProcessor(config).apply(frame)
    height, width = frame.shape[:2]
    assert (result[10, 10] == (20, 40, 60)).all()  # image replaces background
    original = frame[height // 2, width // 2].astype(int)
    assert np.abs(result[height // 2, width // 2].astype(int) - original).max() <= 2
