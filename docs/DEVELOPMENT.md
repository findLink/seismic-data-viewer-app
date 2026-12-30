# 开发与打包维护说明

独立的 NPY / NPZ 三维地震数据与标签查看器，当前版本 1.0.2。
本文件夹是查看器的唯一源码维护目录，可以独立移动、备份和放入私有 Git 仓库。
地震数据生成程序仍在同级 `../seisgen/`；查看器运行、测试和打包均不需要它。

## 目录与修改入口

| 位置 | 用途 |
| --- | --- |
| `scripts/view_napari.py` | 启动入口、数据和标签读取、数组校验 |
| `scripts/viewer_ui.py` | 界面、异步导入、切片方向、标签显示 |
| `scripts/viewer_help.py` | 中英文文案和悬停说明 |
| `scripts/viewer_brand.py` | 软件名称、版本、文件名 |
| `scripts/viewer_paths.py` | 源码和安装版的图标、许可证路径 |
| `scripts/viewer_runtime.py`、`viewer_release_runtime.py` | 两种启动方式的运行环境检查 |
| `scripts/release/` | 原生构建、DMG 布局、依赖审计、对应源码收集 |
| `release/assets/` | 应用图标、DMG 箭头背景及设计源文件 |
| `release/requirements.lock`、`release/wheelhouse/` | 原生版锁定依赖及经处理的构建输入 |
| `release/legal/`、`third_party/` | 原生版与源码启动版的许可、来源及审核记录 |
| `tests/` | 查看器和发行检查的测试；不包含生成算法测试 |
| `.github/workflows/native.yml` | 独立源码仓库的 Mac ARM64 / Windows x64 手动构建 |
| `dist/installers/1.0.2/` | 已有安装包与发布记录；重构没有重新发布二进制 |
| `docs/github/` | 公开下载仓库的文档和宣传图片 |
| `docs/migration/` | 本次迁移范围、验证与维护记录 |

保留 `scripts` 这个模块名和内部部分历史 `seisgen` 标识，以兼容现有运行环境、许可证据和用户设置。
这些标识不代表依赖生成程序。

## 使用与开发

普通使用直接安装 [公开 Releases](https://github.com/findLink/seismic-data-viewer-app/releases/latest) 的 DMG 或 Windows Setup。
支持独立导入数据和标签、NPZ 字段选择、切片滑块、三个方向、三维显示、中英文切换、悬停说明与标签编辑。
详见 `docs/USER-GUIDE.txt`。

源码双击入口为 `Open Viewer.command`（Mac）和 `Open Viewer.bat`（Windows），首次运行会联网准备环境。
此旧源码启动方式固定 PySide6 6.12.0，Mac 要求 macOS 26+；原生安装包和下面的开发环境固定 Qt 6.11.2，Mac 要求 macOS 15+。两套锁不要混用。

建议修改界面时使用与原生安装版一致的开发环境。在本目录执行：

```sh
uv python install 3.12.15
uv venv --python 3.12.15 out/release-build/venv
uv pip sync --python out/release-build/venv/bin/python --require-hashes release/requirements.lock
out/release-build/venv/bin/python -m scripts.view_napari
out/release-build/venv/bin/python -m unittest discover -s tests -q
```

Windows 将上述解释器路径换成 `out\release-build\venv\Scripts\python.exe`。
全部 GUI 测试需要有桌面显示环境。命令行数据检查例子（路径换成自己的数据目录）：

```sh
out/release-build/venv/bin/python -m scripts.view_napari /path/to/data-folder --check
```

可以打开任意位置的数据，不必把大体积数据复制到本项目。未选择过目录时，文件对话框从用户 Documents 开始；已保存的语言与最近目录继续使用。

## 构建与发布

Mac 详见 `release/BUILD-MACOS.md`，Windows 详见 `release/BUILD-WINDOWS.md`。
Mac 只维护 Apple Silicon 版本，Windows 只维护 x64 版本。
手动构建工作流直接使用仓库源码，不再依赖旧 `viewer-build-inputs.zip`。
CI 运行发行逻辑测试，桌面 GUI/GPU 验收仍按平台完成；现有签名与验收状态见安装包随附记录。

`python scripts/package_viewer.py` 生成精简的旧源码双击启动 ZIP，并校验其许可材料。
这个 ZIP 不含完整原生构建工程。要备份或迁移维护工程，应保留整个项目的源码、`release/`、`third_party/`、测试和文档；`out/`、`dist/`、虚拟环境均可不带。
全新机器运行 `python scripts/release/collect_sources.py` 可按已锁定的清单收集匹配第三方源码。
现有本机第三方源码缓存位于 `out/release-sources/`，可用同一脚本的 `--verify` 离线校验。

此应用源码保持私有。完整源码工程只上传私有仓库 [findLink/seismic-data-viewer](https://github.com/findLink/seismic-data-viewer)。
公开仓库 [findLink/seismic-data-viewer-app](https://github.com/findLink/seismic-data-viewer-app) 只放介绍、图片、安装包及依法提供的第三方材料。
请勿将本项目完整源码或精简源码启动 ZIP 上传公开仓库；第三方对应源码归档与应用源码 ZIP 是不同文件。
迁移没有更改依赖版本、版权条款或第三方许可证结论。


2026-10-16 清理后仅保留 dist/installers/1.0.2 下与公开 Release 一致的 8 个下载文件，发行审计报告转入 docs/release-records/1.0.2。历史安装包、冻结应用副本、重复上传包、旧审计环境和过期缓存均已清理。out/ 只保留当前开发环境和匹配第三方源码缓存。源码启动 ZIP 可按需生成，未预先保留。
