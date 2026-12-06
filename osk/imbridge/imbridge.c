/*
 * imbridge —— 极简 input-method-v2 桥接守护
 *
 * 职责：
 *   1. 独占绑定 zwp_input_method_manager_v2（niri 只允许一个 IM 客户端）
 *   2. 收到 text-input 焦点变化（activate/deactivate）后通知 UI 显示/隐藏键盘
 *   3. 把 UI 发来的提交/预编辑/按键翻译成 input-method-v2 请求
 *   4. 硬件键盘按键原样转发给应用（IM 激活期间不吃掉物理键盘）
 *
 * IPC：unix socket（$XDG_RUNTIME_DIR/niri-tablet-imbridge.sock），一行一个 JSON。
 *
 *   UI -> bridge
 *     {"cmd":"commit","text":"你好"}        提交文本
 *     {"cmd":"preedit","text":"ni hao","cursor":6}   更新预编辑（cursor 为字节偏移）
 *     {"cmd":"clear"}                        清空预编辑
 *     {"cmd":"key","keycode":22,"state":1}   发按键（1=按下 0=抬起）
 *     {"cmd":"ping"}
 *
 *   bridge -> UI
 *     {"event":"activate"}              文本输入获得焦点，该显示键盘了
 *     {"event":"deactivate"}            焦点离开，该收起键盘
 *     {"event":"surrounding","text":"...","cursor":N,"anchor":M}
 *     {"event":"content_type","hint":N,"purpose":N}
 *     {"event":"unavailable"}           别的 IM 抢占了，本进程该退出
 */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <json-c/json.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>

#include "input-method-unstable-v2-client-protocol.h"
#include "virtual-keyboard-unstable-v1-client-protocol.h"

static struct wl_display *display;
static struct wl_registry *registry;
static struct wl_seat *seat;
static struct zwp_input_method_manager_v2 *im_manager;
static struct zwp_virtual_keyboard_manager_v1 *vk_manager;
static struct zwp_input_method_v2 *im;
static struct zwp_virtual_keyboard_v1 *vk;
static struct zwp_input_method_keyboard_grab_v2 *grab;

/* input-method-v2 的 commit(serial) 必须等于已收到的 done 事件数 */
static uint32_t done_count;

/* 多客户端：键盘 UI、调试脚本、手势守护都可能同时连进来。
 * 只认第一个连接会让后来的客户端被静默忽略（踩过这个坑）。 */
#define MAX_CLIENTS 8
static int clients[MAX_CLIENTS] = { -1, -1, -1, -1, -1, -1, -1, -1 };
static char sock_path[256];

static void notify(const char *json)
{
	size_t len = strlen(json);
	for (int i = 0; i < MAX_CLIENTS; i++) {
		if (clients[i] < 0)
			continue;
		if (write(clients[i], json, len) < 0 ||
		    write(clients[i], "\n", 1) < 0) {
			close(clients[i]);
			clients[i] = -1;
		}
	}
}

static void notify_event(const char *name)
{
	char buf[128];
	snprintf(buf, sizeof buf, "{\"event\":\"%s\"}", name);
	notify(buf);
}

/* ── 硬件键盘抓取：原样转发，保证物理键盘仍然可用 ── */

/* 合成器把当前 keymap 交给 IM；同步给虚拟键盘，保证转发的 keycode 语义一致 */
static void grab_keymap(void *data, struct zwp_input_method_keyboard_grab_v2 *g,
			uint32_t format, int32_t fd, uint32_t size)
{
	(void)data; (void)g;
	if (format == WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1 && vk && size > 0) {
		void *map = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
		if (map != MAP_FAILED) {
			int mfd = memfd_create("imbridge-keymap-sync", MFD_CLOEXEC);
			if (mfd >= 0) {
				if (write(mfd, map, size) != (ssize_t)size)
					fprintf(stderr, "[imbridge] keymap sync short write\n");
				zwp_virtual_keyboard_v1_keymap(vk, format, mfd, size);
				close(mfd);
			}
			munmap(map, size);
		}
	}
	close(fd);
}

static void grab_key(void *data, struct zwp_input_method_keyboard_grab_v2 *g,
		     uint32_t serial, uint32_t time, uint32_t key, uint32_t state)
{
	(void)data; (void)g; (void)serial;
	if (vk)
		zwp_virtual_keyboard_v1_key(vk, time, key, state);
}

static void grab_modifiers(void *data, struct zwp_input_method_keyboard_grab_v2 *g,
			   uint32_t serial, uint32_t depressed, uint32_t latched,
			   uint32_t locked, uint32_t group)
{
	(void)data; (void)g; (void)serial;
	if (vk)
		zwp_virtual_keyboard_v1_modifiers(vk, depressed, latched, locked, group);
}

