from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from live2d_studio.studio.domain.save_as import (
    PRESETS_BY_KEY,
    SaveAsConflictError,
    SaveAsError,
    SaveAsOptions,
    SaveAsSource,
    TexturePreset,
    execute_save_as,
)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_model(tmp_path: Path, size: int = 64) -> Path:
    root = tmp_path / "model"
    (root / "textures").mkdir(parents=True)
    (root / "motions").mkdir()
    (root / "sounds").mkdir()
    (root / "exps").mkdir()

    Image.new("RGBA", (size, size), (200, 30, 30, 255)).save(
        root / "textures" / "tex_00.png"
    )
    Image.new("RGBA", (size, size), (30, 200, 30, 255)).save(
        root / "textures" / "orphan.png"
    )
    _write_json(root / "motions" / "idle.motion3.json", {"Version": 3, "Curves": []})
    _write_json(root / "motions" / "extra.motion3.json", {"Version": 3, "Curves": []})
    _write_json(root / "motions" / "orphan.motion3.json", {"Version": 3, "Curves": []})
    (root / "sounds" / "tap.mp3").write_bytes(b"mp3")
    (root / "sounds" / "orphan.mp3").write_bytes(b"mp3")
    (root / "demo.moc3").write_bytes(b"original-moc3")
    (root / "old.moc3").write_bytes(b"old-moc3")
    (root / "README.md").write_text("# demo", encoding="utf-8")
    (root / "source.psd").write_bytes(b"psd")
    _write_json(root / "model.physics3.json", {"Version": 3})
    _write_json(root / "exps" / "smile.exp3.json", {"Type": "Live2D Expression"})
    (root / "demo.model3.json.bak-20260101-000000").write_bytes(b"backup")
    (root / "motions" / "idle.motion3.json.bak-20260101-000000").write_bytes(b"backup")
    _write_json(root / ".live2d-wallpaper.json", {"version": 1})

    _write_json(
        root / "demo.model3.json",
        {
            "Version": 3,
            "FileReferences": {
                "Moc": "demo.moc3",
                "Textures": ["textures/tex_00.png"],
                "Physics": "model.physics3.json",
                "Expressions": [{"Name": "smile", "File": "exps/smile.exp3.json"}],
                "Motions": {
                    "idle": [{"File": "motions/idle.motion3.json"}],
                    "tap": [
                        {
                            "File": "motions/idle.motion3.json",
                            "Sound": "sounds/tap.mp3",
                        }
                    ],
                    "extra": [{"File": "motions/extra.motion3.json"}],
                },
            },
            "HitAreas": [
                {"Id": "TouchHead", "Name": "tap"},
                {"Id": "TouchHead", "Name": "NoSuchGroup"},
            ],
        },
    )
    _write_json(
        root / "demo.live2d.json",
        {
            "format": "atlas-live2d-manifest",
            "version": 1,
            "motions": [
                {"id": "idle", "file": "motions/idle.motion3.json"},
                {"id": "gone", "file": "motions/gone.motion3.json"},
            ],
            "motionGroups": [{"id": "all", "name": "全部", "motions": ["idle", "gone"]}],
            "defaults": {"entryMotion": "gone"},
        },
    )
    return root / "demo.model3.json"


def _source(model3: Path) -> SaveAsSource:
    return SaveAsSource(model3_path=model3, moc3_bytes=b"patched-moc3")


