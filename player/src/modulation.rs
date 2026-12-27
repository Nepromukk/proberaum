//! Modulation: Quellen (Pegel, Beat, LFO, Zufall, Fader) mit Hüllkurve auf die Werte einer Ebene anwenden.
//! Nachbau von effects/modulation.py.

use crate::math::{mod_hash, pymod};
use crate::party;
use std::collections::HashMap;

macro_rules! params {
    ($($id:ident $name:literal),* $(,)?) => {
        /// Alle Zahlenwerte, die eine Ebene (oder der ganze Effekt) haben kann.
        #[derive(Clone, Copy, PartialEq, Debug)]
        #[repr(usize)]
        pub enum K { $($id),* }
        const NAMES: &[(&str, K)] = &[$(($name, K::$id)),*];
        const COUNT: usize = NAMES.len();
    };
}

params!(
    Brightness "brightness", Speed "speed", Opacity "opacity", Repeat "repeat", Offset "offset", Waves "waves",
    Width "width", Softness "softness", Min "min", Count "count", Length "length", Tail "tail", Scale "scale",
    Flow "flow", Contrast "contrast", Density "density", Sharpness "sharpness", Cooling "cooling",
    Sparking "sparking", Intensity "intensity", Spacing "spacing", Size "size", Decay "decay",
    Frequency "frequency", Duration "duration", Blur "blur", A "a", B "b", Rate "rate", Life "life",
    Spread "spread", Drift "drift", Splash "splash", Blocks "blocks", Jitter "jitter", Height "height",
    FlipLevel "flip_level", FlipChance "flip_chance", FlipMin "flip_min", FlipMax "flip_max",
);

impl K {
    pub fn named(name: &str) -> Result<K, String> {
        NAMES.iter().find(|n| n.0 == name).map(|n| n.1).ok_or_else(|| format!("unbekannter Wert „{name}“"))
    }
}

/// Die Zahlenwerte einer Ebene.
#[derive(Clone, Copy)]
pub struct Params([f64; COUNT]);

impl Params {
    pub fn new() -> Self {
        Params([0.0; COUNT])
    }
}

impl std::ops::Index<K> for Params {
    type Output = f64;
    fn index(&self, k: K) -> &f64 {
        &self.0[k as usize]
    }
}

impl std::ops::IndexMut<K> for Params {
    fn index_mut(&mut self, k: K) -> &mut f64 {
        &mut self.0[k as usize]
    }
}

/// Kurze Ereignisse, die genau ein Bild dauern.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Trigger {
    Beat,
    Bar,
    Drop,
    KickHit,
    SnareHit,
    HihatOn,
    VocalOn,
}

const TRIGGERS: [(&str, Trigger); 7] = [
    ("beat", Trigger::Beat),
    ("bar", Trigger::Bar),
    ("drop", Trigger::Drop),
    ("kick_hit", Trigger::KickHit),
    ("snare_hit", Trigger::SnareHit),
    ("hihat_on", Trigger::HihatOn),
    ("vocal_on", Trigger::VocalOn),
];

impl Trigger {
    pub fn named(name: &str) -> Option<Trigger> {
        TRIGGERS.iter().find(|t| t.0 == name).map(|t| t.1)
    }
}

/// Musik und Takt für ein Bild.
#[derive(Clone)]
pub struct Ctx {
    pub levels: HashMap<String, f64>,
    pub triggers: Vec<Trigger>,
    pub buildup: f64,
    pub beat: f64,
    pub bpm: f64,
    pub faders: [f64; 4],
    pub section: String,
}

impl Default for Ctx {
    fn default() -> Self {
        Ctx {
            levels: HashMap::new(),
            triggers: Vec::new(),
            buildup: 0.0,
            beat: 0.0,
            bpm: 120.0,
            faders: [0.0; 4],
            section: String::new(),
        }
    }
}

impl Ctx {
    pub fn level(&self, name: &str) -> f64 {
        self.levels.get(name).copied().unwrap_or(0.0)
    }
}

/// Versatz eines Geräts hinter dem ersten: in Durchläufen, als Zeit und in Beats.
#[derive(Clone, Copy, Debug)]
pub struct Lag {
    pub turns: f64,
    pub sec: f64,
    pub beats: f64,
}

