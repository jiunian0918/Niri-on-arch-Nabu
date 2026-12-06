#!/bin/bash
# 中文输入链路体检（在平板本机、niri 会话内运行，不需要 root）
#
#   bash scripts/doctor.sh
#
# 逐项检查：会话环境 → 依赖包 → rime 数据 → 三件套进程/socket → IM 槽位占用
# → 日志错误 → 一次真实的「拼音 → 上屏」功能测试。
# 每项 FAIL 后面都直接给出该做什么。
set -u
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
K=$HOME/.local/share/niri-tablet/osk
RIME_SOCK=$XDG_RUNTIME_DIR/niri-tablet-rime.sock
BR_SOCK=$XDG_RUNTIME_DIR/niri-tablet-imbridge.sock

pass=0; fail=0; warn=0
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; pass=$((pass+1)); }
no()   { printf '  \033[31m✗\033[0m %s\n' "$*"; fail=$((fail+1)); }
hint() { printf '      \033[36m→ %s\033[0m\n' "$*"; }
meh()  { printf '  \033[33m!\033[0m %s\n' "$*"; warn=$((warn+1)); }

# SSH 进来跑时 WAYLAND_DISPLAY 是空的：从 niri 的 IPC socket 名字反推
# （/run/user/1000/niri.wayland-1.902.sock -> wayland-1），体检本身不该因此报错
if [ -z "${WAYLAND_DISPLAY:-}" ]; then
	ns=$(ls /run/user/"$(id -u)"/niri.wayland-*.sock 2>/dev/null | head -1)
	if [ -n "$ns" ]; then
		cand=$(basename "$ns" .sock | sed -E 's/^niri\.(.*)\.[0-9]+$/\1/')
		if [ -n "$cand" ]; then export WAYLAND_DISPLAY="$cand"; meh "WAYLAND_DISPLAY 未设置，已推断为 $cand"; fi
	fi
fi

echo "=== 1. 会话环境 ==="
if [ -n "${WAYLAND_DISPLAY:-}" ]; then ok "WAYLAND_DISPLAY=$WAYLAND_DISPLAY"; else no "WAYLAND_DISPLAY 为空（不是在图形会话里跑的）"; fi
if pgrep -x niri >/dev/null; then ok "niri 在跑"; else no "niri 没在跑 —— 这套东西只能在 niri 会话里用"; fi
sock=$(ls /run/user/"$(id -u)"/niri.wayland-*.sock 2>/dev/null | head -1)
if [ -n "$sock" ]; then ok "niri IPC: $sock"; else meh "找不到 niri IPC socket（niri msg 可能不可用）"; fi

echo "=== 2. 依赖包 ==="
for p in librime brise gtk4 gtk4-layer-shell python-gobject json-c; do
	if pacman -Qq "$p" >/dev/null 2>&1; then ok "$p $(pacman -Q "$p" | cut -d' ' -f2)"; else
		no "缺包 $p"; [ "$p" = librime ] || [ "$p" = brise ] && hint "sudo pacman -S --needed librime brise"; fi
done
pacman -Qq opencc >/dev/null 2>&1 && ok "opencc（简繁转换）" || meh "没装 opencc —— 候选词可能全是繁体"

echo "=== 3. rime 数据 ==="
[ -d /usr/share/rime-data ] && ok "/usr/share/rime-data 存在" || { no "缺 /usr/share/rime-data"; hint "sudo pacman -S --needed brise"; }
[ -f /usr/share/rime-data/luna_pinyin.schema.yaml ] && ok "luna_pinyin 方案存在" || { no "缺 luna_pinyin.schema.yaml"; hint "装 brise"; }
d=$HOME/.local/share/niri-tablet/rime
[ -d "$d" ] && ok "用户目录 $d" || { no "缺用户目录 $d"; hint "跑一次 scripts/run-keyboard.sh 会自动建"; }
[ -f "$d/default.custom.yaml" ] && ok "default.custom.yaml（候选页大小）已部署" || meh "default.custom.yaml 没部署（只影响每页候选数）"
if [ -f "$d/opencc/t2s.json" ]; then
	if grep -q '"ocd2"\|\.ocd2' "$d/opencc/t2s.json" 2>/dev/null || [ "$(stat -c%s "$d/opencc/t2s.json")" -gt 1000 ]; then
		ok "opencc/t2s.json 已换新（简繁转换可用）"
	else meh "opencc/t2s.json 可能是旧格式，候选会偏繁体"; fi
else meh "没有 opencc/t2s.json（候选可能全繁体）"; hint "确认 /usr/share/opencc/t2s.json 存在，然后重启键盘"; fi

