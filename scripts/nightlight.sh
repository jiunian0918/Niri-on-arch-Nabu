#!/bin/bash
# 护眼模式（防蓝光）开关。
#
# 原理：niri 实现了 wlr-gamma-control-v1，gammastep 用它可以实时改色温。
#      gammastep 一退出 niri 就把 gamma 复位，所以「关」＝停服务。
#
# 用法：nightlight.sh on|off|toggle|status [色温]
#       色温默认 4200K；3500 更暖，5000 更淡
set -u
UNIT=nightlight.service
ENV_FILE="$HOME/.config/niri-tablet/nightlight.env"
TEMP="${2:-}"
running() { systemctl --user is-active --quiet "$UNIT"; }

start() {
	mkdir -p "$(dirname "$ENV_FILE")"
	if [ -n "$TEMP" ]; then
		echo "GAMMASTEP_TEMP=$TEMP" >"$ENV_FILE"
	fi
	systemctl --user start "$UNIT" || exit 1
	sleep 0.7
	running && echo on || { echo off; exit 1; }
}

case "${1:-toggle}" in
on) start ;;
off)
	systemctl --user stop "$UNIT"
	echo off
	;;
toggle)
	if running; then
		systemctl --user stop "$UNIT"
		echo off
	else
		start
	fi
	;;
status) running && echo on || echo off ;;
*)
	echo "用法: $0 on|off|toggle|status [色温]" >&2
	exit 2
	;;
esac
