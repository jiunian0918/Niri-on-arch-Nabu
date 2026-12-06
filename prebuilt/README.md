# 预编译组件（aarch64）

平板是 aarch64，而这两个组件是 C 写的。为了让人**不用在 6 GB 的机器上编译**，
这里直接放编好的 ELF，安装时拷过去即可：

| 文件 | 作用 | 运行期依赖 |
|---|---|---|
| `imbridge` | 占 `zwp_input_method_manager_v2`，把虚拟键盘的按键/提交送到应用 | `wayland-client`、`xkbcommon`、`json-c` |
| `rimeshim` | librime 薄封装，拼音/候选/上屏 | `librime`、`json-c` |

- 架构：`ELF 64-bit LSB, ARM aarch64, statically-ish linked`（依赖上面几个系统库，它们都在 pacman 包里）
- 来源：与本仓库 `osk/imbridge/imbridge.c`、`osk/rimeshim/rimeshim.c` 一一对应，用
  `make -C osk/imbridge && make -C osk/rimeshim` 编出，未做任何改动
- 若本目录里只有这份说明（release 未附产物），就自己编一次：`FORCE_BUILD=1 bash scripts/build.sh c`
- 安装：`bash scripts/install-prebuilt.sh`（或在部署时 `scripts/build.sh c` 会自动优先用它们）
- 想自己编：`FORCE_BUILD=1 bash scripts/build.sh c`
- 校验：`sha256sum prebuilt/*` 见 `prebuilt/SHA256SUMS`
