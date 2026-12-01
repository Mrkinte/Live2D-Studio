# Live2D Studio

编辑 Live2D MOC3 的桌面工具，支持动作合并（按帧采样）、参数默认值修改、点击绑定等功能。

## 文档

- [Live2D Studio](https://mrkinte.github.io/Live2D-Studio-Docs/)

- [Atlas - 个人NAS导航页](https://mrkinte.github.io/Atlas-Docs/docs/introduction.html)

## 功能

- 设置 Part / ArtMesh 可见性
- 修改 MOC3 参数默认值
- 播放 motion3、绑定声音、按顺序合并并重采样为线性关键帧动作
- 映射`HitAreas`到动作组
- 把参数组合导出为 `.exp3.json`，自动登记到 `model3.json`
- 导出或导入 [Atlas](https://github.com/mrkinte/Atlas) 所需描述文件 `<model>.live2d.json`，配置动作别名、表情、换装组、气泡台词等

## 环境要求

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- 支持 Windows

## 安装与运行

```bash
uv sync

# 编辑器
uv run live2d-studio

# 桌宠
uv run live2d-pet

# 动态壁纸
uv run live2d-wallpaper
```

## 配置文件

配置保存在用户配置目录，首次运行会自动创建：

- Windows：`%APPDATA%\live2d-studio\config.json`

```json
{
  "version": 1,
  "appearance": {
    "theme": "dark"
  }
}
```

## 项目结构

```text
src/live2d_studio/
  __init__.py       # 版本与图标路径
  config.py         # JSON 配置读写（三个应用共享）
  core/             # 无 Qt 的共享逻辑：model3.json、Atlas 清单、HitAreas、Release 元数据
  runtime/          # 三个应用共享的 Qt 组件：画布、音频、自启、模型元数据、更新检查
  studio/           # 编辑器：入口、命令参数、ui/ 与 Studio 专属 domain/
  pet/              # 桌面桌宠
  wallpaper/        # 桌面动态壁纸
tests/              # pytest 测试
assets/             # 发布图标
src/live2d_studio/assets/  # 运行时图标
script/release.py   # 版本与打包入口
live2d-studio.spec  # PyInstaller 配置
.github/workflows/release.yml  # 标签触发的 Windows 发布流水线
```
