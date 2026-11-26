# 从零安装

> 目标：一台已经能跑 Arch Linux ARM + niri 的小米平板 5。若还没装系统，
> 参考 [Kumar-Jy/Nabu-arch-images](https://github.com/Kumar-Jy/Nabu-arch-images) 的安装器。

## 0. 前置

- 能 SSH 登录平板（`ssh user@<tablet-ip>`），用户有 `sudo`
- 平板在 `input` 组（读触摸设备做手势）：`sudo usermod -aG input,seat,video user`
- 面板分辨率与旋转已知：`niri msg outputs` 应显示 `DSI-1`

## 1. 装包

```bash
sudo pacman -S --needed \
  niri seatd greetd greetd-tuigreet \
  quickshell \
  gtk4-layer-shell python-gobject librime brise \
  kitty foot firefox mpv yt-dlp fastfetch \
  noto-fonts-cjk noto-fonts-emoji ttf-nerd-fonts-symbols \
  brightnessctl libnotify wl-clipboard jq curl rsync git \
  pipewire pipewire-pulse networkmanager bluez bluez-utils upower

sudo systemctl enable --now seatd
sudo systemctl enable --now NetworkManager
sudo systemctl enable --now bluetooth
```

`quickshell` 提供 Noctalia 的运行环境；`gtk4-layer-shell` 是屏幕键盘与锁屏的基础。

### 可选：`[nabu]` 仓库

需要 **视频硬解**（`iris-vaapi`）或 **Google Chrome**（唯一带 VA-API 的浏览器）时：

```ini
# /etc/pacman.conf
[nabu]
Server = https://gh-proxy.com/https://github.com/Kumar-Jy/nabu-pkgs/releases/download/repo
SigLevel = Never
```

```bash
sudo pacman -Sy && sudo pacman -S iris-vaapi libva-utils
```

> ⚠️ 这个仓库里有 `linux-nabu`，`pacman -Syu` 会升级内核。内核请锁在 `IgnorePkg`，
> 升级前先 `pacman -Qu` 看清楚。

## 2. 部署配置

在**开发机**上：

```bash
git clone https://github.com/<you>/nabu-tablet-shell.git && cd nabu-tablet-shell
cat > ~/.config/nabu-tablet/remote.conf <<'CONF'
HOST=user@<tablet-ip>
PASS=<登录密码>
CONF
chmod 600 ~/.config/nabu-tablet/remote.conf

./scripts/deploy.sh            # 全量同步到平板
```

## 3. 装 root 侧组件

在**平板**上：

```bash
sudo bash ~/.local/share/niri-tablet/scripts/install-system.sh
```

它安装 `sleepd`（空闲/合盖/挂起策略）、锁屏钩子、polkit 规则，并配置 `logind` 让电源键交给 `sleepd`。

## 4. 自动登录（可选）

```bash
sudo bash ~/.local/share/niri-tablet/greetd/install.sh   # 若未提供，手工照 docs/p9-session.md 配
```

关键点：**不要用 `[initial_session]`**——`niri-session` 在旧会话未退出时会直接 `exit 1`，导致 greetd 掉进 greeter
。把 `[default_session]` 的 `command` 直接设成 `niri-session`、`user` 设成你的用户即可。

## 5. 验证

```bash
# 合成器与输出
niri msg outputs | grep -A2 DSI-1

# 键盘与输入法
ls $XDG_RUNTIME_DIR/niri-tablet-*.sock     # 应有 imbriage / rime / keyboard 三个

# 中文：点开 kitty，敲 nihao + 空格 → 应该上屏「你好」
```

逐项验收清单见 [baseline.md](baseline.md) 的「验证」一节。

## 回退

```bash
# 换回 GDM
sudo systemctl disable greetd && sudo systemctl enable --now gdm

# 只回退 niri 配置
sudo cp /etc/pacman.conf.bak-dsh /etc/pacman.conf
```

## 依赖版本参考

本仓库在以下版本上验证通过（2026-11）：

| 组件 | 版本 |
|---|---|
| niri | 26.04 |
| quickshell | 0.2.x |
| librime | 1:1.17.0 |
| kitty | 0.51.1 |
| foot | 1.28.0 |
| gtk4-layer-shell | 1.3.0 |
| 内核 | linux-nabu 7.3.5-4-krjy |
