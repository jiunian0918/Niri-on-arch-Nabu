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
