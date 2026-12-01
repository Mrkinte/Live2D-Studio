"""Import-boundary checks for the core, runtime and studio layers."""

from __future__ import annotations

import subprocess
import sys

_CHECK = """
import sys
import {imports}

banned = [name for name in {banned!r} if name in sys.modules]
if banned:
    print("unexpected imports: " + ", ".join(banned), file=sys.stderr)
    raise SystemExit(1)
"""


def _assert_no_imports(imports: str, banned: tuple[str, ...]) -> None:
    code = _CHECK.format(imports=imports, banned=banned)
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr


def test_core_is_qt_free() -> None:
    _assert_no_imports(
        "live2d_studio.core.atlas_manifest, live2d_studio.core.hit_areas, "
        "live2d_studio.core.manifest, live2d_studio.core.model3, "
        "live2d_studio.core.update",
        (
            "PySide6",
            "qfluentwidgets",
            "live2d_studio.runtime",
            "live2d_studio.studio",
            "live2d_studio.pet",
            "live2d_studio.wallpaper",
        ),
    )


def test_wallpaper_does_not_import_studio_or_pet() -> None:
    _assert_no_imports(
        "live2d_studio.wallpaper.app",
        ("live2d_studio.studio", "live2d_studio.pet"),
    )


def test_studio_does_not_import_pet_or_wallpaper() -> None:
    _assert_no_imports(
        "live2d_studio.studio.app",
        ("live2d_studio.pet", "live2d_studio.wallpaper"),
    )
