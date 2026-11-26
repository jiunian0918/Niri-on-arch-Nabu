#!/bin/sh
# 挂起前把用户会话里的锁屏层"显示出来"（它通常已经在常驻运行，只是隐藏着）。
# 不管是电源键、电源菜单还是 systemctl suspend 触发的挂起，都走这里。
# 装到 /usr/local/bin/nabu-lock-hook，由 nabu-lock-on-sleep.service 调用。
set -u
UID_USER="${NABU_UID:-1000}"
UNAME_=$(id -un "$UID_USER")
ACT="$1"
LOCK_SH="/home/$UNAME_/.local/share/niri-tablet/scripts/lock.sh"

[ "$ACT" = "pre" ] || exit 0

as_user() {
	/usr/bin/runuser -u "$UNAME_" -- \
		/usr/bin/env XDG_RUNTIME_DIR="/run/user/$UID_USER" \
		DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UID_USER/bus" \
		WAYLAND_DISPLAY=wayland-1 "$@"
}

# 1) 单元没跑就拉起来（常驻，隐藏）
as_user /bin/systemctl --user start niri-lock.service >/dev/null 2>&1 || true

# 2) 等控制 socket，再让它 show —— 关键：单元已在跑时 start 是空操作，
#    必须显式发 show，否则挂起前用户看到的是桌面而不是锁屏。
for _ in $(seq 1 40); do
	[ -S "/run/user/$UID_USER/niri-tablet-lock.ctl" ] && break
	sleep 0.05
done
as_user /bin/bash "$LOCK_SH" show >/dev/null 2>&1 || true

# 3) 给合成器一帧时间把遮罩画上去，避免"锁屏还没画就黑屏"
sleep 0.35
logger -t nabu-lock-hook "lock overlay shown before suspend"
exit 0
