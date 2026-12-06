#!/usr/bin/env bash
# Noctalia 桌面磁贴：desktop-widgets.sh [setup|remove|show|hide|toggle|list]
#   setup   写入一套默认布局（幂等，可反复跑），然后重启 noctalia
#   remove  删掉 [desktop_widgets] 段，回到「没有桌面磁贴」的状态
#   show/hide/toggle  不改配置，只是临时显示/隐藏
set -u
N="$HOME/.local/bin/noctalia"
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-1}"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
S="$HOME/.local/state/noctalia/settings.toml"

strip_section() {
	python3 - "$S" <<'PY'
import re, shutil, sys
p = sys.argv[1]
s = open(p).read()
shutil.copyfile(p, p + ".bak-dw")
m = re.search(r"^\[desktop_widgets\]", s, re.M)
if not m:
    print("no [desktop_widgets] section, nothing to do")
    raise SystemExit(0)
tail = s[m.start() + 1:]
nxt = re.search(r"^\[(?!desktop_widgets)", tail, re.M)
end = m.start() + 1 + nxt.start() if nxt else len(s)
open(p, "w").write(s[:m.start()] + s[end:])
print("desktop widgets removed from", p)
PY
}

write_section() {
	python3 - "$S" <<'PY'
import re, shutil, sys
p = sys.argv[1]
s = open(p).read()
shutil.copyfile(p, p + ".bak-dw")
m = re.search(r"^\[desktop_widgets\]", s, re.M)
if m:
    tail = s[m.start() + 1:]
    nxt = re.search(r"^\[(?!desktop_widgets)", tail, re.M)
    end = m.start() + 1 + nxt.start() if nxt else len(s)
    s = s[:m.start()] + s[end:]
# 布局：左上时钟 / 右中日历 / 右下系统监视（逻辑像素，cx/cy 是磁贴中心）
LX, RX, TY, CY, BY = 230.0, 1230.0, 190.0, 300.0, 720.0
CAL_X = 1180.0   # 日历自动尺寸约 514x411，靠右会出屏
W, H = 1462.0, 914.0
s = s.rstrip() + "\n" + f'''
[desktop_widgets]
enabled = true
schema_version = 2
widget_order = ["clock1", "cal1", "sys1"]

[desktop_widgets.grid]
cell_size = 16
major_interval = 4
visible = true

[desktop_widgets.widget.clock1]
type = "clock"
output = "DSI-1"
cx = {LX}
cy = {TY}
placement_width = {W}
placement_height = {H}
rotation = 0.0
enabled = true

[desktop_widgets.widget.cal1]
type = "calendar"
output = "DSI-1"
cx = {CAL_X}
cy = {CY}
placement_width = {W}
placement_height = {H}
rotation = 0.0
enabled = true

[desktop_widgets.widget.sys1]
type = "sysmon"
output = "DSI-1"
cx = {RX}
cy = {BY}
placement_width = {W}
placement_height = {H}
rotation = 0.0
enabled = true

[desktop_widgets.widget.sys1.settings]
stat = "cpu_usage"
display = "graph"
'''
open(p, "w").write(s)
print("desktop widgets written to", p)
PY
}

case "${1:-setup}" in
	show)   "$N" msg desktop-widgets-show ;;
	hide)   "$N" msg desktop-widgets-hide ;;
	toggle) "$N" msg desktop-widgets-toggle ;;
	list)   "$N" msg config-get desktop_widgets ;;
	setup)
		write_section
		systemctl --user restart noctalia
		sleep 4
		systemctl --user is-active noctalia
		;;
	remove|off)
		strip_section
		systemctl --user restart noctalia
		sleep 4
		systemctl --user is-active noctalia
		;;
	*) echo "用法: desktop-widgets.sh [setup|remove|show|hide|toggle|list]" >&2; exit 2 ;;
esac
