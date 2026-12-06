#!/usr/bin/env python3
"""手写笔压力/倾斜自检：全屏画布，画出压力粗细变化的线，并把事件写进 /tmp/stylus-test.log"""
import ctypes, ctypes.util, os, sys, time

ctypes.CDLL(ctypes.util.find_library("gtk4-layer-shell"), mode=ctypes.RTLD_GLOBAL)
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk, Gdk, GLib, Gtk4LayerShell as LayerShell

LOG = os.environ.get("STYLUS_LOG", "/tmp/stylus-test.log")

def log(msg):
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {msg}\n")

class Pad(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.nabutest.styluspad")
        self.pts = []

    def do_activate(self):
        win = Gtk.ApplicationWindow(application=self)
        win.set_title("stylus test")
        area = Gtk.DrawingArea()
        area.set_draw_func(self.on_draw)
        win.set_child(area)
        win.set_default_size(800, 600)
        LayerShell.init_for_window(win)
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        LayerShell.set_namespace(win, "niri-tablet-stylustest")
        LayerShell.set_exclusive_zone(win, 0)
        g = Gtk.GestureStylus()
        g.connect("down", self.on_down)
        g.connect("motion", self.on_motion)
        g.connect("up", self.on_up)
        area.add_controller(g)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda c, x, y: log(f"MOTION x={x:.0f} y={y:.0f}"))
        motion.connect("enter", lambda c, x, y: log(f"ENTER x={x:.0f} y={y:.0f}"))
        area.add_controller(motion)

        click = Gtk.GestureClick()
        click.connect("pressed", lambda c, n, x, y: log(f"CLICK btn={n} x={x:.0f} y={y:.0f}"))
        area.add_controller(click)

        self.area = area
        self.win = win
        win.present()
        log("pad ready (toplevel, no layer-shell)")

    def axis(self, g, use):
        try:
            r = g.stylus_get_axis(use)
        except Exception:
            return None
        if isinstance(r, tuple):
            return r[1] if r[0] else None
        return r

    def sample(self, g, tag):
        p = self.axis(g, Gdk.AxisUse.PRESSURE)
        tx = self.axis(g, Gdk.AxisUse.XTILT)
        ty = self.axis(g, Gdk.AxisUse.YTILT)
        try:
            tool = g.stylus_get_device_tool()
            tt = tool.get_stylus_type() if tool else None
        except Exception:
            tt = None
        log(f"{tag} pressure={p} tilt_x={tx} tilt_y={ty} tool={tt}")
        return p

    def on_down(self, g, x, y):
        p = self.sample(g, "DOWN")
        self.pts.append((x, y, p or 0.5))
        self.area.queue_draw()
        return True

    def on_motion(self, g, x, y):
        p = self.sample(g, "MOVE")
        self.pts.append((x, y, p or 0.5))
        self.area.queue_draw()
        return True

    def on_up(self, g, x, y):
        self.sample(g, "UP")
        self.pts.clear()
        self.area.queue_draw()
        return True

    def on_draw(self, area, cr, w, h):
        cr.set_source_rgba(0.07, 0.07, 0.09, 1.0)
        cr.paint()
        cr.set_source_rgba(1.0, 0.43, 0.78, 1.0)
        for i, (x, y, p) in enumerate(self.pts):
            cr.arc(x, y, 1.0 + p * 14.0, 0, 6.2832)
            cr.fill()

app = Pad()
sys.exit(app.run([]))
