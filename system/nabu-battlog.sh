#!/bin/sh
# /usr/lib/systemd/system-sleep/nabu-battlog.sh
#
# 记录每次睡眠前后（pre/post）的电量与 SLPI 崩溃计数，供事后换算待机功耗。
# 装法：sudo install -m755 system/nabu-battlog.sh /usr/lib/systemd/system-sleep/
#
# 注意：qcom-battery 的 charge_now 是由整数百分比反算的（8688 mAh × cap%），
# 分辨率只有 1%，所以短睡眠（<30 分钟）只能给出上界。
set -eu

B=/sys/class/power_supply/qcom-battery
LOG=/var/log/nabu-battery.log

case "${1:-}" in
    pre|post) ;;
    *) exit 0 ;;
esac

# 第二道保险：挂起前把 suspend 模式钉回 s2idle。
# 只有 nabu-sleep-mode.service 生效时这一步是空操作；如果那个单元因为排序问题没跑
# （mem_sleep 会显示 s2idle [deep]），这里能挡住"一次电源键就 deep 睡死"。
[ "$1" = pre ] && echo s2idle > /sys/power/mem_sleep 2>/dev/null || true

cap=$(cat "$B/capacity" 2>/dev/null || echo '?')
chg=$(cat "$B/charge_now" 2>/dev/null || echo '?')
vol=$(cat "$B/voltage_now" 2>/dev/null || echo '?')
slpi=$(dmesg 2>/dev/null | grep -c 'crash detected in slpi' || true)

printf '%s %-4s charge=%s voltage=%s cap=%s%% slpi_crashes=%s\n' \
    "$(date -Is)" "$1" "$chg" "$vol" "$cap" "$slpi" >> "$LOG"
