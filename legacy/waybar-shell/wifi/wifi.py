#!/usr/bin/env python3
"""Wi-Fi 面板：扫描 / 连接 / 断开 / 忘记 / 开关无线。

为什么自己做：niri 是纯窗口管理器，没有设置中心；平板上又没法敲 nmcli。
这里用 GTK4 + layer-shell 做一块和启动器同风格的浮层，底层直接调 nmcli。

- 面板占屏幕约 56%×60%，居中偏上，点卡片外面关闭
- 列表：信号强度 + SSID + 锁图标 + 「已连接」标记，按信号排序
- 点未保存的加密网络 → 出密码页（才弹虚拟键盘）
- 点已连接的条目 → 详情页（断开 / 忘记此网络）
- 顶部开关切换 Wi-Fi radio

用法：
  wifi.py                打开面板
  wifi.py --hidden       常驻（systemd 用户单元用）
  wifi.py --list         打印扫描结果（调试，不需要 layer-shell）
"""

import ctypes
import ctypes.util
import json
import os
import socket
import subprocess
import sys
import threading
import time

# gtk4-layer-shell 必须在 libwayland-client 之前加载（同 keyboard.py / launcher.py）
_libls = ctypes.util.find_library("gtk4-layer-shell") or "libgtk4-layer-shell.so.0"
try:
    ctypes.CDLL(_libls, mode=ctypes.RTLD_GLOBAL)
except OSError:
    pass

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

try:  # 开发机可能没装 gtk4-layer-shell，--list 不需要它
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402
except (ValueError, ImportError):
    LayerShell = None

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000")
# 和启动器共用同一个"别自动弹键盘"标记：keyboard.py 见到它就跳过 activate
MARK = os.path.join(RUNTIME, "niri-tablet-launcher.open")
CTL_KBD = os.path.join(RUNTIME, "niri-tablet-keyboard.ctl")
SOCK = os.path.join(RUNTIME, "niri-tablet-wifi.ctl")

SIZE_W = float(os.environ.get("WIFI_SIZE_W", "0.56"))
SIZE_H = float(os.environ.get("WIFI_SIZE_H", "0.60"))
ROW_H = int(os.environ.get("WIFI_ROW_H", "56"))

NM = "/usr/bin/nmcli"


def log(msg):
    print(f"[wifi] {msg}", flush=True)


# ── nmcli 封装 ──────────────────────────────────────────────
def run_nm(args, timeout=35):
    """跑 nmcli，返回 (rc, stdout, stderr)。"""
    try:
        p = subprocess.run([NM] + args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as e:
        return 127, "", str(e)


def split_terse(line):
    """nmcli -t 的输出按未转义的冒号切分。"""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def radio_enabled():
    rc, out, _ = run_nm(["-t", "radio", "wifi"], timeout=8)
    return rc == 0 and out.strip() == "enabled"


def active_ssid():
    rc, out, _ = run_nm(["-t", "--escape", "yes", "-f", "NAME,TYPE,DEVICE",
                         "connection", "show", "--active"], timeout=8)
    if rc != 0:
        return None
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) >= 2 and parts[1] == "802-11-wireless":
            return parts[0]
    return None


def saved_ssids():
    rc, out, _ = run_nm(["-t", "--escape", "yes", "-f", "NAME,TYPE",
                         "connection", "show"], timeout=8)
    names = set()
    if rc != 0:
        return names
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) >= 2 and parts[1] == "802-11-wireless":
            names.add(parts[0])
    return names


def scan(force=False):
    """返回 AP 列表（按信号降序，去重）。"""
    if force:
        run_nm(["device", "wifi", "rescan"], timeout=15)
    rc, out, err = run_nm(["-t", "--escape", "yes", "-f",
                           "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list"],
                          timeout=20)
    if rc != 0:
        log(f"scan failed: {err}")
        return []
    seen = {}
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) < 4:
            continue
        in_use, ssid, signal, security = parts[0], parts[1], parts[2], parts[3]
        if not ssid:            # 隐藏网络没有名字，跳过
            continue
        try:
            sig = int(signal)
        except ValueError:
            sig = 0
        cur = seen.get(ssid)
        if cur is None or sig > cur["signal"]:
            seen[ssid] = {
                "ssid": ssid,
                "signal": sig,
                "security": security.strip(),
                "active": in_use.strip() == "*",
            }
        elif in_use.strip() == "*":
            seen[ssid]["active"] = True
    return sorted(seen.values(), key=lambda a: -a["signal"])


