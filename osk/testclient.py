#!/usr/bin/env python3
"""P3 探针客户端：GTK4 Entry，把收到的文本写到 /tmp/testclient.log，用来验证
fcitx5 是否真的把中文提交给了焦点应用（不依赖人眼）。"""
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

LOG = "/tmp/testclient.log"


def log(msg: str) -> None:
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


class App(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="dev.nabutest.entry")

    def do_activate(self) -> None:
        win = Gtk.ApplicationWindow(application=self)
        win.set_title("IME 探针")
        win.set_default_size(640, 240)
        entry = Gtk.Entry()
        entry.set_placeholder_text("在这里输入…")
        entry.connect("changed", lambda e: log("CHANGED:" + e.get_text()))
        entry.connect("activate", lambda e: log("ACTIVATE:" + e.get_text()))
        win.set_child(entry)
        win.present()
        entry.grab_focus()
        log("PRESENT")


if __name__ == "__main__":
    open(LOG, "w").close()
    sys.exit(App().run())
