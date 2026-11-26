# P10 · 内存与能耗优化

目标：在"桌面已经能用"的前提下，把常驻内存和整机功耗压下来。所有改动都可回退，回退方法随条目给出。

测量口径：
- 功耗 = `/sys/class/power_supply/qcom-battery/power_now`（放电时驱动给负值，脚本取反），每秒采一次、取 12–20 秒均值，避免瞬时抖动。
- 电池 33.4 Wh（`energy_full` = `energy_full_design`，健康度 100%）。
- 前提：屏幕点亮、Wi-Fi 连着、niri 桌面空转（用户开着自己的 kgx 终端）。

## 基线（改动前）

| 场景 | 功耗 |
|---|---|
| 120 Hz · 亮度 73% · 息屏关 | **3.96 W** |
| 内存占用 | 1.7 GiB / 11 GiB |

## 改完之后

| 场景 | 功耗 | 说明 |
|---|---|---|
| 60 Hz · 亮度 73% | **3.65 W** | 省 ~0.3 W |
| 60 Hz · 亮度 45% | **2.68 W** | 亮度是最大头 |
| 60 Hz · 关屏（monitors off） | **1.01 W** | 面板 + 背光 ≈ 2.6 W |
| 内存占用 | 1.6 GiB / 11 GiB | 少了 ~0.1 GiB（门户/守护进程） |

换算成续航（33.4 Wh）：45% 亮度亮屏 ≈ 12 h，最高亮度亮屏 ≈ 9 h，息屏待机 ≈ 20 h 以上（不含深度睡眠）。

## 已做的六项

### 1. 面板降到 60 Hz（省 ~0.3 W）
`niri/config.kdl`：

```kdl
output "DSI-1" {
    transform "90"
    scale 2
    mode "1600x2560@60.000"   // 面板支持 60/120，默认 60
}
```

回退：删掉 `mode` 那行（会回到 `@120.000`，滚动更顺滑）。

### 2. 背光权限 + 默认亮度 45%（最大杠杆）
`/etc/udev/rules.d/99-backlight-video.rules`：

```
SUBSYSTEM=="backlight", ACTION=="add|change", RUN+="/bin/chgrp video /sys/class/backlight/%k/brightness", RUN+="/bin/chmod 664 /sys/class/backlight/%k/brightness"
```

之前 `/sys/class/backlight/ktz8866-backlight/brightness` 是 `root:root 644`，所以：
- 顶栏/热键调亮度全部 `Operation not permitted`（**亮度键其实一直没生效**）；
- 现在 `root:video 664`，`user` 在 `video` 组，`brightnessctl` 和 `XF86MonBrightnessUp/Down` 都能用。

`systemd/brightness.service`（oneshot）在会话启动时 `brightnessctl -q set 45%`。
亮度对比：73% → 3.65 W，45% → 2.68 W，**每降 10% 约省 0.3 W**。

回退：`sudo rm /etc/udev/rules.d/99-backlight-video.rules && sudo udevadm control --reload-rules`，并 `systemctl --user disable brightness.service`。

### 3. 息屏真的会关屏了（原先是空操作）
`wlopm` 依赖 `wlr-output-power-management-v1`，**niri 没实现**，所以原来的 `swayidle timeout 600 'wlopm --off *'` 一直在报错、屏幕根本不灭。

`systemd/swayidle.service` 改成 niri 自己的 action：

```ini
ExecStart=/usr/bin/swayidle -w \
    timeout 240 'niri msg action power-off-monitors' \
    before-sleep 'niri msg action power-on-monitors'
```

- 空闲 4 分钟关屏（1.01 W），任意触摸/按键由 niri 自动点亮，不需要 `resume` 命令。
- 不做锁屏：`ext-session-lock-v1` 期间 layer-shell 键盘不可交互，平板上会自锁死。
- 播放视频时应用持 idle-inhibit，`swayidle -w` 会等 inhibitor 释放。

