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
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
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
        self._row_labels: dict[QWidget, QLabel] = {}
        self.setWindowTitle("hyprcam-settings")
        self.setMinimumWidth(480)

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

        camera_form = QFormLayout()
        camera_form.addRow("Device", self.device)
        camera_form.addRow("Width", self.width_spin)
        camera_form.addRow("Height", self.height_spin)
        camera_form.addRow("FPS", self.fps_spin)
        camera_form.addRow("Pixel format", self.pixel_format)
        camera_form.addRow("", self.mirror)
        camera_form.addRow("", self.floating)
        camera_group = QGroupBox("Camera", self)
        camera_group.setLayout(camera_form)

        self.fill_frame = QCheckBox("Fill window (no black bars)", self)
        self.fill_frame.setChecked(config.fill_frame)
        self.fill_frame.setToolTip(
            "Zoom and crop the camera to fill the window instead of letterboxing."
        )

        frame_form = QFormLayout()
        frame_form.addRow("", self.fill_frame)
        self.pan_x_slider = self._add_effect_row(
            frame_form, "Horizontal pan", -100, 100, config.pan_x
        )
        self.pan_y_slider = self._add_effect_row(
            frame_form, "Vertical pan", -100, 100, config.pan_y
        )
        frame_group = QGroupBox("Frame", self)
        frame_group.setLayout(frame_form)

        effects_form = QFormLayout()
        self.brightness_slider = self._add_effect_row(
            effects_form, "Brightness", -100, 100, config.brightness
        )
        self.contrast_slider = self._add_effect_row(
            effects_form, "Contrast", 0, 200, config.contrast
        )
        self.saturation_slider = self._add_effect_row(
            effects_form, "Saturation", 0, 200, config.saturation
        )
        self.sharpness_slider = self._add_effect_row(
            effects_form, "Sharpness", 0, 200, config.sharpness
        )
        effects_group = QGroupBox("Image effects", self)
        effects_group.setLayout(effects_form)

        self.background_mode = QComboBox(self)
        self.background_mode.addItems(("off", "chroma", "blur", "replace"))
        self.background_mode.setCurrentText(config.background_mode)
        self.background_mode.setToolTip(
            "off: no effect\n"
            "chroma: remove a flat color (green screen)\n"
            "blur: blur the background behind you\n"
            "replace: put an image or color behind you"
        )

        self.key_color = QLineEdit(config.key_color, self)
        self.key_color.setPlaceholderText("#00FF00")
        self.key_tolerance_slider = self._add_effect_row(
            None, "Color match tolerance", 0, 100, config.key_tolerance
        )

        self.background_color = QLineEdit(config.background_color, self)
        self.background_color.setPlaceholderText("#000000")
        self.background_image = QLineEdit(config.background_image, self)
        self.background_image.setPlaceholderText("Optional image path")
        browse = QPushButton("Browse…", self)
        browse.clicked.connect(self._browse_background)
        image_row = QWidget(self)
        image_layout = QHBoxLayout(image_row)
        image_layout.setContentsMargins(0, 0, 0, 0)
        image_layout.addWidget(self.background_image)
        image_layout.addWidget(browse)
        self.background_image_row = image_row
        self.background_browse_button = browse

        self.blur_strength_slider = self._add_effect_row(
            None, "Blur strength", 0, 30, config.blur_strength
        )
        self.edge_softness_slider = self._add_effect_row(
            None, "Edge softness", 0, 20, config.edge_softness
        )

        background_form = QFormLayout()
        background_form.addRow("Background", self.background_mode)
        background_form.addRow("Key color", self.key_color)
        background_form.addRow(
            self._row_labels[self.key_tolerance_slider], self.key_tolerance_slider
        )
        background_form.addRow("Replacement color", self.background_color)
        background_form.addRow("Background image", image_row)
        background_form.addRow(
            self._row_labels[self.blur_strength_slider], self.blur_strength_slider
        )
        background_form.addRow(
            self._row_labels[self.edge_softness_slider], self.edge_softness_slider
        )
        self.background_form = background_form
        background_group = QGroupBox("Background", self)
        background_group.setLayout(background_form)

        self.status = QLabel("Changes apply live. Press Apply to save them.", self)
        self.status.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(camera_group)
        layout.addWidget(frame_group)
        layout.addWidget(effects_group)
        layout.addWidget(background_group)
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

        self.fill_frame.toggled.connect(self._sync_fill_controls)
        self.background_mode.currentTextChanged.connect(self._sync_background_controls)
        self._sync_fill_controls()
        self._sync_background_controls()

    def _add_effect_row(
        self, form: QFormLayout | None, title: str, low: int, high: int, value: int
    ) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(low, high)
        slider.setValue(value)
        label = QLabel(f"{title} ({value})", self)
        slider.valueChanged.connect(
            lambda current, text=title, lbl=label: lbl.setText(f"{text} ({current})")
        )
        self._row_labels[slider] = label
        if form is not None:
            form.addRow(label, slider)
        return slider

    def _set_row_enabled(self, form: QFormLayout, field: QWidget, enabled: bool) -> None:
        field.setEnabled(enabled)
        label = self._row_labels.get(field)
        if label is None:
            row_label = form.labelForField(field)
            label = row_label if isinstance(row_label, QLabel) else None
        if label is not None:
            label.setEnabled(enabled)

    def _sync_fill_controls(self) -> None:
        enabled = self.fill_frame.isChecked()
        # Labels are stored in _row_labels.
        for slider in (self.pan_x_slider, self.pan_y_slider):
            slider.setEnabled(enabled)
            self._row_labels[slider].setEnabled(enabled)

    def _sync_background_controls(self) -> None:
        mode = self.background_mode.currentText()
        chroma = mode == "chroma"
        blur = mode == "blur"
        replace = mode == "replace"
        uses_replacement = chroma or replace
        uses_edges = chroma or blur or replace

        self._set_row_enabled(self.background_form, self.key_color, chroma)
        self._set_row_enabled(self.background_form, self.key_tolerance_slider, chroma)
        self._set_row_enabled(self.background_form, self.background_color, uses_replacement)
        self._set_row_enabled(self.background_form, self.background_image_row, uses_replacement)
        self.background_browse_button.setEnabled(uses_replacement)
        self._set_row_enabled(self.background_form, self.blur_strength_slider, blur)
        self._set_row_enabled(self.background_form, self.edge_softness_slider, uses_edges)

        hints = {
            "off": "No background effect.",
            "chroma": "Removes a flat color (green screen) and replaces it.",
            "blur": "Blurs the background behind you. No image is added.",
            "replace": "Puts an image or solid color behind you using person segmentation.",
        }
        self.status.setText(hints.get(mode, "Changes apply live. Press Apply to save them."))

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
