from __future__ import annotations

import sys
from pathlib import Path

from live2d_studio.pet.tray import studio_command


def _installed_layout(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "Live2D Suite"
    pet_exe = root / "Pet" / "Live2D Pet.exe"
    pet_exe.parent.mkdir(parents=True)
    studio_exe = root / "Studio" / "Live2D Studio.exe"
    studio_exe.parent.mkdir()
    studio_exe.write_bytes(b"")
    return pet_exe, studio_exe


def test_frozen_finds_sibling_studio_folder(monkeypatch, tmp_path: Path) -> None:
    pet_exe, studio_exe = _installed_layout(tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(pet_exe))
    model = tmp_path / "demo.model3.json"

    assert studio_command(model) == (str(studio_exe), ["--model", str(model.resolve())])


def test_frozen_finds_exe_in_same_folder(monkeypatch, tmp_path: Path) -> None:
    pet_exe, studio_exe = _installed_layout(tmp_path)
    sibling = pet_exe.parent / "Live2D Studio.exe"
    sibling.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(pet_exe))
    model = tmp_path / "demo.model3.json"

    assert studio_command(model) == (str(sibling), ["--model", str(model.resolve())])


def test_frozen_without_studio_returns_none(monkeypatch, tmp_path: Path) -> None:
    pet_exe, studio_exe = _installed_layout(tmp_path)
    studio_exe.unlink()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(pet_exe))

    assert studio_command(tmp_path / "demo.model3.json") is None
