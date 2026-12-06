#!/usr/bin/env bash
# 安装预编译的 C 组件（免编译）。
#
#   bash scripts/install-prebuilt.sh             # 用仓库里 prebuilt/ 的产物
#   bash scripts/install-prebuilt.sh --download  # 从 GitHub Release 拉取（默认走 gh-proxy 加速）
#
# 没有产物时自动回退到本地编译（scripts/build.sh c），不会把人卡住。
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/.local/share/niri-tablet"

if [ "${1:-}" = "--download" ]; then
	TAG="${TAG:-latest}"
	PROXY="${GH_PROXY:-https://gh-proxy.com/}"
	if [ "$TAG" = latest ]; then
		BASE="${PROXY}https://github.com/jiunian0918/Niri-on-arch-Nabu/releases/latest/download"
	else
		BASE="${PROXY}https://github.com/jiunian0918/Niri-on-arch-Nabu/releases/download/${TAG}"
	fi
	echo "从 $BASE 下载预编译组件……"
	for c in imbridge rimeshim; do
		curl -fL --retry 3 -o "$REPO/prebuilt/$c" "$BASE/$c"
		chmod +x "$REPO/prebuilt/$c"
	done
fi

arch=$(uname -m)
if [ "$arch" != "aarch64" ]; then
	echo "预编译产物只有 aarch64，本机是 $arch；请用：bash scripts/build.sh c" >&2
	exit 1
fi

if [ ! -x "$REPO/prebuilt/imbridge" ] || [ ! -x "$REPO/prebuilt/rimeshim" ]; then
	echo "prebuilt/ 里没有产物，改为本地编译一次……（见 prebuilt/README.md）" >&2
	FORCE_BUILD=1 exec bash "$REPO/scripts/build.sh" c
fi

for c in imbridge rimeshim; do
	install -m 755 "$REPO/prebuilt/$c" "$DEST/osk/$c/$c"
	echo "installed: $DEST/osk/$c/$c"
done
