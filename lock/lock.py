#!/usr/bin/env python3
"""锁屏层：全屏半透明遮罩 + 大时钟 + 上滑解锁。

为什么不用 gtklock / swaylock：它们走 `ext-session-lock-v1`，锁屏期间
layer-shell 客户端（也就是我们的虚拟键盘）拿不到输入，平板上会自锁死。
所以自己做一层：普通 layer-shell 的 TOP 层，独占键盘，盖住整个屏幕，
上滑（或按 Esc / 点锁图标）解锁。

常驻进程，控制 socket：$XDG_RUNTIME_DIR/niri-tablet-lock.ctl
  {"cmd":"show"} {"cmd":"hide"} {"cmd":"toggle"} {"cmd":"unlock"} {"cmd":"quit"}

用法：
  lock.py           正常（显示）
  lock.py --hidden  只加载不显示（systemd 单元用）
"""

import ctypes
import ctypes.util
import json
import os
import socket
import sys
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

gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000")
SOCK = os.path.join(RUNTIME, "niri-tablet-lock.ctl")
SWIPE_MIN = 130         # 上滑多少像素才算解锁（逻辑像素，太小会误触解锁）

CSS = """
.lock {
    background: rgba(8, 8, 10, 0.45);
}
.lock-box {
    padding: 40px;
}
.lock-clock {
    font-size: 104px;
    font-weight: 200;
    letter-spacing: 2px;
    color: #f7f7fa;
    text-shadow: 0 4px 24px rgba(0, 0, 0, 0.55);
}
.lock-date {
    font-size: 21px;
    font-weight: 500;
    color: rgba(247, 247, 250, 0.72);
}
.lock-icon {
    font-size: 40px;
    color: rgba(247, 247, 250, 0.92);
    margin-bottom: 6px;
}
.lock-hint {
    font-size: 17px;
    color: rgba(247, 247, 250, 0.62);
}
"""


def build_css():
    provider = Gtk.CssProvider()
    provider.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


class Lock(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.nabutest.lock")
        self.win = None
        self.start_hidden = False
        self._tick_id = 0

    # ── 构建 ──
    def do_activate(self):
        if self.win is not None:
            self.show_lock()
            return
        self.build_window()
        if self.start_hidden:
            self.hide_lock()

    def build_window(self):
        build_css()
        win = Gtk.ApplicationWindow(application=self)
        win.add_css_class("lock")

        monitor = Gdk.Display.get_default().get_monitors().get_item(0)
        geom = monitor.get_geometry()

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-tablet-lock")
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM,
                     LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(win, edge, True)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
        LayerShell.set_exclusive_zone(win, 0)
        win.set_size_request(geom.width, geom.height)
        win.set_default_size(geom.width, geom.height)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.add_css_class("lock-box")
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        box.set_hexpand(True)
        box.set_vexpand(True)

        icon = Gtk.Label(label="\uf023")          # Nerd Font 锁
        icon.add_css_class("lock-icon")
        box.append(icon)

        self.clock = Gtk.Label(label="")
        self.clock.add_css_class("lock-clock")
        box.append(self.clock)

        self.date = Gtk.Label(label="")
        self.date.add_css_class("lock-date")
        box.append(self.date)

        hint = Gtk.Label(label="上滑解锁")
        hint.add_css_class("lock-hint")
        box.append(hint)

        win.set_child(box)

        # 上滑解锁
        drag = Gtk.GestureDrag()
        drag.connect("drag-end", self.on_drag_end)
        win.add_controller(drag)

        # 键盘 Esc 也能解锁（调试/兜底）
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        win.add_controller(keys)

        self.win = win
        self.update_clock()
        print(f"[lock] built {geom.width}x{geom.height}", flush=True)

    # ── 时钟 ──
    def update_clock(self):
        now = time.localtime()
        self.clock.set_text(time.strftime("%H:%M", now))
        self.date.set_text(time.strftime("%m月%d日 %A", now))
        return True          # 保持 5s 定时器；tick_stop() 才移除

    def tick_start(self):
        self.update_clock()
        if not self._tick_id:
            self._tick_id = GLib.timeout_add_seconds(5, self.update_clock)

    def tick_stop(self):
        if self._tick_id:
            GLib.source_remove(self._tick_id)
            self._tick_id = 0

    # ── 显示 / 隐藏 ──
    def show_lock(self):
        if self.win is None:
            self.build_window()
        self.tick_start()
        self.win.set_visible(True)
        self.win.present()
        print("[lock] show", flush=True)

    def hide_lock(self):
        self.tick_stop()
        if self.win is not None:
            self.win.set_visible(False)
        print("[lock] hide", flush=True)
        return False

    def toggle_lock(self):
        if self.win is not None and self.win.get_visible():
            self.hide_lock()
        else:
            self.show_lock()

    def on_drag_end(self, gesture, dx, dy):
        # dy < 0 = 向上；要求纵向为主，避免横向滑动/误触就解锁
        if dy <= -SWIPE_MIN and abs(dy) > 1.6 * abs(dx) and self.win is not None \
                and self.win.get_visible():
            print(f"[lock] swipe up {dy:.0f} -> unlock", flush=True)
            self.hide_lock()

    def on_key(self, _c, keyval, _code, _state):
        if keyval in (Gdk.KEY_Escape, Gdk.KEY_Return, Gdk.KEY_space):
            self.hide_lock()
            return True
        return False


def start_ctl(app):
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
            if cmd == "show":
                app.show_lock()
            elif cmd == "hide":
                app.hide_lock()
            elif cmd == "unlock":
                app.hide_lock()
            elif cmd == "toggle":
                app.toggle_lock()
            elif cmd == "quit":
                app.quit()
        return True

    GLib.io_add_watch(srv.fileno(), GLib.IO_IN, on_conn)
    return srv


def main():
    app = Lock()
    app.start_hidden = "--hidden" in sys.argv
    app.hold()          # 常驻：解锁只是隐藏窗口，进程不退
    srv = start_ctl(app)
    code = app.run([sys.argv[0]])
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    srv.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
