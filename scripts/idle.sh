#!/bin/bash
# 空闲链：关屏 → 锁屏 → 挂起。由 swayidle.service 调用。
# 阈值可在 ~/.config/niri-tablet/idle.env 里覆盖（单位秒）：
#   IDLE_SCREEN_OFF=240   IDLE_LOCK=600   IDLE_SUSPEND=840
#   IDLE_SUSPEND=0 表示「永不自动挂起」（只在短按电源键时挂起）
set -u
ENVF="$HOME/.config/niri-tablet/idle.env"
# shellcheck disable=SC1090
[ -f "$ENVF" ] && . "$ENVF"

SCREEN_OFF="${IDLE_SCREEN_OFF:-240}"
LOCK_AT="${IDLE_LOCK:-600}"
SUSPEND_AT="${IDLE_SUSPEND:-840}"
DIR="$HOME/.local/share/niri-tablet/scripts"

# 时间必须递增，否则 swayidle 会按给出的顺序各触发一次（配置写错时容易秒睡）
if [ "$SUSPEND_AT" -gt 0 ] && { [ "$LOCK_AT" -le "$SCREEN_OFF" ] || [ "$SUSPEND_AT" -le "$LOCK_AT" ]; } ; then
	echo "[idle] 阈值必须 screen<lock<suspend，改回默认 240/600/840" >&2
	SCREEN_OFF=240 LOCK_AT=600 SUSPEND_AT=840
fi

# 自动挂起可关：IDLE_SUSPEND=0 → 只关屏（挂起只由电源键触发）
if [ "$SUSPEND_AT" -le 0 ]; then
	echo "[idle] screen_off=${SCREEN_OFF}s lock=${LOCK_AT}s suspend=off" >&2
	exec /usr/bin/swayidle -w \
		timeout "$SCREEN_OFF" 'niri msg action power-off-monitors' \
		timeout "$LOCK_AT" "$DIR/lock.sh show" \
		before-sleep 'niri msg action power-on-monitors'
fi

echo "[idle] screen_off=${SCREEN_OFF}s lock=${LOCK_AT}s suspend=${SUSPEND_AT}s" >&2

exec /usr/bin/swayidle -w \
	timeout "$SCREEN_OFF" 'niri msg action power-off-monitors' \
	timeout "$LOCK_AT" "$DIR/lock.sh show" \
	timeout "$SUSPEND_AT" "$DIR/sleep.sh" \
	before-sleep "$DIR/lock.sh show" \
	after-resume 'niri msg action power-on-monitors'
