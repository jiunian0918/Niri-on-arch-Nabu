# P12 Noctalia 顶栏（替换 waybar / mako / 自研启动器 / 自研 WiFi 面板）

## 为什么换

| 方案 | 内存 | 说明 |
|---|---|---|
| waybar + mako + launcher + wifi（旧） | ≈ 446 MB | 四个进程，启动器 148 MB、WiFi 面板 140 MB 常驻 |
| Noctalia 5.6（现在） | 247 MB | 单进程，bar / 启动器 / 控制中心 / 通知 / OSD / 设置 / 会话全包 |

Noctalia 是原生 C++23 + OpenGL ES 的 Wayland shell，无 Qt、无 GTK 依赖，源码里明确支持 niri。

## 编译（必须在设备上做）

平板是 aarch64，开发机是 x86_64，二进制不能跨架构，所以开发机只能用来校验配置，
最终二进制一定在设备上编：

```bash
sudo pacman -S --needed meson just sdbus-cpp tomlplusplus libqalculate stb jemalloc
cd ~/src/noctalia            # commit b7e9067
just configure release "$HOME/.local"
just build release
just install release         # → ~/.local/bin/noctalia
```

`just configure release` 会开 `-Db_lto=true`，最后的链接在设备上要跑好几分钟，
日志末尾出现 `BUILD-OK` 才算完成。

> `SUDO_ASKPASS` 用的脚本必须是 `#!/bin/sh` + `echo "$PASS"` 且 `chmod 700` 的**可执行文件**，
> 否则 sudo 报 `unable to run /tmp/.ap: Exec format error` 或 `Permission denied`。

## 配置

配置文件 `~/.config/noctalia/config.toml`（仓库内 `noctalia/config.toml`）。
关键点：

```toml
[lockscreen]
enabled = false                     # 平板不用它的锁屏（PAM 密码 + ext-session-lock）

[idle.behavior.lock]
enabled = false
[idle.behavior.screen-off]
enabled = false                     # 关屏/挂起交给 swayidle + sleepd

[wallpaper]
enabled = false                     # 壁纸仍由 swaybg + wallpaper.sh 管

[bar.main]
position = "top"
thickness = 52                      # 触摸友好（waybar 是 52，逻辑像素）
radius = 18
margin_edge = 8
padding = 12
widget_spacing = 8
background_opacity = 0.55
compositor_blur = false             # niri 没有模糊
start = ["launcher", "workspaces"]
center = ["clock"]
end = ["close_button", "keyboard_button", "wallpaper_button", "tray",
       "notifications", "network", "volume", "battery", "control-center", "session"]
```

三个自定义按钮把原有能力接过来：

```toml
[widget.close_button]
type = "custom_button"
glyph = "x"                         # Tabler 图标名，不是 emoji
tooltip = "关闭当前窗口"
[widget.close_button.actions]
left = "exec niri msg action close-window"

[widget.keyboard_button]
type = "custom_button"
glyph = "keyboard"
tooltip = "显示 / 收起键盘"
[widget.keyboard_button.actions]
left = "exec bash -lc '\"$HOME/.local/share/niri-tablet/scripts/kbdbtn.sh\" toggle'"

[widget.wallpaper_button]
type = "custom_button"
glyph = "photo"
tooltip = "换壁纸"
[widget.wallpaper_button.actions]
left = "exec bash -lc '\"$HOME/.local/share/niri-tablet/scripts/wallpaper.sh\" next'"
```

坑：`[shell.launcher] default_view` 只接受 `recent | pinned | all | categories`，
写 `grid` 会有 `unknown value "grid"` 警告；`layout` 只有 `full | simple`。

## 服务

`systemd/noctalia.service`（用户单元）：

```ini
[Service]
Type=notify
Environment=WAYLAND_DISPLAY=wayland-1
ExecStart=%h/.local/bin/noctalia
Restart=on-failure
[Install]
WantedBy=graphical-session.target
```

`scripts/deploy.sh` 的 `noctalia` 目标把 `noctalia/` 同步到 `~/.config/noctalia/`。

## 切换步骤（已执行）

