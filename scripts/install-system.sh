#!/bin/bash
# 把 root 侧的东西装到设备上（需要 sudo）。在设备上跑：
#   sudo bash ~/.local/share/niri-tablet/scripts/install-system.sh
set -eu
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

install -d /usr/local/lib/nabu-sleepd
install -m 644 "$REPO_DIR/sleepd/sleepd.py" /usr/local/lib/nabu-sleepd/sleepd.py
install -m 755 "$REPO_DIR/system/nabu-lock-hook.sh" /usr/local/bin/nabu-lock-hook
install -m 644 "$REPO_DIR/system/nabu-sleepd.service" /etc/systemd/system/
install -m 644 "$REPO_DIR/system/nabu-lock-on-sleep.service" /etc/systemd/system/
install -m 644 "$REPO_DIR/system/nabu-sleep-mode.service" /etc/systemd/system/
install -m 644 "$REPO_DIR/system/49-nabu-tablet.rules" /etc/polkit-1/rules.d/
install -m 644 "$REPO_DIR/system/49-nabu-sensors.rules" /etc/polkit-1/rules.d/
install -m 644 "$REPO_DIR/system/60-uinput.rules" /etc/udev/rules.d/
udevadm control --reload
udevadm trigger --name-match=uinput || true

systemctl daemon-reload
systemctl enable --now nabu-sleep-mode.service
systemctl enable --now nabu-lock-on-sleep.service
systemctl enable --now nabu-sleepd.service
systemctl restart polkit
echo "== 已安装 =="
systemctl is-active nabu-sleepd.service nabu-lock-on-sleep.service

# logind：电源键交给 sleepd，长按仍是强制关机
cat > /etc/systemd/logind.conf.d/10-nabu-tablet.conf <<'CFG'
[Login]
# 短按电源键交给 nabu-sleepd（它带"唤醒去抖"，避免醒来立刻又睡）
HandlePowerKey=ignore
HandlePowerKeyLongPress=poweroff
HandleSuspendKey=ignore
HandleHibernateKey=ignore
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
IdleAction=ignore
CFG
systemctl restart systemd-logind || true
echo "logind: HandlePowerKey=$(busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager HandlePowerKey 2>/dev/null)"

# 中文环境：启用 locale、设界面语言、让中文优先用 Noto Sans CJK SC（幂等）
sed -i 's/^#\s*zh_CN\.UTF-8 UTF-8/zh_CN.UTF-8 UTF-8/; s/^#\s*zh_TW\.UTF-8 UTF-8/zh_TW.UTF-8 UTF-8/' /etc/locale.gen
locale-gen >/dev/null
echo 'LANG=zh_CN.UTF-8' > /etc/locale.conf
install -m 644 "$REPO_DIR/system/99-zh-cjk.conf" /etc/fonts/conf.d/99-zh-cjk.conf
fc-cache -f >/dev/null 2>&1 || true
echo "locale: $(cat /etc/locale.conf) | zh font: $(fc-match 'sans-serif:lang=zh-cn' | head -1)"
