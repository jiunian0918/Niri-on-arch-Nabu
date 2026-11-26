#!/bin/bash
# 壁纸切换：next / prev / set <file> / pick / list / current
# 壁纸来源：自带 assets/wallpapers + 用户目录 ~/Pictures/Wallpapers
set -u
STATE="$HOME/.config/niri-tablet/wallpaper"
DEFAULT_DIR="$HOME/.local/share/niri-tablet/assets/wallpapers"
USER_DIR="$HOME/Pictures/Wallpapers"

list_walls() {
	for d in "$DEFAULT_DIR" "$USER_DIR"; do
		[ -d "$d" ] || continue
		find "$d" -maxdepth 1 -type f \
			\( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' \) | sort
	done
}

say() {
	command -v notify-send >/dev/null 2>&1 && notify-send -t 1500 "壁纸" "$1" 2>/dev/null
	echo "[wallpaper] $1"
}

noctalia_running() {
	pgrep -x noctalia >/dev/null 2>&1
}

apply() {
	local f="$1"
	[ -f "$f" ] || { say "找不到 $f"; return 1; }
	mkdir -p "$(dirname "$STATE")"
	printf '%s\n' "$f" >"$STATE"
	if noctalia_running; then
		"$HOME/.local/bin/noctalia" msg wallpaper-set "$f" >/dev/null 2>&1 \
			|| say "noctalia 拒绝了这个壁纸"
	else
		pkill -x swaybg 2>/dev/null
		setsid --fork swaybg -i "$f" -m fill >/dev/null 2>&1
	fi
	say "$(basename "$f")"
}

current() {
	[ -f "$STATE" ] && cat "$STATE" || true
}

cycle() {
	local step="$1" files cur idx n
	mapfile -t files < <(list_walls)
	n=${#files[@]}
	[ "$n" -eq 0 ] && { say "没有可用壁纸"; return 1; }
	cur="$(current)"
	idx=0
	for i in "${!files[@]}"; do
		[ "${files[$i]}" = "$cur" ] && idx=$i
	done
	idx=$(( (idx + step + n) % n ))
	apply "${files[$idx]}"
}

case "${1:-next}" in
next) cycle 1 ;;
prev) cycle -1 ;;
set) apply "${2:?用法: wallpaper.sh set <文件>}" ;;
current) current ;;
list) list_walls ;;
pick)
	mapfile -t files < <(list_walls)
	[ "${#files[@]}" -eq 0 ] && { say "没有可用壁纸"; exit 1; }
	choice=$(printf '%s\n' "${files[@]}" | sed "s|$HOME/||" | fuzzel --dmenu --prompt "Wallpaper  ")
	[ -z "$choice" ] && exit 0
	apply "$HOME/$choice"
	;;
*) echo "用法: wallpaper.sh [next|prev|set <file>|pick|list|current]" >&2; exit 2 ;;
esac
