/* ---- Lumina runtime (pasted into every generated program) ---- */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <ctype.h>
#define RAYMATH_STATIC_INLINE
#include "raylib.h"
#include "raymath.h"

#ifdef _WIN32
#define popen _popen
#define pclose _pclose
#endif

static float rt_time = 0.0f;
static float rt_dt = 0.0f;

static void rt_oom(void) { fprintf(stderr, "lumina: out of memory\n"); exit(1); }

/* Arrays and strings made while a frame runs are freed when the frame ends.
   Arrays stored in top-level lets are made with rt_persist set and live forever. */
typedef struct { void *p; bool is_vec; } rt_owned;
static rt_owned *rt_arena;
static int rt_arena_n, rt_arena_cap;
static bool rt_persist = false;

typedef struct { void *data; int size, cap, elem; } rt_vec;

static inline void rt_track(void *p, bool is_vec) {
    if (rt_persist) return;
    if (rt_arena_n == rt_arena_cap) {
        rt_arena_cap = rt_arena_cap ? rt_arena_cap * 2 : 64;
        rt_arena = realloc(rt_arena, (size_t)rt_arena_cap * sizeof *rt_arena);
        if (!rt_arena) rt_oom();
    }
    rt_arena[rt_arena_n++] = (rt_owned){ p, is_vec };
}

static inline void rt_free_frame(void) {
    for (int i = 0; i < rt_arena_n; i++) {
        if (rt_arena[i].is_vec) free(((rt_vec *)rt_arena[i].p)->data);
        free(rt_arena[i].p);
    }
    rt_arena_n = 0;
}

static inline rt_vec *rt_vec_from(int elem, int n, const void *items) {
    rt_vec *v = malloc(sizeof *v);
    if (!v) rt_oom();
    v->elem = elem;
    v->size = n;
    v->cap = n > 4 ? n : 4;
    v->data = malloc((size_t)v->cap * (size_t)elem);
    if (!v->data) rt_oom();
    if (n) memcpy(v->data, items, (size_t)n * (size_t)elem);
    rt_track(v, true);
    return v;
}

static inline void *rt_vec_slot(rt_vec *v) {
    if (v->size == v->cap) {
        v->cap *= 2;
        v->data = realloc(v->data, (size_t)v->cap * (size_t)v->elem);
        if (!v->data) rt_oom();
    }
    return (char *)v->data + (size_t)v->elem * (size_t)v->size++;
}

static inline void *rt_at(rt_vec *v, float index, int line) {
    int i = (int)index;
    if (i < 0 || i >= v->size) {
        fprintf(stderr, "lumina: index %d is out of range (array size %d) on line %d\n", i, v->size, line);
        exit(1);
    }
    return (char *)v->data + (size_t)v->elem * (size_t)i;
}

static inline void rt_push_f(rt_vec *v, float x) { *(float *)rt_vec_slot(v) = x; }
static inline void rt_push_v2(rt_vec *v, Vector2 x) { *(Vector2 *)rt_vec_slot(v) = x; }
static inline void rt_push_v3(rt_vec *v, Vector3 x) { *(Vector3 *)rt_vec_slot(v) = x; }

static inline rt_vec *rt_range(float from, float to) {
    rt_vec *v = rt_vec_from(sizeof(float), 0, NULL);
    for (float x = from; x < to; x += 1.0f) rt_push_f(v, x);
    return v;
}

/* Strings: str() results belong to the frame; top-level Str variables own a copy. */
static inline const char *rt_str(float f) {
    char *buf = malloc(32);
    if (!buf) rt_oom();
    snprintf(buf, 32, "%g", f);
    rt_track(buf, false);
    return buf;
}

static inline const char *rt_strdup(const char *s) {
    size_t n = strlen(s) + 1;
    char *copy = malloc(n);
    if (!copy) rt_oom();
    memcpy(copy, s, n);
    return copy;
}

static inline void rt_set_str(const char **dst, const char *s) {
    const char *copy = rt_strdup(s);
    free((void *)*dst);
    *dst = copy;
}

static inline bool rt_color_eq(Color a, Color b) {
    return a.r == b.r && a.g == b.g && a.b == b.b && a.a == b.a;
}

