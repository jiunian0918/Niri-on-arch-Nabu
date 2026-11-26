# P9 睡眠 / 待机 / 锁屏

目标：实体电源键 → 锁屏 → 挂起；唤醒后回到锁屏，上滑解锁；**不能睡死、不能自锁死**。

## 为什么是 s2idle 而不是 deep

linux-nabu 的 CHANGELOG 写得很明确：

- `7.3.5-3`：`Defaulted suspend to s2idle to avoid deep auto-wake` —— deep 会被各种
  wakeup source 立刻弹回来，甚至醒不来。
- `7.3.1-1`：加了 `pm_s2idle_set_wake_irq` 的 **300 ms 宽限窗口**，避免电源键松手
  的瞬间就被唤醒（否则按下即醒，等于不能用）。

所以：`/sys/power/mem_sleep` 固定成 `s2idle`（内核状态是 `[s2idle] deep`），由
`system/nabu-sleep-mode.service` 在开机时写入（oneshot，`WantedBy=multi-user.target`）。

## 为什么不用 gtklock / swaylock

它们走 `ext-session-lock-v1`。niri 支持这个协议，但锁屏期间 **layer-shell 客户端
拿不到输入** —— 我们的虚拟键盘就是 layer-shell 客户端，于是平板会自锁死（没有
实体键盘输不了密码）。

所以自己写一层 `lock/lock.py`：普通 layer-shell `TOP` 层 + 键盘独占，盖住整屏，
半透明黑（`rgba(8,8,10,0.45)`）+ 大时钟 + 日期 + “上滑解锁”，上滑 ≥130 逻辑像素
（且纵向为主）解锁；Esc/Enter 也能解锁（调试用）。

## 组件

| 文件 | 作用 |
| --- | --- |
| `lock/lock.py` | 锁屏层，常驻进程，ctl socket `$XDG_RUNTIME_DIR/niri-tablet-lock.ctl`（`show/hide/toggle/unlock`） |
| `systemd/niri-lock.service` | 用户单元，会话启动就以 `--hidden` 拉起 |
| `scripts/lock.sh` | `toggle/show/hide/unlock`，socket 不在就冷启动一次 |
| `scripts/sleep.sh` | 先 `lock.sh show`，再 `systemctl suspend` |
| `system/nabu-lock-hook.sh` | 装了 root 侧：挂起**前**把锁屏层显示出来 |
| `system/nabu-lock-on-sleep.service` | root 侧 oneshot，`Before=sleep.target`，`WantedBy=sleep.target` |
| `system/nabu-sleep-mode.service` | 开机写 `s2idle` |
| `system/49-nabu-tablet.rules` | polkit：允许 `user` 在任意会话挂起/重启/关机（无键盘输密码） |

### 关键坑：hook 里 `systemctl --user start` 是空操作

锁屏层是常驻的（`graphical-session.target` 起来时就已经在跑、只是隐藏），
所以挂起前再 `start` 什么都不会发生 —— 用户会看到桌面直接黑屏。
hook 必须显式发 `lock.sh show`（也就是往 ctl socket 写一条 `{"cmd":"show"}`），
再 `sleep 0.35` 等合成器把遮罩画上去。

### 电源键链路（v2：自己守护，不用 logind 的 HandlePowerKey=suspend）

第一版用 `logind HandlePowerKey=suspend`，实测出现**唤醒即再睡**的死循环：

> 按一下电源键会锁屏、灭屏；再按一下会回来，但马上又进入锁屏灭屏，醒不来。

原因：唤醒的那一次按键本身也会被 logind 当成"一次新的按键"，于是立刻再次挂起。
内核的 `pm_s2idle_set_wake_irq` 300ms 宽限只解决"按下即醒"，解决不了这个。

v2 改为 `sleepd/sleepd.py`（root 守护，`nabu-sleepd.service`）：

- 直接读 `/dev/input/event0`（`pm8941_pwrkey`，按 `/sys/class/input/event*/device/name` 找名字里带 pwrkey 的设备）；
- 订阅 logind 的 `PrepareForSleep(false)` 记录"刚醒来"的时刻；
- **唤醒后 `RESUME_GRACE = 2.5s` 内的按键一律忽略**，另外 `DEBOUNCE = 1.5s` 防连击；
- 短按 → `/usr/local/bin/nabu-lock-hook pre`（锁屏层 show） → `systemctl suspend`。

配套配置：

- logind：`HandlePowerKey=ignore`（短按归 sleepd）、`HandlePowerKeyLongPress=poweroff`（长按强制关机，逃生口）、`HandleSuspendKey/HibernateKey/LidSwitch=ignore`、`IdleAction=ignore`。
- niri：`XF86PowerOff` 绑定**移除**（避免 sleepd 与 niri 双重挂起）。
- 电源菜单里的「睡眠（锁屏）」仍然走 `scripts/sleep.sh`（不经过电源键，无去抖问题）。

## 验证记录（2026-11-25）

- `rtcwake -m no -s 55` + `systemctl suspend`：`PM: suspend entry (s2idle)` 15:47:37.99
  → `PM: suspend exit` 15:48:33.21，**55.2 s 后由 RTC 自动唤醒**，系统未重启
  （uptime 连续）、postgres 无异常、SSH 恢复。
- hook 日志：`nabu-lock-hook: lock overlay shown before suspend`，锁屏层 `[lock] show`，
  真机手指上滑 `[lock] swipe up -308 -> unlock` → 解锁成功。
- 唤醒后输出正常：`1600x2560 @ 60.000 Hz`、逻辑 1280x800、`Transform: 90°`。
- 功耗：测试时设备被插上电（`energy_now` 上升 669 mWh），**本次无法测挂起功耗**；
  需拔电后重测。

## 安装 / 回退

```sh
# 安装 root 侧（hook、sleepd、units、polkit、logind 配置一次装好）
sudo bash ~/.local/share/niri-tablet/scripts/install-system.sh

# 关掉自动锁屏/挂起
sudo systemctl disable --now nabu-lock-on-sleep.service
sudo rm /etc/systemd/system/nabu-lock-on-sleep.service /usr/local/bin/nabu-lock-hook
# 电源键恢复成"关机"
sudo systemctl disable --now nabu-sleepd.service
sudo sed -i 's/^HandlePowerKey=.*/HandlePowerKey=poweroff/' /etc/systemd/logind.conf.d/10-nabu-tablet.conf
sudo systemctl restart systemd-logind
# 回到 deep（不推荐）
sudo systemctl disable --now nabu-sleep-mode.service
```
