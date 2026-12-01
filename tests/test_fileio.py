from __future__ import annotations

import json
from pathlib import Path

import pytest

from live2d_studio.core.fileio import (
    model_stem,
    motion_stem,
    next_backup_path,
    read_json_object,
    read_json_optional,
    write_json_atomic,
)


class SampleError(Exception):
    pass


def test_read_json_object_returns_dict(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    path.write_text('{"a": 1}', encoding="utf-8")
    assert read_json_object(path, error_cls=SampleError, label="测试") == {"a": 1}


def test_read_json_object_wraps_errors(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(SampleError):
        read_json_object(bad, error_cls=SampleError, label="测试")
    with pytest.raises(SampleError):
        read_json_object(tmp_path / "missing.json", error_cls=SampleError, label="测试")


def test_read_json_optional_returns_none_for_missing_or_invalid(tmp_path: Path) -> None:
    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    assert read_json_optional(tmp_path / "list.json") is None
    assert read_json_optional(tmp_path / "missing.json") is None


def test_next_backup_path_avoids_existing_names(tmp_path: Path) -> None:
    path = tmp_path / "model.json"
    path.write_text("{}", encoding="utf-8")
    first = next_backup_path(path)
    first.write_text("x", encoding="utf-8")
    second = next_backup_path(path)
    assert second != first
    assert second.name.startswith(path.name + ".bak-")


def test_write_json_atomic_keeps_existing_file_as_backup(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "model.json"
    path.parent.mkdir()
    path.write_text('{"old": true}', encoding="utf-8")
    write_json_atomic(
        path, {"new": True}, error_cls=SampleError, label="测试", backup=True
    )
    assert json.loads(path.read_text(encoding="utf-8")) == {"new": True}
    assert list(path.parent.glob("model.json.bak-*"))


def test_stems_strip_live2d_suffixes() -> None:
    assert model_stem(Path("a/b/model.model3.json")) == "model"
    assert model_stem(Path("a/b/plain.json")) == "plain"
    assert motion_stem("motions/idle.motion3.json") == "idle"
    assert motion_stem("motions/walk.json") == "walk"
    assert motion_stem("simple") == "simple"