回退：把 timeout 调大或删掉，或 `systemctl --user disable --now swayidle`。

### 4. 门户外只留 gtk（省 ~58 MiB）
niri 自带 `/usr/share/xdg-desktop-portal/niri-portals.conf` 优先用 `gnome;gtk`，于是 `xdg-desktop-portal-gnome` + 一堆 GNOME 依赖常驻 58 MiB。改为 `/etc/xdg-desktop-portal/niri-portals.conf`：

```ini
[preferred]
default=gtk
org.freedesktop.impl.portal.Access=gtk
org.freedesktop.impl.portal.Notification=gtk
org.freedesktop.impl.portal.Secret=gnome-keyring
```

并 `systemctl --user mask xdg-desktop-portal-gnome.service`。文件选择器/截图（`FileChooser` 接口已验证存在）走 gtk 门户，密钥环仍走 gnome-keyring。

回退：`rm /etc/xdg-desktop-portal/niri-portals.conf && systemctl --user unmask xdg-desktop-portal-gnome && systemctl --user restart xdg-desktop-portal`。

### 5. 停掉三个没用上的服务
| 单元 | 为什么没用 |
|---|---|
| `displaylink.service` | 平板没有 DisplayLink 外接显卡，白占 32 MiB |
| `iio-sensor-proxy.service` | 本机**没有加速度计**（iio 只有 3 个 PMIC ADC），25 MiB 纯浪费 |
| `app-geoclue\x2ddemo\x2dagent@autostart.service` | 定位演示代理，没有 GPS/传感器可用 |

前两个 `systemctl mask`，第三个 `systemctl --user mask`。
回退：`sudo systemctl unmask displaylink iio-sensor-proxy && sudo systemctl start displaylink iio-sensor-proxy`。

### 6. Wi-Fi 省电模式
`/etc/NetworkManager/conf.d/wifi-powersave.conf` + 连接属性 `802-11-wireless.powersave 3`：

```
[connection]
wifi.powersave = 3
```

`iw dev wlan0 get power_save` → `on`。实测 ping 网关 2.4–20 ms（均值 8.7 ms），SSH/网页无感。
回退：改成 `2`（off）或删掉文件后 `sudo systemctl reload NetworkManager`。

## 当前内存分布（RSS）

| 进程 | RSS | 备注 |
|---|---|---|
| niri | 170 MiB | 合成器本体 + 双缓冲 |
| waybar | 159 MiB | GTK3 + 渐变/CSS，偏大但难压 |
| kgx | 154 MiB | 用户开的终端，不是常驻 |
| keyboard.py | 148 MiB | GTK4 键盘，Python + GI 的底噪 |
| wireplumber | 86 MiB | 音频会话管理 |
| mihomo | 82 MiB | TUN 代理 |
| mako | 54 MiB | 通知 |
| rimeshim | 44 MiB | librime 引擎 |
| NetworkManager | 38 MiB | |
| swaybg | 30 MiB | 壁纸 |

## 还能再省的地方（没做，按性价比排序）

1. **深度睡眠**：1.01 W 是"亮着但不发光"，真正待机（`mem_sleep=deep`）能到几十 mW，但这台机器之前**睡死过**（无唤醒源），要先验证唤醒才敢开。开法：`/sys/power/state` 写 `mem`，配合 `systemd-sleep` 钩子；风险高。
2. **`animations { off }`（niri 配置）**：过渡动画会唤醒 GPU，关掉能再省一点，代价是观感变硬。
3. **息屏超时 240s → 120s**：多数平板用 2 分钟。
4. **waybar 精简**：`pulseaudio` 模块换成 `wireplumber` 事件监听或降低刷新，可省一些 CPU（RSS 变化不大）。
5. **蓝牙**：`bluetooth.service` 常驻；不用耳机就 `systemctl disable --now bluetooth`。
6. **CPU 上限**：`scaling_max_freq` 从 2.8 GHz 限到 2.0 GHz 对大核功耗有帮助，但会拖慢编译/游戏。
