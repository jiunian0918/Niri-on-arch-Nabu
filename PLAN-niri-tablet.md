# niri 平板化改造计划（nabu / 小米平板 5）

> 目标机：`user@<tablet-ip>` · Arch Linux ARM aarch64 · 小米平板 5「nabu」SM8150 / Adreno 640 · 2560×1600
> 文档状态：草案 v1（2026-11-25）· 所有阶段默认「可回退到 GNOME」

---

## 0. 北极星指标（最终验收）

| 指标 | 目标值 |
|---|---|
| 日常操作（浏览 / 输入 / 切窗 / 清后台） | 全程只用手指，不接键鼠 |
| 空闲内存占用（登录后 5 分钟） | ≤ 600 MB（现状 GNOME ≈ 2.9 GB） |
| 键盘弹出 → 可打字 | ≤ 250 ms |
| 中文首候选出现 | ≤ 150 ms |
| 从锁屏到桌面 | ≤ 3 s |
| 崩溃恢复 | 合成器挂掉不影响 SSH，可一键切回 GNOME |

---

## 1. 现状与约束（已实测）

| 项 | 事实 | 影响 |
|---|---|---|
| 合成器 | `niri 26.04-1` 在 ALARM `extra`，原生 aarch64 包 | 无需自行编译 Rust |
| 协议 | 支持 `input-method-v2`、`virtual-keyboard-v1`、`text-input-v3`、`ext-session-lock`、`layer-shell`、`tablet-v2`、`screencopy`；**不支持** `wlr-virtual-keyboard` | wvkbd 不可用；squeekboard 只能与中文二选一 |
| 触摸 | `NVTCapacitiveTouchScreen`，标准 MT-B（slot/TRACKING_ID/X/Y/PRESSURE） | 多点手势可做 |
| 笔 | `NVTCapacitivePen` | Xournal++/Krita 压感可用 |
| 传感器 | **无加速度计**（iio 下只有 PMIC ADC） | 自动旋转不可行，固定横屏 |
| 平板模式 | `Nabu Tablet Mode Switch`（event6） | 可做键盘盖/形态联动 |
| 显示 | DSI-1 原生 1600×2560 竖屏 | 需 `transform 90` + `scale 2` → 逻辑 1280×800 |
| 输入法 | fcitx5 主包自带 `libvirtualkeyboard.so`；squeekboard 依赖 feedbackd | 两条 OSK 路线都具备基础件 |
| 网络 | mihomo(TUN) 常驻，GitHub 可达 | 拉源码/参考仓库无障碍 |

---

## 2. 架构总览

```
┌──────────────────────────────────────────────────────────┐
│ 登录层   GDM（保留作回退） → [P9] greetd + tuigreet        │
├──────────────────────────────────────────────────────────┤
│ 合成器   niri 26.04  (transform 90, scale 2, maximized)   │
├──────────────────────────────────────────────────────────┤
│ 外壳     waybar 顶栏 / fuzzel 启动器 / swaync|mako 通知    │
│          swaybg 壁纸 / gtklock 锁屏 / swayidle 空闲        │
│          TaskView（自研，清理后台）/ 手势守护（自研或 lisgd）│
├──────────────────────────────────────────────────────────┤
│ 输入     自研键盘（GTK4 + layer-shell）                    │
│          中文引擎：内嵌 librime（路线 β）或 fcitx5（路线 α）│
├──────────────────────────────────────────────────────────┤
│ 兼容     xdg-desktop-portal-gtk/gnome · xwayland-satellite │
└──────────────────────────────────────────────────────────┘
```

### 组件与内存预算

| 组件 | 形态 | 目标 RSS |
|---|---|---|
| niri | 常驻 | 120–180 MB |
| waybar | 常驻 | 50–70 MB |
| fcitx5（仅路线 α） | 常驻 | 70–100 MB |
| 自研键盘 | 常驻（可隐藏时释放 surface） | 40–70 MB |
| swaync / mako | 常驻 | 60–90 / 10–15 MB |
| TaskView | 按需启动 | ~50 MB（不进常驻） |
| 手势守护 | 常驻 | 5–10 MB |
| swaybg + 杂项 | 常驻 | 15 MB |