```bash
systemctl --user stop waybar.service mako.service      # 保留 swaybg（壁纸）
systemctl --user daemon-reload
systemctl --user enable --now noctalia.service
systemctl --user disable --now launcher.service wifi.service   # 自研面板退休
```

## 键盘抑制（重要）

Noctalia 的启动器 / 控制中心 / 设置都是 layer-shell 客户端，聚焦时会让 imbridge 收到
`activate`，我们的虚拟键盘就会盖住半屏。所以 `osk/keyboard.py` 里加了一层门控：

```python
def foreign_panel_open():
    out = subprocess.run(["niri", "msg", "layers"], capture_output=True, timeout=0.4, text=True)
    ns = None
    for line in out.stdout.splitlines():
        s = line.strip()
        if s.startswith("Namespace:"):
            ns = s.split(":", 1)[1].strip().strip('"')
        elif s.startswith("Keyboard interactivity:") and ns:
            if ns.startswith("noctalia-") and s.split(":", 1)[1].strip() != "none":
                return True
    return False
```

第一版只判断 `"noctalia-" in stdout`，结果**永久为真**（panel / click-shield surface 常驻
映射），键盘再也不弹。必须看该 surface 此刻的 `Keyboard interactivity` 是不是 `none`。

收到 `activate` 时若 `foreign_panel_open()` 为真：打印
`[keyboard] noctalia panel open, skip activate` 并直接返回，不动窗口。

## 验证记录

- `niri msg layers`：`wallpaper`(Background) / `niri-tablet-keyboard` / `noctalia-bar-main`(Top)。
- Noctalia 日志：`[bar] creating #0 "main" on DSI-1 …, thickness=52 position=top reserve_space=true exclusive_zone=60`。
- 截图亮度剖面（2560×1600）：y=0..12 是壁纸 (101,76,91)，y=16 起栏体 (57,46,65)，
  y≈116 回到壁纸色 → 栏高 104 物理 = 52 逻辑；横向亮块：x≈272–384（launcher+workspaces）、
  1252–1318（时钟）、1700–2238（右侧图标组）。
- 键盘门控双向验证：打开启动器 → `skip activate` 且键盘不出（`size 0x0`）；
  关闭启动器、聚焦输入框 → `[keyboard] size 1280x180` 且 layer 回来。
- 按钮链路：`kbdbtn.sh toggle` → `hidden by button` / `shown by button`；
  `niri msg action close-window` 关闭了测试窗口；`wallpaper.sh next` / `set` 正常切换与还原。
- 内存：noctalia 247 MB，替换掉的 waybar 104 + mako 54 + launcher 148 + wifi 140 ≈ 446 MB。

## 回退

```bash
systemctl --user disable --now noctalia.service
systemctl --user enable --now waybar.service mako.service launcher.service wifi.service
tar -xf ~/backups/shell-snapshot-20261126-1236.tar.zst -C ~
```

完整的旧配置快照在 `~/backups/shell-snapshot-20261126-1236.tar.zst`（3.1 MB）与
`system-snapshot-20261126-1236.tar.zst`，见 `docs/restore-shell.md`。

## 亮度（控制中心滑块）

### 现象

控制中心里亮度滑块是灰的，IPC 直接报错：

```text
$ noctalia msg brightness-set 30
error: brightness control unavailable
$ cat /sys/class/backlight/ktz8866-backlight/brightness
921                       # 完全没动
```

### 原因

Noctalia 的 brightness service 只接受**能匹配到活动输出（DRM connector）的背光设备**：
它先读 `/sys/class/backlight/*`，再用 `fs::canonical(sysfs + "/device")` 去和 `/sys/class/drm/*` 比对路径。
这台机器的背光是 i2c 上的 `ktz8866`：

```text
/sys/class/backlight/ktz8866-backlight
  -> ../../devices/platform/soc@0/8c0000.geniqup/880000.i2c/i2c-0/0-0011/backlight/ktz8866-backlight
```

`device` 指向 i2c 控制器，跟 `card0-DSI-1` 没有任何父子关系 → 匹配失败 →
代码里走 `disabledDisplayForOutput()`，`controllable = false`，滑块灰掉。

