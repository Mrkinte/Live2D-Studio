from __future__ import annotations

import zipfile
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


def _make_zip(path: Path, files: dict[str, str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def test_import_zip_extracts_wrapped_model_folder(tmp_path) -> None:
    root = tmp_path / "models"
    archive = _make_zip(
        tmp_path / "alpha.zip",
        {
            "alpha/alpha.model3.json": "{}",
            "alpha/textures/tex.png": "png",
            "alpha/__MACOSX/._alpha.model3.json": "meta",
        },
    )

    entry = models.import_model(archive, root)

    assert entry.name == "alpha"
    assert entry.folder == root / "alpha"
    assert entry.model_path == root / "alpha" / "alpha.model3.json"
    assert (root / "alpha" / "textures" / "tex.png").is_file()
    assert not (root / "alpha" / "__MACOSX").exists()


def test_import_zip_uses_archive_name_when_files_are_at_root(tmp_path) -> None:
    root = tmp_path / "models"
    archive = _make_zip(
        tmp_path / "beta.zip",
        {"beta.model3.json": "{}", "motions/idle.motion3.json": "{}"},
    )

    entry = models.import_model(archive, root)

    assert entry.name == "beta"
    assert entry.folder == root / "beta"
    assert (entry.folder / "motions" / "idle.motion3.json").is_file()
    assert models.import_model(archive, root).name == "beta (2)"


def test_import_zip_rejects_archive_without_model(tmp_path) -> None:
    root = tmp_path / "models"
    archive = _make_zip(tmp_path / "empty.zip", {"readme.txt": "hello"})

    with pytest.raises(ValueError):
        models.import_model(archive, root)


def test_import_zip_rejects_path_traversal(tmp_path) -> None:
    root = tmp_path / "models"
    archive = _make_zip(
        tmp_path / "evil.zip",
        {"../evil.txt": "x", "alpha/alpha.model3.json": "{}"},
    )

    with pytest.raises(ValueError):
        models.import_model(archive, root)

    assert not (tmp_path / "evil.txt").exists()


def test_import_zip_rejects_broken_archive(tmp_path) -> None:
    root = tmp_path / "models"
    archive = tmp_path / "broken.zip"
    archive.write_bytes(b"not a zip")

    with pytest.raises(ValueError):
        models.import_model(archive, root)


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