/* print helpers */
static inline void rt_print_num(float x) { printf("%g", x); }
static inline void rt_print_bool(bool b) { fputs(b ? "true" : "false", stdout); }
static inline void rt_print_str(const char *s) { fputs(s, stdout); }
static inline void rt_print_color(Color c) { printf("#%02x%02x%02x%02x", c.r, c.g, c.b, c.a); }
static inline void rt_print_v2(Vector2 v) { printf("(%g, %g)", v.x, v.y); }
static inline void rt_print_v3(Vector3 v) { printf("(%g, %g, %g)", v.x, v.y, v.z); }
static inline void rt_print_array(rt_vec *v) {
    putchar('[');
    for (int i = 0; i < v->size; i++) {
        if (i) fputs(", ", stdout);
        if (v->elem == sizeof(float)) rt_print_num(((float *)v->data)[i]);
        else if (v->elem == sizeof(Vector2)) rt_print_v2(((Vector2 *)v->data)[i]);
        else rt_print_v3(((Vector3 *)v->data)[i]);
    }
    putchar(']');
}

/* input and drawing helpers */
static inline int rt_key(const char *name) {
    static const struct { const char *name; int key; } keys[] = {
        { "space", KEY_SPACE }, { "enter", KEY_ENTER }, { "escape", KEY_ESCAPE }, { "tab", KEY_TAB },
        { "backspace", KEY_BACKSPACE }, { "left", KEY_LEFT }, { "right", KEY_RIGHT }, { "up", KEY_UP },
        { "down", KEY_DOWN }, { "shift", KEY_LEFT_SHIFT }, { "control", KEY_LEFT_CONTROL },
        { "alt", KEY_LEFT_ALT },
    };
    char low[16];
    size_t n = strlen(name);
    if (n == 0 || n >= sizeof low) return KEY_NULL;
    for (size_t i = 0; i <= n; i++) low[i] = (char)tolower((unsigned char)name[i]);
    if (n == 1 && low[0] >= 'a' && low[0] <= 'z') return KEY_A + (low[0] - 'a');
    if (n == 1 && low[0] >= '0' && low[0] <= '9') return KEY_ZERO + (low[0] - '0');
    for (size_t i = 0; i < sizeof keys / sizeof keys[0]; i++)
        if (strcmp(low, keys[i].name) == 0) return keys[i].key;
    return KEY_NULL;
}

static inline float rt_random01(void) { return (float)GetRandomValue(0, 999999) / 1000000.0f; }

/* raylib culls triangles whose vertices are not counter-clockwise, and render
   textures flip the winding, so draw both orders: exactly one survives culling. */
static inline void rt_triangle(Vector2 a, Vector2 b, Vector2 c, Color col) {
    DrawTriangle(a, b, c, col);
    DrawTriangle(a, c, b, col);
}

static inline void rt_text(const char *s, Vector2 pos, float size, Color col) {
    DrawText(s, (int)pos.x, (int)pos.y, (int)size, col);
}

static inline Texture2D rt_load_texture(const char *path) {
    Texture2D t = LoadTexture(path);
    if (t.id == 0) {
        fprintf(stderr, "lumina: could not load texture '%s'\n", path);
        exit(1);
    }
    return t;
}

/* 2D Perlin noise in about [-1, 1] */
static int rt_perm[512];
static bool rt_noise_ready = false;
static inline void rt_noise_init(void) {
    int p[256];
    for (int i = 0; i < 256; i++) p[i] = i;
    unsigned int s = 12345;
    for (int i = 255; i > 0; i--) {
        s = s * 1664525u + 1013904223u;
        int j = (int)((s >> 16) % (unsigned)(i + 1));
        int t = p[i]; p[i] = p[j]; p[j] = t;
    }
    for (int i = 0; i < 512; i++) rt_perm[i] = p[i & 255];
    rt_noise_ready = true;
}
static inline float rt_fade(float t) { return t * t * t * (t * (t * 6 - 15) + 10); }
static inline float rt_grad(int h, float x, float y) {
    switch (h & 3) { case 0: return x + y; case 1: return -x + y; case 2: return x - y; default: return -x - y; }
}
static inline float rt_noise2(float x, float y) {
    if (!rt_noise_ready) rt_noise_init();
    int xi = (int)floorf(x) & 255, yi = (int)floorf(y) & 255;
    float xf = x - floorf(x), yf = y - floorf(y);
    float u = rt_fade(xf), v = rt_fade(yf);
    int aa = rt_perm[rt_perm[xi] + yi], ab = rt_perm[rt_perm[xi] + yi + 1];
    int ba = rt_perm[rt_perm[xi + 1] + yi], bb = rt_perm[rt_perm[xi + 1] + yi + 1];
    return Lerp(Lerp(rt_grad(aa, xf, yf), rt_grad(ba, xf - 1, yf), u),
                Lerp(rt_grad(ab, xf, yf - 1), rt_grad(bb, xf - 1, yf - 1), u), v);
}
/* ---- end of runtime ---- */
