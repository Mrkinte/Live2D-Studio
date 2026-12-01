from __future__ import annotations

from live2d_studio.core.atlas_manifest import (
    ManifestMotion,
    MotionSection,
    PetManifest,
)
from live2d_studio.wallpaper.animation import animation_choices, default_choice


def _manifest(entry: str | None = None) -> PetManifest:
    idle = ManifestMotion(
        id="idle",
        name="呼吸",
        group="idle",
        motion_index=0,
        file="motions/idle.motion3.json",
    )
    tap = ManifestMotion(
        id="tap",
        name="摸头",
        group="tap",
        motion_index=1,
        file="motions/tap.motion3.json",
    )
    return PetManifest(
        motions=(idle, tap),
        sections=(
            MotionSection(key="main", name="待机", items=(idle,)),
            MotionSection(key="touch", name="互动", items=(tap,)),
        ),
        entry_motion=entry,
    )


def test_animation_choices_use_section_labels() -> None:
    choices = animation_choices(_manifest())
    assert [choice.label for choice in choices] == ["待机 / 呼吸", "互动 / 摸头"]
    assert choices[1].group == "tap"
    assert choices[1].index == 1


def test_default_choice_prefers_entry_motion() -> None:
    choice = default_choice(_manifest(entry="tap"))
    assert choice is not None
    assert choice.group == "tap"
    assert choice.index == 1


def test_default_choice_falls_back_to_idle_group() -> None:
    choice = default_choice(_manifest())
    assert choice is not None
    assert choice.group == "idle"
