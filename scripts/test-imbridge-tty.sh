#!/bin/bash
# 在 nabu 的真机 niri（TTY/DRM，非嵌套）里验证 imbridge 全链路。
# 需要 sudo；会临时停止 gdm，脚本结束/崩溃时自动恢复（含 240s 看门狗兜底）。
#
#   ssh user@nabu 'bash ~/.local/share/niri-tablet/scripts/test-imbridge-tty.sh'
set -u

RT=/run/user/$(id -u)
OSK=$HOME/.local/share/niri-tablet/osk
BRIDGE=$OSK/imbridge/imbridge
CLIENT=$OSK/testclient.py
LOG=/tmp/imbridge-tty.log
: >"$LOG"
log() { printf '%s\n' "$*" | tee -a "$LOG"; }

PASS="${PASS:?请设置 PASS 环境变量}"
printf '#!/bin/sh\necho %s\n' "$PASS" >/tmp/.ap; chmod 700 /tmp/.ap
export SUDO_ASKPASS=/tmp/.ap

restore() {
	[ -n "${BR_PID:-}" ] && kill "$BR_PID" 2>/dev/null
	[ -n "${CL_PID:-}" ] && kill "$CL_PID" 2>/dev/null
	[ -n "${NIRI_PID:-}" ] && kill "$NIRI_PID" 2>/dev/null
	sudo -A systemctl stop restore-gdm.timer 2>/dev/null
	sudo -A systemctl reset-failed restore-gdm.service 2>/dev/null
	sudo -A systemctl start gdm 2>&1 | tee -a "$LOG"
	log "gdm: $(systemctl is-active gdm)"
	rm -f /tmp/.ap
}
trap restore EXIT

# 看门狗：就算本脚本被杀，240 秒后也会把 gdm 拉回来
sudo -A systemd-run --on-active=240 --unit=restore-gdm systemctl start gdm >/dev/null 2>&1
log "watchdog armed (240s)"

# 清掉之前测试残留的 niri 与 socket，避免误判
pkill -9 -x niri 2>/dev/null
rm -f "$RT"/wayland-1 "$RT"/wayland-1.lock "$RT"/niri.wayland-*.sock
sudo -A systemctl stop gdm 2>&1 | tail -1
sleep 2
log "gdm stopped: $(systemctl is-active gdm)"

# 真机 niri（seatd/DRM）
sudo -A -u "$USER" env LIBSEAT_BACKEND=seatd XDG_RUNTIME_DIR="$RT" \
	setsid /usr/bin/niri >/tmp/tty-niri.log 2>&1 &
NIRI_PID=$!
for _ in $(seq 1 60); do
	SOCK=$(ls -t "$RT"/niri.wayland-[0-9]*.sock 2>/dev/null | head -1)
	[ -n "$SOCK" ] && break
	sleep 0.25
done
[ -z "${SOCK:-}" ] && { log "FAIL: niri 未启动"; sed 's/\x1b\[[0-9;]*m//g' /tmp/tty-niri.log | tail -10 | tee -a "$LOG"; exit 1; }
WD=$(basename "$SOCK" .sock | sed -E 's/^niri\.(wayland-[0-9]+)\..*/\1/')
log "niri up: $WD (ipc $SOCK)"
sleep 2

# imbridge（先于客户端）
WAYLAND_DISPLAY=$WD setsid "$BRIDGE" >/tmp/imbridge.log 2>&1 &
BR_PID=$!
for _ in $(seq 1 40); do
	[ -S "$RT/niri-tablet-imbridge.sock" ] && break
	sleep 0.2
done
[ -S "$RT/niri-tablet-imbridge.sock" ] || { log "FAIL: imbridge socket 未出现"; tail -10 /tmp/imbridge.log | tee -a "$LOG"; exit 1; }
log "imbridge ready: $(grep -c ready /tmp/imbridge.log) 行就绪"

# 测试客户端
rm -f /tmp/testclient.log
WAYLAND_DISPLAY=$WD setsid python3 "$CLIENT" >/tmp/testclient.out 2>&1 &
CL_PID=$!
sleep 2.5
grep -q activate /tmp/imbridge.log && log "PASS: 收到 activate" || log "WARN: 无 activate"

python3 - "$RT/niri-tablet-imbridge.sock" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.connect(sys.argv[1])
for msg in ('{"cmd":"ping"}', '{"cmd":"commit","text":"你好"}', '{"cmd":"commit","text":"世界"}'):
    s.sendall((msg + "\n").encode()); time.sleep(0.4)
s.close()
PY
sleep 0.5

log "--- testclient.log ---"
cat /tmp/testclient.log 2>/dev/null | tee -a "$LOG"
if grep -q "你好" /tmp/testclient.log 2>/dev/null; then
	log "PASS: 应用收到了中文输入"
else
	log "FAIL: 应用没有收到文本"
	log "--- imbridge.log ---"; tail -20 /tmp/imbridge.log | tee -a "$LOG"
	log "--- testclient.out ---"; tail -20 /tmp/testclient.out | tee -a "$LOG"
	log "--- niri.log ---"; sed 's/\x1b\[[0-9;]*m//g' /tmp/tty-niri.log | tail -15 | tee -a "$LOG"
fi
