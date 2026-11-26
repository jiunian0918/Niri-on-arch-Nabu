#!/usr/bin/env python3
"""平板应用启动器：三列网格，分页不滚动。

- 卡片 = 屏幕 1/4 面积（640x400），水平居中、顶部让开 waybar
- 全屏透明背景，点卡片外面关闭；✕ / Esc 也能关
- 3 列 × 3 行 = 每页 9 个
- 搜索框在顶部，输入走 imbridge 的中文输入法
- 底部圆点指示页码，‹ › 翻页；Esc 或右上 ✕ 关闭

用法：launcher.py          正常打开
      launcher.py --list   打印解析到的应用（调试）
"""

import ctypes
import ctypes.util
import json
import os
import socket
import sys

# gtk4-layer-shell 必须在 libwayland-client 之前加载（同 keyboard.py）
_libls = ctypes.util.find_library("gtk4-layer-shell") or "libgtk4-layer-shell.so.0"
try:
    ctypes.CDLL(_libls, mode=ctypes.RTLD_GLOBAL)
except OSError:
    pass

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

try:  # 开发机可能没装 gtk4-layer-shell，--list 不需要它
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402
except (ValueError, ImportError):
    LayerShell = None

MARK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000"),
                    "niri-tablet-launcher.open")
CTL = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000"),
                   "niri-tablet-keyboard.ctl")
SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000"),
                    "niri-tablet-launcher.ctl")
PAD_V = int(os.environ.get("LAUNCHER_PAD_V", "20"))   # 卡片上下内边距
PAD_H = int(os.environ.get("LAUNCHER_PAD_H", "22"))   # 卡片左右内边距
GAP = int(os.environ.get("LAUNCHER_GAP", "10"))       # 格子之间的缝
COLS = int(os.environ.get("LAUNCHER_COLS", "3"))
ROWS = int(os.environ.get("LAUNCHER_ROWS", "3"))
# 面板占屏幕的比例（宽、高）；0.5/0.5 = 四分之一面积
SIZE_W = float(os.environ.get("LAUNCHER_SIZE_W", "0.5"))
SIZE_H = float(os.environ.get("LAUNCHER_SIZE_H", "0.5"))
PER_PAGE = COLS * ROWS

def build_css(entry_font, tile_font, dots_font, pager_font, radius):
    """字号/圆角跟着面板尺寸走，小面板用小字。"""
    return f"""
.sheet {{ background: transparent; }}
.card {{
    padding: {PAD_V}px {PAD_H}px;
    background: linear-gradient(160deg, rgba(38, 12, 52, 0.97), rgba(72, 20, 96, 0.97));
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: {radius}px;
    box-shadow: 0 14px 44px rgba(0, 0, 0, 0.55);
}}
entry.search {{
    background: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: {max(10, radius // 2)}px;
    padding: 6px 12px;
    font-size: {entry_font}px;
    color: #ffffff;
}}
entry.search:focus-within {{
    border-color: rgba(255, 110, 199, 0.75);
    background: rgba(255, 255, 255, 0.14);
}}
button.tile {{
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.20);
    border-radius: {max(8, radius - 10)}px;
    padding: 4px 12px;
}}
button.tile:hover {{ background: rgba(255, 255, 255, 0.20); }}
button.tile:active {{ background: rgba(255, 110, 199, 0.45); }}
.tile-label {{ font-size: {tile_font}px; color: #ffffff; }}
button.pager {{
    background: rgba(255, 255, 255, 0.10);
    border-radius: {max(8, radius // 3)}px;
    padding: 0 12px;
    font-size: {pager_font}px;
    color: #ffffff;
    min-height: 26px;
}}
button.pager:hover {{ background: rgba(255, 255, 255, 0.22); }}
button.close {{
    background: rgba(255, 255, 255, 0.10);
    border-radius: {max(8, radius // 3)}px;
    font-size: {pager_font}px;
    color: #ffffff;
    min-width: 34px;
    min-height: 34px;
}}
button.close:hover {{ background: rgba(255, 110, 199, 0.55); }}
.page-dots {{ font-size: {dots_font}px; color: #ffffff; }}
.empty {{ font-size: {tile_font}px; color: rgba(255, 255, 255, 0.55); }}
"""





