#!/bin/bash
# P5 中文端到端验证（设备上、niri 会话内）：
#   rimeshim + imbridge + keyboard.py → 点 nihao → 空格 → 应用里应出现「你好」
set -u
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-1}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export NIRI_SOCKET=${NIRI_SOCKET:-$(ls "$XDG_RUNTIME_DIR"/niri.wayland-*.sock 2>/dev/null | head -1)}
K=$HOME/.local/share/niri-tablet/osk
LOG=/tmp/test-chinese.log
: >"$LOG"
log() { printf '%s\n' "$*" | tee -a "$LOG"; }

cleanup() {
	pkill -x python3 2>/dev/null
	pkill -x imbridge 2>/dev/null
	pkill -x rimeshim 2>/dev/null
}
trap cleanup EXIT

pkill -x fcitx5 2>/dev/null && log "stopped fcitx5"
pkill -x python3 2>/dev/null; pkill -x imbridge 2>/dev/null; pkill -x rimeshim 2>/dev/null
rm -f "$XDG_RUNTIME_DIR/niri-tablet-rime.sock"
sleep 1

setsid "$K/rimeshim/rimeshim" >/tmp/rimeshim.log 2>&1 </dev/null &
python3 - "$XDG_RUNTIME_DIR/niri-tablet-rime.sock" <<'PY'
import socket, sys, time
for _ in range(90):
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(sys.argv[1]); s.close(); print("PASS: rimeshim ready"); break
    except OSError:
        time.sleep(1)
else:
    print("FAIL: rimeshim 未就绪"); sys.exit(1)
PY
[ $? -ne 0 ] && { tail -5 /tmp/rimeshim.log | tee -a "$LOG"; exit 1; }

setsid "$K/imbridge/imbridge" >/tmp/imbridge.log 2>&1 </dev/null &
sleep 2
setsid python3 "$K/keyboard.py" >/tmp/keyboard.log 2>&1 </dev/null &
sleep 4
setsid python3 "$K/testclient.py" >/tmp/tc.out 2>&1 </dev/null &
sleep 3
rm -f /tmp/testclient.log

python3 - "$XDG_RUNTIME_DIR/niri-tablet-keyboard.ctl" <<'PY' | tee -a "$LOG"
import json, socket, subprocess, sys, time
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sys.argv[1])
def send(o):
    s.sendall((json.dumps(o) + "\n").encode()); time.sleep(0.35)
for k in ("n", "i", "h", "a", "o"):
    send({"cmd": "tap", "key": k})
time.sleep(0.8)
tile = json.loads(subprocess.run(["niri", "msg", "--json", "focused-window"],
                                 capture_output=True, text=True).stdout)["layout"]["tile_size"]
print(f"拼音输入中：窗口高度 {round(tile[1])}（应明显小于 490）")
send({"cmd": "space"})
time.sleep(0.8)
s.close()
PY

log "--- testclient.log ---"
cat /tmp/testclient.log 2>/dev/null | tee -a "$LOG"
if grep -q "你好" /tmp/testclient.log 2>/dev/null; then
	log "PASS: 拼音 nihao + 空格 → 你好"
else
	log "FAIL: 没收到 你好"
	log "--- rimeshim ---"; tail -8 /tmp/rimeshim.log | tee -a "$LOG"
	log "--- keyboard ---"; tail -8 /tmp/keyboard.log | tee -a "$LOG"
fi
