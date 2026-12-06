#!/bin/bash
# noctalia 看门狗：在 suspend/resume 之后 noctalia 偶尔会「进程活着但 IPC 不响应」，
# 表现为顶栏点不动。这里每 45 秒探一次它的 IPC，连续 2 次失败就重启它。
set -u
NC="$HOME/.local/bin/noctalia"
INTERVAL=${SHELLWATCH_INTERVAL:-45}
FAILS=0
LIMIT=2

ping_shell() {
	local out
	out=$("$NC" msg brightness-list-backlight-devices 2>&1)
	case "$out" in
	*"not running"*|*"Connection refused"*|*"No such file"*) return 1 ;;
	esac
	# 活着时至少会回一行设备名或空；超时（124）也算死
	[ $? -eq 124 ] && return 1
	return 0
}

while true; do
	if ping_shell; then
		FAILS=0
	else
		FAILS=$((FAILS + 1))
		echo "[shellwatch] IPC 无响应（$FAILS/$LIMIT）" >&2
		if [ "$FAILS" -ge "$LIMIT" ]; then
			echo "[shellwatch] 重启 noctalia" >&2
			systemctl --user restart noctalia.service
			FAILS=0
			sleep 8
		fi
	fi
	sleep "$INTERVAL"
done
