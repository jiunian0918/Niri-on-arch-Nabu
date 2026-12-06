# Niri on Arch Nabu — 把小米平板 5 变成一台能用的 Linux 平板

给 **小米平板 5（nabu）** 上跑 Arch Linux ARM 的设备，装一套**纯触摸可用**的 niri 桌面：
自研屏幕键盘、中文输入、触摸手势、手写笔、自动旋转、类 Android 的控制中心与电源/睡眠策略。

写给「平板装了 Linux，但没键盘就等于砖」的那批人。

![桌面](docs/img/desktop.png)

| 控制中心 | 虚拟键盘 |
|---|---|
| ![控制中心](docs/img/control-center.png) | ![键盘](docs/img/keyboard.png) |

---

## 为什么需要它

niri 是很好的滚动平铺合成器，但它的输入模型是**键盘优先**：切列宽、关窗口、浮动、概览全靠快捷键。
平板没有实体键盘，于是「点开一个应用之后怎么关掉」都成了问题。这个仓库补上这一层：

| 缺口 | 做法 |
|---|---|
| 没有键盘 | 自研 GTK4 屏幕键盘（layer-shell 底部 dock，可收起、可分体） |
| 没有中文输入 | 键盘直接持有 `zwp_input_method_manager_v2`，中文交给 librime |
| 键盘挡住输入框 | layer-shell exclusive zone，窗口自动 reflow |
| 不会快捷键 | 三指手势：切列宽 / 概览 / 浮动 / 切工作区 |
| 关不掉窗口 | 顶栏 ✕、Esc、概览滑动关闭、电源键菜单 |
| 桌面太素 | Noctalia 外壳：顶栏、控制中心、通知、WiFi/蓝牙/电量 |
| 平板特有硬件 | 自动旋转（iio-sensor-proxy）、手写笔（压感 + 掌托）、电源键短按睡眠 |

## 特性

- **屏幕键盘**：QWERTY（含 Tab/Esc/Ctrl/左右 Shift/Enter）、数字符号层、中英切换、候选条 10 词 + 删除键、**左右分体**、**收起成小胶囊**、Ctrl 粘滞键
- **中文输入**：librime（`luna_pinyin_simp` + opencc 简体），候选点选、`,` `.` 直接上屏中文标点
- **自动弹收**：输入框聚焦 → 键盘升起；失焦 → 收起（`input-method-v2` activate/deactivate）
- **手势**：3 指左右 = 列宽档位，3 指上 = 概览，3 指下 = 浮动/平铺，4 指上下 = 切工作区
- **手写笔**：uinput 桥接 + 掌托抑制（落笔时独占触摸屏）+ 长按 650 ms 出右键
- **自动旋转**：`iio-sensor-proxy` → `niri msg output transform`，控制中心可锁方向
- **睡眠/锁屏**：电源键短按 → 先锁屏再 s2idle（`mem_sleep` 强制 s2idle，deep 会睡死）；空闲 5 分钟关屏、15 分钟锁屏
- **能耗**：50% 亮度、60 Hz、WiFi 省电、蓝牙关闭、不装 GNOME 的 portal；实测亮屏约 2.5 W、关屏约 1 W
- **终端/浏览器**：kitty（触摸滚动带惯性）+ foot 备选，Chrome（唯一支持 VA-API 硬解的浏览器）、Firefox 调优
- **中文环境**：`zh_CN.UTF-8` + Noto Sans CJK SC 字体优先级 + niri `environment{}`

## 硬件与系统

| 项 | 值 |
|---|---|
| 设备 | 小米平板 5（nabu，SM8150 / Adreno 640） |
| 系统 | Arch Linux ARM aarch64，内核 `linux-nabu`（7.3.x，`IgnorePkg` 锁住） |
| 面板 | DSI-1 1600×2560 @ 120Hz；旋转 90°、scale 1.75 → **逻辑 1462×914** |
| 输入 | `NVTCapacitiveTouchScreen`（MT-B）、`NVTCapacitivePen`、无加速度计（靠 SensorProxy） |
| 合成器 | niri 26.04 |
| 桌面外壳 | Noctalia（C++ / Wayland + GLES，用 Release 里的预编译二进制） |
| 空闲内存 | 约 1.7–2.0 GB / 11 GB |

## 架构

```
┌─────────────────────────────────────────────────────────────┐
│ niri 26.04（Wayland 合成器，滚动平铺 + layer-shell）         │
│                                                             │
│  Noctalia 顶栏/控制中心   keyboard.py（GTK4 键盘）           │
│        │  IPC                   │ unix socket               │
│        ▼                        ▼                           │
│  rotate.py / gestures.py   imbridge ── input-method-v2 ──┐   │
│  stylusd（uinput 桥）           │                         │   │
│                                 └─ rimeshim（librime）    │   │
│                                                           ▼   │
│                                                     应用窗口  │
└─────────────────────────────────────────────────────────────┘
```

## 快速开始

