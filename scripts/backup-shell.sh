#!/usr/bin/env bash
# 备份平板当前整套桌面外壳配置（waybar 为主，连同 niri / mako / 自研面板 / 用户单元）。
#
#   ./scripts/backup-shell.sh              # 备份并拉回本地 backups/
#   ./scripts/backup-shell.sh --remote-only# 只在平板上留一份
#
# 产物：
#   平板  ~/backups/shell-snapshot-<时间>.tar.zst
#   本地  backups/shell-snapshot-<时间>.tar.zst（含 .sha256）
#
# 不含：rime 用户数据（68MB，可由 run-keyboard.sh 重新生成）、壁纸以外的缓存、
#       以及 *.sock / __pycache__。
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
REMOTE_ONLY=0
[ "${1:-}" = "--remote-only" ] && REMOTE_ONLY=1

printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$ASKPASS"
chmod 700 "$ASKPASS"
trap 'rm -f "$ASKPASS"' EXIT

SSH_OPTS=(-F /dev/null -o StrictHostKeyChecking=no -o PreferredAuthentications=password
          -o NumberOfPasswordPrompts=1 -o ConnectTimeout=10)
ssh_run() { setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force \
  ssh "${SSH_OPTS[@]}" "$HOST" "$@"; }

STAMP="$(date +%Y%m%d-%H%M)"
NAME="shell-snapshot-$STAMP.tar.zst"

echo "==> 在平板上打包 $NAME"
ssh_run bash -s <<EOF
set -euo pipefail
mkdir -p ~/backups
cd ~
tar --zstd -cf ~/backups/$NAME \\
  --exclude='*.sock' --exclude='__pycache__' --exclude='*.pyc' \\
  --exclude='.local/share/niri-tablet/rime' \\
  .config/waybar .config/mako .config/fuzzel .config/niri .config/niri-tablet \\
  .config/systemd/user \\
  .local/share/niri-tablet/scripts .local/share/niri-tablet/osk \\
  .local/share/niri-tablet/launcher .local/share/niri-tablet/wifi \\
  .local/share/niri-tablet/lock .local/share/niri-tablet/sleepd \\
  .local/share/niri-tablet/system .local/share/niri-tablet/gesture \\
  .local/share/niri-tablet/taskview .local/share/niri-tablet/assets
cd ~/backups
sha256sum $NAME > $NAME.sha256
# 顺带记录环境，方便回滚时对照
{ pacman -Q | wc -l; niri --version; pacman -Q waybar mako swaybg qt6-base 2>/dev/null; } \\
  > shell-snapshot-$STAMP.env.txt 2>&1 || true
cp -f ~/.config/niri-tablet/keyboard.json shell-snapshot-$STAMP.keyboard.json 2>/dev/null || true
ls -lh $NAME
EOF

echo "==> 打包系统级配置（root）"
setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force \
  rsync -az -e "ssh ${SSH_OPTS[*]}" "$ASKPASS" "$HOST:/tmp/.ap"
ssh_run bash -s <<EOF
set -euo pipefail
SUDO_ASKPASS=/tmp/.ap sudo -A tar --zstd --ignore-failed-read \
  -cf ~/backups/system-snapshot-$STAMP.tar.zst -C / \
  etc/greetd/config.toml \
  etc/systemd/logind.conf.d \
  etc/udev/rules.d/99-backlight-video.rules \
  etc/xdg-desktop-portal/niri-portals.conf \
  etc/NetworkManager/conf.d/wifi-powersave.conf \
  etc/mihomo/config.yaml \
  etc/pacman.conf etc/pacman.d/mirrorlist \
  etc/locale.conf etc/locale.gen \
  etc/fonts/conf.d/99-zh-cjk.conf \
  usr/local/bin/nabu-lock-hook \
  usr/local/lib/nabu-sleepd
SUDO_ASKPASS=/tmp/.ap sudo -A chown \$(id -u):\$(id -g) ~/backups/system-snapshot-$STAMP.tar.zst
cd ~/backups
sha256sum system-snapshot-$STAMP.tar.zst > system-snapshot-$STAMP.tar.zst.sha256
rm -f /tmp/.ap
ls -lh system-snapshot-$STAMP.tar.zst
EOF

if [ "$REMOTE_ONLY" = 0 ]; then
  mkdir -p "$REPO/backups"
  echo "==> 拉回本地 backups/"
  setsid -w env SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force \
    rsync -az -e "ssh ${SSH_OPTS[*]}" \
    "$HOST:~/backups/$NAME" "$HOST:~/backups/$NAME.sha256" \
    "$HOST:~/backups/shell-snapshot-$STAMP.env.txt" \
    "$HOST:~/backups/system-snapshot-$STAMP.tar.zst" \
    "$HOST:~/backups/system-snapshot-$STAMP.tar.zst.sha256" "$REPO/backups/"
  ( cd "$REPO/backups" && sha256sum -c "$NAME.sha256" )
  ( cd "$REPO/backups" && sha256sum -c "system-snapshot-$STAMP.tar.zst.sha256" )
fi

echo "==> 完成：$NAME"
echo "    平板保留：~/backups/$NAME"
[ "$REMOTE_ONLY" = 0 ] && echo "    本地副本：$REPO/backups/$NAME"
