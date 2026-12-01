"""Read Cubism ``.exp3.json`` files for the manifest and the studio."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

KINDS = ("expression", "wardrobe")


@dataclass(frozen=True)
class ExpressionData:
    kind: str = ""
    values: dict[str, float] | None = None


def read_expression(path: str | Path, *, strict: bool = True) -> ExpressionData:
    """Return the binding kind and additive parameter values of an expression.

    ``strict`` mirrors the manifest rule: any multiply blend or malformed entry
    makes the expression unusable as a wardrobe option.  With ``strict=False``
    malformed entries are skipped, matching the studio preview.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ExpressionData()
    if not isinstance(data, dict):
        return ExpressionData()

    kind = ""
    meta = data.get("Meta")
    if isinstance(meta, dict) and meta.get("studioKind") in KINDS:
        kind = meta["studioKind"]

    parameters = data.get("Parameters")
    if not isinstance(parameters, list) or not parameters:
        return ExpressionData(kind=kind)

    values: dict[str, float] = {}
    for item in parameters:
        if not isinstance(item, dict):
            if strict:
                return ExpressionData(kind=kind)
            continue
        parameter_id = item.get("Id")
        if not isinstance(parameter_id, str) or not parameter_id.strip():
            if strict:
                return ExpressionData(kind=kind)
            continue
        if item.get("Blend", "Add") != "Add":
            if strict:
                return ExpressionData(kind=kind)
            continue
        try:
            number = float(item.get("Value"))
        except (TypeError, ValueError):
            if strict:
                return ExpressionData(kind=kind)
            continue
        parameter_id = parameter_id.strip()
        values[parameter_id] = values.get(parameter_id, 0.0) + number

    if values:
        return ExpressionData(kind=kind, values=values)
    return ExpressionData(kind=kind, values=None if strict else {})
