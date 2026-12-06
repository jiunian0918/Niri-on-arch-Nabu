// 底层探针：直接看 niri 通过 zwp_tablet_manager_v2 发给我们什么
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <poll.h>
#include <wayland-client.h>
#include "tablet-client-protocol.h"

static struct zwp_tablet_manager_v2 *mgr;
static struct zwp_tablet_seat_v2 *tseat;
static struct wl_seat *seat;
static int n_tool = 0;

static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}
static double t0;

static void tool_type(void *d, struct zwp_tablet_tool_v2 *t, uint32_t type) {
    printf("%8.1f TOOL_TYPE %u (1=pen)\n", now_ms() - t0, type); fflush(stdout);
}
static void tool_hardware_serial(void *d, struct zwp_tablet_tool_v2 *t, uint32_t hi, uint32_t lo) {}
static void tool_hardware_id_wacom(void *d, struct zwp_tablet_tool_v2 *t, uint32_t hi, uint32_t lo) {}
static void tool_capability(void *d, struct zwp_tablet_tool_v2 *t, uint32_t cap) {
    printf("%8.1f CAP %u\n", now_ms() - t0, cap); fflush(stdout);
}
static void tool_done(void *d, struct zwp_tablet_tool_v2 *t) {
    printf("%8.1f TOOL_DONE\n", now_ms() - t0); fflush(stdout);
}
static void tool_removed(void *d, struct zwp_tablet_tool_v2 *t) {
    printf("%8.1f TOOL_REMOVED\n", now_ms() - t0); fflush(stdout);
    zwp_tablet_tool_v2_destroy(t);
}
static void tool_proximity_in(void *d, struct zwp_tablet_tool_v2 *t, uint32_t serial,
                              struct zwp_tablet_v2 *tablet, struct wl_surface *surface) {
    printf("%8.1f PROXIMITY_IN surface=%p\n", now_ms() - t0, (void *)surface); fflush(stdout);
}
static void tool_proximity_out(void *d, struct zwp_tablet_tool_v2 *t) {
    printf("%8.1f PROXIMITY_OUT\n", now_ms() - t0); fflush(stdout);
}
static void tool_down(void *d, struct zwp_tablet_tool_v2 *t, uint32_t serial) {
    printf("%8.1f DOWN\n", now_ms() - t0); fflush(stdout);
}
static void tool_up(void *d, struct zwp_tablet_tool_v2 *t) {
    printf("%8.1f UP\n", now_ms() - t0); fflush(stdout);
}
static void tool_motion(void *d, struct zwp_tablet_tool_v2 *t, wl_fixed_t x, wl_fixed_t y) {
    printf("%8.1f MOTION x=%.1f y=%.1f\n", now_ms() - t0, wl_fixed_to_double(x), wl_fixed_to_double(y));
    fflush(stdout);
}
static void tool_pressure(void *d, struct zwp_tablet_tool_v2 *t, uint32_t p) {
    printf("%8.1f PRESSURE %u\n", now_ms() - t0, p); fflush(stdout);
}
static void tool_distance(void *d, struct zwp_tablet_tool_v2 *t, uint32_t v) {
    printf("%8.1f DISTANCE %u\n", now_ms() - t0, v); fflush(stdout);
}
static void tool_tilt(void *d, struct zwp_tablet_tool_v2 *t, wl_fixed_t x, wl_fixed_t y) {
    printf("%8.1f TILT %.1f %.1f\n", now_ms() - t0, wl_fixed_to_double(x), wl_fixed_to_double(y)); fflush(stdout);
}
static void tool_rotation(void *d, struct zwp_tablet_tool_v2 *t, wl_fixed_t v) {}
static void tool_slider(void *d, struct zwp_tablet_tool_v2 *t, int32_t v) {}
static void tool_wheel(void *d, struct zwp_tablet_tool_v2 *t, wl_fixed_t deg, int32_t clicks) {}
static void tool_button(void *d, struct zwp_tablet_tool_v2 *t, uint32_t serial, uint32_t b, uint32_t state) {
    printf("%8.1f BUTTON %u state=%u\n", now_ms() - t0, b, state); fflush(stdout);
}
static void tool_frame(void *d, struct zwp_tablet_tool_v2 *t, uint32_t ms) {
    /* 太吵，不打印 */ }

static const struct zwp_tablet_tool_v2_listener tool_listener = {
    .type = tool_type, .hardware_serial = tool_hardware_serial,
    .hardware_id_wacom = tool_hardware_id_wacom, .capability = tool_capability,
    .done = tool_done, .removed = tool_removed, .proximity_in = tool_proximity_in,
    .proximity_out = tool_proximity_out, .down = tool_down, .up = tool_up,
    .motion = tool_motion, .pressure = tool_pressure, .distance = tool_distance,
    .tilt = tool_tilt, .rotation = tool_rotation, .slider = tool_slider,
    .wheel = tool_wheel, .button = tool_button, .frame = tool_frame,
};

static void seat_tool_added(void *d, struct zwp_tablet_seat_v2 *s, struct zwp_tablet_tool_v2 *tool) {
    printf("%8.1f TOOL_ADDED #%d\n", now_ms() - t0, ++n_tool); fflush(stdout);
    zwp_tablet_tool_v2_add_listener(tool, &tool_listener, NULL);
}
static void seat_tablet_added(void *d, struct zwp_tablet_seat_v2 *s, struct zwp_tablet_v2 *tb) {
    printf("%8.1f TABLET_ADDED\n", now_ms() - t0); fflush(stdout);
}
static const struct zwp_tablet_seat_v2_listener seat_listener = {
    .tablet_added = seat_tablet_added, .tool_added = seat_tool_added,
};

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    if (!strcmp(iface, "wl_seat") && !seat) {
        seat = wl_registry_bind(r, name, &wl_seat_interface, 7);
        printf("bound seat\n"); fflush(stdout);
    }
    if (!strcmp(iface, "zwp_tablet_manager_v2")) {
        mgr = wl_registry_bind(r, name, &zwp_tablet_manager_v2_interface, 1);
        printf("bound tablet manager\n"); fflush(stdout);
    }
}

int main(int argc, char **argv) {
    int seconds = argc > 1 ? atoi(argv[1]) : 40;
    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) { fprintf(stderr, "no display\n"); return 1; }
    struct wl_registry *reg = wl_display_get_registry(dpy);
    wl_registry_add_listener(reg, &(struct wl_registry_listener){.global = reg_global}, NULL);
    wl_display_roundtrip(dpy);

    if (mgr && seat) {
        tseat = zwp_tablet_manager_v2_get_tablet_seat(mgr, seat);
        zwp_tablet_seat_v2_add_listener(tseat, &seat_listener, NULL);
        printf("tablet seat ready\n"); fflush(stdout);
    } else {
        printf("missing mgr/seat (%p %p)\n", (void *)mgr, (void *)seat); fflush(stdout);
    }
    t0 = now_ms();
    printf("watching for %ds\n", seconds); fflush(stdout);

    struct timespec start; clock_gettime(CLOCK_MONOTONIC, &start);
    while (now_ms() - t0 < seconds * 1000.0) {
        wl_display_dispatch_pending(dpy);
        wl_display_flush(dpy);
        struct pollfd pfd = {.fd = wl_display_get_fd(dpy), .events = POLLIN};
        if (poll(&pfd, 1, 100) > 0) wl_display_dispatch(dpy);
    }
    return 0;
}
