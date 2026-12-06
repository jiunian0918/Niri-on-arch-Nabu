#!/usr/bin/env bash
# 安装/同步配置。
#
#   在平板本机上（推荐）：
#       bash scripts/deploy.sh              # 装全部到 $HOME
#       bash scripts/deploy.sh osk niri     # 只装几个
#
#   在别的机器上（可选，走 rsync + ssh）：
#       HOST=user@<ip> PASS=<密码> bash scripts/deploy.sh all
#
# 目录映射见 sync_dir()：仓库里的 niri/ osk/ noctalia/ … 分别装到
# ~/.config/* 和 ~/.local/share/niri-tablet/*。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -n "${HOST:-}" ] && [ -n "${PASS:-}" ]; then
	MODE=remote
	ASKPASS="${ASKPASS:-/tmp/.nabu-askpass}"
	printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" >"$ASKPASS"
	chmod 700 "$ASKPASS"
	trap 'rm -f "$ASKPASS"' EXIT
	SSH_OPTS=(-F /dev/null -o StrictHostKeyChecking=no -o PreferredAuthentications=password
		-o NumberOfPasswordPrompts=1 -o ConnectTimeout=10)
else
	MODE=local
fi

sync_dir() {
	local name="$1" src dest
	case "$name" in
	mpv)          src="mpv";                 dest=".config/mpv/" ;;
	niri)                                    dest=".config/niri/" ;;
	osk)                                     dest=".local/share/niri-tablet/osk/" ;;
	gesture)                                 dest=".local/share/niri-tablet/gesture/" ;;
	lock)                                    dest=".local/share/niri-tablet/lock/" ;;
	rotate)                                  dest=".local/share/niri-tablet/rotate/" ;;
	sleepd)                                  dest=".local/share/niri-tablet/sleepd/" ;;
	stylus)                                  dest=".local/share/niri-tablet/stylus/" ;;
	system)                                  dest=".local/share/niri-tablet/system/" ;;
	scripts)                                 dest=".local/share/niri-tablet/scripts/" ;;
	assets)                                  dest=".local/share/niri-tablet/assets/" ;;
	applications) src="assets/applications"; dest=".local/share/applications/" ;;
	shell)                                   dest=".local/share/niri-tablet/shell/" ;;
	systemd)                                 dest=".config/systemd/user/" ;;
	envd)                                    dest=".config/environment.d/" ;;
	proxy)                                   dest=".local/share/niri-tablet/proxy/" ;;
	noctalia)                                dest=".config/noctalia/" ;;
	plugins)      src="noctalia/plugins";    dest=".local/share/noctalia/plugins/" ;;
	kitty)                                   dest=".config/kitty/" ;;
	foot)                                    dest=".config/foot/" ;;
	fastfetch)                               dest=".config/fastfetch/" ;;
	*) echo "unknown dir: $name" >&2; return 1 ;;
	esac
	src="${src:-$name}"

	local rsync_args=(-a --delete
		--exclude '*.pyc' --exclude '__pycache__/'
		--exclude '/imbridge/imbridge' --exclude '/imbridge/*.o'
		--exclude '/rimeshim/rimeshim' --exclude '/rimeshim/*.o'
		--exclude '*.wants/' --exclude '*.requires/')

	if [ "$MODE" = local ]; then
		echo "==> $name -> ~/$dest"
		mkdir -p "$HOME/$dest"
		rsync "${rsync_args[@]}" "$REPO_DIR/$src/" "$HOME/$dest"
	else
		echo "==> $name -> $HOST:~/$dest"
		setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY=:0 \
			ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p ~/$dest"
		setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY=:0 \
			rsync "${rsync_args[@]}" -e "ssh ${SSH_OPTS[*]}" \
			"$REPO_DIR/$src/" "$HOST:$dest"
	fi
}

targets=("$@")
[ "${targets[0]:-}" = "all" ] && targets=()
if [ ${#targets[@]} -eq 0 ]; then
	targets=(niri osk gesture lock rotate sleepd stylus system scripts assets
		applications systemd envd noctalia plugins)
	# 可选组件：仓库里有才装
	[ -d "$REPO_DIR/proxy" ] && targets+=(proxy)
	[ -d "$REPO_DIR/kitty" ] && targets+=(kitty foot fastfetch mpv shell)
fi
for t in "${targets[@]}"; do sync_dir "$t"; done
echo "done（模式：$MODE）"
