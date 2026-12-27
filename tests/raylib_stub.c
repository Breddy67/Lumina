/* A fake raylib for golden tests: no window, no GPU. Every draw call is printed,
   input follows a fixed script, and the program stops after LUMINA_STUB_FRAMES
   frames (default 3), so a run's stdout is deterministic. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "raylib.h"

static int frame = 0, max_frames = 3, width = 800, height = 600;
static unsigned int seed = 1;

static void col(Color c) { printf("#%02x%02x%02x%02x", c.r, c.g, c.b, c.a); }
static void tag(const char *fn) { printf("  [%d] %s(", frame, fn); }

void InitWindow(int w, int h, const char *title) {
    const char *env = getenv("LUMINA_STUB_FRAMES");
    if (env) max_frames = atoi(env);
    width = w; height = h;
    printf("InitWindow(%d, %d, \"%s\")\n", w, h, title);
}
void CloseWindow(void) { printf("CloseWindow()\n"); }
bool IsWindowReady(void) { return true; }
bool WindowShouldClose(void) { return frame >= max_frames; }
void SetTargetFPS(int fps) { (void)fps; }
void SetTraceLogLevel(int level) { (void)level; }
void SetConfigFlags(unsigned int flags) { (void)flags; }
float GetFrameTime(void) { return 0.25f; }
int GetScreenWidth(void) { return width; }
int GetScreenHeight(void) { return height; }
int GetFPS(void) { return 60; }
void BeginDrawing(void) {}
void EndDrawing(void) { frame++; }
void BeginTextureMode(RenderTexture2D t) { (void)t; }
void EndTextureMode(void) { frame++; }

RenderTexture2D LoadRenderTexture(int w, int h) {
    RenderTexture2D t; memset(&t, 0, sizeof t);
    t.id = 1; t.texture.width = w; t.texture.height = h;
    return t;
}
void UnloadRenderTexture(RenderTexture2D t) { (void)t; }
Image LoadImageFromTexture(Texture2D t) {
    Image img; memset(&img, 0, sizeof img);
    img.width = t.width; img.height = t.height;
    img.data = calloc((size_t)t.width * t.height, 4);
    return img;
}
void UnloadImage(Image img) { free(img.data); }
Texture2D LoadTexture(const char *path) {
    Texture2D t; memset(&t, 0, sizeof t);
    t.id = 7; t.width = 16; t.height = 16;
    printf("LoadTexture(\"%s\")\n", path);
    return t;
}
void UnloadTexture(Texture2D t) { printf("UnloadTexture(%u)\n", t.id); }

void ClearBackground(Color c) { tag("ClearBackground"); col(c); printf(")\n"); }
void DrawCircleV(Vector2 p, float r, Color c) { tag("DrawCircleV"); printf("(%g, %g), %g, ", p.x, p.y, r); col(c); printf(")\n"); }
void DrawRectangleV(Vector2 p, Vector2 s, Color c) { tag("DrawRectangleV"); printf("(%g, %g), (%g, %g), ", p.x, p.y, s.x, s.y); col(c); printf(")\n"); }
void DrawLineEx(Vector2 a, Vector2 b, float t, Color c) { tag("DrawLineEx"); printf("(%g, %g), (%g, %g), %g, ", a.x, a.y, b.x, b.y, t); col(c); printf(")\n"); }
void DrawTriangle(Vector2 a, Vector2 b, Vector2 v, Color c) { tag("DrawTriangle"); printf("(%g, %g), (%g, %g), (%g, %g), ", a.x, a.y, b.x, b.y, v.x, v.y); col(c); printf(")\n"); }
void DrawCircleSector(Vector2 p, float r, float a0, float a1, int seg, Color c) { tag("DrawCircleSector"); printf("(%g, %g), %g, %g, %g, %d, ", p.x, p.y, r, a0, a1, seg); col(c); printf(")\n"); }
void DrawText(const char *s, int x, int y, int size, Color c) { tag("DrawText"); printf("\"%s\", %d, %d, %d, ", s, x, y, size); col(c); printf(")\n"); }
void DrawPixelV(Vector2 p, Color c) { tag("DrawPixelV"); printf("(%g, %g), ", p.x, p.y); col(c); printf(")\n"); }
void DrawTextureEx(Texture2D t, Vector2 p, float rot, float scale, Color c) { tag("DrawTextureEx"); printf("%u, (%g, %g), %g, %g, ", t.id, p.x, p.y, rot, scale); col(c); printf(")\n"); }

/* Input script: frame 1 presses the left mouse button and SPACE, frame 2 holds
   them (and scrolls), frame 3 releases them. 'A' is held on frames 0-1. */
static bool pressed(void) { return frame == 1; }
static bool down(void) { return frame == 1 || frame == 2; }
static bool released(void) { return frame == 3; }
bool IsKeyPressed(int k) { return k == KEY_SPACE && pressed(); }
bool IsKeyDown(int k) { return (k == KEY_SPACE && down()) || (k == KEY_A && frame <= 1); }
bool IsKeyReleased(int k) { return k == KEY_SPACE && released(); }
bool IsKeyUp(int k) { return !IsKeyDown(k); }
int GetCharPressed(void) { return frame == 1 ? 'x' : 0; }
bool IsMouseButtonPressed(int b) { return b == MOUSE_BUTTON_LEFT && pressed(); }
bool IsMouseButtonDown(int b) { return b == MOUSE_BUTTON_LEFT && down(); }
bool IsMouseButtonReleased(int b) { return b == MOUSE_BUTTON_LEFT && released(); }
int GetMouseX(void) { return 100 + 10 * frame; }
int GetMouseY(void) { return 50; }
Vector2 GetMousePosition(void) { return (Vector2){ (float)GetMouseX(), (float)GetMouseY() }; }
float GetMouseWheelMove(void) { return frame == 2 ? 1.0f : 0.0f; }
int GetRandomValue(int min, int max) {
    seed = seed * 1103515245u + 12345u;
    return min + (int)((seed >> 16) % (unsigned)(max - min + 1));
}
