from __future__ import annotations

import sys

from live2d_studio.wallpaper import autostart


def test_command_uses_exe_when_frozen(monkeypatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\Live2D Wallpaper.exe")
    assert autostart.command() == '"C:\\Apps\\Live2D Wallpaper.exe" --autostart'


def test_command_uses_module_in_dev(monkeypatch, tmp_path) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    expected = f'"{tmp_path / "python.exe"}" -m live2d_studio.wallpaper --autostart'
    assert autostart.command() == expected