---

## 3. 阶段计划

### P0 · 基线与回退（0.5 h）

- 记录 `pacman -Qqe`、`systemctl get-default`、gdm 状态、当前内存/开机时间
- 备份 `/etc/pacman.conf`、`/etc/locale.conf`、`niri` 相关将改动的文件
- 确认 SSH 通道与 `niri msg` 调试通路

**交付物**：`docs/baseline.md`（含回退命令清单）
**验收**：任一阶段出问题，能在 2 分钟内恢复 GNOME
**回退**：`sudo systemctl start gdm`

---

### P1 · niri 最小可用（2–3 h）

- 安装 niri 及运行时依赖（`seatd`/logind 已具备）
- KDL 骨架：`output "DSI-1" { transform 90; scale 2; }`、`input { touchpad {} }`、基础键位
- **在 TTY 手动 `niri --session`**，不动 GDM
- 验证：触摸点击/拖拽、窗口滚动、overview（`Mod+O`）、手写笔、多显示器无

**交付物**：`~/.config/niri/config.kdl` v0、截图
**验收**：能开终端 + 浏览器，触摸可用，`niri msg windows` 有输出
**回退**：`Ctrl+Alt+F2` → `systemctl start gdm`
**风险**：Adreno 640 + smithay EGL（若黑屏，退回 GLES2/软件渲染排查）

---

### P2 · 基础外壳（4–6 h）

- waybar：顶栏 44 px、三区（启动器/工作区/标题 · 时钟 · 状态区）
- fuzzel（启动器）、swaybg（壁纸）、通知守护（先 mako，后评估 swaync）
- gtklock 锁屏、swayidle、grim/slurp 截图、wl-clipboard
- portal：`xdg-desktop-portal-gtk` + gnome（按 niri-portals.conf）
- 主题统一：libadwaita + adw-gtk3 + Papirus + Noto Sans CJK SC / Inter

**交付物**：`waybar/config.jsonc`、`style.css`、主题安装记录
**验收**：登录后不碰键盘，仅用手指完成「打开应用 / 锁屏 / 截图 / 看通知」
**回退**：单独关掉某个守护进程即可

---

### P3 · 输入法链路验证（决策门 G1，3–4 h）

两条路线并行压测：

- **路线 α**：fcitx5 占 `input-method-v2` + 自带 `virtualkeyboard` 插件当 OSK，自研键盘走 `virtual-keyboard-v1`
- **路线 β**：自研键盘直接占 `input-method-v2`（自动弹出/收起、光标位置精确），内嵌 **librime** 做拼音

需实测：
1. fcitx5 虚拟键盘在 niri 下能否显示、发键、与候选窗共存
2. 键盘占 `input-method-v2` 时，niri 是否在文本框聚焦时发 `activate`（决定能否自动弹出）
3. 候选窗定位是否跟随光标
4. 中文首候选延迟（rime vs fcitx5-pinyin）

**交付物**：`docs/ime-spike.md`（α 路线实验记录）、`docs/p3-imbridge.md`（β 实现与验证）
**验收**：能用一个最小 demo 在浏览器地址栏打出中文
**决策**：**G1 = β**（已完成）。α 实测失败：fcitx5 的 portal 与 IBus 两路 `ProcessKeyEvent` 全部 `handled=False`，外部喂键打不出字。
β 的 `imbridge` 已实现并在真机验证：`commit`/`preedit`/`key` 三条链路 + `activate`/`deactivate` 自动弹收全部通过（详见 `docs/p3-imbridge.md`）。

---

### P4 · 自研键盘 v0（3–5 天）

- GTK4 + `gtk4-layer-shell`，底部 docked 面板
- 布局：qwerty + 数字行 + 符号页 + 中英切换 + 退格/回车/空格
- 按键 → 协议发键（α）/ IM commit（β），**零进程 spawn**
- 自动弹出/收起（β 直接跟随 activate；α 用焦点启发式 + 顶栏按钮）
- 高度自适应、横屏安全区

