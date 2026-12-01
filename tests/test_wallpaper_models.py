from __future__ import annotations

from pathlib import Path

import pytest

from live2d_studio.wallpaper import models


def _make_model(folder: Path, stem: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    name = stem or folder.name
    model = folder / f"{name}.model3.json"
    model.write_text("{}", encoding="utf-8")
    return model


def test_list_models_prefers_matching_file(tmp_path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    _make_model(root / "alpha", "zzz")
    exact = _make_model(root / "alpha", "alpha")

    entries = models.list_models(root)

    assert len(entries) == 1
    assert entries[0].name == "alpha"
    assert entries[0].model_path == exact


def test_import_copies_and_renames(tmp_path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    source = tmp_path / "src" / "alpha"
    _make_model(source)

    first = models.import_model(source, root)
    second = models.import_model(source, root)

    assert first.folder == root / "alpha"
    assert (first.folder / "alpha.model3.json").is_file()
    assert second.name == "alpha (2)"
    assert second.folder.is_dir()


def test_import_rejects_folder_without_model(tmp_path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    source = tmp_path / "empty"
    source.mkdir()

    with pytest.raises(ValueError):
        models.import_model(source, root)


def test_delete_model_removes_folder(tmp_path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    source = tmp_path / "src" / "alpha"
    _make_model(source)
    entry = models.import_model(source, root)

    models.delete_model(entry)

    assert not entry.folder.exists()


def test_appearance_roundtrip_and_tolerance(tmp_path) -> None:
    model = _make_model(tmp_path / "alpha")
    assert models.load_appearance(model) == {"expression": "", "wardrobe": {}}

    models.save_appearance(model, expression="smile", wardrobe={"hair": "long"})
    assert models.load_appearance(model) == {
        "expression": "smile",
        "wardrobe": {"hair": "long"},
    }

    path = models.appearance_path(model)
    assert path.name == ".live2d-wallpaper.json"
    path.write_text("not json", encoding="utf-8")
    assert models.load_appearance(model) == {"expression": "", "wardrobe": {}}

    models.save_appearance(model, wardrobe={"hair": "short"})
    assert models.load_appearance(model) == {
        "expression": "",
        "wardrobe": {"hair": "short"},
    }
