#!/usr/bin/env bash
# 把仓库里的配置同步到 nabu。
#   ./scripts/deploy.sh            # 同步 niri 配置
#   ./scripts/deploy.sh waybar     # 只同步某个目录
# 依赖：rsync、openssh；密码通过 SSH_ASKPASS 提供（开发机无 sshpass）。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="${NABU_CONF:-}"
[ -z "$CONF" ] && [ -f "$HOME/.config/nabu-tablet/remote.conf" ] && CONF="$HOME/.config/nabu-tablet/remote.conf"
[ -z "$CONF" ] && [ -f "$REPO_DIR/.remote.conf" ] && CONF="$REPO_DIR/.remote.conf"
# shellcheck disable=SC1090
[ -n "$CONF" ] && [ -f "$CONF" ] && . "$CONF"
HOST="${HOST:?请设置 HOST（~/.config/nabu-tablet/remote.conf 里写 HOST=user@平板IP）}"
PASS="${PASS:?请设置 PASS（同上文件：PASS=平板登录密码）}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
ASKPASS="${ASKPASS:-/tmp/.dsh-askpass}"

printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$ASKPASS"
chmod 700 "$ASKPASS"
trap 'rm -f "$ASKPASS"' EXIT

SSH_OPTS=(-F /dev/null -o StrictHostKeyChecking=no -o PreferredAuthentications=password
          -o NumberOfPasswordPrompts=1 -o ConnectTimeout=10)

sync_dir() {
  local name="$1"
  local dest
  local src=""
  case "$name" in
    mpv)                src="mpv";                              dest=".config/mpv/" ;;
    niri)     dest=".config/niri/" ;;
    # 旧 waybar 外壳（已弃用，保留以便回退）
    waybar)   src="legacy/waybar-shell/waybar"; dest=".config/waybar/" ;;
    fuzzel)   dest=".config/fuzzel/" ;;
    mako)     src="legacy/waybar-shell/mako"; dest=".config/mako/" ;;
    osk)      dest=".local/share/niri-tablet/osk/" ;;
    taskview) dest=".local/share/niri-tablet/taskview/" ;;
    gesture)  dest=".local/share/niri-tablet/gesture/" ;;
    launcher) src="legacy/waybar-shell/launcher"; dest=".local/share/niri-tablet/launcher/" ;;
    wifi)     src="legacy/waybar-shell/wifi"; dest=".local/share/niri-tablet/wifi/" ;;
    lock)     dest=".local/share/niri-tablet/lock/" ;;
    rotate)   dest=".local/share/niri-tablet/rotate/" ;;
    sleepd)   dest=".local/share/niri-tablet/sleepd/" ;;
    stylus)   dest=".local/share/niri-tablet/stylus/" ;;
    system)   dest=".local/share/niri-tablet/system/" ;;
    scripts)  dest=".local/share/niri-tablet/scripts/" ;;
    assets)   dest=".local/share/niri-tablet/assets/" ;;
    systemd)  dest=".config/systemd/user/" ;;
    envd)     dest=".config/environment.d/" ;;
    proxy)    dest=".local/share/niri-tablet/proxy/" ;;
    noctalia) dest=".config/noctalia/" ;;
    plugins)  src="noctalia/plugins"; dest=".local/share/noctalia/plugins/" ;;
    kitty)    dest=".config/kitty/" ;;
    fastfetch) dest=".config/fastfetch/" ;;
    shell)    dest=".local/share/niri-tablet/shell/" ;;
    foot)     dest=".config/foot/" ;;
    workbuddy) dest=".local/share/applications/" ;;
    applications) src="assets/applications"; dest=".local/share/applications/" ;;
    *) echo "unknown dir: $name" >&2; return 1 ;;
  esac
  src="${src:-$name}"
  echo "==> $name -> $HOST:~/$dest"
  # 目标目录可能首次不存在，先建父目录
  setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY=:0 \
    ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p ~/$dest"
  setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY=:0 \
    rsync -az --delete \
      --exclude '*.pyc' --exclude '__pycache__/' \
      --exclude '/imbridge/imbridge' --exclude '/imbridge/*.o' \
      --exclude '/rimeshim/rimeshim' --exclude '/rimeshim/*.o' \
      --exclude '*.wants/' --exclude '*.requires/' \
      --exclude 'mihomo' \
      -e "ssh ${SSH_OPTS[*]}" \
      "$REPO/${src:-$name}/" "$HOST:$dest"
}

targets=("$@")
# 允许写成 ./scripts/deploy.sh all
[ "${targets[0]:-}" = "all" ] && targets=()
[ ${#targets[@]} -eq 0 ] && targets=(niri fuzzel mpv kitty foot fastfetch shell osk taskview gesture lock rotate sleepd stylus system scripts assets applications systemd envd proxy noctalia plugins workbuddy)
for t in "${targets[@]}"; do sync_dir "$t"; done

echo "done."
