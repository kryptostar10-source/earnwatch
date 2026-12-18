/* EarnWatch-Hintergründe: kleine 3D-Szenen (Raymarching von Distanzfeldern), eigene Werke.
   gcc -O3 -march=native -ffast-math -fopenmp tools/render3d.c -o render3d -lm
   ./render3d <szene 1..8> <breite> <hoehe> <aa> > bild.ppm                                    */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { float x, y, z; } v3;
static inline v3 V(float x, float y, float z) { v3 r = {x, y, z}; return r; }
static inline v3 add(v3 a, v3 b) { return V(a.x + b.x, a.y + b.y, a.z + b.z); }
static inline v3 sub(v3 a, v3 b) { return V(a.x - b.x, a.y - b.y, a.z - b.z); }
static inline v3 mul(v3 a, float s) { return V(a.x * s, a.y * s, a.z * s); }
static inline v3 hmul(v3 a, v3 b) { return V(a.x * b.x, a.y * b.y, a.z * b.z); }
static inline float dot(v3 a, v3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline float len(v3 a) { return sqrtf(dot(a, a)); }
static inline v3 norm(v3 a) { return mul(a, 1.0f / len(a)); }
static inline v3 mix3(v3 a, v3 b, float t) { return add(mul(a, 1 - t), mul(b, t)); }
static inline float clampf(float x, float a, float b) { return x < a ? a : x > b ? b : x; }
static inline float mixf(float a, float b, float t) { return a + (b - a) * t; }
static inline v3 rx(v3 p, float a) { float c = cosf(a), s = sinf(a); return V(p.x, c * p.y - s * p.z, s * p.y + c * p.z); }
static inline v3 ry(v3 p, float a) { float c = cosf(a), s = sinf(a); return V(c * p.x + s * p.z, p.y, -s * p.x + c * p.z); }
static inline v3 rz(v3 p, float a) { float c = cosf(a), s = sinf(a); return V(c * p.x - s * p.y, s * p.x + c * p.y, p.z); }
static inline v3 hexc(unsigned h) { return V(((h >> 16) & 255) / 255.f, ((h >> 8) & 255) / 255.f, (h & 255) / 255.f); }
static inline v3 lin(v3 c) { return V(powf(c.x, 2.2f), powf(c.y, 2.2f), powf(c.z, 2.2f)); }
/* Kosinus-Farbverlauf (sanfte, schillernde Farben) */
static inline v3 pal(float t, v3 a, v3 b, v3 c, v3 d) {
  return V(a.x + b.x * cosf(6.2831f * (c.x * t + d.x)), a.y + b.y * cosf(6.2831f * (c.y * t + d.y)),
           a.z + b.z * cosf(6.2831f * (c.z * t + d.z)));
}
static inline float smin(float a, float b, float k) { float h = clampf(0.5f + 0.5f * (b - a) / k, 0, 1); return mixf(b, a, h) - k * h * (1 - h); }
static float sph(v3 p, v3 c, float r) { return len(sub(p, c)) - r; }
static float torus(v3 p, float R, float r) { float q = sqrtf(p.x * p.x + p.z * p.z) - R; return sqrtf(q * q + p.y * p.y) - r; }
static float rbox(v3 p, v3 b, float r) {
  v3 q = V(fabsf(p.x) - b.x, fabsf(p.y) - b.y, fabsf(p.z) - b.z);
  v3 m = V(fmaxf(q.x, 0), fmaxf(q.y, 0), fmaxf(q.z, 0));
  return len(m) + fminf(fmaxf(q.x, fmaxf(q.y, q.z)), 0) - r;
}

static int S;          /* Szene */
static float sandh(v3 p) { return -0.62f + 0.13f * p.z + 0.035f * sinf(p.x * 1.3f + 0.4f) + 0.02f * sinf(p.x * 3.7f - p.z * 1.1f); }
static float PHX;
/* Werte-Rauschen + fBm (für Berge, Sandrippel, Wolken) */
static inline float hash2(float x, float y) { float h = sinf(x * 127.1f + y * 311.7f) * 43758.5453f; return h - floorf(h); }
static float vnoise(float x, float y) {
  float ix = floorf(x), iy = floorf(y), fx = x - ix, fy = y - iy;
  fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy);
  float a = hash2(ix, iy), b = hash2(ix + 1, iy), c = hash2(ix, iy + 1), d = hash2(ix + 1, iy + 1);
  return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
}
static float fbm(float x, float y, int oct) {
  float v = 0, a = 0.5f;
  for (int i = 0; i < oct; i++) { v += a * vnoise(x, y); float nx = 1.6f * x + 1.2f * y, ny = -1.2f * x + 1.6f * y; x = nx + 3.1f; y = ny + 1.7f; a *= 0.5f; }
  return v;
}
static inline float sstep(float a, float b, float x) { float t = clampf((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
/* Bucht: Strand vorne, Meeresboden, Berge links und rechts hinten, Lücke in der Mitte für die Sonne */
static float bayT(float x, float z, int oct) {
  float beach = -0.62f + 0.12f * z + 0.03f * sinf(x * 1.3f);
  float far = sstep(-9.f, -26.f, z);
  float side = 0.12f + 0.88f * sstep(2.0f, 15.f, fabsf(x - 1.2f));
  float n = fbm(x * 0.085f, z * 0.085f, oct);
  float r = 1 - fabsf(2 * fbm(x * 0.05f + 7.f, z * 0.05f, oct > 3 ? 3 : oct) - 1);
  float M = far * side * (n * 9.0f + r * r * 4.5f) - 2.2f * far;
  return fmaxf(beach, -0.5f + M);
}
static float bayW(float x, float z) {
  float a = 6.2831853f * PHX, damp = expf(fminf(z, 0) * 0.06f);
  return -0.36f + 0.025f * sinf(2 * a) + damp * (0.026f * sinf(2.1f * z - 3 * a + 0.3f * sinf(x * 0.5f))
         + 0.003f * sinf(x * 2.9f + z * 4.7f - 5 * a) + 0.0015f * sinf(x * 6.3f - z * 3.1f + 4 * a));
}
static float waterh(v3 p) {
  float a = 6.2831853f * PHX;
  return -0.36f + 0.035f * sinf(2 * a)                                   /* Wasser läuft auf und zurück */
       + 0.045f * sinf(2.3f * p.z - 3 * a + 0.35f * sinf(p.x * 0.6f))      /* Wellen Richtung Strand */
       + 0.018f * sinf(p.x * 2.9f + p.z * 4.7f - 5 * a) + 0.01f * sinf(p.x * 6.3f - p.z * 3.1f + 4 * a);
}
static float PH = 0;   /* Animations-Phase 0..1 (Schleife: alle Bewegungen sind Vielfache von 2*pi*PH) */
#define TAU 6.2831853f
static _Thread_local int MAT;   /* Material des letzten Treffers (je Rechenkern) */

/* ---------- Szenen ---------- */
static float map(v3 p) {
  float d = 1e9f; MAT = 0;
  switch (S) {
  case 1: { /* Tropfen: schillernde, verschmolzene Kugeln */
    float a = TAU * PH;
    d = sph(p, V(-1.1f + 0.12f * sinf(a), 0.25f + 0.10f * cosf(a), 0), 1.05f);
    d = smin(d, sph(p, V(0.55f + 0.25f * cosf(a + 1.0f), -0.35f + 0.2f * sinf(a + 1.0f), 0.3f), 0.85f), 0.7f);
    d = smin(d, sph(p, V(1.45f + 0.3f * sinf(a + 2.0f), 0.55f + 0.3f * cosf(2 * a), -0.4f), 0.6f), 0.6f);
    d = smin(d, sph(p, V(-0.2f + 0.35f * cosf(a + 3.0f), 1.05f + 0.2f * sinf(a + 3.0f), -0.6f), 0.5f), 0.55f);
    d = fminf(d, sph(p, V(2.6f, -0.9f + 0.18f * sinf(a + 0.5f), 0.4f), 0.32f));
    d = fminf(d, sph(p, V(-2.7f, -1.0f + 0.15f * cosf(a + 2.5f), 0.6f), 0.22f));
    MAT = 1; break; }
  case 2: { /* Ringe */
    float a = TAU * PH;
    v3 q = rx(rz(sub(p, V(-0.9f, 0.1f + 0.08f * sinf(a), 0)), 0.5f + a), 1.1f); d = torus(q, 1.3f, 0.28f);
    q = rx(rz(sub(p, V(1.0f, -0.2f + 0.1f * cosf(a), -0.5f)), -0.7f - a), 0.5f); d = fminf(d, torus(q, 1.0f, 0.24f));
    q = rx(rz(sub(p, V(2.4f, 1.1f + 0.12f * sinf(a + 1), -1.2f)), 0.9f + 2 * a), 1.4f); d = fminf(d, torus(q, 0.55f, 0.16f));
    MAT = 2; break; }
  case 3: { /* Welle: glänzende Fläche */
    float a = TAU * PH;
    float h = 0.38f * sinf(p.x * 1.1f + p.z * 0.6f + a) + 0.22f * sinf(p.z * 1.9f - p.x * 0.45f + 1.2f - 2 * a)
            + 0.08f * sinf(p.x * 3.1f + p.z * 2.3f + 3 * a);
    d = (p.y - h + 0.6f) * 0.55f; MAT = 3; break; }
  case 4: { /* Ton-Kugeln auf Boden */
    float fl = p.y + 1.2f;
    d = sph(p, V(-1.3f, -0.25f, 0), 0.95f);
    d = fminf(d, sph(p, V(0.55f, -0.65f, 0.6f), 0.55f));
    d = fminf(d, sph(p, V(1.6f, -0.85f, -0.3f), 0.35f));
    d = fminf(d, sph(p, V(2.4f, -0.98f, 0.7f), 0.22f));
    d = fminf(d, sph(p, V(-0.2f, -0.9f, 1.4f), 0.3f));
    if (fl < d) { d = fl; MAT = 40; } else {
      MAT = (p.x < -0.4f) ? 41 : (p.x < 1.1f ? 42 : (p.x < 2.0f ? 43 : 44));
      if (p.z > 1.0f) MAT = 45;
    }
    break; }
  case 5: { /* Band: verdrehter Stoffstreifen */
    v3 q = rz(p, -0.25f);
    q = rx(q, q.x * 0.75f + 0.4f);
    q.y += 0.25f * sinf(q.x * 0.9f);
    d = rbox(q, V(4.5f, 0.75f, 0.03f), 0.03f) * 0.55f; MAT = 5; break; }
  case 6: { /* Würfel: abgerundete, gekippte Würfel */
    float fl = p.y + 1.3f;
    v3 q = ry(rx(sub(p, V(-1.2f, -0.45f, 0)), 0.35f), 0.6f); d = rbox(q, V(0.6f, 0.6f, 0.6f), 0.2f);
    q = ry(rz(sub(p, V(0.7f, -0.8f, 0.7f)), 0.5f), -0.4f); d = fminf(d, rbox(q, V(0.35f, 0.35f, 0.35f), 0.14f));
    q = ry(rx(sub(p, V(1.9f, -0.95f, -0.4f)), -0.3f), 0.9f); d = fminf(d, rbox(q, V(0.22f, 0.22f, 0.22f), 0.1f));
    if (fl < d) { d = fl; MAT = 60; } else MAT = 6;
    break; }
  case 7: { /* Neon: dunkle Tropfen mit Leuchtkante */
    float a = TAU * PH;
    d = sph(p, V(-0.6f + 0.1f * sinf(a), 0.0f + 0.08f * cosf(a), 0), 1.15f);
    d = smin(d, sph(p, V(0.9f + 0.25f * cosf(a + 1), 0.45f + 0.22f * sinf(a + 1), -0.4f), 0.75f), 0.65f);
    d = smin(d, sph(p, V(0.6f + 0.3f * sinf(a + 2), -0.85f + 0.2f * cosf(2 * a), 0.4f), 0.5f), 0.5f);
    d = fminf(d, sph(p, V(2.4f + 0.15f * cosf(a + 3), -0.4f + 0.25f * sinf(a + 3), -0.2f), 0.35f));
    MAT = 7; break; }
  case 9: { /* Strand in der Dämmerung */
    float ds = (p.y - sandh(p)) * 0.8f, dw = (p.y - waterh(p)) * 0.6f;
    if (dw < ds) { d = dw; MAT = 91; } else { d = ds; MAT = 90; }
    break; }
  case 10: { /* Bucht mit Bergen in der Dämmerung */
    float dt = (p.y - bayT(p.x, p.z, 6)) * 0.3f, dw = (p.y - bayW(p.x, p.z)) * 0.6f;
    if (dw < dt) { d = dw; MAT = 101; } else { d = dt; MAT = (p.y > -0.3f && p.z < -6.f) ? 102 : 100; }
    break; }
  case 8: { /* Gipfel: sanfte Berge im Abendlicht */
    float h = 0.9f * sinf(p.x * 0.55f + 0.5f) * cosf(p.z * 0.35f) + 0.45f * sinf(p.x * 1.3f + p.z * 0.8f)
            + 0.18f * sinf(p.x * 3.3f - p.z * 2.1f) + 0.07f * sinf(p.x * 7.1f + p.z * 5.3f);
    d = (p.y - h + 1.3f) * 0.45f; MAT = 8; break; }
  }
  return d;
}

static v3 normal(v3 p) {
  const float e = 0.0015f;
  float a = map(V(p.x + e, p.y, p.z)) - map(V(p.x - e, p.y, p.z));
  float b = map(V(p.x, p.y + e, p.z)) - map(V(p.x, p.y - e, p.z));
  float c = map(V(p.x, p.y, p.z + e)) - map(V(p.x, p.y, p.z - e));
  return norm(V(a, b, c));
}
static float shadow(v3 ro, v3 rd, float k) {
  float res = 1, t = 0.03f;
  for (int i = 0; i < 40 && t < 8; i++) { float h = map(add(ro, mul(rd, t))); if (h < 0.0008f) return 0; res = fminf(res, k * h / t); t += clampf(h, 0.02f, 0.4f); }
  return clampf(res, 0, 1);
}
static float ao(v3 p, v3 n) {
  float o = 0, s = 1;
  for (int i = 1; i <= 5; i++) { float h = 0.04f * i; o += (h - map(add(p, mul(n, h)))) * s; s *= 0.7f; }
  return clampf(1 - 2.2f * o, 0, 1);
}

typedef struct { v3 top, bot, key; v3 keycol; float fog; v3 cam, look; float fov; } Env;
static Env env(void) {
  Env e = {0};
  e.cam = V(0, 0, 4.3f); e.look = V(0, 0, 0); e.fov = 0.62f; e.fog = 0; e.keycol = V(1, 0.97f, 0.92f);
  switch (S) {
  case 1: e.top = hexc(0xEEE6FF); e.bot = hexc(0xFFE4F1); e.key = norm(V(-0.5f, 0.8f, 0.6f)); break;
  case 2: e.top = hexc(0xFFE8D6); e.bot = hexc(0xFFC9B0); e.key = norm(V(0.6f, 0.9f, 0.5f)); break;
  case 3: e.top = hexc(0x0B1E4D); e.bot = hexc(0x1D4ED8); e.key = norm(V(-0.3f, 0.7f, -0.6f)); e.cam = V(0, 2.2f, 5.2f); e.look = V(0, -0.8f, -1.5f); e.fog = 0.06f; break;
  case 4: e.top = hexc(0xF3E9DD); e.bot = hexc(0xF3E9DD); e.key = norm(V(-0.6f, 0.9f, 0.45f)); e.cam = V(0.2f, 1.0f, 4.4f); e.look = V(0.4f, -0.7f, 0); break;
  case 5: e.top = hexc(0x120B2E); e.bot = hexc(0x2B1055); e.key = norm(V(0.4f, 0.8f, 0.7f)); break;
  case 6: e.top = hexc(0x0F1B3D); e.bot = hexc(0x1E2F5E); e.key = norm(V(0.5f, 0.85f, 0.4f)); e.cam = V(0.1f, 0.9f, 4.2f); e.look = V(0.3f, -0.7f, 0); e.keycol = V(1, 0.9f, 0.75f); break;
  case 7: e.top = hexc(0x05060D); e.bot = hexc(0x0C0F24); e.key = norm(V(0.3f, 0.6f, 0.8f)); break;
  case 10: e.top = hexc(0x050820); e.bot = hexc(0x7A3A3A); e.key = norm(V(0.06f, 0.05f, -1.0f)); e.cam = V(0, 0.75f, 5.0f); e.look = V(0.3f, 0.05f, -6.0f); e.fov = 0.52f; e.fog = 0.0f; e.keycol = V(0.85f, 0.5f, 0.34f); break;
  case 9: e.top = hexc(0x060920); e.bot = hexc(0x7A3A3A); e.key = norm(V(0.25f, 0.08f, -1.0f)); e.cam = V(0, 0.7f, 5.0f); e.look = V(0, -0.1f, -4.0f); e.fov = 0.55f; e.fog = 0.02f; e.keycol = V(0.75f, 0.45f, 0.32f); break;
  case 8: e.top = hexc(0x3B2A6E); e.bot = hexc(0xF59E7B); e.key = norm(V(0.2f, 0.25f, -1.0f)); e.cam = V(0, 0.9f, 7.0f); e.look = V(0, 0.0f, 0); e.fog = 0.11f; e.keycol = V(1, 0.75f, 0.55f); break;
  }
  e.top = lin(e.top); e.bot = lin(e.bot);
  return e;
}

static v3 sky(const Env *e, v3 rd, float sy) {
  if (S == 10) {
    float h = clampf(rd.y * 2.4f, 0, 1);
    v3 c = mix3(lin(hexc(0xA84E40)), lin(hexc(0x241C4A)), sqrtf(h));
    c = mix3(c, e->top, clampf(rd.y * 1.7f - 0.08f, 0, 1));
    v3 sd = norm(V(0.06f, 0.012f, -1.0f));
    float s = fmaxf(dot(rd, sd), 0);
    c = add(c, mul(V(1.0f, 0.52f, 0.28f), powf(s, 30.f) * 0.45f + powf(s, 6.f) * 0.08f));
    c = add(c, mul(V(1.0f, 0.62f, 0.36f), sstep(0.99975f, 0.99992f, s) * 1.7f));        /* Sonnenscheibe */
    if (rd.y > 0.01f) {                                                                   /* Wolkenstreifen */
      float a = 6.2831853f * PHX;
      float u = rd.x / (rd.y + 0.12f), v = 1.f / (rd.y + 0.12f);
      float cl = fbm(u * 1.4f + 0.6f * cosf(a), v * 4.5f + 0.6f * sinf(a), 5);
      cl = sstep(0.52f, 0.78f, cl) * sstep(0.02f, 0.10f, rd.y) * (1 - sstep(0.25f, 0.45f, rd.y));
      v3 cc = mix3(lin(hexc(0x3A2A4E)), lin(hexc(0xE08A6A)), clampf(powf(s, 3.f) * 1.4f, 0, 1));
      c = mix3(c, cc, cl * 0.85f);
    }
    float st = sinf(rd.x * 431.0f) * sinf(rd.y * 573.0f) * sinf((rd.x + rd.y) * 211.0f);
    if (rd.y > 0.18f && st > 0.986f) c = add(c, mul(V(1, 1, 1), (st - 0.986f) * 45.f * clampf(rd.y * 3 - 0.5f, 0, 1)));
    return c;
  }
  if (S == 9) { /* Abendhimmel: dunkelblau oben, Glühen am Horizont, ein paar Sterne */
    float h = clampf(rd.y * 2.6f, 0, 1);
    v3 c = mix3(lin(hexc(0x9A4A3E)), lin(hexc(0x2A1F4A)), sqrtf(h));
    c = mix3(c, e->top, clampf(rd.y * 1.8f - 0.1f, 0, 1));
    float s = fmaxf(dot(rd, norm(V(0.25f, -0.01f, -1.0f))), 0);
    c = add(c, mul(V(1.0f, 0.5f, 0.28f), powf(s, 40.f) * 0.35f + powf(s, 900.f) * 0.9f));
    float st = sinf(rd.x * 431.0f) * sinf(rd.y * 573.0f) * sinf((rd.x + rd.y) * 211.0f);
    if (rd.y > 0.12f && st > 0.985f) c = add(c, mul(V(1, 1, 1), (st - 0.985f) * 40.f * clampf(rd.y * 3 - 0.3f, 0, 1)));
    return c;
  }
  float t = clampf(0.5f - sy * 0.55f, 0, 1);
  v3 c = mix3(e->top, e->bot, t);
  if (S == 8) { /* tiefe Sonne */
    float s = fmaxf(dot(rd, norm(V(0.2f, 0.06f, -1.0f))), 0);
    c = add(c, mul(V(1.0f, 0.6f, 0.35f), powf(s, 60.f) * 1.4f + powf(s, 6.f) * 0.25f));
  }
  return c;
}

static v3 shade(const Env *e, v3 p, v3 n, v3 rd, int mat) {
  v3 base; float spec = 0.4f, gloss = 40, rim = 0.0f;
  float fres = powf(1 - clampf(dot(n, mul(rd, -1)), 0, 1), 4);
  switch (mat) {
  case 1: base = pal(dot(n, V(0.3f, 0.6f, 0.7f)) * 0.7f + p.y * 0.15f, V(.78f, .72f, .86f), V(.22f, .25f, .14f), V(1, 1, 1), V(0.0f, 0.33f, 0.67f)); spec = 0.6f; gloss = 60; rim = 0.5f; break;
  case 2: base = pal(n.y * 0.4f + p.x * 0.08f, V(.92f, .55f, .45f), V(.12f, .22f, .2f), V(1, 1, 1), V(0.0f, 0.1f, 0.2f)); spec = 0.7f; gloss = 90; rim = 0.25f; break;
  case 3: base = mix3(hexc(0x1E3A8A), hexc(0x38BDF8), clampf(n.y * 0.5f + 0.2f, 0, 1)); spec = 1.0f; gloss = 120; rim = 0.6f; break;
  case 40: base = hexc(0xF3E9DD); spec = 0.02f; break;
  case 41: base = hexc(0xF4A28C); spec = 0.15f; gloss = 12; break;
  case 42: base = hexc(0x8EC5B8); spec = 0.15f; gloss = 12; break;
  case 43: base = hexc(0xF2C56B); spec = 0.15f; gloss = 12; break;
  case 44: base = hexc(0x9DB4F0); spec = 0.15f; gloss = 12; break;
  case 45: base = hexc(0xE58AA8); spec = 0.15f; gloss = 12; break;
  case 5: base = pal(p.x * 0.09f + n.z * 0.15f, V(.62f, .38f, .78f), V(.35f, .3f, .2f), V(1, 1, 1), V(0.85f, 0.95f, 0.15f)); spec = 0.9f; gloss = 70; rim = 0.6f; break;
  case 6: base = hexc(0xE8B65A); spec = 1.2f; gloss = 80; rim = 0.3f; break;
  case 60: base = hexc(0x1E2F5E); spec = 0.05f; break;
  case 7: base = hexc(0x0B0D1A); spec = 0.8f; gloss = 90; rim = 0; break;
  case 100: base = mix3(hexc(0x8A6A50), hexc(0xB08C6C), clampf(fbm(p.x * 6, p.z * 6, 3), 0, 1)); spec = 0.04f; gloss = 8; break;
  case 101: base = hexc(0x05202A); spec = 1.4f; gloss = 300; rim = 0.0f; break;
  case 102: base = mix3(hexc(0x0C0B1A), hexc(0x221B38), clampf(p.y * 0.12f, 0, 1)); spec = 0.02f; gloss = 4; break;
  case 90: base = mix3(hexc(0x3E302B), hexc(0x5E4A3E), clampf(0.5f + 0.5f * sinf(p.x * 5 + p.z * 3) * 0.3f, 0, 1)); spec = 0.05f; gloss = 8; break;
  case 91: base = hexc(0x06222C); spec = 1.3f; gloss = 220; rim = 0.6f; break;
  case 8: base = mix3(hexc(0x4C2A85), hexc(0xF08A6C), clampf(p.y * 0.35f + 0.55f, 0, 1)); spec = 0.05f; gloss = 8; break;
  default: base = V(1, 0, 1);
  }
  base = lin(V(clampf(base.x, 0, 1), clampf(base.y, 0, 1), clampf(base.z, 0, 1)));

  v3 L = e->key, H = norm(sub(L, rd));
  float dif = clampf(dot(n, L), 0, 1);
  float sh = (S == 4 || S == 6 || S == 2 || S == 1 || S == 9 || S == 10) ? shadow(add(p, mul(n, 0.004f)), L, 10) : 1;
  float occ = ao(p, n);
  float hemi = 0.5f + 0.5f * n.y;
  v3 amb = mix3(e->bot, e->top, hemi);
  v3 col = hmul(base, add(mul(e->keycol, dif * sh * 1.05f), mul(amb, 0.75f * occ)));
  col = add(col, mul(e->keycol, spec * powf(clampf(dot(n, H), 0, 1), gloss) * sh));
  /* Spiegelung der Umgebung am Rand */
  v3 r = sub(rd, mul(n, 2 * dot(n, rd)));
  v3 refl = sky(e, r, r.y);
  col = mix3(col, refl, fres * (0.25f + rim));
  if (S == 7) { /* Neon-Kanten */
    v3 neon = pal(atan2f(n.y, n.x) * 0.16f + 0.3f + PH, V(.5f, .5f, .5f), V(.5f, .5f, .5f), V(1, 1, 1), V(0.6f, 0.8f, 0.0f));
    col = add(col, mul(lin(neon), powf(fres, 1.1f) * 2.4f));
  }
  if (S == 3) col = add(col, mul(lin(hexc(0x93C5FD)), powf(fres, 2) * 0.6f));
  if (mat == 91) { /* Schaum am Ufer und auf den Wellenkämmen */
    float depth = waterh(p) - sandh(p);
    float foam = clampf(1 - depth / 0.07f, 0, 1);
    float crest = clampf((waterh(p) + 0.36f - 0.035f * sinf(2 * 6.2831853f * PHX) - 0.035f) / 0.025f, 0, 1) * 0.45f
                * clampf(1 - depth / 0.35f, 0, 1);
    float f = fmaxf(foam * (0.6f + 0.4f * sinf(p.x * 9.f + p.z * 4.f)), crest);
    col = mix3(col, mul(lin(hexc(0xD9C8BC)), 0.35f + 0.3f * dif), clampf(f, 0, 0.8f));
  }
  if (S == 10) {
    float dist = len(sub(p, e->cam));
    if (mat == 101) { /* Wasser: echte Spiegelung (Berge + Himmel), Schaum am Ufer */
      v3 r2 = sub(rd, mul(n, 2 * dot(n, rd)));
      if (r2.y < 0.02f) r2.y = 0.02f;
      r2 = norm(r2);
      v3 rc = sky(e, r2, r2.y);
      float t2 = 0.05f;
      for (int i = 0; i < 140 && t2 < 70; i++) {
        v3 q = add(p, mul(r2, t2));
        float h = (q.y - bayT(q.x, q.z, 4)) * 0.4f;
        if (h < 0.002f * (1 + t2)) { rc = mix3(lin(hexc(0x0C0B1A)), lin(hexc(0x3A2A4C)), 1 - expf(-(dist + t2) * 0.022f)); break; }
        t2 += fmaxf(h, 0.02f);
      }
      float fr = 0.04f + 0.96f * powf(1 - clampf(dot(n, mul(rd, -1)), 0, 1), 5);
      col = add(mul(col, 1 - fr), mul(rc, fr * 0.95f));
      col = add(col, mul(e->keycol, spec * powf(clampf(dot(n, H), 0, 1), gloss) * 1.8f));
      float depth = bayW(p.x, p.z) - bayT(p.x, p.z, 3);
      float foam = clampf(1 - depth / 0.035f, 0, 1) * (0.6f + 0.4f * fbm(p.x * 7, p.z * 7, 3));
      col = mix3(col, mul(lin(hexc(0xE2D2C4)), 0.28f + 0.22f * dif), clampf(foam, 0, 0.7f));
    }
    if (mat == 100) { /* nasser Sand spiegelt etwas */
      float wet = clampf(1 - (bayT(p.x, p.z, 3) - bayW(p.x, p.z)) / 0.03f, 0, 1);
      col = mul(col, 1 - 0.4f * wet);
      v3 r2 = sub(rd, mul(n, 2 * dot(n, rd)));
      col = add(col, mul(sky(e, r2, r2.y), 0.15f * wet));
    }
    if (mat == 102) { /* Berge: Gegenlicht-Kante */
      col = add(mul(col, 0.4f), mul(lin(hexc(0xE07A55)), powf(fres, 3) * 0.3f));
    }
    { /* Dunst: kühles Mauve, zur Sonne hin wärmer */
      float sg = powf(fmaxf(dot(rd, norm(V(0.06f, 0.012f, -1.0f))), 0), 12.f);
      v3 fogc = add(lin(hexc(0x3A2A4C)), mul(V(0.9f, 0.42f, 0.22f), sg * 0.6f));
      col = mix3(col, fogc, 1 - expf(-dist * 0.022f));
    }
  }
  if (mat == 90) { /* nasser, dunklerer Sand direkt am Wasser */
    float wet = clampf(1 - (sandh(p) - waterh(p)) / 0.06f, 0, 1);
    col = mul(col, 1 - 0.45f * wet);
    v3 r2 = sub(rd, mul(n, 2 * dot(n, rd)));
    col = add(col, mul(sky(e, r2, r2.y), 0.35f * wet));
  }
  return col;
}

static v3 aces(v3 c) {
  v3 r;
  float *pc = &c.x, *pr = &r.x;
  for (int i = 0; i < 3; i++) { float x = pc[i] * 0.9f; pr[i] = clampf((x * (2.51f * x + 0.03f)) / (x * (2.43f * x + 0.59f) + 0.14f), 0, 1); }
  return r;
}

int main(int argc, char **argv) {
  if (argc < 5) { fprintf(stderr, "szene w h aa\n"); return 1; }
  S = atoi(argv[1]); int W = atoi(argv[2]), H = atoi(argv[3]), AA = atoi(argv[4]);
  int FRAMES = argc > 5 ? atoi(argv[5]) : 1;
  Env e = env();
  v3 fw = norm(sub(e.look, e.cam)), rt = norm(V(fw.z, 0, -fw.x)); rt = mul(rt, -1);
  rt = norm(V(-fw.z, 0, fw.x)); v3 up = V(rt.y * fw.z - rt.z * fw.y, rt.z * fw.x - rt.x * fw.z, rt.x * fw.y - rt.y * fw.x);
  unsigned char *img = malloc((size_t)W * H * 3);
  float aspect = (float)W / H;
  for (int fr = 0; fr < FRAMES; fr++) {
  PH = (float)fr / FRAMES; PHX = PH;
#pragma omp parallel for schedule(dynamic, 4)
  for (int y = 0; y < H; y++) {
    for (int x = 0; x < W; x++) {
      v3 acc = V(0, 0, 0);
      for (int sy = 0; sy < AA; sy++) for (int sx = 0; sx < AA; sx++) {
        float u = ((x + (sx + 0.5f) / AA) / W * 2 - 1) * aspect * e.fov;
        float v = (1 - (y + (sy + 0.5f) / AA) / H * 2) * e.fov;
        v3 rd = norm(add(fw, add(mul(rt, u), mul(up, v))));
        float t = 0; int hit = 0, mat = 0;
        for (int i = 0; i < (S == 10 ? 420 : 220) && t < (S == 10 ? 90 : 40); i++) {
          float d = map(add(e.cam, mul(rd, t)));
          if (d < 0.0006f * (1 + t)) { hit = 1; mat = MAT; break; }
          t += d;
        }
        v3 col, bg = sky(&e, rd, v);
        if (hit) {
          v3 p = add(e.cam, mul(rd, t));
          col = shade(&e, p, normal(p), rd, mat);
          if (e.fog > 0) col = mix3(col, bg, 1 - expf(-e.fog * t * t * 0.08f));
        } else col = bg;
        acc = add(acc, col);
      }
      acc = mul(acc, 1.0f / (AA * AA));
      v3 o = aces(acc);
      unsigned char *px = img + ((size_t)y * W + x) * 3;
      px[0] = (unsigned char)(powf(o.x, 1 / 2.2f) * 255 + 0.5f);
      px[1] = (unsigned char)(powf(o.y, 1 / 2.2f) * 255 + 0.5f);
      px[2] = (unsigned char)(powf(o.z, 1 / 2.2f) * 255 + 0.5f);
    }
  }
  printf("P6\n%d %d\n255\n", W, H);
  fwrite(img, 1, (size_t)W * H * 3, stdout);
  fflush(stdout);
  }
  free(img);
  return 0;
}
