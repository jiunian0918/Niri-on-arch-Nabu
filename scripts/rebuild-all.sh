#!/usr/bin/env bash
# 平板重置后，把整套桌面重新装回来（在开发机上跑）。
#
#   ./scripts/rebuild-all.sh            # 全流程
#   ./scripts/rebuild-all.sh pkgs       # 只装包
#   ./scripts/rebuild-all.sh deploy     # 只同步配置
#   ./scripts/rebuild-all.sh c          # 只编 C 组件
#   ./scripts/rebuild-all.sh noctalia   # 只编桌面外壳
#   ./scripts/rebuild-all.sh system     # 只装系统级（要 sudo）
#   ./scripts/rebuild-all.sh units      # 只启用用户单元
#
# 远端地址/密码取仓库根 .remote.conf（HOST=user@ip  PASS=…）。
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=$PWD

[ -f .remote.conf ] || { echo "缺少 .remote.conf（HOST=user@ip / PASS=密码）" >&2; exit 1; }
# shellcheck disable=SC1091
. ./.remote.conf
: "${HOST:?}" "${PASS:?}"

ASKPASS=$REPO/.tmp/.askpass
mkdir -p "$REPO/.tmp"
printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$ASKPASS"
chmod 700 "$ASKPASS"

rsh() {
	SSH_ASKPASS=$ASKPASS SSH_ASKPASS_REQUIRE=force \
		setsid -w ssh -F /dev/null -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
		-o PreferredAuthentications=password -o PubkeyAuthentication=no -o ConnectTimeout=10 \
		"$HOST" "$@" 2> >(grep -v -e 'Warning: Permanently added' -e 'known_hosts' >&2)
}

rsudo() { rsh "printf '#!/bin/sh\necho $PASS\n' > /tmp/.ap; chmod 700 /tmp/.ap; SUDO_ASKPASS=/tmp/.ap sudo -A bash -lc '$*'"; }

wait_ssh() {
	echo -n "== 等 SSH"
	for _ in $(seq 1 120); do
		if rsh 'true' >/dev/null 2>&1; then echo " 就绪"; return 0; fi
		echo -n "."; sleep 5
	done
	echo " 超时：平板没开 sshd？" >&2
	exit 1
}

step_pkgs() {
	echo "== 装包"
	local pkgs
	pkgs=$(grep -v '^#' scripts/packages.txt | tr '\n' ' ')
	rsudo "pacman -S --needed --noconfirm $pkgs" 2>&1 | tail -5
	rsudo "usermod -aG input,seat,video,video $HOST_USER || true; systemctl enable --now seatd" 2>&1 | tail -2
}

