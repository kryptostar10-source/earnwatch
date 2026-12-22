// Animierte Hintergründe aus Fotos (nahtlose Schleifen).
//   anim <Szene> <Bilder> <Bilderzahl> <von> <bis>   → RGB24-Folge 1920×1200 auf stdout, Aufruf siehe make_photo_anim.sh
// Alles Zeitliche ist periodisch: t läuft von 0 bis 1, Rauschen und Wellen wiederholen sich genau einmal pro Schleife.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define W 1920
#define H 1200
#define TAU 6.2831853f
typedef float *Img;                       // W×H×3, Werte 0…1

static Img img(void) { return calloc((size_t)W * H * 3, sizeof(float)); }
static float clampf(float v, float a, float b) { return v < a ? a : v > b ? b : v; }
static float mix(float a, float b, float t) { return a + (b - a) * t; }
static float ss(float a, float b, float x) { float t = clampf((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
static float lum(const float *c) { return .2126f * c[0] + .7152f * c[1] + .0722f * c[2]; }

static uint32_t seed = 1;
static float rnd(void) { seed = seed * 1664525u + 1013904223u; return (seed >> 8) / 16777216.f; }
static uint32_t hash3(int x, int y, int z) {
    uint32_t h = (uint32_t)x * 374761393u + (uint32_t)y * 668265263u + (uint32_t)z * 2147483647u;
    h = (h ^ (h >> 13)) * 1274126177u; return h ^ (h >> 16);
}
static float grad(uint32_t h, float x, float y, float z) {
    switch (h & 15) {
        case 0: return x + y; case 1: return -x + y; case 2: return x - y; case 3: return -x - y;
        case 4: return x + z; case 5: return -x + z; case 6: return x - z; case 7: return -x - z;
        case 8: return y + z; case 9: return -y + z; case 10: return y - z; case 11: return -y - z;
        case 12: return y + x; case 13: return -y + z; case 14: return y - x; default: return -y - z;
    }
}
// Perlin-Rauschen, das sich in z nach pz (und in x nach px, falls > 0) wiederholt
static float noise(float x, float y, float z, int pz, int px) {
    float fx = floorf(x), fy = floorf(y), fz = floorf(z);
    int X = (int)fx, Y = (int)fy, Z = (int)fz;
    x -= fx; y -= fy; z -= fz;
    float u = x * x * x * (x * (x * 6 - 15) + 10), v = y * y * y * (y * (y * 6 - 15) + 10), w = z * z * z * (z * (z * 6 - 15) + 10), r[2][2][2];
    for (int i = 0; i < 2; i++) for (int j = 0; j < 2; j++) for (int k = 0; k < 2; k++) {
        int a = X + i, c = Z + k;
        if (px > 0) a = ((a % px) + px) % px;
        if (pz > 0) c = ((c % pz) + pz) % pz;
        r[i][j][k] = grad(hash3(a, Y + j, c), x - i, y - j, z - k);
    }
#define L(a, b, t) ((a) + ((b) - (a)) * (t))
    return L(L(L(r[0][0][0], r[1][0][0], u), L(r[0][1][0], r[1][1][0], u), v), L(L(r[0][0][1], r[1][0][1], u), L(r[0][1][1], r[1][1][1], u), v), w);
}
static float fbm(float x, float y, float z, int pz, int oct) {
    float s = 0, a = .5f;
    for (int i = 0; i < oct; i++) { s += a * noise(x, y, z + i * 7, pz, 0); x = x * 2.03f + 11.3f; y = y * 2.03f + 5.7f; a *= .5f; }
    return s;
}

static Img load(const char *f) {
    FILE *p = fopen(f, "rb"); Img a = img(); uint8_t *b = malloc((size_t)W * H * 3);
    if (!p || fread(b, 1, (size_t)W * H * 3, p) != (size_t)W * H * 3) { fprintf(stderr, "Bild fehlt oder falsche Größe: %s\n", f); exit(1); }
    for (size_t i = 0; i < (size_t)W * H * 3; i++) a[i] = b[i] / 255.f;
    fclose(p); free(b); return a;
}
// Bikubisch (Catmull-Rom): bleibt beim Verschieben um Bruchteile eines Pixels scharf
static void cub(float t, float *w) {
    w[0] = ((-.5f * t + 1) * t - .5f) * t; w[1] = (1.5f * t - 2.5f) * t * t + 1; w[2] = ((-1.5f * t + 2) * t + .5f) * t; w[3] = (.5f * t - .5f) * t * t;
}
static void sample(const Img a, float x, float y, float *o) {
    x = clampf(x, 0, W - 1.001f); y = clampf(y, 0, H - 1.001f);
    int X = (int)x, Y = (int)y; float wx[4], wy[4]; cub(x - X, wx); cub(y - Y, wy); o[0] = o[1] = o[2] = 0;
    for (int j = 0; j < 4; j++) {
        int yy = Y - 1 + j; yy = yy < 0 ? 0 : yy >= H ? H - 1 : yy;
        for (int i = 0; i < 4; i++) {
            int xx = X - 1 + i; xx = xx < 0 ? 0 : xx >= W ? W - 1 : xx;
            const float *c = a + ((size_t)yy * W + xx) * 3; float g = wx[i] * wy[j];
            o[0] += c[0] * g; o[1] += c[1] * g; o[2] += c[2] * g;
        }
    }
}
static void blur1(float *a, int r) {      // Maske weichzeichnen (dreimal Kasten ≈ Gauß)
    float *b = malloc(sizeof(float) * W * H);
    for (int n = 0; n < 3; n++) {
#pragma omp parallel for
        for (int y = 0; y < H; y++) { float s = 0; for (int x = -r; x <= r; x++) s += a[y * W + (x < 0 ? 0 : x)];
            for (int x = 0; x < W; x++) { b[y * W + x] = s / (2 * r + 1); s += a[y * W + (x + r + 1 >= W ? W - 1 : x + r + 1)] - a[y * W + (x - r < 0 ? 0 : x - r)]; } }
#pragma omp parallel for
        for (int x = 0; x < W; x++) { float s = 0; for (int y = -r; y <= r; y++) s += b[(y < 0 ? 0 : y) * W + x];
            for (int y = 0; y < H; y++) { a[y * W + x] = s / (2 * r + 1); s += b[(y + r + 1 >= H ? H - 1 : y + r + 1) * W + x] - b[(y - r < 0 ? 0 : y - r) * W + x]; } }
    }
    free(b);
}
static void dot(Img o, float x, float y, float r, float g, float cr, float cg, float cb) {   // weicher Lichtpunkt
    int R = (int)(r * 3) + 1;
    for (int j = (int)y - R; j <= (int)y + R; j++) for (int i = (int)x - R; i <= (int)x + R; i++) {
        if (i < 0 || j < 0 || i >= W || j >= H) continue;
        float d = ((i - x) * (i - x) + (j - y) * (j - y)) / (r * r), a = g * expf(-d); if (a < .002f) continue;
        float *p = o + ((size_t)j * W + i) * 3; p[0] += cr * a; p[1] += cg * a; p[2] += cb * a;
    }
}

// --- Sterne: helle, kleine Punkte aus dem Foto lösen; der Rest bleibt als ruhiger Untergrund -------------------------
typedef struct { short x0, y0, x1, y1; float ph, f, amp; } Star;
static Star *stars; static int nstar; static Img base, light;     // light = nur die Sterne
static int *lab;
static int cmp(const void *a, const void *b) { float d = *(float *)a - *(float *)b; return d < 0 ? -1 : d > 0; }
static void split(const Img a, const float *mask, int r, float th, float amp) {
    base = img(); light = img(); lab = calloc(W * H, sizeof(int)); stars = malloc(sizeof(Star) * 60000);
#pragma omp parallel for schedule(dynamic, 8)
    for (int y = 0; y < H; y++) { float v[3][196];
        for (int x = 0; x < W; x++) { size_t p = ((size_t)y * W + x) * 3; memcpy(base + p, a + p, 12); if (mask && mask[y * W + x] < .02f) continue;
            int n = 0, st = r > 4 ? 2 : 1;
            for (int j = -r; j <= r; j += st) for (int i = -r; i <= r; i += st) { int X = x + i < 0 ? 0 : x + i >= W ? W - 1 : x + i, Y = y + j < 0 ? 0 : y + j >= H ? H - 1 : y + j; for (int c = 0; c < 3; c++) v[c][n] = a[((size_t)Y * W + X) * 3 + c]; n++; }
            float m[3]; for (int c = 0; c < 3; c++) { qsort(v[c], n, sizeof(float), cmp); m[c] = v[c][n / 2 - n / 10]; }
            float d = lum(a + p) - lum(m), k = ss(th * .5f, th, d) * (mask ? mask[y * W + x] : 1);
            for (int c = 0; c < 3; c++) { float q = mix(a[p + c], m[c], k); base[p + c] = q; light[p + c] = a[p + c] - q; } } }
    int *st = malloc(sizeof(int) * W * H);      // zusammenhängende Flecken bekommen einen gemeinsamen Takt
    for (int i = 0; i < W * H; i++) { if (lab[i] || lum(light + (size_t)i * 3) < .004f || nstar >= 59999) continue;
        int n = 0; st[n++] = i; lab[i] = ++nstar; Star *s = stars + nstar - 1; *s = (Star){.ph = rnd(), .f = 1 + (int)(rnd() * 4), .amp = amp * (.45f + .55f * rnd())};
        while (n) { int p = st[--n], x = p % W, y = p / W; for (int j = -1; j <= 1; j++) for (int k = -1; k <= 1; k++) { int X = x + k, Y = y + j, q = Y * W + X; if (X < 0 || Y < 0 || X >= W || Y >= H || lab[q] || lum(light + (size_t)q * 3) < .004f) continue; lab[q] = nstar; st[n++] = q; } } }
    free(st); fprintf(stderr, "%d Sterne\n", nstar);
}
static float twinkle(int l, float t) { if (!l) return 1; Star *s = stars + l - 1; float a = sinf(TAU * (s->f * t + s->ph)), b = sinf(TAU * ((s->f + 3) * t + s->ph * 7)); return 1 + s->amp * (.65f * a + .35f * b); }

// --- Szenen ---------------------------------------------------------------------------------------------------------
static Img A, B2; static float *M1, *M2;

static void qualle(Img o, float t) {       // Unterwasser: Lichtstrahlen, wogende Oberfläche, pulsierende Qualle, Schwebteilchen
    const float cx = .4895f * W, cy = .487f * H, R = .085f * W; float bob = sinf(TAU * t), s1 = sinf(TAU * 3 * t), s2 = sinf(TAU * 3 * t - .9f);
#pragma omp parallel for schedule(dynamic, 8)
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        float *p = o + ((size_t)y * W + x) * 3, X = x, Y = y, u = x / (float)W, v = y / (float)H;
        float top = ss(.27f, .03f, v);      // Wasseroberfläche
        if (top > 0) { float n = noise(u * 7, v * 26, t * 6, 6, 0), m = noise(u * 15 + 9, v * 60, t * 9, 9, 0); X += top * (26 * n + 9 * m); Y += top * (7 * noise(u * 9 + 4, v * 30 + 2, t * 6, 6, 0) + 3 * m); }
        float dx = (x - cx) / R, dy = (y - cy) / R, m = expf(-(dx * dx * .30f + (dy - .35f) * (dy - .35f) * .20f));
        if (m > .003f) {                    // Körper zieht sich zusammen, Tentakel schwingen nach
            float bell = expf(-(dx * dx * .55f + dy * dy * 1.6f)), tail = ss(.15f, 1.7f, dy) * m;
            Y += m * (17 * bob) + bell * dy * R * .055f * s1; X += bell * dx * R * .075f * s1 + tail * (9 * s2 * dx + 10 * sinf(TAU * (2 * t - dy * .32f)) + 6 * sinf(TAU * (t + dy * .55f)));
        }
        sample(A, X, Y, p);
        float ax = (u - .5f) * 1.6f, ay = v + .42f, an = atan2f(ax, ay), rr = sqrtf(ax * ax + ay * ay);      // Strahlen von oben
        float ray = .55f * noise(an * 9 + 3, 0, t * 4, 4, 0) + .45f * noise(an * 23, 5, t * 7, 7, 0), fall = ss(1.35f, .45f, rr) * ss(.02f, .2f, v) * expf(-an * an * 2.4f);
        float g = clampf(ray + .10f, -.3f, 1) * fall; p[0] += .05f * g; p[1] += .34f * g; p[2] += .42f * g;
    }
    seed = 77;
    for (int i = 0; i < 190; i++) {         // Teilchen: jedes blendet einmal pro Schleife weich ein und aus, dabei wandert es
        float x = rnd() * W, y = rnd() * H * .95f + H * .05f, ph = rnd(), z = rnd(), k = t + ph; k -= floorf(k);
        float a = sinf(3.14159f * k); a *= a; float vx = (rnd() - .5f) * 90, vy = -(18 + 70 * z), r = .7f + 2.1f * z * z + (i % 23 == 0 ? 4 : 0);
        dot(o, x + vx * (k - .5f) + 7 * sinf(TAU * (k + ph)), y + vy * (k - .5f), r, a * (i % 23 == 0 ? .10f : .10f + .30f * z) * mix(1.25f, .55f, y / H), .55f, .85f, 1);
    }
}

static void nebel_init(void) { split(A, NULL, 7, .10f, .42f); }
static void nebula(Img o, float t) {       // Gasnebel strömt (zwei überblendete Phasen), Sterne funkeln davor mit etwas Tiefe
    float p1 = t, p2 = t + .5f; p2 -= floorf(p2); float w1 = 1 - fabsf(2 * p1 - 1), zg = 1.035f + .012f * sinf(TAU * t), zs = 1.035f + .028f * sinf(TAU * t);
    w1 = w1 * w1 * (3 - 2 * w1); float w2 = 1 - w1;
#pragma omp parallel for schedule(dynamic, 8)
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        float *p = o + ((size_t)y * W + x) * 3, u = x / (float)W * 4.2f, v = y / (float)W * 4.2f, e = .02f, c1[3], c2[3], s[3];
        float n0 = fbm(u, v, 3, 0, 3), vx = (fbm(u, v + e, 3, 0, 3) - n0) / e, vy = -(fbm(u + e, v, 3, 0, 3) - n0) / e;    // wirbelnd, ohne Quellen
        float gx = (x - W * .5f) / zg + W * .5f, gy = (y - H * .5f) / zg + H * .5f, k = 44;
        sample(base, gx - vx * k * (p1 - .5f), gy - vy * k * (p1 - .5f), c1); sample(base, gx - vx * k * (p2 - .5f), gy - vy * k * (p2 - .5f), c2);
        float sx = (x - W * .5f) / zs + W * .5f, sy = (y - H * .5f) / zs + H * .5f; sample(light, sx, sy, s);
        int l = lab[(int)clampf(sy + .5f, 0, H - 1) * W + (int)clampf(sx + .5f, 0, W - 1)]; float f = twinkle(l, t), gl = 1 + .10f * fbm(u * .8f, v * .8f, t * 3, 3, 2);
        for (int c = 0; c < 3; c++) p[c] = (c1[c] * w1 + c2[c] * w2) * gl + s[c] * f;
    }
}

static void duene_init(void) {             // Himmel: alles über der Dünenkante (dort wird das Bild rötlich)
    M1 = calloc(W * H, sizeof(float));
    for (int x = 0; x < W; x++) { int y = 0; for (; y < H; y++) { float *c = A + ((size_t)y * W + x) * 3; if (y > H * .4f && c[0] > c[2] + .06f) break; } for (int j = 0; j < y - 26; j++) M1[j * W + x] = 1; }
    blur1(M1, 5); split(A, M1, 4, .055f, .8f);
}
static void meteor(Img o, float t, float at, float x, float y, float dx, float dy, float g) {
    float d = t - at; d -= floorf(d); float k = d / .062f; if (k > 1.25f) return;
    float len = 210 * ss(0, .35f, k) * ss(1.25f, .8f, k), a = g * ss(0, .12f, k) * ss(1.2f, .75f, k), q = sqrtf(dx * dx + dy * dy); dx /= q; dy /= q; float hx = x + dx * 620 * k, hy = y + dy * 620 * k;
    for (int i = 0; i < 260; i++) { float s = i / 259.f, f = (1 - s) * (1 - s); dot(o, hx - dx * len * s, hy - dy * len * s, 1.15f * (1 - .5f * s) + .25f, a * f * .30f, .85f, .93f, 1); }
    dot(o, hx, hy, 2.6f, a * .5f, .9f, .97f, 1);
}
static void sternennacht(Img o, float t) {
#pragma omp parallel for
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { size_t i = (size_t)y * W + x; float f = twinkle(lab[i], t) * 1.25f, u = x / (float)W, v = y / (float)H;
        float band = expf(-powf((v - (.62f - .55f * u)) / .17f, 2)), mw = band * clampf(.32f + 1.1f * fbm(u * 6, v * 6 + 3, 2, 0, 5), 0, 1) * M1[i] * (1 + .08f * sinf(TAU * t));   // zarter Milchstraßen-Schimmer
        for (int c = 0; c < 3; c++) o[i * 3 + c] = base[i * 3 + c] + light[i * 3 + c] * f + mw * (c == 0 ? .085f : c == 1 ? .080f : .105f); }
    meteor(o, t, .06f, .60f * W, .08f * H, -1, .42f, 1); meteor(o, t, .40f, .18f * W, .05f * H, 1, .5f, .75f); meteor(o, t, .71f, .92f * W, .16f * H, -1, .36f, .85f);
}

typedef struct { float x, y, r, k, sw, ph, m, a, z; } Flake; static Flake *fl; static int nfl;
static void schnee_init(void) {            // Dämmerung: kühler und dunkler, damit die Flocken leuchten
#pragma omp parallel for
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { float *c = A + ((size_t)y * W + x) * 3, l = lum(c), v = y / (float)H, d = hypotf(x / (float)W - .5f, v - .5f);
        float g = mix(.50f, .74f, ss(.2f, .75f, v)) * (1.12f - .75f * d * d), glow = ss(.72f, .40f, v) * ss(.18f, .32f, v) * ss(.25f, .55f, l) * ss(.03f, .08f, c[0] - c[2]);     // letztes Licht auf dem Fels
        for (int i = 0; i < 3; i++) c[i] = powf(mix(l, c[i], .80f), 1.32f);
        c[0] = c[0] * g * (.66f + .34f * glow); c[1] = c[1] * g * (.86f + .06f * glow); c[2] = c[2] * g * 1.26f + .014f; }
    fl = malloc(sizeof(Flake) * 2000); seed = 5;
    for (int i = 0; i < 1500; i++) {       // viele kleine hinten, wenige große, unscharfe ganz vorne
        float q = rnd(), z = i < 1080 ? q * .3f : i < 1452 ? .3f + q * q * .4f : .72f + q * .28f, a = .35f + .65f * rnd();
        Flake f = {rnd() * W, rnd(), z < .3f ? .62f + z * 1.7f : z < .7f ? 1.15f + (z - .3f) * 3.4f : 4.2f + (z - .7f) * 24, z < .3f ? 1 : z < .7f ? 2 : 3, 10 + 60 * z * rnd(), rnd(), 1 + (int)(rnd() * 2.99f), a * (z < .3f ? .55f : z < .7f ? .95f : .24f - (z - .7f) * .35f), z}; fl[nfl++] = f; }
}
static void schnee(Img o, float t) {
#pragma omp parallel for schedule(dynamic, 16)
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { size_t i = ((size_t)y * W + x) * 3; float u = x / (float)W, v = y / (float)H, p = t, q = t + .5f - floorf(t + .5f), w = 1 - fabsf(2 * p - 1); w = w * w * (3 - 2 * w);
        float f = mix(fbm(u * 3 + q * .5f + 7, v * 5, 9 + q, 0, 4), fbm(u * 3 + p * .5f, v * 5, p, 0, 4), w), k = clampf(.30f + 1.1f * f, 0, 1) * ss(.12f, .42f, v) * ss(1.0f, .58f, v) * .55f + .10f;     // Schneeschleier zieht durchs Tal
        o[i] = mix(A[i], .37f, k); o[i + 1] = mix(A[i + 1], .45f, k); o[i + 2] = mix(A[i + 2], .59f, k); }
    for (int i = 0; i < nfl; i++) { Flake f = fl[i]; float r = f.r, span = H + 80, y = fmodf(f.y * span + f.k * t * span, span) - 40, x = f.x + f.sw * sinf(TAU * (f.m * t + f.ph)) - (f.z > .3f ? 60 * f.z : 24) * ((y + 40) / span * 2 - 1); x = fmodf(x + 2 * W, W);
        if (r > 3) dot(o, x, y, r, f.a, .82f, .89f, 1); else { float vy = f.k * span / 288 * .5f; dot(o, x, y - vy * .35f, r, f.a * .55f, .9f, .95f, 1); dot(o, x, y + vy * .35f, r, f.a * .55f, .9f, .95f, 1); } }
}

static void stadt_init(void) {            // helle Fenster: deutlich heller als ihre Umgebung (Wolken sind das nicht)
    M1 = malloc(sizeof(float) * W * H); for (int i = 0; i < W * H; i++) M1[i] = lum(A + (size_t)i * 3);
    blur1(M1, 6); for (int i = 0; i < W * H; i++) { int y = i / W; M1[i] = y > H * .20f && y < H * .575f && lum(A + (size_t)i * 3) - M1[i] > .16f ? 1 : 0; }
}
static void stadt(Img o, float t) {        // Spiegelungen wabern, Wolken ziehen, Fenster flimmern, Warnlichter blinken
    const float hy = .588f; float p1 = t, p2 = t + .5f - floorf(t + .5f), w1 = 1 - fabsf(2 * p1 - 1); w1 = w1 * w1 * (3 - 2 * w1);
#pragma omp parallel for schedule(dynamic, 8)
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        float *p = o + ((size_t)y * W + x) * 3, u = x / (float)W, v = y / (float)H;
        if (v > hy) { float d = (v - hy) / (1 - hy), z = 1 / (d + .16f), a = 1.5f + 17 * d, dx, dy;       // Perspektive: vorne große, hinten kleine Wellen
            dx = a * (1.3f * noise(u * 5 * z * .5f + 3, z * 15, t * 7, 7, 0) + .9f * noise(u * 14 * z * .4f, z * 34 + 5, t * 10, 10, 0)); dy = a * .55f * noise(u * 7, z * 20 + 9, t * 8, 8, 0);
            float k = ss(0, .035f, d); sample(A, x + dx * k, fmaxf(y + dy * k, hy * H + 1), p);
            float gl = 1 + .22f * k * noise(u * 9 * z * .5f, z * 40, t * 9, 9, 0); for (int c = 0; c < 3; c++) p[c] *= gl;
        } else if (v < .30f) { float k = ss(.29f, .10f, v), c1[3], c2[3]; if (k <= 0) { sample(A, x, y, p); continue; }
            float vx = -34 * k * (1 + .5f * noise(u * 3, v * 5, 2, 0, 0)), vy = 3 * k * noise(u * 4 + 5, v * 4, 1, 0, 0); sample(A, x - vx * (p1 - .5f), y - vy * (p1 - .5f), c1); sample(A, x - vx * (p2 - .5f), y - vy * (p2 - .5f), c2);
            for (int c = 0; c < 3; c++) p[c] = mix(c2[c], c1[c], w1);
        } else memcpy(p, A + ((size_t)y * W + x) * 3, 12);
        if (M1[y * W + x] > 0) { uint32_t h = hash3(x / 5, y / 7, 3); if (h % 9 == 0) { float f = 1 + .28f * sinf(TAU * ((1 + h / 9 % 4) * t + (h >> 8 & 255) / 255.f)); for (int c = 0; c < 3; c++) p[c] *= f; } }
    }
    static const float L_[4][3] = {{.6447f, .1865f, .0f}, {.7412f, .2010f, .5f}, {.5180f, .2405f, .25f}, {.4590f, .2465f, .75f}};
    for (int i = 0; i < 4; i++) { float b = sinf(TAU * (6 * t + L_[i][2])); b = b > 0 ? b * b : 0; dot(o, L_[i][0] * W, L_[i][1] * H, 2.4f, .9f * b, 1, .12f, .10f); dot(o, L_[i][0] * W, L_[i][1] * H, 11, .16f * b, 1, .10f, .10f); }
}

