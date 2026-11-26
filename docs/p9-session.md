# P9 · 会话与电源

目标：重启后直接进 niri 桌面；空闲自动关屏；亮度/音量/电源键可用；所有常驻组件交给 systemd 用户单元托管。

## 登录：greetd 直接以 user 身份跑 niri-session
平板没有实体键盘，任何要打密码的登录界面都用不了，所以**不留登录界面**。

`/etc/greetd/config.toml`（仓库 `greetd/config.toml`）：

```toml
[terminal]
vt = 1

[default_session]
command = "niri-session"
user = "user"
```

- greetd 启动即以 `user` 身份跑 `niri-session`，等效自动登录。
- 会话结束（注销/崩溃）后 greetd 会再拉一次，形成"退出即重登"。
- 想接外接键盘用登录界面时，把 `default_session` 换成 tuigreet 那两行（配置里已注释备好）：
  `command = "tuigreet --time --remember --asterisks --cmd niri-session"`, `user = "greeter"`。

### 踩过的坑
- **不能用 `[initial_session]` + tuigreet 做 default**：greetd 只在启动那一刻尝试一次 initial_session，
  一旦 `niri-session` 因为「旧会话还占着 seat」立刻退出，平板就停在 tuigreet 上，而 tuigreet 需要键盘 → 卡死。
- **`niri-session` 自带保护**：`systemctl --user -q is-active niri.service` 为真时直接 `exit 1`（打印
  `A niri session is already running.`）。所以**不要在会话还活着的时候重启 greetd**，否则 greetd 会
  连撞 5 次 `greeter exited without creating a session`，触发 `start-limit-hit` 而彻底失败；
  真失败时用 `sudo systemctl reset-failed greetd && sudo systemctl start greetd` 救回来。

## 关键 drop-in：niri 自己拉起 graphical-session.target
`~/.config/systemd/user/niri.service.d/10-tablet-components.conf`：

```ini
[Unit]
Wants=graphical-session.target
```

没有登录管理器（GDM/GNOME）时没人去激活 `graphical-session.target`，而我们的单元都是
`WantedBy=graphical-session.target`。加了这条 niri 启动后就会把 target 拉起来，带起全部组件。
（该 target 有 `RefuseManualStart=yes`，只能靠依赖启动。）

## 空闲与关屏（不做密码锁屏）
`systemd/swayidle.service`：

| 场景 | 动作 |
|---|---|
| 空闲 10 分钟 | `wlopm --off *`（面板断电） |
| 触摸/按键唤醒 | `wlopm --on *` |

**为什么不做密码锁屏**：gtklock/swaylock 走 `ext-session-lock-v1`，锁屏期间其他客户端的 layer surface
不可交互，我们的虚拟键盘弹不出来 → 平板上会把自己锁死。要做锁屏必须另做「锁屏自带的键盘」。
**也不做空闲挂起**：本机 `deep` 睡眠曾睡死（m00742 用户确认过）。

## 电源键 / 亮度 / 音量
- `/etc/systemd/logind.conf.d/10-nabu-tablet.conf`：`HandlePowerKey/HandleLidSwitch/HandleSuspendKey/
  IdleAction = ignore`，避免 logind 抢键或空闲挂起。
- `niri/config.kdl` 键位：`XF86PowerOff` → `scripts/powermenu.sh`、`XF86MonBrightness*` → `brightnessctl set 10%±`、
  `XF86Audio*` → `wpctl`。（平板本体没有亮度键，这些是给外接键盘用的。）
- 电源菜单：锁屏（gtklock，缺键盘时慎用）/ 休眠 / 重启 / 关机 / 注销。

## 常驻组件 = systemd 用户单元
`systemd/*.service`：`waybar`、`mako`、`swaybg`、`swayidle`、`keyboard`（rimeshim+imbridge+keyboard.py）、
`gestures`（手势守护）。全部 `WantedBy=graphical-session.target`，niri 的 `spawn-at-startup` 已删除。

```sh
./scripts/deploy.sh systemd
ssh … 'systemctl --user daemon-reload && systemctl --user enable swaybg mako waybar swayidle keyboard gestures'
```

> **deploy 注意**：`deploy.sh` 对 `.config/systemd/user/` 做 `rsync --delete`，必须排除 `*.wants/`，
> 否则每次部署都会把 enable 出来的软链接删掉（已加 `--exclude '*.wants/' --exclude '*.requires/'`）。

## 屏蔽 GNOME 遗留自启
niri 会拉 `xdg-desktop-autostart.target`，把 `/etc/xdg/autostart/*.desktop` 变成用户单元。其中
**fcitx5 自启会抢 input-method-v2 槽位**（imbridge 就收不到 activate），已屏蔽：

