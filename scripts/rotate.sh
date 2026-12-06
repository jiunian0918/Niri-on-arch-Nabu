#!/bin/bash
# 自动旋转开关：控制 systemd 用户单元 rotate.service。
# 用法：rotate.sh on|off|toggle|status
#   锁定旋转（off）后屏幕停在当前方向，躺着看视频时用。
set -u
UNIT=rotate.service
running() { systemctl --user is-active --quiet "$UNIT"; }

case "${1:-toggle}" in
on)
	systemctl --user start "$UNIT" || exit 1
	sleep 0.5
	running && echo on || { echo off; exit 1; }
	;;
off)
	systemctl --user stop "$UNIT"
	echo off
	;;
toggle)
	if running; then
		systemctl --user stop "$UNIT"
		echo off
	else
		systemctl --user start "$UNIT"
		sleep 0.5
		running && echo on || echo off
	fi
	;;
status) running && echo on || echo off ;;
*)
	echo "用法: $0 on|off|toggle|status" >&2
	exit 2
	;;
esac