echo "=== 4. 可执行文件 ==="
for b in "$K/rimeshim/rimeshim" "$K/imbridge/imbridge"; do
	if [ ! -x "$b" ]; then no "缺 $b"; hint "make -C osk/imbridge && make -C osk/rimeshim"; continue; fi
	arch=$(file -b "$b")
	case "$arch" in *aarch64*|*ARM*) ok "$(basename "$b") 架构正确";; *) no "$(basename "$b") 架构不对: $arch"; hint "make -B 重新编译";; esac
done

echo "=== 5. 三件套进程 ==="
for name in rimeshim imbridge; do
	if pgrep -x "$name" >/dev/null; then ok "$name 在跑 (pid $(pgrep -x "$name" | tr '\n' ' '))"; else
		no "$name 没在跑"; hint "bash ~/.local/share/niri-tablet/scripts/run-keyboard.sh"; fi
done
kp=$(for p in $(pgrep -x python3 2>/dev/null); do tr '\0' ' ' </proc/$p/cmdline 2>/dev/null | grep -q 'osk/keyboard.py' && echo "$p"; done)
[ -n "$kp" ] && ok "keyboard.py 在跑 (pid $kp)" || { no "keyboard.py 没在跑"; hint "同上，跑 run-keyboard.sh"; }
[ -S "$RIME_SOCK" ] && ok "rime socket 存在" || { no "缺 rime socket $RIME_SOCK"; hint "rimeshim 没起来，看 /tmp/rimeshim.log"; }
[ -S "$BR_SOCK" ] && ok "imbridge socket 存在" || { no "缺 imbridge socket $BR_SOCK"; hint "imbridge 没起来，看 /tmp/imbridge.log"; }

echo "=== 6. IM 槽位占用（input-method-v2 只能有一个主人）==="
if pgrep -x fcitx5 >/dev/null; then no "fcitx5 在跑，它会抢走输入法槽位（imbridge 就收不到焦点）"; hint "pkill -x fcitx5，或 systemctl --user disable --now fcitx5"; else ok "没有 fcitx5 抢占"; fi
if pgrep -x ibus-daemon >/dev/null; then meh "ibus-daemon 在跑（一般不影响 imbridge，但建议确认）"; fi

echo "=== 7. 日志里的硬错误 ==="
check_log() {
	[ -f "$1" ] || { meh "没有 $1"; return; }
	if grep -qiE "error|fail|失败|cannot|No such" "$1"; then no "$1 有错误行："; grep -iE "error|fail|失败|cannot|No such" "$1" | tail -3 | sed 's/^/      /'; else ok "$1 无错误"; fi
}
check_log /tmp/rimeshim.log
check_log /tmp/imbridge.log
check_log /tmp/keyboard.log

echo "=== 8. 功能测试：拼音 nihao + 空格 → 你好 ==="
if [ -S "$RIME_SOCK" ]; then
	python3 - "$RIME_SOCK" <<'PY'
import json, socket, sys
path = sys.argv[1]
def call(c):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(5); s.connect(path)
    s.sendall((json.dumps(c) + "\n").encode())
    buf = b""
    while b"\n" not in buf:
        chunk = s.recv(65536)
        if not chunk: break
        buf += chunk
    s.close()
    return json.loads(buf.split(b"\n", 1)[0]) if buf else {}
try:
    resp = call({"cmd": "reset"})
    for k in "nihao":
        resp = call({"cmd": "key", "keysym": ord(k)})
    resp = call({"cmd": "space"})
    committed = resp.get("committed", "")
    if "你好" in committed:
        print("  \033[32m✓\033[0m rimeshim 正常：nihao → " + committed); sys.exit(0)
    print("  \033[31m✗\033[0m rimeshim 没输出中文，返回：" + json.dumps(resp, ensure_ascii=False)); sys.exit(1)
except Exception as e:
    print("  \033[31m✗\033[0m 连不上 rimeshim：" + repr(e)); sys.exit(1)
PY
	if [ $? -ne 0 ]; then
		hint "看 /tmp/rimeshim.log；常见是 schema 没编好（首次部署要几十秒）或 brise 缺失"
	fi
else
	no "跳过（没有 rime socket）"
fi

echo
echo "=== 结果：$pass 项通过 / $fail 项失败 / $warn 项需留意 ==="
[ "$fail" -eq 0 ] && echo "链路完整。若仍打不出中文：确认键盘上「中/英」是中文态（按钮显示“中”），并在 Rnote/编辑器里点一下输入框让 imbridge 收到焦点。" || echo "先按上面 ✗ 行的提示修，再重跑本脚本。"