def signal_icon(sig):
    if sig >= 75:
        return "\uf1eb"
    if sig >= 50:
        return "\uf1eb"
    if sig >= 25:
        return "\uf1eb"
    return "\uf1eb"


# ── 面板 ────────────────────────────────────────────────────
def build_css(font, radius):
    return f"""
.sheet {{ background: transparent; }}
.card {{
    padding: 18px 20px;
    background: linear-gradient(160deg, rgba(22, 22, 26, 0.96), rgba(44, 40, 52, 0.96));
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: {radius}px;
    box-shadow: 0 14px 44px rgba(0, 0, 0, 0.55);
}}
.title {{ font-size: {font + 4}px; font-weight: 600; color: #ffffff; }}
.sub {{ font-size: {max(11, font - 2)}px; color: rgba(255, 255, 255, 0.62); }}
button.row {{
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: {max(10, radius // 2)}px;
    padding: 6px 14px;
}}
button.row:hover {{ background: rgba(255, 255, 255, 0.16); }}
button.row:active {{ background: rgba(255, 255, 255, 0.26); }}
.row-ssid {{ font-size: {font}px; color: #ffffff; }}
.row-meta {{ font-size: {max(10, font - 4)}px; color: rgba(255, 255, 255, 0.55); }}
button.pill {{
    background: rgba(255, 255, 255, 0.10);
    border-radius: {max(8, radius // 3)}px;
    padding: 4px 14px;
    font-size: {font}px;
    color: #ffffff;
    min-height: 34px;
}}
button.pill:hover {{ background: rgba(255, 255, 255, 0.22); }}
button.pill.accent {{ background: rgba(255, 255, 255, 0.90); color: #101012; }}
button.pill.accent:hover {{ background: #ffffff; }}
entry.pw {{
    background: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: {max(10, radius // 2)}px;
    padding: 8px 12px;
    font-size: {font}px;
    color: #ffffff;
}}
entry.pw:focus-within {{ border-color: rgba(255, 110, 199, 0.75); }}
switch {{ min-width: 46px; min-height: 26px; }}
.empty {{ font-size: {font}px; color: rgba(255, 255, 255, 0.5); }}
scrollbar {{ background: transparent; }}
"""


class WifiApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.nabutest.wifi",
                         flags=0)
        self.start_hidden = "--hidden" in sys.argv
        self.win = None
        self.stack = None          # Gtk.Stack：list / password / detail
        self.listbox = None
        self.status = None
        self.switch = None
        self.busy = False
        self.card_rect = None
        self.shown_at = 0.0

    # ── 生命周期 ──
    def do_activate(self):
        if self.win is None:
            if LayerShell is None:
                log("gtk4-layer-shell 不可用，无法创建面板")
                self.quit()
                return
            self.build_window()
            start_ctl(self)
        if self.start_hidden:
            self.hide_sheet()

    def do_shutdown(self):
        self.clear_mark()

    def clear_mark(self):
        try:
            os.unlink(MARK)
        except FileNotFoundError:
            pass

    def set_mark(self):
        try:
            with open(MARK, "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass

    # ── 构建 ──
    def build_window(self):
        win = Gtk.ApplicationWindow(application=self)
        win.add_css_class("sheet")
        win.set_title("Wi-Fi")

        monitor = Gdk.Display.get_default().get_monitors().get_item(0)
        geom = monitor.get_geometry()
        width = int(geom.width * SIZE_W)
        height = int(geom.height * SIZE_H)
        y_off = max(72, int(geom.height * 0.10))
        font = max(13, min(20, height // 26))
        radius = max(14, min(28, height // 14))

        provider = Gtk.CssProvider()
        provider.load_from_string(build_css(font, radius))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-tablet-wifi")
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM,
                     LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(win, edge, True)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
        LayerShell.set_exclusive_zone(win, 0)
        win.set_size_request(geom.width, geom.height)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("card")
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.START)
        card.set_size_request(width, height)
        card.set_margin_top(y_off)

        backdrop = Gtk.Box()
        backdrop.append(card)
        backdrop.set_hexpand(True)
        backdrop.set_vexpand(True)
        win.set_child(backdrop)

        tap = Gtk.GestureClick()
        tap.connect("pressed", self.on_backdrop_press, card)
        backdrop.add_controller(tap)

        # 顶栏：标题 + 开关 + 刷新 + 关闭
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="Wi-Fi")
        title.add_css_class("title")
        title.set_xalign(0)
        title.set_hexpand(True)
        head.append(title)

        self.switch = Gtk.Switch()
        self.switch.set_valign(Gtk.Align.CENTER)
        self.switch.connect("notify::active", self.on_switch)
        head.append(self.switch)

        refresh = Gtk.Button(label="\uf021")   # Nerd Font 刷新
        refresh.add_css_class("pill")
        refresh.connect("clicked", lambda *_: self.refresh())
        head.append(refresh)

        close = Gtk.Button(label="✕")
        close.add_css_class("pill")
        close.connect("clicked", lambda *_: self.hide_sheet())
        head.append(close)
        card.append(head)

        self.status = Gtk.Label(label="")
        self.status.add_css_class("sub")
        self.status.set_xalign(0)
        card.append(self.status)

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        card.append(self.stack)

        # 页 1：网络列表
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self.listbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroll.set_child(self.listbox)
        self.stack.add_named(scroll, "list")
        self.stack.set_visible_child_name("list")

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        win.add_controller(keys)

        self.card_rect = ((geom.width - width) // 2, y_off, width, height)
        self.win = win
        log(f"sheet={width}x{height} at y={y_off}")
        self.refresh()
        win.present()

    # ── 显示 / 隐藏 ──
    def show_sheet(self):
        if self.win is None:
            self.build_window()
        self.set_mark()
        self.shown_at = time.monotonic()
        self.stack.set_visible_child_name("list")
        self.win.set_visible(True)
        self.refresh()
        log("show")

    def hide_sheet(self):
        self.clear_mark()
        if self.win is not None:
            self.win.set_visible(False)
        log("hide")

    def toggle_sheet(self):
        if self.win is not None and self.win.get_visible():
            self.hide_sheet()
        else:
            self.show_sheet()

    def on_backdrop_press(self, _g, _n, x, y, _card):
        if self.card_rect is None or time.monotonic() - self.shown_at < 0.35:
            return
        cx, cy, cw, ch = self.card_rect
        slack = 8
        inside = (cx - slack <= x <= cx + cw + slack
                  and cy - slack <= y <= cy + ch + slack)
        if not inside:
            self.hide_sheet()

    def on_key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            if self.stack.get_visible_child_name() != "list":
                self.stack.set_visible_child_name("list")
            else:
                self.hide_sheet()
            return True
        return False

    # ── 数据 ──
    def refresh(self):
        if self.busy:
            return
        self.busy = True
        self.status.set_text("正在扫描…")

        def worker():
            on = radio_enabled()
            aps = scan(force=True) if on else []
            act = active_ssid()
            saved = saved_ssids()
            GLib.idle_add(self.apply, on, aps, act, saved)

        threading.Thread(target=worker, daemon=True).start()

    def apply(self, on, aps, act, saved):
        self.busy = False
        if self.switch is not None:
            self.switch.handler_block_by_func(self.on_switch)
            self.switch.set_active(on)
            self.switch.handler_unblock_by_func(self.on_switch)
        if not on:
            self.status.set_text("Wi-Fi 已关闭")
        elif act:
            self.status.set_text(f"已连接：{act}")
        else:
            self.status.set_text("未连接" if aps else "没有扫描到网络")

        while (child := self.listbox.get_first_child()) is not None:
            self.listbox.remove(child)

        if not aps:
            lbl = Gtk.Label(label="没有可用网络" if on else "先打开 Wi-Fi")
            lbl.add_css_class("empty")
            lbl.set_margin_top(24)
            self.listbox.append(lbl)
            return False

        for ap in aps:
            self.listbox.append(self.make_row(ap, ap["ssid"] in saved))
        return False

    def make_row(self, ap, is_saved):
        btn = Gtk.Button()
        btn.add_css_class("row")
        btn.set_size_request(-1, ROW_H)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        icon = Gtk.Label(label="\uf1eb")
        icon.set_width_chars(2)
        box.append(icon)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        mid.set_hexpand(True)
        ssid = Gtk.Label(label=ap["ssid"])
        ssid.add_css_class("row-ssid")
        ssid.set_xalign(0)
        ssid.set_ellipsize(3)
        mid.append(ssid)

        bits = [f"信号 {ap['signal']}%"]
        if ap["active"]:
            bits.insert(0, "已连接")
        elif is_saved:
            bits.append("已保存")
        meta = Gtk.Label(label=" · ".join(bits))
        meta.add_css_class("row-meta")
        meta.set_xalign(0)
        mid.append(meta)
        box.append(mid)

        if ap["security"]:
            lock = Gtk.Label(label="\uf023")
            box.append(lock)

        btn.set_child(box)
        btn.connect("clicked", lambda *_: self.on_row(ap, is_saved))
        return btn

    # ── 交互 ──
    def on_switch(self, sw, _pspec):
        want = sw.get_active()
        log(f"radio -> {'on' if want else 'off'}")
        run_nm(["radio", "wifi", "on" if want else "off"], timeout=10)
        GLib.timeout_add(400, lambda: (self.refresh(), False)[1])

    def on_row(self, ap, is_saved):
        if ap["active"]:
            self.show_detail(ap)
        elif is_saved or not ap["security"]:
            self.connect(ap["ssid"], None)
        else:
            self.show_password(ap)

    def show_password(self, ap):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        title = Gtk.Label(label=f"连接到 “{ap['ssid']}”")
        title.add_css_class("row-ssid")
        title.set_xalign(0)
        page.append(title)

        entry = Gtk.Entry()
        entry.add_css_class("pw")
        entry.set_visibility(False)
        entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        entry.set_placeholder_text("Wi-Fi 密码")
        entry.set_size_request(-1, 46)
        entry.connect("notify::has-focus", self.on_entry_focus)
        page.append(entry)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        peek = Gtk.ToggleButton(label="显示")
        peek.add_css_class("pill")
        peek.connect("toggled", lambda b: entry.set_visibility(b.get_active()))
        row.append(peek)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)

        cancel = Gtk.Button(label="取消")
        cancel.add_css_class("pill")
        cancel.connect("clicked", lambda *_: self.stack.set_visible_child_name("list"))
        row.append(cancel)

        ok = Gtk.Button(label="连接")
        ok.add_css_class("pill")
        ok.add_css_class("accent")
        ok.connect("clicked", lambda *_: self.connect(ap["ssid"], entry.get_text()))
        row.append(ok)
        page.append(row)
        entry.connect("activate", lambda *_: self.connect(ap["ssid"], entry.get_text()))

        self.replace_page(page, "password")
        entry.grab_focus()

    def show_detail(self, ap):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        title = Gtk.Label(label=ap["ssid"])
        title.add_css_class("row-ssid")
        title.set_xalign(0)
        page.append(title)
        sub = Gtk.Label(label=f"已连接 · 信号 {ap['signal']}%"
                              + (f" · {ap['security']}" if ap["security"] else ""))
        sub.add_css_class("row-meta")
        sub.set_xalign(0)
        page.append(sub)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        disco = Gtk.Button(label="断开")
        disco.add_css_class("pill")
        disco.connect("clicked", lambda *_: self.disconnect(ap["ssid"]))
        row.append(disco)

        forget = Gtk.Button(label="忘记此网络")
        forget.add_css_class("pill")
        forget.connect("clicked", lambda *_: self.forget(ap["ssid"]))
        row.append(forget)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)

        back = Gtk.Button(label="返回")
        back.add_css_class("pill")
        back.connect("clicked", lambda *_: self.stack.set_visible_child_name("list"))
        row.append(back)
        page.append(row)

        self.replace_page(page, "detail")

    def replace_page(self, widget, name):
        old = self.stack.get_child_by_name(name)
        if old is not None:
            self.stack.remove(old)
        self.stack.add_named(widget, name)
        self.stack.set_visible_child_name(name)

    def on_entry_focus(self, entry, _pspec):
        """只有密码框拿到焦点时才叫出虚拟键盘。"""
        if not entry.has_focus():
            return
        self.clear_mark()
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(1.0)
            s.connect(CTL_KBD)
            s.sendall(b'{"cmd":"expand"}\n')
            s.close()
        except OSError:
            pass

    # ── 动作 ──
    def connect(self, ssid, password):
        self.status.set_text(f"正在连接 {ssid}…")
        args = ["--wait", "40", "device", "wifi", "connect", ssid]
        if password:
            args += ["password", password]

        def worker():
            rc, out, err = run_nm(args)
            GLib.idle_add(self.after_connect, ssid, rc, out, err)

        threading.Thread(target=worker, daemon=True).start()

    def after_connect(self, ssid, rc, out, err):
        if rc == 0:
            log(f"connected {ssid}")
            self.status.set_text(f"已连接：{ssid}")
            self.stack.set_visible_child_name("list")
            self.clear_mark()
            GLib.timeout_add(1200, lambda: (self.refresh(), False)[1])
        else:
            log(f"connect {ssid} failed rc={rc}: {out} {err}")
            self.status.set_text(f"连接失败：{err or out or '未知错误'}")
            self.stack.set_visible_child_name("list")
        return False

    def disconnect(self, ssid):
        self.status.set_text(f"正在断开 {ssid}…")

        def worker():
            run_nm(["--wait", "15", "connection", "down", "id", ssid])
            GLib.idle_add(lambda: (self.stack.set_visible_child_name("list"),
                                   GLib.timeout_add(800, lambda: (self.refresh(), False)[1]),
                                   False)[2])

        threading.Thread(target=worker, daemon=True).start()

    def forget(self, ssid):
        self.status.set_text(f"已忘记 {ssid}")

        def worker():
            run_nm(["connection", "delete", "id", ssid], timeout=20)
            GLib.idle_add(lambda: (self.stack.set_visible_child_name("list"),
                                   GLib.timeout_add(800, lambda: (self.refresh(), False)[1]),
                                   False)[2])

        threading.Thread(target=worker, daemon=True).start()


def start_ctl(app):
    """控制 socket：waybar 按钮发 toggle/show/hide/refresh/quit。"""
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(SOCK)
    srv.listen(8)
    srv.setblocking(False)

    def on_conn(_fd, _cond):
        try:
            conn, _ = srv.accept()
        except BlockingIOError:
            return True
        conn.settimeout(0.3)
        try:
            data = conn.recv(4096).decode("utf-8", "replace")
        except OSError:
            data = ""
        finally:
            conn.close()
        for line in data.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                cmd = (json.loads(line) or {}).get("cmd")
            except ValueError:
                continue
            log(f"ctl {cmd}")
            if cmd == "toggle":
                app.toggle_sheet()
            elif cmd == "show":
                app.show_sheet()
            elif cmd == "hide":
                app.hide_sheet()
            elif cmd == "refresh":
                app.refresh()
            elif cmd == "quit":
                app.quit()
        return True

    GLib.io_add_watch(srv.fileno(), GLib.IO_IN, on_conn)
    return srv


def main():
    if "--list" in sys.argv:
        on = radio_enabled()
        print(f"radio={'on' if on else 'off'} active={active_ssid()}")
        for ap in scan(force=True):
            print(f"{ap['signal']:>3}% {'*' if ap['active'] else ' '} {ap['ssid']}"
                  f"  [{ap['security'] or 'open'}]")
        return 0
    app = WifiApp()
    app.run([sys.argv[0]] + [a for a in sys.argv[1:] if a != "--hidden"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
