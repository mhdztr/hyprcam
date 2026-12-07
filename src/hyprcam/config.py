"""Configuration loading, validation and persistence.

Configuration precedence is: built-in defaults, then ``config.toml``, then
command-line overrides (see :func:`overrides_from_args`).
"""

from __future__ import annotations

import json
import os
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "device": "/dev/video0",
    "width": 640,
    "height": 480,
    "fps": 30,
    "pixel_format": "MJPG",
    "mirror": True,
    "float": False,
    "brightness": 0,
    "contrast": 100,
    "saturation": 100,
    "sharpness": 0,
    "background_mode": "off",
    "key_color": "#00FF00",
    "key_tolerance": 40,
    "background_color": "#000000",
    "background_image": "",
    "blur_strength": 12,
    "edge_softness": 4,
    "fill_frame": False,
    "pan_x": 0,
    "pan_y": 0,
}

_EFFECT_BOUNDS: dict[str, tuple[int, int]] = {
    "brightness": (-100, 100),
    "contrast": (0, 200),
    "saturation": (0, 200),
    "sharpness": (0, 200),
    "key_tolerance": (0, 100),
    "blur_strength": (0, 30),
    "edge_softness": (0, 20),
    "pan_x": (-100, 100),
    "pan_y": (-100, 100),
}


