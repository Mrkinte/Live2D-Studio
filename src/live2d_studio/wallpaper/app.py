"""Live2D wallpaper application entry point."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

import live2d
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon, QSurfaceFormat
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from .. import ICON_PATH
from ..runtime.audio import MotionAudio
from . import autostart
from .config import WallpaperConfig, primary_device, update_monitor
from .controller import WallpaperController
from .log import setup_logging
from .monitor import enumerate_monitors
from .settings_window import WallpaperSettingsWindow
from .theme import DEFAULT_THEME, apply_theme
from .tray import WallpaperTray

logger = logging.getLogger(__name__)


def _set_primary_model(config, model: str) -> None:
    device = primary_device(enumerate_monitors())
    if device:
        update_monitor(config, device, model=model)


def _server_name() -> str:
    user = hashlib.sha1(
        (os.environ.get("USERNAME") or "user").encode("utf-8")
    ).hexdigest()[:10]
    return f"live2d-wallpaper-{user}"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="live2d-wallpaper",
        description="把 Live2D 模型渲染在桌面图标层之下的动态壁纸",
    )
    parser.add_argument(
        "--model",
        metavar="MODEL3_JSON",
        help="指定模型并应用到壁纸",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="启动设置窗口、截图后退出，用于自动化冒烟测试",
    )
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="由开机自启触发：仅驻留系统托盘，不显示设置窗口",
    )
    parser.add_argument(
        "--screenshot",
        metavar="PNG",
        help="与 --smoke 一起使用：退出前保存设置窗口截图",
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
    # 每个显示器的壁纸窗口各有一个 QOpenGLWidget，不共享上下文时 live2d 的
    # 纹理与投影状态会互相覆盖，模型会变成纯白或被错误缩放。
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    fmt = QSurfaceFormat()
    fmt.setAlphaBufferSize(8)
    fmt.setDepthBufferSize(0)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(0)
    fmt.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(fmt)


def _connect_running(payload: dict) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(_server_name())
    if not socket.waitForConnected(300):
        return False
    socket.write((json.dumps(payload) + "\n").encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    socket.waitForDisconnected(300)
    return True


def _handle_connection(connection, controller, settings) -> None:
    buffer = bytes(connection.readAll()).decode("utf-8", "replace")
    for line in buffer.splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        command = payload.get("command")
        if command == "show-settings":
            controller.show_settings()
        elif command == "apply-model":
            model = str(payload.get("model", "") or "")
            if model:
                _set_primary_model(controller.config, model)
                controller.config.save()
                controller.apply()
                settings.refresh_all_controls()
                controller.show_settings()
        elif command == "set-paused":
            paused = bool(payload.get("paused", False))
            if paused != controller.manual_paused:
                controller.toggle_pause()
        elif command == "exit":
            QApplication.quit()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    setup_logging()
    _configure_surface()
    try:
        live2d.init()
        if not args.verbose:
            try:
                live2d.enableLog(False)
            except Exception:
                pass
    except Exception as exc:  # pragma: no cover - native build dependent
        print(f"live2d.init() 失败：{exc}", file=sys.stderr)
        return 2

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Live2D Wallpaper")
    app.setOrganizationName("live2d-wallpaper")
    app.setQuitOnLastWindowClosed(False)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    icon = QIcon(str(ICON_PATH))
    app.setWindowIcon(icon)

    if not args.smoke:
        payload = {"command": "ping"}
        if args.model:
            payload = {
                "command": "apply-model",
                "model": str(Path(args.model).expanduser().resolve()),
            }
        elif not args.autostart:
            payload = {"command": "show-settings"}
        if _connect_running(payload):
            live2d.dispose()
            return 0

    config = WallpaperConfig()
    try:
        autostart.ensure_current()
    except (OSError, RuntimeError) as exc:
        logger.warning("校正开机自启项失败：%s", exc)
    apply_theme(str(config.get("appearance.theme", DEFAULT_THEME)))
    if args.model:
        _set_primary_model(config, str(Path(args.model).expanduser().resolve()))
        config.save()

    audio = MotionAudio(config, volume_key="interaction.volume")
    controller = WallpaperController(config, audio)
    settings = WallpaperSettingsWindow(config, controller, icon)
    tray = WallpaperTray(controller, settings, icon)

    server = QLocalServer(app)
    QLocalServer.removeServer(_server_name())
    if not server.listen(_server_name()):
        logger.warning("单实例服务启动失败：%s", server.errorString())
    else:
        server.newConnection.connect(
            lambda: _accept_connections(server, controller, settings)
        )

    controller.start()
    tray.show()
    if args.smoke or not args.autostart:
        settings.show()
        settings.raise_()

    if args.smoke:
        def finish() -> None:
            if args.screenshot:
                target = Path(args.screenshot).expanduser().resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                saved = settings.grab().save(str(target))
                print(f"screenshot: {target} ({'ok' if saved else 'failed'})")
            app.quit()

        QTimer.singleShot(max(500, int(args.timeout * 1000)), finish)

    try:
        app.exec()
    finally:
        server.close()
        tray.hide()
        controller.shutdown()
        try:
            live2d.dispose()
        except Exception:
            pass
    return 0


def _accept_connections(server: QLocalServer, controller, settings) -> None:
    while server.hasPendingConnections():
        connection = server.nextPendingConnection()
        connection.readyRead.connect(
            lambda c=connection: _handle_connection(c, controller, settings)
        )
        if connection.bytesAvailable():
            _handle_connection(connection, controller, settings)
        connection.disconnected.connect(connection.deleteLater)


if __name__ == "__main__":
    raise SystemExit(main())
