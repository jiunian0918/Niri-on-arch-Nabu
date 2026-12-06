#!/usr/bin/env bash
# 常亮：caffeine.sh [on|off|toggle|status]
# on  = 停掉空闲链（swayidle.service），屏幕不再自动关/锁/睡；看视频、看文档时用
# off = 恢复空闲链
set -u
STATE="$HOME/.config/niri-tablet/caffeine"
mkdir -p "$(dirname "$STATE")"

case "${1:-toggle}" in
	on)
		: >"$STATE"
		systemctl --user stop swayidle.service 2>/dev/null
		echo on
		;;
	off)
		rm -f "$STATE"
		systemctl --user start swayidle.service 2>/dev/null
		echo off
		;;
	toggle)
		if [ -f "$STATE" ]; then exec "$0" off; else exec "$0" on; fi
		;;
	status)
		# 状态以文件为准；服务若被别的路径拉起则自动纠正
		if [ -f "$STATE" ] && systemctl --user is-active --quiet swayidle.service; then
			systemctl --user stop swayidle.service 2>/dev/null
		fi
		[ -f "$STATE" ] && echo on || echo off
		;;
	*) echo "用法: caffeine.sh [on|off|toggle|status]" >&2; exit 2 ;;
esac
