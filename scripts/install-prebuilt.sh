#!/usr/bin/env bash
# 安装预编译的 C 组件（免编译）。用法：bash scripts/install-prebuilt.sh
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/.local/share/niri-tablet"
arch=$(uname -m)
if [ "$arch" != "aarch64" ]; then
	echo "预编译产物只有 aarch64，本机是 $arch；请用：bash scripts/build.sh c" >&2
	exit 1
fi
if [ ! -x "$REPO/prebuilt/imbridge" ] || [ ! -x "$REPO/prebuilt/rimeshim" ]; then
	echo "prebuilt/ 里没有产物（release 未附），改为本地编译一次……" >&2
	FORCE_BUILD=1 exec bash "$REPO/scripts/build.sh" c
fi
for c in imbridge rimeshim; do
	src="$REPO/prebuilt/$c"
	[ -x "$src" ] || { echo "缺少 $src（见 prebuilt/README.md）" >&2; exit 1; }
	install -m 755 "$src" "$DEST/osk/$c/$c"
	echo "installed: $DEST/osk/$c/$c"
done
