#!/usr/bin/env python3
"""P3 探针：外部虚拟键盘 -> fcitx5(portal InputContext1) -> 焦点应用。

调用链：CreateInputContext -> FocusIn -> ProcessKeyEvent x N -> 候选选词(空格)
结果：焦点 GTK4 Entry 里应出现「你好」（/tmp/testclient.log 的 CHANGED 行）。
"""
import sys
import time

import gi

gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

DEST = "org.fcitx.Fcitx5"
PORTAL = "/org/freedesktop/portal/inputmethod"
IFACE = "org.fcitx.Fcitx.InputContext1"
SESSION = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def call(path: str, iface: str, method: str, params=None, reply: str | None = None):
    return SESSION.call_sync(
        DEST, path, iface, method, params,
        GLib.VariantType.new(reply) if reply else None,
        Gio.DBusCallFlags.NONE, -1, None,
    )


def main() -> int:
    res = call(PORTAL, "org.fcitx.Fcitx.InputMethod1", "CreateInputContext",
               GLib.Variant("(a(ss))", ([("appId", "dev.nabutest.entry")],)))
    ctx = res.unpack()[0]
    print("CONTEXT:", ctx, flush=True)
    call(ctx, IFACE, "FocusIn")
    print("focus-in ok", flush=True)

    def key(keysym: int) -> bool:
        handled = False
        for release in (False, True):
            r = call(ctx, IFACE, "ProcessKeyEvent",
                     GLib.Variant("(uuubu)", (keysym, 0, 0, release, 0)), reply="(b)")
            handled = handled or bool(r.unpack()[0])
            time.sleep(0.05)
        return handled

    for ch in "nihao":
        print(f"key {ch}: handled={key(ord(ch))}", flush=True)
        time.sleep(0.2)
    print("space:", key(0x20), flush=True)
    time.sleep(1.0)
    call(ctx, IFACE, "FocusOut")
    return 0


if __name__ == "__main__":
    sys.exit(main())
