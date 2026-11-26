#!/usr/bin/env bash
# 锁屏层开关：lock.sh [toggle|show|hide|unlock|status]
# 平板没有实体键盘，锁屏必须自己实现（gtklock 走 ext-session-lock-v1，锁屏时
# 我们的虚拟键盘拿不到输入会自锁死）。
set -u

CTL="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/niri-tablet-lock.ctl"
EXE="$HOME/.local/share/niri-tablet/lock/lock.py"
cmd="${1:-toggle}"

send() {
	python3 -E -S - "$1" <<'PY'
import os, socket, sys
p = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()),
                 "niri-tablet-lock.ctl")
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(1.5)
try:
    s.connect(p)
    s.sendall((sys.argv[1] + "\n").encode())
except OSError:
    sys.exit(1)
PY
}

case "$cmd" in
toggle) msg='{"cmd":"toggle"}' ;;
show)   msg='{"cmd":"show"}' ;;
hide)   msg='{"cmd":"hide"}' ;;
unlock) msg='{"cmd":"unlock"}' ;;
status) msg='{"cmd":"status"}' ;;
*) echo "usage: lock.sh [toggle|show|hide|unlock]" >&2; exit 2 ;;
esac

if [ -S "$CTL" ] && send "$msg"; then
	exit 0
fi

[ "$cmd" = "hide" ] || [ "$cmd" = "unlock" ] && exit 0

# 没在跑就冷启动（systemd 单元正常时不会走到这里）
setsid --fork python3 "$EXE" --hidden >/dev/null 2>&1
for _ in $(seq 1 60); do
	[ -S "$CTL" ] && break
	sleep 0.05
done
send '{"cmd":"show"}'
