# P3 · imbridge：input-method-v2 桥接（G1 决策落定）

## 决策

**G1 = β**：自研 IM（imbridge）独占 `zwp_input_method_manager_v2`，中文引擎走 librime，UI 用 GTK4。
α 路线（fcitx5 + 外部虚拟键盘喂键）实测不可行，证据见 `docs/ime-spike.md`。

## imbridge 是什么

一个 ~450 行的 C 守护进程，夹在「niri 的 text-input 焦点」和「我们的键盘 UI」之间：

```
应用(text-input-v3) ──► niri ──► imbridge ──JSON/socket──► keyboard.py (GTK4)
                                    │
                                    └──► zwp_virtual_keyboard_v1 ──► 应用
```

职责：
1. 绑定 `zwp_input_method_manager_v2`（全局唯一，fcitx5 装的也是这个槽位，所以两者不能同时跑）
2. `activate` / `deactivate` → 通知 UI 弹出 / 收起键盘（这就是「自动弹收」的来源，无需猜测）
3. UI 发来的 `commit` / `preedit` / `key` → 翻译成 input-method-v2 请求写到应用
4. `grab_keyboard` 后把物理键盘按键原样转发给应用（接了实体键盘仍然能打）

## 构建与运行

```bash
cd osk/imbridge && make          # 需要 wayland-client、xkbcommon、json-c、wayland-scanner
./imbridge                       # 在 niri 会话里跑（WAYLAND_DISPLAY 指向 niri）
```

协议 XML 已随仓库提供（`protocol/`，来自 wlroots），无需系统装 `wayland-protocols` 的 v2 版本。

## IPC 协议（unix socket）

socket 路径：`$XDG_RUNTIME_DIR/niri-tablet-imbridge.sock`，一问一答都是单行 JSON。

UI → bridge：

| 消息 | 作用 |
| --- | --- |
| `{"cmd":"commit","text":"你好"}` | 上屏 |
| `{"cmd":"preedit","text":"ni hao","cursor":6}` | 更新预编辑（cursor 为**字节**偏移） |
| `{"cmd":"clear"}` | 清空预编辑 |
| `{"cmd":"key","keycode":30,"state":1}` | 发按键（1 按下 / 0 抬起，keycode 是 evdev 码） |
| `{"cmd":"ping"}` | 探活 |

bridge → UI：

| 消息 | 作用 |
| --- | --- |
| `{"event":"activate"}` | 有输入框获得焦点 → 弹键盘 |
| `{"event":"deactivate"}` | 焦点离开 → 收键盘 |
| `{"event":"surrounding","text":"…","cursor":N,"anchor":M}` | 输入框周边文本（做候选定位/智能联想用） |
| `{"event":"content_type","hint":N,"purpose":N}` | 输入类型（密码框不弹联想等） |
| `{"event":"unavailable"}` | 被别的 IM 接管，本进程应退出 |

**协议坑**：`zwp_input_method_v2.commit(serial)` 的 serial 必须等于已收到的 `done` 事件数，否则合成器会静默丢弃这次提交。imbridge 内部维护 `done_count` 并在每次 commit 时带上。

**grab 坑**：`zwp_input_method_keyboard_grab_v2` 的 opcode 0 是 `keymap`（不是 `key`），不实现它会刷 `listener function for opcode 0 ... is NULL`。imbridge 收到 keymap 后同步给虚拟键盘，保证转发的 keycode 语义一致。

## 验证结果（nabu 真机，嵌套 niri 内）

工具：`osk/testclient.py`（GTK4 Entry，把每次 changed 文本追加到 `/tmp/testclient.log`）、`/tmp` 探针。

| 步骤 | 结果 |
| --- | --- |
| imbridge 启动 | `seat/im/vk` 三个全局齐全，keymap 上传成功，socket 就绪 |
| 文本输入框获得焦点 | bridge 收到 `deactivate` → `activate`（自动弹收链路通） |
| `commit "你好"` | 客户端日志 `CHANGED:你好` ✅ |
| `preedit "zhong"` + `clear` | 应用按预编辑更新，清空后回到原文本 ✅ |
| `key` 转发（a、b） | 客户端日志 `CHANGED:你好a` → `CHANGED:你好ab` ✅ |
| 物理键盘 | 走 grab → virtual keyboard 转发，不吞键 |

## 环境踩坑

- **嵌套 niri 连着几次 roundtrip 卡死**：当时宿主 GNOME 会话已经卡住（后续整机软挂，SSH 密码登录也开始被拒），重启后同一套代码立刻正常。判断「wayland 客户端 hang」时先确认宿主会话健康：`/tmp/probe`（20 行 C）能在目标 display 上 roundtrip 成功再往下查。
- **真机 TTY 测试（停 gdm 跑 niri）会让整机挂掉一次**，SSH 随之失联。后续验证优先用嵌套 niri；必须进 TTY 时保留 `systemd-run --on-active=240 --unit=restore-gdm systemctl start gdm` 看门狗，并接受可能的重启。
- `pkill -f testclient` 会匹配到 SSH 那条命令行自身，把会话杀掉（表现为 ssh 退出码 255、无输出）。用 `pkill -f "[t]estclient"` 规避。
- 设备上 `make` 若源码时间戳比宿主机 rsync 来的二进制旧，会跳过重编 → 部署后跑 `make -B`，否则会拿到 x86_64 二进制报 `cannot execute binary file`。

## 下一步

- P4：`osk/keyboard.py`（GTK4 + layer-shell，QWERTY + 数字/符号层），先用 ASCII 直通 `key` 验证打字体验
- P5：接 librime（`extra/librime` + `brise`），候选栏 + 上/下翻页 + 反查
- 后续沿用本 socket 协议，UI 与引擎解耦，更换引擎不动 bridge
