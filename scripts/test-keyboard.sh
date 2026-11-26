#!/bin/bash
# P4 键盘端到端验证（在设备上、niri 会话内跑）：
#   imbridge → keyboard.py → 通过控制 socket 模拟点键 → 检查 GTK4 测试客户端收到文本
#
#   ssh nabu 'bash ~/.local/share/niri-tablet/scripts/test-keyboard.sh'
set -u
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-1}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export NIRI_SOCKET=${NIRI_SOCKET:-$(ls "$XDG_RUNTIME_DIR"/niri.wayland-*.sock 2>/dev/null | head -1)}
K=$HOME/.local/share/niri-tablet/osk
LOG=/tmp/test-keyboard.log
: >"$LOG"
log() { printf '%s\n' "$*" | tee -a "$LOG"; }

cleanup() {
	pkill -x python3 2>/dev/null
	pkill -x imbridge 2>/dev/null
}
trap cleanup EXIT

# fcitx5 会抢 input-method-v2 槽位，测试期间必须让开
pkill -x fcitx5 2>/dev/null && log "stopped fcitx5"
pkill -x python3 2>/dev/null; pkill -x imbridge 2>/dev/null; sleep 1

setsid "$K/imbridge/imbridge" >/tmp/imbridge.log 2>&1 </dev/null &
sleep 2
grep -q ready /tmp/imbridge.log || { log "FAIL: imbridge 未就绪"; tail -5 /tmp/imbridge.log | tee -a "$LOG"; exit 1; }
log "imbridge ready"

setsid python3 "$K/testclient.py" >/tmp/tc.out 2>&1 </dev/null &
sleep 2
rm -f /tmp/testclient.log
setsid python3 "$K/keyboard.py" >/tmp/keyboard.log 2>&1 </dev/null &
sleep 3

# 键盘是否作为 layer surface 出现 + 是否让出空间
if niri msg layers | grep -q niri-tablet-keyboard; then
	log "PASS: keyboard 出现在 layer 上"
else
	log "FAIL: 没有 keyboard layer surface"; tail -5 /tmp/keyboard.log | tee -a "$LOG"
fi
TILE_H=$(niri msg --json focused-window | python3 -c 'import json,sys; print(round(json.load(sys.stdin)["layout"]["tile_size"][1]))' 2>/dev/null)
log "焦点窗口高度: ${TILE_H:-?}（键盘占 300，应明显小于 784）"

# 通过控制 socket 点键
python3 - "$XDG_RUNTIME_DIR/niri-tablet-keyboard.ctl" <<'PY'
import json, socket, sys, time
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sys.argv[1])
for k in ("n", "i", "h", "a", "o", "A", "!", "1"):
    s.sendall((json.dumps({"cmd": "tap", "key": k}) + "\n").encode())
    time.sleep(0.2)
s.close()
PY
sleep 1

log "--- testclient.log ---"
cat /tmp/testclient.log 2>/dev/null | tee -a "$LOG"
EXPECT="nihaoA!1"
if tail -1 /tmp/testclient.log 2>/dev/null | grep -q "$EXPECT"; then
	log "PASS: 依次点键得到 $EXPECT"
else
	log "FAIL: 期望 $EXPECT"
	log "--- imbridge ---"; tail -10 /tmp/imbridge.log | tee -a "$LOG"
	log "--- keyboard ---"; tail -10 /tmp/keyboard.log | tee -a "$LOG"
fi
