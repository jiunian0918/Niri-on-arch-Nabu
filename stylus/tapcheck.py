#!/usr/bin/env python3
"""笔的点击行为探针：记录 GTK 收到的按键/手势事件，写到 /tmp/tapcheck.log。"""
import sys, time

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib  # noqa: E402

LOG = "/tmp/tapcheck.log"


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


class Win(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="tapcheck")
        self.set_default_size(900, 500)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24); box.set_margin_bottom(24)
        box.set_margin_start(24); box.set_margin_end(24)
        label = Gtk.Label(label="用笔点一下这里，再长按一下，然后看终端")
        label.add_css_class("title-2")
        box.append(label)
        self.area = Gtk.DrawingArea()
        self.area.set_hexpand(True); self.area.set_vexpand(True)
        self.area.set_draw_func(self.draw)
        box.append(self.area)
        self.set_child(box)

        click = Gtk.GestureClick()
        click.set_button(0)          # 所有按键
        click.connect("pressed", self.on_pressed)
        click.connect("released", self.on_released)
        click.connect("stopped", lambda *_: log("gesture stopped"))
        self.area.add_controller(click)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda c, x, y: None)
        self.area.add_controller(motion)

        key = Gtk.EventControllerKey()
        self.add_controller(key)

    def draw(self, area, cr, w, h):
        cr.set_source_rgb(0.10, 0.10, 0.12)
        cr.paint()

    def on_pressed(self, g, n_press, x, y):
        log(f"pressed n_press={n_press} button={g.get_current_button()} at {x:.0f},{y:.0f}")

    def on_released(self, g, n_press, x, y):
        log(f"released n_press={n_press} button={g.get_current_button()}")


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.nabutest.tapcheck")

    def do_activate(self):
        win = Win(self)
        win.present()


if __name__ == "__main__":
    sys.exit(App().run([]))
