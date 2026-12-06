#!/usr/bin/env python3
"""平板自动旋转守护。

数据源：iio-sensor-proxy 的 net.hadess.SensorProxy（AccelerometerOrientation）。
动作：把方向映射成 niri 的输出 transform，调 `niri msg output <OUTPUT> transform <值>`。

DSI-1 的原生面板是竖的（1600x2560），平时靠 transform 90 变成横屏，
所以这里的映射以 transform 90 为基准，四个方向分别是
    90 / 180 / normal / 270
如果某个方向反了，改 ORIENT_MAP 里对应的值即可（或用环境变量
ROTATE_MAP="normal:90,left-up:normal,right-up:180,bottom-up:270" 覆盖）。
"""

from __future__ import annotations

import glob
import json
import os
import socket
import subprocess
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

OUTPUT = os.environ.get("ROTATE_OUTPUT", "DSI-1")

# SensorProxy 的 AccelerometerOrientation → niri 输出 transform
DEFAULT_MAP = {
    "normal": "normal",   # 竖屏（面板原生方向）
    "left-up": "90",      # 横屏（底部朝左）
    "right-up": "270",    # 横屏（底部朝右）
    "bottom-up": "180",   # 竖屏（倒过来）
}


def parse_map() -> dict[str, str]:
    raw = os.environ.get("ROTATE_MAP", "").strip()
    if not raw:
        return dict(DEFAULT_MAP)
    out = dict(DEFAULT_MAP)
    for item in raw.split(","):
        if ":" in item:
            k, v = item.split(":", 1)
            out[k.strip()] = v.strip()
    return out


ORIENT_MAP = parse_map()
STATE = os.path.expanduser("~/.config/niri-tablet/orientation")


def log(*a):
    print("[rotate]", *a, flush=True)


def niri_socket() -> str:
    sock = os.environ.get("NIRI_SOCKET")
    if sock and os.path.exists(sock):
        return sock
    cands = sorted(
        glob.glob(f"/run/user/{os.getuid()}/niri.wayland-*.sock"),
        key=os.path.getmtime,
        reverse=True,
    )
    return cands[0] if cands else ""


def apply_transform(value: str) -> None:
    env = dict(os.environ)
    sock = niri_socket()
    if sock:
        env["NIRI_SOCKET"] = sock
    try:
        r = subprocess.run(
            ["niri", "msg", "output", OUTPUT, "transform", value],
            env=env, capture_output=True, text=True, timeout=5,
        )
        if r.returncode != 0:
            log(f"transform {value} 失败: {r.stderr.strip()}")
        else:
            log(f"transform -> {value}")
    except Exception as e:  # noqa: BLE001
        log("调用 niri 失败:", e)


def notify_keyboard() -> None:
    """旋转后让虚拟键盘按新的屏宽重排（layer surface 不会自己变）。"""
    path = os.path.join(
        os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"),
        "niri-tablet-keyboard.ctl",
    )
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(2)
            s.connect(path)
            s.sendall(b'{"cmd":"rotate"}\n')
    except OSError as e:
        log("通知键盘失败:", e)


def current_transform() -> str:
    """读 niri 当前实际 transform，避免启动时把屏幕掰一下。"""
    env = dict(os.environ)
    sock = niri_socket()
    if sock:
        env["NIRI_SOCKET"] = sock
    try:
        r = subprocess.run(["niri", "msg", "--json", "outputs"], env=env,
                           capture_output=True, text=True, timeout=5)
        import json as _json
        data = _json.loads(r.stdout or "{}")
        for out in data.values():
            if out.get("name") == OUTPUT:
                t = (out.get("logical") or {}).get("transform") or "Normal"
                return str(t).lower()
    except Exception as e:  # noqa: BLE001
        log("读取当前 transform 失败:", e)
    return "90"


def save(value: str) -> None:
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w") as f:
            f.write(value + "\n")
    except OSError:
        pass


def load() -> str:
    try:
        with open(STATE) as f:
            v = f.read().strip()
        if v:
            return v
    except OSError:
        pass
    return "90"


class Rotator:
    def __init__(self, proxy: Gio.DBusProxy):
        self.proxy = proxy
        self.current = None
        self.last_transform = current_transform()
        log(f"启动时 niri transform = {self.last_transform}（状态文件 {load()}）")
        proxy.connect("g-properties-changed", self.on_props)

    def on_props(self, _proxy, changed, _invalidated):
        keys = changed.unpack()
        if "AccelerometerOrientation" not in keys:
            return
        orientation = keys["AccelerometerOrientation"]
        self.handle(orientation)

    def handle(self, orientation: str):
        if orientation in (None, "", "undefined"):
            return
        if orientation == self.current:
            return
        self.current = orientation
        target = ORIENT_MAP.get(orientation)
        if not target:
            log(f"未知方向 {orientation}")
            return
        if target == self.last_transform:
            log(f"{orientation} -> {target}（已是最新）")
            return
        log(f"{orientation} -> transform {target}")
        apply_transform(target)
        self.last_transform = target
        save(target)
        # 等 niri 应用完 transform 再通知键盘重排
        GLib.timeout_add(500, lambda: (notify_keyboard(), False)[1])


def main() -> int:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        proxy = Gio.DBusProxy.new_sync(
            bus, Gio.DBusProxyFlags.NONE, None,
            "net.hadess.SensorProxy", "/net/hadess/SensorProxy",
            "net.hadess.SensorProxy", None,
        )
    except GLib.Error as e:
        log("连不上 iio-sensor-proxy：", e.message)
        return 1

    has_accel = proxy.get_cached_property("HasAccelerometer")
    if has_accel is not None and not has_accel.get_boolean():
        log("这台设备没有加速度计，退出")
        return 1

    try:
        proxy.call_sync("ClaimAccelerometer", None, Gio.DBusCallFlags.NONE, -1, None)
    except GLib.Error as e:
        log("ClaimAccelerometer 被拒：", e.message)
        log("提示：需要跑在图形会话里（polkit 要求 active session）")
        return 1

    rot = Rotator(proxy)
    prop = proxy.get_cached_property("AccelerometerOrientation")
    if prop is not None:
        rot.handle(prop.get_string())

    log(f"watching accelerometer, output={OUTPUT}, map={ORIENT_MAP}")
    GLib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
