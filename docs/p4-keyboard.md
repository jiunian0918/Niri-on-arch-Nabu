# P4 键盘 v0（GTK4 + layer-shell）

## 目标

用最小可用键盘打通「触摸点键 → 应用收到字符」的完整链路，并验证 **exclusive zone 让窗口自动让位**（不遮挡输入框），为后续候选栏、浮动形态打底。

## 组成

| 进程 | 语言 | 职责 |
|---|---|---|
| `imbridge` | C | 占 `zwp_input_method_manager_v2`，收 text-input 焦点事件，把字符 `commit` 给应用，把按键转发给 `zwp_virtual_keyboard_v1` |
| `keyboard.py` | Python/GTK4 | layer-shell 键盘面板：绘制键位、处理触摸、把点击翻译成 imbridge 命令 |

两者通过 `$XDG_RUNTIME_DIR/niri-tablet-imbridge.sock` 上的 JSON 行协议通信。

## 键盘面板

- `Gtk.ApplicationWindow` + `gtk4_layer_shell`：`set_layer(TOP)`、anchor 左/右/下、`set_exclusive_zone(300)`、`namespace = "niri-tablet-keyboard"`。
- 布局：4 行 QWERTY（`qwertyuiop` / `asdfghjkl` / `zxcvbnm` + 符号层切换）+ 底行（`123`、`⇧`、空格、`⌫`、`↵`）。
- 样式：深紫半透明玻璃胶囊 `rgba(28,14,44,.88)`，按键 `rgba(255,255,255,.09)`，按下变粉 `rgba(255,110,199,.55)`，圆角 14px，字体 Noto Sans CJK SC 20px。

### exclusive zone 的效果

键盘 `exclusive_zone = 300` 后，niri 把顶层窗口的可用工作区自动缩小：

```
点键前 focused-window tile_size = [1264, 724]
键盘出现后            tile_size = [1264, 424]   # 724 - 300
```

窗口自己 reflow，输入框永远在键盘上方 —— 这正是需求 ② 里「键盘不遮挡输入框」的地基。

## 三个必须知道的坑

1. **layer-shell 必须先于 gi 加载**
   ```python
   ctypes.CDLL(ctypes.util.find_library("gtk4-layer-shell"), mode=ctypes.RTLD_GLOBAL)
   import gi  # 之后才能 import gtk4_layer_shell
   ```
   否则报 `Failed to initialize layer surface, GTK4 Layer Shell may have been linked after libwayland`。

2. **niri 不从 keycode 推导修饰键**
   按下 shift 的 keycode 不会让后续字符变成大写，必须显式发 `zwp_virtual_keyboard_v1_modifiers`。imbridge 因此提供 `{"cmd":"mods","depressed":N}`，`tap(key, shift=True)` 的顺序是：shift down → `mods(1)` → key → `mods(0)`。

3. **fcitx5 会抢占 input-method-v2 槽位**
   fcitx5 daemon 在跑的时候 imbridge 收不到 `activate`。测试和日常使用 imbridge 时必须 `pkill -x fcitx5`。

## 验证

```bash
bash ~/.local/share/niri-tablet/scripts/test-keyboard.sh
```

脚本会停掉 fcitx5、拉起 imbridge / 测试客户端 / 键盘，通过控制 socket 依次点 `n i h a o A ! 1`，然后断言客户端最后一行的文本是 `nihaoA!1`。

控制 socket：`$XDG_RUNTIME_DIR/niri-tablet-keyboard.ctl`

```json
{"cmd": "tap", "key": "a"}
{"cmd": "show"}
{"cmd": "hide"}
{"cmd": "quit"}
```

它和真实触摸走同一条 `press_char()` 路径，所以能用来做回归测试。

## 已知限制（P5/P6 处理）

- 只有英文/符号，没有中文候选栏 → P5 接 librime。
- 打中文时没有 preedit 预览、没有候选词。
- 不能浮动、不能缩放 → P8。
- 长按无重复、无滑动输入、无音效反馈。


## 关窗（无物理键盘）

平板没有 Mod+Shift+Q，所以给了两条触摸路径：

1. **应用自己的标题栏**：去掉了 `prefer-no-csd`，GTK/Qt 应用会画自己的 headerbar，右上角就是 ✕。只对**新开的**窗口生效（旧的窗口要重开）。
2. **waybar 的 ✕ 按钮**（右侧，电源左边）：点一下关掉当前焦点窗口，走 `scripts/closewindow.sh` → `niri msg action close-window`；右键把手势/触摸板关掉的浮动切换补回来（`toggle-window-floating`）。

重载配置用 `niri msg action load-config-file`（不是 `reload-config`）。

### 启动器 / 浮层怎么关（P2 遗留问题）

