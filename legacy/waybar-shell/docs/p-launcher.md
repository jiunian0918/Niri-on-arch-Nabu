# 启动器：双栏大图标 + 分页

fuzzel 是单列滚动列表（1.15 没有多列/网格），在平板上字小、行矮、要滑动。
所以换成一个自己的启动器 `launcher/launcher.py`（GTK4 + layer-shell）。

![启动器](img/launcher-card.png)

## 布局

- 面板尺寸 = 屏幕的 1/4 面积：`1280*0.5 x 800*0.5 = 640 x 400`，**居中偏上**（水平居中，顶部留 80 让开 waybar）。
  用 `LAUNCHER_SIZE_W` / `LAUNCHER_SIZE_H` 两个环境变量调（0.5 = 四分之一面积）。
- surface 本身是**全屏透明**的（这样才能点空白处关闭），面板是里面 640x400 的圆角卡片。
  点卡片外面任意位置 → 关闭；✕ 关闭；Esc 关闭；waybar「搜索」再点一次也关闭。
- 底部留给键盘（键盘锚在输出底部，高 209–258），卡片底边 480，键盘顶边 542，**不重叠**。
- 3 列 × 3 行 = **每页 9 个**，每个格子 `207 x 86`（逻辑像素），图标 31px、文字 14px。
  列/行数可用 `LAUNCHER_COLS` / `LAUNCHER_ROWS` 覆盖（写在 `~/.config/niri-tablet/launcher.env`）。
- 分页而不是滚动：底部 `‹  1/4  ● ○ ○ ○  ›`，圆点跟着页数长。
- 顶部搜索框 24px 字号，输入走 imbridge → librime，所以点搜索框会自动弹出中文键盘。
- 右上 ✕ 关闭；Esc 也能关（虚拟键盘上有 Esc 键）。

## 格子高度是算出来的

`compute_tile_height()`：`(卡片高 - 边距 24 - 间距 24 - 输入框 46 - 页脚 30 - 行间距 20) / 3`。
写死高度会把页脚挤出窗口（第一版就是这样：圆点算出来有 104px 宽，但根本看不见）。

## 打开时不弹键盘

启动器一打开就把焦点放在网格上（`self.grid.grab_focus()`），**搜索框不自动聚焦**。
但光是“不聚焦”不够：niri 把独占键盘交给启动器后，GTK 仍然会启用输入法上下文，
imbridge 收到 activate，键盘就自己弹出来了。

所以加了握手：启动器打开时写标记文件 `$XDG_RUNTIME_DIR/niri-tablet-launcher.open`，
`keyboard.py` 收到 activate 时看到标记就跳过（日志 `[keyboard] launcher open, skip activate`）。
用户点搜索框时，启动器删掉标记并通过控制通道发 `{"cmd":"expand"}`，键盘才出来。

## 打开 / 关闭

waybar 的「搜索」按钮 → `scripts/launcher.sh`：

- 已经在跑就 `pkill -f 'launcher\.py'` 收起来（平板没有 Esc 时的兜底）
- 否则 `exec python3 .../launcher/launcher.py`

## 坑

- `gi.require_version("Gtk4LayerShell")` 在没装 typelib 的机器上会抛 `ValueError`，
  `--list` 这类纯数据模式用不上它，所以 import 改成 try/except 可选。
- `grim -o DSI-1` 和 `grim -g` 互斥；`-g` 用的是**逻辑**坐标（输出 1280x800），不是截图里的物理像素。
- `pkill -f 'launcher.py'` 会匹配到 SSH 那条命令行本身（远程命令里含这个路径），
  表现是 ssh 退出码 255 且没有任何输出。杀进程要限定 `pgrep -x python3` 再看 `/proc/$pid/cmdline`。

## 视觉留白

卡片内边距默认 `20px`（上下）/ `22px`（左右），格子之间 `10px`，全部可用环境变量覆盖：

| 变量 | 默认 | 作用 |
|---|---|---|
| `LAUNCHER_PAD_V` | 20 | 卡片上下内边距 |
| `LAUNCHER_PAD_H` | 22 | 卡片左右内边距 |
| `LAUNCHER_GAP` | 10 | 格子之间/行之间的缝 |
| `LAUNCHER_COLS` / `LAUNCHER_ROWS` | 3 / 3 | 网格密度 |

写在 `~/.config/niri-tablet/launcher.env`（`scripts/launcher.sh` 会 source）。格子圆角比卡片小 10px，边框 `rgba(255,255,255,0.20)`，卡片再带 `box-shadow` 投影，避免和面板边框糊在一起。

## 关闭的几种方式

点卡片外面（命中区域留了 8px 余量，点边缘不会误关）、右上 ✕、Esc、waybar「搜索」再点一次。

## 调试

`launcher.py --list` 打印解析到的应用；`LAUNCHER_DEBUG=1 launcher.py` 会在 0.9s 后打印
窗口/输入框/网格/页脚的实际尺寸和每行两个格子的宽高。
