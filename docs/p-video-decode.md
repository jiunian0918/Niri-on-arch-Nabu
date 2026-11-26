# 视频硬解（iris-vaapi）

## 结论

SM8150 的硬件解码器是 **/dev/video0 = qcom-iris（Iris Decoder，V4L2 stateful M2M）**，
配 nabu 仓库的 **`iris-vaapi 0.2.0-4`**（VA-API 桥）即可用。**不需要换内核**。

## 装法

1. `[nabu]` 仓库指向 gh-proxy（直连 GitHub 会超时）：

   ```ini
   [nabu]
   SigLevel = Never
   Server = https://gh-proxy.com/https://github.com/Kumar-Jy/nabu-pkgs/releases/download/repo
   ```

2. `pacman -Sy && pacman -S iris-vaapi libva-utils`

## 验证

```
$ vainfo
vainfo: Driver version: vpu-vaapi: Qualcomm Iris stateful V4L2 M2M (qcom-iris) 0.2.0
      VAProfileH264High  : VAEntrypointVLD
      VAProfileHEVCMain  : VAEntrypointVLD
      VAProfileVP9Profile0: VAEntrypointVLD
```

ffmpeg（系统版，自带 vaapi hwaccel）：

| 方式 | utime（10s/720p30） |
|---|---|
| 软解 | 1.941 s |
| `-hwaccel vaapi` | **0.481 s** |

mpv：`Using hardware decoding (vaapi)` + `VO: [gpu-next] 1280x720 vaapi[nv12]`，
1080p 循环播放 CPU 从 57% 降到 38%（剩下的主要是 1080p→1600x2560 的缩放）。

## 为什么 GStreamer 不行（踩坑记录）

`v4l2h264dec` 报 `Failed to allocate required memory`，dmesg 里是
`qcom-iris: session open failed: -110`。原因是 GStreamer 用 **DMABUF** 请求缓冲，
而 iris 驱动这里要求 **MMAP**（日志：`CAPTURE ... memory=MMAP`，VA-API 路径自动用 MMAP）。
**不是驱动坏了，是 GStreamer 的分配方式不被接受。**

## 现状

- `~/.config/mpv/mpv.conf` 默认 `hwdec=vaapi` + `vo=gpu-next` + `gpu-context=wayland`，
  硬解失败自动回退软解（`hwdec-software-fallback=yes`）。
- 不需要设置 `LIBVA_DRIVER_NAME`（系统里只有 iris_drv_video.so，libva 会自动选中）。
- 浏览器：Firefox **不支持** VA-API 解码；Chromium 支持（需 `--enable-features=VaapiVideoDecodeLinuxGL`），未实测。
- VLC：仓库另有 `vlc-nabu`、`mpv-iris`、`ffmpeg-iris`（后者会替换系统 ffmpeg，非必要不装）。

## 浏览器为什么不能硬解（实测）

| 浏览器 | 结果 |
|---|---|
| Firefox 160 | 不支持 VA-API 解码（Mozilla 在内核不支持） |
| Chromium 158（Arch Linux ARM 包） | **VA-API 被编译掉了**：`strings /usr/lib/chromium/chromium \| grep -c '^libva\.so'` = **0**，加 `--enable-features=VaapiVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxGL` 也不开 `/dev/video0`，YouTube 播放 CPU ≈70% |

所以：**网页视频只能软解**；本地文件/播放器（mpv、VLC）才走硬解。

Chromium 的 Wayland 与代理配置：

```
# ~/.config/chromium-flags.conf
--ozone-platform=wayland
--password-store=basic
--enable-features=UseOzonePlatform
```

代理由本机的 mihomo TUN 接管（不属于本仓库内容），浏览器不需要单独设代理。

## 用 mpv 看网页视频（硬解）

```
scripts/ytplay.sh https://www.youtube.com/watch?v=xxx [最高高度]
```

走 mpv + yt-dlp + `hwdec=vaapi`。注意 yt-dlp 解析在隧道里可能较慢（首次 20–40 s）。

## 浏览器硬解：只有 Google Chrome 能做到

`[nabu]` 仓库里有 `google-chrome 158.0.8127.88-1`（aarch64）。它的二进制**含 `libva.so` 加载路径**，
而 Arch 的 `chromium` 包**没有**（`strings | grep -c '^libva\.so'` = 0）。

启动参数（`scripts/chrome.sh`，桌面项 `~/.local/share/applications/google-chrome.desktop` 指向它）：

```
--ozone-platform=wayland
--ignore-gpu-blocklist
--enable-features=VaapiVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxGL,VaapiVideoDecoder,VaapiIgnoreDriverChecks
--enable-accelerated-video-decode
```

实测本地 720p30 H.264 `<video>`：

| 配置 | CPU 合计 | `/dev/video0` |
|---|---|---|
| 带上面参数 | **66%** | 被 GPU 进程持有 |
| `--disable-accelerated-video-decode` | **109%** | 无 |

→ 硬解确实生效。

但 **B 站页面本身很重**，播放同一个 MV：硬解 204% vs 软解 228%，差别不大——
CPU 大头是渲染进程（页面 JS/弹幕）和 1706×1066 的合成，不是解码。

## 最终浏览器选型

| | Google Chrome | Arch chromium | Firefox |
|---|---|---|---|
| 视频硬解 | ✅ | ❌（VA-API 未编译） | ❌ |
| 单页内存 | ~1.2 GB | 同量级 | **640 MB** |
| 磁盘 | 449 MB | 436 MB | ~250 MB |

结论：**Chrome 主力（唯一能硬解），Firefox 备用（省内存）**，
`chromium` 已 `pacman -Rns` 卸载（连带清掉 `~/.config/chromium` 212 MB 配置）。
默认浏览器 = `google-chrome.desktop`（Exec 指向 `scripts/chrome.sh`）。
