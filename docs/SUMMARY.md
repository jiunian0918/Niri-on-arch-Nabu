# 总览：从「GNOME 平板」到 niri 触摸桌面

一台小米平板 5（nabu）上把 GNOME 换成 niri，并补齐触摸、输入法、外壳、电源。
本文是整个改造的技术总览：**做了什么、为什么这么做、踩了哪些坑**。
每个阶段的详细记录在 `docs/p*.md`。

## 硬件与基线

| 项 | 值 |
|---|---|
| SoC / GPU | Snapdragon 855（SM8150）/ Adreno 640 |
| 面板 | DSI-1 1600×2560 @ 120Hz，需旋转 90° |
| 输入 | 电容触摸（MT-B）、笔（NVT）、**无加速度计** |
| 内存 | 11 GB |
| 改造前 | GNOME/Wayland，空闲 ~2.95 GB，gnome-shell 单进程 397 MB |

## 阶段总览

| 阶段 | 内容 | 产出 |
|---|---|---|
| P0 | 设备基线、备份、回退路径 | `docs/baseline.md` |
| P1 | niri 最小可用（旋转、缩放、窗口规则、键位） | `niri/config.kdl` |
| P2 | 桌面外壳（初始是 waybar 版） | `legacy/waybar-shell/` |
| P3 | 输入法架构决策 + `imbridge`（C，input-method-v2） | `osk/imbridge/` |
| P4 | 屏幕键盘 v0（GTK4 + layer-shell） | `osk/keyboard.py` |
| P5 | 中文输入（librime） | `osk/rimeshim/` |
| P6 | 触摸手势（evdev + niri msg） | `gesture/gestures.py` |
| P7 | 类 Android 最近任务 | `taskview/` |
| P8 | 键盘分体（左右两半） | `osk/keyboard.py` |
| P9 | 会话与电源（greetd 自动登录、logind、lockd） | `greetd/`、`system/`、`sleepd/` |
| P10 | 功耗优化 | `docs/p10-energy.md` |
| P11 | 换 Noctalia 外壳（waybar 退役） | `noctalia/`、`legacy/` |
| P12 | 自研锁屏（PAM + layer-shell） | `lock/lock.py` |
| P13 | 终端/浏览器/视频硬解选型 | `kitty/`、`foot/`、`mpv/`、`firefox/` |

## 关键技术决策

### 1. 键盘自己当输入法（而不是寄生成 fcitx5）

**试过并放弃**：让 fcitx5 通过 `zwp_input_method_v2`（或 IBus、XIM）接收其它键盘发的键。
实测在 niri 下 `ProcessKeyEvent` 始终返回 `handled=False`，一个字符都上不了屏。

**采用**：自研 `imbridge`（~400 行 C）直接实现 compositor 侧的输入法协议：

- 绑定 `zwp_input_method_manager_v2` → 收 `activate`/`deactivate`/`surrounding_text`/`content_type`
- 绑定 `zwp_virtual_keyboard_manager_v1` → 把按键作为**真实键盘事件**发给专注的应用
- `commit(serial)` 的 serial 必须等于已收到的 `done` 事件数（协议要求，写错就不上屏）

好处：不依赖任何 IME 框架，键盘可以 O(1) 查表发键，零子进程。

### 2. 中文走 librime，键盘只发字母

`rimeshim`（C，~300 行）薄封装 librime：`key/text/space/backspace/select/option/reset` →
返回 `{preedit, cursor, candidates, committed, schema}`。

坑：librime 1.17 的 API 与老文档不同（`initialize(traits)` 需传参、没有 `RIME_FREE_COMMIT` 宏），
opencc 的 `t2s.json` 版本不匹配会让**简体化静默失效**（候选全是繁体），必须把
`/usr/share/opencc/t2s.json` 拷到 rime 用户目录。

### 3. 不遮挡输入框靠 exclusive zone，而不是「猜高度」

键盘是 `layer-shell` 的 bottom-anchored 面板，`set_exclusive_zone(真实高度)`。
窗口 reflow 由 compositor 负责——不需要应用配合，也不需要监听焦点变化。

注意：gtk4-layer-shell 1.3 的 `set_anchor(LEFT|RIGHT)` **不会**拉伸 surface，
必须 `set_size_request(屏幕宽度, -1)` 手动钉死宽度，否则键盘只有屏幕 30% 宽。

### 4. 手势必须自己读 evdev

