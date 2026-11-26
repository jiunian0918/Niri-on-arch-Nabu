# nabu-tablet-shell

把 **小米平板 5（nabu）** 上跑 Arch Linux ARM 的设备，改造成一个**纯触摸可用**的 niri 桌面：
自研屏幕键盘、中文输入、触摸手势、类 Android 的窗口概览与控制中心。

写给「平板装了 Linux，但没键盘就等于砖」的那批人。

![桌面](docs/img/desktop.png)

| 控制中心 | 虚拟键盘 |
|---|---|
| ![控制中心](docs/img/control-center.png) | ![键盘](docs/img/keyboard.png) |

---

## 这套东西解决什么问题

niri 是很棒的滚动平铺合成器，但它的输入模型是**键盘优先**的：切列宽、关窗口、浮动、概览全靠快捷键。
平板没有实体键盘，于是「点开一个应用之后怎么关掉」都成了问题。

本项目补上这一层：

| 缺口 | 这里的做法 |
|---|---|
| 没有键盘 | 自研 GTK4 屏幕键盘（layer-shell 底部 dock，可收起/分体） |
| 没有中文输入 | 键盘直接持有 `zwp_input_method_manager_v2`，中文交给 librime |
| 键盘挡住输入框 | layer-shell exclusive zone，窗口自动 reflow |
| 不会快捷键 | 三指手势（切列宽/概览/浮动/切工作区） |
| 关不掉窗口 | 顶栏 `✕`、概览滑动关闭、物理电源键菜单 |
| 不认识窗口 | 类 Android 最近任务（截图缩略图卡片） |
| 桌面太素 | Noctalia 桌面外壳：控制中心、通知、蓝牙、WiFi、电池 |

## 特性

- **屏幕键盘**：QWERTY + 数字/符号两层，中文/英文切换，Ctrl 粘滞键，候选条 10 个词 + 删除键，可**分体左右两半**，可**收起成小胶囊**
- **中文输入**：librime（`luna_pinyin_simp` + opencc 简体化），候选、翻页、`，。` 标点直接上屏
- **自动弹收**：输入框获得焦点 → 键盘升起；失焦 → 收起（走 `input-method-v2` 的 activate/deactivate）
- **手势**：3 指左右 = 切列宽档位，3 指上 = 概览，3 指下 = 窗口浮动/平铺，4 指上下 = 切工作区
- **控制中心**：亮度、音量、WiFi、蓝牙、护眼、深色、60/120Hz 切换
- **电源管理**：合盖/电源键行为、空闲关屏、挂起前唤醒屏幕（这台机器 deep sleep 会睡死，所以策略保守）
- **终端体验**：kitty（触摸滚动 + 惯性）为主、foot 为轻量备选，首个 shell 自动 `fastfetch` 画 Arch 图标
- **视频硬解**：VA-API 走 `/dev/video0`（Qualcomm Iris1），mpv / ffmpeg / Google Chrome 可用

## 硬件与系统

| 项 | 值 |
|---|---|
| 设备 | 小米平板 5（nabu，SM8150 / Adreno 640） |
| 系统 | Arch Linux ARM aarch64，内核 `linux-nabu` |
| 面板 | DSI-1 1600×2560 @ 120Hz（旋转 90° → 逻辑 1706×1066 @ scale 1.5） |
| 输入 | `NVTCapacitiveTouchScreen`（MT-B）、`NVTCapacitivePen`、无加速度计 |
| 合成器 | niri 26.04 |
| 桌面外壳 | Noctalia（Quickshell） |
| 内存占用 | 空闲约 2.0 GB / 11 GB |

## 架构

```
┌──────────────────────────────────────────────────────────┐
│ niri (Wayland compositor)                                │
│  ├─ Noctalia (Quickshell)  ── 顶栏 / 控制中心 / 启动器      │
│  ├─ kitty / foot / Chrome / mpv …                        │
│  └─ layer-shell 客户端                                    │
│       ├─ osk/keyboard.py   屏幕键盘 UI（GTK4）            │
│       └─ lock.py           锁屏（PAM，替代 swaylock）      │
└───────────────┬──────────────────────────────────────────┘
                │ unix socket + JSON 行协议
      ┌─────────┴──────────┐        ┌────────────────┐
      │ imbridge (C)       │◀──────▶│ rimeshim (C)   │
      │ input-method-v2    │        │ librime        │
      │ virtual-keyboard   │        │ 拼音 → 候选     │
      └─────────┬──────────┘        └────────────────┘
                │ commit / preedit / key
                ▼
          应用（text-input-v3）
```