KDE 那边不用管这件事：PowerDevil 直接拿 `/sys/class/backlight` 里唯一的设备就用了，
不做 connector 匹配（参考仓库 `plasma/` 里也没有额外背光配置，走的是 Plasma 默认行为）。
所以我们这里的做法是**把「输出 → 背光设备」的映射显式写出来**，效果等价于 KDE，但不用打补丁。

### 配置

`noctalia/config.toml`：

```toml
[brightness]
enable_ddcutil = false          # 没有 DDC/CI 显示器，别去 probe i2c
sync_all_monitors = false
minimum_brightness = 0.04       # 别让滑块能拖到全黑（背光 0 会像死机）

[brightness.monitor.DSI-1]
match = "DSI-1"                 # 按 connector 名精确匹配
backend = "backlight"           # 只用 sysfs 背光，不走 ddcutil
backlight_device = "ktz8866-backlight"
```

`match` 支持 connector 名精确匹配，或在 description / make / model / serial 里做整词匹配；
`backend` 可选 `auto | none | backlight | ddcutil`。

### 验证

```text
[INF] [brightness] using explicitly configured backlight 'ktz8866-backlight' for connector DSI-1
[INF] [brightness] found backlight candidate 'ktz8866-backlight' type='raw' current=45% connector=DSI-1
[INF] [brightness] selected backlight 'ktz8866-backlight' type='raw' connector=DSI-1
```

| 操作 | sysfs brightness | 说明 |
|---|---|---|
| `noctalia msg brightness-set 45` | 921 | 45% |
| `noctalia msg brightness-set 30` | 614 | 30% |
| `noctalia msg brightness-set 0` | 82 | 被 `minimum_brightness` 夹到 4% |
| `noctalia msg brightness-up 5` | 921 → 1023 | 步进 |

### 实物亮度键也走 Noctalia

`niri/config.kdl`：

```kdl
XF86MonBrightnessUp { spawn "sh" "-lc" "exec $HOME/.local/share/niri-tablet/scripts/brightness.sh up 5"; }
XF86MonBrightnessDown { spawn "sh" "-lc" "exec $HOME/.local/share/niri-tablet/scripts/brightness.sh down 5"; }
```

`scripts/brightness.sh up|down|set` 先试 `noctalia msg brightness-*`（这样会弹 Noctalia 的 OSD），
Noctalia 没跑再退回 `brightnessctl -q set "5%+"`。实测按下时 `niri msg layers` 里出现
`noctalia-osd` 层。

> 前提仍然是 P10 那条 udev 规则：`/sys/class/backlight/*/brightness` 需要
> `chgrp video` + `chmod 664`，且用户在 `video` 组里（`id` 显示 `983(video)`）。

## 刷新率（控制中心磁贴，插件实现）

面板原生只上报一个分辨率（`1600x2560`），niri 看到的两个模式区别只在刷新率
（60.000 / 120.000）。用 `niri msg output <out> mode <WxH@R>` 可以运行时切换，
立即生效、不重启会话；但它是**临时**的（写配置或 `load-config-file` 会回落到
`niri/config.kdl` 里的 `mode`），所以另存状态并在开机时重放。

控制中心那格不是顶栏按钮，是 **Noctalia 插件**（插件 API 的 `[[shortcut]]` 磁贴）：

```
noctalia/plugins/nabu-refresh/plugin.toml   # id = "nabu/refresh"
noctalia/plugins/nabu-refresh/refresh.luau  # setLabel/setIcon/setActive + onClick
```

安装位置是 `~/.local/share/noctalia/plugins/nabu-refresh/`（`deploy.sh plugins`），
在 `noctalia/config.toml` 里启用并排进控制中心：

```toml
[plugins]
enabled = ["nabu/refresh"]

[[control_center.shortcuts]]
type = "nabu/refresh:refresh"
```

磁贴标签显示当前速率（`60 Hz` / `120 Hz`），点一下切换，右键刷新读数。

脚本侧 `scripts/refresh.sh`（`toggle|60|120|status|apply`）：

- `toggle` / `60` / `120`：`niri msg output DSI-1 mode …`，同时写 `~/.config/niri-tablet/refresh`
- `status`：从 `niri msg outputs` 里解析当前 `@ R Hz`
- `apply`：开机由 `systemd/refresh.service`（oneshot，`WantedBy=graphical-session.target`）调用，等 socket 就绪后重放保存的速率

