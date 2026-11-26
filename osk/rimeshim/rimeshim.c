/*
 * rimeshim — 把 librime 包装成一个 JSON 行协议的 unix socket 服务。
 *
 * 键盘（osk/keyboard.py）通过 $XDG_RUNTIME_DIR/niri-tablet-rime.sock 发请求：
 *   {"cmd":"key","keysym":110}        按键（X11 keysym，比如 'n' = 110）
 *   {"cmd":"text","text":"nihao"}     便捷接口：把一串 ASCII 拆成按键
 *   {"cmd":"backspace"} / "space" / "enter" / "escape" / "reset"
 *   {"cmd":"select","index":2}        选第 index 个候选（从 0 开始）
 *   {"cmd":"option","name":"ascii_mode","value":1}
 *   {"cmd":"ping"} / "quit"
 *
 * 每次请求回一行 JSON：
 *   {"preedit":"ni hao","cursor":6,"candidates":["你好","拟好"],
 *    "highlighted":0,"committed":"你好","schema":"luna_pinyin_simp"}
 *
 * 编译：make（需要 librime、json-c 的头文件）
 */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#include <json-c/json.h>
#include <rime_api.h>

#define SOCK_NAME "niri-tablet-rime.sock"
#define MAX_CANDIDATES 10

static RimeApi *rime;
static RimeSessionId session;
static int client_fd = -1;

static void send_json(json_object *o)
{
	if (client_fd < 0) {
		json_object_put(o);
		return;
	}
	const char *s = json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN);
	size_t len = strlen(s);
	size_t off = 0;
	while (off < len) {
		ssize_t n = write(client_fd, s + off, len - off);
		if (n <= 0) {
			if (errno == EINTR)
				continue;
			break;
		}
		off += (size_t)n;
	}
	write(client_fd, "\n", 1);
	json_object_put(o);
}

/* 把当前上下文 + 可能的 commit 打包成响应 */
static void reply_state(void)
{
	json_object *o = json_object_new_object();

	RIME_STRUCT(RimeCommit, commit);
	if (rime->get_commit(session, &commit)) {
		json_object_object_add(o, "committed", json_object_new_string(commit.text ? commit.text : ""));
		rime->free_commit(&commit);
	}

	RIME_STRUCT(RimeContext, ctx);
	if (rime->get_context(session, &ctx)) {
		const char *preedit = ctx.composition.preedit ? ctx.composition.preedit : "";
		json_object_object_add(o, "preedit", json_object_new_string(preedit));
		json_object_object_add(o, "cursor", json_object_new_int(ctx.composition.cursor_pos));

		json_object *cands = json_object_new_array();
		int n = ctx.menu.num_candidates;
		if (n > MAX_CANDIDATES)
			n = MAX_CANDIDATES;
		for (int i = 0; i < n; i++) {
			const char *t = ctx.menu.candidates[i].text;
			if (t)
				json_object_array_add(cands, json_object_new_string(t));
		}
		json_object_object_add(o, "candidates", cands);
		json_object_object_add(o, "highlighted", json_object_new_int(ctx.menu.highlighted_candidate_index));
		rime->free_context(&ctx);
	} else {
		json_object_object_add(o, "preedit", json_object_new_string(""));
		json_object_object_add(o, "cursor", json_object_new_int(0));
		json_object_object_add(o, "candidates", json_object_new_array());
	}

	char schema[128] = {0};
	if (rime->get_current_schema(session, schema, sizeof(schema)) && schema[0])
		json_object_object_add(o, "schema", json_object_new_string(schema));
	send_json(o);
}

static void process_keysym(long keysym, long mask)
{
	if (!keysym)
		return;
	rime->process_key(session, (uint32_t)keysym, (uint32_t)mask);
	reply_state();
}

static void cmd_key(json_object *o)
{
	json_object *v = NULL;
	if (!json_object_object_get_ex(o, "keysym", &v))
		return;
	long ks = json_object_get_int(v);
	json_object *m = NULL;
	long mask = 0;
	if (json_object_object_get_ex(o, "mask", &m))
		mask = json_object_get_int(m);
	process_keysym(ks, mask);
}

static void cmd_text(json_object *o)
{
	json_object *v = NULL;
	if (!json_object_object_get_ex(o, "text", &v))
		return;
	const char *t = json_object_get_string(v);
	for (const char *p = t; p && *p; p++) {
		unsigned char c = (unsigned char)*p;
		/* ASCII 可打印字符直接当 keysym 用；中文等则忽略（键盘只发拼音） */
		if (c >= 0x20 && c < 0x7f)
			rime->process_key(session, (uint32_t)c, 0);
	}
	reply_state();
}

static void cmd_select(json_object *o)
{
	json_object *v = NULL;
	int idx = 0;
	if (json_object_object_get_ex(o, "index", &v))
		idx = json_object_get_int(v);
	rime->select_candidate(session, (size_t)idx);
	reply_state();
}

static void cmd_option(json_object *o)
{
	json_object *nv = NULL, *vv = NULL;
	if (!json_object_object_get_ex(o, "name", &nv))
		return;
	const char *name = json_object_get_string(nv);
	int value = 1;
	if (json_object_object_get_ex(o, "value", &vv))
		value = json_object_get_int(vv);
	rime->set_option(session, name, (Bool)value);
	reply_state();
}

