//! Eine Ebene eines Effekts: Bewegung (Phase, Takt, Richtungswechsel) und das Bild daraus.
//! Nachbau der Generatoren aus effects/render.py. Rechnet mit 32 oder 64 Bit, je nachdem, was das Original an der
//! Stelle tut: So stimmen beide Pixel für Pixel überein, auch nach Stunden.

use crate::formula::{Formula, Pixels, Vars};
use crate::math::*;
use crate::modulation::{Ctx, Lag, Modulator, Params, Source, Trigger, K};
use crate::party;
use crate::rng::Rng;
use std::collections::HashMap;
use std::f64::consts::PI;

/// Feuer, Meteor: feste Schritte pro Sekunde, damit sie bei jeder Bildrate gleich aussehen.
const SIM_RATE: f64 = 60.0;
const MAX_STEPS: i64 = 12;
/// Schweif von Scanner und Pendel: so viele frühere Stellen
const TRAIL: usize = 10;

#[derive(Clone, Copy, PartialEq, Debug)]
enum Kind {
    Gradient, Wave, Chase, Noise, Twinkle, Fire, Candle, Theater, Meteor, Lightning,
    Strobe, Formula, Plasma, Scanner, Ripple, Juggle, Aurora, Drip, Glitch, Sparks,
}