**交付物**：`osk/` 源码、可执行二进制、安装单元
**状态（已完成，2026-11-25）**：`osk/imbridge/imbridge.c` + `osk/keyboard.py` 在真机 niri 会话内跑通——点键 → 应用收到字符（`nihaoA!1`），exclusive zone 300 使窗口从 724 自动缩到 424，键盘随焦点自动弹收。详见 `docs/p4-keyboard.md`。英文/数字/符号可用；**中文候选尚未接入**（见 P5）。
**验收**：纯触摸完成「搜索 → 输入中文 → 选中候选 → 提交」
**回退**：切回 squeekboard（仅英文）或 fcitx5 自带键盘

---

### P5 · 键盘 v1 + 不遮挡策略（3–4 天）

**状态（2026-11-25 已部分完成）**：中文链路打通——`osk/rimeshim/rimeshim.c`（librime 封装）+ 键盘候选条，真机验证 `nihao`+空格 → 应用出现「你好」，候选条出现时 exclusive zone 300→364、窗口 424→360 自动 reflow。详见 `docs/p5-rime.md`。剩余：长按符号、空格滑移光标、音效、主题、候选滚动。

- **中文引擎**：`librime`（`extra/librime 1:1.17.0-6` + `brise` 词库）+ 自写 C shim，键盘侧把拼音串交给 rime、拿回 preedit 与候选，选中后经 imbridge `commit`
- **不遮挡**：docked 面板使用 `exclusive zone`，配合 window-rule `open-maximized true`（fullscreen 会忽略工作区）
- 长按出符号/数字、空格左右滑移光标、双指移光标
- 候选条内联到键盘上沿（β 路线可完全自绘，风格统一）
- 主题：深浅色、圆角、按压反馈（音效替代马达）
- 键盘弹出时窗口 reflow 验证（浏览器/终端/GTK/Qt 各测一遍）

**验收**：任何应用里聚焦输入框，窗口自动让位，输入框始终可见
**风险**：个别应用不 reflow（固定尺寸窗口）→ 记录白名单，必要时临时浮动

---

### P6 · 手势层（2–3 天）

- 方案：优先 **lisgd**（AUR，libinput 触摸手势）；不够用则自研守护（Python/evdev + `niri msg`）
- 手势表：

| 手势 | 动作 | niri 调用 |
|---|---|---|
| 双指横滑 | 列宽循环 | `switch-preset-column-width` |
| 双指右边缘左拖 | 缩到 50% | `set-column-width "50%"` |
| 双指上滑 | overview | `toggle-overview` |
| 三指左右 | 切工作区 | `focus-workspace` |
| 长按 + 拖 | 移动浮动窗 | `move-floating-window` |
| 底部上滑 | TaskView | 启动 taskview |

**验收**：不看屏幕提示也能完成「切窗 / 缩窄 / 总览」
**风险**：lisgd 与 niri 抢设备；必要时用 `libinput` 独占 + 单独 seat 方案

---

### P7 · TaskView（安卓式清理后台，3–4 天）

- 触发：waybar `custom/overview` 按钮 → 启动 taskview
- 背景：`grim` 全屏快照 → 按 `niri msg --json windows` 的 geometry 裁剪缩略图
- 卡片：app_id 图标 + 标题 + 缩略图，横向排列（最近使用序）
- 交互：上滑关闭（`close-window --id N` + 飞出动画）、点按聚焦（`focus-window --id N`）、底部「全部清除」
- 性能：打开到出画面 ≤ 400 ms；关闭后进程退出

**验收**：连续开 6 个窗口，一次滑动清掉 3 个，剩余窗口状态不丢
**风险**：geometry 与截图坐标系换算（scale/transform 后）需校准

---

### P8 · 可分离键盘（2–3 天）

- docked ↔ floating 双形态，同一进程
- floating：`layer-shell overlay` + 动态 margin 实现拖动（Wayland 客户端不能自移 toplevel）
- 两指捏合缩放，键盘按宽度重排键位
- 切换手势：长按手柄 300 ms / 双指下滑甩出

**验收**：浮动键盘可拖到任意位置，不遮挡输入框，不抢焦点
**风险**：overlay 层与 TaskView 的层级冲突（用不同 namespace + 显式 raise）

---

### P9 · 会话与电源（2–3 h）

