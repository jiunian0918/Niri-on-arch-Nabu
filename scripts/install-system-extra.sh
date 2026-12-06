#!/bin/bash
# 系统级「增强件」（在平板上以 root 运行）：
#   sudo bash ~/.local/share/niri-tablet/install-system-extra.sh
#
# 装的是桌面本身之外的守护：电源键睡眠守护、电池采样、睡眠前后钩子、触控笔 udev 规则。
# 基础四件事（s2idle/背光/polkit/logind）在 install-system.sh 里。
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
SYS_USER="${SUDO_USER:-user}"

echo "== sleepd（电源键：短按睡眠 / 长按关机）=="
install -d -m 755 /usr/local/lib/nabu-sleepd
install -m 755 "$HERE/sleepd/sleepd.py" /usr/local/lib/nabu-sleepd/sleepd.py
install -m 644 "$HERE/system/nabu-sleepd.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nabu-sleepd.service
systemctl is-active nabu-sleepd.service

echo "== 电池采样（5 分钟一次，写 /var/log/nabu-battery.log）=="
install -m 755 "$HERE/system/nabu-battmon.sh" /usr/local/bin/nabu-battmon
install -m 644 "$HERE/system/nabu-battmon.service" "$HERE/system/nabu-battmon.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nabu-battmon.timer
systemctl list-timers nabu-battmon.timer --no-pager | sed -n 2p

echo "== 睡眠前后钩子（记电量 + 强制 s2idle）=="
install -m 755 "$HERE/system/nabu-battlog.sh" /usr/lib/systemd/system-sleep/nabu-battlog.sh

echo "== 触控笔桥接的 uinput 权限 =="
install -m 644 "$HERE/system/60-uinput.rules" /etc/udev/rules.d/
udevadm control --reload
udevadm trigger --subsystem-match=misc --action=change || true
ls -l /dev/uinput

echo "== 传感器 polkit（自动旋转免密 claim）=="
install -m 644 "$HERE/system/49-nabu-sensors.rules" /etc/polkit-1/rules.d/
systemctl restart polkit || true

echo "== 用户组（seat/input/video 用于 seat 会话、触摸与笔、背光）=="
usermod -aG seat,input,video "$SYS_USER"

echo "== 完成（重新登录后组权限才生效）=="