/// Woher ein Pegel kommt, für Modulation und „Richtung wechseln bei“.
#[derive(Clone, PartialEq, Debug)]
pub enum Source {
    Trigger(Trigger),
    Section(String),
    Buildup,
    Fader(usize),
    Lfo,
    Random,
    Level(String),
}

impl Source {
    pub fn named(name: &str) -> Source {
        if let Some(t) = Trigger::named(name) {
            return Source::Trigger(t);
        }
        match name {
            "buildup" => Source::Buildup,
            "fader1" => Source::Fader(0),
            "fader2" => Source::Fader(1),
            "fader3" => Source::Fader(2),
            "fader4" => Source::Fader(3),
            "lfo" => Source::Lfo,
            "random" => Source::Random,
            "sec_drop" | "sec_buildup" | "sec_breakdown" | "sec_quiet" | "sec_normal" | "sec_silence" => {
                Source::Section(name[4..].into())
            }
            _ => Source::Level(name.into()),
        }
    }
}

#[derive(Clone, Copy)]
enum Shape {
    Sine,
    Triangle,
    Saw,
    Square,
}

/// Zeitangabe in Sekunden oder in Beats (Takte sind 4 Beats).
#[derive(Clone, Copy)]
struct Time {
    value: f64,
    beats: bool,
}

impl Time {
    fn new(value: f64, unit: &str) -> Result<Time, String> {
        match unit {
            "s" => Ok(Time { value, beats: false }),
            "beats" => Ok(Time { value, beats: true }),
            "bars" => Ok(Time { value: value * 4.0, beats: true }),
            _ => Err(format!("unbekannte Zeiteinheit „{unit}“")),
        }
    }

    fn seconds(self, bpm: f64) -> f64 {
        if self.beats && bpm > 0.0 {
            self.value * 60.0 / bpm
        } else {
            self.value
        }
    }
}

/// Eine Modulation mit ihrem Zustand (Hüllkurve, LFO-Phase).
#[derive(Clone)]
struct Modulation {
    param: K,
    source: Source,
    amount: f64,
    invert: bool,
    attack: Time,
    release: Time,
    rate: f64,
    sync: Option<f64>,
    shape: Shape,
    min: f64,
    max: f64,
    whole: bool,
    env: f64,
    phase: f64,
    since: Option<f64>, // Zeit seit dem letzten Impuls
    from: f64,
    salt: i64,
}

impl Modulation {
    fn new(m: &party::Mod, salt: i64) -> Result<Self, String> {
        Ok(Modulation {
            param: K::named(&m.param)?,
            source: Source::named(&m.source),
            amount: m.amount,
            invert: m.invert,
            attack: Time::new(m.attack, &m.attack_unit)?,
            release: Time::new(m.release, &m.release_unit)?,
            rate: m.rate,
            sync: m.sync,
            shape: match m.shape.as_str() {
                "sine" => Shape::Sine,
                "triangle" => Shape::Triangle,
                "saw" => Shape::Saw,
                "square" => Shape::Square,
                s => return Err(format!("unbekannte LFO-Form „{s}“")),
            },
            min: m.min.unwrap_or(f64::NEG_INFINITY),
            max: m.max.unwrap_or(f64::INFINITY),
            whole: m.whole,
            env: 0.0,
            phase: 0.0,
            since: None,
            from: 0.0,
            salt,
        })
    }

    /// LFO oder Zufall
    fn periodic(&mut self, dt: f64, ctx: &Ctx, lag: Option<&Lag>) -> f64 {
        let x = match self.sync {
            Some(bars) => (ctx.beat - lag.map_or(0.0, |l| l.beats)) / (4.0 * bars),
            None => {
                self.phase += dt * self.rate;
                self.phase - lag.map_or(0.0, |l| l.turns)
            }
        };
        if self.source == Source::Lfo {
            let x = pymod(x, 1.0);
            return match self.shape {
                Shape::Sine => 0.5 - 0.5 * (2.0 * std::f64::consts::PI * x).cos(),
                Shape::Triangle => 1.0 - (1.0 - 2.0 * x).abs(),
                Shape::Saw => x,
                Shape::Square => (x < 0.5) as u8 as f64,
            };
        }
        let k = x.floor();
        let (a, b) = (mod_hash(k as i64, self.salt), mod_hash(k as i64 + 1, self.salt));
        a + (b - a) * (0.5 - 0.5 * (std::f64::consts::PI * (x - k)).cos())
    }

