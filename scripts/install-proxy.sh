#!/bin/bash
# 在设备上安装/更新 mihomo 代理（需要 root）：
#   sudo bash ~/.local/share/niri-tablet/scripts/install-proxy.sh <节点配置.yaml>
# 前置：/usr/local/bin/mihomo 已就位（arm64 静态二进制），
#      ~/.local/share/niri-tablet/proxy/{geoip.metadb,geosite.dat} 已同步。
set -eu
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
NODES="${1:-}"

install -d -m 755 /var/lib/mihomo /etc/mihomo
[ -f /tmp/mihomo ] && install -m 755 /tmp/mihomo /usr/local/bin/mihomo
[ -x /usr/local/bin/mihomo ] || { echo "缺少 /usr/local/bin/mihomo（先把 arm64 二进制传到 /tmp/mihomo）" >&2; exit 1; }
install -m 644 "$REPO_DIR/proxy/geoip.metadb" "$REPO_DIR/proxy/geosite.dat" /var/lib/mihomo/

if [ -n "$NODES" ]; then
	[ -f "$NODES" ] || { echo "找不到节点配置：$NODES" >&2; exit 1; }
	{ cat "$NODES"; printf '\n'; cat "$REPO_DIR/proxy/overlay.yaml"; } > /etc/mihomo/config.yaml
	chmod 600 /etc/mihomo/config.yaml
	echo "config: /etc/mihomo/config.yaml（节点配置 + overlay）"
fi

install -m 644 "$REPO_DIR/system/mihomo.service" /etc/systemd/system/mihomo.service
install -m 644 "$REPO_DIR/system/49-nabu-proxy.rules" /etc/polkit-1/rules.d/49-nabu-proxy.rules
systemctl daemon-reload
systemctl restart polkit 2>/dev/null || true

echo -n "配置校验："
if /usr/local/bin/mihomo -t -d /var/lib/mihomo -f /etc/mihomo/config.yaml >/tmp/mihomo-test.log 2>&1; then
	echo "OK"
else
	echo "失败"; tail -20 /tmp/mihomo-test.log; exit 1
fi
echo "提示：不给 root 也能用 proxy.sh on|off|toggle；服务默认不自启。"

# 把「代理」磁贴加回控制中心首屏（公开仓库里的 config.toml 不含代理相关配置）
TARGET_USER="${SUDO_USER:-user}"
TARGET_HOME=$(getent passwd "$TARGET_USER" | cut -d: -f6)
CFG="$TARGET_HOME/.config/noctalia/config.toml"
if [ -f "$CFG" ]; then
	python3 - "$CFG" <<'PY'
import re, sys
p = sys.argv[1]
s = open(p).read()
if "nabu/proxy:proxy" not in s:
	for line in s.splitlines():
		if line.strip() == "[[control_center.shortcuts]]":
			s = s.replace(line, '[[control_center.shortcuts]]\ntype = "nabu/proxy:proxy"   # 本地插件：代理开关\n', 1)
			break
	s = re.sub(r'(enabled = \[[^\]]*?)\]', r'\1, "nabu/proxy"]', s, count=1)
	open(p, "w").write(s)
	print("config: 已加入代理磁贴")
else:
	print("config: 代理磁贴已存在")
PY
	runuser -u "$TARGET_USER" -- env XDG_RUNTIME_DIR="/run/user/$(id -u "$TARGET_USER")" \
		systemctl --user restart noctalia 2>/dev/null || true
fi
