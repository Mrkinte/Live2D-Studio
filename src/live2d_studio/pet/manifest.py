"""Parse the Atlas ``<model>.live2d.json`` manifest for the desktop pet.

Mirrors the Atlas web UI: motion aliases with custom groups, expression
aliases (falling back to the model's own expressions), and wardrobe groups
whose options map parameter ids to absolute values.  Pure logic, no Qt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from ..core.model3 import expression_entries, motion_entries

ID_MAX = 64
NAME_MAX = 128
FILE_MAX = 1024
TEXT_MAX = 512
DEFAULT_DURATION_MS = 4000.0


@dataclass(frozen=True)
class ManifestMotion:
    """One playable motion resolved to a runtime group/index."""

    id: str
    name: str
    group: str
    motion_index: int
    file: str
    sound: str = ""
    text: str = ""
    duration_ms: float | None = None


@dataclass(frozen=True)
class MotionSection:
    key: str
    name: str
    items: tuple[ManifestMotion, ...]


@dataclass(frozen=True)
class ExpressionItem:
    """``runtime_name`` is model3.json's Expressions[].Name."""

    runtime_name: str
    name: str


@dataclass(frozen=True)
class WardrobeOption:
    id: str
    name: str
    values: Mapping[str, float]


@dataclass(frozen=True)
class WardrobeGroup:
    id: str
    name: str
    parameters: tuple[str, ...]
    options: tuple[WardrobeOption, ...]


@dataclass
class PetManifest:
    name: str = ""
    motions: tuple[ManifestMotion, ...] = ()
    sections: tuple[MotionSection, ...] = ()
    expressions: tuple[ExpressionItem, ...] = ()
    wardrobe: tuple[WardrobeGroup, ...] = ()
    wardrobe_defaults: dict[str, str] = field(default_factory=dict)
    entry_motion: str | None = None
    default_duration_ms: float | None = None

    @property
    def has_content(self) -> bool:
        return bool(self.sections or self.expressions or self.wardrobe)


def parse_manifest(
    data: dict | None,
    model3_data: dict,
    model3_path: str | Path,
) -> PetManifest:
    """Build the pet view of one manifest; missing/broken data degrades to runtime."""
    path = Path(model3_path).expanduser().resolve()
    raw = data if isinstance(data, dict) else {}
    entries = motion_entries(path, model3_data)

    motions = _parse_motions(raw, entries)
    wardrobe = _parse_wardrobe(raw)
    return PetManifest(
        name=_text(raw.get("name"), NAME_MAX),
        motions=motions,
        sections=_build_sections(raw, motions, entries),
        expressions=_parse_expressions(raw, path, model3_data),
        wardrobe=wardrobe,
        wardrobe_defaults=_parse_defaults(raw, wardrobe),
        entry_motion=_entry_motion(raw, motions),
        default_duration_ms=_positive(raw.get("defaultDuration")),
    )


def resolve_outfits(
    manifest: PetManifest, saved: Mapping[str, str]
) -> dict[str, str]:
    """Saved selection wins, otherwise the manifest default (stale ids skipped)."""
    result: dict[str, str] = {}
    for group in manifest.wardrobe:
        available = {option.id for option in group.options}
        for candidate in (saved.get(group.id), manifest.wardrobe_defaults.get(group.id)):
            if candidate and candidate in available:
                result[group.id] = candidate
                break
    return result


def wardrobe_values(
    manifest: PetManifest, selection: Mapping[str, str]
) -> dict[str, float]:
    """Merge every selected option into one parameter-id -> value map."""
    values: dict[str, float] = {}
    for group in manifest.wardrobe:
        option_id = selection.get(group.id)
        for option in group.options:
            if option.id == option_id:
                values.update(option.values)
    return values


def motion_duration_ms(manifest: PetManifest, motion: ManifestMotion) -> float:
    """Bubble duration in milliseconds, matching Atlas' fallback."""
    return motion.duration_ms or manifest.default_duration_ms or DEFAULT_DURATION_MS


