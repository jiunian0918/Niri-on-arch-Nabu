#!/usr/bin/env bash
# 用 mpv 播放网页视频（YouTube / Bilibili 等），走 VA-API 硬解。
# 用法: ytplay.sh <url> [最高高度，默认 1080]
set -euo pipefail

URL="${1:-}"
MAX_H="${2:-1080}"

if [ -z "$URL" ]; then
    echo "用法: ytplay.sh <url> [最高高度]" >&2
    exit 2
fi

command -v mpv >/dev/null || { echo "缺少 mpv（pacman -S mpv）" >&2; exit 1; }

exec mpv --force-window=yes --fullscreen \
    --hwdec=vaapi --hwdec-software-fallback=yes \
    --ytdl=yes --ytdl-format="bv*[height<=${MAX_H}]+ba/b[height<=${MAX_H}]/b" \
    --save-position-on-quit=no \
    --script-opts=osc-visibility=auto \
    "$URL"
