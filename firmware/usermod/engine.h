// Kleine Effekt-Engine für die Röhren: Verlauf, Rauschen, Welle, Lauflicht und Scanner.
// Rechnet dieselben Formeln wie lichtsteuerung/effects/render.py, aber mit ganzen Zahlen, weil der
// ESP8266 keine Fließkomma-Einheit hat. Kein WLED und kein Arduino nötig, dadurch am PC testbar
// (tests/test_engine.py vergleicht Pixel für Pixel mit dem Original).
#pragma once
#include <math.h>
#include <stdint.h>
#include <string.h>

namespace licht {

constexpr int MAX_LAYERS = 2;
constexpr int MAX_COLORS = 6;
constexpr int LUT_N = 129;        // Stützstellen des Farbverlaufs, dazwischen wird gemischt
constexpr int TRAIL = 10;         // Schweif des Scanners: so viele frühere Positionen (wie im Original)

enum Gen : uint8_t { GRADIENT, NOISE, WAVE, CHASE, SCANNER };
enum Blend : uint8_t { NORMAL, ADD, MASK };

struct LayerDef {
  Gen gen;
  Blend blend;
  float opacity;
  float speed;
  float syncBars;                 // Durchlauf alle n Takte, 0 = freies Tempo
  float tapBars;                  // freies Tempo, aber sobald ein Takt getippt ist: alle n Takte
  uint8_t colorCount;
  uint8_t colors[MAX_COLORS][3];
  float a, b, c, d;               // je Generator, siehe prepare()
};

struct EffectDef {
  uint8_t layerCount;
  float brightness;
  float speed;
  LayerDef layers[MAX_LAYERS];
};

struct Rgb { uint8_t r, g, b; };

inline int32_t clampi(int32_t v, int32_t lo, int32_t hi) { return v < lo ? lo : (v > hi ? hi : v); }

inline uint32_t hash15(int32_t ix, int32_t iy, uint32_t seed) {   // Pseudozufall 0..32767
  uint32_t h = (uint32_t)ix * 374761393u + (uint32_t)iy * 668265263u + seed * 1442695041u;
  h = (h ^ (h >> 13)) * 1274126177u;
  return (h ^ (h >> 16)) >> 17;
}

inline uint32_t smooth16(uint32_t f) {                            // 3f² − 2f³, 0..65535
  uint32_t f2 = (f * f) >> 16;
  uint32_t s = ((f2 >> 1) * ((196608u - 2u * f) >> 1)) >> 14;
  return s > 65535u ? 65535u : s;
}

inline int32_t mix15(int32_t a, int32_t b, uint32_t s) { return a + (int32_t)(((int64_t)(b - a) * s) >> 16); }

// Glockenkurve exp(−z²) für z = 0..2,83 in 256 Schritten, Wert 0..255
inline const uint8_t* gaussTable() {
  static uint8_t t[257];
  static bool ready = false;
  if (!ready) {
    for (int i = 0; i <= 256; i++) t[i] = (uint8_t)(expf(-8.0f * i * i / 65536.0f) * 255.0f + 0.5f);
    ready = true;
  }
  return t;
}
constexpr float GAUSS_RANGE = 2.828427f;

// Eine Oktave Rauschen. Alle Pixel eines Bildes liegen auf derselben Höhe y, die vier Eckwerte
// ändern sich nur beim Wechsel der Zelle. Das spart dem ESP fast alle Hash-Rechnungen.
struct Octave {
  int32_t baseI, iy, cell;
  uint32_t baseF, step24, sy, seed;
  int32_t left, right;

