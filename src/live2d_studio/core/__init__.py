"""Headless model/document logic (no Qt imports).

Exports are resolved lazily so consumers such as the desktop pet can import
``live2d_studio.core.model3`` without pulling in the editor-only modules
(MOC3 patching, parameter editing, motion merging).
"""

from __future__ import annotations

from importlib import import_module

_MODULE_EXPORTS: dict[str, tuple[str, ...]] = {
    "backup": (
        "BackupFile",
        "delete_backups",
        "find_backups",
        "is_backup",
    ),
    "hit_areas": (
        "HitAreaBinding",
        "HitAreaError",
        "camel_to_snake",
        "group_for_action",
        "merge_bindings",
        "read_hit_areas",
        "save_hit_areas",
        "suggest_touch_bindings",
        "validate_bindings",
    ),
    "manifest": (
        "ManifestError",
        "ManifestPlan",
        "MotionRow",
        "load_manifest",
        "manifest_dict",
        "manifest_path",
        "plan_manifest",
        "write_manifest",
    ),
    "moc3_document": (
        "ArtMeshInfo",
        "CanvasInfo",
        "Moc3Document",
        "Moc3Error",
        "Moc3Header",
        "PartInfo",
        "PatchError",
        "UnsupportedMoc3Error",
        "read_header",
    ),
    "model3": (
        "ExpressionEntry",
        "MotionEntry",
        "Model3Error",
        "expression_entries",
        "motion_entries",
        "motion_groups",
        "read_model3",
        "set_motion_sound",
    ),
    "model_info": (
        "ModelInfo",
        "read_model_info",
    ),
    "motion3": (
        "Motion3",
        "Motion3Error",
        "dumps_motion3",
        "sample_motions",
    ),
    "params": (
        "ExpressionError",
        "ParameterInfo",
        "read_expression_kind",
        "read_expression_values",
        "read_parameter_names",
        "read_parameters",
        "register_expression",
        "relative_expression_ref",
        "save_expression",
        "unregister_expression",
        "update_expression_kind",
    ),
    "update": (
        "LATEST_RELEASE_API",
        "ReleaseInfo",
        "UpdateError",
        "is_newer",
        "parse_version",
        "release_from_json",
    ),
}

_EXPORTS: dict[str, str] = {
    name: module
    for module, names in _MODULE_EXPORTS.items()
    for name in names
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str):
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{module_name}", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
