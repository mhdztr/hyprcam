from __future__ import annotations

import tomllib
from argparse import Namespace

from hyprcam.config import (
    Config,
    default_config_path,
    from_dict,
    load_config,
    overrides_from_args,
    save_config,
)


def test_defaults() -> None:
    config = Config()
    assert config.device == "/dev/video0"
    assert (config.width, config.height, config.fps) == (640, 480, 30)
    assert config.pixel_format == "MJPG"
    assert config.mirror is True
    assert config.floating is False
    assert (config.brightness, config.contrast, config.saturation, config.sharpness) == (
        0,
        100,
        100,
        0,
    )
    assert config.as_dict["float"] is False


def test_load_missing_uses_defaults(tmp_path) -> None:
    assert load_config(tmp_path / "missing.toml") == Config()


def test_save_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "nested" / "config.toml"
    config = Config(
        device="/dev/video2",
        width=1280,
        height=720,
        fps=60,
        pixel_format="YUYV",
        mirror=False,
        floating=True,
    )
    written = save_config(config, path)
    assert written == path
    parsed = tomllib.loads(path.read_text(encoding="utf-8"))
    assert parsed == config.as_dict
    assert load_config(path) == config


def test_invalid_values_are_normalised() -> None:
    config = from_dict(
        {
            "width": -4,
            "height": "abc",
            "fps": 0,
            "pixel_format": "mjpg",
            "float": "yes",
            "mirror": "off",
            "brightness": 500,
            "contrast": -10,
            "saturation": "abc",
            "sharpness": 201,
        }
    )
    assert config.width == 640
    assert config.height == 480
    assert config.fps == 30
    assert config.pixel_format == "MJPG"
    assert config.floating is True
    assert config.mirror is False
    assert (config.brightness, config.contrast, config.saturation, config.sharpness) == (
        0,
        100,
        100,
        0,
    )


def test_effect_overrides_are_validated() -> None:
    args = Namespace(brightness=25, contrast=999, saturation=80, sharpness=-5)
    overrides = overrides_from_args(args)
    config = Config().with_overrides(overrides)
    assert config.brightness == 25
    assert config.contrast == 100
    assert config.saturation == 80
    assert config.sharpness == 0


def test_background_settings_are_normalised() -> None:
    config = from_dict(
        {
            "background_mode": "CHROMA",
            "key_color": "#0f0",
            "key_tolerance": 500,
            "background_color": "nope",
            "background_image": 42,
            "blur_strength": 99,
            "edge_softness": -1,
        }
    )
    assert config.background_mode == "chroma"
    assert config.key_color == "#00FF00"
    assert config.key_tolerance == 40
    assert config.background_color == "#000000"
    assert config.background_image == ""
    assert config.blur_strength == 12
    assert config.edge_softness == 4


def test_invalid_toml_falls_back_to_defaults(tmp_path, capsys) -> None:
    path = tmp_path / "bad.toml"
    path.write_text("device = [broken", encoding="utf-8")
    assert load_config(path) == Config()
    assert "ignoring invalid config" in capsys.readouterr().err


def test_overrides_from_args() -> None:
    args = Namespace(device="/dev/video9", width=320, mirror=False, float=True, list_devices=False)
    assert overrides_from_args(args) == {
        "device": "/dev/video9",
        "width": 320,
        "mirror": False,
        "float": True,
    }
    assert Config().with_overrides(overrides_from_args(args)) == Config(
        device="/dev/video9", width=320, mirror=False, floating=True
    )


def test_default_config_path_respects_xdg(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_config_path() == tmp_path / "hyprcam" / "config.toml"


def test_fill_frame_settings_are_normalised() -> None:
    config = from_dict({"fill_frame": "yes", "pan_x": 999, "pan_y": "-50"})
    assert config.fill_frame is True
    assert config.pan_x == 0
    assert config.pan_y == -50

    config = from_dict({"fill_frame": "nope", "pan_x": "left", "pan_y": 20})
    assert config.fill_frame is False
    assert config.pan_x == 0
    assert config.pan_y == 20


def test_legacy_blur_with_image_maps_to_replace() -> None:
    config = from_dict({"background_mode": "blur", "background_image": "/tmp/bg.png"})
    assert config.background_mode == "replace"
    assert config.background_image == "/tmp/bg.png"