def config_dir() -> Path:
    """Return the directory holding hyprcam's configuration file."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) / "hyprcam" if xdg else Path.home() / ".config" / "hyprcam"


def default_config_path() -> Path:
    """Return the default path of the TOML configuration file."""
    return config_dir() / "config.toml"


def _as_positive_int(value: Any, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if 0 < number <= 100_000 else fallback


def _as_bounded_int(value: Any, fallback: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if low <= number <= high else fallback


def _as_choice(value: Any, allowed: tuple[str, ...], fallback: str) -> str:
    text = value.strip().lower() if isinstance(value, str) else ""
    return text if text in allowed else fallback


def _as_color(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    text = value.strip().upper()
    if len(text) not in (4, 7) or not text.startswith("#"):
        return fallback
    digits = text[1:]
    if len(digits) == 3:
        digits = "".join(character * 2 for character in digits)
    if all(character in "0123456789ABCDEF" for character in digits):
        return f"#{digits}"
    return fallback


def _as_text(value: Any, fallback: str) -> str:
    return value.strip() if isinstance(value, str) else fallback


def _as_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return fallback


def _as_fourcc(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    code = value.strip().upper()
    return code if len(code) == 4 and code.isascii() and code.isalnum() else fallback


def from_dict(values: Mapping[str, Any]) -> Config:
    """Build a :class:`Config`, normalising and validating every field."""
    merged = {**DEFAULTS, **{key: value for key, value in values.items() if key in DEFAULTS}}
    config = Config(
        device=str(merged["device"] or DEFAULTS["device"]),
        width=_as_positive_int(merged["width"], DEFAULTS["width"]),
        height=_as_positive_int(merged["height"], DEFAULTS["height"]),
        fps=_as_positive_int(merged["fps"], DEFAULTS["fps"]),
        pixel_format=_as_fourcc(merged["pixel_format"], DEFAULTS["pixel_format"]),
        mirror=_as_bool(merged["mirror"], DEFAULTS["mirror"]),
        floating=_as_bool(merged["float"], DEFAULTS["float"]),
        brightness=_as_bounded_int(
            merged["brightness"], DEFAULTS["brightness"], *_EFFECT_BOUNDS["brightness"]
        ),
        contrast=_as_bounded_int(
            merged["contrast"], DEFAULTS["contrast"], *_EFFECT_BOUNDS["contrast"]
        ),
        saturation=_as_bounded_int(
            merged["saturation"], DEFAULTS["saturation"], *_EFFECT_BOUNDS["saturation"]
        ),
        sharpness=_as_bounded_int(
            merged["sharpness"], DEFAULTS["sharpness"], *_EFFECT_BOUNDS["sharpness"]
        ),
        background_mode=_as_choice(
            merged["background_mode"],
            ("off", "chroma", "blur", "replace"),
            DEFAULTS["background_mode"],
        ),
        key_color=_as_color(merged["key_color"], DEFAULTS["key_color"]),
        key_tolerance=_as_bounded_int(
            merged["key_tolerance"], DEFAULTS["key_tolerance"], *_EFFECT_BOUNDS["key_tolerance"]
        ),
        background_color=_as_color(merged["background_color"], DEFAULTS["background_color"]),
        background_image=_as_text(merged["background_image"], DEFAULTS["background_image"]),
        blur_strength=_as_bounded_int(
            merged["blur_strength"], DEFAULTS["blur_strength"], *_EFFECT_BOUNDS["blur_strength"]
        ),
        edge_softness=_as_bounded_int(
            merged["edge_softness"], DEFAULTS["edge_softness"], *_EFFECT_BOUNDS["edge_softness"]
        ),
        fill_frame=_as_bool(merged["fill_frame"], DEFAULTS["fill_frame"]),
        pan_x=_as_bounded_int(merged["pan_x"], DEFAULTS["pan_x"], *_EFFECT_BOUNDS["pan_x"]),
        pan_y=_as_bounded_int(merged["pan_y"], DEFAULTS["pan_y"], *_EFFECT_BOUNDS["pan_y"]),
    )
    # Compat: 0.4.0 used blur+background_image for segmented replacement.
    if config.background_mode == "blur" and config.background_image:
        return replace(config, background_mode="replace")
    return config


@dataclass(frozen=True, slots=True)
class Config:
    """Validated application settings.

    ``floating`` maps to the ``float`` TOML key because ``float`` is a Python
    keyword.
    """

    device: str = DEFAULTS["device"]
    width: int = DEFAULTS["width"]
    height: int = DEFAULTS["height"]
    fps: int = DEFAULTS["fps"]
    pixel_format: str = DEFAULTS["pixel_format"]
    mirror: bool = DEFAULTS["mirror"]
    floating: bool = DEFAULTS["float"]
    brightness: int = DEFAULTS["brightness"]
    contrast: int = DEFAULTS["contrast"]
    saturation: int = DEFAULTS["saturation"]
    sharpness: int = DEFAULTS["sharpness"]
    background_mode: str = DEFAULTS["background_mode"]
    key_color: str = DEFAULTS["key_color"]
    key_tolerance: int = DEFAULTS["key_tolerance"]
    background_color: str = DEFAULTS["background_color"]
    background_image: str = DEFAULTS["background_image"]
    blur_strength: int = DEFAULTS["blur_strength"]
    edge_softness: int = DEFAULTS["edge_softness"]
    fill_frame: bool = DEFAULTS["fill_frame"]
    pan_x: int = DEFAULTS["pan_x"]
    pan_y: int = DEFAULTS["pan_y"]

    @property
    def as_dict(self) -> dict[str, Any]:
        """Return the settings using their TOML key names."""
        return {
            "device": self.device,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "pixel_format": self.pixel_format,
            "mirror": self.mirror,
            "float": self.floating,
            "brightness": self.brightness,
            "contrast": self.contrast,
            "saturation": self.saturation,
            "sharpness": self.sharpness,
            "background_mode": self.background_mode,
            "key_color": self.key_color,
            "key_tolerance": self.key_tolerance,
            "background_color": self.background_color,
            "background_image": self.background_image,
            "blur_strength": self.blur_strength,
            "edge_softness": self.edge_softness,
            "fill_frame": self.fill_frame,
            "pan_x": self.pan_x,
            "pan_y": self.pan_y,
        }

    def with_overrides(self, overrides: Mapping[str, Any]) -> Config:
        """Return a copy with non-``None`` overrides applied."""
        values = self.as_dict
        for key, value in overrides.items():
            if key in values and value is not None:
                values[key] = value
        return from_dict(values)


def load_config(path: Path | None = None) -> Config:
    """Load configuration from ``path`` or the default location."""
    target = path or default_config_path()
    try:
        with target.open("rb") as handle:
            raw = tomllib.load(handle)
    except FileNotFoundError:
        return Config()
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"hyprcam: ignoring invalid config {target}: {exc}", file=sys.stderr)
        return Config()
    return from_dict(raw)


def save_config(config: Config, path: Path | None = None) -> Path:
    """Write ``config`` as TOML and return the path that was written."""
    target = path or default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    values = config.as_dict
    lines = ["# hyprcam configuration", "# Managed by hyprcam --settings"]
    for key, default in DEFAULTS.items():
        value = values[key]
        if isinstance(default, bool):
            rendered = "true" if value else "false"
        elif isinstance(default, str):
            rendered = json.dumps(str(value))
        else:
            rendered = str(value)
        lines.append(f"{key} = {rendered}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def overrides_from_args(args: Any) -> dict[str, Any]:
    """Extract configuration overrides from parsed command-line arguments."""
    return {
        key: value for key, value in vars(args).items() if key in DEFAULTS and value is not None
    }
