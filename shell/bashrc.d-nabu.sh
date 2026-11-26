# nabu 平板：首个交互式 shell 打印系统信息
if [ -z "${NABU_FETCH_SHOWN:-}" ] && [ -x /usr/bin/fastfetch ]; then
    export NABU_FETCH_SHOWN=1
    fastfetch
fi
