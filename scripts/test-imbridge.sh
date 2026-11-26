#!/bin/bash
# 在 nabu 上做 imbridge 端到端验证：
#   嵌套 niri → testclient(GTK4 Entry) 获得焦点 → imbridge 收到 activate
#   → 向 socket 发 commit → 检查 Entry 里是否出现文本
#
# 用法：在设备上直接执行（需要有可用的 WAYLAND_DISPLAY 宿主会话，如 GNOME）
#   ./test-imbridge.sh
set -u

RT=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
OSK_DIR=$HOME/.local/share/niri-tablet/osk
BRIDGE=$OSK_DIR/imbridge/imbridge
CLIENT=$OSK_DIR/testclient.py
LOG=/tmp/imbridge-test.log
: >"$LOG"

log() { printf '%s\n' "$*" | tee -a "$LOG"; }

cleanup() {
	[ -n "${BR_PID:-}" ] && kill "$BR_PID" 2>/dev/null
	[ -n "${CL_PID:-}" ] && kill "$CL_PID" 2>/dev/null
	[ -n "${NIRI_PID:-}" ] && kill "$NIRI_PID" 2>/dev/null
}
trap cleanup EXIT

HOST_DISPLAY=${WAYLAND_DISPLAY:-}
if [ -z "$HOST_DISPLAY" ]; then
	HOST_DISPLAY=$(ls "$RT" | grep -E '^wayland-[0-9]+$' | head -1)
fi
log "host display: $HOST_DISPLAY"

# 1. 起嵌套 niri
WAYLAND_DISPLAY=$HOST_DISPLAY setsid niri >/tmp/nested-niri.log 2>&1 &
NIRI_PID=$!
for _ in $(seq 1 50); do
	NIRI_SOCK=$(ls -t "$RT"/niri.wayland-[0-9]*.sock 2>/dev/null | head -1)
	[ -n "$NIRI_SOCK" ] && break
	sleep 0.2
done
[ -z "${NIRI_SOCK:-}" ] && { log "FAIL: niri 未启动"; tail -5 /tmp/nested-niri.log; exit 1; }
NIRI_DISPLAY=$(basename "$NIRI_SOCK" .sock | sed -E 's/^niri\.(wayland-[0-9]+)\..*/\1/')
log "nested niri: $NIRI_DISPLAY (pid $NIRI_PID)"
sleep 1

# 2. 起 imbridge（必须在客户端获得焦点之前）
WAYLAND_DISPLAY=$NIRI_DISPLAY setsid "$BRIDGE" >/tmp/imbridge.log 2>&1 &
BR_PID=$!
for _ in $(seq 1 30); do
	[ -S "$RT/niri-tablet-imbridge.sock" ] && break
	sleep 0.2
done
[ -S "$RT/niri-tablet-imbridge.sock" ] || { log "FAIL: imbridge socket 未出现"; tail -5 /tmp/imbridge.log; exit 1; }
log "imbridge ready"

# 3. 起测试客户端（自动获得焦点 → IM activate）
rm -f /tmp/testclient.log
WAYLAND_DISPLAY=$NIRI_DISPLAY XDG_RUNTIME_DIR=$RT setsid python3 "$CLIENT" >/tmp/testclient.out 2>&1 &
CL_PID=$!
sleep 2

if grep -q activate /tmp/imbridge.log; then
	log "PASS: imbridge 收到 activate"
else
	log "WARN: 未见 activate（客户端可能未获得焦点）"
fi

# 4. 通过 socket 提交中文
python3 - "$RT/niri-tablet-imbridge.sock" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sys.argv[1])
s.sendall('{"cmd":"ping"}\n'.encode())
time.sleep(0.2)
s.sendall('{"cmd":"commit","text":"你好"}\n'.encode())
time.sleep(0.5)
s.sendall('{"cmd":"commit","text":" world"}\n'.encode())
time.sleep(0.5)
s.close()
PY

sleep 0.5
echo "--- testclient.log ---" | tee -a "$LOG"
cat /tmp/testclient.log 2>/dev/null | tee -a "$LOG"
if grep -q "你好" /tmp/testclient.log 2>/dev/null; then
	log "PASS: 应用收到中文文本"
else
	log "FAIL: 应用未收到文本"; log "--- imbridge.log ---"; tail -20 /tmp/imbridge.log | tee -a "$LOG"
	log "--- testclient.out ---"; tail -20 /tmp/testclient.out | tee -a "$LOG"
fi
