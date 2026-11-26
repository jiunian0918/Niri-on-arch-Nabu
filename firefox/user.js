// Noctalia/niri 平板（小米平板5, aarch64, 11GB）调优
// 装法：cp user.js ~/.config/mozilla/firefox/<profile>/user.js

// ── 内存：少开内容进程 + 后台标签自动卸载 ──────────────────────────────
user_pref("dom.ipc.processCount", 4);              // 默认 8，平板降到 4
user_pref("dom.ipc.processCount.webIsolated", 1);
user_pref("browser.tabs.unloadOnLowMemory", true);
user_pref("browser.tabs.min_inactive_duration_before_unload", 600000); // 10 分钟未动就卸载

// ── 触摸：捏合缩放 / 平移手势 / 大号控件 ───────────────────────────────
user_pref("widget.gtk.edge-pinch-zoom.enabled", true);
user_pref("apz.gtk.pangesture.enabled", true);
user_pref("browser.uidensity", 2);                 // 2 = 触摸密度（控件更大）
user_pref("browser.tabs.drawInTitlebar", false);   // 让 niri 侧边留白更干净

// ── 渲染：走 GPU（freedreno/GLES），本机无硬件视频解码 ─────────────────
user_pref("gfx.webrender.software", false);
user_pref("layers.acceleration.force-enabled", true);
user_pref("media.hardware-video-decoding.enabled", false); // SDM845 无 vdec 节点

// ── 省电/省流量：关掉后台活动与遥测 ────────────────────────────────────
user_pref("toolkit.telemetry.enabled", false);
user_pref("app.shield.optoutstudies.enabled", false);
user_pref("browser.newtabpage.activity-stream.feeds.section.topstories", false);
user_pref("browser.newtabpage.activity-stream.showSponsored", false);
user_pref("browser.newtabpage.activity-stream.showSponsoredTopSites", false);
user_pref("browser.discovery.enabled", false);
user_pref("media.autoplay.default", 1);            // 阻止有声自动播放
