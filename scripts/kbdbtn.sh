#!/usr/bin/env bash
# waybar 的键盘按钮：显示/收起虚拟键盘。不带参数 = toggle，可传 show/hide/collapse/expand。
set -u
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
cmd=${1:-toggle}

python3 - "$cmd" <<'PY'
import json, os, socket, sys
cmd = sys.argv[1]
path = os.path.join(os.environ["XDG_RUNTIME_DIR"], "niri-tablet-keyboard.ctl")
try:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(2)
    s.connect(path)
    s.sendall((json.dumps({"cmd": cmd}) + "\n").encode())
    s.close()
    sys.exit(0)
except OSError as e:
    print(f"kbdbtn: {e}", file=sys.stderr)
    sys.exit(1)
PY
rc=$?

# 键盘没在跑：顺手把三件套拉起来
if [ "$rc" -ne 0 ] && [ "$cmd" = "toggle" ]; then
	setsid --fork bash "$HOME/.local/share/niri-tablet/scripts/run-keyboard.sh" >/tmp/runkb.log 2>&1
	echo "kbdbtn: started keyboard" >&2
fi
exit 0
