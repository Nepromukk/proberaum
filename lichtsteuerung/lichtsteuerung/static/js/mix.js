// Ebenen mischen wie CompiledEffect.render in effects/render.py: für die Ebenen-Streifen „allein / bis hier“,
// die Mischmodus-Vorschau und die Pixel-Lupe im Effekt-Editor. Ohne Abhängigkeiten, damit ein Test (node) die
// Rechnung mit Python vergleichen kann.
// Eingabe ist device_layers aus engine.py: je Ebene RGBA als base64 (Farbe mit Gamma 2.2, Deckung linear, 8 Bit),
// dazu Deckkraft „o“, Mischen „b“, aktiv „e“ und die Effekt-Helligkeit „br“.

const LIN = new Float32Array(256);
for (let i = 0; i < 256; i++) LIN[i] = Math.pow(i / 255, 2.2);

const clip = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

function bytes(b64) {
  const bin = atob(b64);
  const a = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
  return a;
}

/** device_layers → {dev, n, br, L: [{rgb: Float32Array(n·3) linear, a: Float32Array(n), o, b, e}]} */
export function decodeLayers(dl) {
  const n = dl.n | 0;
  const L = dl.L.map((x) => {
    const px = bytes(x.c);
    const rgb = new Float32Array(n * 3), a = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      rgb[i * 3] = LIN[px[i * 4]];
      rgb[i * 3 + 1] = LIN[px[i * 4 + 1]];
      rgb[i * 3 + 2] = LIN[px[i * 4 + 2]];
      a[i] = px[i * 4 + 3] / 255;
    }
    return { rgb, a, o: x.o, b: x.b, e: x.e };
  });
  return { dev: dl.dev, n, br: dl.br, L };
}

/** Was Ebene k allein beiträgt, als hätte sie Schwarz unter sich (wie layer_strips): Maskieren zeigt die Maske weiß. */
export function alone(D, k) {
  const { n, br } = D, l = D.L[k], out = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const a = l.a[i] * l.o;
    if (l.b === "mask") {
      const m = Math.max(l.rgb[i * 3], l.rgb[i * 3 + 1], l.rgb[i * 3 + 2]) * a;
      out[i * 3] = out[i * 3 + 1] = out[i * 3 + 2] = clip(m * br);
    } else {
      for (let c = 0; c < 3; c++) out[i * 3 + c] = clip(l.rgb[i * 3 + c] * a * br);
    }
  }
  return out;
}

/** Ergebnis nach dem Mischen der Ebenen 0..k (k = oberste berücksichtigte). over = {b, e} ersetzt bei Ebene k
 *  Mischen und aktiv (Mischmodus-Vorschau: „so sähe es aus“). */
export function mixUpTo(D, k, over = null) {
  const { n, br } = D, out = new Float32Array(n * 3);
  for (let j = 0; j <= k && j < D.L.length; j++) {
    const l = D.L[j];
    const b = over && j === k ? over.b ?? l.b : l.b;
    const e = over && j === k ? over.e ?? l.e : l.e;
    if (!e || l.o <= 0) continue;
    for (let i = 0; i < n; i++) {
      const a = l.a[i] * l.o, r = l.rgb;
      if (b === "normal") {
        for (let c = 0; c < 3; c++) out[i * 3 + c] = out[i * 3 + c] * (1 - a) + r[i * 3 + c] * a;
      } else if (b === "add") {
        for (let c = 0; c < 3; c++) out[i * 3 + c] += r[i * 3 + c] * a;
      } else if (b === "multiply") {
        for (let c = 0; c < 3; c++) out[i * 3 + c] *= 1 - a * (1 - r[i * 3 + c]);
      } else if (b === "mask") {
        const m = Math.max(r[i * 3], r[i * 3 + 1], r[i * 3 + 2]) * l.a[i];
        for (let c = 0; c < 3; c++) out[i * 3 + c] *= 1 - l.o * (1 - m);
      }
    }
  }
  for (let i = 0; i < n * 3; i++) out[i] = clip(out[i] * br);
  return out;
}

/** Linearer Wert 0..1 → Bildschirm-Wert 0..255 (Gamma 2.2, wie die Mini-Vorschau vom Server). */
export const toScreen = (v) => Math.round(Math.pow(clip(v), 1 / 2.2) * 255);
