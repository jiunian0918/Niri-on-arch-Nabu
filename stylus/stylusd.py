#!/usr/bin/env python3
"""手写笔桥接守护：把 NVT 电容笔重新导出成标准 tablet 设备（带压感/倾斜），并顺手做掌托抑制。

为什么需要：niri 里 `/dev/input/event4`（NVTCapacitivePen）被 libinput 当成「绝对定位的指针」，
客户端收不到 tablet tool 事件（GTK 的 GtkGestureStylus 一次都不触发），所以只能画鼠标指针。

做法：独占抓取原始设备（EVIOCGRAB），把坐标从 0..12799/0..20479 归一成面板像素
（0..1599/0..2559），连同 PRESSURE / TILT / BTN_TOOL_PEN / BTN_TOUCH 一起通过 uinput
重新导出成 "nabu-stylus"（INPUT_PROP_DIRECT + BUS_VIRTUAL）。libinput 会把它识别为
tablet tool，压感和倾斜就能到达 rnote 等应用。

环境变量：
  PEN_DEV     原始笔设备         默认 /dev/input/event4
  TOUCH_DEV   触摸屏设备         默认 /dev/input/event3
  PANEL_W/H   面板原生分辨率     默认 1600 / 2560
  ROTATE      额外预旋转 0/90/180/270（默认 0，交给合成器处理输出变换）
  PALM        1=笔在范围内时独占触摸屏（掌托抑制），0=关闭，默认 1
  IDLE_RELEASE 笔静默多少秒后强制释放触摸，默认 3.0
  PEN_MOUSE   1=把笔当鼠标用：笔尖按住不动 HOLD 毫秒 → 右键（Windows 式长按右键），默认 1
  PEN_HOLD_MS 长按判定时间，默认 650
  PEN_SLOP    长按期间允许的抖动（面板像素），超过就算拖动，默认 14
  PEN_RCLICK_DELAY_MS 抬笔后多少毫秒补发右键（要等合成器把左键抬起派发完），默认 150
"""
import os, select, struct, sys, time

from evdev import AbsInfo, UInput, InputDevice, ecodes as e

PEN_DEV = os.environ.get("PEN_DEV", "/dev/input/event4")
TOUCH_DEV = os.environ.get("TOUCH_DEV", "/dev/input/event3")
PANEL_W = int(os.environ.get("PANEL_W", "1600"))
PANEL_H = int(os.environ.get("PANEL_H", "2560"))
SWAP = os.environ.get("SWAP", "1") == "1"   # 交换 X/Y（本机面板 90° 变换，niri 会再转一次）
PALM = os.environ.get("PALM", "1") == "1"
IDLE = float(os.environ.get("IDLE_RELEASE", "3.0"))
MOUSE = os.environ.get("PEN_MOUSE", "1") == "1"
HOLD = float(os.environ.get("PEN_HOLD_MS", "650")) / 1000.0
SLOP = float(os.environ.get("PEN_SLOP", "14"))
RCLICK_DELAY = float(os.environ.get("PEN_RCLICK_DELAY_MS", "150")) / 1000.0
# libinput 要求 tablet 的 ABS_X/Y 带分辨率（units/mm），否则直接报
# "missing tablet capabilities: resolution" 并忽略设备
RES_X = int(os.environ.get("RES_X", "11"))  # 1600px / 148mm
RES_Y = int(os.environ.get("RES_Y", "11"))  # 2560px / 236mm

EVIOCGRAB = 0x40044590


def say(msg):
    print(f"[stylus] {msg}", flush=True)


def make_uinput():
    caps = {
        e.EV_KEY: [e.BTN_TOOL_PEN, e.BTN_TOUCH, e.BTN_STYLUS, e.BTN_STYLUS2],
        e.EV_ABS: [
            (e.ABS_X, AbsInfo(0, 0, PANEL_W - 1, 0, 0, RES_X)),
            (e.ABS_Y, AbsInfo(0, 0, PANEL_H - 1, 0, 0, RES_Y)),
            (e.ABS_PRESSURE, AbsInfo(0, 0, 4095, 0, 0, 0)),
            (e.ABS_TILT_X, AbsInfo(0, -60, 60, 0, 0, 0)),
            (e.ABS_TILT_Y, AbsInfo(0, -60, 60, 0, 0, 0)),
            (e.ABS_DISTANCE, AbsInfo(0, 0, 1, 0, 0, 0)),
        ],
    }
    ui = UInput(caps, name="nabu-stylus", version=1,
                input_props=[e.INPUT_PROP_DIRECT])
    return ui


def make_mouse():
    """只发按键的虚拟鼠标，用来补「长按＝右键」；指针位置由合成器自己维护。"""
    caps = {e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT], e.EV_SYN: []}
    return UInput(caps, name="nabu-pen-mouse", version=1)


