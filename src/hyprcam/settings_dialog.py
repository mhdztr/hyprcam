"""Settings dialog with live preview of every setting."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from .config import Config, from_dict, save_config
from .devices import list_devices

PIXEL_FORMATS = ("MJPG", "YUYV", "YUY2", "NV12", "H264")


class SettingsDialog(QDialog):
    """Edit settings; changes are emitted before ``Apply`` is pressed.

    The parent window connects :attr:`config_changed` to its live-apply handler.
    ``Apply`` persists the current values to the TOML configuration file.
    """

    config_changed = Signal(object)
    saved = Signal(object)

    def __init__(self, config: Config, path: Path, parent: Any | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.setWindowTitle("hyprcam-settings")
        self.setMinimumWidth(420)

        self.device = QComboBox(self)
        self.device.setEditable(True)
        known = [info.path for info in list_devices()]
        if config.device not in known:
            known.insert(0, config.device)
        self.device.addItems(known)
        self.device.setCurrentText(config.device)

        self.width_spin = QSpinBox(self)
        self.width_spin.setRange(160, 4096)
        self.width_spin.setValue(config.width)
        self.height_spin = QSpinBox(self)
        self.height_spin.setRange(120, 4096)
        self.height_spin.setValue(config.height)
        self.fps_spin = QSpinBox(self)
        self.fps_spin.setRange(1, 240)
        self.fps_spin.setValue(config.fps)

        self.pixel_format = QComboBox(self)
        self.pixel_format.setEditable(True)
        self.pixel_format.addItems(list(PIXEL_FORMATS))
        self.pixel_format.setCurrentText(config.pixel_format)

        self.mirror = QCheckBox("Mirror image horizontally", self)
        self.mirror.setChecked(config.mirror)
        self.floating = QCheckBox("Float the camera window", self)
        self.floating.setChecked(config.floating)

        form = QFormLayout()
        form.addRow("Device", self.device)
        form.addRow("Width", self.width_spin)
        form.addRow("Height", self.height_spin)
        form.addRow("FPS", self.fps_spin)
        form.addRow("Pixel format", self.pixel_format)
        form.addRow("", self.mirror)
        form.addRow("", self.floating)
        form.addRow(QLabel("Image effects", self))
        self.brightness_slider = self._add_effect_row(
            form, "Brightness", -100, 100, config.brightness
        )
        self.contrast_slider = self._add_effect_row(form, "Contrast", 0, 200, config.contrast)
        self.saturation_slider = self._add_effect_row(form, "Saturation", 0, 200, config.saturation)
        self.sharpness_slider = self._add_effect_row(form, "Sharpness", 0, 200, config.sharpness)

        form.addRow(QLabel("Frame", self))
        self.fill_frame = QCheckBox("Fill window (no black bars)", self)
        self.fill_frame.setChecked(config.fill_frame)
        form.addRow("", self.fill_frame)
        self.pan_x_slider = self._add_effect_row(form, "Pan X", -100, 100, config.pan_x)
        self.pan_y_slider = self._add_effect_row(form, "Pan Y", -100, 100, config.pan_y)
        self.fill_frame.toggled.connect(self._sync_fill_controls)
        self._sync_fill_controls()

        form.addRow(QLabel("Background", self))
        self.background_mode = QComboBox(self)
        self.background_mode.addItems(("off", "chroma", "blur", "replace"))
        self.background_mode.setCurrentText(config.background_mode)
        form.addRow("Mode", self.background_mode)

        self.key_color = QLineEdit(config.key_color, self)
        form.addRow("Key color", self.key_color)
        self.key_tolerance_slider = self._add_effect_row(
            form, "Key tolerance", 0, 100, config.key_tolerance
        )

        self.background_color = QLineEdit(config.background_color, self)
        form.addRow("Replacement color", self.background_color)
        self.background_image = QLineEdit(config.background_image, self)
        image_layout = QHBoxLayout()
        image_layout.addWidget(self.background_image)
        browse = QPushButton("Browse…", self)
        browse.clicked.connect(self._browse_background)
        image_layout.addWidget(browse)
        form.addRow("Background image", image_layout)

        self.blur_strength_slider = self._add_effect_row(
            form, "Blur strength", 0, 30, config.blur_strength
        )
        self.edge_softness_slider = self._add_effect_row(
            form, "Edge softness", 0, 20, config.edge_softness
        )

        self.status = QLabel("Changes apply live. Press Apply to save them.", self)
        self.status.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.status)
        layout.addWidget(buttons)

        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(350)
        self.preview_timer.timeout.connect(self._emit_preview)

        for widget in (
            self.device,
            self.width_spin,
            self.height_spin,
            self.fps_spin,
            self.pixel_format,
            self.mirror,
            self.floating,
            self.fill_frame,
            self.pan_x_slider,
            self.pan_y_slider,
            self.brightness_slider,
            self.contrast_slider,
            self.saturation_slider,
            self.sharpness_slider,
            self.background_mode,
            self.key_color,
            self.key_tolerance_slider,
            self.background_color,
            self.background_image,
            self.blur_strength_slider,
            self.edge_softness_slider,
        ):
            self._connect_change_signal(widget)

    def _add_effect_row(
        self, form: QFormLayout, title: str, low: int, high: int, value: int
    ) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(low, high)
        slider.setValue(value)
        label = QLabel(f"{title} ({value})", self)
        slider.valueChanged.connect(lambda current: label.setText(f"{title} ({current})"))
        form.addRow(label, slider)
        return slider

    def _sync_fill_controls(self) -> None:
        enabled = self.fill_frame.isChecked()
        self.pan_x_slider.setEnabled(enabled)
        self.pan_y_slider.setEnabled(enabled)

    def _browse_background(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose background image",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self.background_image.setText(path)

    def _connect_change_signal(self, widget: Any) -> None:
        for signal_name in (
            "currentTextChanged",
            "valueChanged",
            "toggled",
            "editTextChanged",
            "textChanged",
        ):
            signal = getattr(widget, signal_name, None)
            if signal is not None:
                signal.connect(self._schedule_preview)

    def _schedule_preview(self, *_: Any) -> None:
        self.preview_timer.start()

    def _emit_preview(self) -> None:
        self.config_changed.emit(self.current_config())

    def current_config(self) -> Config:
        """Return the validated configuration currently shown in the dialog."""
        return from_dict(
            {
                "device": self.device.currentText().strip(),
                "width": self.width_spin.value(),
                "height": self.height_spin.value(),
                "fps": self.fps_spin.value(),
                "pixel_format": self.pixel_format.currentText().strip().upper(),
                "mirror": self.mirror.isChecked(),
                "float": self.floating.isChecked(),
                "brightness": self.brightness_slider.value(),
                "contrast": self.contrast_slider.value(),
                "saturation": self.saturation_slider.value(),
                "sharpness": self.sharpness_slider.value(),
                "background_mode": self.background_mode.currentText(),
                "key_color": self.key_color.text(),
                "key_tolerance": self.key_tolerance_slider.value(),
                "background_color": self.background_color.text(),
                "background_image": self.background_image.text(),
                "blur_strength": self.blur_strength_slider.value(),
                "edge_softness": self.edge_softness_slider.value(),
                "fill_frame": self.fill_frame.isChecked(),
                "pan_x": self.pan_x_slider.value(),
                "pan_y": self.pan_y_slider.value(),
            }
        )

    def save(self) -> Path:
        """Persist the current settings and notify listeners."""
        config = self.current_config()
        written = save_config(config, self.path)
        self.status.setText(f"Saved to {written}")
        self.saved.emit(written)
        return written

    def hideEvent(self, event: QHideEvent) -> None:
        self.preview_timer.stop()
        super().hideEvent(event)
