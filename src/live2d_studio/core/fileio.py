"""JSON reading, timestamped backups and atomic writes shared by model writers."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path


def read_json_object(
    path: str | Path,
    *,
    error_cls: type[Exception],
    label: str = "JSON",
) -> dict:
    target = Path(path).expanduser().resolve()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise error_cls(f"无法读取{label}：{target}") from exc
    except json.JSONDecodeError as exc:
        raise error_cls(f"{label}格式错误：{exc}") from exc
    if not isinstance(data, dict):
        raise error_cls(f"{label}根节点不是对象")
    return data


def read_json_optional(path: str | Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def next_backup_path(path: str | Path) -> Path:
    target = Path(path)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = target.with_name(f"{target.name}.bak-{stamp}")
    suffix = 1
    while candidate.exists():
        candidate = target.with_name(f"{target.name}.bak-{stamp}-{suffix}")
        suffix += 1
    return candidate


def create_backup(path: str | Path, *, error_cls: type[Exception]) -> Path:
    target = Path(path)
    backup = next_backup_path(target)
    try:
        shutil.copy2(target, backup)
    except OSError as exc:
        raise error_cls(f"无法创建备份：{backup}") from exc
    return backup


def write_text_atomic(
    path: str | Path,
    text: str,
    *,
    error_cls: type[Exception],
    label: str = "文件",
) -> None:
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise error_cls(f"无法创建输出目录：{target.parent}") from exc

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise error_cls(f"写入{label}失败：{exc}") from exc


def write_json_atomic(
    path: str | Path,
    data: dict,
    *,
    error_cls: type[Exception],
    label: str = "JSON",
    backup: bool = False,
) -> Path:
    target = Path(path)
    if backup and target.exists():
        create_backup(target, error_cls=error_cls)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_text_atomic(target, text, error_cls=error_cls, label=label)
    return target


def model_stem(path: str | Path) -> str:
    name = Path(path).name
    if name.lower().endswith(".model3.json"):
        return name[: -len(".model3.json")]
    return Path(name).stem


def motion_stem(file_name: str) -> str:
    name = Path(file_name).name
    lowered = name.lower()
    if lowered.endswith(".motion3.json"):
        return name[: -len(".motion3.json")]
    if lowered.endswith(".json"):
        return name[: -len(".json")]
    return Path(name).stem
