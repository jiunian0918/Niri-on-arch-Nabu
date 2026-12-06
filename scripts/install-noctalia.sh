#!/usr/bin/env bash
# 安装预编译的 Noctalia 外壳（免编译）。
#
#   bash scripts/install-noctalia.sh              # 从最新 Release 拉取（默认走 gh-proxy）
#   TAG=v0.1.4 bash scripts/install-noctalia.sh   # 指定版本
#   bash scripts/install-noctalia.sh --build      # 自己编（约 55 分钟，ninja -j2）
#
# 产物 ~34 MB，放在 Release 而不是 git 仓库里。
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
TAG="${TAG:-latest}"
PROXY="${GH_PROXY:-https://gh-proxy.com/}"

if [ "${1:-}" = "--build" ]; then
	echo "本地编译 Noctalia（6 GB 机器建议先加 swap，见 docs/lowmem-build.md）"
	exec bash "$REPO/scripts/build.sh" noctalia
fi

arch=$(uname -m)
if [ "$arch" != "aarch64" ]; then
	echo "预编译产物只有 aarch64，本机是 $arch；请用 --build" >&2
	exit 1
fi

if [ "$TAG" = latest ]; then
	BASE="${PROXY}https://github.com/jiunian0918/Niri-on-arch-Nabu/releases/latest/download"
else
	BASE="${PROXY}https://github.com/jiunian0918/Niri-on-arch-Nabu/releases/download/${TAG}"
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo "从 $BASE 下载 Noctalia……"
curl -fL --retry 3 -o "$tmp/noctalia" "$BASE/noctalia"
curl -fL --retry 3 -o "$tmp/noctalia.sha256" "$BASE/noctalia.sha256" || true
if [ -s "$tmp/noctalia.sha256" ]; then
	(cd "$tmp" && sed 's/ .*//' noctalia.sha256 | sha256sum -c - >/dev/null) || {
		echo "sha256 校验失败，放弃安装" >&2; exit 1; }
	echo "sha256 ok"
fi

install -Dm755 "$tmp/noctalia" "$PREFIX/bin/noctalia"
echo "installed: $PREFIX/bin/noctalia"
"$PREFIX/bin/noctalia" --version 2>/dev/null || true