```sh
systemctl --user mask app-org.fcitx.Fcitx5@autostart.service
```

## 壁纸
- 自带 6 张（`assets/wallpapers/`，`assets/make-wallpapers.py` 生成；用户自己的放 `~/Pictures/Wallpapers/`）。
- `scripts/wallpaper.sh next|prev|pick|set <file>|current|list`；当前选择记录在 `~/.config/niri-tablet/wallpaper`，
  `swaybg.service` 启动时读它。
- 顶栏 🖼：点一下下一张，右键弹列表选，滚轮前后翻。

## 顶栏（m02287 要求的三处改动）
- 电量：`"format": "{icon} {capacity}%"`（🔋 + 数字），充电 `⚡`，tooltip 显示剩余时间与功率。
- WiFi：`📶` / `🌐`（有线）/ `📵`（离线），tooltip 显示 SSID 与信号。
- 关闭按钮：从普通的 `✕` 文字改成独立圆角胶囊（`#custom-close`，粉色底 + 边框，`border-radius: 26px`）。

## 睡眠/唤醒：真凶是 niri 自带的电源键处理（2026-11-26 定位）

现象：按电源键 → 锁屏灭屏 → 再按 → **亮一下就又灭，怎么按都醒不来**。

排查路径（每次都留证据，否则只能瞎猜）：

1. 第一版用 logind 的 `HandlePowerKey=suspend`：唤醒的那一次按键被 logind 当成新的按键，
   立刻又挂起。→ 改成自己写的 `nabu-sleepd` 读 `/dev/input/event0`，加宽限期。
2. 仍然复现。给 sleepd 加**三重唤醒检测**（循环间隔 gap / `suspend_stats` 计数 /
   logind `PrepareForSleep(false)`）+ **swallow-until-release** + 8 秒宽限 +
   所有判断写 `/var/log/nabu-sleepd.log`。
3. 读日志发现关键事实：

   ```
   sleepingd 日志：全是 "ignored press" / "resume via loop gap"，一次挂起都没发起；
   journal：suspend requested from client PID 897 ('niri') (unit user@1000.service)
            一秒内连发 7 次
   ```

   → **niri 26.x 自己处理电源键**，直接调用 logind 的 `Suspend`。这条路径不看
   `HandlePowerKey`（那是 logind 自己读键时才用的设置），所以 logind / sleepd 层的
   去抖全部无效。

修法（`niri/config.kdl`）：

```kdl
input {
    // niri 的电源键处理绕过 logind 设置，必须关掉，交给 nabu-sleepd
    disable-power-key-handling
    keyboard { xkb { layout "us" } }
    touchpad { tap; natural-scroll }
}
```

生效方式：`niri msg action load-config-file`（热重载即可，无需重启会话）。

修好后日志（`/var/log/nabu-sleepd.log`）：

```
16:31:34 [sleepd] short press -> lock + suspend
16:31:50 [sleepd] resume via loop gap 1.5s; ignoring power key for 8.0s
16:31:50 [sleepd] pwrkey event value=1 ... ignored press (waiting release after wake)
16:31:50 [sleepd] key released -> swallow cleared
```

journal 侧变成 `suspend requested from client PID ... ('systemctl') (unit nabu-sleepd.service)`。

### 当前行为
| 操作 | 结果 |
|---|---|
| 短按电源键 | 锁屏上屏 0.35s → `systemctl suspend`（s2idle） |
| 唤醒（再按） | 回到锁屏，8 秒内任何按键都被丢弃，不会再次挂起 |
| 上滑 | 解锁回桌面 |
| 长按电源键 | `HandlePowerKeyLongPress=poweroff` 强制关机（逃生口） |

### 相关组件
- `sleepd/sleepd.py` → `/usr/local/lib/nabu-sleepd/sleepd.py`，`nabu-sleepd.service`（root）。
- `system/nabu-lock-hook.sh` → `/usr/local/bin/nabu-lock-hook`（`pre`：拉起锁屏单元 + 显式 show）。
- `system/nabu-lock-on-sleep.service`（`Before=sleep.target`）、`system/nabu-sleep-mode.service`
  （开机写 `s2idle`）、`system/49-nabu-tablet.rules`（polkit 允许无交互挂起）。
- 日志：`/var/log/nabu-sleepd.log`（重启不丢）、`journalctl -b | grep sleepd`。

## 回退
```sh
sudo systemctl disable greetd && sudo systemctl enable --now gdm   # 回 GNOME 登录
```
gdm 只是 disable，没卸载；`/etc/greetd/` 与 logind drop-in 留着不影响 GDM。
