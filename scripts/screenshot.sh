#!/usr/bin/env bash
# 截屏：screenshot.sh [full|window|region]
# full   立刻把整屏存到 ~/Pictures/Screenshots（走 niri 的 screenshot-path）
# window 截当前窗口
# region 进入框选模式（手指拖一个矩形）
set -u
export NIRI_SOCKET="${NIRI_SOCKET:-$(ls /run/user/$(id -u)/niri.wayland-*.sock 2>/dev/null | head -1)}"
case "${1:-full}" in
	full) niri msg action screenshot-screen ;;
	window) niri msg action screenshot-window ;;
	region) niri msg action screenshot ;;
	*) echo "用法: screenshot.sh [full|window|region]" >&2; exit 2 ;;
esac
