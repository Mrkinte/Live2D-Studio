from __future__ import annotations

import json
import random
from pathlib import Path

from live2d_studio.pet.lines import (
    DEFAULT_LINE_DURATION,
    LineEntry,
    build_motion_index,
    find_line,
    line_entries,
    pick_idle_line,
)


def _write_model(tmp_path: Path) -> tuple[Path, dict]:
    root = tmp_path / "model"
    (root / "motions").mkdir(parents=True)
    (root / "sounds").mkdir()
    (root / "sounds" / "idle01.wav").write_bytes(b"RIFF")
    data = {
        "Version": 3,
        "FileReferences": {
            "Motions": {
                "Idle": [
                    {"File": "motions/idle01.motion3.json", "Sound": "sounds/idle01.wav"},
                    {"File": "motions/idle02.motion3.json"},
                ],
                "Tap": [{"File": "motions/tap01.motion3.json"}],
            }
        },
    }
    path = root / "pet.model3.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path, data


def test_build_motion_index(tmp_path: Path) -> None:
    _, data = _write_model(tmp_path)
    index = build_motion_index(data)
    assert index[("Idle", "motions/idle01.motion3.json")] == 0
    assert index[("Idle", "motions/idle02.motion3.json")] == 1
    assert index[("Tap", "motions/tap01.motion3.json")] == 0
    assert build_motion_index({}) == {}


def test_line_entries_resolve_text_duration_and_sound(tmp_path: Path) -> None:
    path, data = _write_model(tmp_path)
    manifest = {
        "motions": [
            {
                "id": "idle01",
                "name": "idle01",
                "group": "Idle",
                "file": "motions/idle01.motion3.json",
                "text": "  今天也不错  ",
                "duration": 2500,
            },
            {
                "id": "idle02",
                "name": "idle02",
                "group": "Idle",
                "file": "motions/idle02.motion3.json",
                "text": "默认时长",
            },
            {
                "id": "tap01",
                "name": "tap01",
                "group": "Tap",
                "file": "motions/tap01.motion3.json",
                "text": "   ",
            },
            {
                "id": "ghost",
                "name": "ghost",
                "group": "Missing",
                "file": "motions/ghost.motion3.json",
                "text": "没有对应动作",
            },
        ],
        "defaultDuration": 4000,
    }

    lines = line_entries(manifest, data, path)

    assert [line.text for line in lines] == ["今天也不错", "默认时长"]
    first, second = lines
    assert first == LineEntry(
        group="Idle",
        motion_index=0,
        text="今天也不错",
        duration=2.5,
        sound=path.parent / "sounds" / "idle01.wav",
    )
    assert second.motion_index == 1
    assert second.duration == 4.0
    assert second.sound is None


def test_line_entries_default_duration_without_manifest_value(tmp_path: Path) -> None:
    path, data = _write_model(tmp_path)
    manifest = {
        "motions": [
            {
                "id": "idle02",
                "name": "idle02",
                "group": "Idle",
                "file": "motions/idle02.motion3.json",
                "text": "你好",
            }
        ]
    }
    lines = line_entries(manifest, data, path)
    assert len(lines) == 1
    assert lines[0].duration == DEFAULT_LINE_DURATION


def test_line_entries_without_model_path_is_empty(tmp_path: Path) -> None:
    _, data = _write_model(tmp_path)
    manifest = {"motions": [{"group": "Idle", "file": "x", "text": "台词"}]}
    assert line_entries(manifest, data, None) == []
    assert line_entries({}, data, tmp_path / "x.model3.json") == []


def test_find_line_prefers_matching_motion_then_group(tmp_path: Path) -> None:
    path, data = _write_model(tmp_path)
    manifest = {
        "motions": [
            {
                "id": "idle01",
                "group": "Idle",
                "file": "motions/idle01.motion3.json",
                "text": "第一句",
            },
            {
                "id": "idle02",
                "group": "Idle",
                "file": "motions/idle02.motion3.json",
                "text": "第二句",
            },
        ]
    }
    lines = line_entries(manifest, data, path)

    assert find_line(lines, "Idle", 1).text == "第二句"
    assert find_line(lines, "Idle").text == "第一句"
    assert find_line(lines, "Tap") is None


def test_pick_idle_line(tmp_path: Path) -> None:
    path, data = _write_model(tmp_path)
    manifest = {
        "motions": [
            {
                "id": "idle01",
                "group": "Idle",
                "file": "motions/idle01.motion3.json",
                "text": "你好",
            }
        ]
    }
    lines = line_entries(manifest, data, path)
    assert pick_idle_line([]) is None
    assert pick_idle_line(lines, random.Random(0)) is lines[0]
