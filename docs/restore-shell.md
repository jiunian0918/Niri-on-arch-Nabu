# 外壳配置备份与恢复

换 bar（Noctalia 等）之前先留一份现状，出问题一条命令退回。

## 做备份

```bash
./scripts/backup-shell.sh                # 打包 + 拉回本地 backups/
./scripts/backup-shell.sh --remote-only  # 只在平板上留一份
```

产物（平板 `~/backups/`，本地 `backups/`，均带 `.sha256`）：

| 文件 | 内容 |
| --- | --- |
| `shell-snapshot-<时间>.tar.zst` | `~/.config/{waybar,mako,fuzzel,niri,niri-tablet,systemd/user}`、`~/.local/share/niri-tablet/{scripts,osk,launcher,wifi,lock,sleepd,system,gesture,taskview,assets}` |
| `system-snapshot-<时间>.tar.zst` | `/etc/greetd/config.toml`、logind drop-in、backlight udev 规则、niri portals、NetworkManager 省电、`/etc/mihomo/config.yaml`、pacman/locale 配置、`nabu-lock-hook`、`nabu-sleepd` |
| `shell-snapshot-<时间>.env.txt` | 包数量、niri 版本、waybar/mako/swaybg/qt6 版本 |
| `shell-snapshot-<时间>.keyboard.json` | 键盘状态（分体 / 收起） |

**不含**：`~/.local/share/niri-tablet/rime`（68 MB，`run-keyboard.sh` 会自动重建）、`*.sock`、`__pycache__`、系统二进制 `/usr/local/bin/mihomo`（可重下）。

`backups/` 已加入 `.gitignore`（里面是二进制快照，不进仓库）。

## 恢复

用户级（不需要 sudo，可在 niri 会话里直接做）：

```bash
cd ~/backups
sha256sum -c shell-snapshot-<时间>.tar.zst.sha256
tar --zstd -xf shell-snapshot-<时间>.tar.zst -C ~
systemctl --user daemon-reload
systemctl --user restart waybar mako swaybg launcher wifi niri-lock
```

系统级（需要密码）：

```bash
cd ~/backups
printf "$PASS\n" > /tmp/.ap && export SUDO_ASKPASS=/tmp/.ap
sudo -A tar --zstd -xf system-snapshot-<时间>.tar.zst -C /
sudo -A systemctl daemon-reload
sudo -A systemctl restart greetd nabu-sleepd nabu-sleep-mode
rm -f /tmp/.ap
```

如果换的 bar 接管了 `graphical-session.target` 的 wants，恢复后确认：

```bash
ls ~/.config/systemd/user/graphical-session.target.wants/
systemctl --user is-enabled waybar.service
```

## 换 bar 前的检查清单

- [ ] 备份跑过，`sha256sum -c` 通过
- [ ] 新 bar 的 **lock / idle / greeter 全部禁用**（`ext-session-lock-v1` 会让虚拟键盘收不到输入，平板会自锁死）
- [ ] 启动器要么不用它的，要么给它也加 `.open` 标记握手，否则点开就弹半屏键盘
- [ ] 记录基线：`ps -o rss= -C waybar`、`/sys/class/power_supply/qcom-battery/power_now` 静置 60 s 均值（当前基线：waybar 104 MB，40% 亮度 2.68 W）
