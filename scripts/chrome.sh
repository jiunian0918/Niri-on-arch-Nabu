#!/usr/bin/env bash
# Google Chrome 启动器：Wayland 原生 + VA-API 硬解（本机唯一能用硬解的浏览器）。
set -euo pipefail
exec /opt/google/chrome/google-chrome \
    --ozone-platform=wayland \
    --ignore-gpu-blocklist \
    --enable-features=VaapiVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxGL,VaapiVideoDecoder,VaapiIgnoreDriverChecks \
    --enable-accelerated-video-decode \
    "$@"
