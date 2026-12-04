from __future__ import annotations

import json
from pathlib import Path

from live2d_studio.core.manifest import (
    apply_motion_selection,
    plan_manifest,
    saved_motion_selection,
    write_manifest,
)
from live2d_studio.studio.domain.atlas_selection import AtlasSelection


def _write_model3(root: Path) -> Path:
    data = {
        "Version": 3,
        "FileReferences": {
            "Moc": "model.moc3",
            "Motions": {
                "Idle": [{"File": "motions/idle.motion3.json"}],
                "TapHead": [{"File": "motions/head.motion3.json"}],
                "TapBody": [{"File": "motions/body.motion3.json"}],
            },
        },
    }
    path = root / "model.model3.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_selection_keeps_insertion_order():
    selection = AtlasSelection()
    idle = ("Idle", "motions/idle.motion3.json")
    head = ("TapHead", "motions/head.motion3.json")
    body = ("TapBody", "motions/body.motion3.json")

    assert selection.add(idle)
    assert not selection.add(idle)
    selection.add(head)
    selection.add(body)
    assert selection.keys() == [idle, head, body]

    assert selection.discard(head)
    assert not selection.discard(head)
    selection.add(head)
    assert selection.keys() == [idle, body, head]

    selection.set_keys([body, idle, body])
    assert selection.keys() == [body, idle]

    selection.clear()
    assert selection.keys() == []


def test_apply_motion_selection_checks_and_orders(tmp_path: Path):
    plan = plan_manifest(_write_model3(tmp_path))
    keys = [("TapBody", "motions/body.motion3.json"), ("Idle", "motions/idle.motion3.json")]

    apply_motion_selection(plan, keys)

    assert [(row.source_group, row.file) for row in plan.rows[:2]] == keys
    assert [row.enabled for row in plan.rows] == [True, True, False]
    assert (plan.rows[2].source_group, plan.rows[2].file) == (
        "TapHead",
        "motions/head.motion3.json",
    )


def test_apply_motion_selection_empty_unchecks_all(tmp_path: Path):
    plan = plan_manifest(_write_model3(tmp_path))

    apply_motion_selection(plan, [])

    assert [row.enabled for row in plan.rows] == [False, False, False]


def test_saved_motion_selection_restores_checked_order(tmp_path: Path):
    model = _write_model3(tmp_path)
    plan = plan_manifest(model)
    keys = [("TapBody", "motions/body.motion3.json"), ("Idle", "motions/idle.motion3.json")]
    apply_motion_selection(plan, keys)
    write_manifest(plan)

    assert saved_motion_selection(model) == keys


def test_saved_motion_selection_empty_without_manifest(tmp_path: Path):
    model = _write_model3(tmp_path)

    assert saved_motion_selection(model) == []
