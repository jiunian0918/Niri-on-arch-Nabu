#!/bin/sh
# 刷新率切换：60Hz / 120Hz
#
#   refresh.sh            # 切换（60 <-> 120）
#   refresh.sh toggle     # 同上
#   refresh.sh 120        # 指定
#   refresh.sh 60
#   refresh.sh status     # 打印当前刷新率
#   refresh.sh apply      # 按保存的状态应用（开机时用）
#
# 说明：
#   - 用 `niri msg output <out> mode <WxH@R>` 运行时切换，立即生效，不重启会话。
#   - niri 的这个改动是"临时"的（写 config 或 load-config-file 会回落到 config.kdl 里的
#     mode）。所以状态另存到 ~/.config/niri-tablet/refresh，由 refresh.service 开机应用。
#   - Noctalia 顶栏按钮上的数字（custom_button 的 label）也跟着改，并 config-reload 刷新。

set -eu

OUT="${OUT:-DSI-1}"
STATE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/niri-tablet"
STATE="$STATE_DIR/refresh"
RATES="60 120"

find_socket() {
    if [ -n "${NIRI_SOCKET:-}" ] && [ -S "$NIRI_SOCKET" ]; then
        printf '%s' "$NIRI_SOCKET"
        return 0
    fi
    rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    for s in "$rt"/niri.wayland-*.sock; do
        [ -S "$s" ] || continue
        printf '%s' "$s"
        return 0
    done
    return 1
}

# 等待 niri 起来（开机时 refresh.service 会先于 socket 就绪）
wait_socket() {
    i=0
    while [ $i -lt 100 ]; do
        if find_socket >/dev/null 2>&1; then return 0; fi
        i=$((i + 1))
        sleep 0.2
    done
    return 1
}

current_rate() {
    sock=$(find_socket) || return 1
    NIRI_SOCKET="$sock" niri msg outputs 2>/dev/null | awk -v out="$OUT" '
        /^Output / { inblk = index($0, out) > 0 }
        inblk && /Current mode:/ { for (i = 1; i <= NF; i++) if ($i == "@") { r = $(i + 1); sub(/\..*/, "", r); print r; exit } }
    '
}

set_rate() {
    rate=$1
    sock=$(find_socket) || { echo "refresh: niri socket not found" >&2; return 1; }
    NIRI_SOCKET="$sock" niri msg output "$OUT" mode "1600x2560@${rate}.000" >/dev/null
}

save_state() {
    mkdir -p "$STATE_DIR"
    printf '%s\n' "$1" > "$STATE"
}

saved_rate() {
    [ -f "$STATE" ] && tr -dc '0-9' < "$STATE"
}

notify() {
    command -v notify-send >/dev/null 2>&1 || return 0
    notify-send -a "刷新率" -t 2500 -h string:x-canonical-private-synchronous:refresh \
        "刷新率 ${1} Hz" "$2" >/dev/null 2>&1 || true
}

apply_rate() {
    rate=$1
    case $rate in
        60|120) ;;
        *) echo "refresh: invalid rate '$rate'" >&2; return 1 ;;
    esac
    if ! set_rate "$rate"; then
        echo "refresh: failed to set ${rate}Hz" >&2
        return 1
    fi
    save_state "$rate"
    echo "refresh: ${rate}Hz"
}

cmd="${1:-toggle}"

case $cmd in
    status)
        r=$(current_rate || true)
        echo "${r:-unknown}"
        ;;
    apply)
        wait_socket || { echo "refresh: no niri socket, skip" >&2; exit 0; }
        rate=$(saved_rate || true)
        [ -n "$rate" ] || rate=60
        # 已经是目标值就只同步一下 label
        if [ "$(current_rate)" = "$rate" ]; then
            echo "refresh: already ${rate}Hz"
        else
            apply_rate "$rate"
        fi
        ;;
    toggle)
        cur=$(current_rate || echo 60)
        [ "$cur" = 120 ] && next=60 || next=120
        apply_rate "$next"
        if [ "$next" = 120 ]; then
            notify "$next" "更顺滑，功耗 +0.3W"
        else
            notify "$next" "更省电"
        fi
        ;;
    60|120)
        apply_rate "$cmd"
        notify "$cmd" "已切换"
        ;;
    *)
        echo "usage: refresh.sh [toggle|60|120|status|apply]" >&2
        exit 2
        ;;
esac
