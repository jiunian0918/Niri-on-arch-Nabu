#!/bin/sh
# 电源菜单（触摸可点）。
# 再次点击电源按钮 = 收回（fuzzel 是独占键盘的浮层，点空白处不会自己消失）。
set -u

# 已经开着？关掉它（只认电源菜单那个 fuzzel 实例，别误杀别的）
pids=$(pgrep -x fuzzel 2>/dev/null)
if [ -n "$pids" ]; then
	for p in $pids; do
		if tr '\0' ' ' <"/proc/$p/cmdline" 2>/dev/null | grep -q 'Power'; then
			kill "$p" 2>/dev/null
			echo "[powermenu] closed"
			exit 0
		fi
	done
fi

choice=$(printf '取消\n睡眠（锁屏）\n重启\n关机\n注销' |
	fuzzel --dmenu --prompt='Power  ' --lines=5 --width=28 --anchor=center || true)

case "${choice:-}" in
	睡眠（锁屏）) ~/.local/share/niri-tablet/scripts/sleep.sh ;;
	重启) systemctl reboot ;;
	关机) systemctl poweroff ;;
	注销) niri msg action quit --skip-confirmation ;;
	*) exit 0 ;;
esac
