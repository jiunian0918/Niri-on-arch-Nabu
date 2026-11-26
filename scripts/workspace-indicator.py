#!/usr/bin/env python3
"""waybar 工作区分页指示器：按 niri 现有工作区画一排圆点，当前页是实心。

输出 waybar custom 模块的 JSON：{"text": ..., "tooltip": ..., "class": ...}
文本里用 markup 上色，所以 waybar 那边要配 "escape": false。
"""
import json
import os
import subprocess
import sys

ACTIVE = os.environ.get("WS_DOT_ACTIVE", "#ffffff")
IDLE = os.environ.get("WS_DOT_IDLE", "#ffffff")
IDLE_ALPHA = os.environ.get("WS_DOT_IDLE_ALPHA", "65%")
MIN_DOTS = int(os.environ.get("WS_DOTS_MIN", "0"))


def niri_socket():
    env = os.environ.get("NIRI_SOCKET")
    if env:
        return env
    base = f"/run/user/{os.getuid()}"
    try:
        for name in sorted(os.listdir(base)):
            if name.startswith("niri.wayland-") and name.endswith(".sock"):
                return os.path.join(base, name)
    except OSError:
        pass
    return ""


def workspaces():
    env = dict(os.environ, NIRI_SOCKET=niri_socket())
    out = subprocess.run(["niri", "msg", "--json", "workspaces"],
                         env=env, capture_output=True, timeout=2)
    if out.returncode != 0:
        return []
    return json.loads(out.stdout.decode() or "[]")


def cur_floor(ws):
    """至少要把当前页画出来。"""
    return max([w["idx"] for w in ws] + [1])


def render(ws):
    if not ws:
        return {"text": "", "tooltip": "niri 未运行", "class": "overview"}
    total = max([w["idx"] for w in ws] + [MIN_DOTS, cur_floor(ws)])
    active = next((w for w in ws if w["is_active"]), None)
    cur = active["idx"] if active else 1
    dots = []
    for i in range(1, total + 1):
        if i == cur:
            dots.append(f"<span foreground='{ACTIVE}'>●</span>")
        else:
            dots.append(f"<span foreground='{IDLE}'>○</span>")
    return {
        "text": " ".join(dots),
        "tooltip": f"总览 · 第 {cur}/{total} 页",
        "class": "overview",
    }


def main():
    print(json.dumps(render(workspaces())), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
