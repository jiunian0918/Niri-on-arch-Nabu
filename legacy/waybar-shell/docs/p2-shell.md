# P2 外壳记录

## 装了什么

`waybar fuzzel mako swaybg gtklock grim slurp wl-clipboard swayidle pavucontrol xdg-desktop-portal-gnome`（真机已装）。

## 设计

- waybar：52px 高、外浮 8px、圆角 18px，粉紫渐变 `#ff6ec7 → #ba68f5 → #6d28d9`（带透明度，壁纸透出来）；
  每个模块是独立胶囊，按下列表都可点：应用(fuzzel) / 总览(toggle-overview) / 任务(taskview) / 时钟 / 音量 / WiFi / 电量 / 电源菜单。
  字号 17px、时钟 20px，触控目标 ≥ 48px 宽；`:active` 有按下回声，针对手指而非鼠标。
- fuzzel：字体 18px、52 列宽、圆角 18、粉紫选区，居中弹出（平板持握时拇指在上方）。
- mako：右上角、380px 宽、圆角 16、粉边框、最多 3 条。
- 电源菜单：`scripts/powermenu.sh`，fuzzel dmenu 五项（锁屏/休眠/重启/关机/注销）。
- 壁纸：`assets/wallpaper.png`（2560x1600，紫黑渐变，29KB），swaybg `-m fill`。

## 真机验证（嵌套模式，GNOME 里开窗口）

- `niri msg --json windows`：kgx tile 1568x1524 —— 相比工作区 1584x1600 少了 76px，正是 **waybar 52 + margin 8 + gaps 16**，说明 layer-shell 的 exclusive zone 生效、窗口已让位。
- 截图取色（y=10/30 处为 `rgb(84,41,107)` 紫调，y≥60 转暗）→ 顶栏确实在渲染渐变。
- **`niri msg action screenshot` 只是打开交互式截图 UI**；直接存盘要用 `niri msg action screenshot-screen`（文件落在 screenshot-path，默认 `~/Pictures/Screenshots/`）。

## 工作区分页圆点（原「任务」按钮已删）

waybar 的「总览」按钮现在兼作分页指示器：`scripts/workspace-indicator.py` 每秒读
`niri msg --json workspaces`，按工作区 `idx` 画一排圆点，当前页用实心 `●`，其余用空心 `○`。

- 输出 waybar custom 模块 JSON（`return-type: json`），文本带 pango markup，所以配置里 `"escape": false`。
- 5 页停在第 3 页 → `○ ○ ● ○ ○`；tooltip 是「总览 · 第 3/5 页」。
- 圆点数 = 现有工作区数（niri 动态建工作区，圆点会跟着长）。想固定至少 N 个可以用
  `WS_DOTS_MIN=5`。
- 点一下仍然是 `niri msg action toggle-overview`。

**坑**：圆点别用 `rgba(255,255,255,0.45)` 之类的颜色 —— pango 不认 `rgba()`，waybar 会报
`could not be parsed; should be a color specification`；`<span alpha='65%'>` 虽然不报错，
但实测几乎看不见。最后改成两个圆都是纯白，靠「实心/空心」区分当前页。

![waybar 分页圆点](img/p2-waybar-dots.png)