niri 26.04 只支持触摸**板**手势（libinput），触摸屏手势没有配置项。
`gesture/gestures.py` 被动读 `/dev/input/event3`（不 grab，应用照常收到触摸），
解析 MT-B 的 `SLOT/TRACKING_ID/POSITION_X/Y`，≥3 指进入状态机，结束后调 `niri msg action`。

坐标要按面板原始方向旋转：面板是竖着的 1600×2560，`ROTATE=90` → `(dx, dy) → (dy, -dx)`。

### 5. 锁屏不能用 swaylock/gtklock

它们走 `ext-session-lock-v1`，锁屏期间 **layer-shell 客户端不可交互**——
平板上没有实体键盘，锁上就再也解不开。

`lock/lock.py` 用 PAM 校验密码 + 自己的 layer-shell 面板 + 复用虚拟键盘输入。

### 6. 自动登录不要用 greetd 的 `[initial_session]`

`niri-session` 开头有 `if systemctl --user is-active niri.service; then exit 1`，
切换 DM 的瞬间旧会话还在，于是 `initial_session` 失败、greetd 掉进 greeter，平板上没桌面。
把 `[default_session]` 的 `command` 直接设为 `niri-session`、`user` 设为你的用户即可。

另外：会话存活时 `systemctl restart greetd` 会连撞 5 次 `start-limit-hit`，
救法是 `systemctl reset-failed greetd && systemctl start greetd`。

## 实测数据

### 功耗（电池 33.4 Wh）

| 场景 | 功耗 |
|---|---|
| 120Hz、亮度 73%、GNOME 遗留服务 | 3.96 W |
| 60Hz + 精简服务 | 3.65 W |
| 亮度 40% | 2.68 W |
| 关屏待机 | 1.01 W |

优化项：面板锁 60Hz、关掉 `xdg-desktop-portal-gnome`（−58 MB）、mask `displaylink`/`iio-sensor-proxy`、
WiFi 省电模式、背光权限修正（原先 `root:root 644`，亮度键一直是 `Operation not permitted`）。

### 内存

| 组件 | RSS |
|---|---|
| Noctalia | 277 MB |
| niri | 223 MB |
| lock.py | 177 MB |
| keyboard.py | 139 MB |
| wireplumber | 92 MB |
| rimeshim | 40 MB |

空闲总占用 ~2.0 GB（改造前 2.95 GB）。

### 视频硬解（VA-API via `/dev/video0`）

| 场景 | 软解 | 硬解 |
|---|---|---|
| ffmpeg 720p30 ×10 s | utime 1.941 s | **0.481 s** |
| mpv 1080p 循环播放 | CPU 57% | **38%** |
| Chrome 本地 720p | 109% | **66%** |

浏览器里只有 **Google Chrome**（`[nabu]` 仓库版）编译了 VA-API；Arch 的 `chromium` 没有，Firefox 不支持。

## 踩坑清单（跨阶段）

- **`pkill -f <字符串>` 会杀死 SSH 自己**——命令行里含同样的字符串，退出码 255、无输出。用 `pkill -x`。
- **gtk4-layer-shell 必须在 `import gi` 之前加载**：`ctypes.CDLL(..., RTLD_GLOBAL)`，否则
  `Failed to initialize layer surface ... linked after libwayland`。
- **niri 重载配置是 `load-config-file`**，没有 `reload-config`。
- **niri 不从 keycode 推导修饰键**：Shift 要显式发 `modifiers` 事件。
- **fuzzel 不接受中文 prompt**：`--prompt='电源  '` 直接报 `invalid prompt`，连 ini 都起不来。
- **`free` 的 used 不是进程占用**：`used = MemTotal − MemAvailable`，tmpfs 里的临时文件也算。
- **宿主 `/tmp` 每次工具调用都是新的私有目录**，跨调用要写工作区。
- **rsync 的 `--delete` 会删掉 `.wants/` 软链**：systemd 单元目录要 `--exclude '*.wants/'`。

## 目录对应关系

```
osk/imbridge/imbridge.c   input-method-v2 + virtual-keyboard（C）
osk/rimeshim/rimeshim.c   librime 封装（C）
osk/keyboard.py           键盘 UI（GTK4 + layer-shell）
lock/lock.py              锁屏（PAM）
sleepd/sleepd.py          空闲/电源策略
gesture/gestures.py       手势识别
taskview/taskview.py      最近任务
noctalia/config.toml      Noctalia 外壳
noctalia/plugins/         控制中心插件（60/120Hz 磁贴）
niri/config.kdl           niri 配置
scripts/                  部署与运维脚本
systemd/                  用户级 unit
```
