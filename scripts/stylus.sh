#!/usr/bin/env bash
# 笔桥接（坐标旋转修正 + 掌托抑制）的开关
set -u
case "${1:-status}" in
  on)     systemctl --user start stylus.service && echo "stylus: on" ;;
  off)    systemctl --user stop stylus.service && echo "stylus: off" ;;
  toggle) if systemctl --user is-active --quiet stylus.service; then
            systemctl --user stop stylus.service; echo "stylus: off"
          else
            systemctl --user start stylus.service; echo "stylus: on"
          fi ;;
  status) systemctl --user is-active stylus.service ;;
  *) echo "用法: stylus.sh on|off|toggle|status" >&2; exit 2 ;;
esac
