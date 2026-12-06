#!/bin/sh
# /usr/local/bin/nabu-battmon —— 每 5 分钟记一行电量，用于事后换算待机功耗。
#
# 为什么要这么测：qcom-battery 的 charge_now 是「8688 mAh × 整数百分比」反算的，
# 分辨率只有 1%（≈330 mWh）。短时间睡一觉根本看不出变化，只能给出 <1 W 这种上界。
# 连续记一整晚（或一整天）后，用百分比跳变的时刻做线性插值，就能把精度做到 ±60 mW。
#
# 用 system/nabu-battmon.timer 定时触发。
set -eu

B=/sys/class/power_supply/qcom-battery
LOG=/var/log/nabu-battery.log

cap=$(cat "$B/capacity" 2>/dev/null || echo '?')
chg=$(cat "$B/charge_now" 2>/dev/null || echo '?')
vol=$(cat "$B/voltage_now" 2>/dev/null || echo '?')
cur=$(cat "$B/current_now" 2>/dev/null || echo '?')
st=$(cat "$B/status" 2>/dev/null || echo '?')
slpi=$(dmesg 2>/dev/null | grep -c 'crash detected in slpi' || true)

printf '%s mon  charge=%s voltage=%s cap=%s%% current=%s status=%s slpi_crashes=%s\n' \
    "$(date -Is)" "$chg" "$vol" "$cap" "$cur" "$st" "$slpi" >> "$LOG"