def _parse_motions(
    raw: dict, entries: Sequence
) -> tuple[ManifestMotion, ...]:
    by_key: dict[tuple[str, str], tuple[str, int, str]] = {}
    by_file: dict[str, tuple[str, int, str]] = {}
    for entry in entries:
        resolved = (entry.group, entry.index, entry.sound)
        by_key[(entry.group, entry.file)] = resolved
        by_file.setdefault(entry.file, resolved)

    rows = raw.get("motions")
    if not isinstance(rows, list):
        return ()

    result: list[ManifestMotion] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        motion_id = _text(row.get("id"), ID_MAX)
        file_name = _text(row.get("file"), FILE_MAX)
        if not motion_id or not file_name or motion_id in seen:
            continue

        group = _text(row.get("group"), NAME_MAX)
        resolved = by_key.get((group, file_name)) if group else by_file.get(file_name)
        if resolved is None:
            continue
        runtime_group, index, sound = resolved

        seen.add(motion_id)
        result.append(
            ManifestMotion(
                id=motion_id,
                name=_text(row.get("name"), NAME_MAX) or motion_id,
                group=runtime_group,
                motion_index=index,
                file=file_name,
                sound=sound,
                text=_text(row.get("text"), TEXT_MAX),
                duration_ms=_positive(row.get("duration")),
            )
        )
    return tuple(result)


def _build_sections(
    raw: dict, motions: Sequence[ManifestMotion], entries: Sequence
) -> tuple[MotionSection, ...]:
    if not motions:
        return _runtime_sections(entries)

    by_id = {motion.id: motion for motion in motions}
    used: set[tuple[str, str]] = set()
    sections: list[MotionSection] = []

    groups = raw.get("motionGroups")
    if isinstance(groups, list):
        for group in groups:
            if not isinstance(group, dict):
                continue
            group_id = _text(group.get("id"), ID_MAX)
            if not group_id:
                continue
            items: list[ManifestMotion] = []
            for motion_id in group.get("motions") or []:
                motion = by_id.get(motion_id) if isinstance(motion_id, str) else None
                if motion is None or (motion.group, motion.file) in used:
                    continue
                used.add((motion.group, motion.file))
                items.append(motion)
            if items:
                sections.append(
                    MotionSection(
                        key=f"manifest:{group_id}",
                        name=_text(group.get("name"), NAME_MAX) or group_id,
                        items=tuple(items),
                    )
                )

    rest: list[ManifestMotion] = []
    for motion in motions:
        identity = (motion.group, motion.file)
        if identity in used:
            continue
        used.add(identity)
        rest.append(motion)
    if rest:
        sections.append(
            MotionSection(key="manifest:others", name="其他动作", items=tuple(rest))
        )
    return tuple(sections)


def _runtime_sections(entries: Sequence) -> tuple[MotionSection, ...]:
    grouped: dict[str, list[ManifestMotion]] = {}
    for entry in entries:
        grouped.setdefault(entry.group, []).append(
            ManifestMotion(
                id="",
                name=_stem(entry.file),
                group=entry.group,
                motion_index=entry.index,
                file=entry.file,
                sound=entry.sound,
            )
        )
    return tuple(
        MotionSection(
            key=f"runtime:{group}", name=group, items=tuple(items)
        )
        for group, items in grouped.items()
    )


def _parse_expressions(
    raw: dict, model3_path: Path, model3_data: dict
) -> tuple[ExpressionItem, ...]:
    available = expression_entries(model3_path, model3_data)
    declared = isinstance(raw.get("expressions"), list)
    if not declared:
        return tuple(ExpressionItem(e.name, e.name) for e in available)

    names = {entry.name for entry in available}
    result: list[ExpressionItem] = []
    seen: set[str] = set()
    for row in raw["expressions"]:
        if not isinstance(row, dict):
            continue
        runtime_name = _text(row.get("runtimeName"), NAME_MAX)
        if not runtime_name or runtime_name in seen or runtime_name not in names:
            continue
        seen.add(runtime_name)
        result.append(
            ExpressionItem(
                runtime_name=runtime_name,
                name=_text(row.get("name"), NAME_MAX) or runtime_name,
            )
        )
    return tuple(result)


