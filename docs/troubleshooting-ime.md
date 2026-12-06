# 中文输入不工作？按这个顺序查

平板键盘的中文链路是四个进程串起来的，任何一环断了都表现为"只能打英文"：

```
keyboard.py（屏幕键盘 UI）
      │  unix socket: $XDG_RUNTIME_DIR/niri-tablet-imbridge.sock
      ▼
imbridge（wayland 输入法后端，占着 zwp_input_method_manager_v2）
      │  需要"焦点在文本框"的 activate 事件才会把按键交给它
      ▼
应用（Rnote / Chrome / 终端…）

keyboard.py ──socket: niri-tablet-rime.sock──▶ rimeshim（librime 引擎）
                                                     │
                                                     ▼
                                        /usr/share/rime-data（brise 提供）
                                        ~/.local/share/niri-tablet/rime（用户目录）
```

## 一条命令体检

```bash
bash scripts/doctor.sh
```

它会逐项打印 `✓ / ✗ / !`，每个 `✗` 后面直接写着该做什么。下面是脚本判定的每一项和它背后的真实故障。

## 最常见的六个原因

### 1. 没装 `brise`（缺 rime 方案数据）

`rimeshim` 启动时会去 `/usr/share/rime-data` 找 `luna_pinyin` 方案，没有就**部署失败**，`/tmp/rimeshim.log` 里能看到 `deploy` 失败或 `create_session failed`。

```bash
sudo pacman -S --needed librime brise
```

### 2. fcitx5 / ibus 抢走了输入法槽位

`zwp_input_method_manager_v2` **全局只能有一个主人**。如果机器上还留着 GNOME 时期的 fcitx5 自启，`imbridge` 会拿到一个空壳代理：进程活着，但永远收不到 `activate`，于是键盘一直只能发英文字符。

```bash
pkill -x fcitx5
systemctl --user disable --now fcitx5 2>/dev/null
systemctl --user mask 'app-org.fcitx.Fcitx5@autostart.service'
```

`scripts/run-keyboard.sh` 现在启动时会自动 `pkill -x fcitx5`，但**自启单元还留着的话，下次登录它又会回来**。

### 3. 首次部署没等够时间

第一次运行 `rimeshim` 要编译 schema（`luna_pinyin_simp`），在 nabu 上大概 **10–40 秒**。这期间 socket 还没建好，`keyboard.py` 连不上，就会退化成"只能打英文"。

现在的 `keyboard.py` 每隔 2 秒会自动重连一次 rimeshim，候选条上也会显示「中文引擎未启动」而不是静默失败 —— 但如果你装的是 11-26 那版部署包，**没有这个重连逻辑**，必须重启键盘：

```bash
bash ~/.local/share/niri-tablet/scripts/run-keyboard.sh
```

### 4. 编译产物架构不对

在 x86 电脑上编译、再 rsync 到平板上，`imbridge` 会直接 `cannot execute binary file`。`doctor.sh` 会用 `file` 检查架构；修法是**在平板上重编**：

```bash
cd ~/nabu-tablet-shell-2026.11.26
make -B -C osk/imbridge && make -B -C osk/rimeshim
```

（`-B` 很重要：源码时间戳比 rsync 过来的旧二进制新时，`make` 会跳过编译。）

### 5. 候选词全是繁体

`brise` 自带的 `opencc/t2s.json` 是 2016 年的旧格式（引用 `.ocd`），而 opencc 1.4 只认 `.ocd2`，于是简体化**静默失效**。`run-keyboard.sh` 会把 `/usr/share/opencc/t2s.json` 拷进用户目录来修，前提是系统装了 `opencc`。

```bash
sudo pacman -S --needed opencc
```

### 6. 焦点不在文本框上

`imbridge` 只有收到应用的 `activate`（文本框获得焦点）才会让键盘接管按键。在键盘上敲字但应用没反应时，先在应用里**用手指点一下输入框**。

## 还是不行？给我这三样东西

```bash
bash scripts/doctor.sh > /tmp/doctor.log 2>&1
cat /tmp/doctor.log
echo ---- rimeshim; tail -30 /tmp/rimeshim.log
echo ---- imbridge; tail -30 /tmp/imbridge.log
echo ---- keyboard; tail -30 /tmp/keyboard.log
```

`doctor.sh` 的最后一项会自己做一次真实输入（`nihao` + 空格 → `你好`），所以日志里只要有 `✓ rimeshim 正常`，就说明中文引擎这一侧是好的，问题一定在 `imbridge` 的焦点或应用兼容性上。