- greetd + tuigreet（保留 GDM unit 不删），可选自动登录
- swayidle：超时锁屏 / DPMS 关屏 / 挂起
- 亮度（brightnessctl）、音量（wpctl）、平板模式开关脚本
- 开机自启：waybar、通知、键盘、手势守护（systemd user units）

**验收**：重启后直接进 niri 桌面，锁屏/唤醒正常
**回退**：`systemctl disable greetd && systemctl enable --now gdm`

---

### P10 · 打磨与性能（3–5 天）

- 视觉：顶栏图标统一、动效时长曲线、启动器网格化（替换 fuzzel 或加 GTK4 启动器）
- 字体：中文 Noto Sans CJK SC、数字/标题 Inter、等宽 JetBrains Mono
- 性能审计：`systemd-cgtop`、`smem`、首屏时间、输入延迟（`evtest` + 打点）
- 目标：空闲 ≤ 600 MB，键盘弹出 ≤ 250 ms，整机温升与 GNOME 对比

**验收**：北极星指标全部达标或有明确取舍记录

---

### P11 · 固化（1–2 天）

- 所有配置纳入 git（本仓库）：`niri/ waybar/ osk/ taskview/ gestures/ systemd/`
- `install.sh` / `rollback.sh` 一键部署与回退
- `README.md`：架构图、按键/手势表、故障排查

**验收**：在干净 rootfs 上跑 `install.sh` 能复现整套环境

---

## 4. 决策门

| 门 | 时点 | 判定问题 | 不通过则 |
|---|---|---|---|
| **G1** | P3 结束 | 键盘走 α（fcitx5+虚拟键盘）还是 β（自研 IM + librime）？自动弹出是否可行？ | 退回 α，接受手动/启发式弹出 |
| **G2** | P5 结束 | 触摸打字速度与手感是否达到「可用」？ | 降低目标：保留 fcitx5 键盘做兜底 |
| **G3** | P7 结束 | TaskView 的截图裁剪方案是否够快够准？ | 退化为「图标+标题」卡片，不做缩略图 |

---

## 5. 风险登记

| # | 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|---|
| R1 | 输入法与 OSK 抢 `input-method-v2` 槽位 | 高 | 高 | P3 提前验证；β 路线从根上绕开 |
| R2 | Adreno 640 + smithay 渲染异常 | 中 | 高 | P1 就暴露；必要时 `WLR_RENDERER=gles2` / 软件渲染 |
| R3 | 触摸屏手势需自研，lisgd 不稳 | 中 | 中 | 顶栏按钮兜底；手势作为增强 |
| R4 | 键盘遮挡输入框（fullscreen 应用） | 中 | 中 | 强制 maximized；全屏应用白名单 |
| R5 | 无加速度计，无法自动旋转 | 确定 | 低 | 固定横屏 + 顶栏旋转按钮 |
| R6 | GDM→greetd 切换导致无法登录 | 中 | 高 | P9 最后做；保留 TTY + GDM unit |
| R7 | 个别应用不 reflow（固定尺寸） | 中 | 低 | 白名单 + 临时浮动 |
| R8 | 长时间使用发热/降频 | 低 | 中 | P10 压测，必要时降刷新率 |

---

## 6. 时间线（业余投入，按周）

| 周 | 阶段 | 里程碑 |
|---|---|---|
| W1 | P0 + P1 + P2 | 能在 niri 里用手指开应用、锁屏、截图 |
| W2 | P3 + P4 起步 | G1 决策完成，键盘能打中文 |
| W3 | P4 + P5 | 键盘可用，输入框不被遮挡 |
| W4 | P6 + P7 | 手势 + 清理后台 |
| W5 | P8 + P9 | 浮动键盘、开机自启 |
| W6 | P10 + P11 | 打磨、固化、文档 |

---

## 7. 回退预案（任何阶段）

```bash
# 1) 回 GNOME（不动数据）
sudo systemctl disable greetd 2>/dev/null; sudo systemctl enable --now gdm
# 2) niri 配置写坏：删掉 ~/.config/niri/config.kdl 即回默认
# 3) 完全重置 pacman 配置
sudo cp /etc/pacman.conf.bak-dsh /etc/pacman.conf
# 4) 网络异常（mihomo 影响）
sudo systemctl stop mihomo
```