fuzzel 是 `overlay` 层 + `keyboard interactivity: exclusive` 的 surface，点外面不会消失，平板上原本没法退出。三条出路，都实现了：

1. **同一个「搜索」按钮再点一次**：`scripts/launcher.sh` 有 fuzzel 就 kill，没有就启动（开关语义）。
2. **waybar ✕**：`scripts/closewindow.sh` 现在先看有没有 fuzzel，有就关它，没有才 `close-window`。
3. **键盘上的 Esc 键**（底行 123 右边）：虚拟键盘发出的键会送到独占焦点的 surface，所以 fuzzel 也能被 Esc 关掉（已实测 `esc closed fuzzel`）。

## 布局（2026-11-25 重做）

**abc（默认）**——字母区 + 仿实体键盘的功能键，不再有数字行和符号行：

```
Esc  q w e r t y u i o p
Tab  a s d f g h j k l    ↵
⇧    z x c v  ,  .  b n m
Ctrl  中/英  ?123  空格  ⌫  ⌄
```

`Ctrl` 和 `中/英` 并排放在最底下（m01951 的要求），`⌫` 也从右上角挪到这儿——
原先右上角那颗点了没反应（它贴在 surface 最右缘，触点大概被裁掉了），挪下来后
实测有效（`abcx.,ok` → 退格 → `abcx.,o`）。`,` `.` 跟在 `m` 后面，按实体键盘长。

Esc/Tab/Ctrl/⇧/↵/⌫ 都在实体键盘该在的位置（左上角 Esc/Tab、左侧 Ctrl/⇧、右侧 ⌫/↵）。
`?123` 是唯一的层切换键——不留它就没法输入数字了。Ctrl 是粘滞的，按一次点亮，
下一个字符以 Ctrl 组合发出（`{"cmd":"mods","depressed":4}` + 键码），发完自动熄灭。

**123**——左边九宫格拨号，右边符号：

```
1 2 3  ! @ # $ % ^ & *
4 5 6  ( ) - _ = + [ ] {
7 8 9  } ; : ' " < > ?
0   abc  空格  ⌫  ↵  ⌄
```

数字键直接走虚拟键盘，不经过 rime（否则拼音引擎会吃掉数字）。

**分体**两半各 38% 宽，中间 24% 留白（原 40/20/40，间距再放大 20%）。
底行用等宽网格排，键宽按 `w`（1 = 一个字母键宽）分配，空格 = 2~3。

## 候选条：10 个候选 + 右侧删除键

- librime 的 `menu/page_size` 上限就是 **10**（配 11 也只返回 10 个），所以一屏最多 10 个候选。
- 候选键宽度按屏宽算出来：`avail = screen_w - 20(面板 padding) - 24 - 86(拼音)- 46(删除键) - 6*(n+1)`，
  每个 `min(150, avail/n)`。不这么算，10 个候选会把窗口顶到 1386 宽（超出屏幕）。
- 候选条最右边是删除键（`button.cand-del`，粉色淡底），点了走 `press_backspace`——
  删拼音，跟底行 ⌫ 等价，但手不用往下够。

## 简体化（opencc）踩坑

brise 自带的 `/usr/share/rime-data/opencc/t2s.json` 是 2016 年的旧格式，引用 `.ocd` 文件，
而 opencc 1.4 只认 `.ocd2` → librime 报 `opencc config not found`，**简体化静默失效，
候选全是繁体**（奥/熬 显示成 奧/熬）。修法：把 `/usr/share/opencc/t2s.json`（新版）拷到
`~/.local/share/niri-tablet/rime/opencc/t2s.json` 覆盖，`run-keyboard.sh` 每次启动都会同步。

## 候选条背景

`Gtk.ScrolledWindow` 默认用主题背景（浅色主题下是纯白），候选条一显示就是一条
白带子。CSS 里给 `.cand-bar scrolledwindow / viewport / undershoot` 全部
`background: transparent` 才干净。

## Esc 的两段语义

有拼音还没上屏时，Esc 先撤拼写（走 rime 的 `escape`）；没有拼写时才是给应用的
Esc 键。这样按一次不会既清候选又切走应用焦点。

## 高度

无候选 **172**（21% 屏高）、有候选 **221**（28%）。`{"cmd":"dump"}` 可以打印
窗口内的控件树（类型、可见性、宽高），查布局问题时比截图猜快。

## imbridge 多客户端

imbridge 现在一次接受最多 8 个客户端（`MAX_CLIENTS`），`notify` 广播给所有连接。
以前只认第一个连接，导致调试脚本连上去后命令被静默丢弃（键盘自己正常，脚本永远没反应）。

## waybar 键盘按钮
