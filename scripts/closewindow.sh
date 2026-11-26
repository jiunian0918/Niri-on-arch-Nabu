#!/usr/bin/env bash
# 关掉「最上面那一层」：优先图层浮层（fuzzel 启动器这类），否则关当前焦点窗口。
# 平板没有物理键盘，这是 Mod+Shift+Q / Esc 的触摸等价物。
set -u
if pgrep -x fuzzel >/dev/null; then
  pkill -x fuzzel
  exit 0
fi
if [ -z "${NIRI_SOCKET:-}" ]; then
  export NIRI_SOCKET="$(ls /run/user/"$(id -u)"/niri.wayland-*.sock 2>/dev/null | head -1)"
fi
niri msg action close-window