static void polar_init(void) {             // B2 = dasselbe Motiv bei Tag: daraus Himmel und Meer ohne den Felsen
    M1 = calloc(W * H, sizeof(float)); M2 = calloc(W * H, sizeof(float));
    for (int x = 0; x < W; x++) { int open = 1; for (int y = 0; y < H; y++) { float *c = B2 + ((size_t)y * W + x) * 3; int i = y * W + x; float v = y / (float)H;
        if (v < .492f) { if (open && lum(c) < .20f + .10f * (v > .25f)) { int n = 0; for (int j = 0; j < 9 && y + j < H; j++) n += lum(B2 + ((size_t)(y + j) * W + x) * 3) < .30f; if (n > 6 && !(c[2] > c[0] + .12f)) open = 0; } M1[i] = open; }
        else if (v > .497f) M2[i] = c[2] > c[0] + .02f || lum(c) > .62f; } }
    blur1(M1, 3); blur1(M2, 4); for (int i = 0; i < W * H; i++) { M1[i] = ss(.45f, .95f, M1[i]); M2[i] = ss(.35f, .9f, M2[i]); }
    split(A, M1, 3, .06f, .7f);
}
static void polar(Img o, float t) {
#pragma omp parallel for schedule(dynamic, 8)
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        size_t i = (size_t)y * W + x; float *p = o + i * 3, u = x / (float)W, v = y / (float)H, s[3]; memcpy(p, A + i * 3, 12);
        if (M1[i] > .003f) {               // Himmel: vorhandenes Polarlicht wiegt sich, dazu neue Vorhänge mit feinen Strahlen
            float k = ss(.47f, .36f, v), X = x + k * 46 * noise(u * 3.2f, v * 2.2f, t * 3, 3, 0), Y = y + k * 24 * noise(u * 4 + 7, v * 2 + 3, t * 3, 3, 0); sample(base, X, Y, s);
            float g = clampf(s[1] - .5f * (s[0] + s[2]) + .02f, 0, 1), ray = 1 + 1.5f * g * (noise(u * 34 + 2 * noise(u * 3, 1, t * 3, 3, 0), v * 1.2f, t * 5, 5, 0) + .5f * noise(u * 11, 4, t * 4, 4, 0));
            float add[3] = {0, 0, 0};
            for (int c = 0; c < 2; c++) {  // Unterkante als wandernde Kurve, darüber läuft das Licht nach oben aus
                float yb = (c ? .335f - .30f * u : .40f - .34f * u) + .055f * noise(u * 2.6f + c * 9, 0, t * 3, 3, 0) + .020f * noise(u * 8 + c * 5, 2, t * 4, 4, 0), h = yb - v;
                float str = clampf(.5f + .9f * noise(u * 46 + 3 * noise(u * 5, c, t * 3, 3, 0), h * 2, t * 6, 6, 0) + .5f * noise(u * 16, c + 3, t * 4, 4, 0), 0, 1.4f), env = clampf(.42f + 1.1f * noise(u * 2.1f + c * 4, 7, t * 3, 3, 0), 0, 1) * ss(.30f, .55f, u);
                float a = (h < 0 ? expf(h * 75) : expf(-h * 8.5f)) * str * env * (c ? .30f : .42f), tp = ss(.02f, .20f, h); add[0] += a * mix(.10f, .42f, tp); add[1] += a * mix(1, .36f, tp); add[2] += a * mix(.62f, .80f, tp);
            }
            float f = twinkle(lab[i], t); for (int c = 0; c < 3; c++) { float q = s[c] * ray; q = 1 - (1 - clampf(q, 0, 1)) * (1 - clampf(add[c], 0, 1)); p[c] = mix(p[c], q + light[i * 3 + c] * f, M1[i]); }
        } else if (M2[i] > .003f) {        // Meer: kleine Wellen hinten, größere vorne, mit grünem Schimmer
            float d = clampf((v - .497f) / .503f, 0, 1), z = 1 / (d + .14f), a = 1.2f + 9 * d; float dx = a * (noise(u * 9 * z * .4f, z * 12, t * 8, 8, 0) + .7f * noise(u * 24 * z * .3f, z * 26, t * 11, 11, 0)), dy = a * .8f * noise(u * 10 * z * .4f + 5, z * 14, t * 8, 8, 0);
            sample(A, x + dx * M2[i], y + dy * M2[i], s); float sh = 1 + .30f * noise(u * 12 * z * .4f, z * 24, t * 9, 9, 0) + .25f * noise(u * 1.8f, 7, t * 3, 3, 0) * ss(.5f, .1f, d); for (int c = 0; c < 3; c++) p[c] = mix(p[c], s[c] * sh, M2[i]);
        }
    }
}

