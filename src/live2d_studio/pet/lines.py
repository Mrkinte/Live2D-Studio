"""Pure line/script logic for the desktop pet (no Qt imports)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from ..core.atlas_manifest import (
    DEFAULT_DURATION_MS,
    PetManifest,
    parse_manifest,
)

DEFAULT_LINE_DURATION = DEFAULT_DURATION_MS / 1000.0


@dataclass(frozen=True)
class LineEntry:
    """One manifest motion that carries a bubble text."""

    group: str
    motion_index: int
    text: str
    duration: float
    sound: Path | None = None


def build_motion_index(model3_data: dict) -> dict[tuple[str, str], int]:
    """Map ``(group, motion file)`` to the motion number used by StartMotion."""
    motions = (model3_data.get("FileReferences") or {}).get("Motions") or {}
    if not isinstance(motions, dict):
        return {}
    index: dict[tuple[str, str], int] = {}
    for group, items in motions.items():
        if not isinstance(group, str) or not isinstance(items, list):
            continue
        for position, item in enumerate(items):
            if isinstance(item, dict) and isinstance(item.get("File"), str):
                index[(group, item["File"])] = position
    return index


def lines_from(manifest: PetManifest, model3_path: str | Path) -> list[LineEntry]:
    """Lines for the idle scheduler; duration is converted from ms to seconds."""
    model_dir = Path(model3_path).expanduser().resolve().parent
    lines: list[LineEntry] = []
    for motion in manifest.motions:
        if not motion.text:
            continue
        duration_ms = (
            motion.duration_ms
            or manifest.default_duration_ms
            or DEFAULT_DURATION_MS
        )
        lines.append(
            LineEntry(
                group=motion.group,
                motion_index=motion.motion_index,
                text=motion.text,
                duration=duration_ms / 1000.0,
                sound=_sound_path(motion.sound, model_dir),
            )
        )
    return lines


def line_entries(
    manifest: dict,
    model3_data: dict,
    model3_path: str | Path | None = None,
) -> list[LineEntry]:
    """Build playable lines from a raw manifest plus the model's motion table."""
    if model3_path is None:
        return []
    return lines_from(
        parse_manifest(manifest, model3_data, model3_path), model3_path
    )


def find_line(
    lines: Sequence[LineEntry], group: str, motion_index: int | None = None
) -> LineEntry | None:
    """Line for one motion, or the first line of that group."""
    if motion_index is not None:
        for line in lines:
            if line.group == group and line.motion_index == int(motion_index):
                return line
    for line in lines:
        if line.group == group:
            return line
    return None


def pick_idle_line(
    lines: Sequence[LineEntry], rng: random.Random | None = None
) -> LineEntry | None:
    if not lines:
        return None
    chooser = rng or random
    return chooser.choice(list(lines))


def _sound_path(reference: str, model_dir: Path) -> Path | None:
    if not reference:
        return None
    candidate = model_dir / reference
    return candidate if candidate.is_file() else None
