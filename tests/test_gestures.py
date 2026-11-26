#!/usr/bin/env python3
"""手势识别单元测试：喂合成 evdev 事件，检查选出的 niri 动作。

不需要触摸屏，也不会真的调用 niri（fire 被替换）。
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("gestures", os.path.join(ROOT, "gesture/gestures.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

SLOT, TID, PX, PY = 0x2F, 0x39, 0x35, 0x36
clock = [100.0]
g.time = type("FakeTime", (), {"monotonic": staticmethod(lambda: clock[0])})


def run(fingers_start, fingers_end, nf=3, steps=8, dt=0.02):
    """从起点滑到终点，返回触发的动作列表。"""
    fired = []
    g.Detector.fire = lambda self, action: fired.append(action)
    det = g.Detector()
    for slot in range(nf):
        det.feed(3, SLOT, slot)
        det.feed(3, TID, 100 + slot)
        det.feed(3, PX, fingers_start[slot][0])
        det.feed(3, PY, fingers_start[slot][1])
    det.feed(0, 0, 0)
    for i in range(1, steps + 1):
        clock[0] += dt
        for slot in range(nf):
            x0, y0 = fingers_start[slot]
            x1, y1 = fingers_end[slot]
            det.feed(3, SLOT, slot)
            det.feed(3, PX, int(x0 + (x1 - x0) * i / steps))
            det.feed(3, PY, int(y0 + (y1 - y0) * i / steps))
        det.feed(0, 0, 0)
    clock[0] += dt
    for slot in range(nf):
        det.feed(3, SLOT, slot)
        det.feed(3, TID, -1)
    det.feed(0, 0, 0)
    return fired


def three(dx, dy, nf=3, spread=150):
    start = [(500 + i * spread, 900 + i * 40) for i in range(nf)]
    end = [(x + dx, y + dy) for x, y in start]
    return start, end


def check(name, start, end, expect, nf=3):
    got = run(start, end, nf=nf)
    ok = got == [expect] if expect else got == []
    print(f"{'PASS' if ok else 'FAIL'} {name}: got={got} expect={expect}")
    return ok


def main():
    ok = True
    # 屏幕水平 = 原始 Y（transform 90）
    ok &= check("3 指右滑 → 列宽循环", *three(0, +700), "switch-preset-column-width")
    ok &= check("3 指左滑 → 列宽回退", *three(0, -700), "switch-preset-column-width-back")
    # 屏幕垂直 = 原始 -X
    ok &= check("3 指上滑 → 总览", *three(+700, 0), "toggle-overview")
    ok &= check("3 指下滑 → 浮动切换", *three(-700, 0), "toggle-window-floating")
    ok &= check("4 指上滑 → 上一工作区", *three(+700, 0, nf=4), "focus-workspace-up", nf=4)
    ok &= check("4 指下滑 → 下一工作区", *three(-700, 0, nf=4), "focus-workspace-down", nf=4)
    # 小位移不触发（避免和滚动冲突）
    ok &= check("小幅滑动不触发", *three(0, 120), None)
    ok &= check("斜向滑动不触发", *three(400, 400), None)
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
