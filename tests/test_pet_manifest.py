from __future__ import annotations

import json
from pathlib import Path

from live2d_studio.core.atlas_manifest import (
    DEFAULT_DURATION_MS,
    ManifestMotion,
    motion_duration_ms,
    parse_manifest,
    resolve_outfits,
    wardrobe_values,
)


def _model(tmp_path: Path) -> tuple[Path, dict]:
    root = tmp_path / "model"
    (root / "motions").mkdir(parents=True)
    data = {
        "Version": 3,
        "FileReferences": {
            "Motions": {
                "idle": [{"File": "motions/idle.motion3.json"}],
                "tap": [
                    {"File": "motions/tap.motion3.json"},
                    {"File": "motions/tap2.motion3.json"},
                ],
                "ex": [{"File": "motions/ex.motion3.json"}],
            },
            "Expressions": [
                {"Name": "smile", "File": "exps/smile.exp3.json"},
                {"Name": "sad", "File": "exps/sad.exp3.json"},
            ],
        },
    }
    path = root / "pet.model3.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path, data


def test_sections_use_manifest_aliases_and_groups(tmp_path: Path) -> None:
    path, data = _model(tmp_path)
    manifest = {
        "format": "atlas-live2d-manifest",
        "version": 1,
        "motions": [
            {
                "id": "idle",
                "name": "待机",
                "group": "idle",
                "file": "motions/idle.motion3.json",
                "text": "你好",
                "duration": 2500,
            },
            {"id": "tap1", "name": "摸头", "group": "tap", "file": "motions/tap.motion3.json"},
            {"id": "missing", "name": "不存在", "group": "tap", "file": "motions/none.motion3.json"},
            {"id": "extra", "name": "额外", "file": "motions/ex.motion3.json"},
        ],
        "motionGroups": [
            {"id": "event", "name": "事件", "motions": ["idle"]},
            {"id": "touch", "name": "触摸", "motions": ["tap1", "missing"]},
        ],
        "defaults": {"entryMotion": "idle"},
    }

    parsed = parse_manifest(manifest, data, path)

    assert [section.name for section in parsed.sections] == ["事件", "触摸", "其他动作"]
    event, touch, others = parsed.sections
    assert [item.name for item in event.items] == ["待机"]
    assert event.items[0].motion_index == 0
    assert [item.name for item in touch.items] == ["摸头"]
    assert [item.name for item in others.items] == ["额外"]
    assert others.items[0].group == "ex"
    assert parsed.entry_motion == "idle"
    assert parsed.motions[0].duration_ms == 2500


def test_runtime_sections_when_manifest_has_no_motions(tmp_path: Path) -> None:
    path, data = _model(tmp_path)
    parsed = parse_manifest({"format": "atlas-live2d-manifest", "version": 1}, data, path)

    assert [section.name for section in parsed.sections] == ["idle", "tap", "ex"]
    assert [item.name for item in parsed.sections[1].items] == ["tap", "tap2"]
    assert parsed.sections[1].items[0].motion_index == 0
    assert parsed.wardrobe == ()


def test_expressions_declared_filters_and_falls_back(tmp_path: Path) -> None:
    path, data = _model(tmp_path)
    declared = {
        "expressions": [
            {"id": "smile", "name": "微笑", "runtimeName": "smile"},
            {"id": "ghost", "name": "幽灵", "runtimeName": "ghost"},
        ]
    }
    parsed = parse_manifest(declared, data, path)
    assert [(item.runtime_name, item.name) for item in parsed.expressions] == [
        ("smile", "微笑")
    ]

    fallback = parse_manifest({}, data, path)
    assert [item.runtime_name for item in fallback.expressions] == ["smile", "sad"]

    hidden = parse_manifest({"expressions": []}, data, path)
    assert hidden.expressions == ()


def test_wardrobe_parsing_and_defaults(tmp_path: Path) -> None:
    path, data = _model(tmp_path)
    manifest = {
        "wardrobe": [
            {
                "id": "shoes",
                "name": "高跟鞋",
                "parameter": "ggxtmd",
                "options": [
                    {"id": "on", "name": "高跟鞋", "value": 0.0},
                    {"id": "off", "name": "无", "value": 1.0},
                ],
            },
            {
                "id": "outfit",
                "name": "衣服",
                "parameters": ["clothes", "accessory"],
                "options": [
                    {
                        "id": "a",
                        "name": "A",
                        "values": {"clothes": 0.5, "accessory": 1, "other": 2},
                    }
                ],
            },
            {
                "id": "dup",
                "name": "重复",
                "parameter": "clothes",
                "options": [{"id": "x", "name": "X", "value": 1.0}],
            },
        ],
        "defaults": {"wardrobe": {"shoes": "on", "outfit": "missing"}},
    }

    parsed = parse_manifest(manifest, data, path)
    assert [group.id for group in parsed.wardrobe] == ["shoes", "outfit"]
    assert parsed.wardrobe[1].parameters == ("clothes", "accessory")
    assert parsed.wardrobe[1].options[0].values == {"clothes": 0.5, "accessory": 1.0}
    assert parsed.wardrobe_defaults == {"shoes": "on"}

    selected = resolve_outfits(parsed, {"outfit": "a", "shoes": "nope"})
    assert selected == {"shoes": "on", "outfit": "a"}
    assert wardrobe_values(parsed, selected) == {
        "ggxtmd": 0.0,
        "clothes": 0.5,
        "accessory": 1.0,
    }


def test_motion_duration_fallback(tmp_path: Path) -> None:
    path, data = _model(tmp_path)
    parsed = parse_manifest({"defaultDuration": 2000}, data, path)
    motion = ManifestMotion(
        id="x", name="x", group="idle", motion_index=0, file="motions/idle.motion3.json"
    )
    assert motion_duration_ms(parsed, motion) == 2000

    empty = parse_manifest({}, data, path)
    assert motion_duration_ms(empty, motion) == DEFAULT_DURATION_MS
