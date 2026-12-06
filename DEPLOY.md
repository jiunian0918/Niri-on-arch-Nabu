# 部署（全部在平板上完成，不需要开发机）

目标机：**小米平板 5（nabu）** + Arch Linux ARM aarch64 + `linux-nabu`。
下面所有命令都在平板的终端里跑。

---

## 一键安装（推荐）

```bash
git clone https://github.com/jiunian0918/Niri-on-arch-Nabu ~/niri-nabu && cd ~/niri-nabu
bash scripts/install.sh        # 交互式；-y 全自动，--no-reboot 不重启
```

它会依次做：依赖 → 免编译组件（C + Noctalia）→ 配置进 `~/.config` → 系统组件（udev/polkit/logind/s2idle/中文 locale）→ greetd 自动登录 → `doctor.sh` 自检。
日志写在 `/tmp/nabu-install-*.log`。下面 1–7 步是它展开后的手工流程，出问题时对着查。

---

## 1. 取代码

```bash
# GitHub 能直连
git clone https://github.com/jiunian0918/Niri-on-arch-Nabu ~/niri-nabu

# 连不上就经代理下源码包（内容等价）
curl -fL https://gh-proxy.com/https://github.com/jiunian0918/Niri-on-arch-Nabu/archive/refs/heads/main.tar.gz \
  | tar xz -C ~ && mv ~/Niri-on-arch-Nabu-main ~/niri-nabu

cd ~/niri-nabu
```

## 2. 装依赖

```bash
sudo pacman -S --needed $(grep -v '^#' scripts/packages.txt | tr '\n' ' ')
```

## 3. 免编译组件（不用 gcc，也不用等 55 分钟）

```bash
bash scripts/install-prebuilt.sh   # imbridge / rimeshim：仓库里带着（146 KB）
bash scripts/install-noctalia.sh   # Noctalia 外壳：从 Release 下 34 MB，校验 sha256
```

两个都装到 `~/.local`。想自己编：`FORCE_BUILD=1 bash scripts/build.sh c`、
`bash scripts/install-noctalia.sh --build`。

## 4. 装配置到用户目录

```bash
bash scripts/deploy.sh            # niri / osk / noctalia / 插件 / 用户单元…
bash scripts/install-user.sh      # 写 keyboard.env、启用用户单元
```

## 5. 系统级组件（root）

```bash
sudo bash scripts/install-system.sh        # udev、polkit、logind、强制 s2idle、中文 locale
sudo bash scripts/install-system-extra.sh  # sleepd、电量采样、锁屏钩子
```

## 6. 自动登录（greetd）

```ini
# /etc/greetd/config.toml
[terminal]
vt = 1

[default_session]
command = "niri-session"
user = "user"
```

```bash
sudo systemctl disable gdm 2>/dev/null
sudo systemctl enable --now greetd
sudo reboot
```

**不要用 `[initial_session]`**：`niri-session` 发现已有会话会 `exit 1`，greetd 只尝试一次，
失败就掉进 greeter —— 平板上没键盘，进不去。

## 7. 验证

```bash
bash scripts/doctor.sh        # 26 项：进程 / socket / 架构 / IM 槽位 / rime / 真上屏
```

点开任意输入框 → 键盘升起；敲 `nihao` + 空格 → 上屏「你好」。

## 常见故障

| 现象 | 处理 |
|---|---|
| 键盘不弹 | 别的输入法占了 `input-method-v2`：`pkill -x fcitx5`，再 `systemctl --user restart keyboard` |
| 中文出繁体 / 不出字 | `opencc/t2s.json` 版本不匹配（`run-keyboard.sh` 会从 `/usr/share/opencc/` 拷一份）；看 `/tmp/rimeshim.log` |
| 键盘尺寸不对 | 改 `~/.config/niri-tablet/keyboard.env` 的 `KB_*`，`systemctl --user restart keyboard` |
| 电源键没反应 | `journalctl -u nabu-sleepd`；重装系统后重跑 `install-system.sh`（缺锁屏钩子会抛异常） |
| 顶栏消失 | `systemctl --user status noctalia`，缺库用 `ldd ~/.local/bin/noctalia` 查 |
| 背光键 `Operation not permitted` | `sudo udevadm trigger /sys/class/backlight/ktz8866-backlight` |
| 控制中心只有 6 个磁贴 | Noctalia 源码写死上限，多的不显示 |

## 回退

```bash
systemctl --user disable --now keyboard gestures rotate noctalia stylus swayidle shellwatch
sudo systemctl disable greetd && sudo systemctl enable --now gdm   # 若要回 GDM
```

改动全在 `~/.config` 与 `~/.local/share/niri-tablet`，备份这两处即可完全还原。

## 已验证版本（2026-12）

niri 26.04 · linux-nabu 7.3.5-2-krjy · librime 1:1.18.0 · gtk4-layer-shell 1.3.0 ·
Noctalia b7e9067（Release 预编译）· kitty 0.51.1 · foot 1.28.0
