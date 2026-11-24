"""Guards the memory boundary: the pet must never pull in the editor."""

from __future__ import annotations

import subprocess
import sys

BANNED_MODULES = (
    "live2d_studio.ui",
    "qfluentwidgets",
    "live2d_studio.core.moc3_document",
    "live2d_studio.core.params",
    "live2d_studio.core.motion3",
)

_CHECK = """
import sys
import live2d_studio.pet.app  # noqa: F401

banned = [name for name in {banned!r} if name in sys.modules]
if banned:
    print("unexpected imports: " + ", ".join(banned), file=sys.stderr)
    raise SystemExit(1)
""".format(banned=BANNED_MODULES)


def test_pet_entry_does_not_import_editor() -> None:
    # 子进程隔离，避免其它测试提前导入 ui 造成假失败
    result = subprocess.run(
        [sys.executable, "-c", _CHECK],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
