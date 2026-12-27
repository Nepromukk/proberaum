//! Kleine Rechenhilfen, die sich genau wie ihre Vorbilder in Python und numpy verhalten.

pub type Rgb = [f32; 3];

/// Rest wie in Python: Das Ergebnis hat das Vorzeichen des Teilers.
#[inline(always)]
pub fn pymod(a: f64, b: f64) -> f64 {
    let m = a % b;
    if m != 0.0 && (b < 0.0) != (m < 0.0) {
        m + b
    } else {
        m
    }
}

#[inline(always)]
pub fn pymod32(a: f32, b: f32) -> f32 {
    let m = a % b;
    if m != 0.0 && (b < 0.0) != (m < 0.0) {
        m + b
    } else {
        m
    }
}

/// 0 → 1 → 0 mit Periode 2
pub fn triangle(x: f64) -> f64 {
    1.0 - (pymod(x, 2.0) - 1.0).abs()
}

fn scramble(h: i64) -> f32 {
    let h = (h & 0xFFFF_FFFF) as u64;
    let h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFF_FFFF;
    ((h ^ (h >> 16)) as f64 / 4294967296.0) as f32
}

/// Ganzzahlige Koordinaten → Pseudozufall 0..1
#[inline]
pub fn hash01(ix: i64, iy: i64, seed: i64) -> f32 {
    scramble(
        ix.wrapping_mul(374761393)
            .wrapping_add(iy.wrapping_mul(668265263))
            .wrapping_add(seed.wrapping_mul(1442695041)),
    )
}

/// Dasselbe für Formeln (andere Faktoren als hash01)
#[inline]
pub fn formula_hash(i: i64, seed: i64) -> f32 {
    scramble(i.wrapping_mul(374761393).wrapping_add(seed.wrapping_mul(668265263)).wrapping_add(1442695041))
}

/// Dasselbe für die Zufalls-Modulation
pub fn mod_hash(k: i64, salt: i64) -> f64 {
    let h = k.wrapping_mul(2654435761).wrapping_add(salt.wrapping_mul(40503)).wrapping_add(12345);
    let h = (h & 0xFFFF_FFFF) as u64;
    let h = ((h ^ (h >> 15)) * 2246822519) & 0xFFFF_FFFF;
    (h ^ (h >> 13)) as f64 / 4294967296.0
}

pub fn value_noise(x: f32, y: f32, seed: i64) -> f32 {
    let (x0, y0) = (x.floor(), y.floor());
    let (fx, fy) = (x - x0, y - y0);
    let (sx, sy) = (fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy));
    let (ix, iy) = (x0 as i64, y0 as i64);
    let (a, b) = (hash01(ix, iy, seed), hash01(ix + 1, iy, seed));
    let (c, d) = (hash01(ix, iy + 1, seed), hash01(ix + 1, iy + 1, seed));
    let top = a + (b - a) * sx;
    let bottom = c + (d - c) * sx;
    top + (bottom - top) * sy
}

/// Farbe an Stelle p im Verlauf, die letzte geht in die erste über.
#[inline]
pub fn palette_round(cols: &[Rgb], p: f32) -> Rgb {
    let k = cols.len();
    if k == 1 {
        return cols[0];
    }
    let x = pymod32(p, 1.0) * k as f32;
    let i = x.floor();
    let (a, b, f) = (cols[i as usize % k], cols[(i as usize + 1) % k], x - i);
    [0, 1, 2].map(|c| a[c] * (1.0 - f) + b[c] * f)
}

/// Farbe an Stelle p (0..1) im Verlauf, von der ersten bis zur letzten.
#[inline]
pub fn palette_line(cols: &[Rgb], p: f32) -> Rgb {
    between(cols, (p.clamp(0.0, 1.0) * (cols.len() - 1) as f32) as f64)
}

pub fn palette_line64(cols: &[Rgb], p: f64) -> Rgb {
    between(cols, p.clamp(0.0, 1.0) * (cols.len() - 1) as f64)
}

#[inline]
fn between(cols: &[Rgb], x: f64) -> Rgb {
    if cols.len() == 1 {
        return cols[0];
    }
    let i = (x.floor() as usize).min(cols.len() - 2);
    let (a, b, f) = (cols[i], cols[i + 1], x - i as f64);
    [0, 1, 2].map(|c| (a[c] as f64 * (1.0 - f) + b[c] as f64 * f) as f32)
}

/// Werte an gleichmäßig verteilten Stellen 0..1, dazwischen gerade verbunden.
pub fn interpolate(values: &[f32], at: f64) -> f32 {
    let last = values.len() - 1;
    let step = 1.0 / last as f64;
    let place = |i: usize| if i == last { 1.0 } else { i as f64 * step };
    if at >= 1.0 {
        return values[last];
    }
    if at <= 0.0 {
        return values[0];
    }
    let mut i = ((at * last as f64) as usize).min(last - 1);
    while i > 0 && place(i) > at {
        i -= 1;
    }
    while i + 1 < last && place(i + 1) <= at {
        i += 1;
    }
    let (a, b) = (values[i] as f64, values[i + 1] as f64);
    ((b - a) / (place(i + 1) - place(i)) * (at - place(i)) + a) as f32
}

/// Weicher Lichtpunkt (Gauß), einmal mit 32 und einmal mit 64 Bit wie im Original
#[inline(always)]
pub fn blob32(u: f32, center: f32, size: f64) -> f32 {
    let d = (u - center) / size.max(1e-4) as f32;
    (-(d * d)).exp()
}

#[inline(always)]
pub fn blob64(u: f32, center: f64, size: f64) -> f32 {
    let d = (u as f64 - center) / size.max(1e-4);
    (-(d * d)).exp() as f32
}
