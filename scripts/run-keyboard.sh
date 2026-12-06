#!/bin/bash
# 启动 niri 平板键盘三件套（rimeshim + imbridge + keyboard.py）。
# 用法：niri 会话里 `bash ~/.local/share/niri-tablet/scripts/run-keyboard.sh`
#       Ctrl+C 或 `pkill -x keyboard.py` 停止。
#
# 启动前会做一遍依赖自检，任何一项不满足都会打印「✗ + 怎么修」，
# 而不是让键盘静默地只能打英文。
set -u
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-1}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
K=$HOME/.local/share/niri-tablet/osk
RIME_SOCK=$XDG_RUNTIME_DIR/niri-tablet-rime.sock

say() { echo "[run-keyboard] $*"; }
fail() { echo "[run-keyboard] ✗ $*"; }

# 尺寸覆盖（可选）：~/.config/niri-tablet/keyboard.env 里写 KB_KEY_H=32 之类
# 用 set -a 让 source 进来的变量自动 export，否则 python 子进程读不到 SIZE 覆盖
if [ -f "$HOME/.config/niri-tablet/keyboard.env" ]; then
	set -a
	. "$HOME/.config/niri-tablet/keyboard.env"
	set +a
fi

# ---------- 依赖自检 ----------
problems=0
for b in "$K/rimeshim/rimeshim" "$K/imbridge/imbridge"; do
	if [ ! -x "$b" ]; then
		fail "找不到可执行文件 $b"
		say  "  → 先编译：make -C osk/imbridge && make -C osk/rimeshim"
		problems=$((problems + 1))
	elif ! file -b "$b" | grep -q "aarch64\|ARM"; then
		fail "$b 不是本机架构的二进制（$(file -b "$b" | cut -c1-40)…）"
		say  "  → 用 make -B 重新编译（-B 很重要，否则会沿用旧的 x86 产物）"
		problems=$((problems + 1))
	fi
done

if [ ! -d /usr/share/rime-data ]; then
	fail "缺 /usr/share/rime-data（rime 方案数据）"
	say  "  → sudo pacman -S --needed librime brise"
	problems=$((problems + 1))
fi

if ! python3 -c "import gi" 2>/dev/null; then
	fail "python 缺 PyGObject"
	say  "  → sudo pacman -S --needed python-gobject gtk4 gtk4-layer-shell"
	problems=$((problems + 1))
fi

if [ "$problems" -gt 0 ]; then
	fail "还有 $problems 个问题没解决，先修好再启动（现在退出）"
	exit 1
fi

# 候选词页大小：把仓库里的 default.custom.yaml 装进 rime 用户目录
mkdir -p "$HOME/.local/share/niri-tablet/rime"
cp -f "$K/rime/default.custom.yaml" "$HOME/.local/share/niri-tablet/rime/" 2>/dev/null

# brise 自带的 opencc/t2s.json 是 2016 年的旧格式（引用 .ocd），opencc 1.4 只认 .ocd2，
# 不换掉的话简体化会静默失效、候选全是繁体字。
if [ -f /usr/share/opencc/t2s.json ]; then
	mkdir -p "$HOME/.local/share/niri-tablet/rime/opencc"
	cp -f /usr/share/opencc/t2s.json "$HOME/.local/share/niri-tablet/rime/opencc/t2s.json"
fi

# fcitx5 会抢 input-method-v2，必须让它让开（否则 imbridge 收不到 activate）
pkill -x fcitx5 2>/dev/null && say "已停掉 fcitx5（它会抢占 input-method-v2）"

# ---------- rimeshim ----------
rm -f "$RIME_SOCK"
"$K/rimeshim/rimeshim" >/tmp/rimeshim.log 2>&1 &
RIME_PID=$!
say "rimeshim 启动中（首次会构建 schema，最多等 60 秒）pid=$RIME_PID"
ok=0
for _ in $(seq 1 120); do
	if [ -S "$RIME_SOCK" ]; then ok=1; break; fi
	if ! kill -0 "$RIME_PID" 2>/dev/null; then break; fi
	sleep 0.5
done
if [ "$ok" -ne 1 ]; then
	fail "rimeshim 没能起来，中文输入不可用。日志："
	sed -n '1,20p' /tmp/rimeshim.log | sed 's/^/    /'
	say "  常见原因：① 没装 brise（/usr/share/rime-data 缺失）② schema 名不对 ③ 用户目录权限"
	kill "$RIME_PID" 2>/dev/null
	exit 1
fi
say "rimeshim 就绪（$(grep -m1 'schema' /tmp/rimeshim.log | sed 's/^\[rimeshim\] //')）"

# ---------- imbridge ----------
"$K/imbridge/imbridge" >/tmp/imbridge.log 2>&1 &
BRIDGE_PID=$!
sleep 1
if ! kill -0 "$BRIDGE_PID" 2>/dev/null; then
	fail "imbridge 退出了，中文与虚拟键盘都不可用。日志："
	sed -n '1,20p' /tmp/imbridge.log | sed 's/^/    /'
	say "  常见原因：① 别的输入法占着 input-method-v2（fcitx5/ibus）② 当前不是 niri 会话"
	kill "$RIME_PID" 2>/dev/null
	exit 1
fi

# ---------- keyboard ----------
python3 -u "$K/keyboard.py" >/tmp/keyboard.log 2>&1 &
KB_PID=$!

trap 'kill $KB_PID $BRIDGE_PID $RIME_PID 2>/dev/null' EXIT INT TERM
say "键盘就绪：rimeshim=$RIME_PID imbridge=$BRIDGE_PID keyboard=$KB_PID"
say "如果打不出中文，先跑 scripts/doctor.sh（它会逐项体检）"
wait $KB_PID
