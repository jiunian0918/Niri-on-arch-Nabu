#!/bin/bash
# 亮度加减：优先走 Noctalia（会弹 OSD），它没跑再退回 brightnessctl。
#   brightness.sh up [step]     默认 5%
#   brightness.sh down [step]
#   brightness.sh set <0-100>
set -u
STEP="${2:-5}"
NOCTALIA="${NOCTALIA_BIN:-$HOME/.local/bin/noctalia}"

noctalia_alive() {
    [ -x "$NOCTALIA" ] || return 1
    pgrep -x noctalia >/dev/null 2>&1
}

case "${1:-up}" in
    up)
        if noctalia_alive && "$NOCTALIA" msg brightness-up "$STEP" >/dev/null 2>&1; then
            exit 0
        fi
        exec brightnessctl -q set "${STEP}%+"
        ;;
    down)
        if noctalia_alive && "$NOCTALIA" msg brightness-down "$STEP" >/dev/null 2>&1; then
            exit 0
        fi
        exec brightnessctl -q set "${STEP}%-"
        ;;
    set)
        if noctalia_alive && "$NOCTALIA" msg brightness-set "${2:-45}" >/dev/null 2>&1; then
            exit 0
        fi
        exec brightnessctl -q set "${2:-45}%"
        ;;
    *)
        echo "usage: $0 up|down|set [value]" >&2
        exit 2
        ;;
esac
