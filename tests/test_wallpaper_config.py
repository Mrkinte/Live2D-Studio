from __future__ import annotations

from live2d_studio.wallpaper.config import (
    WALLPAPER_DEFAULTS,
    WallpaperConfig,
    monitor_entry,
    resolved_monitor_config,
    update_monitor,
)


def test_default_theme_is_dark() -> None:
    assert WALLPAPER_DEFAULTS["appearance"]["theme"] == "dark"


def test_theme_roundtrip(tmp_path) -> None:
    path = tmp_path / "config.json"
    config = WallpaperConfig(path)
    config.set("appearance.theme", "auto")
    config.save()

    assert WallpaperConfig(path).get("appearance.theme") == "auto"


def test_primary_defaults(tmp_path) -> None:
    config = WallpaperConfig(tmp_path / "config.json")

    entry = monitor_entry(config, "DISPLAY1", primary=True)

    assert entry["enabled"] is True
    assert entry["inherit"] is False
    assert entry["model"] == ""
    assert entry["loop"] is True
    assert entry["fit"] == "cover"
    assert entry["scale"] == 1.0


def test_secondary_defaults_disabled_and_inherited(tmp_path) -> None:
    config = WallpaperConfig(tmp_path / "config.json")

    entry = monitor_entry(config, "DISPLAY2", primary=False)

    assert entry["enabled"] is False
    assert entry["inherit"] is True


def test_secondary_inherits_primary_values(tmp_path) -> None:
    config = WallpaperConfig(tmp_path / "config.json")
    update_monitor(
        config,
        "DISPLAY1",
        model="main.model3.json",
        animation={"group": "idle", "index": 1},
        loop=False,
        fit="contain",
        scale=1.25,
        offset_x=0.1,
        offset_y=-0.2,
    )

    resolved = resolved_monitor_config(config, "DISPLAY2", "DISPLAY1")

    assert resolved["model"] == "main.model3.json"
    assert resolved["animation"] == {"group": "idle", "index": 1}
    assert resolved["loop"] is False
    assert resolved["fit"] == "contain"
    assert resolved["scale"] == 1.25
    assert resolved["offset_x"] == 0.1
    assert resolved["offset_y"] == -0.2
    assert resolved["enabled"] is False


def test_secondary_without_inherit_uses_own_values(tmp_path) -> None:
    config = WallpaperConfig(tmp_path / "config.json")
    update_monitor(config, "DISPLAY1", model="main.model3.json", scale=1.25)
    update_monitor(
        config,
        "DISPLAY2",
        inherit=False,
        enabled=True,
        model="second.model3.json",
        fit="original",
        scale=0.8,
    )

    resolved = resolved_monitor_config(config, "DISPLAY2", "DISPLAY1")

    assert resolved["enabled"] is True
    assert resolved["model"] == "second.model3.json"
    assert resolved["fit"] == "original"
    assert resolved["scale"] == 0.8
    assert resolved["loop"] is True


def test_primary_ignores_inherit_flag(tmp_path) -> None:
    config = WallpaperConfig(tmp_path / "config.json")
    update_monitor(config, "DISPLAY1", inherit=True, model="main.model3.json")

    entry = monitor_entry(config, "DISPLAY1", primary=True)
    resolved = resolved_monitor_config(config, "DISPLAY1", "DISPLAY1")

    assert entry["inherit"] is False
    assert resolved["model"] == "main.model3.json"


def test_legacy_fields_are_ignored(tmp_path) -> None:
    config = WallpaperConfig(tmp_path / "config.json")
    config.set("model", "legacy.model3.json")
    config.set("scale", 2.0)
    config.set(
        "monitors",
        {"DISPLAY2": {"inherit_model": False, "model": "second.model3.json"}},
    )

    primary = resolved_monitor_config(config, "DISPLAY1", "DISPLAY1")
    secondary = monitor_entry(config, "DISPLAY2", primary=False)
    resolved = resolved_monitor_config(config, "DISPLAY2", "DISPLAY1")

    assert primary["model"] == ""
    assert primary["scale"] == 1.0
    assert secondary["inherit"] is True
    assert resolved["model"] == ""
