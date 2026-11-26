# Wi-Fi 面板（P9 附带）

## 为什么要自己做

平板上没有物理键盘，`nmtui` 用不了；`nm-connection-editor` 是 GTK3 + 传统窗口，
和 niri 的平铺/缩放配合得很难看；gnome-control-center 又太重（拉进来十几个 GNOME 组件）。
所以沿用项目里已经成熟的模式：**GTK4 + layer-shell 浮层 + unix socket 控制**，
底层直接调 `nmcli`。

## 组成

| 文件 | 作用 |
| --- | --- |
| `wifi/wifi.py` | 面板本体（常驻，`--hidden` 启动） |
| `scripts/wifi.sh` | 开关脚本：socket 在就发 `toggle`，不在就冷启动 |
| `systemd/wifi.service` | 用户单元，`WantedBy=graphical-session.target` |
| `waybar/config.jsonc` | `network.on-click` 指向 `scripts/wifi.sh toggle` |

面板：屏幕 56%×60%，居中偏上（让开顶栏），点卡片外面或按 Esc 关闭。
列表按信号降序，显示「信号 N%」「已连接」「已保存」，加密网络带锁图标。
点未保存的加密网络出密码页，点已连接的条目出详情页（断开 / 忘记此网络）。

## 和虚拟键盘的配合

打开面板时**不应该弹键盘**（用户只是想看看网络）。做法和启动器一致：
面板打开时写标记 `$XDG_RUNTIME_DIR/niri-tablet-launcher.open`，
`keyboard.py` 收到 `activate` 时见到这个标记就跳过。只有点进密码框
（`notify::has-focus`）才删标记并向 `niri-tablet-keyboard.ctl` 发 `expand`。

## 踩过的坑

1. **`nmcli -t` 的转义**：BSSID / SSID 里的冒号会变成 `\:`，直接 `line.split(":")`
   会把一个字段切碎。必须按"未转义的冒号"切（`split_terse()`）。
2. **隐藏网络**：附近一堆 SSID 为空的条目（隐藏 AP），列表里必须过滤掉，否则一片空白行。
3. **layer-shell 不拉伸**：卡片尺寸靠 `set_size_request` 钉死，靠 margin 定位；
   `anchor(LEFT/RIGHT)` 不会让 surface 变宽（同键盘那次的坑）。
4. **点击穿透判定的坐标**：`Gtk.Widget.get_allocation()` 在 GTK4 已废弃且返回不可靠，
   改成自己记 `card_rect`（由屏幕几何算出来），并且显示后 0.35 s 内忽略点击，
   否则刚弹出来就会被自己"点外面"关掉。
5. **控制 socket 必须 accept()**：一开始只 `bind/listen` 就用 `io_add_watch` 读监听 fd，
   客户端能连上但命令永远读不到（表现为「点了没反应」）。要 `accept()` 再 `recv()`。

## 验证

```bash
python3 wifi/wifi.py --list                 # 本机调试，不需要 layer-shell
niri msg layers | grep wifi                 # 应出现 niri-tablet-wifi（Keyboard interactivity: exclusive）
journalctl --user -u wifi.service -o cat    # [wifi] show / hide / ctl toggle
```