    /// Wie stark die Quelle gerade wirkt, 0..1
    fn step(&mut self, dt: f64, ctx: &Ctx, lag: Option<&Lag>) -> f64 {
        let (attack, release) = (self.attack.seconds(ctx.bpm), self.release.seconds(ctx.bpm));
        let mut target = match &self.source {
            Source::Trigger(t) => {
                if ctx.triggers.contains(t) {
                    (self.since, self.from) = (Some(0.0), self.env);
                } else if let Some(s) = self.since.as_mut() {
                    *s += dt;
                }
                let attack = if attack > dt { attack } else { 0.0 }; // kürzer als ein Bild = sofort
                match self.since {
                    None => self.env = 0.0,
                    Some(t) if attack > 0.0 && t < attack => {
                        self.env = self.from + (1.0 - self.from) * (t + dt) / attack;
                    }
                    Some(t) => {
                        let rest = (t - attack).max(0.0);
                        self.env = if release <= 0.0 && rest > 0.0 {
                            0.0
                        } else {
                            (-3.0 * rest / release.max(1e-6)).exp()
                        };
                        if self.env < 1e-3 {
                            (self.env, self.since) = (0.0, None);
                        }
                    }
                }
                return if self.invert { 1.0 - self.env } else { self.env };
            }
            Source::Section(s) => (ctx.section == *s) as u8 as f64,
            Source::Buildup => ctx.buildup,
            Source::Fader(i) => ctx.faders[*i],
            Source::Lfo | Source::Random => self.periodic(dt, ctx, lag),
            Source::Level(name) => ctx.level(name),
        };
        if self.invert {
            target = 1.0 - target;
        }
        // Nach der eingestellten Zeit sind rund 95 % erreicht
        let tau = if target > self.env { attack } else { release } / 3.0;
        let k = if tau <= 0.0 { 1.0 } else { 1.0 - (-dt / tau).exp() };
        self.env += (target - self.env) * k;
        self.env
    }
}

/// Alle Modulationen einer Ebene oder des ganzen Effekts.
#[derive(Clone)]
pub struct Modulator {
    base: Params,
    mods: Vec<Modulation>,
}

impl Modulator {
    /// salt: Nummer der letzten vergebenen Modulation, damit jede ihren eigenen Zufall hat
    pub fn new(base: Params, mods: &[party::Mod], salt: &mut i64) -> Result<Self, String> {
        let mods = mods
            .iter()
            .map(|m| {
                *salt += 1;
                Modulation::new(m, *salt)
            })
            .collect::<Result<_, _>>()?;
        Ok(Modulator { base, mods })
    }

    pub fn periodic(&self) -> bool {
        self.mods.iter().any(|m| matches!(m.source, Source::Lfo | Source::Random))
    }

    /// Eigene Hüllkurven für ein versetztes Gerät, ab dem jetzigen Stand. Zufall läuft dort anders.
    pub fn twin(&self, place: usize) -> Modulator {
        let mut t = self.clone();
        for m in &mut t.mods {
            m.from = 0.0;
            if m.source == Source::Random {
                m.salt += 7919 * place as i64;
            }
        }
        t
    }

    /// Ein Bild weiter: die modulierten Werte in p eintragen.
    pub fn run(&mut self, dt: f64, ctx: &Ctx, lag: Option<&Lag>, p: &mut Params) {
        for m in &self.mods {
            p[m.param] = self.base[m.param];
        }
        for m in &mut self.mods {
            let v = m.step(dt, ctx, lag);
            let span = if (m.max - m.min).is_finite() { m.max - m.min } else { 1.0 };
            let v = (p[m.param] + m.amount * v * span).max(m.min).min(m.max);
            p[m.param] = if m.whole { v.round_ties_even() } else { v };
        }
    }
}
