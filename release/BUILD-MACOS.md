# Mac 安装与验证

原生安装版要求 macOS 15.0 或更高版本。仅支持 Apple Silicon（M 系列），不再生成 Intel 安装包；以随附的 RELEASE-STATUS.json 与最终原生文件清单为准。

普通使用：双击 DMG，把 地震数据查看器.app 拖入 Applications，再双击应用，分别导入 NPY/NPZ 数据、标签，或选择包含 seis.npz / seis.npy 的数据文件夹。无需 Python、终端或联网安装依赖。

本机构建是 ad-hoc 签名，尚无 Developer ID 签名或 Apple 公证。对外分发需同时提供对应第三方源码包和声明；正式发行者身份与条款仍由发行者确认。

在项目根目录构建：

```sh
uv python install 3.12.15
uv venv --python 3.12.15 out/release-build/venv
uv pip sync --python out/release-build/venv/bin/python --require-hashes release/requirements.lock
uv venv --python 3.12.15 out/release-build/dmg-tools
uv pip sync --python out/release-build/dmg-tools/bin/python --require-hashes release/dmg-requirements.lock
out/release-build/venv/bin/python scripts/release/collect_sources.py
out/release-build/venv/bin/python scripts/release/build.py
```

需要 uv 0.12.23、Apple Command Line Tools（含 codesign、otool、lipo）及系统 hdiutil。构建需要联网，生成的应用可离线使用。

LGPL 对应源码、重建及动态库/Python 模块替换方法见 release/legal/SOURCE-BUILD-INSTRUCTIONS.txt 和 THIRD-PARTY-LIBRARY-REPLACEMENT.txt；保留这些材料与安装包一起分发。

新版名称为地震数据查看器 / Seismic Data Viewer。DMG 由独立 dmg-tools 环境生成，固定左侧应用、右侧 Applications、箭头背景及图标位置；打包工具不进入查看器运行环境。矢量图标和背景位于 release/assets。
