#!/bin/bash
# 低内存构建脚本（给 6 GB 的 nabu 用）
#
#   bash scripts/build.sh c          # 只编两个 C 组件（imbridge / rimeshim）
#   bash scripts/build.sh noctalia   # 编桌面外壳 Noctalia（真正吃内存的那个）
#   bash scripts/build.sh all
#
# 为什么要这个脚本：make / ninja 默认按 CPU 核数并行（nabu 有 8 核），
# Noctalia 是 C++ 模板大户（sdbus-cpp 一类的头文件），8 个编译进程同时展开
# 轻松吃掉 4–6 GB，6 GB 的机器会直接 OOM 把整机会话拖死。
# 这里统一把并行度压到 2，并给编译器加内存友好的参数。
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

JOBS=${BUILD_JOBS:-2}
export MAKEFLAGS="-j1"
export NINJAFLAGS="-j${JOBS}"
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-${JOBS}}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-${JOBS}}"
# 优化档位放低一点：arm64 开 -O2 的模板展开内存是 -O0 的两三倍
export CFLAGS="${CFLAGS:--O1 -pipe}"
export CXXFLAGS="${CXXFLAGS:--O1 -pipe}"

say() { echo "[build] $*"; }

report_mem() {
	avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
	say "可用内存 ${avail} MiB，并行度 ${JOBS}"
	if [ "${avail}" -lt 1500 ]; then
		say "⚠ 可用内存不足 1.5 GiB，建议先关掉浏览器，或者临时加个 swap："
		say "    sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile"
		say "    sudo mkswap /swapfile && sudo swapon /swapfile"
	fi
}

build_c() {
	if [ "${FORCE_BUILD:-0}" != "1" ] && [ -x prebuilt/imbridge ] && [ -x prebuilt/rimeshim ] && [ "$(uname -m)" = "aarch64" ]; then
		say "使用预编译产物（免编译）：prebuilt/imbridge、prebuilt/rimeshim"
		install -m 755 prebuilt/imbridge osk/imbridge/imbridge
		install -m 755 prebuilt/rimeshim osk/rimeshim/rimeshim
		say "✓ 产物：osk/imbridge/imbridge  osk/rimeshim/rimeshim"
		return 0
	fi
	say "编译 imbridge / rimeshim（-j1，两个文件，秒级完成；FORCE_BUILD=1 可强制重编）"
	make -C osk/imbridge -j1 || return 1
	make -C osk/rimeshim -j1 || return 1
	say "✓ 产物：osk/imbridge/imbridge  osk/rimeshim/rimeshim"
	say "  装到运行时目录：sudo ./scripts/deploy.sh osk（或部署清单里的 rsync）"
}

build_noctalia() {
	src=${NOCTALIA_SRC:-$HOME/src/noctalia}
	if [ ! -d "$src" ]; then
		say "✗ 找不到 Noctalia 源码目录 $src"
		say "  git clone https://github.com/noctalia-dev/noctalia-shell $src"
		return 1
	fi
	say "编译 Noctalia（ninja -j${JOBS}，可能需要 20–40 分钟）"
	( cd "$src" && just configure release && ninja -C build -j"${JOBS}" ) || return 1
	say "✓ 安装：cd $src && sudo ninja -C build install"
}

report_mem
case "${1:-all}" in
	c) build_c ;;
	noctalia) build_noctalia ;;
	all) build_c && build_noctalia ;;
	*) say "用法：$0 [c|noctalia|all]"; exit 2 ;;
esac
