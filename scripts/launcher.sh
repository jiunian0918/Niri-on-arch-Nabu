#!/usr/bin/env bash
# 启动器开关（常驻进程版）
#
# 进程常驻（systemd 用户单元 launcher.service 在会话启动时就拉起，窗口是隐藏的），
# 点 waybar 的「应用」只是往控制 socket 发一条 toggle —— 没有 Python 冷启动、没有
# GTK 初始化、没有应用列表扫描，所以是"立刻出现"而不是"卡一下再出现"。
# socket 不在（进程没了）才兜底冷启动一次。
set -u

# 可选：~/.config/niri-tablet/launcher.env 里写 LAUNCHER_SIZE_W=0.42 之类
if [ -f "$HOME/.config/niri-tablet/launcher.env" ]; then
	set -a
	. "$HOME/.config/niri-tablet/launcher.env"
	set +a
fi

CTL="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/niri-tablet-launcher.ctl"
EXE="$HOME/.local/share/niri-tablet/launcher/launcher.py"

send() {
	python3 -E -S - "$1" <<'PY'
import os, socket, sys
p = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()),
                 "niri-tablet-launcher.ctl")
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
[ "$cmd" = "toggle" ] && cmd='{"cmd":"toggle"}'
[ "$cmd" = "show" ] && cmd='{"cmd":"show"}'
[ "$cmd" = "hide" ] && cmd='{"cmd":"hide"}'

if [ -S "$CTL" ] && send "$cmd"; then
	exit 0
fi

# 没在跑：以隐藏状态拉起来，等 socket 出现后再显示
setsid --fork python3 "$EXE" --hidden >/dev/null 2>&1
for _ in $(seq 1 60); do
	[ -S "$CTL" ] && break
	sleep 0.05
done
send '{"cmd":"show"}'