def _parse_wardrobe(raw: dict) -> tuple[WardrobeGroup, ...]:
    rows = raw.get("wardrobe")
    if not isinstance(rows, list):
        return ()

    result: list[WardrobeGroup] = []
    group_ids: set[str] = set()
    parameters: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        group_id = _text(row.get("id"), ID_MAX)
        group_parameters = _group_parameters(row)
        if not group_id or not group_parameters:
            continue
        if group_id in group_ids or any(p in parameters for p in group_parameters):
            continue
        options = _wardrobe_options(row.get("options"), group_parameters)
        if not options:
            continue
        group_ids.add(group_id)
        parameters.update(group_parameters)
        result.append(
            WardrobeGroup(
                id=group_id,
                name=_text(row.get("name"), NAME_MAX) or group_id,
                parameters=tuple(group_parameters),
                options=options,
            )
        )
    return tuple(result)


def _group_parameters(row: dict) -> list[str]:
    listed = row.get("parameters")
    if isinstance(listed, list):
        values = [
            _text(item, ID_MAX) for item in listed if _text(item, ID_MAX)
        ]
        if values:
            return list(dict.fromkeys(values))
    parameter = _text(row.get("parameter"), ID_MAX)
    return [parameter] if parameter else []


def _wardrobe_options(
    value: object, group_parameters: Sequence[str]
) -> tuple[WardrobeOption, ...]:
    if not isinstance(value, list):
        return ()

    allowed = set(group_parameters)
    result: list[WardrobeOption] = []
    seen: set[str] = set()
    for row in value:
        if not isinstance(row, dict):
            continue
        option_id = _text(row.get("id"), ID_MAX)
        if not option_id or option_id in seen:
            continue

        values: dict[str, float] = {}
        raw_values = row.get("values")
        if isinstance(raw_values, dict):
            for parameter, target in raw_values.items():
                if parameter not in allowed or not isinstance(target, (int, float)):
                    continue
                values[parameter] = float(target)
        legacy = row.get("value")
        if group_parameters[0] not in values and isinstance(legacy, (int, float)):
            values[group_parameters[0]] = float(legacy)
        if not values:
            continue

        seen.add(option_id)
        result.append(
            WardrobeOption(
                id=option_id,
                name=_text(row.get("name"), NAME_MAX) or option_id,
                values=values,
            )
        )
    return tuple(result)


def _parse_defaults(raw: dict, wardrobe: Sequence[WardrobeGroup]) -> dict[str, str]:
    defaults = raw.get("defaults")
    if not isinstance(defaults, dict):
        return {}
    saved = defaults.get("wardrobe")
    if not isinstance(saved, dict):
        return {}

    result: dict[str, str] = {}
    for group_id, option_id in saved.items():
        if not isinstance(group_id, str) or not isinstance(option_id, str):
            continue
        group = next((item for item in wardrobe if item.id == group_id), None)
        if group is not None and any(o.id == option_id for o in group.options):
            result[group_id] = option_id
    return result


def _entry_motion(raw: dict, motions: Sequence[ManifestMotion]) -> str | None:
    defaults = raw.get("defaults")
    if not isinstance(defaults, dict):
        return None
    entry = defaults.get("entryMotion")
    if not isinstance(entry, str):
        return None
    return entry if any(motion.id == entry for motion in motions) else None


def _stem(file_name: str) -> str:
    name = file_name.rsplit("/", 1)[-1]
    lowered = name.lower()
    if lowered.endswith(".motion3.json"):
        return name[: -len(".motion3.json")]
    return name.rsplit(".", 1)[0] if "." in name else name


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _positive(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number > 0 else None
