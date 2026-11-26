#!/bin/bash
# 启动 niri 平板键盘三件套（rimeshim + imbridge + keyboard.py）。
# 用法：niri 会话里 `bash ~/.local/share/niri-tablet/scripts/run-keyboard.sh`
#       Ctrl+C 或 `pkill -x keyboard.py` 停止。
set -u
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-1}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
K=$HOME/.local/share/niri-tablet/osk

# 尺寸覆盖（可选）：~/.config/niri-tablet/keyboard.env 里写 KB_KEY_H=32 之类
[ -f "$HOME/.config/niri-tablet/keyboard.env" ] && . "$HOME/.config/niri-tablet/keyboard.env"

# 候选词页大小：把仓库里的 default.custom.yaml 装进 rime 用户目录
mkdir -p "$HOME/.local/share/niri-tablet/rime"
cp -f "$K/rime/default.custom.yaml" "$HOME/.local/share/niri-tablet/rime/" 2>/dev/null

# brise 自带的 opencc/t2s.json 是 2016 年的旧格式（引用 .ocd），opencc 1.4 只认 .ocd2，
# 不换掉的话简体化会静默失效、候选全是繁体字。
if [ -f /usr/share/opencc/t2s.json ]; then
	mkdir -p "$HOME/.local/share/niri-tablet/rime/opencc"
	cp -f /usr/share/opencc/t2s.json "$HOME/.local/share/niri-tablet/rime/opencc/t2s.json"
fi

# fcitx5 会抢 input-method-v2，必须让它让开
pkill -x fcitx5 2>/dev/null && echo "stopped fcitx5"

"$K/rimeshim/rimeshim" >/tmp/rimeshim.log 2>&1 &
RIME_PID=$!
for _ in $(seq 1 60); do
	[ -S "$XDG_RUNTIME_DIR/niri-tablet-rime.sock" ] && break
	sleep 0.5
done

"$K/imbridge/imbridge" >/tmp/imbridge.log 2>&1 &
BRIDGE_PID=$!
sleep 1

python3 "$K/keyboard.py" >/tmp/keyboard.log 2>&1 &
KB_PID=$!

trap 'kill $KB_PID $BRIDGE_PID $RIME_PID 2>/dev/null' EXIT INT TERM
wait $KB_PID
