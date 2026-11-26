#!/usr/bin/env python3
"""P3 探针 B：用 IBus 协议（fcitx5 提供 org.freedesktop.IBus 前端）
直接把按键送给焦点输入上下文，验证「外部键盘 -> ibus IC -> fcitx5 pinyin -> 应用」。"""
import sys
import time

import gi

gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

DEST = sys.argv[1] if len(sys.argv) > 1 else "org.fcitx.Fcitx5"
IC = sys.argv[2] if len(sys.argv) > 2 else "/org/freedesktop/IBus/InputContext_0"
BUS = Gio.bus_get_sync(Gio.BusType.SESSION, None)
IFACE = "org.freedesktop.IBus.InputContext"


def call(method: str, params=None, reply: str | None = None):
    return BUS.call_sync(
        DEST, IC, IFACE, method, params,
        GLib.VariantType.new(reply) if reply else None,
        Gio.DBusCallFlags.NONE, -1, None,
    )


def main() -> int:
    xml = BUS.call_sync(DEST, IC, "org.freedesktop.DBus.Introspectable", "Introspect", None,
                        GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, -1, None).unpack()[0]
    import re
    m = re.search(r'<interface name="org.freedesktop.IBus.InputContext">.*?</interface>', xml, re.S)
    print((m.group(0) if m else xml)[:1200], flush=True)

    call("FocusIn")
    print("focus-in", flush=True)

    for ch in "nihao":
        handled = call("ProcessKeyEvent", GLib.Variant("(uuu)", (ord(ch), 0, 0)), "(b)").unpack()[0]
        print(f"key {ch} -> handled={handled}", flush=True)
        time.sleep(0.2)
        try:
            pre = call("GetPreeditText", None, "(v)").unpack()[0]
            print("   preedit:", pre.unpack() if hasattr(pre, "unpack") else pre, flush=True)
        except Exception as exc:  # noqa: BLE001
            print("   preedit err:", exc, flush=True)
    handled = call("ProcessKeyEvent", GLib.Variant("(uuu)", (0x20, 0, 0)), "(b)").unpack()[0]
    print("space -> handled=", handled, flush=True)
    time.sleep(1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
