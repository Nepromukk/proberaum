// WLED-Modul: eigene ruhige Effekte und eine einfache Handy-Seite unter http://<Adresse>/licht
// Die Effekte sind für WLED ganz normale Effekte. Presets, Überblenden, Sync zwischen Geräten,
// Strombegrenzung und Gamma macht deshalb weiter WLED.
#include "wled.h"

#include "effects_gen.h"
#include "engine.h"
#include "page_gen.h"

namespace {

uint8_t effectIds[licht::EFFECT_COUNT];

struct FxData {
  licht::Run run;
  licht::EffectDef def;           // Kopie im RAM, das Original liegt im Flash
};

int effectIndex(uint8_t mode) {
  for (int i = 0; i < licht::EFFECT_COUNT; i++) if (effectIds[i] == mode) return i;
  return -1;
}

// Regler: Tempo (128 = wie im Original), Takt in BPM (0 = keiner getippt), Haken „Eigene Farbe“
void mode_licht() {
  const int idx = effectIndex(SEGMENT.mode);
  if (idx < 0 || !SEGENV.allocateData(sizeof(FxData))) { SEGMENT.fill(BLACK); return; }
  FxData& data = *reinterpret_cast<FxData*>(SEGENV.data);
  if (SEGENV.call == 0) {
    memset(&data, 0, sizeof(FxData));
    memcpy_P(&data.def, &licht::EFFECTS[idx], sizeof(licht::EffectDef));
    uint8_t mac[6];
    WiFi.macAddress(mac);
    data.run.seed = (mac[4] << 8) | mac[5];   // jede Röhre bekommt ihr eigenes Muster
  }
  const uint32_t own = SEGCOLOR(0);
  const uint8_t rgb[3] = {R(own), G(own), B(own)};
  licht::setTint(data.run, data.def, SEGMENT.check1 ? rgb : nullptr);
  const float tempo = SEGMENT.speed == 128 ? 1.0f : powf(2.0f, (SEGMENT.speed - 128) / 64.0f);
  licht::frame(data.run, data.def, strip.now, tempo, SEGMENT.custom1, SEGLEN,
               [](int i, const licht::Rgb& c) { SEGMENT.setPixelColor(i, RGBW32(c.r, c.g, c.b, 0)); });
}

}  // namespace

class LichtUsermod : public Usermod {
 public:
  void setup() override {
    for (int i = 0; i < licht::EFFECT_COUNT; i++)
      effectIds[i] = strip.addEffect(255, &mode_licht, licht::EFFECT_META[i]);

    // Reihenfolge wichtig: „/licht“ fängt sonst auch „/licht/info“ ab
    server.on(F("/licht/info"), HTTP_GET, [](AsyncWebServerRequest* request) {
      String out;
      out.reserve(700);
      out = F("{\"version\":\"" LICHT_VERSION "\",\"ids\":[");
      for (int i = 0; i < licht::EFFECT_COUNT; i++) { if (i) out += ','; out += effectIds[i]; }
      out += F("],\"effects\":");
      out += FPSTR(licht::EFFECT_JSON);
      out += '}';
      request->send(200, F("application/json"), out);
    });
    server.on(F("/licht"), HTTP_GET, [](AsyncWebServerRequest* request) {
      AsyncWebServerResponse* res =
          request->beginResponse_P(200, PSTR("text/html"), licht::PAGE_GZ, licht::PAGE_GZ_LEN);
      res->addHeader(F("Content-Encoding"), F("gzip"));
      res->addHeader(F("Cache-Control"), F("no-cache"));
      request->send(res);
    });
  }
  void loop() override {}
  void addToJsonInfo(JsonObject& root) override {
    JsonObject user = root["u"];
    if (user.isNull()) user = root.createNestedObject("u");
    JsonArray entry = user.createNestedArray(F("Lichtsteuerung"));
    entry.add(F(LICHT_VERSION));
  }
};

static LichtUsermod lichtUsermod;
REGISTER_USERMOD(lichtUsermod);
