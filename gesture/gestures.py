#!/usr/bin/env python3
"""平板触摸手势守护进程。

被动读触摸屏 evdev（不 grab，不影响应用滚动/绘图），识别多指滑动后调用
`niri msg action`。只在 niri 会话里用。

手势（可在文件底部 ACTIONS 里改）：
  3 指左右滑 → 窗口列宽在预设间循环（1/3 → 1/2 → 2/3 → 1）
  3 指上滑   → 总览
  3 指下滑   → 浮动/平铺切换
  4 指上下滑 → 切换工作区

环境变量：GESTURE_ROTATE=90  屏幕旋转角度（触摸原始坐标 → 屏幕坐标）
          GESTURE_DEBUG=1    打印每次滑动
"""
import os
import struct
import subprocess
import sys
import time

DEV_NAME = os.environ.get("GESTURE_DEV", "NVTCapacitiveTouchScreen")
ROTATE = os.environ.get("GESTURE_ROTATE", "90")
DEBUG = os.environ.get("GESTURE_DEBUG", "") == "1"

EVENT_FMT = "llHHi"
EVENT_SIZE = struct.calcsize(EVENT_FMT)  # 24

ABS_MT_SLOT = 0x2F
ABS_MT_TRACKING_ID = 0x39
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
SYN_REPORT = 0

# 触摸面板原始分辨率（横屏后屏幕逻辑分辨率是 1280x800）
RAW_W, RAW_H = 1600, 2560

MIN_FINGERS = 3
H_THRESH = 0.16 * RAW_H   # 屏幕水平方向对应原始 Y
V_THRESH = 0.16 * RAW_W   # 屏幕垂直方向对应原始 X
MAX_DURATION = 0.8        # 秒，超过就不算手势（当成拖拽）
COOLDOWN = 0.45


def log(*a):
    print(*a, flush=True)


def find_device():
    for i in range(64):
        p = f"/sys/class/input/event{i}/device/name"
        try:
            with open(p) as f:
                if f.read().strip() == DEV_NAME:
                    return f"/dev/input/event{i}"
        except OSError:
            continue
    return None


def to_screen(dx, dy):
    """触摸原始坐标位移 → 屏幕坐标位移（按输出 transform 旋转）。"""
    if ROTATE == "90":
        return dy, -dx
    if ROTATE == "270":
        return -dy, dx
    if ROTATE == "180":
        return -dx, -dy
    return dx, dy


class Detector:
    def __init__(self):
        self.slots = {}          # slot -> [id, x, y]
        self.cur_slot = 0
        self.gesture = None      # 进行中的手势
        self.last_action = 0.0

    # ── 事件处理 ──
    def feed(self, etype, code, value):
        if etype == 3:  # EV_ABS
            s = self.slots.setdefault(self.cur_slot, [-1, 0, 0])
            if code == ABS_MT_SLOT:
                self.cur_slot = value
            elif code == ABS_MT_TRACKING_ID:
                s[0] = value
                if value < 0:
                    s[1] = s[2] = 0
            elif code == ABS_MT_POSITION_X:
                s[1] = value
            elif code == ABS_MT_POSITION_Y:
                s[2] = value
        elif etype == 0 and code == SYN_REPORT:
            self.on_frame()

    def active(self):
        return [s for s in self.slots.values() if s[0] >= 0]

    def on_frame(self):
        fingers = self.active()
        n = len(fingers)
        if self.gesture is None:
            if n >= MIN_FINGERS:
                cx = sum(f[1] for f in fingers) / n
                cy = sum(f[2] for f in fingers) / n
                self.gesture = {"n": n, "x0": cx, "y0": cy, "t0": time.monotonic(),
                                "cx": cx, "cy": cy}
            return

        if n >= MIN_FINGERS:
            self.gesture["cx"] = sum(f[1] for f in fingers) / n
            self.gesture["cy"] = sum(f[2] for f in fingers) / n
        else:
            self.finish()

    def finish(self):
        g, self.gesture = self.gesture, None
        if not g:
            return
        dt = time.monotonic() - g["t0"]
        dx = g["cx"] - g["x0"]
        dy = g["cy"] - g["y0"]
        sdx, sdy = to_screen(dx, dy)
        if DEBUG:
            log(f"[gesture] fingers={g['n']} dt={dt:.2f} raw=({dx:.0f},{dy:.0f}) screen=({sdx:.0f},{sdy:.0f})")
        if dt > MAX_DURATION or dt < 0.05:
            return
        if time.monotonic() - self.last_action < COOLDOWN:
            return

        n = g["n"]
        if abs(sdx) > H_THRESH and abs(sdx) > 1.5 * abs(sdy):
            if n == 3:
                act = "switch-preset-column-width" if sdx > 0 else "switch-preset-column-width-back"
            else:
                act = "focus-workspace-down" if sdx > 0 else "focus-workspace-up"
        elif abs(sdy) > V_THRESH and abs(sdy) > 1.5 * abs(sdx):
            if n == 3:
                act = "toggle-overview" if sdy < 0 else "toggle-window-floating"
            else:
                act = "focus-workspace-up" if sdy < 0 else "focus-workspace-down"
        else:
            return

        self.fire(act)

    def fire(self, action):
        self.last_action = time.monotonic()
        log(f"[gesture] → niri msg action {action}")
        env = dict(os.environ)
        env.setdefault("NIRI_SOCKET", find_socket())
        try:
            subprocess.run(["niri", "msg", "action", action], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
        except Exception as e:  # noqa: BLE001
            log(f"[gesture] action failed: {e}")


def find_socket():
    base = f"/run/user/{os.getuid()}"
    try:
        for name in sorted(os.listdir(base)):
            if name.startswith("niri.wayland-") and name.endswith(".sock"):
                return os.path.join(base, name)
    except OSError:
        pass
    return ""


def main():
    dev = find_device()
    if not dev:
        log(f"[gesture] device '{DEV_NAME}' not found")
        return 1
    log(f"[gesture] watching {dev} rotate={ROTATE} thresh=({H_THRESH:.0f},{V_THRESH:.0f})")
    det = Detector()
    with open(dev, "rb") as f:
        while True:
            data = f.read(EVENT_SIZE)
            if not data:
                break
            if len(data) < EVENT_SIZE:
                continue
            _sec, _usec, etype, code, value = struct.unpack(EVENT_FMT, data)
            det.feed(etype, code, value)
    return 0


if __name__ == "__main__":
    sys.exit(main())