def main():
    pen = InputDevice(PEN_DEV)
    ax = pen.absinfo(e.ABS_X).max
    ay = pen.absinfo(e.ABS_Y).max
    say(f"pen: {pen.name} abs_x=0..{ax} abs_y=0..{ay} swap={SWAP}")

    pen.grab()
    say("grabbed raw pen")

    touch = None
    grabbed_touch = False
    if PALM:
        try:
            touch = InputDevice(TOUCH_DEV)
        except Exception as exc:
            say(f"palm: no touch device ({exc})")
            touch = None

    ui = make_uinput()
    say(f"uinput: nabu-stylus {PANEL_W}x{PANEL_H} swap={SWAP} palm={PALM}")

    # 状态：每次 SYN_REPORT 把「当前有效值」成对写出去。
    # 早期版本按事件逐条转发、还丢了 ABS_X，导致笔画断续且越快断得越多。
    st = {e.ABS_X: 0, e.ABS_Y: 0, e.ABS_PRESSURE: 0, e.ABS_TILT_X: 0,
          e.ABS_TILT_Y: 0, e.ABS_DISTANCE: 1}
    dirty = set()
    keys = []

    def map_xy(x, y):
        # 原始 0..ax / 0..ay（面板原生竖屏 1600x2560 的 8 倍）
        nx = x / (ax + 1)
        ny = y / (ay + 1)
        if SWAP:
            # niri 26.04 在 90° 输出变换下把笔的 x/y 弄反了（wev 实测：
            # 屏幕上横划 → 事件 y 变化 835px、x 只变 57px），这里先翻转一次抵消。
            # 量程仍用竖屏原生比例，避免 niri 的 keep_ratio 把坐标放大约 2.56 倍。
            # 实测（wev）：屏幕上向右划 → 事件 y 递减；向下划 → 事件 x 递增。
            # 即 niri 把设备坐标直接当成屏幕坐标，少做了一次 90° 旋转，
            # 这里补上：screen_x = 1 - ny，screen_y = nx。
            return int((1.0 - ny) * (PANEL_W - 1)), int(nx * (PANEL_H - 1))
        return int(nx * (PANEL_W - 1)), int(ny * (PANEL_H - 1))

    mouse = make_mouse() if MOUSE else None
    if mouse:
        say(f"mouse: nabu-pen-mouse (long-press {int(HOLD*1000)}ms -> right click)")
    tip_down = False
    tip_t = 0.0
    tip_pos = (0, 0)
    fired = False
    pending_right_at = 0.0
    last_pen = time.monotonic()
    stat_t = time.monotonic()
    n_raw = n_syn = 0
    while True:
        r, _, _ = select.select([pen.fd], [], [], 0.05 if (tip_down or pending_right_at) else 0.5)
        now = time.monotonic()
        if r:
            try:
                events = list(pen.read())
            except OSError:
                continue
            for ev in events:
                n_raw += 1
                last_pen = now
                t, c, v = ev.type, ev.code, ev.value
                if t == e.EV_ABS and c in st:
                    st[c] = v
                    dirty.add(c)
                elif t == e.EV_KEY:
                    keys.append((c, v))
                    if c == e.BTN_TOUCH:
                        was_down, tip_down = tip_down, bool(v)
                        if v:
                            tip_t = now
                            tip_pos = map_xy(st[e.ABS_X], st[e.ABS_Y])
                            fired = False
                        elif was_down and fired and mouse:
                            # 长按后抬起：延迟一点再发右键，等合成器把「左键抬起」派发完，
                            # 否则右键会被仍在按下状态的手势吞掉。
                            pending_right_at = now + RCLICK_DELAY
                    if c == e.BTN_TOOL_PEN and touch is not None:
                        if v and not grabbed_touch:
                            ioctl_grab(touch, 1)
                            grabbed_touch = True
                            say("palm: grab touch")
                        elif not v and grabbed_touch:
                            ioctl_grab(touch, 0)
                            grabbed_touch = False
                            say("palm: release touch")
                elif t == e.EV_SYN and c == e.SYN_REPORT:
                    n_syn += 1
                    for c2, v2 in keys:
                        ui.write(e.EV_KEY, c2, v2)
                    keys.clear()
                    if e.ABS_X in dirty or e.ABS_Y in dirty:
                        ex, ey = map_xy(st[e.ABS_X], st[e.ABS_Y])
                        ui.write(e.EV_ABS, e.ABS_X, ex)
                        ui.write(e.EV_ABS, e.ABS_Y, ey)
                    for c2 in (e.ABS_PRESSURE, e.ABS_TILT_X, e.ABS_TILT_Y, e.ABS_DISTANCE):
                        if c2 in dirty:
                            ui.write(e.EV_ABS, c2, st[c2])
                    dirty.clear()
                    ui.syn()

        if mouse and pending_right_at and now >= pending_right_at:
            pending_right_at = 0.0
            mouse.write(e.EV_KEY, e.BTN_RIGHT, 1)
            mouse.syn()
            time.sleep(0.03)
            mouse.write(e.EV_KEY, e.BTN_RIGHT, 0)
            mouse.syn()
            say("mouse: right click sent")

        if (mouse and tip_down and not fired
                and now - tip_t >= HOLD):
            ex, ey = map_xy(st[e.ABS_X], st[e.ABS_Y])
            if abs(ex - tip_pos[0]) <= SLOP and abs(ey - tip_pos[1]) <= SLOP:
                fired = True      # 抬起时补一个右键
                say("mouse: hold detected, right click on lift")
            else:
                fired = True      # 拖动，不触发

        if now - stat_t >= 5.0:
            say(f"rate: raw={n_raw/5.0:.0f}/s syn={n_syn/5.0:.0f}/s st=({st[e.ABS_X]},{st[e.ABS_Y]})")
            stat_t, n_raw, n_syn = now, 0, 0

        if grabbed_touch and now - last_pen > IDLE:
            ioctl_grab(touch, 0)
            grabbed_touch = False
            say(f"palm: release touch (idle {IDLE}s)")


def ioctl_grab(dev, on):
    import fcntl
    try:
        fcntl.ioctl(dev.fd, EVIOCGRAB, on)
    except OSError as exc:
        say(f"grab touch failed: {exc}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