static void grab_repeat_info(void *data, struct zwp_input_method_keyboard_grab_v2 *g,
			     int32_t rate, int32_t delay)
{
	(void)data; (void)g; (void)rate; (void)delay;
}

static const struct zwp_input_method_keyboard_grab_v2_listener grab_listener = {
	.keymap = grab_keymap,
	.key = grab_key,
	.modifiers = grab_modifiers,
	.repeat_info = grab_repeat_info,
};

/* ── IM 事件 ── */

/* 键盘 UI 可能晚于焦点到达（首次部署、重启、rimeshim 建库）。记住当前是否处于
 * 激活状态，新客户端一连上就补发一次，否则那次 activate 就永久丢了。 */
static int im_active;

static void im_activate(void *data, struct zwp_input_method_v2 *obj)
{
	(void)data; (void)obj;
	fprintf(stderr, "[imbridge] activate\n");
	im_active = 1;
	if (!grab) {
		grab = zwp_input_method_v2_grab_keyboard(im);
		if (grab)
			zwp_input_method_keyboard_grab_v2_add_listener(grab, &grab_listener, NULL);
	}
	notify_event("activate");
}

static void im_deactivate(void *data, struct zwp_input_method_v2 *obj)
{
	(void)data; (void)obj;
	fprintf(stderr, "[imbridge] deactivate\n");
	im_active = 0;
	if (grab) {
		/* release 是析构请求，会销毁该对象；不能再对它调 destroy，否则 double free */
		zwp_input_method_keyboard_grab_v2_release(grab);
		grab = NULL;
	}
	notify_event("deactivate");
}

static void im_surrounding_text(void *data, struct zwp_input_method_v2 *obj,
				const char *text, uint32_t cursor, uint32_t anchor)
{
	(void)data; (void)obj;
	json_object *o = json_object_new_object();
	json_object_object_add(o, "event", json_object_new_string("surrounding"));
	json_object_object_add(o, "text", json_object_new_string(text));
	json_object_object_add(o, "cursor", json_object_new_int((int)cursor));
	json_object_object_add(o, "anchor", json_object_new_int((int)anchor));
	notify(json_object_to_json_string(o));
	json_object_put(o);
}

static void im_text_change_cause(void *data, struct zwp_input_method_v2 *obj, uint32_t cause)
{
	(void)data; (void)obj; (void)cause;
}

static void im_content_type(void *data, struct zwp_input_method_v2 *obj,
			    uint32_t hint, uint32_t purpose)
{
	(void)data; (void)obj;
	char buf[128];
	snprintf(buf, sizeof buf,
		 "{\"event\":\"content_type\",\"hint\":%u,\"purpose\":%u}", hint, purpose);
	notify(buf);
}

static void im_done(void *data, struct zwp_input_method_v2 *obj)
{
	(void)data; (void)obj;
	done_count++;
}

static void im_unavailable(void *data, struct zwp_input_method_v2 *obj)
{
	(void)data; (void)obj;
	fprintf(stderr, "[imbridge] unavailable (another IM took over)\n");
	notify_event("unavailable");
	exit(0);
}

static const struct zwp_input_method_v2_listener im_listener = {
	.activate = im_activate,
	.deactivate = im_deactivate,
	.surrounding_text = im_surrounding_text,
	.text_change_cause = im_text_change_cause,
	.content_type = im_content_type,
	.done = im_done,
	.unavailable = im_unavailable,
};

/* ── 注册表 ── */

static void registry_global(void *data, struct wl_registry *reg, uint32_t name,
			    const char *iface, uint32_t version)
{
	(void)data;
	if (strcmp(iface, wl_seat_interface.name) == 0) {
		seat = wl_registry_bind(reg, name, &wl_seat_interface, version < 7 ? version : 7);
	} else if (strcmp(iface, zwp_input_method_manager_v2_interface.name) == 0) {
		im_manager = wl_registry_bind(reg, name, &zwp_input_method_manager_v2_interface, 1);
	} else if (strcmp(iface, zwp_virtual_keyboard_manager_v1_interface.name) == 0) {
		vk_manager = wl_registry_bind(reg, name, &zwp_virtual_keyboard_manager_v1_interface, 1);
	}
}

static void registry_global_remove(void *data, struct wl_registry *reg, uint32_t name)
{
	(void)data; (void)reg; (void)name;
}

static const struct wl_registry_listener registry_listener = {
	.global = registry_global,
	.global_remove = registry_global_remove,
};

