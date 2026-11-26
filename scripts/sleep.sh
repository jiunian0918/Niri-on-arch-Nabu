#!/usr/bin/env bash
# 锁屏 + 挂起（s2idle）。
#
# 为什么是 s2idle 而不是 deep：linux-nabu 的 CHANGELOG 明确写着 7.3.5-3 起
# 「Defaulted suspend to s2idle to avoid deep auto-wake」——deep 会被各种 wakeup
# source 立刻唤醒（甚至自己醒不来）。另外 7.3.1-1 加了 pm_s2idle_set_wake_irq
# 的 300ms 宽限窗口，避免电源键松手瞬间就唤醒。
#
# 测试用：NABU_SLEEP_TEST_WAKE=40 sleep.sh  → 先设 40 秒 RTC 闹钟再挂起，
#         这样即使没人按键也会自己醒回来（不会把设备睡死拿不回来）。
set -u

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-1}"

# 0) 去抖兜底：刚刚（3 秒内）才从挂起里醒来的话，这次请求一律忽略。
#    电源键唤醒的那一下也会触发"按键 → 挂起"的调用链，没有这层保护就会
#    "醒一下立刻又睡"，表现为再也醒不来。
if journalctl -k --since "-3s" --no-pager 2>/dev/null | grep -q "PM: suspend exit"; then
	logger -t nabu-sleep "ignore suspend request (just resumed)"
	exit 0
fi

# 1) 锁屏层先上屏，再挂起（屏幕熄灭前用户看到的是锁屏而不是桌面）
if [ -x "$HOME/.local/share/niri-tablet/scripts/lock.sh" ]; then
	bash "$HOME/.local/share/niri-tablet/scripts/lock.sh" show >/dev/null 2>&1 || true
	sleep 0.35
fi

# 2) 可选：设一个 RTC 唤醒闹钟（仅测试用，正常使用不设）
if [ -n "${NABU_SLEEP_TEST_WAKE:-}" ]; then
	echo "arming rtc wake in ${NABU_SLEEP_TEST_WAKE}s"
	sudo -n rtcwake -m no -s "$NABU_SLEEP_TEST_WAKE" >/dev/null 2>&1 \
		|| echo "warning: rtcwake failed (need sudo)"
fi

# 3) s2idle（mem_sleep 已在开机时由 nabu-sleep-mode.service 写好，这里不再要 root）
logger -t nabu-sleep "suspending (mem_sleep=$(cat /sys/power/mem_sleep))"
systemctl suspend
