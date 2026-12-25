/* Night light: the picture of every display in the colour of a warmer lamp.
 *
 * It goes there in many small steps and comes back the same way. Graphics cards take new colours at once, in the middle of drawing a
 * picture; a part of one picture then has the old colours and a part the new ones, and that shows as a line across the screen. So no step
 * may be large enough to be seen: the way takes as long as it needs for that, a small change a moment and a large one some seconds.
 *
 *     ashref-night FILE      FILE holds the temperature in kelvin, and "end" after it to go there and end. SIGHUP reads it again; SIGTERM,
 *                            which is how a session closes, goes back to daylight quickly and ends. */
#define _GNU_SOURCE
#include <errno.h>
#include <math.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "wlr-gamma-control-unstable-v1-client-protocol.h"

#define DAY 6500.0
#define STEP 16                 /* milliseconds between two steps */
#define SEEN 0.0016             /* the most a colour may change in one step: less than half of one of the 255 levels of a screen */
#define LEAST 250.0             /* milliseconds a change takes at least */
#define HURRY 700.0             /* milliseconds back to daylight when the session closes */

struct output {
    struct wl_output *wl;
    struct zwlr_gamma_control_v1 *control;
    uint32_t name, size;
    struct output *next;
};

static struct wl_display *display;
static struct zwlr_gamma_control_manager_v1 *manager;
static struct output *outputs;
static volatile sig_atomic_t leave, again;
static double now_k = DAY, from_k = DAY, to_k = DAY, begun = -1, way = LEAST;

static double clock_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

/* The colour of a black body, after Tanner Helland's fit, with daylight as pure white */
static void raw(double k, double c[3]) {
    double t = k / 100;
    c[0] = t <= 66 ? 255 : 329.698727446 * pow(t - 60, -0.1332047592);
    c[1] = t <= 66 ? 99.4708025861 * log(t) - 161.1195681661 : 288.1221695283 * pow(t - 60, -0.0755148492);
    c[2] = t >= 66 ? 255 : t <= 19 ? 0 : 138.5177312231 * log(t - 10) - 305.0447927307;
}

static void white(double k, double c[3]) {
    double day[3];
    raw(DAY, day);
    raw(k, c);
    for (int i = 0; i < 3; i++) {
        c[i] = c[i] / day[i];
        c[i] = c[i] < 0 ? 0 : c[i] > 1 ? 1 : c[i];
    }
}

static void paint(struct output *o) {
    if (!o->control || o->size < 2) return;
    size_t bytes = (size_t)o->size * 3 * sizeof(uint16_t);
    int fd = memfd_create("ashref-night", MFD_CLOEXEC);
    if (fd < 0) return;
    uint16_t *table = ftruncate(fd, bytes) ? MAP_FAILED : mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (table != MAP_FAILED) {
        double c[3];
        white(now_k, c);
        for (int i = 0; i < 3; i++)
            for (uint32_t n = 0; n < o->size; n++)
                table[i * o->size + n] = (uint16_t)lround(65535.0 * n / (o->size - 1) * c[i]);
        munmap(table, bytes);
        zwlr_gamma_control_v1_set_gamma(o->control, fd);
    }
    close(fd);
}

static void paint_all(void) {
    for (struct output *o = outputs; o; o = o->next) paint(o);
}

static void on_size(void *data, struct zwlr_gamma_control_v1 *c, uint32_t size) {
    (void)c;
    struct output *o = data;
    o->size = size;
    if (now_k != DAY) paint(o);          /* a display that is plugged in later is warm at once */
}

static void on_failed(void *data, struct zwlr_gamma_control_v1 *c) {
    struct output *o = data;
    fprintf(stderr, "a display has no colour control, or another program holds it\n");
    zwlr_gamma_control_v1_destroy(c);
    o->control = NULL;
}

static const struct zwlr_gamma_control_v1_listener control_events = {on_size, on_failed};

static void take(struct output *o) {
    if (manager && !o->control) {
        o->control = zwlr_gamma_control_manager_v1_get_gamma_control(manager, o->wl);
        zwlr_gamma_control_v1_add_listener(o->control, &control_events, o);
    }
}

static void on_global(void *data, struct wl_registry *r, uint32_t name, const char *kind, uint32_t version) {
    (void)data; (void)version;
    if (!strcmp(kind, wl_output_interface.name)) {
        struct output *o = calloc(1, sizeof *o);
        if (!o) return;
        o->wl = wl_registry_bind(r, name, &wl_output_interface, 1);
        o->name = name;
        o->next = outputs;
        outputs = o;
        take(o);
    } else if (!strcmp(kind, zwlr_gamma_control_manager_v1_interface.name)) {
        manager = wl_registry_bind(r, name, &zwlr_gamma_control_manager_v1_interface, 1);
        for (struct output *o = outputs; o; o = o->next) take(o);
    }
}

