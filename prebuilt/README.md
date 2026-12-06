# 预编译组件（aarch64）

平板是 aarch64，而这两个组件是 C 写的。为了让人**不用在 6 GB 的机器上编译**，
这里直接放编好的 ELF，安装时拷过去即可：

| 文件 | 作用 | 运行期依赖 |
|---|---|---|
| `imbridge` | 占 `zwp_input_method_manager_v2`，把虚拟键盘的按键/提交送到应用 | `wayland-client`、`xkbcommon`、`json-c` |
| `rimeshim` | librime 薄封装，拼音/候选/上屏 | `librime`、`json-c` |

- 架构：`ELF 64-bit LSB, ARM aarch64, statically-ish linked`（依赖上面几个系统库，它们都在 pacman 包里）
- 来源：GitHub Actions（`.github/workflows/release-aarch64.yml`）在 Arch Linux ARM aarch64 rootfs 里
  用 `make -C osk/imbridge && make -C osk/rimeshim` 编出，源码未做改动，对应 Release `v0.1.0`
- 重新生成：给仓库打个 `v*` tag，CI 会重编并挂到 Release；或在本机 `bash scripts/build.sh c`
- 若本目录里只有这份说明（release 未附产物），就自己编一次：`FORCE_BUILD=1 bash scripts/build.sh c`
- 安装：`bash scripts/install-prebuilt.sh`（或在部署时 `scripts/build.sh c` 会自动优先用它们）
- 想自己编：`FORCE_BUILD=1 bash scripts/build.sh c`
- 校验：`sha256sum prebuilt/*` 见 `prebuilt/SHA256SUMS`

## Noctalia 外壳

体积太大（约 34 MB），**不放在 git 里**，由 CI 编好后挂在 Release：

```bash
bash scripts/install-noctalia.sh          # 下载 + sha256 校验 + 安装到 ~/.local/bin
TAG=v0.1.4 bash scripts/install-noctalia.sh
```
