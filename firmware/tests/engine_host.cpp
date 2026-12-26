// Macht die Engine für Python aufrufbar (tests/test_engine.py)
#include "../usermod/effects_gen.h"
#include "../usermod/engine.h"

extern "C" {
int effect_count() { return licht::EFFECT_COUNT; }
int run_size() { return sizeof(licht::Run) + sizeof(licht::EffectDef); }
void* create(uint32_t seed) { auto* r = new licht::Run(); memset(r, 0, sizeof(*r)); r->seed = seed; return r; }
void destroy(void* r) { delete static_cast<licht::Run*>(r); }
void render(void* run, int effect, uint32_t now, float tempo, uint32_t bpm, const uint8_t* tint, int n, uint8_t* out) {
  auto& r = *static_cast<licht::Run*>(run);
  const auto& fx = licht::EFFECTS[effect];
  licht::setTint(r, fx, tint);
  licht::frame(r, fx, now, tempo, bpm, n, [out](int i, const licht::Rgb& c) {
    out[i * 3] = c.r; out[i * 3 + 1] = c.g; out[i * 3 + 2] = c.b;
  });
}
}
