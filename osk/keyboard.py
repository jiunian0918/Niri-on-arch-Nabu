#!/usr/bin/env python3
"""niri 平板键盘（P4 v0）：GTK4 + layer-shell 的 QWERTY 键盘。

- 由 imbridge 的 activate / deactivate 事件自动弹出 / 收起
- 按键通过 imbridge 的 `key` 命令发给虚拟键盘（evdev keycode），不 spawn 任何进程
- 纯 ASCII 直通，中文输入由 P5 接 librime 后走 preedit/commit

用法：
    keyboard.py            # 正常模式（需要 imbridge 已在同一 Wayland 会话中运行）
    keyboard.py --selftest # 自检：依次"按下" a/b/⌫，验证 socket 与发键链路
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time

# gtk4-layer-shell 必须在 libwayland-client 之前被加载，否则 layer surface 初始化失败。
# Python 里没法控制链接顺序，用 RTLD_GLOBAL 预加载来把它塞到前面。
import ctypes
import ctypes.util

_libls = ctypes.util.find_library("gtk4-layer-shell") or "libgtk4-layer-shell.so.0"
try:
    ctypes.CDLL(_libls, mode=ctypes.RTLD_GLOBAL)
except OSError:
    pass

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import GLib, Gtk, Gtk4LayerShell as LayerShell  # noqa: E402

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
SOCK_PATH = os.path.join(RUNTIME, "niri-tablet-imbridge.sock")
LAUNCHER_MARK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000"),
                              "niri-tablet-launcher.open")
CTL_PATH = os.path.join(RUNTIME, "niri-tablet-keyboard.ctl")
RIME_PATH = os.path.join(RUNTIME, "niri-tablet-rime.sock")

# Noctalia 的启动器 / 设置 / 控制中心 / 锁屏都是 layer-shell 客户端，会抓键盘焦点。
# 它们全是纯触摸界面，不需要我们的虚拟键盘；一弹出来就遮住半屏，所以要抑制。
NOCTALIA_LAYER_PREFIX = "noctalia-"


def foreign_panel_open():
    """有 Noctalia 浮层正在抓键盘时返回 True（此时不该弹键盘）。

    注意：Noctalia 的 panel / click-shield surface 是**常驻映射**的，关掉面板后
    它们仍然留在 layer 列表里，只是 interactivity 变回 none。所以不能只看
    namespace 字符串是否存在，必须看该 surface 当前的键盘交互模式。
    """
    try:
        out = subprocess.run(["niri", "msg", "layers"], capture_output=True,
                             timeout=0.4, text=True)
    except (OSError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False

    ns = None
    for line in out.stdout.splitlines():
        s = line.strip()
        if s.startswith("Namespace:"):
            ns = s.split(":", 1)[1].strip().strip('"')
        elif s.startswith("Keyboard interactivity:") and ns:
            mode = s.split(":", 1)[1].strip()
            if ns.startswith(NOCTALIA_LAYER_PREFIX) and mode != "none":
                return True
    return False

# 键盘面板高度（逻辑像素）：键区约 390，候选条再占 64

# evdev keycode（不是 X keysym）
K = {
    "esc": 1, "tab": 15, "enter": 28, "backspace": 14, "space": 57,
    "shift": 42, "ctrl": 29, "alt": 56,
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "-": 12, "=": 13,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
    "[": 26, "]": 27,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
    ";": 39, "'": 40, "`": 41,
    "\\": 43, "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    ",": 51, ".": 52, "/": 53,
}

# 符号层里需要 shift 的字符 → 基础字符
SHIFT_MAP = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6",
    "&": "7", "*": "8", "(": "9", ")": "0", "_": "-", "+": "=",
    "{": "[", "}": "]", ":": ";", '"': "'", "~": "`", "|": "\\",
    "<": ",", ">": ".", "?": "/",
}

STATE_DIR = os.path.expanduser("~/.config/niri-tablet")
STATE_FILE = os.path.join(STATE_DIR, "keyboard.json")


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(patch):
    st = load_state()
    st.update(patch)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(STATE_FILE, "w") as f:
            json.dump(st, f)
    except Exception:
        pass


# ── 尺寸参数（可用环境变量覆盖，方便现场调） ────────────────────────────
# 屏幕逻辑高度 800px：整套键盘高度 = 5 行 * KEY_H + 4 * GAP + 上下 padding (+ 候选条)。
SIZE = {
    "key_h": int(os.environ.get("KB_KEY_H", 36)),      # 键帽高度
    "key_font": int(os.environ.get("KB_KEY_FONT", 16)),
    "mod_font": int(os.environ.get("KB_MOD_FONT", 14)),
    "gap": int(os.environ.get("KB_GAP", 4)),           # 键间距 / 行距
    "cand_h": int(os.environ.get("KB_CAND_H", 32)),    # 候选按钮高度
    "pad_v": int(os.environ.get("KB_PAD_V", 6)),
}

CSS = b"""
window.kb {
  background: transparent;
}
.kb-panel {
  background: rgba(24, 12, 36, 0.86);
  border-top: 1px solid rgba(255, 255, 255, 0.10);
  border-radius: 22px 22px 0 0;
  padding: {pad_v}px 10px {pad_v}px 10px;
}
button.kbkey {
  background: rgba(255, 255, 255, 0.09);
  border: none;
  border-radius: 16px;
  color: #f4e9ff;
  font-family: "Noto Sans CJK SC", "Noto Sans", sans-serif;
  font-size: {key_font}px;
  min-height: {key_h}px;
  padding: 0;
  transition: background 90ms ease;
}
button.kbkey:hover { background: rgba(255, 255, 255, 0.16); }
button.kbkey:active { background: rgba(255, 110, 199, 0.55); }
button.kbkey.mod { background: rgba(255, 255, 255, 0.05); font-size: {mod_font}px; }
button.kbkey.mod:checked { background: rgba(186, 104, 245, 0.6); }
button.kbkey.wide { font-size: 13px; }
button.kbkey.on {
    background: rgba(255, 110, 199, 0.55);
    color: #ffffff;
}
.cand-bar scrolledwindow,
.cand-bar viewport,
.cand-bar undershoot {
  background: transparent;
  border: none;
  box-shadow: none;
}
.cand-bar {
  background: rgba(255, 255, 255, 0.05);
  border-radius: 14px;
  padding: 6px 8px;
}
.cand-preedit {
  color: rgba(244, 233, 255, 0.65);
  font-family: "Noto Sans CJK SC", "Noto Sans", sans-serif;
  font-size: 14px;
  margin-right: 8px;
}
button.cand {
  background: rgba(255, 255, 255, 0.10);
  border: none;
  border-radius: 12px;
  color: #f4e9ff;
  font-family: "Noto Sans CJK SC", "Noto Sans", sans-serif;
  font-size: 17px;
  min-height: {cand_h}px;
  padding: 0 12px;
}
button.cand:active { background: rgba(255, 110, 199, 0.6); }
button.cand.first { background: rgba(186, 104, 245, 0.45); }
button.cand-del {
  min-width: 46px;
  padding: 0 8px;
  background: rgba(255, 110, 199, 0.22);
}
button.kb-pill {
  background: rgba(24, 12, 36, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 20px;
  color: #f4e9ff;
  font-family: "Noto Sans CJK SC", "Noto Sans", sans-serif;
  font-size: 17px;
  min-height: 46px;
  padding: 0 18px;
}
button.kb-pill:active { background: rgba(255, 110, 199, 0.55); }
""".decode()
# CSS 里本来就有 { } ，所以用替换而不是 str.format
for _k, _v in SIZE.items():
    CSS = CSS.replace("{" + _k + "}", str(_v))
CSS = CSS.encode()


class Bridge:
    """imbridge 的 unix socket 客户端：发命令、收事件。"""

    def __init__(self, on_event):
        self.on_event = on_event
        self.sock = None
        self.lock = threading.Lock()
        self._connect()

    def _connect(self):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(SOCK_PATH)
            self.sock = s
            threading.Thread(target=self._reader, args=(s,), daemon=True).start()
            print(f"[keyboard] connected to {SOCK_PATH}", flush=True)
        except OSError as e:
            print(f"[keyboard] cannot connect to imbridge: {e}", file=sys.stderr, flush=True)
            self.sock = None

    def _reader(self, s):
        buf = b""
        while True:
            try:
                chunk = s.recv(4096)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                GLib.idle_add(self.on_event, ev)
        print("[keyboard] bridge disconnected", file=sys.stderr, flush=True)
        GLib.idle_add(self.on_event, {"event": "unavailable"})

    def send(self, obj):
        with self.lock:
            if not self.sock:
                return False
            try:
                self.sock.sendall((json.dumps(obj) + "\n").encode())
                return True
            except OSError:
                self.sock = None
                return False

    # ── 高层动作 ──
    def key(self, keycode, state):
        return self.send({"cmd": "key", "keycode": keycode, "state": state})

    MOD_SHIFT = 1 << 0
    MOD_CTRL = 1 << 2

    def mods(self, depressed):
        return self.send({"cmd": "mods", "depressed": depressed})

    def tap(self, keycode, shift=False, ctrl=False):
        """按一下（可选 shift / ctrl 包裹）。niri 不从 keycode 推修饰键，得显式发 mods。"""
        depressed = (self.MOD_SHIFT if shift else 0) | (self.MOD_CTRL if ctrl else 0)
        if shift:
            self.key(K["shift"], 1)
        if ctrl:
            self.key(K["ctrl"], 1)
        if depressed:
            self.mods(depressed)
        self.key(keycode, 1)
        self.key(keycode, 0)
        if depressed:
            self.mods(0)
        if shift:
            self.key(K["shift"], 0)
        if ctrl:
            self.key(K["ctrl"], 0)


class Rime:
    """rimeshim 的客户端：同步请求 / 响应。"""

    def __init__(self):
        self.sock = None
        self.lock = threading.Lock()
        self.last_try = 0.0
        self.connect()

    def connect(self):
        self.last_try = time.monotonic()
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(RIME_PATH)
            self.sock = s
            print(f"[keyboard] connected to rimeshim", flush=True)
        except OSError as e:
            print(f"[keyboard] no rimeshim ({e})，中文不可用", file=sys.stderr, flush=True)
            self.sock = None

    def ensure(self):
        """掉线后按 2 秒节奏重连：rimeshim 首次部署（建 schema）常晚于键盘启动。"""
        if self.sock:
            return self.sock
        if time.monotonic() - self.last_try < 2.0:
            return None
        self.connect()
        return self.sock

    def request(self, obj):
        if not self.ensure():
            return None
        with self.lock:
            try:
                self.sock.sendall((json.dumps(obj) + "\n").encode())
                buf = b""
                while b"\n" not in buf:
                    chunk = self.sock.recv(65536)
                    if not chunk:
                        self.sock = None
                        return None
                    buf += chunk
                return json.loads(buf.split(b"\n", 1)[0])
            except (OSError, ValueError):
                self.sock = None
                return None


class Keyboard(Gtk.Application):
    def __init__(self, selftest=False):
        super().__init__(application_id="dev.nabutab.keyboard")
        self.selftest = selftest
        self.shift = False
        self.ctrl = False
        self.symbols = False
        self.split = bool(load_state().get("split", False))
        self.win = None
        self.grid = None
        self.pending_show = False   # 输入框在窗口建好之前就激活了（imbridge 会补发 activate）
        self.bridge = Bridge(self.on_bridge_event)
        self.rime = Rime()
        self.chinese = True          # 默认中文；点了「中/英」切英文
        self.preedit = ""
        self.candidates = []
        self.hint_shown = False
        self.bar = None
        self.preedit_label = None
        self.cand_box = None
        self.collapsed = False
        self.pill = None

    # ── 界面 ──
    def do_activate(self):
        if self.win is not None:
            return
        win = Gtk.ApplicationWindow(application=self)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            win.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win.add_css_class("kb")
        win.set_decorated(False)
        win.set_resizable(False)

        # 显式钉住宽度：layer-shell 下锚点不保证拉伸，内容一变（候选词）宽度就会跟着涨。
        monitors = win.get_display().get_monitors()
        geo = monitors.get_item(0).get_geometry() if monitors.get_n_items() else None
        self.screen_w = geo.width if geo else 1280
        win.set_size_request(self.screen_w, -1)

        LayerShell.init_for_window(win)
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)
        # 让出空间给窗口 reflow（不遮挡输入框的关键）
        LayerShell.set_exclusive_zone(win, 0)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_namespace(win, "niri-tablet-keyboard")

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        panel.add_css_class("kb-panel")
        win.set_child(panel)

        # 收起后的小胶囊（点它重新展开）
        self.pill = Gtk.Button(label="⌨ 键盘")
        self.pill.add_css_class("kb-pill")
        self.pill.set_halign(Gtk.Align.START)
        self.pill.connect("clicked", lambda *_: self.expand())
        self.pill.set_visible(False)
        panel.append(self.pill)

        # 候选条（有拼音输入时才显示）
        self.bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.bar.add_css_class("cand-bar")
        self.preedit_label = Gtk.Label(label="")
        self.preedit_label.add_css_class("cand-preedit")
        self.preedit_label.set_ellipsize(3)  # Pango.EllipsizeMode.END
        self.preedit_label.set_max_width_chars(6)
        self.preedit_label.set_size_request(86, -1)
        self.bar.append(self.preedit_label)
        self.cand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        # 关键：候选条不能把它的自然宽度传给窗口，否则键盘会随候选词变宽
        self.cand_scroll = Gtk.ScrolledWindow()
        self.cand_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
        self.cand_scroll.set_propagate_natural_width(False)
        self.cand_scroll.set_hexpand(True)
        self.cand_scroll.set_child(self.cand_box)
        self.bar.append(self.cand_scroll)
        # 候选条最右边的删除键：删拼音（走 rime），比伸手去底行按 ⌫ 方便
        self.cand_del = Gtk.Button(label="⌫")
        self.cand_del.add_css_class("cand")
        self.cand_del.add_css_class("cand-del")
        self.cand_del.set_tooltip_text("删除拼音")
        self.cand_del.connect("clicked", lambda *_: self.press_backspace())
        self.bar.append(self.cand_del)
        self.bar.set_visible(False)
        panel.append(self.bar)

        self.body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=SIZE["gap"] * 6)
        self.body.set_vexpand(True)
        panel.append(self.body)

        self.win = win
        self._zone = 0
        # 屏幕旋转会让逻辑宽度变化（1066 ↔ 1706），键盘要跟着重建布局
        win.connect("notify::width", self.on_width_changed)
        win.connect("notify::height", lambda *_: self.sync_zone())
        win.connect("notify::width", lambda *_: self.log_size())
        self.build_rows()
        win.set_visible(False)
        self.start_ctl()
        if self.pending_show:
            self.pending_show = False
            win.set_visible(True)
            print("[keyboard] pending activate -> shown", flush=True)

        if self.selftest:
            GLib.timeout_add(400, self.run_selftest)

    def collapse(self):
        """收成一个小胶囊：不遮挡任何内容，点它再展开。"""
        if self.collapsed:
            return
        self.collapsed = True
        if self.rime.sock and self.preedit:
            self.rime.request({"cmd": "escape"})
            self.set_rime_state("", [])
        self.body.set_visible(False)
        self.bar.set_visible(False)
        self.pill.set_visible(True)
        LayerShell.set_anchor(self.win, LayerShell.Edge.RIGHT, False)
        self.win.set_size_request(-1, -1)
        GLib.timeout_add(120, lambda: (self.sync_zone(), False)[1])
        print("[keyboard] collapsed", flush=True)

    def expand(self):
        if not self.collapsed:
            return
        self.collapsed = False
        self.pill.set_visible(False)
        self.body.set_visible(True)
        LayerShell.set_anchor(self.win, LayerShell.Edge.RIGHT, True)
        self.win.set_size_request(self.screen_w, -1)
        GLib.timeout_add(120, lambda: (self.sync_zone(), False)[1])
        print("[keyboard] expanded", flush=True)

    def show_keyboard(self):
        """外部（waybar 按钮）拉出键盘：只显示，不抢焦点，插入符留在应用里。"""
        if self.collapsed:
            self.expand()
        self.win.set_visible(True)
        GLib.timeout_add(120, self.check_width)
        print("[keyboard] shown by button", flush=True)

    def hide_keyboard(self):
        self.win.set_visible(False)
        LayerShell.set_exclusive_zone(self.win, 0)
        self._zone = 0
        print("[keyboard] hidden by button", flush=True)

    def toggle_from_button(self):
        if self.win.get_visible():
            self.hide_keyboard()
        else:
            self.show_keyboard()

    def sync_zone(self):
        """让 exclusive zone 等于面板实际高度，窗口精确让位（不多不少）。"""
        h = self.win.get_height()
        if h > 0 and h != self._zone:
            self._zone = h
            LayerShell.set_exclusive_zone(self.win, h)
            self.log_size()

    def check_width(self):
        """旋转后宽度会变（1066 ↔ 1706）；显示键盘时补一次检查。"""
        w = self.win.get_width()
        if w > 1 and abs(w - self.screen_w) >= 100:
            self._relayout_for_width(w)
        return False

    def _relayout_for_width(self, w):
        print(f"[keyboard] 宽度 {self.screen_w} -> {w}，重建布局", flush=True)
        self.screen_w = w
        self.win.set_size_request(w, -1)
        self.build_rows()
        GLib.timeout_add(150, lambda: (self.sync_zone(), self.log_size(), False)[2])

    def on_width_changed(self, win, _pspec):
        w = win.get_width()
        if w <= 1 or not win.get_mapped():
            return
        if abs(w - self.screen_w) < 100:
            return
        print(f"[keyboard] 宽度 {self.screen_w} -> {w}，重建布局", flush=True)
        self.screen_w = w
        win.set_size_request(w, -1)
        self.build_rows()
        GLib.timeout_add(150, lambda: (self.sync_zone(), self.log_size(), False)[2])

    def log_size(self):
        print(f"[keyboard] size {self.win.get_width()}x{self.win.get_height()}", flush=True)

    # ── 布局 ──
    def build_rows(self):
        """abc 布局：仿实体 QWERTY 三行 + 底行；123 布局：九宫格拨号 + 符号区。"""
        while self.body.get_first_child() is not None:
            self.body.remove(self.body.get_first_child())

        rows = self.num_rows() if self.symbols else self.abc_rows()
        if os.environ.get("KB_DEBUG"):
            flat = [[t for t in r if not t.get("split")] for r in rows]
            print("[keyboard] rows " + " | ".join(
                " ".join(str(t.get("label", "?")) + (f"({t['w']})" if t.get("w") else "")
                         for t in r) for r in flat), flush=True)
            print("[keyboard] split " + " | ".join(
                " ".join(str(t.get("label", "?")) + (f"({t['w']})" if t.get("w") else "")
                         for t in r) for r in
                (self._split_tokens(r)[0] for r in rows)), flush=True)

        def cells(row):
            return sum(int(t.get("w", 1)) for t in row)

        if not self.split:
            flat = [[t for t in r if not t.get("split")] for r in rows]
            ncols = max(cells(r) for r in flat)
            self.body.set_spacing(SIZE["gap"] * 6)
            self.body.append(self.make_column(flat, ncols, False, self.bottom_items("full")))
            return

        # 分体：左右两块各按自己的列数排，中间留缝给拇指
        pairs = [self._split_tokens(r) for r in rows]
        left_rows = [p[0] for p in pairs]
        right_rows = [p[1] for p in pairs]
        n_l = max(cells(r) for r in left_rows)
        n_r = max(cells(r) for r in right_rows)
        half = int(self.screen_w * 0.38)
        self.body.set_spacing(0)
        left = self.make_column(left_rows, n_l, False, self.bottom_items("left"))
        right = self.make_column(right_rows, n_r, True, self.bottom_items("right"))
        for col in (left, right):
            col.set_hexpand(False)
            col.set_size_request(half, -1)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.body.append(left)
        self.body.append(spacer)
        self.body.append(right)

    @staticmethod
    def _split_tokens(row):
        """按 split 标记切成左右两半；没有标记的行按 token 数对半切。"""
        for i, t in enumerate(row):
            if t.get("split"):
                return row[:i], row[i + 1:]
        n = (len(row) + 1) // 2
        return row[:n], row[n:]

    def abc_rows(self):
        """传统 QWERTY 三个主键区行，左右各 7 列。

            Esc q w e r t ▢     |   ▢ y u i o p ⌫
            Ctrl(2) a s d f g   |   ▢ h j k l ↵(2)
            ⇧(2) z x c v ,      |   ▢ . b n m ⇧(2)

        Tab 在左块底行；Ctrl / 左右 ⇧ 都是 2 列，Enter 2 列，顶行 ⌫ 1 列。
        中缝两侧各留 1 列空白，两块分得更开。
        """
        up = self.shift

        def letters(s_):
            return [{"char": c, "label": c.upper() if up else c} for c in s_]

        pad = lambda n: {"w": n, "spacer": True}
        split = {"split": True}
        sh = {"label": "⇧", "fn": self.toggle_shift, "active": self.shift, "w": 2}
        return [
            [{"label": "Esc", "fn": self.press_esc}] + letters("qwert") + [pad(1), split]
            + [pad(1)] + letters("yuiop")
            + [{"label": "⌫", "fn": self.press_backspace, "w": 1}],
            [{"label": "Ctrl", "fn": self.toggle_ctrl, "active": self.ctrl, "w": 2}]
            + letters("asdfg") + [split] + [pad(1)] + letters("hjkl")
            + [{"label": "↵", "fn": self.press_enter, "w": 2}],
            [dict(sh)] + letters("zxcv") + [{"char": ",", "label": ","}, split]
            + [pad(1), {"char": ".", "label": "."}] + letters("bnm") + [dict(sh)],
        ]

    def num_rows(self):
        """九宫格拨号 + 符号：左三列是 1..9，右侧九列是符号。"""
        digits = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"]]
        syms = [
            "!@#$%^&*",
            "()-_=+[]{",
            "};:'\"<>?",
        ]
        rows = []
        for i in range(3):
            row = [{"char": c, "label": c} for c in digits[i]]
            row += [{"char": c, "label": c} for c in syms[i]]
            rows.append(row)
        return rows

    def make_column(self, rows, ncols, right_align, bottom_items):
        grid = Gtk.Grid(row_spacing=SIZE["gap"], column_spacing=SIZE["gap"],
                        column_homogeneous=True)
        for r, toks in enumerate(rows):
            # 右半块短行靠右对齐，外侧边缘才齐
            off = (ncols - sum(int(t.get("w", 1)) for t in toks)) if right_align else 0
            c = off
            for tok in toks:
                w = int(tok.get("w", 1))
                grid.attach(self.make_tok(tok), c, r, w, 1)
                c += w
        grid.attach(self.make_bottom(bottom_items), 0, len(rows), ncols, 1)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SIZE["gap"])
        col.set_hexpand(True)
        col.append(grid)
        return col

    def bottom_items(self, part):
        """底行：左块「中/英 + ?123」，右块「空格 + 收起」。"""
        ctrl = {"label": "Ctrl", "fn": self.toggle_ctrl, "active": self.ctrl}
        lang = {"label": "中" if self.chinese else "英", "fn": self.toggle_chinese}
        mode = {"label": "abc" if self.symbols else "?123", "fn": self.toggle_symbols}
        space = {"label": "空格", "fn": self.press_space}
        bsp = {"label": "⌫", "fn": self.press_backspace}
        col = {"label": "⌄", "fn": self.collapse}
        zero = {"char": "0", "label": "0"}

        if self.symbols:
            left = [dict(zero, w=1), dict(mode, w=1), dict(ctrl, w=1), dict(lang, w=2),
                    {"w": 2, "spacer": True}]
            right = [dict(space, w=3), dict(bsp, w=3), dict(col, w=1)]
        else:
            tab = {"label": "Tab", "key": K["tab"]}
            left = [dict(tab, w=2), dict(lang, w=2), dict(mode, w=3)]
            # 右下角放一个大 ⌫：顶行那个在屏幕边缘，触控命中率不稳定
            right = [dict(space, w=3), dict(bsp, w=2), dict(col, w=2)]

        if part == "left":
            return left
        if part == "right":
            return right
        return left + right

    def make_tok(self, tok):
        if tok.get("spacer"):
            box = Gtk.Box()
            box.set_hexpand(True)
            return box
        b = Gtk.Button(label=tok["label"])
        b.add_css_class("kbkey")
        if "char" not in tok:
            b.add_css_class("mod")
        if tok.get("active"):
            b.add_css_class("on")
        if "char" in tok:
            b.connect("clicked", lambda *_, c=tok["char"]: self.press_char(c))
        elif "key" in tok:
            code = tok["key"]
            b.connect("clicked", lambda *_, c=code: self.bridge.tap(c))
        elif "fn" in tok:
            fn = tok["fn"]
            b.connect("clicked", lambda *_, f=fn: f())
        if tok.get("w", 1) > 1:
            b.set_hexpand(True)
        return b

    def make_bottom(self, items):
        """用等宽网格摆底行，每个键的宽度按 w（1=一个字母键宽）分配。"""
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=SIZE["gap"])
        col = 0
        for tok in items:
            w = tok.get("w", 1)
            grid.attach(self.make_tok(tok), col, 0, w, 1)
            col += w
        return grid

    def toggle_split(self):
        self.set_split(not self.split)

    def set_split(self, on):
        if self.split == on:
            return
        self.split = on
        save_state({"split": on})
        self.build_rows()
        GLib.timeout_add(150, lambda: (self.sync_zone(), self.log_size(), False)[2])
        print(f"[keyboard] split={on}", flush=True)

    def make_key(self, ch):
        return self.make_tok({"char": ch, "label": ch})

    # ── 动作 ──
    def press_space(self):
        if self.chinese and self.preedit and self.rime.sock:
            self.apply_rime(self.rime.request({"cmd": "space"}))
        else:
            self.bridge.tap(K["space"])

    def press_esc(self):
        """有拼音在输入时先撤拼写，没有才把 Esc 交给应用。"""
        if self.chinese and self.preedit and self.rime.sock:
            self.apply_rime(self.rime.request({"cmd": "escape"}))
        else:
            self.bridge.tap(K["esc"])

    def press_backspace(self):
        if self.chinese and self.preedit and self.rime.sock:
            self.apply_rime(self.rime.request({"cmd": "backspace"}))
        else:
            self.bridge.tap(K["backspace"])

    def press_enter(self):
        if self.chinese and self.preedit and self.rime.sock:
            self.apply_rime(self.rime.request({"cmd": "enter"}))
        else:
            self.bridge.tap(K["enter"])

    def toggle_chinese(self):
        self.chinese = not self.chinese
        if self.rime.sock:
            self.rime.request({"cmd": "escape"})
        self.set_rime_state("", [])
        self.build_rows()

    def apply_rime(self, resp):
        if os.environ.get("KB_DEBUG"):
            print(f"[keyboard] rime -> {str(resp)[:120]}", flush=True)
        if not resp:
            self.set_rime_state("", [])
            return
        committed = resp.get("committed")
        if committed:
            self.bridge.send({"cmd": "commit", "text": committed})
        self.set_rime_state(resp.get("preedit", ""), resp.get("candidates", []))

    def set_rime_state(self, preedit, candidates, highlighted=0):
        self.preedit = preedit
        self.candidates = candidates
        self.preedit_label.set_text(preedit)
        while self.cand_box.get_first_child() is not None:
            self.cand_box.remove(self.cand_box.get_first_child())
        shown = candidates[:11]
        n = max(1, len(shown))
        # 候选键宽度按屏幕宽度算死，否则 10 个候选会把键盘顶宽到屏幕外
        # 面板左右各有 10px padding，要一起扣掉，否则窗口会宽出屏幕
        avail = self.screen_w - 20 - 24 - 86 - 46 - 6 * (n + 1)
        cw = max(56, min(150, avail // n))
        for i, text in enumerate(shown):
            b = Gtk.Button(label=text)
            b.add_css_class("cand")
            b.set_size_request(cw, -1)
            lbl = b.get_child()
            if isinstance(lbl, Gtk.Label):
                lbl.set_ellipsize(3)
                lbl.set_max_width_chars(4)
            if i == 0:
                b.add_css_class("first")
            b.connect("clicked", lambda *_, idx=i: self.pick_candidate(idx))
            self.cand_box.append(b)
        show = bool(preedit or candidates)
        self.bar.set_visible(show)
        # 让位高度统一由 sync_zone() 按真实高度算，避免固定值导致多留空白
        GLib.timeout_add(150, lambda: (self.sync_zone(), self.log_size(), False)[2])

    def pick_candidate(self, idx):
        if not self.rime.sock:
            return
        self.apply_rime(self.rime.request({"cmd": "select", "index": idx}))

    def rime_hint(self):
        """中文引擎不可用时在候选条上给出明确提示（并给出排查入口）。"""
        if self.hint_shown:
            return
        self.hint_shown = True
        self.preedit_label.set_text("中文引擎未启动 · 看 /tmp/rimeshim.log")
        self.bar.set_visible(True)
        print("[keyboard] 中文引擎未启动：rimeshim 没在跑或没连上", file=sys.stderr, flush=True)

    def press_char(self, ch):
        ctrl = self.ctrl
        if ctrl:
            self.ctrl = False
            GLib.timeout_add(140, lambda: (self.build_rows(), False)[1])
        # 中文模式但引擎没起来：直接给可见提示，别静默退化成英文
        if self.chinese and not (ctrl or self.symbols) and not self.rime.ensure():
            self.rime_hint()
        # 中文模式：字母/数字/标点都送给 rime（Ctrl 组合键例外，直接走虚拟键盘）
        if (not (ctrl or self.symbols)) and self.chinese and self.rime.sock \
                and (ch.isalnum() or ch in " ;',./-=[]\\`"):
            sym = ord(ch.lower())
            self.apply_rime(self.rime.request({"cmd": "key", "keysym": sym}))
            if self.shift:
                self.shift = False
                self.build_rows()
            return
        base = SHIFT_MAP.get(ch, ch.lower())
        code = K.get(base)
        if code is None:
            return
        need_shift = self.shift ^ ch.isupper() ^ (ch in SHIFT_MAP)
        self.bridge.tap(code, shift=need_shift, ctrl=ctrl)
        if self.shift:
            self.shift = False
            self.build_rows()

    def toggle_ctrl(self):
        self.ctrl = not self.ctrl
        self.build_rows()

    def toggle_shift(self):
        self.shift = not self.shift
        self.build_rows()

    def toggle_symbols(self):
        self.symbols = not self.symbols
        self.shift = False
        self.build_rows()

    def on_bridge_event(self, ev):
        kind = ev.get("event")
        if kind == "activate":
            if self.win is None:
                # 窗口还没建好：先记下来，do_activate 结束时再弹
                self.pending_show = True
                return False
            if os.path.exists(LAUNCHER_MARK):
                # 启动器自己会申请键盘（点搜索框时），它开着的时候别自己弹出来
                print("[keyboard] launcher open, skip activate", flush=True)
                return False
            if foreign_panel_open():
                print("[keyboard] noctalia panel open, skip activate", flush=True)
                self.win.set_visible(False)
                return False
            self.win.set_visible(True)
            if self.collapsed:
                self.expand()
        elif kind in ("deactivate", "unavailable"):
            self.win.set_visible(False)
            if self.preedit and self.rime.sock:
                self.rime.request({"cmd": "escape"})
            self.set_rime_state("", [])
        return False

    # ── 控制通道（自动化测试 / 外部脚本点键）──
    def start_ctl(self):
        """监听 CTL_PATH，接受 {"cmd":"tap","key":"a"} 之类的消息。"""
        try:
            os.unlink(CTL_PATH)
        except FileNotFoundError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(CTL_PATH)
        srv.listen(4)

        def loop():
            while True:
                conn, _ = srv.accept()
                buf = b""
                while b"\n" in buf or True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        try:
                            msg = json.loads(line)
                        except ValueError:
                            continue
                        GLib.idle_add(self.handle_ctl, msg)
                conn.close()

        threading.Thread(target=loop, daemon=True).start()
        print(f"[keyboard] control socket: {CTL_PATH}", flush=True)

    def handle_ctl(self, msg):
        cmd = msg.get("cmd")
        if cmd == "tap":
            self.press_char(msg.get("key", ""))
        elif cmd == "space":
            self.press_space()
        elif cmd == "backspace":
            self.press_backspace()
        elif cmd == "pick":
            self.pick_candidate(int(msg.get("index", 0)))
        elif cmd == "split":
            self.set_split(bool(msg.get("on", True)))
        elif cmd == "esc":
            self.press_esc()
        elif cmd == "collapse":
            self.collapse()
        elif cmd == "expand":
            self.expand()
        elif cmd == "dump":
            def walk(w, d=0):
                print("  " * d + f"{type(w).__name__} vis={w.get_visible()} {w.get_width()}x{w.get_height()}", flush=True)
                c = w.get_first_child()
                while c is not None and d < 2:
                    walk(c, d + 1)
                    c = c.get_next_sibling()
            walk(self.win)
            self.log_size()
        elif cmd == "size":
            self.log_size()
        elif cmd == "rotate":
            monitors = self.win.get_display().get_monitors()
            geo = monitors.get_item(0).get_geometry() if monitors.get_n_items() else None
            w = geo.width if geo else self.screen_w
            print(f"[keyboard] rotate 通知，屏宽 {w}", flush=True)
            self._relayout_for_width(w)
        elif cmd == "layout":
            self.symbols = bool(msg.get("num", True))
            self.shift = False
            self.build_rows()
        elif cmd == "ctrl":
            self.ctrl = bool(msg.get("on", True))
            self.build_rows()
        elif cmd == "mode":
            self.chinese = bool(msg.get("chinese", True))
            self.build_rows()
        elif cmd == "toggle":
            self.toggle_from_button()
        elif cmd == "show":
            self.show_keyboard()
        elif cmd == "hide":
            self.hide_keyboard()
        elif cmd == "hide":
            self.win.set_visible(False)
        elif cmd == "quit":
            self.quit()
        return False

    # ── 自检 ──
    def run_selftest(self):
        print("[keyboard] selftest: sending a, b, backspace", flush=True)
        for ch in ("a", "b"):
            self.press_char(ch)
        self.bridge.tap(K["backspace"])
        GLib.timeout_add(800, self.get_active_window().close)
        GLib.timeout_add(900, self.quit)
        return False


def main():
    selftest = "--selftest" in sys.argv
    app = Keyboard(selftest=selftest)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