impl Kind {
    fn named(name: &str) -> Result<Kind, String> {
        use Kind::*;
        Ok(match name {
            "gradient" => Gradient, "wave" => Wave, "chase" => Chase, "noise" => Noise, "twinkle" => Twinkle,
            "fire" => Fire, "candle" => Candle, "theater" => Theater, "meteor" => Meteor,
            "lightning" => Lightning, "strobe" => Strobe, "formula" => Formula, "plasma" => Plasma,
            "scanner" => Scanner, "ripple" => Ripple, "juggle" => Juggle, "aurora" => Aurora, "drip" => Drip,
            "glitch" => Glitch, "sparks" => Sparks,
            _ => return Err(format!("unbekannte Ebenen-Art „{name}“")),
        })
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum Blend {
    Normal,
    Add,
    Multiply,
    Mask,
}

#[derive(Clone, Copy)]
enum Direction {
    Forward,
    Backward,
    CenterOut,
    CenterIn,
}

#[derive(Clone, Copy)]
enum Origin {
    Random,
    At(f64),
}

/// Zustand der Teile, die sich etwas merken (je Zufallswert und Pixelzahl einer).
struct Sim {
    rng: Rng,
    done: Option<i64>,
    values: Vec<f32>,
    before: Vec<f32>,
    flashes: Vec<Flash>,
    next: f64,
}

struct Flash {
    from: f64,
    to: f64,
    lo: f64,
    hi: f64,
    level: f64,
}

/// Was sich für ein versetztes Gerät ändert: Es sieht die Ebene so, wie sie etwas früher war.
#[derive(Clone, Copy)]
struct Moment {
    phase: f64,
    clock: f64,
    vars: Vars,
    flash: Option<i64>,
    first: bool,
    started: f64,
}

pub struct Layer {
    kind: Kind,
    pub enabled: bool,
    pub blend: Blend,
    direction: Direction,
    sync: Option<f64>,
    cycles: bool,
    moving: bool,
    cols: Vec<Rgb>,
    wrap: bool,
    bounce: bool,
    multi: bool,
    full: bool,
    random: bool,
    flip: Option<Source>,
    trigger: Option<Trigger>, // leer = nach Zeit
    origin: Origin,
    base: Params,
    pub p: Params,
    pub mods: Modulator,

    phase: f64,
    travel: f64,
    flipdir: f64,
    since: f64,
    flip_beats: f64,
    flip_back: f64,
    flip_armed: bool,
    sync_off: f64,
    rng: Rng,
    clock: f64,
    flow: f64,
    // Strobo
    flash: Option<i64>,
    started: f64,
    first: bool,
    real: f64,
    period: f64,
    before: f64,
    // Pulsringe: (Startzeit, Nummer)
    rings: Vec<(f64, i64)>,
    ring_count: i64,
    ring_due: f64,
    // Formel
    hue: Option<Formula>,
    light: Option<Formula>,
    level_names: Vec<String>,
    level_values: Vec<f64>,
    vars: Vars,
    beats: f64,
    pixels: Pixels,

    sims: HashMap<(i64, usize), Sim>,
    u: Vec<f32>,
    tmp: Vec<f32>,
}

fn color(hex: &str) -> Result<Rgb, String> {
    let part = |i: usize| hex.get(i..i + 2).and_then(|s| u8::from_str_radix(s, 16).ok());
    match (hex.len(), part(1), part(3), part(5)) {
        (7, Some(r), Some(g), Some(b)) => Ok([r, g, b].map(|v| v as f32 / 255.0)),
        _ => Err(format!("ungültige Farbe „{hex}“")),
    }
}

impl Layer {
    pub fn new(l: &party::Layer, salt: &mut i64) -> Result<Layer, String> {
        let kind = Kind::named(&l.generator)?;
        let mut base = Params::new();
        let mut flags = HashMap::new();
        for (name, v) in &l.rest {
            if let Some(b) = v.as_bool() {
                flags.insert(name.as_str(), b);
            } else {
                base[K::named(name)?] = v.as_f64().ok_or_else(|| format!("„{name}“ ist keine Zahl"))?;
            }
        }
        let on = |name: &str| flags.get(name).copied().unwrap_or(false);
        let cols = l.color.iter().chain(&l.colors).map(|c| color(c)).collect::<Result<Vec<_>, _>>()?;
        if cols.is_empty() {
            return Err("Ebene ohne Farbe".into());
        }
        let mut level_names = Vec::new();
        let mut code = |c: &Option<party::Code>| c.as_ref().map(|c| Formula::new(c, &mut level_names)).transpose();
        let (hue, light) = (code(&l.hue)?, code(&l.light)?);
        if kind == Kind::Formula && (hue.is_none() || light.is_none()) {
            return Err("Formel fehlt".into());
        }
        Ok(Layer {
            kind,
            enabled: l.enabled,
            blend: match l.blend.as_str() {
                "normal" => Blend::Normal,
                "add" => Blend::Add,
                "multiply" => Blend::Multiply,
                "mask" => Blend::Mask,
                b => return Err(format!("unbekannter Mischmodus „{b}“")),
            },
            direction: match l.direction.as_str() {
                "forward" => Direction::Forward,
                "backward" => Direction::Backward,
                "center_out" => Direction::CenterOut,
                "center_in" => Direction::CenterIn,
                d => return Err(format!("unbekannte Richtung „{d}“")),
            },
            sync: l.sync,
            cycles: l.cycles,
            moving: l.moving,
            cols,
            wrap: on("wrap"),
            bounce: on("bounce"),
            multi: on("multi"),
            full: on("full"),
            random: on("random"),
            flip: l.flip_on.as_deref().filter(|s| *s != "off").map(Source::named),
            trigger: match l.trigger.as_deref() {
                None | Some("time") => None,
                Some(t) => Some(Trigger::named(t).ok_or_else(|| format!("unbekannter Auslöser „{t}“"))?),
            },
            origin: match l.origin.as_deref() {
                None | Some("random") => Origin::Random,
                Some("center") => Origin::At(0.5),
                Some("start") => Origin::At(0.0),
                Some("end") => Origin::At(1.0),
                Some(o) => return Err(format!("unbekannter Ursprung „{o}“")),
            },
            base,
            p: base,
            mods: Modulator::new(base, &l.mods, salt)?,
            phase: 0.0,
            travel: 0.0,
            flipdir: 1.0,
            since: f64::INFINITY,
            flip_beats: f64::INFINITY,
            flip_back: 0.0,
            flip_armed: true,
            sync_off: 0.0,
            rng: Rng::new(*salt as u32),
            clock: 0.0,
            flow: 0.0,
            flash: None,
            started: -1.0,
            first: false,
            real: 0.0,
            period: 0.1,
            before: 0.0,
            rings: Vec::new(),
            ring_count: 0,
            ring_due: 0.0,
            hue,
            light,
            level_values: vec![0.0; level_names.len()],
            level_names,
            vars: Vars::default(),
            beats: 0.0,
            pixels: Pixels::default(),
            sims: HashMap::new(),
            u: Vec::new(),
            tmp: Vec::new(),
        })
    }

    // ---------- Bewegung ----------

    /// Ein Bild weiter. dt in Echtzeit (für Hüllkurven), tempo = Tempo-Faktor des Effekts (für Bewegung).
    pub fn update(&mut self, dt: f64, ctx: &Ctx, tempo: f64) {
        self.mods.run(dt, ctx, None, &mut self.p);
        self.before = self.phase;
        let speed = self.p[K::Speed];
        let sign = if speed > 0.0 { 1.0 } else if speed < 0.0 { -1.0 } else { 0.0 };
        let base = self.sync.map_or(0.0, |bars| sign * ctx.beat / (4.0 * bars));
        if self.flip_due(dt, ctx) {
            if self.sync.is_some() {
                self.sync_off += 2.0 * self.flipdir * base; // an der Stelle spiegeln, damit nichts springt
            }
            self.flipdir = -self.flipdir;
            (self.since, self.flip_beats, self.flip_back) = (0.0, 0.0, 0.0);
            let most = self.p[K::FlipMax];
            if self.flipdir < 0.0 && most > 0.0 {
                let least = self.p[K::FlipMin].max(0.25).min(most);
                self.flip_back = least + self.rng.random() * (most - least);
            }
        }
        if self.sync.is_some() {
            self.phase = self.sync_off + self.flipdir * base;
        } else {
            self.phase += dt * tempo * speed * self.flipdir;
        }
        let step = (self.phase - self.before).abs();
        self.travel += step;
        self.since += step;
        self.advance(dt * tempo, ctx);
        match self.kind {
            Kind::Strobe => self.advance_strobe(dt, ctx, tempo),
            Kind::Formula => self.advance_formula(dt, ctx),
            _ => {}
        }
    }

    /// Soll die Laufrichtung in diesem Bild umdrehen? (Schlag, Zufall, Mindestabstand, Rückweg)
    fn flip_due(&mut self, dt: f64, ctx: &Ctx) -> bool {
        let Some(source) = &self.flip else { return false };
        self.flip_beats += dt * ctx.bpm / 60.0;
        let hit = match source {
            Source::Trigger(t) => ctx.triggers.contains(t),
            other => {
                // Pegel: zählt beim Überschreiten der Schwelle, erst wieder nach deutlichem Abfallen
                let level = match other {
                    Source::Fader(i) => ctx.faders[*i],
                    Source::Level(name) => ctx.level(name),
                    _ => 0.0,
                };
                let threshold = self.p[K::FlipLevel].max(0.02);
                let hit = self.flip_armed && level >= threshold;
                if hit {
                    self.flip_armed = false;
                } else if level < threshold * 0.8 {
                    self.flip_armed = true;
                }
                hit
            }
        };
        if hit && self.flip_beats >= self.p[K::FlipMin] && self.rng.random() < self.p[K::FlipChance] {
            return true;
        }
        self.flipdir < 0.0 && self.flip_back > 0.0 && self.flip_beats >= self.flip_back
    }

    fn advance(&mut self, dt: f64, ctx: &Ctx) {
        self.clock += dt;
        match self.kind {
            Kind::Noise => self.flow += dt * self.p[K::Flow],
            Kind::Aurora => self.flow += dt * self.p[K::Drift],
            Kind::Ripple => {
                let (rate, life) = (self.p[K::Rate], self.p[K::Life]);
                let (mut keep, mut most) = (life, 16);
                match self.trigger {
                    None => {
                        self.ring_due += dt * rate;
                        while self.ring_due >= 1.0 {
                            self.ring_due -= 1.0;
                            self.spawn();
                        }
                        // etwas länger merken: ein versetztes Gerät zeigt sie später
                        (keep, most) = (life + 1.0 / self.base[K::Rate], 18);
                    }
                    Some(t) if ctx.triggers.contains(&t) => self.spawn(),
                    _ => {}
                }
                let clock = self.clock;
                self.rings.retain(|r| clock - r.0 <= keep);
                let extra = self.rings.len().saturating_sub(most);
                self.rings.drain(..extra);
            }
            _ => {}
        }
    }

    fn spawn(&mut self) {
        self.rings.push((self.clock, self.ring_count));
        self.ring_count += 1;
    }

    fn advance_strobe(&mut self, dt: f64, ctx: &Ctx, tempo: f64) {
        self.real += dt;
        let speed = self.p[K::Speed];
        if let Some(bars) = self.sync {
            let n = speed.round_ties_even().max(1.0);
            self.phase = ctx.beat / (4.0 * bars) * n;
            self.period = 60.0 / ctx.bpm.max(1.0) * 4.0 * bars / n;
        } else {
            self.period = 1.0 / (speed * tempo).max(1e-6);
        }
        let k = Some(self.phase.floor() as i64);
        self.first = k != self.flash;
        if self.first {
            (self.flash, self.started) = (k, self.real);
        }
    }

    fn advance_formula(&mut self, dt: f64, ctx: &Ctx) {
        let has = |t| ctx.triggers.contains(&t);
        let v = &mut self.vars;
        v.sec += dt;
        v.kick = if has(Trigger::Beat) { 1.0 } else { (v.kick - dt / 0.25).max(0.0) };
        v.drop = if has(Trigger::Drop) { 1.0 } else { (v.drop - dt / 2.0).max(0.0) };
        self.beats = ctx.beat;
        v.t = self.phase;
        v.beat = pymod(ctx.beat, 1.0);
        v.bar = pymod(ctx.beat / 4.0, 1.0);
        (v.buildup, v.bpm, v.f) = (ctx.buildup, ctx.bpm, ctx.faders);
        (v.a, v.b) = (self.p[K::A], self.p[K::B]);
        for (value, name) in self.level_values.iter_mut().zip(&self.level_names) {
            *value = ctx.level(name);
        }
    }

    // ---------- Versatz zwischen Geräten ----------

    fn now(&self) -> Moment {
        Moment {
            phase: self.phase,
            clock: self.clock,
            vars: self.vars,
            flash: self.flash,
            first: self.first,
            started: self.started,
        }
    }

    /// Wie die Ebene um lag früher aussah. free: Tempo → Phase pro Durchlauf.
    fn earlier(&self, lag: &Lag, free: &[(f64, f64)]) -> Moment {
        let mut m = self.now();
        let speed = self.base[K::Speed];
        let behind = match self.sync {
            Some(bars) => {
                let s = self.p[K::Speed];
                (if s > 0.0 { 1.0 } else if s < 0.0 { -1.0 } else { 0.0 }) * lag.beats / (4.0 * bars)
            }
            None => {
                let cycle = free.iter().find(|f| f.0 == speed.abs()).map_or(0.0, |f| f.1);
                lag.turns.copysign(speed) * cycle
            }
        };
        match self.kind {
            Kind::Formula => {
                let beats = self.beats - lag.beats;
                m.vars.sec -= lag.sec;
                m.vars.beat = pymod(beats, 1.0);
                m.vars.bar = pymod(beats / 4.0, 1.0);
                if self.moving {
                    m.vars.t = self.phase - behind;
                }
            }
            // Ringe auf Musik bleiben überall gleichzeitig
            Kind::Ripple if self.trigger.is_none() => m.clock -= pymod(lag.turns, 1.0) / self.base[K::Rate],
            _ if self.cycles && self.moving => {
                m.phase = self.phase - behind;
                if self.kind == Kind::Strobe && self.flash.is_some() {
                    let k = m.phase.floor();
                    m.first = k != (self.before - (self.phase - m.phase)).floor();
                    m.started = self.real - (m.phase - k) * self.period;
                    m.flash = Some(k as i64);
                }
            }
            _ => {}
        }
        m
    }

    fn flipping(&self) -> bool {
        self.flip.is_some()
    }

    /// Seite des Schweifs, +1 = hinter einem vorwärts laufenden Licht
    fn tail_sign(&self, p: &Params, otherwise: f64) -> f64 {
        match self.flip {
            None => otherwise,
            Some(_) => self.flipdir * if p[K::Speed] < 0.0 { -1.0 } else { 1.0 },
        }
    }

    /// Phase, an der das Licht die Strecke b zurück war. Nach einem Wechsel liegt der ältere Teil gespiegelt.
    fn past(&self, phase: f64, b: f64, s: f64) -> f64 {
        if b <= self.since || !self.flipping() {
            phase - s * b
        } else {
            phase + s * (b - 2.0 * self.since)
        }
    }

    // ---------- Bild ----------

    /// Farbe und Deckung jedes Pixels. p: Werte dieses Geräts, lag: Versatz hinter dem ersten.
    pub fn render(&mut self, u: &[f32], seed: i64, p: &Params, lag: Option<(&Lag, &[(f64, f64)])>,
                  rgb: &mut [Rgb], a: &mut [f32]) {
        let now = match lag {
            Some((lag, free)) => self.earlier(lag, free),
            None => self.now(),
        };
        let mut v = std::mem::take(&mut self.u);
        v.clear();
        v.extend(u.iter().map(|&u| match self.direction {
            Direction::Forward => u,
            Direction::Backward => 1.0 - u,
            Direction::CenterOut => (2.0 * u - 1.0).abs(),
            Direction::CenterIn => 1.0 - (2.0 * u - 1.0).abs(),
        }));
        self.draw(&v, seed, p, &now, rgb, a);
        self.u = v;
    }

    fn draw(&mut self, u: &[f32], seed: i64, p: &Params, now: &Moment, rgb: &mut [Rgb], a: &mut [f32]) {
        let n = u.len();
        let phase = now.phase;
        rgb.fill(self.cols[0]);
        a.fill(0.0);
        match self.kind {
            Kind::Gradient => {
                let (repeat, offset, ph) = (p[K::Repeat] as f32, p[K::Offset] as f32, phase as f32);
                a.fill(1.0);
                for i in 0..n {
                    let x = u[i] * repeat + offset - ph;
                    rgb[i] = if self.wrap {
                        palette_round(&self.cols, pymod32(x, 1.0))
                    } else {
                        palette_line(&self.cols, 1.0 - (pymod32(x, 2.0) - 1.0).abs())
                    };
                }
            }
            Kind::Wave => {
                let (waves, ph, min) = (p[K::Waves] as f32, phase as f32, p[K::Min]);
                let (thr, half) = (1.0 - p[K::Width], p[K::Softness] * 0.5);
                let (lo, hi) = (thr - half, (thr + half).min(1.0));
                for i in 0..n {
                    let s = 0.5 + 0.5 * ((2.0 * PI) as f32 * (u[i] * waves - ph)).cos();
                    let level = if half < 1e-3 {
                        (s >= thr as f32) as u8 as f32
                    } else {
                        ((s - lo as f32) / (hi - lo) as f32).clamp(0.0, 1.0)
                    };
                    a[i] = min as f32 + (1.0 - min) as f32 * level;
                }
            }
            Kind::Chase => {
                let count = (p[K::Count] as i64).max(1);
                let s = self.tail_sign(p, 1.0);
                let since = if self.flipping() { self.since } else { f64::INFINITY };
                for j in 0..count {
                    let base = phase + j as f64 / count as f64;
                    let (head, sign) = if self.bounce {
                        (triangle(base), if pymod(base, 2.0) < 1.0 { s } else { -s })
                    } else {
                        (pymod(base, 1.0), s)
                    };
                    comet(u, head, p[K::Length], p[K::Tail], sign, !self.bounce, since, a);
                }
            }
            Kind::Noise => {
                let (flow, scale, y) = (self.flow as f32, p[K::Scale] as f32, phase as f32);
                let contrast = p[K::Contrast] as f32;
                a.fill(1.0);
                for i in 0..n {
                    let x = (u[i] - flow) * scale;
                    let v = 0.65 * value_noise(x, y, seed)
                        + 0.35 * value_noise(2.0 * x + 13.7, 2.0 * y + 7.3, seed + 1);
                    let v = ((v - 0.5) * 1.8 + 0.5).clamp(0.0, 1.0).powf(contrast);
                    rgb[i] = palette_line(&self.cols, v);
                }
            }
            Kind::Twinkle => {
                let (density, k) = (p[K::Density] as f32, self.cols.len());
                for i in 0..n {
                    let id = i as i64 + seed * 7919;
                    let x = phase as f32 + hash01(id, 0, seed);
                    let turn = x.floor() as i64;
                    rgb[i] = self.cols[pick(hash01(id, turn * 3 + 2, seed), k)];
                    if hash01(id, turn * 3 + 1, seed) < density {
                        let f = x as f64 - turn as f64;
                        a[i] = (PI * f).sin().powf(p[K::Sharpness]) as f32;
                    }
                }
            }
            Kind::Fire => {
                let m = n.max(3);
                let travel = self.travel;
                let sim = sim(&mut self.sims, seed, m);
                let cool = ((p[K::Cooling] * 550.0 / m as f64 + 2.0) / 255.0) as f32;
                for _ in 0..steps(sim, travel) {
                    let heat = &mut sim.values;
                    for h in heat.iter_mut() {
                        *h = (*h - sim.rng.random() as f32 * cool).clamp(0.0, 1.0);
                    }
                    sim.before.copy_from_slice(heat);
                    for i in 2..m {
                        heat[i] = (sim.before[i - 1] + 2.0 * sim.before[i - 2]) / 3.0;
                    }
                    if sim.rng.random() < p[K::Sparking] {
                        let y = sim.rng.integers(0, 7.min(m) as i64) as usize;
                        heat[y] = (heat[y] + (sim.rng.uniform(160.0, 255.0) / 255.0) as f32).min(1.0);
                    }
                }
                a.fill(1.0);
                for i in 0..n {
                    rgb[i] = palette_line(&self.cols, interpolate(&sim.values, u[i] as f64));
                }
            }
            Kind::Candle => {
                let t = phase * 3.0;
                let (t1, t2, strength) = (t as f32, (t * 2.7) as f32, p[K::Intensity] as f32);
                let level = |x: f32, x2: f32| {
                    let v = value_noise(x, t1, seed) * 0.7 + value_noise(x2, t2, seed + 5) * 0.3;
                    (1.0 - strength * (1.0 - v) * 1.3).clamp(0.0, 1.0)
                };
                if self.multi {
                    for (i, a) in a.iter_mut().enumerate() {
                        let x = i as f32 * 7.31;
                        *a = level(x, x + 3.3);
                    }
                } else {
                    a.fill(level(0.0, 0.0));
                }
            }
            Kind::Theater => {
                let (spacing, step) = (p[K::Spacing] as i64, phase.floor() as i64);
                let width = (p[K::Width] as i64).min(spacing - 1);
                for i in 0..n {
                    let at = (u[i] * (n.max(2) - 1) as f32).round_ties_even() as i64;
                    a[i] = ((at - step).rem_euclid(spacing) < width) as u8 as f32;
                }
            }
            Kind::Meteor => {
                let m = n.max(2);
                let travel = self.travel;
                let sim = sim(&mut self.sims, seed, m);
                let keep = (1.0 - p[K::Decay]) as f32;
                for _ in 0..steps(sim, travel) {
                    for t in sim.values.iter_mut() {
                        if sim.rng.random() < 0.5 {
                            *t *= keep;
                        }
                    }
                }
                let (head, step) = (pymod(phase, 1.0), 1.0 / (m - 1) as f64);
                for (i, t) in sim.values.iter_mut().enumerate() {
                    let at = if i == m - 1 { 1.0 } else { i as f64 * step };
                    if (at - head).abs() < p[K::Size] / 2.0 {
                        *t = 1.0;
                    }
                }
                for i in 0..n {
                    a[i] = interpolate(&sim.values, u[i] as f64);
                }
            }
            Kind::Lightning => {
                let clock = self.clock;
                let sim = sim(&mut self.sims, seed, 0);
                if sim.done.is_none() {
                    (sim.done, sim.next) = (Some(0), clock + 0.5);
                }
                let (rng, rate) = (&mut sim.rng, p[K::Frequency]);
                if clock >= sim.next && rate > 0.0 {
                    // Neue Blitzfolge: 1 bis 4 kurze Blitze, dazwischen kurze Pausen
                    let mut t = clock;
                    let (mut lo, mut hi) = (0.0, 1.0);
                    if !self.full {
                        let (x, y) = (rng.random(), rng.random());
                        (lo, hi) = (x.min(y), x.max(y));
                    }
                    if hi - lo < 0.15 {
                        hi = (lo + 0.3f64).min(1.0);
                    }
                    for k in 0..rng.integers(1, 5) {
                        let len = rng.uniform(0.02, 0.08);
                        let level = if k == 0 { 1.0 } else { rng.uniform(0.3, 0.8) };
                        sim.flashes.push(Flash { from: t, to: t + len, lo, hi, level });
                        t += len + rng.uniform(0.04, 0.2);
                    }
                    sim.next = t + rng.exponential() * (1.0 / rate);
                }
                sim.flashes.retain(|f| f.to > clock);
                for f in sim.flashes.iter().filter(|f| f.from <= clock) {
                    for i in 0..n {
                        if u[i] as f64 >= f.lo && u[i] as f64 <= f.hi {
                            a[i] = a[i].max(f.level as f32);
                        }
                    }
                }
            }
            Kind::Strobe => {
                let Some(flash) = now.flash else { return };
                rgb.fill(self.cols[flash.rem_euclid(self.cols.len() as i64) as usize]);
                if !(now.first || self.real - now.started < p[K::Duration].min(0.5 * self.period)) {
                    return;
                }
                let count = p[K::Count].round_ties_even().clamp(1.0, 20.0) as i64;
                let width = p[K::Width].clamp(0.01, 1.0);
                let half = width / 2.0;
                let core = half * (1.0 - p[K::Blur].clamp(0.0, 1.0));
                for j in 0..count {
                    let center = if self.random {
                        half as f32 + hash01(j, flash, seed) * (1.0 - width) as f32
                    } else {
                        ((j as f64 + 0.5) / count as f64) as f32
                    };
                    for i in 0..n {
                        let d = (u[i] - center).abs();
                        let level = if half - core < 1e-6 {
                            (d <= half as f32) as u8 as f32
                        } else {
                            let x = ((half as f32 - d) / (half - core) as f32).clamp(0.0, 1.0);
                            x * x * (3.0 - 2.0 * x)
                        };
                        a[i] = a[i].max(level);
                    }
                }
            }
            Kind::Formula => {
                self.pixels.set(u, seed);
                self.tmp.resize(n, 0.0);
                if let (Some(hue), Some(light)) = (&mut self.hue, &mut self.light) {
                    hue.eval(&self.pixels, &now.vars, &self.level_values, &mut self.tmp);
                    light.eval(&self.pixels, &now.vars, &self.level_values, a);
                }
                for i in 0..n {
                    rgb[i] = palette_round(&self.cols, self.tmp[i]);
                    a[i] = a[i].clamp(0.0, 1.0);
                }
            }
            Kind::Plasma => {
                let t = phase * 2.0 * PI;
                let off = (seed % 97) as f64 * 0.37; // jedes Gerät etwas anders
                let (scale, contrast) = (p[K::Scale] as f32, p[K::Contrast] as f32);
                let c = |v: f64| v as f32;
                for i in 0..n {
                    let x = u[i] * scale * 2.0 * PI as f32;
                    let v = ((x + c(t) + c(off)).sin()
                        + (0.63 * x - c(1.3 * t) + 1.7 + c(off)).sin()
                        + (1.71 * x + c(0.7 * t) + 4.1).sin()
                        + (0.29 * x + c(0.4 * t)).sin())
                        / 4.0;
                    rgb[i] = palette_round(&self.cols, (v * 0.5 + 0.5) * 1.5 + c(phase * 0.25));
                    let dark = (2.2 * x - c(0.9 * t) + c(off)).sin().abs().sqrt();
                    a[i] = (1.0 - contrast * (1.0 - dark)).clamp(0.0, 1.0);
                }
            }
            Kind::Scanner => {
                let count = (p[K::Count] as i64).max(1);
                let back = 0.12 * p[K::Tail];
                let s = self.tail_sign(p, if p[K::Speed] >= 0.0 { 1.0 } else { -1.0 });
                for j in 0..count {
                    for k in 0..if p[K::Tail] > 0.0 { TRAIL } else { 1 } {
                        let ph = self.past(phase, back * k as f64 / TRAIL as f64, s) + j as f64 / count as f64;
                        let head = 0.5 - 0.5 * (PI * triangle(2.0 * ph)).cos(); // bremst an den Enden
                        let w = fade_of(k);
                        for i in 0..n {
                            a[i] = a[i].max(blob64(u[i], head, p[K::Width] * 0.6) * w);
                        }
                    }
                }
                a.iter_mut().for_each(|a| *a = a.clamp(0.0, 1.0));
            }
            Kind::Juggle => {
                rgb.fill([0.0; 3]);
                let count = (p[K::Count] as i64).max(1);
                let back = 0.08 * p[K::Tail];
                let s = self.tail_sign(p, 1.0);
                self.tmp.resize(n, 0.0);
                for j in 0..count {
                    let f = 1.0 + j as f64 * p[K::Spread] * 0.5;
                    self.tmp.fill(0.0);
                    for k in 0..if p[K::Tail] > 0.0 { TRAIL } else { 1 } {
                        let ph = self.past(phase, back * k as f64 / TRAIL as f64, s) * f + j as f64 * 0.13;
                        let at = 0.5 + 0.5 * (2.0 * PI * ph).sin();
                        let w = fade_of(k);
                        for i in 0..n {
                            self.tmp[i] = self.tmp[i].max(blob64(u[i], at, p[K::Size]) * w);
                        }
                    }
                    paint(rgb, a, &self.tmp, self.cols[j as usize % self.cols.len()]);
                }
                a.iter_mut().for_each(|a| *a = a.clamp(0.0, 1.0));
            }
            Kind::Aurora => {
                let (flow, scale, y) = (self.flow as f32, p[K::Scale] as f32, phase as f32);
                let edge = (0.08 + 0.4 * p[K::Softness]) as f32;
                for i in 0..n {
                    let x = (u[i] - flow) * scale;
                    let v = 0.6 * value_noise(x, y, seed)
                        + 0.4 * value_noise(2.3 * x + 5.1, 1.7 * y + 3.3, seed + 3);
                    a[i] = ((v - 0.45) / edge + 0.5).clamp(0.0, 1.0).powf(1.5);
                    let c = value_noise(0.5 * x + 11.0, 0.5 * y + 2.0, seed + 7);
                    rgb[i] = palette_line(&self.cols, ((c - 0.25) * 2.0).clamp(0.0, 1.0));
                }
            }
            Kind::Drip => {
                let (rate, size) = (p[K::Rate], p[K::Size]);
                let fall = 1.0 / p[K::Speed].max(0.05); // Sekunden bis zum Ende
                let flash = 0.25;
                let life = fall + flash;
                let t = now.clock;
                let from = (((t - life) * rate).floor() as i64 - 1).max(-1);
                for i in from..=(t * rate).floor() as i64 + 1 {
                    let birth = (i as f32 + 0.8 * hash01(i, 1, seed)) / rate as f32;
                    let age = t as f32 - birth;
                    if age < 0.0 || age > life as f32 {
                        continue;
                    }
                    if age < fall as f32 {
                        let q = age / fall as f32;
                        let at = q * q; // beschleunigt fallen
                        for k in 0..n {
                            a[k] = a[k].max(blob32(u[k], at, size));
                        }
                    } else {
                        let f = 1.0 - (age - fall as f32) / flash as f32;
                        for k in 0..n {
                            a[k] = a[k].max(blob32(u[k], 1.0, size * 3.0) * p[K::Splash] as f32 * f);
                        }
                    }
                }
                a.iter_mut().for_each(|a| *a = a.clamp(0.0, 1.0));
            }
            Kind::Glitch => {
                let per = if self.sync.is_some() { p[K::Speed].abs().round_ties_even().max(1.0) } else { 1.0 };
                let k = (phase * per).abs().floor() as i64;
                let blocks = (p[K::Blocks] as i64).max(2) as f32;
                let (jitter, density) = (p[K::Jitter] as f32, p[K::Density] as f32);
                for i in 0..n {
                    let x = u[i] * blocks;
                    let x = x + (hash01(x.floor() as i64, k, seed) - 0.5) * jitter;
                    let b = x.floor() as i64;
                    a[i] = (hash01(b, k * 2 + 1, seed) < density) as u8 as f32;
                    rgb[i] = self.cols[pick(hash01(b, k * 2 + 2, seed), self.cols.len())];
                }
            }
            Kind::Sparks => {
                rgb.fill([0.0; 3]);
                let (rate, speed) = (p[K::Rate], p[K::Speed]);
                let t = now.clock * speed;
                let life = 2.0; // Flugzeit eines Funkens, in Tempo-Zeit
                let from = (((t - life) * rate / speed).floor() as i64 - 1).max(-1);
                for id in from..=(t * rate / speed).floor() as i64 + 1 {
                    let birth = (id as f64 + hash01(id, 1, seed) as f64) * speed / rate;
                    let age = (t - birth) / life;
                    if !(0.0..=1.0).contains(&age) {
                        continue;
                    }
                    let h = p[K::Height] as f32 * (0.4 + 0.6 * hash01(id, 2, seed)); // Gipfelhöhe
                    let at = (4.0 * h) as f64 * age * (1.0 - age); // hoch und zurück
                    let glow = (1.0 - age).powf(1.5);
                    let col = palette_line64(&self.cols, age);
                    let size = p[K::Size].max(1e-4);
                    for i in 0..n {
                        let d = (u[i] as f64 - at) / size;
                        let level = ((-(d * d)).exp() * glow) as f32;
                        if level > a[i] {
                            (a[i], rgb[i]) = (level, col);
                        }
                    }
                }
                a.iter_mut().for_each(|a| *a = a.clamp(0.0, 1.0));
            }
            Kind::Ripple => {
                rgb.fill([0.0; 3]);
                let life = p[K::Life];
                let alive = |r: &&(f64, i64)| (0.0..=life).contains(&(now.clock - r.0));
                let skip = self.rings.iter().filter(alive).count().saturating_sub(16);
                self.tmp.resize(n, 0.0);
                for &(born, k) in self.rings.iter().filter(alive).skip(skip) {
                    let age = now.clock - born;
                    let origin = match self.origin {
                        Origin::At(o) => o as f32,
                        Origin::Random => hash01(k, 5, seed),
                    };
                    let (r, fade) = ((age * p[K::Speed]) as f32, (1.0 - age / life) as f32);
                    for i in 0..n {
                        self.tmp[i] = blob32((u[i] - origin).abs(), r, p[K::Width]) * fade;
                    }
                    paint(rgb, a, &self.tmp, self.cols[k as usize % self.cols.len()]);
                }
                a.iter_mut().for_each(|a| *a = a.clamp(0.0, 1.0));
            }
        }
    }
}

/// Zufall 0..1 → eine der k Farben
fn pick(r: f32, k: usize) -> usize {
    ((r * k as f32) as usize).min(k - 1)
}

/// Schweif: wie hell die k-te frühere Stelle noch ist
fn fade_of(k: usize) -> f32 {
    let f = 1.0 - k as f64 / TRAIL as f64;
    (f * f) as f32
}

/// Heller als bisher: Farbe übernehmen
fn paint(rgb: &mut [Rgb], a: &mut [f32], new: &[f32], col: Rgb) {
    for ((c, a), new) in rgb.iter_mut().zip(a).zip(new) {
        if *new > *a {
            (*c, *a) = (col, *new);
        }
    }
}

fn sim(sims: &mut HashMap<(i64, usize), Sim>, seed: i64, m: usize) -> &mut Sim {
    sims.entry((seed, m)).or_insert_with(|| Sim {
        rng: Rng::new(seed as u32),
        done: None,
        values: vec![0.0; m],
        before: vec![0.0; m],
        flashes: Vec::new(),
        next: 0.0,
    })
}

/// Wie viele Schritte seit dem letzten Bild fällig sind
fn steps(sim: &mut Sim, travel: f64) -> i64 {
    let total = (travel * SIM_RATE) as i64;
    let n = total - sim.done.unwrap_or(total - 1);
    sim.done = Some(total);
    n.clamp(0, MAX_STEPS)
}

/// Licht mit Kopf bei head und Schweif dahinter, das Hellere bleibt in out stehen. since: Strecke seit dem letzten
/// Richtungswechsel. Ist sie kürzer als das Licht, liegt der ältere Teil des Schweifs auf der anderen Seite.
#[allow(clippy::too_many_arguments)]
fn comet(u: &[f32], head: f64, length: f64, tail: f64, sign: f64, wrap: bool, since: f64, out: &mut [f32]) {
    let px = 1.0 / (u.len().max(2) - 1) as f64;
    let solid = length * (1.0 - tail);
    let fade = (length - solid).max(1e-6) as f32;
    let profile = |b: f32| if b <= solid as f32 { 1.0 } else { 1.0 - (b - solid as f32) / fade };
    let (head, sign, px, near) = (head as f32, sign as f32, px as f32, length.min(since) as f32);
    for (u, out) in u.iter().zip(out) {
        let mut d = (head - u) * sign; // Abstand hinter dem Kopf
        if wrap {
            d = pymod32(d, 1.0);
        }
        let mut level = if d >= 0.0 && d < near { profile(d) } else { 0.0 };
        if since < length {
            let ds = if wrap && d >= since as f32 { d - 1.0 } else { d };
            let b = (2.0 * since) as f32 - ds; // Weg zurück über den Wendepunkt
            if b > since as f32 && b < length as f32 {
                level = level.max(profile(b));
            }
        }
        let ahead = if wrap { pymod32(1.0 - d, 1.0) } else { -d }; // weiche Vorderkante
        if ahead >= 0.0 && ahead < px {
            level = level.max(1.0 - ahead / px);
        }
        *out = out.max(level.clamp(0.0, 1.0));
    }
}
