# P5 中文输入（librime）

## 架构

```
keyboard.py ──(拼音按键)──> rimeshim ──(librime)──> preedit / 候选
     │                                                 │
     └──(选中/空格/回车)──> imbridge commit「你好」──> 应用
```

- `rimeshim`（C，`osk/rimeshim/rimeshim.c`）：librime 的薄封装，单会话、单 schema `luna_pinyin_simp`，用 JSON 行协议把「按键 → 候选」暴露成 socket 服务。选 C 而不是 Python 直连：librime 的 C API 是函数指针表 + 自描述结构体，ctypes 复刻容易踩 ABI 坑。
- `keyboard.py`：`Rime` 客户端同步请求；候选条是键盘面板最上面一行，出现时把 exclusive zone 从 300 提到 364，窗口自动再让 64px。

## 协议（`$XDG_RUNTIME_DIR/niri-tablet-rime.sock`）

请求 → 响应一行 JSON：

| 请求 | 说明 |
|---|---|
| `{"cmd":"key","keysym":110}` | 按一个键（X11 keysym，`n`=110） |
| `{"cmd":"text","text":"nihao"}` | 便捷：整串 ASCII |
| `{"cmd":"space"}` / `"backspace"` / `"enter"` / `"escape"` / `"reset"` | 特殊键 |
| `{"cmd":"select","index":1}` | 选候选 |
| `{"cmd":"option","name":"ascii_mode","value":1}` | 开关 rime 选项 |
| `{"cmd":"ping"}` / `"quit"` | 存活 / 退出 |

响应：

```json
{"preedit":"ni hao","cursor":6,"candidates":["你好","妳好","逆號"],
 "highlighted":0,"committed":"你好","schema":"luna_pinyin_simp"}
```

有 `committed` 时键盘立即调 imbridge 的 `{"cmd":"commit","text":...}`。

## 键盘侧行为

- 默认**中文模式**，底行左侧「中/英」切换（切到英文时先 `escape` 清掉未上屏的拼音）。
- 中文模式下字母/数字/标点都交给 rime；`空格` = 提交首选，`⌫` = 删拼音，`↵` = 上屏原始输入。
- 候选条显示前 8 个候选，首选高亮（粉紫），点一下即上屏。
- `deactivate`（焦点离开输入框）时自动清空拼音并隐藏候选条。

## 数据与词库

- 引擎：`extra/librime 1:1.17.0-6`，数据：`extra/brise 0.35.20160920-1` → `/usr/share/rime-data`
- 用户数据：`~/.local/share/niri-tablet/rime`（首次启动编译词典约 10–20 s，之后秒起）
- schema：`luna_pinyin_simp`（简体）

## 收起 / 展开

底行最右「⌄」把键盘收成左下角一个小胶囊（`⌨ 键盘`，118×73），再点胶囊展开；exclusive zone 跟着缩到 73，内容不再被遮挡。

如果焦点真的离开输入框（niri 发 `deactivate`），键盘会整块隐藏；再次点输入框时 `activate` 会自动展开。

控制 socket 也可用：`{"cmd":"collapse"}` / `{"cmd":"expand"}`。

## 验证

```bash
bash ~/.local/share/niri-tablet/scripts/test-chinese.sh
```

输出应为：

```
PASS: rimeshim ready
拼音输入中：窗口高度 360（候选条出现时应 < 424）
CHANGED:你好
PASS: 拼音 nihao + 空格 → 你好
```

日常启动（不带测试客户端）：

```bash
bash ~/.local/share/niri-tablet/scripts/run-keyboard.sh
```

## 布局修复（2026-11-25，用户反馈后）

两个问题都出在 layer-surface 的尺寸上：

1. **键盘只有约 370px 宽（屏幕的 30%）**：`set_anchor(LEFT/RIGHT)` 在 gtk4-layer-shell 1.3 下不会把 surface 拉伸到屏幕宽度，surface 一直取内容的自然宽度。修复：显式 `win.set_size_request(monitor_width, -1)`。
2. **打中文时候选词越多键盘越宽**：候选条的自然宽度传给了窗口。修复：候选条放进 `Gtk.ScrolledWindow`，`set_propagate_natural_width(False)`；候选按钮固定 120px、文字省略号；窗口宽度钉死后不再变化（日志 `[keyboard] size 1280x417 → 1280x487`，只有高度变）。

顺带按反馈把键帽高度从 54 提到 72、字号 20→23，键帽比例从 2:1 收到约 1.35:1，不再「扁长」。

**exclusive zone 改成跟随面板实际高度**（`notify::height` → `set_exclusive_zone(实际高度)`），窗口让位精确不留缝。

## 尺寸（可现场调）

键盘高度 = 5 行 × `KB_KEY_H` + 行距 + 内边距（+ 候选条 `KB_CAND_H`）。逻辑屏 800px 下：

| 配置 | 键帽 | 高度 | 占屏 |
|---|---|---|---|
| 初始版 | 72 | 487（带候选） | 61% |
| 满宽修复后 | 72 | 417 / 487 | 52–61% |
| **当前** | **36** | **258 带候选 / 209 无候选** | **32% / 26%** |

调法：把覆盖写进 `~/.config/niri-tablet/keyboard.env`（`run-keyboard.sh` 会 source 它），例如

```sh
KB_KEY_H=32 KB_KEY_FONT=15 KB_GAP=3 KB_CAND_H=28
```

再重启 `keyboard.py` 即可。

顺带修掉一个残留：旧的 `KB_HEIGHT=390 / CAND_HEIGHT=64` 常量还写死了 exclusive zone，导致键盘只有 258 高却让出 390 的空白；现在让位高度统一由 `sync_zone()` 按真实高度计算。

## 踩过的坑

1. **rsync --delete 会删掉设备上编译的二进制**：`rimeshim` 和 `imbridge` 都要在设备上 `make`，因此 `deploy.sh` 必须 `--exclude` 这两个产物，否则下次部署后运行报 `No such file or directory`。
2. **librime 1.17 的 API 差异**：`initialize(RimeTraits*)` 需要传参；`RIME_FREE_COMMIT` / `RIME_FREE_CONTEXT` 宏已不存在，改用 `rime->free_commit()` / `rime->free_context()`；`get_current_schema(session, buf, size)` 是 bool + 输出缓冲，不是返回字符串。
3. **启动顺序**：`keyboard.py` 在构造时连 rime，rimeshim 没起来就只能英文；测试脚本要先等 socket 可连再拉键盘。
4. **fcitx5 抢占**：同 P4，跑键盘前必须 `pkill -x fcitx5`。

## 后续（P5 剩余）

- 长按出符号、空格左右滑移光标、双指移光标
- 中英混输的联想与用户词记忆（librime 自带，需在 UI 上暴露「学习」开关）
- 候选条横向滚动（候选多于 8 个时）
- 音效反馈、深浅主题
