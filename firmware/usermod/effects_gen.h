// Erzeugt von tools/generate.py, nicht von Hand ändern
#pragma once
#include "engine.h"

#define LICHT_VERSION "0.1.0"

#ifndef PROGMEM
#define PROGMEM
#endif

namespace licht {

constexpr int EFFECT_COUNT = 6;

const EffectDef EFFECTS[EFFECT_COUNT] PROGMEM = {
  // Raumlicht
  {1, 0.55f, 1.0f, {
    {NOISE, NORMAL, 1.0f, 0.03f, 0.0f, 0.0f, 3, {{74, 24, 4}, {164, 80, 26}, {232, 138, 72}}, 1.2f, 0.0f, 0.7f, 0.0f}}},
  // Nebel
  {1, 1.0f, 1.0f, {
    {NOISE, NORMAL, 1.0f, 0.05f, 0.0f, 0.0f, 3, {{0, 0, 8}, {12, 20, 36}, {40, 60, 88}}, 1.5f, 0.02f, 1.0f, 0.0f}}},
  // Fackelfeuer
  {1, 1.0f, 1.0f, {
    {NOISE, NORMAL, 1.0f, 1.6f, 0.0f, 0.0f, 4, {{0, 0, 0}, {90, 8, 0}, {255, 56, 0}, {255, 160, 32}}, 6.0f, 0.6f, 1.4f, 0.0f}}},
  // Dungeon-Atmen
  {2, 1.0f, 1.0f, {
    {GRADIENT, NORMAL, 1.0f, 0.0f, 0.0f, 0.0f, 2, {{106, 8, 0}, {48, 0, 0}}, 1.0f, 0.0f, 0.0f, 0.0f},
    {WAVE, MASK, 1.0f, 0.08f, 0.0f, 0.0f, 1, {{255, 255, 255}}, 0.0f, 0.5f, 1.0f, 0.35f}}},
  // Wächterauge
  {2, 1.0f, 1.0f, {
    {NOISE, NORMAL, 1.0f, 0.2f, 0.0f, 0.0f, 3, {{0, 0, 0}, {32, 0, 0}, {80, 8, 0}}, 3.0f, 0.0f, 1.0f, 0.0f},
    {SCANNER, ADD, 1.0f, 1.0f, 1.0f, 0.0f, 1, {{255, 16, 0}}, 1.0f, 0.1f, 0.7f, 0.0f}}},
  // Lauflicht rot
  {1, 1.0f, 1.0f, {
    {CHASE, NORMAL, 1.0f, 0.4f, 0.0f, 2.0f, 1, {{255, 16, 0}}, 1.0f, 0.25f, 0.85f, 0.0f}}}
};

const char META_0[] PROGMEM = "LS Raumlicht@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0";
const char META_1[] PROGMEM = "LS Nebel@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0";
const char META_2[] PROGMEM = "LS Fackelfeuer@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0";
const char META_3[] PROGMEM = "LS Dungeon-Atmen@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0";
const char META_4[] PROGMEM = "LS Wächterauge@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0";
const char META_5[] PROGMEM = "LS Lauflicht rot@Tempo,,Takt (BPM),,,Eigene Farbe;Farbe;;1;sx=128,c1=0,o1=0";
const char* const EFFECT_META[EFFECT_COUNT] = {META_0, META_1, META_2, META_3, META_4, META_5};

const char EFFECT_JSON[] PROGMEM = R"json([{"key":"raumlicht","name":"Raumlicht","group":"ruhig","colors":["#4a1804","#a4501a","#e88a48"],"tap":false},{"key":"nebel","name":"Nebel","group":"ruhig","colors":["#000008","#0c1424","#283c58"],"tap":false},{"key":"fackelfeuer","name":"Fackelfeuer","group":"ruhig","colors":["#000000","#5a0800","#ff3800","#ffa020"],"tap":false},{"key":"dungeon-atmen","name":"Dungeon-Atmen","group":"ruhig","colors":["#6a0800","#300000"],"tap":false},{"key":"waechterauge","name":"Wächterauge","group":"schnell","colors":["#000000","#200000","#500800","#ff1000"],"tap":true},{"key":"lauflicht-rot","name":"Lauflicht rot","group":"schnell","colors":["#ff1000"],"tap":true}])json";

}  // namespace licht