```bash
# 一键（全部在平板上执行，不需要开发机）
git clone https://github.com/jiunian0918/Niri-on-arch-Nabu.git && cd Niri-on-arch-Nabu
bash scripts/install.sh          # 交互式；-y 全自动，--no-reboot 不重启

# —— 下面是它内部做的事，手工分步执行也等价 ——

# 1) 依赖
sudo pacman -S --needed $(grep -v '^#' scripts/packages.txt | tr '\n' ' ')

# 2) 免编译组件
bash scripts/install-prebuilt.sh          # imbridge / rimeshim（仓库内 prebuilt/，146 KB）
bash scripts/install-noctalia.sh          # Noctalia 外壳（Release 拉 34 MB，校验 sha256）

# 3) 配置进用户目录 + 启用用户单元
bash scripts/deploy.sh
bash scripts/install-user.sh

# 4) 系统部分（udev / polkit / logind / s2idle / 中文 locale / greetd 自动登录）
sudo bash scripts/install-system.sh
sudo bash scripts/install-system-extra.sh
sudo reboot

# 5) 体检
bash scripts/doctor.sh
```

详细步骤与故障排查见 [DEPLOY.md](DEPLOY.md)。

**整条链路都不需要编译**：

- `prebuilt/imbridge`、`prebuilt/rimeshim`：aarch64 ELF，随仓库提供（146 KB）
- `noctalia`（约 34 MB）：放在 [Release](https://github.com/jiunian0918/Niri-on-arch-Nabu/releases/latest) 里，
  `scripts/install-noctalia.sh` 会下载 + 校验 sha256 + 装到 `~/.local/bin`

两个二进制都由 CI 从本仓库/上游源码编出（`.github/workflows/release-aarch64.yml` 用 qemu-user，
`release-noctalia.yml` 用 GitHub 的原生 arm64 runner），打 `v*` tag 会自动重编发版。
真要自己编：`FORCE_BUILD=1 bash scripts/build.sh c`、`bash scripts/install-noctalia.sh --build`（约 55 分钟）。

## 仓库结构

```
niri/         niri 配置（输出旋转/缩放、手势相关 bind、窗口规则、environment）
osk/          屏幕键盘 keyboard.py + imbridge(C) + rimeshim(C) + rime 配置
noctalia/     Noctalia 配置 + 自写插件（刷新率/护眼/旋转/常亮/截屏/锁屏）
gesture/      三指/四指手势守护
stylus/       手写笔桥接 + 掌托抑制
rotate/       自动旋转守护
lock/         锁屏浮层（不用 ext-session-lock，保证键盘可用）
sleepd/       电源键/睡眠守护
system/       udev / polkit / systemd 系统单元
systemd/      用户单元（keyboard/rotate/noctalia/…）
envd/         environment.d（LANG）
scripts/      deploy / doctor / build / install-* / 各功能开关脚本
prebuilt/     aarch64 预编译组件（C 部分；外壳走 Release）
docs/         分阶段设计与踩坑记录
```

## 文档

| 文档 | 内容 |
|---|---|
| `docs/install.md` | 从零安装（依赖、Noctalia、greetd、验证） |
| `docs/SUMMARY.md` | 阶段总览 + 关键决策与实测数据 |
| `docs/p4-keyboard.md` | 键盘设计与布局 |
| `docs/p5-rime.md` | 中文输入链路 |
| `docs/p6-gestures.md` | 手势阈值与坐标映射 |
| `docs/p9-session.md` | greetd / 电源 / 锁屏 |
| `docs/p10-energy.md` | 能耗实测与调优 |
| `docs/troubleshooting-ime.md` | 中文打不出来怎么查 |
| `docs/lowmem-build.md` | 6 GB 内存下怎么编译 |

## 已知限制

- **deep sleep 会睡死**：`mem_sleep` 强制 `s2idle`（由 `nabu-sleep-mode.service` 保证），s2idle 实测约 0.7–1.4 W
- 内核被 `IgnorePkg` 锁住：`pacman -Syu` 不会动内核；升级前请先备份 UKI
- 锁屏不用 `ext-session-lock`（那一层键盘不可交互，平板会自锁死），用的是 niri layer-shell 浮层
- 只有 Google Chrome 带 VA-API；Firefox / Arch chromium 硬解不可用
- Noctalia 控制中心首屏最多显示 6 个磁贴（源码写死），多的不显示

## 致谢

- [niri](https://github.com/YaLTeR/niri) — 滚动平铺合成器
- [Noctalia](https://github.com/noctalia-dev/noctalia-shell) — 桌面外壳
- [Kumar-Jy/linux](https://github.com/Kumar-Jy/linux) — `linux-nabu` 内核、Iris 硬解
- [librime](https://github.com/rime/librime) / [brise](https://github.com/rime/brise) — 中文输入
- [wlroots](https://gitlab.freedesktop.org/wlroots/wlroots) — `input-method-v2` / `virtual-keyboard-v1` 协议定义

## License

MIT，见 [LICENSE](LICENSE)。
