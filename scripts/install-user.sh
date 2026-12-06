#!/usr/bin/env bash
# 把用户级配置补齐并启用用户单元（在平板上直接跑，不需要开发机）。
#   bash scripts/install-user.sh          # 只安装 + enable
#   bash scripts/install-user.sh --start  # 顺便在当前会话里启动
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$HOME/.local/share/niri-tablet"
CFG="$HOME/.config/niri-tablet"
START=0
[ "${1:-}" = "--start" ] && START=1

mkdir -p "$CFG" "$HOME/.config/systemd/user" "$HOME/.config/environment.d"

# 键盘尺寸（可改，改完 restart keyboard）
if [ ! -f "$CFG/keyboard.env" ]; then
	cp "$REPO/keyboard.env.example" "$CFG/keyboard.env"
	echo "写入 $CFG/keyboard.env（默认尺寸）"
fi

# 会话 env：用户单元靠它找到 Wayland socket
if ! grep -qs '^WAYLAND_DISPLAY=' "$CFG/session.env" 2>/dev/null; then
	wl=$(basename "$(ls /run/user/"$(id -u)"/wayland-[0-9] 2>/dev/null | head -1)" 2>/dev/null || true)
	printf 'WAYLAND_DISPLAY=%s\n' "${wl:-wayland-1}" >"$CFG/session.env"
	echo "写入 $CFG/session.env（WAYLAND_DISPLAY=${wl:-wayland-1}）"
fi

chmod +x "$DEST"/scripts/*.sh 2>/dev/null || true
chmod +x "$DEST"/osk/keyboard.py 2>/dev/null || true

UNITS="noctalia keyboard gestures rotate stylus swayidle shellwatch"
if [ ! -S "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/systemd/private" ]; then
	echo "没连上 systemd --user（不在图形会话里？）——配置已就位，登录后重跑本脚本即可启用单元"
	exit 0
fi
for u in $UNITS; do
	if [ -f "$HOME/.config/systemd/user/$u.service" ] || [ -f "$REPO/systemd/$u.service" ]; then
		systemctl --user enable "$u" >/dev/null 2>&1 && echo "enabled: $u" || echo "skip: $u"
	fi
done
systemctl --user daemon-reload

if [ "$START" = 1 ]; then
	for u in $UNITS; do
		systemctl --user restart "$u" >/dev/null 2>&1 || true
	done
	echo "已重启用户单元"
else
	echo "配置完成。重启会话（或 sudo reboot）后生效；当前会话可跑 bash scripts/install-user.sh --start"
fi
