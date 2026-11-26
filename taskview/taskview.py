#!/usr/bin/env python3
"""TaskView 占位实现（P2）：P7 会替换成截图卡片 + 滑动关闭。
当前行为：无参数时切换 niri overview；--list 打印窗口 JSON。"""
import json
import subprocess
import sys


def niri(*args: str) -> str:
    return subprocess.run(["niri", "msg", *args], capture_output=True, text=True).stdout


def main() -> int:
    if "--list" in sys.argv:
        out = subprocess.run(["niri", "msg", "--json", "windows"], capture_output=True, text=True)
        print(out.stdout)
        return 0
    niri("action", "toggle-overview")
    return 0


if __name__ == "__main__":
    sys.exit(main())