/* 处理一行请求，返回 0 表示要退出 */
static int handle_line(const char *line)
{
	json_object *o = json_tokener_parse(line);
	if (!o)
		return 1;
	json_object *cv = NULL;
	const char *cmd = NULL;
	if (json_object_object_get_ex(o, "cmd", &cv))
		cmd = json_object_get_string(cv);

	int keep = 1;
	if (!cmd) {
		reply_state();
	} else if (strcmp(cmd, "key") == 0) {
		cmd_key(o);
	} else if (strcmp(cmd, "text") == 0) {
		cmd_text(o);
	} else if (strcmp(cmd, "backspace") == 0) {
		process_keysym(0xff08, 0); /* XK_BackSpace */
	} else if (strcmp(cmd, "space") == 0) {
		process_keysym(0x20, 0);
	} else if (strcmp(cmd, "enter") == 0) {
		process_keysym(0xff0d, 0); /* XK_Return */
	} else if (strcmp(cmd, "escape") == 0) {
		process_keysym(0xff1b, 0);
	} else if (strcmp(cmd, "select") == 0) {
		cmd_select(o);
	} else if (strcmp(cmd, "option") == 0) {
		cmd_option(o);
	} else if (strcmp(cmd, "reset") == 0) {
		rime->clear_composition(session);
		reply_state();
	} else if (strcmp(cmd, "ping") == 0) {
		json_object *r = json_object_new_object();
		json_object_object_add(r, "pong", json_object_new_int(1));
		send_json(r);
	} else if (strcmp(cmd, "quit") == 0) {
		keep = 0;
	} else {
		reply_state();
	}
	json_object_put(o);
	return keep;
}

int main(void)
{
	signal(SIGPIPE, SIG_IGN);

	const char *runtime = getenv("XDG_RUNTIME_DIR");
	if (!runtime)
		runtime = "/tmp";
	const char *home = getenv("HOME");
	char user_dir[512];
	snprintf(user_dir, sizeof(user_dir), "%s/.local/share/niri-tablet/rime", home ? home : "/tmp");

	rime = rime_get_api();

	RIME_STRUCT(RimeTraits, traits);
	traits.shared_data_dir = "/usr/share/rime-data";
	traits.user_data_dir = user_dir;
	traits.distribution_name = "NiriTablet";
	traits.distribution_code_name = "niri-tablet";
	traits.distribution_version = "0.1";
	traits.app_name = "rime.niri-tablet";
	rime->setup(&traits);

	mkdir(user_dir, 0755);
	rime->initialize(&traits);

	/* 首次运行要编译词典，这里同步等它完成（设备上约 10–30 秒） */
	fprintf(stderr, "[rimeshim] deploying (may take a while on first run)...\n");
	rime->start_maintenance(False);
	rime->join_maintenance_thread();

	session = rime->create_session();
	if (!session) {
		fprintf(stderr, "[rimeshim] create_session failed\n");
		return 1;
	}
	if (!rime->select_schema(session, "luna_pinyin_simp"))
		fprintf(stderr, "[rimeshim] warn: select_schema luna_pinyin_simp failed\n");
	else
		fprintf(stderr, "[rimeshim] schema: luna_pinyin_simp\n");

	char path[600];
	snprintf(path, sizeof(path), "%s/%s", runtime, SOCK_NAME);
	unlink(path);
	int lfd = socket(AF_UNIX, SOCK_STREAM, 0);
	struct sockaddr_un addr = { .sun_family = AF_UNIX };
	strncpy(addr.sun_path, path, sizeof(addr.sun_path) - 1);
	if (bind(lfd, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
		perror("bind");
		return 1;
	}
	listen(lfd, 4);
	fprintf(stderr, "[rimeshim] listening on %s\n", path);

	char buf[8192];
	size_t blen = 0;

	for (;;) {
		struct pollfd fds[2];
		nfds_t nf = 1;
		fds[0].fd = lfd;
		fds[0].events = POLLIN;
		if (client_fd >= 0) {
			fds[1].fd = client_fd;
			fds[1].events = POLLIN;
			nf = 2;
		}

		int rc = poll(fds, nf, -1);
		if (rc < 0) {
			if (errno == EINTR)
				continue;
			break;
		}

		if (nf == 2 && (fds[1].revents & (POLLIN | POLLHUP | POLLERR))) {
			ssize_t n = read(client_fd, buf + blen, sizeof(buf) - blen - 1);
			if (n <= 0) {
				close(client_fd);
				client_fd = -1;
				blen = 0;
			} else {
				blen += (size_t)n;
				buf[blen] = 0;
				char *start = buf;
				char *nl;
				while ((nl = strchr(start, '\n')) != NULL) {
					*nl = 0;
					if (*start)
						if (!handle_line(start))
							goto done;
					start = nl + 1;
				}
				blen = strlen(start);
				memmove(buf, start, blen + 1);
			}
		}

		if (fds[0].revents & POLLIN) {
			int c = accept(lfd, NULL, NULL);
			if (c >= 0) {
				if (client_fd >= 0)
					close(client_fd);
				client_fd = c;
				blen = 0;
			}
		}
	}

done:
	if (client_fd >= 0)
		close(client_fd);
	close(lfd);
	unlink(path);
	rime->destroy_session(session);
	rime->finalize();
	return 0;
}