def test_folder_save_converts_textures_and_rewrites_model3(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    report = execute_save_as(
        _source(model3),
        SaveAsOptions(target=out, texture=PRESETS_BY_KEY["webp_q90"]),
    )

    data = json.loads((out / "demo.model3.json").read_text(encoding="utf-8"))
    assert data["FileReferences"]["Textures"] == ["textures/tex_00.webp"]
    with Image.open(out / "textures" / "tex_00.webp") as image:
        assert image.format == "WEBP"
    assert report.texture_count == 1
    assert report.output == out


def test_original_preset_copies_png_bytes(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    execute_save_as(
        _source(model3),
        SaveAsOptions(target=out, texture=PRESETS_BY_KEY["original"]),
    )

    assert (out / "textures" / "tex_00.png").read_bytes() == (
        model3.parent / "textures" / "tex_00.png"
    ).read_bytes()


def test_texture_preset_downscales(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"
    preset = TexturePreset("test", "test", "webp", 32, 90, "", 0.05)

    execute_save_as(_source(model3), SaveAsOptions(target=out, texture=preset))

    with Image.open(out / "textures" / "tex_00.webp") as image:
        assert image.size == (32, 32)


def test_writes_patched_moc3_and_excludes_studio_files(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    execute_save_as(_source(model3), SaveAsOptions(target=out))

    assert (out / "demo.moc3").read_bytes() == b"patched-moc3"
    assert not list(out.rglob("*.bak-*"))
    assert not (out / ".live2d-wallpaper.json").exists()


def test_audio_switch_removes_sound_and_files(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    execute_save_as(
        _source(model3), SaveAsOptions(target=out, include_audio=False)
    )

    data = json.loads((out / "demo.model3.json").read_text(encoding="utf-8"))
    assert "Sound" not in data["FileReferences"]["Motions"]["tap"][0]
    assert not (out / "sounds").exists()


def test_cleanup_removes_orphans_and_dangling_references(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    execute_save_as(
        _source(model3),
        SaveAsOptions(target=out, clean_unused=True),
    )

    assert not (out / "motions" / "orphan.motion3.json").exists()
    assert not (out / "sounds" / "orphan.mp3").exists()
    assert not (out / "textures" / "orphan.png").exists()
    assert not (out / "README.md").exists()
    assert not (out / "source.psd").exists()
    assert not (out / "old.moc3").exists()
    data = json.loads((out / "demo.model3.json").read_text(encoding="utf-8"))
    assert data["HitAreas"] == [{"Id": "TouchHead", "Name": "tap"}]
    manifest = json.loads((out / "demo.live2d.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in manifest["motions"]] == ["idle"]
    assert manifest["motionGroups"] == [
        {"id": "all", "name": "全部", "motions": ["idle"]}
    ]
    assert "entryMotion" not in manifest["defaults"]


def test_cleanup_refuses_multiple_models(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    _write_json(model3.parent / "other.model3.json", {"Version": 3})

    with pytest.raises(SaveAsError):
        execute_save_as(
            _source(model3),
            SaveAsOptions(target=tmp_path / "out", clean_unused=True),
        )


def test_existing_folder_needs_overwrite(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "old.txt").write_text("old", encoding="utf-8")

    with pytest.raises(SaveAsConflictError):
        execute_save_as(_source(model3), SaveAsOptions(target=out))

    execute_save_as(
        _source(model3), SaveAsOptions(target=out, overwrite=True)
    )
    assert not (out / "old.txt").exists()
    assert not list(tmp_path.glob("out.bak-*"))


def test_keep_only_used_motions(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    execute_save_as(
        _source(model3),
        SaveAsOptions(target=out, keep_only_used_motions=True),
    )

    assert not (out / "motions" / "extra.motion3.json").exists()
    assert (out / "motions" / "idle.motion3.json").exists()
    assert (out / "README.md").exists()
    data = json.loads((out / "demo.model3.json").read_text(encoding="utf-8"))
    assert "extra" not in data["FileReferences"]["Motions"]
    assert "tap" in data["FileReferences"]["Motions"]


def test_existing_zip_overwrites_without_backup(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    target = tmp_path / "export.zip"
    target.write_bytes(b"old-zip")

    execute_save_as(
        _source(model3),
        SaveAsOptions(target=target, output_type="zip", overwrite=True),
    )

    assert zipfile.is_zipfile(target)
    assert not list(tmp_path.glob("export.zip.bak-*"))


def test_zip_output_contains_top_level_folder(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    target = tmp_path / "export.zip"

    execute_save_as(
        _source(model3),
        SaveAsOptions(target=target, output_type="zip"),
    )

    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert "export/demo.model3.json" in names
        assert archive.testzip() is None
        assert not any(".bak-" in name for name in names)


def test_json_is_minified(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    out = tmp_path / "out"

    execute_save_as(_source(model3), SaveAsOptions(target=out, minify_json=True))

    # 顶层 JSON（model3.json / manifest.json）应被压缩
    assert b"\n" not in (out / "demo.model3.json").read_bytes()
    # 但 Cubism 原生 JSON 始终保留缩进，否则会被 Cubism Core 拒绝
    assert b"\n" in (out / "motions" / "idle.motion3.json").read_bytes()
