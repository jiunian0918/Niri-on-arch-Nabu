#!/usr/bin/env python3
"""电源键守护（root）：短按电源键 = 锁屏 + s2idle 挂起，带"唤醒去抖"。

为什么不用 logind 的 HandlePowerKey=suspend：
唤醒的那一次按键本身也会被当成"一次新的按键"，logind 立刻又发起挂起，
用户看到的就是"按一下醒了 → 立刻又灭屏 → 再也醒不来"。内核 linux-nabu 的
pm_s2idle_set_wake_irq 只解决"按下即醒"，解决不了"醒来即再睡"。

所以这里自己读 pm8941_pwrkey 的 evdev 事件，并用**三路独立信号**判断
"刚刚从挂起里醒过来"：

  1. 读事件循环的间隔 > 1s（s2idle 期间本进程被冻住，恢复后必然有明显 gap）
  2. /sys/power/suspend_stats/success_count 变化（内核侧的挂起计数）
  3. logind 的 PrepareForSleep(false)（第三重保险）

任一路触发都进入"唤醒保护期"：GRACE 秒内的按键全部丢弃；并且要求先看到
一次"释放"事件（swallow-until-release），确保"用来唤醒的那一下"不会被
当成"再睡一次"的指令。

logind 那边配置成 HandlePowerKey=ignore / HandlePowerKeyLongPress=poweroff，
长按仍然是强制关机的逃生口。

所有判断都写 /var/log/nabu-sleepd.log（重启后仍在），便于事后复盘。
"""

import glob
import os
import select
import struct
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

EV_KEY = 1
KEY_POWER = 116
EVENT_FMT = "llHHi"
EVENT_SIZE = struct.calcsize(EVENT_FMT)

GRACE = 8.0            # 唤醒后多少秒内忽略电源键（防"醒来立刻又睡"）
MIN_INTERVAL = 10.0    # 两次挂起之间的最小间隔
LOGPATH = "/var/log/nabu-sleepd.log"
SUSPEND_STATS = "/sys/power/suspend_stats/success_count"

last_resume = 0.0
last_action = 0.0
swallow = False        # 唤醒后等一次"释放"再接受新的短按
last_count = -1
lock = threading.Lock()


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"{stamp} [{time.monotonic():.3f}] [sleepd] {msg}"
    print(line, flush=True)
    try:
        with open(LOGPATH, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def read_success_count():
    try:
        with open(SUSPEND_STATS) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return -1


def find_pwrkey():
    """按设备名找电源键，找不到就退回 event0。"""
    for path in sorted(glob.glob("/sys/class/input/event*/device/name")):
        try:
            with open(path) as f:
                name = f.read().strip()
        except OSError:
            continue
        if "pwrkey" in name.lower() or "power" in name.lower():
            dev = "/dev/input/" + path.split("/")[4]
            return dev, name
    return "/dev/input/event0", "fallback-event0"


def mark_resume(reason):
    """记录"刚醒过来"，并进入 swallow 状态。"""
    global last_resume, swallow
    with lock:
        last_resume = time.monotonic()
        swallow = True
    log(f"resume via {reason}; ignoring power key for {GRACE}s (until release)")


def do_suspend():
    global last_action
    with lock:
        last_action = time.monotonic()
    log("short press -> lock + suspend")
    subprocess.run(["/usr/local/bin/nabu-lock-hook", "pre"], check=False)
    subprocess.run(["/usr/bin/systemctl", "suspend"], check=False)
    log("systemctl suspend returned")


def handle_press():
    # 下面 if 分支会给 swallow 赋值，必须在这里声明 global；否则 swallow 会被当成
    # 局部变量，读它的那行抛 UnboundLocalError，读线程直接死掉（表现为电源键完全没反应，
    # 2026-11-29 00:59 就踩过这个：sleepd 只剩主线程在跑）。
    global swallow
    now = time.monotonic()
    with lock:
        since_resume = now - last_resume
        since_action = now - last_action
        swallowing = swallow
    if swallowing:
        if since_resume > GRACE:
            # 唤醒后那次「释放」如果丢在休眠里，swallow 会永远卡 True，之后所有短按都被吞。
            # 超过宽限期就当它已经释放了。
            with lock:
                swallow = False
            log(f"swallow stale ({since_resume:.0f}s after wake), cleared")
        else:
            log(f"ignored press (waiting release after wake, woke {since_resume:.1f}s ago)")
            return
    if since_resume < GRACE:
        log(f"ignored press (woke up {since_resume:.1f}s ago)")
        return
    if since_action < MIN_INTERVAL:
        log(f"ignored press (only {since_action:.1f}s since last suspend)")
        return
    threading.Thread(target=do_suspend, daemon=True).start()


def handle_release():
    global swallow
    with lock:
        was = swallow
        swallow = False
    if was:
        log("key released -> swallow cleared")


def reader(dev):
    """读电源键事件，并在这里做挂起/唤醒检测。"""
    global last_count
    log(f"watching {dev}")
    try:
        fd = open(dev, "rb", buffering=0)
    except OSError as e:
        log(f"cannot open {dev}: {e}")
        return
    last_count = read_success_count()
    log(f"initial suspend success_count = {last_count}")
    prev = time.monotonic()
    while True:
        r, _, _ = select.select([fd], [], [], 0.2)
        now = time.monotonic()
        if now - prev > 1.0:
            mark_resume(f"loop gap {now - prev:.1f}s")
        prev = now
        count = read_success_count()
        if count >= 0 and count != last_count:
            log(f"suspend success_count {last_count} -> {count}")
            last_count = count
            mark_resume("suspend_stats")
        if not r:
            continue
        data = fd.read(EVENT_SIZE)
        if not data:
            continue
        try:
            sec, usec, etype, code, value = struct.unpack(EVENT_FMT, data)
        except struct.error:
            continue
        if etype != EV_KEY or code != KEY_POWER:
            continue
        log(f"pwrkey event value={value} at {sec}.{usec:06d}")
        if value == 1:
            handle_press()
        elif value == 0:
            handle_release()


def on_signal(_conn, _sender, _path, iface, signal, params):
    if iface != "org.freedesktop.login1.Manager" or signal != "PrepareForSleep":
        return
    sleeping = params.get_child_value(0).get_boolean()
    if not sleeping:
        mark_resume("logind PrepareForSleep(false)")


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    bus.signal_subscribe(
        "org.freedesktop.login1",
        "org.freedesktop.login1.Manager",
        "PrepareForSleep",
        "/org/freedesktop/login1",
        None,
        Gio.DBusSignalFlags.NONE,
        on_signal,
    )
    dev, name = find_pwrkey()
    log(f"start pwrkey={dev} ({name}) grace={GRACE}s interval={MIN_INTERVAL}s")
    threading.Thread(target=reader, args=(dev,), daemon=True).start()
    try:
        GLib.MainLoop().run()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
