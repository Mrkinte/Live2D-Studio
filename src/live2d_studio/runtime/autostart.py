"""Windows 开机自启：写入 HKCU 的 Run 项，注册表即唯一状态来源。"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import winreg
except ImportError:  # 非 Windows 平台
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SUPPORTED = winreg is not None


def read_command(value_name: str) -> str | None:
    """返回启动项里保存的命令，不存在时返回 ``None``。"""
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _type = winreg.QueryValueEx(key, value_name)
    except OSError:
        return None
    text = str(value).strip()
    return text or None


def _split_command(command: str) -> tuple[str, list[str]]:
    """把启动命令拆成程序路径与参数。"""
    stripped = command.strip()
    if not stripped:
        return "", []
    if stripped.startswith('"'):
        end = stripped.find('"', 1)
        if end == -1:
            return "", []
        return stripped[1:end], stripped[end + 1:].split()
    parts = stripped.split(None, 1)
    if len(parts) == 1:
        return parts[0], []
    return parts[0], parts[1].split()


def command_problem(command: str | None, module: str) -> str | None:
    """返回启动命令失效的原因；命令可用时返回 ``None``。"""
    if not command:
        return "启动项不存在"
    program, args = _split_command(command)
    if not program:
        return "启动项格式不正确"
    if not Path(program).is_file():
        return f"启动程序不存在：{program}"
    if "-m" in args:
        index = args.index("-m")
        if index + 1 >= len(args) or args[index + 1] != module:
            return f"启动项未指向 {module}"
    return None


def is_enabled(value_name: str, module: str) -> bool:
    return command_problem(read_command(value_name), module) is None


def set_enabled(
    value_name: str, enabled: bool, command: str, module: str = ""
) -> None:
    """写入或删除启动项，并在操作后回读校验。"""
    if winreg is None:
        raise RuntimeError("开机自启仅支持 Windows")
    if enabled:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command)
        stored = read_command(value_name)
        if stored != command.strip():
            raise RuntimeError(
                f"启动项写入校验失败：期望「{command.strip()}」，"
                f"实际「{stored or '空'}」"
            )
        if module:
            problem = command_problem(stored, module)
            if problem:
                raise RuntimeError(f"启动项写入校验失败：{problem}")
        return

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        try:
            winreg.DeleteValue(key, value_name)
        except FileNotFoundError:
            pass
    if read_command(value_name) is not None:
        raise RuntimeError("启动项关闭校验失败：注册表值仍然存在")


def command_for(module: str, extra_args: tuple[str, ...] = ()) -> str:
    """启动命令：打包后直接用 exe，开发环境走模块入口。"""
    suffix = "".join(f" {arg}" for arg in extra_args)
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"{suffix}'
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else python
    return f'"{runner}" -m {module}{suffix}'


class AutostartEntry:
    """One program's HKCU Run entry."""

    def __init__(
        self, value_name: str, module: str, extra_args: tuple[str, ...] = ()
    ) -> None:
        self.value_name = value_name
        self.module = module
        self.extra_args = extra_args

    @property
    def supported(self) -> bool:
        return SUPPORTED

    def is_enabled(self) -> bool:
        return is_enabled(self.value_name, self.module)

    def set_enabled(self, enabled: bool) -> None:
        set_enabled(self.value_name, enabled, self.command(), self.module)

    def command(self) -> str:
        return command_for(self.module, self.extra_args)