static void on_gone(void *data, struct wl_registry *r, uint32_t name) {
    (void)data; (void)r;
    for (struct output **p = &outputs; *p; p = &(*p)->next)
        if ((*p)->name == name) {
            struct output *o = *p;
            *p = o->next;
            if (o->control) zwlr_gamma_control_v1_destroy(o->control);
            wl_output_destroy(o->wl);
            free(o);
            return;
        }
}

static const struct wl_registry_listener registry_events = {on_global, on_gone};

static void on_signal(int s) { if (s == SIGHUP) again = 1; else leave = 1; }

static double wanted(const char *path, int *end) {
    double k = 4000;
    char word[8] = "";
    FILE *f = fopen(path, "r");
    if (f) {
        if (fscanf(f, "%lf %7s", &k, word) < 1) k = 4000;
        fclose(f);
    }
    *end = !strcmp(word, "end");
    return k < 1500 ? 1500 : k > DAY ? DAY : k;
}

/* The most any of the three colours changes between two temperatures */
static double apart(double a, double b) {
    double x[3], y[3], most = 0;
    white(a, x);
    white(b, y);
    for (int i = 0; i < 3; i++) most = fmax(most, fabs(x[i] - y[i]));
    return most;
}

static double along(double at) {
    double ease = at * at * (3 - 2 * at);
    return 1 / ((1 - ease) / from_k + ease / to_k);          /* evenly for the eye, which goes by one through the temperature */
}

static void go(double k) {
    double steepest = 0;
    from_k = now_k; to_k = k; begun = clock_ms();
    for (int i = 0; i < 64; i++) steepest = fmax(steepest, apart(along(i / 64.0), along((i + 1) / 64.0)) * 64);
    way = fmax(LEAST, steepest / SEEN * STEP);
}

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: ashref-night FILE\n"); return 2; }
    struct sigaction act = {.sa_handler = on_signal};
    sigset_t held, usual;               /* signals arrive only while the program waits: none is missed, and it need not wake up to look */
    sigemptyset(&held);
    sigaddset(&held, SIGTERM); sigaddset(&held, SIGINT); sigaddset(&held, SIGHUP);
    sigprocmask(SIG_BLOCK, &held, &usual);
    sigaction(SIGTERM, &act, NULL);
    sigaction(SIGINT, &act, NULL);
    sigaction(SIGHUP, &act, NULL);
    display = wl_display_connect(NULL);
    if (!display) { fprintf(stderr, "no Wayland display\n"); return 1; }
    wl_registry_add_listener(wl_display_get_registry(display), &registry_events, NULL);
    if (wl_display_roundtrip(display) < 0) return 1;
    if (!manager) { fprintf(stderr, "the compositor offers no colour control\n"); return 1; }
    if (wl_display_roundtrip(display) < 0) return 1;            /* the sizes of the tables */
    int ending = 0, closing = 0;
    go(wanted(argv[1], &ending));
    struct pollfd p = {.fd = wl_display_get_fd(display), .events = POLLIN};
    for (;;) {
        if (again) { again = 0; if (!closing) go(wanted(argv[1], &ending)); }
        if (leave && !closing) { ending = closing = 1; go(DAY); way = fmin(way, HURRY); }
        if (begun >= 0) {
            double at = (clock_ms() - begun) / way;
            if (at > 1) at = 1;
            now_k = along(at);
            if (at >= 1) { now_k = to_k; begun = -1; }
            paint_all();
        } else if (ending) {
            wl_display_roundtrip(display);
            return 0;
        }
        while (wl_display_prepare_read(display)) wl_display_dispatch_pending(display);
        if (wl_display_flush(display) < 0 && errno != EAGAIN) { wl_display_cancel_read(display); return 1; }
        struct timespec step = {.tv_nsec = STEP * 1000000L}, none = {0};
        int n = ppoll(&p, 1, begun >= 0 ? &step : ending ? &none : NULL, &usual);
        if (n > 0 && p.revents) {
            if (wl_display_read_events(display) < 0) return 1;
        } else {
            wl_display_cancel_read(display);
        }
        if (wl_display_dispatch_pending(display) < 0) return 1;       /* the session is over */
    }
}
