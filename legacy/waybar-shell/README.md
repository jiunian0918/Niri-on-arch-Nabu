# 旧外壳：waybar + mako + 自研启动器 / Wi-Fi 面板（已弃用）

这是 **P2–P8 阶段** 的顶栏方案，2026-11-26 起被 Noctalia 取代（见
[docs/p-noctalia.md](../../docs/p-noctalia.md)）。放在这里是为了随时能退回去，
不再部署到 nabu。

## 它原来由什么组成

| 组件 | 作用 | 现状 |
|---|---|---|
| `waybar/` | 顶栏（时钟、工作区圆点、电量/音量/网络、✕/⌨/🖼 按钮、电源菜单） | 包已从 nabu 卸载 |
| `mako/` | 通知守护 | 包已卸载（Noctalia 自带通知） |
| `launcher/` | 自研 GTK4 应用抽屉（3×3 分页、常驻进程、socket 控制） | 服务已停用并删除 unit |
| `wifi/` | 自研 Wi-Fi 设置面板（扫描/连接/忘记/密码页） | 服务已停用并删除 unit |
| `systemd/*.service` | 上述四者的用户单元 | 已从 nabu 删除 |

**没有**被挪走的（现在仍在用）：

- `fuzzel/` —— 电源菜单（`scripts/powermenu.sh`）还在用
- `swaybg.service` —— 壁纸仍由 swaybg 画（Noctalia 的 `[wallpaper] enabled=false`）

## 为什么换掉

1. **内存**：waybar 104 MB + mako 32 + launcher 148 + wifi 140 ≈ 424 MB，Noctalia 一个进程
   把 bar / 启动器 / 控制中心 / 通知 / OSD 全包了，整栈从 ≈1115 MB 降到 ≈885 MB。
2. **触摸体验**：waybar 的模块是横条，Noctalia 有控制中心（Wi-Fi、蓝牙、亮度、音量滑块、
   会话），更适合手指。
3. **维护成本**：自研启动器/Wi-Fi 面板各 ~500 行 Python，Noctalia 上游直接提供。

## 怎么退回去（在 nabu 上）

```bash
# 1) 装包
sudo pacman -S waybar mako

# 2) 从备份整包恢复（最稳）
tar -xf ~/backups/shell-snapshot-20261126-1236.tar.zst -C ~

#    或者只推这两个目录（deploy.sh 仍认识它们，指向本目录）
./scripts/deploy.sh waybar mako launcher wifi systemd scripts
# 3) 关掉 Noctalia，拉起旧外壳
systemctl --user disable --now noctalia.service
systemctl --user enable --now waybar.service mako.service swaybg.service
```

注意：`deploy.sh waybar` 等目标现在从 `legacy/waybar-shell/` 取源，`systemd/` 目标不会带
`waybar.service` 这类旧 unit（它们在本目录的 `systemd/` 下），需要手动 `cp` 或
用上面第 2 步的整包恢复。

## 更早的整机快照

`~/backups/shell-snapshot-20261126-1236.tar.zst`（3.1 MB）包含当时的
`~/.config/{waybar,mako,fuzzel,niri,niri-tablet,systemd/user}` 与
`~/.local/share/niri-tablet/*`，是这套方案的完整存档；恢复说明见
[docs/restore-shell.md](../../docs/restore-shell.md)。

## 已知的、当时踩过的坑（留着免得重复踩）

- waybar 的 pango markup 不认 `rgba()`，也不认 `alpha='65%'`（只提亮 12%），圆点最终只能
  用纯白 + 实心/空心区分。
- `niri msg action` 的配置重载子命令是 `load-config-file`，没有 `reload-config`。
- 自研启动器的 layer surface 首次 `set_anchor(LEFT|RIGHT)` **不会拉伸**，必须
  `set_size_request(monitor_width, -1)` 显式钉宽度，否则只有屏幕 30% 宽。
- 自研 Wi-Fi 面板的控制 socket 只 `bind/listen` 不 `accept()` 会导致"点了没反应"。
- 点 panel 外面关闭面板不能用 `Gtk.Widget.get_allocation()`（GTK4 已废弃/不可靠），
  得自己记卡片矩形。
