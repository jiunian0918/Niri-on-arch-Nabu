# P3 · 输入法决策门 G1 实验记录（2026-11-25）

## 结论

**α 路线（fcitx5 当引擎 + 外部键盘喂键）不可行，改走 β（自研键盘 + 自研 IM 桥 + rime 引擎）。**

## 环境

- 设备：nabu，已装 `fcitx5 5.1.23-1`、`fcitx5-chinese-addons 5.1.15-2`、`fcitx5-configtool`、`fcitx5-gtk`、`fcitx5-qt`
- 测试方式：全部在**嵌套 niri** 里做（GNOME 会话内开窗口），不动 GDM
- 客户端：`osk/testclient.py`（GTK4 `Gtk.Entry`，把 `changed` 文本写进 `/tmp/testclient.log`，无需人眼判断）

## 实验 1：niri 里 fcitx5 是否能拿到应用输入上下文

嵌套 niri 内启动 fcitx5 + testclient，`/controller.DebugInfo`：

```
IC [e1b6...] program:dev.nabutest.entry frontend:wayland_v2 cap:72 focus:1
IC [e6a5...] program: frontend:wayland_v2 cap:72 focus:0
```

→ fcitx5 确实绑上了 `zwp_input_method_v2`，应用 IC 处于 focus。

## 实验 2：portal 接口注入按键（Plasma 虚拟键盘那条路）

`/org/freedesktop/portal/inputmethod` → `CreateInputContext` 返回
`/org/freedesktop/portal/inputcontext/N`，接口 `org.fcitx.Fcitx.InputContext1`，
方法 `ProcessKeyEvent(u keysym, u keycode, u state, b isRelease, u time) -> b`。

结果：`FocusIn()` 成功、`fcitx5-remote -o` 后 `state=2`、`-n` = pinyin，
但 `ProcessKeyEvent` 对 `n i h a o space` **全部返回 handled=False**，应用无任何文本。

## 实验 3：IBus 兼容前端（fcitx5 占着 `org.freedesktop.IBus`）

`GTK_IM_MODULE=ibus` 启动 testclient → 应用以 `frontend:ibus` 注册（`focus:1`），
fcitx5 导出 `/org/freedesktop/IBus/InputContext_0`。

`Enable` / `FocusIn` / `IsEnabled=True` 都成功，`ProcessKeyEvent(u,u,u)->b`
对全部按键仍是 **handled=False**；`fcitx5-remote -s pinyin` 切换 IM 后无变化。

→ 两条"外部驱动 fcitx5"的路都堵死。fcitx5 的 DBus 前端更像是"给 UI 读状态"（preedit/候选/Show-Hide），而不是接收合成按键。

## β 架构（据此定稿）

```
┌──────────────┐  JSON/unix socket   ┌──────────────────────┐  input-method-v2   ┌──────┐
│ keyboard.py  │ ──────────────────► │ imbridge (C, ~400 行) │ ─────────────────► │ 应用 │
│ GTK4 layer   │ ◄────────────────── │  + virtual-keyboard   │   commit/preedit   │      │
│ 键位/候选栏  │   activate/deactivate│  收 text-input 焦点   │                    └──────┘
└──────┬───────┘                     └──────────────────────┘
       │ ctypes
┌──────▼───────┐
│ librime 1.17 │  ← extra/librime + extra/brise（luna_pinyin）
└──────────────┘
```

- 自动弹收靠 `input-method-v2` 的 activate/deactivate（`text-input-v3` 焦点变化），这是 Gboard 式体验的前提
- 只有 imbridge 一个进程持有 input-method-v2，与任何现有 IME 都不冲突（也就不需要 fcitx5）
- 中文引擎用 librime（extra 有包），通过 C shim 暴露"按键进 / 候选+提交出"，UI 用 ctypes 调
- 备选：不写 bridge，先做"手动开关 + 自带引擎"的 v0，确认键位/候选交互手感后再补 bridge

## 顺带确认

- `niri msg layers` 能看到 layer-shell 表面：`wallpaper`（Background）、`waybar`（Top）
- `extra/librime 1:1.17.0-6`、`extra/brise 0.35.20160920-1` 可装
