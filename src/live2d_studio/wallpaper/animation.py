"""Turn an Atlas manifest into selectable wallpaper animations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..core.atlas_manifest import PetManifest
from ..runtime.model_session import read_model_metadata


@dataclass(frozen=True)
class AnimationChoice:
    group: str
    index: int
    label: str


def animation_choices(manifest: PetManifest) -> list[AnimationChoice]:
    choices: list[AnimationChoice] = []
    for section in manifest.sections:
        for item in section.items:
            choices.append(
                AnimationChoice(
                    group=item.group,
                    index=item.motion_index,
                    label=f"{section.name} / {item.name}",
                )
            )
    return choices


def default_choice(manifest: PetManifest) -> AnimationChoice | None:
    if manifest.entry_motion:
        for motion in manifest.motions:
            if motion.id == manifest.entry_motion:
                return AnimationChoice(
                    group=motion.group,
                    index=motion.motion_index,
                    label=motion.name,
                )
    for section in manifest.sections:
        for item in section.items:
            if item.group.strip().lower() == "idle":
                return AnimationChoice(
                    group=item.group,
                    index=item.motion_index,
                    label=f"{section.name} / {item.name}",
                )
    choices = animation_choices(manifest)
    return choices[0] if choices else None


def choices_for_model(model_path: str | Path) -> list[AnimationChoice]:
    path = Path(model_path).expanduser()
    if not model_path or not path.is_file():
        return []
    return animation_choices(read_model_metadata(path).manifest)