step_deploy() {
	echo "== 同步配置"
	HOST=$HOST PASS=$PASS ./scripts/deploy.sh 2>&1 | grep -E '^==>' | tail -25
	# 安装器与示例配置（不属于任何目录目标）
	rsync -az -e "ssh -F /dev/null -o StrictHostKeyChecking=no -o PreferredAuthentications=password" \
		public/install-system.sh "$HOST:.local/share/niri-tablet/install-system.sh"
	rsh "mkdir -p ~/.config/niri-tablet; [ -f ~/.config/niri-tablet/keyboard.env ] || cp ~/.local/share/niri-tablet/keyboard.env.example ~/.config/niri-tablet/keyboard.env; [ -f ~/.config/niri-tablet/session.env ] || echo WAYLAND_DISPLAY=wayland-1 > ~/.config/niri-tablet/session.env; echo ok"
	# 部署脚本不覆盖的两个目录
	for pair in "rotate:.local/share/niri-tablet/rotate" "sleepd:.local/share/niri-tablet/sleepd" \
	            "stylus:.local/share/niri-tablet/stylus" "gesture:.local/share/niri-tablet/gesture"; do
		local src=${pair%%:*} dst=${pair##*:}
		rsync -az --delete -e "ssh -F /dev/null -o StrictHostKeyChecking=no -o PreferredAuthentications=password" \
			--mkpath "$src/" "$HOST:~/$dst/" 2>/dev/null || true
	done
	rsh "chmod +x ~/.local/share/niri-tablet/scripts/*.sh 2>/dev/null; echo ok"
}

step_c() {
	echo "== 编译 C 组件"
	rsh "cd ~/.local/share/niri-tablet && bash scripts/build.sh c" 2>&1 | tail -4
}

step_noctalia() {
	echo "== 编译 Noctalia（gh-proxy 取源码，-j2，约 20–40 分钟）"
	rsh 'bash -s' <<'EOS' 2>&1 | tail -6
set -e
BIN=$HOME/.local/bin/noctalia
if [ -x "$BIN" ]; then echo "已存在 $($BIN --version 2>/dev/null || echo noctalia)，跳过"; exit 0; fi
mkdir -p ~/src && cd ~/src
if [ ! -d noctalia-src ]; then
  curl -fL --max-time 600 -o noctalia.tar.gz \
    "https://gh-proxy.com/https://github.com/noctalia-dev/noctalia-shell/archive/b7e9067.tar.gz"
  mkdir -p noctalia-src && tar xzf noctalia.tar.gz -C noctalia-src --strip-components=1
fi
cd noctalia-src
[ -d build ] || meson setup build --buildtype=release --prefix="$HOME/.local"
ninja -C build -j2
meson install -C build
EOS
}

step_system() {
	echo "== 系统级"
	rsudo "bash ~/.local/share/niri-tablet/install-system.sh" 2>&1 | tail -8 || true
	rsudo "bash ~/.local/share/niri-tablet/install-system-extra.sh" 2>&1 | tail -6 || true
	# logind 的电源键交给 sleepd 处理；时钟设成北京时间
	rsudo "printf '[Login]\\nHandlePowerKey=ignore\\nHandlePowerKeyLongPress=ignore\\nHandleSuspendKey=ignore\\nHandleHibernateKey=ignore\\nHandleLidSwitch=ignore\\nHandleLidSwitchExternalPower=ignore\\nIdleAction=ignore\\n' > /etc/systemd/logind.conf.d/10-nabu-tablet.conf; systemctl restart systemd-logind; timedatectl set-timezone Asia/Shanghai" 2>&1 | tail -2
	# 本项目的额外规则：uinput（触控笔桥接）、传感器 polkit（自动旋转）
	rsudo "install -m 644 ~/.local/share/niri-tablet/system/60-uinput.rules /etc/udev/rules.d/; install -m 644 ~/.local/share/niri-tablet/system/49-nabu-sensors.rules /etc/polkit-1/rules.d/; udevadm control --reload; udevadm trigger --subsystem-match=misc --action=change; systemctl restart polkit" 2>&1 | tail -3
}

step_units() {
	echo "== 用户单元"
	rsh 'systemctl --user daemon-reload; systemctl --user enable --now noctalia keyboard gestures 2>&1 | tail -3; systemctl --user list-units --type=service --state=running --no-legend | grep -E "noctalia|keyboard|gesture" '
}

step_doctor() {
	echo "== 体检"
	rsh "bash ~/.local/share/niri-tablet/scripts/doctor.sh" 2>&1 | tail -6
}

HOST_USER=${HOST#*@}
case "${1:-all}" in
	pkgs)     wait_ssh; step_pkgs ;;
	deploy)   wait_ssh; step_deploy ;;
	c)        wait_ssh; step_c ;;
	noctalia) wait_ssh; step_noctalia ;;
	system)   wait_ssh; step_system ;;
	units)    wait_ssh; step_units ;;
	doctor)   wait_ssh; step_doctor ;;
	all)
		wait_ssh
		step_pkgs; step_deploy; step_c; step_noctalia; step_system; step_units; step_doctor
		;;
	*) echo "用法: $0 [all|pkgs|deploy|c|noctalia|system|units|doctor]" >&2; exit 1 ;;
esac
echo "== 完成"
