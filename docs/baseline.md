# P0 基线（2026-11-25）

## 设备

| 项 | 值 |
|---|---|
| 主机名 / 型号 | nabu（小米平板 5，SM8150 / 骁龙 860 / Adreno 640） |
| 系统 | Arch Linux ARM（aarch64） |
| 内核 | `7.3.5-4-krjy`（linux-nabu，IgnorePkg 锁定） |
| 显示 | DSI-1，原生 1600×2560 竖屏 120Hz，需 `transform "90"` |
| 内存 | 11312 MB（当前 2775 MB used） |
| 根分区 | `/dev/sda33` 64G，已用 6.1G（10%） |
| 包数量 | 712 |
| 用户 | `user`，组：wheel/audio/input/video/storage/optical/i2c |
| 默认 target | `graphical.target` |
| 显示管理器 | GDM（enabled + active，tty2） |
| greetd | 未安装 |
| seatd | 已安装（P1 装的），未启用 |
| 时区 | **UTC**（本地 Asia/Shanghai，待改） |

## 已装关键组件

- yay 13.1.0、git、go、base-devel、rsync
- niri 26.04-1（P1 安装）
- noto-fonts-cjk、noto-fonts-emoji、locale `zh_CN.UTF-8`
- mihomo（TUN，`/etc/mihomo/config.yaml`，systemd 服务）

## 已备份

| 文件 | 备份 |
|---|---|
| `/etc/pacman.conf` | `/etc/pacman.conf.bak-dsh` |
| `/etc/pacman.d/mirrorlist` | `/etc/pacman.d/mirrorlist.bak-dsh` |

## 回退命令（任何阶段）

```bash
# 回到 GNOME
sudo systemctl disable greetd 2>/dev/null
sudo systemctl enable --now gdm

# niri 配置写坏：删除即回默认
rm -f ~/.config/niri/config.kdl

# pacman 配置损坏
sudo cp /etc/pacman.conf.bak-dsh /etc/pacman.conf

# 网络异常（mihomo 影响）
sudo systemctl stop mihomo
```

## 变更记录

| 日期 | 阶段 | 变更 |
|---|---|---|
| 2026-11-25 | P0 | 采集基线、确认 GDM 回退路径 |
| 2026-11-25 | P1 | 安装 niri 26.04 + seatd + rsync；写入 `~/.config/niri/config.kdl` 并通过 `niri validate` |
| 2026-11-25 | P1 | 嵌套冒烟测试通过（在 GNOME 会话内以 winit 后端启动，输出/IPC 正常，Adreno EGL 无报错） |
