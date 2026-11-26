#!/usr/bin/env bash
# Wi-Fi 面板开关（常驻进程版，同 launcher.sh）
# 用法：wifi.sh [toggle|show|hide|refresh]
set -u

if [ -f "$HOME/.config/niri-tablet/wifi.env" ]; then
	set -a
	. "$HOME/.config/niri-tablet/wifi.env"
	set +a
fi

CTL="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/niri-tablet-wifi.ctl"
EXE="$HOME/.local/share/niri-tablet/wifi/wifi.py"

send() {
	python3 -E -S - "$1" <<'PY'
import os, socket, sys
p = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()),
                 "niri-tablet-wifi.ctl")
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(1.5)
try:
    s.connect(p)
    s.sendall((sys.argv[1] + "\n").encode())
except OSError:
    sys.exit(1)
PY
}

cmd="${1:-toggle}"
case "$cmd" in
toggle)  msg='{"cmd":"toggle"}' ;;
show)    msg='{"cmd":"show"}' ;;
hide)    msg='{"cmd":"hide"}' ;;
refresh) msg='{"cmd":"refresh"}' ;;
*) echo "usage: wifi.sh [toggle|show|hide|refresh]" >&2; exit 2 ;;
esac

if [ -S "$CTL" ] && send "$msg"; then
	exit 0
fi

# 没在跑：冷启动（systemd 单元正常时不会走到这里）
setsid --fork python3 "$EXE" --hidden >/dev/null 2>&1
for _ in $(seq 1 60); do
	[ -S "$CTL" ] && break
	sleep 0.05
done
send '{"cmd":"show"}'
