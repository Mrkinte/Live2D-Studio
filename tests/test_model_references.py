from __future__ import annotations

import json
from pathlib import Path

from live2d_studio.studio.domain.model_references import build_reference_index


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_model(tmp_path: Path) -> Path:
    root = tmp_path / "model"
    (root / "textures").mkdir(parents=True)
    (root / "motions").mkdir()
    (root / "sounds").mkdir()
    (root / "exps").mkdir()

    (root / "textures" / "tex_00.png").write_bytes(b"png")
    (root / "textures" / "orphan.png").write_bytes(b"png")
    (root / "motions" / "idle.motion3.json").write_text("{}", encoding="utf-8")
    (root / "motions" / "tap.motion3.json").write_text("{}", encoding="utf-8")
    (root / "motions" / "orphan.motion3.json").write_text("{}", encoding="utf-8")
    (root / "sounds" / "tap.mp3").write_bytes(b"mp3")
    (root / "sounds" / "orphan.mp3").write_bytes(b"mp3")
    (root / "demo.moc3").write_bytes(b"moc3")
    (root / "model.physics3.json").write_text("{}", encoding="utf-8")
    (root / "exps" / "smile.exp3.json").write_text("{}", encoding="utf-8")
    (root / "demo.model3.json.bak-20260101-000000").write_bytes(b"backup")
    (root / "motions" / "idle.motion3.json.bak-20260101-000000").write_bytes(b"backup")
    (root / ".live2d-wallpaper.json").write_text("{}", encoding="utf-8")
    (root / "README.md").write_text("# demo", encoding="utf-8")
    (root / "source.psd").write_bytes(b"psd")
    (root / "old.moc3").write_bytes(b"old")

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
                            "File": "motions/tap.motion3.json",
                            "Sound": "sounds/tap.mp3",
                        }
                    ],
                },
            },
            "HitAreas": [
                {"Id": "TouchHead", "Name": "tap"},
                {"Id": "NoSuchMesh", "Name": "tap"},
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
        },
    )
    return root / "demo.model3.json"


def test_collects_model3_and_manifest_references(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    index = build_reference_index(model3, art_mesh_ids={"TouchHead"})

    assert "textures/tex_00.png" in index.referenced
    assert "motions/idle.motion3.json" in index.referenced
    assert "motions/tap.motion3.json" in index.referenced
    assert "sounds/tap.mp3" in index.referenced
    assert "motions/orphan.motion3.json" not in index.referenced


def test_orphans_skip_backups_and_studio_files(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    index = build_reference_index(model3)

    assert "motions/orphan.motion3.json" in index.orphan_files
    assert "sounds/orphan.mp3" in index.orphan_files
    assert "textures/orphan.png" in index.orphan_files
    assert "README.md" in index.orphan_files
    assert "source.psd" in index.orphan_files
    assert "old.moc3" in index.orphan_files
    assert "demo.moc3" not in index.orphan_files
    assert not any(".bak-" in item for item in index.orphan_files)
    assert ".live2d-wallpaper.json" not in index.orphan_files
    assert "demo.live2d.json" not in index.orphan_files


def test_dangling_hit_areas(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    index = build_reference_index(model3, art_mesh_ids={"TouchHead"})

    assert index.dangling_hit_areas == (1, 2)


def test_stale_manifest_motions(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    index = build_reference_index(model3)

    assert index.stale_manifest_motions == (1,)


def test_counts_multiple_models(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    _write_json(model3.parent / "other.model3.json", {"Version": 3})

    assert build_reference_index(model3).model3_count == 2


def test_missing_texture_is_fatal(tmp_path: Path) -> None:
    model3 = _make_model(tmp_path)
    (model3.parent / "textures" / "tex_00.png").unlink()

    index = build_reference_index(model3)

    assert "textures/tex_00.png" in index.missing
    assert "textures/tex_00.png" in index.fatal_missing
