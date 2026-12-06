#!/usr/bin/env bash
# 一键安装：把整套桌面装到当前平板（Arch Linux ARM / aarch64）。
#
#   bash scripts/install.sh                 # 交互式，逐步询问
#   bash scripts/install.sh -y              # 全自动
#   bash scripts/install.sh -y --no-reboot  # 全自动，最后不重启
#
#   可选开关：
#     --skip-deps      不装 pacman 依赖
#     --skip-noctalia  不装 Noctalia 外壳（已有的话）
#     --minimal        不装 kitty / foot / fastfetch
#
# 全程日志同时写到 /tmp/nabu-install-<时间>.log
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="/tmp/nabu-install-$(date +%H%M%S).log"
ASSUME_YES=0
REBOOT_ASK=1
DO_DEPS=1
DO_NOCTALIA=1
DO_EXTRA=1

for a in "$@"; do
	case "$a" in
	-y | --yes) ASSUME_YES=1 ;;
	--no-reboot) REBOOT_ASK=0 ;;
	--skip-deps) DO_DEPS=0 ;;
	--skip-noctalia) DO_NOCTALIA=0 ;;
	--minimal) DO_EXTRA=0 ;;
	-h | --help) sed -n '2,20p' "${BASH_SOURCE[0]}"; exit 0 ;;
	*) echo "未知参数：$a（--help 看用法）" >&2; exit 2 ;;
	esac
done

exec > >(tee -a "$LOG") 2>&1

step() { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
ok()   { printf '    \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '    \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '    \033[31m✗\033[0m %s\n' "$*"; exit 1; }
ask() {
	[ "$ASSUME_YES" = 1 ] && return 0
	printf '    %s [Y/n] ' "$1"
	read -r r </dev/tty || return 0
	case "${r:-y}" in [nN]*) return 1 ;; *) return 0 ;; esac
}

# ---------------------------------------------------------------- 0. 体检
step "0/7 环境检查"
[ "$(uname -m)" = aarch64 ] || warn "当前架构是 $(uname -m)，预编译产物是 aarch64（-m 可只装配置）"
[ "$(id -u)" -ne 0 ] || die "请用普通用户运行（脚本里需要时会自己调用 sudo）"
[ -f "$REPO/scripts/deploy.sh" ] || die "找不到 scripts/deploy.sh，请在仓库根目录运行"
command -v pacman >/dev/null || die "这不是 Arch 系系统"
ok "仓库 $REPO"

# ---------------------------------------------------------------- 1. 依赖
if [ "$DO_DEPS" = 1 ]; then
	step "1/7 安装依赖（pacman）"
	mapfile -t PKGS < <(grep -v '^#' "$REPO/scripts/packages.txt" | tr ' ' '\n' | grep -v '^$')
	if [ "$DO_EXTRA" = 0 ]; then
		PKGS=($(printf '%s\n' "${PKGS[@]}" | grep -vE '^(kitty|foot|fastfetch)$'))
	fi
	ok "共 ${#PKGS[@]} 个包"
	if ! sudo pacman -S --needed --noconfirm "${PKGS[@]}"; then
		warn "整体安装失败，逐个重试（会跳过装不上的）"
		miss=()
		for p in "${PKGS[@]}"; do
			sudo pacman -S --needed --noconfirm "$p" >/dev/null 2>&1 || miss+=("$p")
		done
		[ ${#miss[@]} -gt 0 ] && warn "这些没装上：${miss[*]}"
	fi
else
	warn "跳过依赖安装"
fi

# ---------------------------------------------------------------- 2. 免编译组件
step "2/7 免编译组件"
if bash "$REPO/scripts/install-prebuilt.sh"; then
	ok "imbridge / rimeshim 就位"
else
	warn "仓库内产物不可用，改用 Release 下载"
	bash "$REPO/scripts/install-prebuilt.sh" --download || die "预编译组件安装失败"
fi

if [ "$DO_NOCTALIA" = 1 ]; then
	if [ -x "$HOME/.local/bin/noctalia" ] && ! ask "Noctalia 已存在，重新下载最新版？"; then
		ok "保留现有 noctalia"
	elif bash "$REPO/scripts/install-noctalia.sh"; then
		ok "noctalia 就位"
	else
		warn "Noctalia 下载失败（网络？）；可稍后跑 bash scripts/install-noctalia.sh"
	fi
else
	warn "跳过 Noctalia"
fi

# ---------------------------------------------------------------- 3. 用户配置
step "3/7 装配置到 ~/.config 与 ~/.local/share"
bash "$REPO/scripts/deploy.sh" || die "deploy.sh 失败"
ok "配置已安装"
bash "$REPO/scripts/install-user.sh" || warn "install-user.sh 有告警（多半是当前不在图形会话，可忽略）"

# ---------------------------------------------------------------- 4. 系统组件
step "4/7 系统组件（需要 sudo）"
if ask "安装 udev / polkit / logind / s2idle / 中文 locale？"; then
	sudo bash "$REPO/scripts/install-system.sh" || warn "install-system.sh 有失败项"
	[ -x "$REPO/scripts/install-system-extra.sh" ] &&
		{ sudo bash "$REPO/scripts/install-system-extra.sh" || warn "install-system-extra.sh 有失败项"; }
	ok "系统组件完成"
else
	warn "跳过系统组件（自动登录、背光、笔、睡眠都会不完整）"
fi

# ---------------------------------------------------------------- 5. 自动登录
step "5/7 自动登录（greetd）"
if ! pacman -Q greetd >/dev/null 2>&1; then
	sudo pacman -S --needed --noconfirm greetd greetd-tuigreet || warn "greetd 装不上，跳过"
fi
if pacman -Q greetd >/dev/null 2>&1 && ask "把显示管理器切成 greetd（自动登录 niri）？"; then
	sudo install -d /etc/greetd
	sudo tee /etc/greetd/config.toml >/dev/null <<'EOF'
[terminal]
vt = 1

[default_session]
command = "niri-session"
user = "user"
EOF
	sudo systemctl disable gdm 2>/dev/null || true
	sudo systemctl enable greetd
	ok "greetd 已设为自动登录 niri"
else
	warn "未切换显示管理器"
fi

# ---------------------------------------------------------------- 6. 体检
step "6/7 自检"
if [ -S "/run/user/$(id -u)/wayland-1" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; then
	bash "$REPO/scripts/doctor.sh" || warn "doctor.sh 有失败项，见上面的输出"
else
	warn "当前不在图形会话里，重启后再跑：bash scripts/doctor.sh"
fi

# ---------------------------------------------------------------- 7. 收尾
step "7/7 完成"
echo "    日志：$LOG"
echo "    重启后：点输入框弹键盘，敲 nihao + 空格应上屏「你好」"
if [ "$REBOOT_ASK" = 1 ] && ask "现在重启？"; then
	sudo reboot
fi