def collect_apps():
    """所有应该在启动器里出现的应用，按名字排序。"""
    seen = set()
    apps = []
    for info in Gio.AppInfo.get_all():
        try:
            if not info.should_show():
                continue
        except GLib.Error:
            continue
        name = info.get_display_name() or info.get_name()
        if not name:
            continue
        key = (name, info.get_executable() or "")
        if key in seen:
            continue
        seen.add(key)
        apps.append(info)
    apps.sort(key=lambda i: (i.get_display_name() or "").lower())
    return apps


class Launcher(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.nabutest.launcher")
        self.apps = collect_apps()
        self.matches = list(self.apps)
        self.page = 0
        self.win = None
        self.start_hidden = False

    # ── 构建 ──
    def do_activate(self):
        if self.win is not None:
            self.show_sheet()
            return
        self.build_window()
        if self.start_hidden:
            self.hide_sheet()

    def build_window(self):
        win = Gtk.ApplicationWindow(application=self)
        win.add_css_class("sheet")
        win.set_title("启动器")

        monitor = Gdk.Display.get_default().get_monitors().get_item(0)
        geom = monitor.get_geometry()
        width = int(geom.width * SIZE_W)
        height = int(geom.height * SIZE_H)
        x_off = (geom.width - width) // 2
        y_off = max(72, int(geom.height * 0.10))

        entry_font = max(14, height // 24)
        tile_h_guess = (height - 138) // ROWS
        tile_font = max(12, min(20, tile_h_guess // 6))
        dots_font = max(11, min(18, height // 30))
        pager_font = max(12, min(20, height // 24))

        provider = Gtk.CssProvider()
        provider.load_from_string(build_css(entry_font, tile_font, dots_font, pager_font,
                                           max(12, min(28, height // 14))))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-tablet-launcher")
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM,
                     LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(win, edge, True)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
        LayerShell.set_exclusive_zone(win, 0)
        win.set_size_request(geom.width, geom.height)
        win.set_default_size(geom.width, geom.height)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP + 4)
        outer.add_css_class("card")
        outer.set_halign(Gtk.Align.CENTER)
        outer.set_valign(Gtk.Align.START)
        outer.set_size_request(width, height)
        outer.set_margin_top(y_off)

        backdrop = Gtk.Box()
        backdrop.append(outer)
        backdrop.set_hexpand(True)
        backdrop.set_vexpand(True)
        win.set_child(backdrop)

        try:
            with open(MARK, "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass

        tap = Gtk.GestureClick()
        tap.connect("pressed", self.on_backdrop_press, outer)
        backdrop.add_controller(tap)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("search")
        self.entry.connect("notify::has-focus", self.on_entry_focus)
        self.entry.set_placeholder_text("搜索应用")
        self.entry.set_hexpand(True)
        self.entry.set_size_request(-1, 40)
        self.entry.set_width_chars(6)
        # 搜索框靠 GTK 自带的“点哪聚焦哪”，不用自己抓焦点
        self.entry.connect("changed", self.on_search)
        header.append(self.entry)

        close = Gtk.Button(label="✕")
        close.add_css_class("close")
        close.connect("clicked", lambda *_: self.hide_sheet())
        header.append(close)
        outer.append(header)

        self.grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        self.grid.set_valign(Gtk.Align.START)
        self.grid.set_vexpand(True)
        outer.append(self.grid)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=GAP + 4)
        footer.set_halign(Gtk.Align.CENTER)
        self.prev = Gtk.Button(label="‹")
        self.prev.add_css_class("pager")
        self.prev.connect("clicked", lambda *_: self.turn(-1))
        self.dots = Gtk.Label()
        self.dots.add_css_class("page-dots")
        self.next = Gtk.Button(label="›")
        self.next.add_css_class("pager")
        self.next.connect("clicked", lambda *_: self.turn(1))
        footer.append(self.prev)
        footer.append(self.dots)
        footer.append(self.next)
        outer.append(footer)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        win.add_controller(keys)

        self.win = win
        self.tile_h = self.compute_tile_height(height)
        print(f"[launcher] sheet={width}x{height} at=({x_off},{y_off}) tile_h={self.tile_h}", flush=True)
        self.rebuild()
        win.present()
        # 不要自动聚焦搜索框：一旦聚焦，input-method 会 activate，虚拟键盘就自己弹出来了。
        # 焦点给 grid，用户点搜索框时才聚焦 entry。
        self.grid.set_focusable(True)
        self.grid.grab_focus()
        print(f"[launcher] focus -> {type(win.get_focus()).__name__} active={win.is_active()}", flush=True)
        if os.environ.get("LAUNCHER_DEBUG") == "1":
            GLib.timeout_add(900, self.dump_layout)
            GLib.timeout_add(2600, self.dump_layout)

    def dump_layout(self):
        w, h = self.win.get_width(), self.win.get_height()
        f = self.win.get_focus()
        print(f"[launcher] win={w}x{h} focus={type(f).__name__} active={self.win.is_active()}", flush=True)
        for name, wdg in (("entry", self.entry), ("grid", self.grid), ("dots", self.dots)):
            alloc = wdg.get_allocation()
            print(f"[launcher] {name}: y={alloc.y} h={alloc.height} w={alloc.width}", flush=True)
        row = self.grid.get_first_child()
        r = 0
        while row is not None:
            tiles = []
            t = row.get_first_child()
            while t is not None:
                a = t.get_allocation()
                lbl = t.get_child().get_last_child().get_text() if t.get_child() else "?"
                tiles.append(f"{lbl}@{a.width}x{a.height}")
                t = t.get_next_sibling()
            print(f"[launcher] row{r}: " + " | ".join(tiles), flush=True)
            row = row.get_next_sibling()
            r += 1
        return False

    def on_entry_focus(self, entry, _pspec):
        if entry.has_focus():
            self.want_keyboard()

    def want_keyboard(self):
        """点搜索框时：撤掉“启动器占用”标记并主动叫出键盘。"""
        try:
            os.unlink(MARK)
        except FileNotFoundError:
            pass
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(CTL)
                s.sendall(b'{"cmd":"expand"}\n')
            print("[launcher] asked keyboard to expand", flush=True)
        except OSError as e:
            print(f"[launcher] keyboard ctl failed: {e}", flush=True)

    def on_backdrop_press(self, gesture, n_press, x, y, card):
        print(f"[launcher] backdrop press {x},{y}", flush=True)
        a = card.get_allocation()
        slack = 8
        if not (a.x - slack <= x <= a.x + a.width + slack
                and a.y - slack <= y <= a.y + a.height + slack):
            self.hide_sheet()

    # ── 交互 ──
    def on_search(self, entry):
        q = entry.get_text().strip().lower()
        if q:
            self.matches = [a for a in self.apps
                            if q in (a.get_display_name() or "").lower()
                            or q in (a.get_executable() or "").lower()]
        else:
            self.matches = list(self.apps)
        self.page = 0
        self.rebuild()

    # ── 显示 / 隐藏（进程常驻，点按钮秒开）──
    def show_sheet(self):
        if self.win is None:
            self.build_window()
        self.matches = list(self.apps)
        if self.entry.get_text():
            self.entry.set_text("")
        self.page = 0
        self.rebuild()
        try:
            with open(MARK, "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass
        self.win.set_visible(True)
        self.win.present()
        self.grid.grab_focus()
        print("[launcher] show", flush=True)

    def hide_sheet(self):
        try:
            os.unlink(MARK)
        except FileNotFoundError:
            pass
        if self.win is not None:
            self.win.set_visible(False)
        print("[launcher] hide", flush=True)
        return False

    def toggle_sheet(self):
        if self.win is not None and self.win.get_visible():
            self.hide_sheet()
        else:
            self.show_sheet()

    def do_shutdown(self):
        try:
            os.unlink(MARK)
        except FileNotFoundError:
            pass
        Gtk.Application.do_shutdown(self)

    def on_key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.hide_sheet()
            return True
        if keyval in (Gdk.KEY_Left, Gdk.KEY_Prior):
            self.turn(-1)
            return True
        if keyval in (Gdk.KEY_Right, Gdk.KEY_Next):
            self.turn(1)
            return True
        return False

    def pages(self):
        return max(1, (len(self.matches) + PER_PAGE - 1) // PER_PAGE)

    def turn(self, delta):
        self.page = (self.page + delta) % self.pages()
        self.rebuild()

    def launch(self, info):
        try:
            ctx = Gdk.Display.get_default().get_app_launch_context()
            info.launch([], ctx)
        except GLib.Error as e:
            print(f"[launcher] launch failed: {e}", flush=True)
        GLib.timeout_add(150, self.hide_sheet)

    def compute_tile_height(self, sheet_h):
        """头部(输入框) + 底部(圆点) 固定，剩下的三等分给三行格子。"""
        margins = PAD_V * 2      # 卡片上下内边距（视觉上别贴边）
        outer_spacing = (GAP + 4) * 2   # header/grid/footer 之间
        header = 46
        footer = 30
        grid_spacing = GAP * (ROWS - 1)
        avail = sheet_h - margins - outer_spacing - header - footer - grid_spacing
        return max(56, avail // ROWS)

    # ── 渲染 ──
    def rebuild(self):
        while (child := self.grid.get_first_child()) is not None:
            self.grid.remove(child)

        start = self.page * PER_PAGE
        chunk = self.matches[start:start + PER_PAGE]
        if not chunk:
            empty = Gtk.Label(label="没有匹配的应用")
            empty.add_css_class("empty")
            empty.set_valign(Gtk.Align.CENTER)
            self.grid.append(empty)
        else:
            for r in range(ROWS):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=GAP)
                row.set_homogeneous(True)
                row.set_hexpand(True)
                for c in range(COLS):
                    i = r * COLS + c
                    if i < len(chunk):
                        row.append(self.make_tile(chunk[i]))
                self.grid.append(row)

        total = self.pages()
        marks = []
        for p in range(total):
            marks.append("●" if p == self.page else "○")
        self.dots.set_text(f"{self.page + 1}/{total}  " + " ".join(marks))
        print(f"[launcher] dots={self.dots.get_text()!r} total={total} matches={len(self.matches)}", flush=True)
        self.prev.set_sensitive(total > 1)
        self.next.set_sensitive(total > 1)

    def make_tile(self, info):
        btn = Gtk.Button()
        btn.add_css_class("tile")
        btn.set_size_request(-1, getattr(self, "tile_h", 100))
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_start(2)
        icon = info.get_icon()
        if icon is not None:
            img = Gtk.Image.new_from_gicon(icon)
        else:
            img = Gtk.Image.new_from_icon_name("application-x-executable")
        img.set_pixel_size(max(16, min(34, self.tile_h - 46)))
        box.append(img)
        lbl = Gtk.Label(label=info.get_display_name() or "")
        lbl.set_xalign(0)
        lbl.set_ellipsize(3)          # Pango.EllipsizeMode.END
        lbl.set_max_width_chars(14)
        lbl.set_hexpand(True)
        lbl.set_ellipsize(3)  # Pango.EllipsizeMode.END
        lbl.add_css_class("tile-label")
        box.append(lbl)
        btn.set_child(box)
        btn.connect("clicked", lambda *_: self.launch(info))
        return btn


def start_ctl(app):
    """控制 socket：waybar 按钮发 toggle/show/hide/quit。"""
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
            if cmd == "toggle":
                app.toggle_sheet()
            elif cmd == "show":
                app.show_sheet()
            elif cmd == "hide":
                app.hide_sheet()
            elif cmd == "quit":
                app.quit()
        return True

    GLib.io_add_watch(srv.fileno(), GLib.IO_IN, on_conn)
    return srv


def main():
    if "--list" in sys.argv:
        for a in collect_apps():
            print(f"{a.get_display_name()}\t{a.get_executable()}")
        return 0
    app = Launcher()
    app.start_hidden = "--hidden" in sys.argv
    app.hold()          # 常驻：隐藏后不退出，下次点按钮直接 show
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
