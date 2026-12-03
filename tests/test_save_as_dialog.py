from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

from live2d_studio.studio.domain.save_as import SaveAsSource
from live2d_studio.studio.ui.save_as_dialog import (
    SaveAsDialog,
    SaveAsProgressDialog,
    suggest_target,
)


@pytest.fixture(scope="module", autouse=True)
def app():
    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    yield application


def _dialog(
    tmp_path: Path, has_manifest: bool = True, has_hit_areas: bool = True
) -> SaveAsDialog:
    source = SaveAsSource(
        model3_path=tmp_path / "model" / "demo.model3.json",
        moc3_bytes=b"moc3",
        texture_bytes=1024,
        texture_count=1,
        file_count=3,
        has_manifest=has_manifest,
        has_hit_areas=has_hit_areas,
    )
    return SaveAsDialog(source, tmp_path)


def test_suggest_target(tmp_path: Path) -> None:
    model3 = tmp_path / "model" / "demo.model3.json"
    assert suggest_target(model3, "folder", tmp_path) == tmp_path / "demo"
    assert suggest_target(model3, "zip", tmp_path) == tmp_path / "demo.zip"


def test_defaults(tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)

    assert dialog.type_combo.currentData() == "folder"
    assert dialog.texture_combo.currentData() == "webp_lossless"
    assert dialog.clean_switch.isChecked() is False
    assert dialog.motion_switch.isChecked() is False
    assert dialog.audio_switch.isChecked() is True
    assert dialog.minify_switch.isChecked() is True
    assert dialog.target_edit.text() == ""
    assert dialog.primary_button.isEnabled() is False


def test_texture_change_updates_damage_label(tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    dialog.texture_combo.setCurrentIndex(
        dialog.texture_combo.findData("webp_q90_1024")
    )

    assert "变软" in dialog.damage_label.text()
    assert "4%" in dialog.damage_label.text()


def test_output_type_switches_suffix(tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    dialog._set_target(tmp_path / "out")
    dialog.type_combo.setCurrentIndex(dialog.type_combo.findData("zip"))
    assert dialog.target_edit.text().endswith(".zip")

    dialog.type_combo.setCurrentIndex(dialog.type_combo.findData("folder"))
    assert not dialog.target_edit.text().endswith(".zip")


def test_motion_switch_disabled_without_manifest_and_hit_areas(
    tmp_path: Path,
) -> None:
    dialog = _dialog(tmp_path, has_manifest=False, has_hit_areas=False)

    assert dialog.motion_switch.isEnabled() is False
    assert dialog.motion_switch.isChecked() is False


def test_accept_builds_options(tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    dialog._set_target(tmp_path / "out")
    dialog.texture_combo.setCurrentIndex(dialog.texture_combo.findData("webp_q90"))
    dialog.clean_switch.setChecked(True)
    dialog.motion_switch.setChecked(True)

    dialog._accept()

    options = dialog.options()
    assert options is not None
    assert options.target == tmp_path / "out"
    assert options.output_type == "folder"
    assert options.texture.key == "webp_q90"
    assert options.clean_unused is True
    assert options.keep_only_used_motions is True


def test_rejects_output_inside_source(tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    warnings: list[str] = []
    dialog._warn = warnings.append
    dialog._set_target(tmp_path / "model" / "inside")

    dialog._accept()

    assert dialog.options() is None
    assert warnings


def test_choose_target_required(tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    dialog._choose_target = lambda: False

    dialog._accept()

    assert dialog.options() is None


def test_progress_dialog_updates_and_cancel(tmp_path: Path) -> None:
    parent = QWidget()
    parent.resize(800, 600)
    dialog = SaveAsProgressDialog(parent)
    dialog.set_progress(42, "转换贴图 1/2")

    assert dialog.progress_bar.value() == 42
    assert dialog.percent_label.text() == "42%"
    assert dialog.status_label.text() == "转换贴图 1/2"

    requests: list[None] = []
    dialog.cancel_requested.connect(lambda: requests.append(None))
    dialog.reject()

    assert len(requests) == 1
    assert dialog.cancelButton.isEnabled() is False
    assert dialog.status_label.text() == "正在取消…"

    dialog.reject()
    assert len(requests) == 1

    dialog.mark_finished()
    assert not dialog.isVisible()


def test_preset_keys_unique() -> None:
    from live2d_studio.studio.domain.save_as import TEXTURE_PRESETS

    keys = [preset.key for preset in TEXTURE_PRESETS]
    assert len(keys) == len(set(keys))
