# 在 6 GB 的 nabu 上编译（别把机器编死）

## 症状

裸跑 `make` / `ninja` 时整机卡到没反应、桌面被 systemd-oomd 杀掉、或者编译进程直接 `Killed`。
原因是这些构建工具**默认按 CPU 核数并行**，而 nabu 是 8 核：

| 场景 | 并行进程数 | 峰值内存 |
|---|---|---|
| `make -C osk/imbridge`（两个 .c 文件） | 2 | < 100 MB，无所谓 |
| `just build` / `meson compile` / `ninja`（Noctalia，C++ 模板 + sdbus-cpp） | **8** | **4–6 GB，会 OOM** |

也就是说：**两个 C 组件怎么编都无所谓**；真正把 6 GB 机器压死的是 Noctalia 那个 C++ 工程（以及任何 Rust / cargo 工程）。

## 用脚本编译

```bash
bash scripts/build.sh c          # 两个 C 组件（几秒）
bash scripts/build.sh noctalia   # Noctalia，压到 -j2
bash scripts/build.sh all
```

脚本做的事：

- `MAKEFLAGS=-j1`、`ninja -j2`、`CARGO_BUILD_JOBS=2`、`CMAKE_BUILD_PARALLEL_LEVEL=2`
- `CFLAGS/CXXFLAGS` 降到 `-O1 -pipe`（arm64 上 `-O2` 的模板展开内存是 `-O0` 的两三倍）
- 编译前打印可用内存，低于 1.5 GiB 时提示临时加 swap

## 手工编译时的正确姿势

```bash
# C 组件：串行，反正只有两个文件
make -j1 -C osk/imbridge
make -j1 -C osk/rimeshim

# Noctalia：并行度 2，并且把编译器优化压低
export CXXFLAGS="-O1 -pipe"
ninja -C build -j2
```

**不要**在平板上写 `-j$(nproc)`，也不要直接 `just build`（它的 recipe 里没有并行度上限）。

## 实在内存不够时的兜底

临时 swap（重启失效，测完可以 `swapoff`）：

```bash
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
free -h
```

想长期留着就写进 `/etc/fstab`：

```
/swapfile none swap defaults,noatime 0 0
```

## 顺带一提：`-B` 是必须的

部署包里的 `imbridge` / `rimeshim` 是**在编译机上**产出的。rsync 之后二进制的时间戳比源码新，`make` 会认为"已经是最新的"直接跳过 —— 结果在平板上跑的是 x86 架构的二进制，报 `cannot execute binary file`。

所以换机器编译后，永远用：

```bash
make -B -C osk/imbridge && make -B -C osk/rimeshim
```

`scripts/run-keyboard.sh` 现在也会用 `file` 检查架构，架构不对会直接拒绝启动并提示 `make -B`。