关键点：**键盘自己就是输入法**。不经过 fcitx5/ibus 的桥接（实测在 niri 下 `ProcessKeyEvent` 全部返回 `handled=False`），
而是直接实现 compositor 侧的 `zwp_input_method_manager_v2`，自己收焦点事件、自己发键。

## 快速开始

> 假设你已经在 nabu 上装好 Arch Linux ARM（`linux-nabu` 内核）+ niri，且能用 SSH 登录。

```bash
git clone https://github.com/<you>/nabu-tablet-shell.git
cd nabu-tablet-shell

# 1. 告诉脚本你的平板在哪
cat > ~/.config/nabu-tablet/remote.conf <<'CONF'
HOST=user@<tablet-ip>
PASS=<登录密码>
CONF
chmod 600 ~/.config/nabu-tablet/remote.conf

# 2. 装依赖（在平板上执行）
./scripts/install-system.sh

# 3. 部署配置
./scripts/deploy.sh

# 4. 重启会话
ssh user@<tablet-ip> 'systemctl restart greetd'
```

细节见 [`docs/install.md`](docs/install.md)。

## 仓库结构

```
niri/        合成器配置（布局、窗口规则、键位、启动项）
noctalia/    桌面外壳配置 + 自写插件（控制中心 60/120Hz 磁贴）
osk/         屏幕键盘 UI + imbridge（input-method-v2）+ rimeshim（librime shim）
lock/        锁屏（PAM + layer-shell，兼容虚拟键盘）
sleepd/      空闲/合盖/挂起策略守护
gesture/     三指/四指手势（evdev + niri msg）
taskview/    类 Android 最近任务
scripts/     部署、开关、状态、备份等辅助脚本
systemd/     用户级 unit（waybar/swaybg/keyboard/gestures…）
greetd/      自动登录配置
fastfetch/   系统信息展示
kitty/ foot/ firefox/ mpv/   各应用配置
legacy/      早期 waybar 版外壳（保留作参考）
docs/        每个子系统的设计、踩坑与验证记录
```

## 文档

| 文档 | 内容 |
|---|---|
| [docs/SUMMARY.md](docs/SUMMARY.md) | **总览**：14 个阶段做了什么、关键技术决策、踩坑清单 |
| [docs/baseline.md](docs/baseline.md) | 设备基线、备份与回退 |
| [docs/install.md](docs/install.md) | 从零安装 |
| [docs/p4-keyboard.md](docs/p4-keyboard.md) | 屏幕键盘设计（布局、尺寸、分体、IME） |
| [docs/p5-rime.md](docs/p5-rime.md) | 中文输入链路 |
| [docs/p6-gestures.md](docs/p6-gestures.md) | 手势识别 |
| [docs/p9-session.md](docs/p9-session.md) | 会话、自动登录、电源 |
| [docs/p10-energy.md](docs/p10-energy.md) | 功耗实测与优化（3.96 W → 2.68 W） |
| [docs/p-video-decode.md](docs/p-video-decode.md) | 硬件解码（VA-API） |

## 已知限制

- **没有密码锁屏的 Wi-Fi 切换**：锁屏用自研 `lock.py`（PAM），不是 swaylock——因为 `ext-session-lock-v1` 期间 layer-shell 键盘不可交互，平板会自锁死
- **无加速度计**：这台机器没有，自动旋转做不了
- **浏览器硬解只有 Google Chrome**：Arch 的 `chromium` 没有编译 VA-API，Firefox 不支持
- **`[nabu]` 仓库会带内核升级**：`pacman -Syu` 前先确认，内核被 `IgnorePkg` 锁在 `linux-nabu`
- **Chrome / 部分 Electron 应用的 IME**：取决于应用是否实现 `text-input-v3`

## 致谢

- [niri](https://github.com/YaLTeR/niri) — 滚动平铺合成器
- [Noctalia](https://github.com/noctalia-dev/noctalia-shell) — Quickshell 桌面外壳
- [librime](https://github.com/rime/librime) / [brise](https://github.com/rime/brise) — 中文输入
- [Kumar-Jy/nabu-pkgs](https://github.com/Kumar-Jy/nabu-pkgs) — nabu 的额外包（含 `iris-vaapi`、`google-chrome`）
- [wlroots](https://gitlab.freedesktop.org/wlroots/wlroots) — input-method / virtual-keyboard 协议实现

## 许可证

[MIT](LICENSE)