/* 上传一份 us 布局的 keymap，虚拟键盘才有按键可发 */
static void upload_keymap(void)
{
	struct xkb_context *ctx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
	if (!ctx) {
		fprintf(stderr, "[imbridge] xkb_context_new failed\n");
		return;
	}
	struct xkb_rule_names names = { .rules = NULL, .model = NULL,
					.layout = "us", .variant = NULL, .options = NULL };
	struct xkb_keymap *km = xkb_keymap_new_from_names(ctx, &names, XKB_KEYMAP_COMPILE_NO_FLAGS);
	if (!km) {
		fprintf(stderr, "[imbridge] keymap failed\n");
		xkb_context_unref(ctx);
		return;
	}
	char *str = xkb_keymap_get_as_string(km, XKB_KEYMAP_FORMAT_TEXT_V1);
	size_t len = strlen(str) + 1;

	int fd = memfd_create("imbridge-keymap", MFD_CLOEXEC);
	if (fd < 0) {
		fprintf(stderr, "[imbridge] memfd_create failed: %s\n", strerror(errno));
	} else {
		if (write(fd, str, len) != (ssize_t)len)
			fprintf(stderr, "[imbridge] keymap write short\n");
		zwp_virtual_keyboard_v1_keymap(vk, WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1, fd, len);
		close(fd);
	}
	free(str);
	xkb_keymap_unref(km);
	xkb_context_unref(ctx);
}

/* ── UI 命令 ── */

static void handle_command(const char *line)
{
	json_tokener *tok = json_tokener_new();
	json_object *o = json_tokener_parse_ex(tok, line, (int)strlen(line));
	if (!o) {
		json_tokener_free(tok);
		return;
	}
	json_object *cmd_obj = NULL;
	if (!json_object_object_get_ex(o, "cmd", &cmd_obj)) {
		json_object_put(o);
		json_tokener_free(tok);
		return;
	}
	const char *cmd = json_object_get_string(cmd_obj);
	if (strcmp(cmd, "ping") != 0)
		fprintf(stderr, "[imbridge] << %s\n", cmd);

	if (strcmp(cmd, "commit") == 0) {
		json_object *t = NULL;
		if (json_object_object_get_ex(o, "text", &t)) {
			zwp_input_method_v2_commit_string(im, json_object_get_string(t));
			zwp_input_method_v2_commit(im, done_count);
		}
	} else if (strcmp(cmd, "preedit") == 0) {
		json_object *t = NULL, *c = NULL;
		if (json_object_object_get_ex(o, "text", &t)) {
			uint32_t cur = 0;
			if (json_object_object_get_ex(o, "cursor", &c))
				cur = (uint32_t)json_object_get_int(c);
			zwp_input_method_v2_set_preedit_string(im, json_object_get_string(t), cur, cur);
			zwp_input_method_v2_commit(im, done_count);
		}
	} else if (strcmp(cmd, "clear") == 0) {
		zwp_input_method_v2_set_preedit_string(im, "", 0, 0);
		zwp_input_method_v2_commit(im, done_count);
	} else if (strcmp(cmd, "key") == 0) {
		json_object *kc = NULL, *st = NULL;
		uint32_t keycode = 0, state = 1;
		if (json_object_object_get_ex(o, "keycode", &kc))
			keycode = (uint32_t)json_object_get_int(kc);
		if (json_object_object_get_ex(o, "state", &st))
			state = (uint32_t)json_object_get_int(st);
		if (vk)
			zwp_virtual_keyboard_v1_key(vk, 0, keycode, state);
	} else if (strcmp(cmd, "mods") == 0) {
		/* 显式设置修饰键状态（niri 不会自动从 keycode 推导，shift 需要这个） */
		json_object *d = NULL;
		uint32_t depressed = 0;
		if (json_object_object_get_ex(o, "depressed", &d))
			depressed = (uint32_t)json_object_get_int(d);
		if (vk)
			zwp_virtual_keyboard_v1_modifiers(vk, depressed, 0, 0, 0);
	} else if (strcmp(cmd, "ping") == 0) {
		notify("{\"event\":\"pong\"}");
	}
	json_object_put(o);
	json_tokener_free(tok);
}