坑：`noctalia.runAsync({ "sh", path, "status" })` 里路径若来自 `expandPath()` 会变成
绝对路径没问题，但**用参数数组形式时 `~` 不会被展开**；改成字符串形式
`noctalia.runAsync("sh " ~ "/…/refresh.sh status")` 走 `/bin/sh -c` 才稳（否则
`exit 127: 没有那个文件或目录`）。另外插件磁贴是**懒加载**的：`readStatus()`
只在脚本加载时跑一次，控制中心重开不会重读——切换后由 `onClick` 自己回读。

## 壁纸（从 swaybg 搬到 Noctalia）

壁纸改由 Noctalia 自己画，`swaybg.service` 已从 nabu 删除（unit 归档在
`legacy/waybar-shell/systemd/swaybg.service`）。

```toml
[wallpaper]
enabled               = true
fill_mode             = "crop"
directory             = "~/Pictures/Wallpapers"
transition_on_startup = false
```

脚本侧：`scripts/wallpaper.sh` 只要检测到 `noctalia` 进程，就走
`noctalia msg wallpaper-set <绝对路径>`（持久化，重启后仍是这张），否则回退
`swaybg -i … -m fill`。`next/prev/set/pick/list` 五个子命令行为不变。

控制中心 / bar 上的 🖼 按钮仍旧调 `wallpaper.sh next`。

### 实测代价（没有想象中省）

| 方案 | 常驻内存 | 空闲 CPU |
|---|---|---|
| swaybg（旧） | 21 MB | 0.00% |
| Noctalia 画壁纸（新） | +30 MB（noctalia 134 → 164 MB） | 0.28% |

所以这不是省内存的优化，收益只是"少一个进程、少一层 surface"。想退回 swaybg：
`noctalia msg config-set wallpaper.enabled false`，再把 `swaybg.service` 从
`legacy/waybar-shell/systemd/` 拷回 `~/.config/systemd/user/` 并 enable。

### 关于「壁纸颜色不对」——是 grim 的问题，不是 Noctalia

用 `grim` 截图去取色会**通道整体旋转一位**（源 RGB → 像素值 BGR），于是红蓝互换、
壁纸看着发紫。判断依据：

- `niri msg action screenshot-screen`（niri 自己编码 PNG）拍同一屏，颜色是正确的；
- 用纯色四分图（红/绿/蓝/白）在 swaybg 与 Noctalia 下各测一遍，两者经 grim 都会旋转。

**结论**：以后凡是校验颜色，必须用 `niri msg action screenshot-screen`，不要用 grim；
也正因为这个假象，我一度给 `wallpaper.sh` 加过"预旋转通道"的 hack，已删除。

### CPU 相关（实测）

- 整机忙时（25s 采样）：**1.6%**，其中 pipewire 0.9%、几个 kworker 0.7%、noctalia 0.3%
- `[shell.animation] enabled = false`：noctalia 空闲 CPU 2.1% → **0.4%**
- `[bar.main] shadow = false`：再省一点每帧合成
- 60Hz 已固定、亮度线性、息屏由 `swayidle` 在 4 分钟触发 `power-off-monitors`

## 代理（已从本仓库移除）

这台设备上还跑着 mihomo 做系统代理，但**节点配置与相关插件属于个人环境**，
不随本仓库发布。控制中心的代理磁贴（`noctalia/plugins/nabu-proxy`）同理，
留在本地、不纳入公开代码；`scripts/deploy.sh` 已将其排除，重新部署不会误删。

## 顶栏布局（2026-11-26 调整）

```toml
start = ["launcher", "workspaces", "keyboard_button", "close_button"]
end   = ["tray", "notifications", "network", "volume", "battery", "control-center", "session"]
```

- 键盘 ⌨ 与关闭 ✕ 从右侧移到**左侧**（`custom_button`）。
- 去掉原来的「换壁纸」按钮（`[widget.wallpaper_button]`）：壁纸现在由 Noctalia
  自己的壁纸面板管（控制中心 `wallpaper` 磁贴），`scripts/wallpaper.sh` 只留作命令行用。
