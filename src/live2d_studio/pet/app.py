"""Desktop pet application entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import live2d
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QIcon, QSurfaceFormat
from PySide6.QtWidgets import QApplication, QFileDialog

from .. import ICON_PATH
from .audio import MotionAudio
from .config import PetConfig
from .cursor import GlobalCursorTracker
from .scheduler import LineScheduler
from .tray import PetTray
from .window import PetWindow


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="live2d-pet",
        description="轻量 Live2D 桌宠：模型播放、点击交互、动作语音与台词气泡",
    )
    parser.add_argument(
        "--model",
        metavar="MODEL3_JSON",
        help="启动时打开的 .model3.json（缺省时读取配置或弹出选择框）",
    )
    parser.add_argument(
        "--screenshot",
        metavar="PNG",
        help="与 --smoke 一起使用：退出前保存窗口截图",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="启动、加载模型、截图后自动退出，用于自动化冒烟测试",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        help="--smoke 的等待秒数，默认 5 秒",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="显示 live2d-py 的详细加载日志",
    )
    return parser


def _configure_surface() -> None:
    fmt = QSurfaceFormat()
    fmt.setAlphaBufferSize(8)
    fmt.setDepthBufferSize(0)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(0)
    fmt.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(fmt)


def _resolve_model(args, config: PetConfig) -> Path | None:
    if args.model:
        return Path(args.model).expanduser().resolve()
    saved = config.get("model")
    if isinstance(saved, str) and saved.strip():
        path = Path(saved).expanduser()
        if path.is_file():
            return path.resolve()
    selected, _ = QFileDialog.getOpenFileName(
        None,
        "选择 Live2D 模型",
        str(Path.home()),
        "Live2D 模型 (*.model3.json);;所有文件 (*)",
    )
    if not selected:
        return None
    return Path(selected).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.smoke and not args.model:
        parser.error("--smoke 需要同时提供 --model")

    _configure_surface()
    try:
        live2d.init()
        if not args.verbose:
            try:
                live2d.enableLog(False)
            except Exception:
                pass
    except Exception as exc:  # pragma: no cover - depends on the native build
        print(f"live2d.init() 失败：{exc}", file=sys.stderr)
        return 2

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Live2D Pet")
    app.setOrganizationName("live2d-pet")
    app.setQuitOnLastWindowClosed(False)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    icon = QIcon(str(ICON_PATH))
    app.setWindowIcon(icon)

    config = PetConfig()
    model_path = _resolve_model(args, config)
    if model_path is None:
        print("未选择 Live2D 模型", file=sys.stderr)
        return 1
    config.set("model", str(model_path))
    config.save()

    exit_code = [0]

    audio = MotionAudio(config)
    window = PetWindow(config, model_path, audio)
    window.canvas.set_lipsync_source(audio.sample_lipsync)
    tracker = GlobalCursorTracker(window.canvas)
    scheduler = LineScheduler(window.lines, config)
    tray = PetTray(window, scheduler, tracker, config, icon)

    def run_line(line) -> None:
        if not window.play_line(line):
            scheduler.note_motion_finished()

    def on_load_failed(message: str) -> None:
        exit_code[0] = 2
        print(message, file=sys.stderr)

    scheduler.line_requested.connect(run_line)
    window.canvas.motion_finished.connect(lambda *_: scheduler.note_motion_finished())
    window.canvas.load_failed.connect(on_load_failed)
    window.model_changed.connect(lambda _path, lines: scheduler.set_lines(lines))
    window.context_menu_requested.connect(lambda pos: tray.contextMenu().popup(pos))

    tracker.set_enabled(bool(config.get("cursor_tracking", True)))
    window.show()
    window.raise_()
    if config.get("line.enabled", True):
        scheduler.start()
    tray.show()

    if args.smoke:
        def finish() -> None:
            if args.screenshot:
                target = Path(args.screenshot).expanduser().resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                saved = window.grab().save(str(target))
                print(f"screenshot: {target} ({'ok' if saved else 'failed'})")
            app.quit()

        QTimer.singleShot(max(500, int(args.timeout * 1000)), finish)

    try:
        app.exec()
    finally:
        scheduler.pause()
        tracker.stop()
        tray.hide()
        window.shutdown()
        try:
            live2d.dispose()
        except Exception:
            pass
    return exit_code[0]


if __name__ == "__main__":
    raise SystemExit(main())
