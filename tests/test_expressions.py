from __future__ import annotations

import json
from pathlib import Path

from live2d_studio.core.expressions import read_expression


def _write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "a.exp3.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_reads_additive_values_and_kind(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "Parameters": [
                {"Id": "ParamA", "Value": 1.0, "Blend": "Add"},
                {"Id": "ParamA", "Value": 0.5},
            ],
            "Meta": {"studioKind": "wardrobe"},
        },
    )
    data = read_expression(path)
    assert data.kind == "wardrobe"
    assert data.values == {"ParamA": 1.5}


def test_strict_rejects_multiply_blend(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {"Parameters": [{"Id": "A", "Value": 1, "Blend": "Multiply"}]},
    )
    assert read_expression(path).values is None
    assert read_expression(path, strict=False).values == {}


def test_lenient_keeps_additive_values(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "Parameters": [
                {"Id": "A", "Value": 1, "Blend": "Add"},
                {"Id": "B", "Value": 2, "Blend": "Multiply"},
            ]
        },
    )
    assert read_expression(path, strict=False).values == {"A": 1.0}


def test_missing_or_invalid_file_is_empty(tmp_path: Path) -> None:
    bad = tmp_path / "bad.exp3.json"
    bad.write_text("{", encoding="utf-8")
    assert read_expression(bad).kind == ""
    assert read_expression(bad).values is None
    assert read_expression(tmp_path / "missing").values is None
