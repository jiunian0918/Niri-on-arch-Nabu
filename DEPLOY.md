# 部署到平板

目标机：**小米平板 5（nabu）**，已装 Arch Linux ARM aarch64 + `linux-nabu` 内核。
完整背景与踩坑见 [docs/install.md](docs/install.md)，这里是最短可行路径。

---

## 0. 前置

```bash
# 平板上的用户需要能读输入设备、管 seat
sudo usermod -aG seat,input,video user
sudo systemctl enable --now seatd
```

`niri msg outputs` 应能看到 `DSI-1`（1600×2560）。

## 1. 装依赖

```bash
sudo pacman -S --needed $(grep -v '^#' scripts/packages.txt | tr '\n' ' ')
```

需要视频硬解或 Google Chrome 时再加 `[nabu]` 仓库（见 `docs/install.md` 第 1 节）：

```ini
[nabu]
Server = https://gh-proxy.com/https://github.com/Kumar-Jy/nabu-pkgs/releases/download/repo
SigLevel = Never
```

> `[nabu]` 里有 `linux-nabu`：`pacman -Syu` 会动内核，请把内核锁进 `IgnorePkg`。

## 2. 预编译组件：完全不用编译

```bash
bash scripts/install-prebuilt.sh      # imbridge / rimeshim（仓库内 prebuilt/，146 KB）
bash scripts/install-noctalia.sh      # Noctalia 外壳（从 Release 下载 ~34 MB，默认走 gh-proxy）
```

两个 C 组件随仓库提供；Noctalia 太大（34 MB）放 Release。都会校验 sha256。
要自己编：`FORCE_BUILD=1 bash scripts/build.sh c`、`bash scripts/install-noctalia.sh --build`。

想自己编（或架构不是 aarch64）：`FORCE_BUILD=1 bash scripts/build.sh c`
—— `-j1`，两个文件，秒级完成，不会 OOM。

## 3. 部署配置

在开发机上（把平板配置成 `HOST`/`PASS` 可自动 rsync）：

```bash
cp .remote.conf.example .remote.conf && $EDITOR .remote.conf   # HOST=user@<ip>  PASS=<密码>
./scripts/deploy.sh all
```

在平板上也可以直接手工放：整个仓库拷到 `~/.local/share/niri-tablet/`，再 `bash scripts/deploy.sh all`
（`deploy.sh` 会把 `niri/ waybar…` 各目录映射到 `~/.config/*`、`~/.local/share/niri-tablet/*`）。

## 4. 系统级组件（root）

```bash
sudo bash ~/.local/share/niri-tablet/scripts/install-system.sh        # udev/polkit/logind/s2idle/greetd
sudo bash ~/.local/share/niri-tablet/scripts/install-system-extra.sh  # sleepd/battmon/锁屏钩子
```

`install-system.sh` 会：

- 装 `99-backlight-video.rules`（背光可写）、`60-uinput.rules`（笔桥接用 `/dev/uinput`）、`49-nabu-sensors.rules`（polkit 允许读加速度计）
- 装 `nabu-sleep-mode.service`，**强制 `s2idle`**（deep 会睡死）
- 写 `logind.conf.d/10-nabu-tablet.conf`，把电源键交给 `sleepd`
- 中文环境（`locale-gen zh_CN`、`/etc/locale.conf`、`99-zh-cjk.conf` 字体优先级）

## 5. 自动登录（greetd）

```ini
# /etc/greetd/config.toml
[terminal]
vt = 1

[default_session]
command = "niri-session"
user = "user"
```

**不要用 `[initial_session]`**：`niri-session` 发现已有会话会 `exit 1`，greetd 只能尝试一次，
失败就掉进 greeter，而平板上没有物理键盘可以输密码。

```bash
sudo systemctl disable gdm 2>/dev/null
sudo systemctl enable --now greetd
```

## 6. 验证

```bash
bash scripts/doctor.sh      # 26 项：进程/socket/架构/IM 槽位/rime 数据/真实中文上屏
```

手工快查：

```bash
ls $XDG_RUNTIME_DIR/niri-tablet-*.sock                  # imbriage / rime / keyboard
niri msg outputs | grep -A3 DSI-1                       # Logical size 1462x914, Scale 1.75
cat /sys/power/mem_sleep                                # [s2idle] deep
```

点开任意文本框 → 键盘应升起；敲 `nihao` + 空格 → 上屏「你好」。

## 7. 几个必知的坑

| 现象 | 原因 / 处理 |
|---|---|
| 键盘不弹 | 别的输入法抢了 `input-method-v2` 槽位：`pkill -x fcitx5`；`imbridge` 会重放 activate，重启键盘单元即可 |
| 中文变繁体/不出字 | `opencc/t2s.json` 版本不对（`run-keyboard.sh` 每次会从 `/usr/share/opencc/t2s.json` 拷一份） |
| 键盘尺寸不对 | `~/.config/niri-tablet/keyboard.env` 里的 `KB_*`；`run-keyboard.sh` 用 `set -a` 导出，改完 `systemctl --user restart keyboard` |
| 电源键没反应 | `sleepd` 挂了（`journalctl -u nabu-sleepd`）；重置后 `install-system.sh` 没跑完会导致锁屏钩子缺失 |
| 顶栏消失 | `noctalia` 缺库（删包后用 `ldd ~/.local/bin/noctalia` 查）；`systemctl --user status noctalia` |
| 背光键 `Operation not permitted` | `99-backlight-video.rules` 没装或 udev 没触发：`udevadm trigger /sys/class/backlight/ktz8866-backlight` |
| 控制中心只显示 6 个磁贴 | Noctalia 源码写死 `std::min(shortcuts.size(), 6)`，超出的不创建 |

## 8. 回退

```bash
sudo systemctl disable greetd && sudo systemctl enable --now gdm   # 换回 GDM（若还在）
systemctl --user disable --now keyboard gestures rotate noctalia stylus swayidle shellwatch
```

只回退某个子系统：把 `~/.config/niri/config.kdl` 换回发行版默认、删掉 `systemd/` 里的单元即可；
所有改动都在用户目录下，`~/.config` 备份一遍就能完全还原。

## 9. 已验证版本（2026-12）

| 组件 | 版本 |
|---|---|
| niri | 26.04 |
| linux-nabu | 7.3.5-2-krjy |
| librime / brise | 1:1.18.0-1 / 0.35.20160920-1 |
| gtk4-layer-shell | 1.3.0 |
| kitty / foot | 0.51.1 / 1.28.0 |
| iris-vaapi | 0.2.0-4 |