int main(void)
{
	signal(SIGPIPE, SIG_IGN);

	display = wl_display_connect(NULL);
	if (!display) {
		fprintf(stderr, "[imbridge] cannot connect to Wayland\n");
		return 1;
	}
	fprintf(stderr, "[imbridge] connected\n");
	registry = wl_display_get_registry(display);
	wl_registry_add_listener(registry, &registry_listener, NULL);
	wl_display_roundtrip(display);
	fprintf(stderr, "[imbridge] globals: seat=%s im=%s vk=%s\n",
		seat ? "yes" : "no", im_manager ? "yes" : "no", vk_manager ? "yes" : "no");

	if (!seat || !im_manager || !vk_manager) {
		fprintf(stderr, "[imbridge] missing globals: seat=%p im=%p vk=%p\n",
			(void *)seat, (void *)im_manager, (void *)vk_manager);
		return 1;
	}

	im = zwp_input_method_manager_v2_get_input_method(im_manager, seat);
	zwp_input_method_v2_add_listener(im, &im_listener, NULL);
	vk = zwp_virtual_keyboard_manager_v1_create_virtual_keyboard(vk_manager, seat);
	upload_keymap();
	wl_display_flush(display);
	fprintf(stderr, "[imbridge] im+vk created, keymap uploaded\n");

	/* unix socket */
	const char *runtime = getenv("XDG_RUNTIME_DIR");
	snprintf(sock_path, sizeof sock_path, "%s/niri-tablet-imbridge.sock",
		 runtime ? runtime : "/tmp");
	unlink(sock_path);
	int srv = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
	struct sockaddr_un addr = { .sun_family = AF_UNIX };
	if (strlen(sock_path) >= sizeof addr.sun_path) {
		fprintf(stderr, "[imbridge] socket path too long: %s\n", sock_path);
		return 1;
	}
	memcpy(addr.sun_path, sock_path, strlen(sock_path) + 1);
	if (bind(srv, (struct sockaddr *)&addr, sizeof addr) < 0 || listen(srv, 4) < 0) {
		fprintf(stderr, "[imbridge] socket setup failed: %s\n", strerror(errno));
		return 1;
	}
	fprintf(stderr, "[imbridge] ready, socket: %s\n", sock_path);

	int wl_fd = wl_display_get_fd(display);

	/* 多客户端：键盘 UI、调试脚本、以后的手势守护可能同时连进来。
	 * 只认第一个连接会让后来的客户端被静默忽略。 */
	char *cbuf[MAX_CLIENTS] = { 0 };
	size_t clen[MAX_CLIENTS] = { 0 };
	int slot_of[MAX_CLIENTS];

	for (;;) {
		struct pollfd fds[1 + MAX_CLIENTS];
		int nfds = 0;
		fds[nfds].fd = wl_fd;
		fds[nfds++].events = POLLIN;
		fds[nfds].fd = srv;
		fds[nfds++].events = POLLIN;
		for (int i = 0; i < MAX_CLIENTS; i++) {
			slot_of[i] = nfds;
			if (clients[i] >= 0) {
				fds[nfds].fd = clients[i];
				fds[nfds].events = POLLIN;
				nfds++;
			}
		}

		int n = poll(fds, nfds, -1);
		if (n < 0) {
			if (errno == EINTR)
				continue;
			break;
		}

		if (fds[0].revents & POLLIN) {
			if (wl_display_dispatch(display) < 0) {
				fprintf(stderr, "[imbridge] display dispatch failed\n");
				break;
			}
		}

		if (fds[1].revents & POLLIN) {
			int fd = accept(srv, NULL, NULL);
			if (fd >= 0) {
				int slot = -1;
				for (int i = 0; i < MAX_CLIENTS; i++)
					if (clients[i] < 0) { slot = i; break; }
				if (slot < 0) {
					close(fd);
				} else {
					clients[slot] = fd;
					if (!cbuf[slot])
						cbuf[slot] = malloc(8192);
					clen[slot] = 0;
					fprintf(stderr, "[imbridge] UI connected (slot %d)%s\n",
						slot, im_active ? ", replaying activate" : "");
					if (im_active) {
						const char *msg = "{\"event\":\"activate\"}\n";
						if (write(fd, msg, strlen(msg)) < 0)
							fprintf(stderr, "[imbridge] replay write failed\n");
					}
				}
			}
		}

		for (int i = 0; i < MAX_CLIENTS; i++) {
			if (clients[i] < 0)
				continue;
			if (!(fds[slot_of[i]].revents & POLLIN))
				continue;
			ssize_t r = read(clients[i], cbuf[i] + clen[i], 8192 - 1 - clen[i]);
			if (r <= 0) {
				close(clients[i]);
				clients[i] = -1;
				clen[i] = 0;
				fprintf(stderr, "[imbridge] UI disconnected (slot %d)\n", i);
				continue;
			}
			clen[i] += (size_t)r;
			cbuf[i][clen[i]] = '\0';
			char *start = cbuf[i];
			char *nl;
			while ((nl = strchr(start, '\n')) != NULL) {
				*nl = '\0';
				handle_command(start);
				start = nl + 1;
			}
			size_t used = (size_t)(start - cbuf[i]);
			if (used > 0) {
				memmove(cbuf[i], start, clen[i] - used + 1);
				clen[i] -= used;
			} else {
				clen[i] = 0;
			}
			if (clen[i] >= 8191) {
				clen[i] = 0;
				cbuf[i][0] = '\0';
			}
		}

		wl_display_flush(display);
	}

	unlink(sock_path);
	return 0;
}