  void begin(int64_t x0, uint32_t stepPerPixel24, int64_t y, uint32_t seed_) {
    baseI = (int32_t)(x0 >> 16);
    baseF = (uint32_t)(x0 & 0xFFFF);
    step24 = stepPerPixel24;
    iy = (int32_t)(y >> 16);
    sy = smooth16((uint32_t)(y & 0xFFFF));
    seed = seed_;
    cell = INT32_MIN;
  }
  int32_t column(int32_t ix) const { return mix15(hash15(ix, iy, seed), hash15(ix, iy + 1, seed), sy); }
  int32_t at(uint32_t i) {
    uint32_t t = baseF + (uint32_t)(((uint64_t)i * step24) >> 8);
    int32_t ix = baseI + (int32_t)(t >> 16);
    if (ix != cell) {
      left = (cell != INT32_MIN && ix == cell + 1) ? right : column(ix);
      right = column(ix + 1);
      cell = ix;
    }
    return mix15(left, right, smooth16(t & 0xFFFF));
  }
};

struct LayerRun {
  int64_t phase, flow;            // Q32.32, laufen nie über
  uint8_t lut[LUT_N][3];
  uint8_t color[3];
  // je Bild vorbereitet
  Octave o1, o2;
  int64_t x0;
  uint32_t step24;
  int32_t alpha;                  // Welle ohne Wellen: für alle Pixel gleich, 0..256
  int32_t heads[TRAIL];
  uint8_t weights[TRAIL];
};

struct Run {
  uint32_t last;
  uint32_t seed;
  uint32_t bpm;
  bool started;
  bool tinted;
  uint8_t tint[3];
  LayerRun layers[MAX_LAYERS];
};

inline float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

// Eigene Farbe: Hell und Dunkel des Effekts bleiben, der Farbton kommt vom Nutzer.
inline void applyTint(const Run& run, const uint8_t in[3], uint8_t out[3]) {
  if (!run.tinted) { memcpy(out, in, 3); return; }
  uint32_t v = in[0] > in[1] ? in[0] : in[1];
  if (in[2] > v) v = in[2];
  uint32_t top = run.tint[0] > run.tint[1] ? run.tint[0] : run.tint[1];
  if (run.tint[2] > top) top = run.tint[2];
  for (int k = 0; k < 3; k++) out[k] = top ? (uint8_t)(run.tint[k] * v / top) : 0;
}

// Verlauf (mit Kontrast) als Tabelle, damit pro Pixel nur noch gemischt werden muss
inline void buildColors(Run& run, const EffectDef& fx) {
  for (int l = 0; l < fx.layerCount; l++) {
    const LayerDef& d = fx.layers[l];
    LayerRun& r = run.layers[l];
    uint8_t cols[MAX_COLORS][3];
    for (int i = 0; i < d.colorCount; i++) {
      if (d.blend == MASK) memcpy(cols[i], d.colors[i], 3);
      else applyTint(run, d.colors[i], cols[i]);
    }
    memcpy(r.color, cols[0], 3);
    if (d.gen != GRADIENT && d.gen != NOISE) continue;
    const bool wrap = d.gen == GRADIENT && d.c > 0.5f;
    for (int i = 0; i < LUT_N; i++) {
      float p = (float)i / (LUT_N - 1);
      if (d.gen == NOISE) p = powf(p, d.c);
      int i0, i1; float f;
      if (d.colorCount == 1) { i0 = i1 = 0; f = 0; }
      else if (wrap) {
        float x = p * d.colorCount;
        i0 = (int)x; f = x - i0;
        i0 %= d.colorCount; i1 = (i0 + 1) % d.colorCount;
      } else {
        float x = p * (d.colorCount - 1);
        i0 = (int)x; if (i0 > d.colorCount - 2) i0 = d.colorCount - 2;
        i1 = i0 + 1; f = x - i0;
      }
      for (int k = 0; k < 3; k++) r.lut[i][k] = (uint8_t)(cols[i0][k] * (1 - f) + cols[i1][k] * f + 0.5f);
    }
  }
}

// Eigene Farbe setzen (rgb) oder mit nullptr zurück zu den Farben des Effekts
inline void setTint(Run& run, const EffectDef& fx, const uint8_t* rgb) {
  const bool on = rgb != nullptr;
  if (run.started && on == run.tinted && (!on || memcmp(rgb, run.tint, 3) == 0)) return;
  run.tinted = on;
  if (on) memcpy(run.tint, rgb, 3);
  buildColors(run, fx);
}

// Weg pro Millisekunde als Q32.32
inline int64_t perMs(float perSecond) { return (int64_t)(perSecond * 4294967.296f); }

inline int64_t speedPerMs(const EffectDef& fx, const LayerDef& d, float tempo, uint32_t bpm) {
  const float bars = d.syncBars > 0 ? d.syncBars : (bpm > 0 ? d.tapBars : 0);
  if (bars <= 0) return perMs(d.speed * fx.speed * tempo);
  if (d.speed == 0) return 0;
  const float perSec = (bpm > 0 ? bpm : 174) / 240.0f / bars;     // ein Takt = 4 Beats
  return perMs(d.speed < 0 ? -perSec : perSec);
}

inline void beginLayer(LayerRun& r, const LayerDef& d, uint32_t seed, int n) {
  const uint32_t span = n > 1 ? n - 1 : 1;
  switch (d.gen) {
    case NOISE: {                 // a = Körnung, b = Strömung, c = Kontrast
      const int32_t scale = (int32_t)(d.a * 65536.0f + 0.5f);
      const uint32_t step = (uint32_t)(((uint64_t)scale << 8) / span);
      const int64_t x = -(((r.flow >> 16) * scale) >> 16);
      const int64_t y = r.phase >> 16;
      r.o1.begin(x, step, y, seed);
      r.o2.begin(2 * x + 897843 /* 13,7 */, 2 * step, 2 * y + 478413 /* 7,3 */, seed + 1);
      break;
    }
    case GRADIENT:                // a = Wiederholungen, b = Position, c = nahtlos
      r.step24 = (uint32_t)(d.a * 16777216.0f / span);
      r.x0 = (int64_t)(d.b * 65536.0f) - (r.phase >> 16);
      break;
    case WAVE: {                  // a = Wellen, b = Breite, c = Weichheit, d = Grundhelligkeit
      r.step24 = (uint32_t)(d.a * 16777216.0f / span);
      r.x0 = -(r.phase >> 16);
      break;
    }
    case CHASE:                   // a = Anzahl, b = Länge, c = Schweif
      r.x0 = r.phase >> 16;
      break;
    case SCANNER: {               // a = Anzahl, b = Breite, c = Schweif
      const float ph = (float)(uint32_t)(r.phase & 0xFFFFFFFFu) / 4294967296.0f;
      const float s = d.speed >= 0 ? 1.0f : -1.0f;
      const int samples = d.c > 0 ? TRAIL : 1;
      for (int k = 0; k < samples; k++) {
        float x = 2.0f * (ph - s * 0.12f * d.c * k / TRAIL);
        x -= 2.0f * floorf(x * 0.5f);
        const float tri = 1.0f - fabsf(x - 1.0f);
        r.heads[k] = (int32_t)((0.5f - 0.5f * cosf((float)M_PI * tri)) * 65536.0f);
        const float w = 1.0f - (float)k / TRAIL;
        r.weights[k] = (uint8_t)(w * w * 255.0f + 0.5f);
      }
      break;
    }
  }
}

inline int32_t waveAlpha(const LayerDef& d, uint32_t x16) {       // x16: Stelle in der Welle, 0..65535
  const float s = 0.5f + 0.5f * cosf(2.0f * (float)M_PI * x16 / 65536.0f);
  const float thr = 1.0f - d.b, half = d.c * 0.5f;
  float lvl;
  if (half < 1e-3f) lvl = s >= thr ? 1.0f : 0.0f;
  else {
    const float lo = thr - half, hi = thr + half < 1.0f ? thr + half : 1.0f;
    lvl = clampf((s - lo) / (hi - lo), 0.0f, 1.0f);
  }
  return (int32_t)((d.d + (1.0f - d.d) * lvl) * 256.0f + 0.5f);
}

inline int32_t chaseAlpha(const LayerRun& r, const LayerDef& d, int32_t u, int n) {
  const int count = d.a < 1 ? 1 : (int)d.a;
  const int32_t length = (int32_t)(d.b * 65536.0f), solid = (int32_t)(d.b * (1.0f - d.c) * 65536.0f);
  const int32_t px = 65536 / (n > 1 ? n - 1 : 1);
  int32_t best = 0;
  for (int j = 0; j < count; j++) {
    const uint32_t head = (uint32_t)(r.x0 + 65536 * j / count) & 0xFFFF;
    const int32_t behind = (int32_t)((head - (uint32_t)u) & 0xFFFF);
    int32_t lvl = 0;
    if (behind < length) lvl = behind <= solid ? 256 : 256 - (int32_t)(((int64_t)(behind - solid) << 8) / (length - solid));
    const int32_t ahead = (65536 - behind) & 0xFFFF;
    if (ahead < px) { const int32_t edge = 256 - (ahead << 8) / px; if (edge > lvl) lvl = edge; }
    if (lvl > best) best = lvl;
  }
  return best;
}

inline int32_t scannerAlpha(const LayerRun& r, const LayerDef& d, int32_t u, int32_t invSize, const uint8_t* gauss) {
  const int samples = d.c > 0 ? TRAIL : 1;
  int32_t best = 0;
  for (int k = 0; k < samples; k++) {
    const int32_t dist = u > r.heads[k] ? u - r.heads[k] : r.heads[k] - u;
    const int32_t z = (int32_t)(((int64_t)dist * invSize) >> 16);
    if (z > 256) continue;
    const int32_t lvl = ((int32_t)gauss[z] * r.weights[k] + 127) / 255;
    if (lvl > best) best = lvl;
  }
  return best + (best >> 7);      // 255 → 256
}

inline void lutColor(const LayerRun& r, int32_t v15, int32_t out[3]) {   // v15: 0..32767 → Farbe in 1/256
  const int32_t i = v15 >> 8, f = v15 & 255;
  for (int k = 0; k < 3; k++) out[k] = r.lut[i][k] * (256 - f) + r.lut[i + 1][k] * f;
}

// Ein ganzes Bild. set(i, Rgb) bekommt die Farbe jedes Pixels, wahrgenommene Helligkeit (vor Gamma).
// tempo: 1 = wie im Original. bpm: getippter Takt, 0 = keiner.
template <typename Set>
void frame(Run& run, const EffectDef& fx, uint32_t now, float tempo, uint32_t bpm, int n, Set set) {
  const uint32_t dt = now - run.last;
  // Beim Start und im Takt aus der gemeinsamen Uhr rechnen, dadurch laufen alle Röhren gleich.
  // Sonst weiterzählen: Weder Drehen am Tempo noch ein Uhrensprung (Tippen, Sync) lässt etwas springen.
  const bool jump = dt > 1000;
  const bool retapped = bpm != run.bpm;
  for (int l = 0; l < fx.layerCount; l++) {
    const LayerDef& d = fx.layers[l];
    LayerRun& r = run.layers[l];
    const int64_t step = speedPerMs(fx, d, tempo, bpm);
    const bool synced = d.syncBars > 0 || (bpm > 0 && d.tapBars > 0);
    if (!run.started || (synced && (jump || retapped))) r.phase = step * now;
    else if (!jump) r.phase += step * dt;
    if (d.gen == NOISE) {
      const int64_t flow = perMs(d.b * fx.speed * tempo);
      if (!run.started) r.flow = flow * now;
      else if (!jump) r.flow += flow * dt;
    }
    beginLayer(r, d, run.seed, n);
    if (d.gen == WAVE && d.a == 0) r.alpha = waveAlpha(d, (uint32_t)r.x0 & 0xFFFF);
  }
  run.last = now;
  run.bpm = bpm;
  run.started = true;

  const uint8_t* gauss = gaussTable();
  int32_t inv[MAX_LAYERS] = {0}, op[MAX_LAYERS] = {0};
  for (int l = 0; l < fx.layerCount; l++) {
    const LayerDef& d = fx.layers[l];
    op[l] = (int32_t)(d.opacity * 256.0f + 0.5f);
    if (d.gen == SCANNER) inv[l] = (int32_t)(256.0f / GAUSS_RANGE / (d.b * 0.6f));
  }
  const int32_t bright = (int32_t)(fx.brightness * 256.0f + 0.5f);
  const uint32_t uStep = 16777216u / (n > 1 ? n - 1 : 1);

  for (int i = 0; i < n; i++) {
    const int32_t u = (int32_t)((i * uStep + 128) >> 8);
    int32_t out[3] = {0, 0, 0};
    for (int l = 0; l < fx.layerCount; l++) {
      const LayerDef& d = fx.layers[l];
      LayerRun& r = run.layers[l];
      int32_t c[3], a = 256;
      switch (d.gen) {
        case NOISE: {
          int32_t v = (r.o1.at(i) * 42598 + r.o2.at(i) * 22938) >> 16;
          v = clampi((((v - 16384) * 461) >> 8) + 16384, 0, 32767);     // Spreizung 1,8
          lutColor(r, v, c);
          break;
        }
        case GRADIENT: {
          const uint32_t x = (uint32_t)(r.x0 + (((uint64_t)i * r.step24) >> 8));
          int32_t v;
          if (d.c > 0.5f) v = (x & 0xFFFF) >> 1;
          else { v = x & 0x1FFFF; if (v > 65536) v = 131072 - v; v >>= 1; }
          lutColor(r, v > 32767 ? 32767 : v, c);
          break;
        }
        default:
          if (d.gen == WAVE)
            a = d.a == 0 ? r.alpha : waveAlpha(d, (uint32_t)(r.x0 + (((uint64_t)i * r.step24) >> 8)) & 0xFFFF);
          else if (d.gen == CHASE) a = chaseAlpha(r, d, u, n);
          else a = scannerAlpha(r, d, u, inv[l], gauss);
          for (int k = 0; k < 3; k++) c[k] = r.color[k] << 8;
      }
      if (d.blend == MASK) {
        int32_t m = c[0] > c[1] ? c[0] : c[1];
        if (c[2] > m) m = c[2];
        m = (m / 255) * a >> 8;                                         // 0..256
        const int32_t keep = 256 - ((op[l] * (256 - m)) >> 8);
        for (int k = 0; k < 3; k++) out[k] = (out[k] * keep) >> 8;
      } else {
        a = (a * op[l]) >> 8;
        for (int k = 0; k < 3; k++) {
          const int32_t add = (c[k] * a) >> 8;
          out[k] = d.blend == ADD ? out[k] + add : ((out[k] * (256 - a)) >> 8) + add;
        }
      }
    }
    Rgb px;
    uint8_t* p = &px.r;
    for (int k = 0; k < 3; k++) p[k] = (uint8_t)clampi((((out[k] >> 4) * bright) + 2048) >> 12, 0, 255);
    set(i, px);
  }
}

}  // namespace licht
