# P6 触摸手势层

niri 只有触摸板手势，触摸屏没有手势绑定（26.04 二进制里只有 `zwp_pointer_gesture_swipe_v1` 与 hot-corners）。
所以手势由 `gesture/gestures.py` 自己实现。

## 做法

被动读 `/dev/input/event3`（`NVTCapacitiveTouchScreen`）的 **MT-B** 事件流，
**不 grab 设备**，所以应用照常收到触摸、滚动不受影响。只统计"同时 3 指以上"的滑动。

user 在 `input` 组里，`crw-rw---- root:input` 可读。

## 手势表

| 手势 | 动作 |
| --- | --- |
| 3 指左右滑 | `switch-preset-column-width` / `-back`（窗口在 1/3 → 1/2 → 2/3 → 1 间切） |
| 3 指上滑 | `toggle-overview` |
| 3 指下滑 | `toggle-window-floating`（平铺 ↔ 浮动） |
| 4 指上下滑 | `focus-workspace-up` / `-down` |

判定：位移超过屏幕 16%，主轴位移要大于副轴 1.5 倍，时长 < 0.8s，触发后 0.45s 冷却。

## 坐标系

面板原始 1600×2560（竖），输出 `transform "90"`，所以：

- 屏幕横向 = 原始 **Y**（`screen_dx = +dy`）
- 屏幕纵向 = 原始 **X**（`screen_dy = -dx`）

如果方向相反（左右滑变成上下的效果），把 `scripts/run-keyboard.sh` 或环境变量里的
`GESTURE_ROTATE` 从 `90` 改成 `270` 即可。

## 自动化验证

`python3 tests/test_gestures.py` 用合成 evdev 事件跑 8 个用例（含"小位移不触发""斜向不触发"），
不需要触摸屏。真机方向验证需要手指滑一次，看 `/tmp/gestures.log` 里的
`[gesture] fingers=3 ... screen=(dx,dy)` 与 `→ niri msg action ...`。
