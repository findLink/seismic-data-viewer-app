#!/bin/bash
# Finder launcher: no commands need to be entered by the user.
set -euo pipefail
seisgen_root="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$seisgen_root"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export QT_API=pyside6
printf '%s\n' 'Seismic Data Viewer / 地震数据查看器' 'Preparing the viewer. First launch needs internet.' '正在准备查看器；首次启动需要联网下载依赖。'
trap 'status=$?; if [ "$status" -ne 0 ]; then printf "\nStartup failed / 启动失败。请查看上方错误。\n"; read -r -p "Press Enter to close / 回车关闭" _reply; fi' EXIT
if ! command -v uv >/dev/null 2>&1; then
    seisgen_installer="$(mktemp -t seisgen-uv)"
    curl --fail --location --silent --show-error https://astral.sh/uv/install.sh -o "$seisgen_installer"
    UV_NO_MODIFY_PATH=1 UV_INSTALL_DIR="$HOME/.local/bin" /bin/sh "$seisgen_installer"
    rm -f "$seisgen_installer"
fi
uv run --exact --locked --python 3.12.15 "$seisgen_root/scripts/view_napari.py" "$@"