int main(int n, char **a) {
    static const struct { const char *name; void (*init)(void); void (*draw)(Img, float); } S[] = {{"qualle", 0, qualle}, {"blasennebel", nebel_init, nebula}, {"sternennacht", duene_init, sternennacht}, {"schnee", schnee_init, schnee}, {"singapur", stadt_init, stadt}, {"polarlicht", polar_init, polar}};
    if (n < 6) return 2;
    int N = atoi(a[n - 3]), von = atoi(a[n - 2]), bis = atoi(a[n - 1]); A = load(a[2]); if (n > 6) B2 = load(a[3]);
    for (unsigned k = 0; k < sizeof S / sizeof *S; k++) if (!strcmp(S[k].name, a[1])) {
        if (S[k].init) S[k].init();
        Img o = img(); uint8_t *b = malloc((size_t)W * H * 3);
        for (int f = von; f < bis; f++) { S[k].draw(o, f / (float)N);
#pragma omp parallel for
            for (int i = 0; i < W * H * 3; i++) { int px = i / 3; float d = (hash3(px % W, px / W, 1) & 1023) / 1023.f - .5f; b[i] = (uint8_t)clampf(o[i] * 255 + .5f + d * .9f, 0, 255); }
            fwrite(b, 1, (size_t)W * H * 3, stdout); }
        return 0;
    }
    return 2;
}
